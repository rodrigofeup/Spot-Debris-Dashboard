import math
import os
from pathlib import Path
from typing import Any

from app.models.pipeline import utc_now_iso
from app.services.run_store import RunStore


class PipelineEngine:
    """Coordinates FITS parsing, Gaia DR3 query and streak detection."""

    PREVIEW_STRETCH_LINEAR_ZSCALE = "linear_zscale"
    PREVIEW_STRETCH_HISTEQ = "histeq"
    PREVIEW_STRETCH_MODES = {
        PREVIEW_STRETCH_LINEAR_ZSCALE,
        PREVIEW_STRETCH_HISTEQ,
    }
    PREVIEW_COLORMAP_GRAY = "gray"
    PREVIEW_COLORMAP_HEAT = "heat"
    PREVIEW_COLORMAP_MODES = {
        PREVIEW_COLORMAP_GRAY,
        PREVIEW_COLORMAP_HEAT,
    }
    STREAK_MERGE_MAX_ANGLE_DEG = 6.0
    STREAK_MERGE_MIN_LINE_DISTANCE_PX = 6.0
    STREAK_MERGE_MAX_GAP_PX = 18.0

    def __init__(self, run_store: RunStore) -> None:
        self._run_store = run_store
        self._gaia_row_limit = self._read_int_env("SPOTDEBRIS_GAIA_ROW_LIMIT", 50000)
        self._gaia_mag_limit_default = self._read_float_env(
            "SPOTDEBRIS_GAIA_GMAG_LIMIT",
            15.5,
        )
        self._gaia_mag_limit_max = self._read_float_env(
            "SPOTDEBRIS_GAIA_GMAG_LIMIT_MAX",
            16.5,
        )
        self._gaia_overlay_hard_cap = self._read_int_env(
            "SPOTDEBRIS_GAIA_OVERLAY_HARD_CAP",
            4000,
        )

    @staticmethod
    def _read_int_env(name: str, default: int) -> int:
        raw_value = os.getenv(name)
        if raw_value is None:
            return default

        try:
            parsed_value = int(raw_value)
        except ValueError:
            return default

        return parsed_value if parsed_value > 0 else default

    @staticmethod
    def _read_float_env(name: str, default: float) -> float:
        raw_value = os.getenv(name)
        if raw_value is None:
            return default

        try:
            parsed_value = float(raw_value)
        except ValueError:
            return default

        return parsed_value if parsed_value > 0 else default

    def process_run(self, run_id: str, fits_path: Path) -> None:
        self._run_store.update_run(
            run_id,
            {
                "status": "running",
                "started_at": utc_now_iso(),
                "error": None,
            },
        )

        try:
            run_record = self._run_store.get_run(run_id) or {}
            original_filename = run_record.get("filename")

            fits_summary = self._extract_fits_summary(
                fits_path,
                source_filename=original_filename,
            )
            preview_summary = self._render_fits_preview(run_id, fits_path)
            gaia_summary = self._query_gaia_catalog(fits_summary, fits_path)
            streak_summary = self._detect_streaks(fits_path)

            if preview_summary.get("generated"):
                fits_summary["preview_image_path"] = preview_summary.get(
                    "preview_image_path",
                )

            result = {
                "fits": fits_summary,
                "gaia_dr3": gaia_summary,
                "astride": streak_summary,
                "pipeline_note": (
                    "Prototype implementation. Scientific validation, threshold "
                    "tuning and post-processing are pending."
                ),
            }

            self._run_store.update_run(
                run_id,
                {
                    "status": "completed",
                    "finished_at": utc_now_iso(),
                    "result": result,
                    "error": None,
                },
            )
        except Exception as error:  # noqa: BLE001
            self._run_store.update_run(
                run_id,
                {
                    "status": "failed",
                    "finished_at": utc_now_iso(),
                    "error": str(error),
                },
            )

    def _render_fits_preview(self, run_id: str, fits_path: Path) -> dict[str, Any]:
        return self.render_fits_preview_with_stretch(
            run_id,
            fits_path,
            self.PREVIEW_STRETCH_LINEAR_ZSCALE,
            self.PREVIEW_COLORMAP_GRAY,
            1.0,
        )

    def render_fits_preview_with_stretch(
        self,
        run_id: str,
        fits_path: Path,
        stretch_mode: str,
        colormap: str,
        gamma: float,
    ) -> dict[str, Any]:
        try:
            import numpy as np
            from astropy.io import fits
            from astropy.visualization import ZScaleInterval
            from PIL import Image
        except ImportError:
            return {
                "generated": False,
                "reason": "numpy, astropy or pillow are not available.",
            }

        if stretch_mode not in self.PREVIEW_STRETCH_MODES:
            return {
                "generated": False,
                "reason": (
                    "Unsupported preview stretch mode. "
                    f"Use one of: {sorted(self.PREVIEW_STRETCH_MODES)}"
                ),
            }

        if colormap not in self.PREVIEW_COLORMAP_MODES:
            return {
                "generated": False,
                "reason": (
                    "Unsupported preview colormap. "
                    f"Use one of: {sorted(self.PREVIEW_COLORMAP_MODES)}"
                ),
            }

        if not math.isfinite(gamma) or gamma <= 0:
            return {
                "generated": False,
                "reason": "Gamma must be a finite value greater than zero.",
            }

        with fits.open(fits_path) as hdul:
            data = hdul[0].data

        if data is None:
            return {
                "generated": False,
                "reason": "FITS file has no image payload.",
            }

        image_data = np.squeeze(data)
        if image_data.ndim != 2:
            return {
                "generated": False,
                "reason": "FITS payload is not a 2D frame after squeeze.",
            }

        finite_mask = np.isfinite(image_data)
        if not finite_mask.any():
            return {
                "generated": False,
                "reason": "FITS payload has no finite values.",
            }

        # DS9-like display defaults are closer to a zscale interval with linear mapping.
        valid_pixels = image_data[finite_mask]
        zscale = ZScaleInterval()
        low, high = zscale.get_limits(valid_pixels)
        if high <= low:
            low = float(np.percentile(valid_pixels, 5))
            high = float(np.percentile(valid_pixels, 95))
            if high <= low:
                high = low + 1e-6

        clipped = np.clip(image_data, low, high)
        normalized = (clipped - low) / (high - low)

        if stretch_mode == self.PREVIEW_STRETCH_HISTEQ:
            finite_values = normalized[finite_mask]
            bins = 1024
            histogram, bin_edges = np.histogram(
                finite_values,
                bins=bins,
                range=(0.0, 1.0),
            )
            cdf = histogram.cumsum().astype(np.float64)
            if cdf[-1] > 0:
                cdf /= cdf[-1]
                normalized = np.interp(normalized, bin_edges[:-1], cdf)

        normalized = np.clip(normalized, 0.0, 1.0)
        if gamma != 1.0:
            normalized = np.power(normalized, 1.0 / gamma)
            normalized = np.clip(normalized, 0.0, 1.0)
        normalized[~finite_mask] = 0.0
        uint8_image = np.uint8(np.round(normalized * 255))

        gamma_code = f"{gamma:.3f}".replace(".", "p")
        if (
            stretch_mode == self.PREVIEW_STRETCH_LINEAR_ZSCALE
            and colormap == self.PREVIEW_COLORMAP_GRAY
            and gamma_code == "1p000"
        ):
            preview_filename = f"{run_id}.png"
        else:
            preview_filename = (
                f"{run_id}_{stretch_mode}_{colormap}_g{gamma_code}.png"
            )

        preview_path = self._run_store.previews_dir / preview_filename

        if not preview_path.exists():
            if colormap == self.PREVIEW_COLORMAP_GRAY:
                Image.fromarray(uint8_image, mode="L").save(preview_path, format="PNG")
            else:
                lut_x = np.array([0.0, 0.4, 0.75, 1.0])
                lut_r = np.array([0.0, 220.0, 255.0, 255.0])
                lut_g = np.array([0.0, 0.0, 220.0, 255.0])
                lut_b = np.array([0.0, 0.0, 0.0, 255.0])
                lut_domain = np.linspace(0.0, 1.0, 256)
                lut_red = np.interp(lut_domain, lut_x, lut_r).astype(np.uint8)
                lut_green = np.interp(lut_domain, lut_x, lut_g).astype(np.uint8)
                lut_blue = np.interp(lut_domain, lut_x, lut_b).astype(np.uint8)

                rgb_image = np.stack(
                    [
                        lut_red[uint8_image],
                        lut_green[uint8_image],
                        lut_blue[uint8_image],
                    ],
                    axis=-1,
                )
                Image.fromarray(rgb_image, mode="RGB").save(preview_path, format="PNG")

        return {
            "generated": True,
            "preview_image_path": str(preview_path),
            "width_px": int(uint8_image.shape[1]),
            "height_px": int(uint8_image.shape[0]),
            "stretch_mode": stretch_mode,
            "colormap": colormap,
            "gamma": float(gamma),
        }

    @staticmethod
    def _read_header_string(
        header: Any,
        keys: list[str],
    ) -> str | None:
        for key in keys:
            raw_value = header.get(key)
            if raw_value is None:
                continue

            parsed = str(raw_value).strip()
            if parsed:
                return parsed

        return None

    @staticmethod
    def _collect_wcs_warnings(
        header: Any,
        wcs: Any,
        shape: list[int],
    ) -> list[str]:
        warnings: list[str] = []

        if not getattr(wcs, "has_celestial", False) or len(shape) < 2:
            return warnings

        frame_width = float(shape[-1])
        frame_height = float(shape[-2])

        crpix = getattr(wcs.wcs, "crpix", None)
        if crpix is not None and len(crpix) >= 2:
            crpix1 = float(crpix[0])
            crpix2 = float(crpix[1])
            if (
                math.isfinite(crpix1)
                and math.isfinite(crpix2)
                and (
                    crpix1 < -0.5
                    or crpix1 > (frame_width - 0.5)
                    or crpix2 < -0.5
                    or crpix2 > (frame_height - 0.5)
                )
            ):
                warnings.append(
                    "WCS metadata in the image appears inconsistent; Gaia star overlays may be misaligned."
                )

        if header.get("DATE-OBS") and header.get("MJD-OBS"):
            try:
                date_obs_value = str(header.get("DATE-OBS", "")).strip()
                if date_obs_value and len(date_obs_value) < 8:
                    warnings.append(
                        "Observation date metadata looks suspicious; verify the FITS header."
                    )
            except Exception:  # noqa: BLE001
                pass

        return warnings

    def _extract_fits_summary(
        self,
        fits_path: Path,
        source_filename: str | None = None,
    ) -> dict[str, Any]:
        try:
            from astropy.io import fits
            from astropy.wcs.utils import proj_plane_pixel_scales
            from astropy.wcs import WCS
        except ImportError:
            return {
                "file": str(fits_path),
                "parsed": False,
                "reason": "astropy is not available in runtime environment.",
            }

        with fits.open(fits_path) as hdul:
            image_hdu = hdul[0]
            data = image_hdu.data
            header = image_hdu.header

        telescope_name = self._read_header_string(
            header,
            ["TELESCOP", "OBSERVAT", "OBSERVATORY"],
        )
        instrument_name = self._read_header_string(
            header,
            ["INSTRUME", "DETECTOR", "DETNAM", "CAMERA", "SENSOR", "SENSORID"],
        )

        sensor_display_name = None
        if telescope_name and instrument_name:
            if telescope_name.lower() == instrument_name.lower():
                sensor_display_name = telescope_name
            else:
                sensor_display_name = f"{telescope_name} ({instrument_name})"
        else:
            sensor_display_name = telescope_name or instrument_name

        shape = list(data.shape) if data is not None else []

        wcs = WCS(header)
        has_wcs = wcs.has_celestial
        warnings = self._collect_wcs_warnings(header, wcs, shape)

        center_ra = None
        center_dec = None
        fov_width_deg = None
        fov_height_deg = None
        if has_wcs and len(shape) >= 2:
            center_x = shape[-1] / 2
            center_y = shape[-2] / 2
            center = wcs.pixel_to_world(center_x, center_y)
            center_ra = float(center.ra.deg)
            center_dec = float(center.dec.deg)

            pixel_scales_deg = proj_plane_pixel_scales(wcs.celestial)
            if len(pixel_scales_deg) >= 2:
                fov_width_deg = float(abs(pixel_scales_deg[0]) * shape[-1])
                fov_height_deg = float(abs(pixel_scales_deg[1]) * shape[-2])

        return {
            "file": str(fits_path),
            "source_filename": source_filename or fits_path.name,
            "parsed": True,
            "shape": shape,
            "has_wcs": has_wcs,
            "center_ra_deg": center_ra,
            "center_dec_deg": center_dec,
            "fov_width_deg": fov_width_deg,
            "fov_height_deg": fov_height_deg,
            "warnings": warnings,
            "telescope_name": telescope_name,
            "instrument_name": instrument_name,
            "sensor_display_name": sensor_display_name,
        }

    def _query_gaia_catalog(
        self,
        fits_summary: dict[str, Any],
        fits_path: Path,
    ) -> dict[str, Any]:
        shape = fits_summary.get("shape") or []
        if not fits_summary.get("parsed") or len(shape) < 2:
            return {
                "queried": False,
                "reason": "FITS summary unavailable.",
                "stars_count": 0,
            }

        image_width = float(shape[-1])
        image_height = float(shape[-2])
        return self.query_gaia_stars_for_viewport(
            fits_path=fits_path,
            viewport_x_px=0.0,
            viewport_y_px=0.0,
            viewport_width_px=image_width,
            viewport_height_px=image_height,
            magnitude_limit_g=self._gaia_mag_limit_default,
        )

    def query_gaia_stars_for_viewport(
        self,
        fits_path: Path,
        viewport_x_px: float,
        viewport_y_px: float,
        viewport_width_px: float,
        viewport_height_px: float,
        magnitude_limit_g: float,
    ) -> dict[str, Any]:
        warnings: list[str] = []

        try:
            from astropy import units as u
            from astropy.coordinates import SkyCoord
            from astropy.io import fits
            from astropy.wcs import WCS
            from astroquery.gaia import Gaia
        except ImportError:
            return {
                "queried": False,
                "reason": "astroquery or astropy units are not available.",
                "stars_count": 0,
                "warnings": warnings,
            }

        if not math.isfinite(magnitude_limit_g):
            magnitude_limit_g = self._gaia_mag_limit_default
            warnings.append("Invalid Gaia magnitude limit. Using default value.")

        if magnitude_limit_g > self._gaia_mag_limit_max:
            warnings.append(
                f"Gaia magnitude limit was clamped to {self._gaia_mag_limit_max:.1f}"
            )
            magnitude_limit_g = self._gaia_mag_limit_max

        if magnitude_limit_g < 6.0:
            warnings.append("Gaia magnitude limit was clamped to 6.0")
            magnitude_limit_g = 6.0

        try:
            with fits.open(fits_path) as hdul:
                image_hdu = hdul[0]
                data = image_hdu.data
                wcs = WCS(image_hdu.header)

            if data is None:
                return {
                    "queried": False,
                    "reason": "FITS payload is unavailable for Gaia query.",
                    "stars_count": 0,
                    "warnings": warnings,
                }

            image_shape = list(data.shape)
            if len(image_shape) < 2:
                return {
                    "queried": False,
                    "reason": "FITS payload is not a 2D frame.",
                    "stars_count": 0,
                    "warnings": warnings,
                }

            if not wcs.has_celestial:
                return {
                    "queried": False,
                    "reason": "FITS WCS does not provide celestial coordinates.",
                    "stars_count": 0,
                    "warnings": warnings,
                }

            frame_width = float(image_shape[-1])
            frame_height = float(image_shape[-2])

            if (
                not math.isfinite(viewport_x_px)
                or not math.isfinite(viewport_y_px)
                or not math.isfinite(viewport_width_px)
                or not math.isfinite(viewport_height_px)
            ):
                return {
                    "queried": False,
                    "reason": "Viewport values must be finite numeric values.",
                    "stars_count": 0,
                    "warnings": warnings,
                }

            if viewport_width_px <= 0 or viewport_height_px <= 0:
                return {
                    "queried": False,
                    "reason": "Viewport width and height must be greater than zero.",
                    "stars_count": 0,
                    "warnings": warnings,
                }

            x_min = max(0.0, viewport_x_px)
            y_min = max(0.0, viewport_y_px)
            x_max = min(frame_width, viewport_x_px + viewport_width_px)
            y_max = min(frame_height, viewport_y_px + viewport_height_px)

            if x_max <= x_min or y_max <= y_min:
                return {
                    "queried": False,
                    "reason": "Viewport is outside frame boundaries.",
                    "stars_count": 0,
                    "warnings": warnings,
                }

            viewport_center_x = x_min + ((x_max - x_min) / 2.0)
            viewport_center_y = y_min + ((y_max - y_min) / 2.0)
            center_world = wcs.pixel_to_world(viewport_center_x, viewport_center_y)
            center_coord = SkyCoord(
                ra=float(center_world.ra.deg) * u.deg,
                dec=float(center_world.dec.deg) * u.deg,
                frame="icrs",
            )

            corner_pixels = [
                (x_min, y_min),
                (x_max, y_min),
                (x_min, y_max),
                (x_max, y_max),
            ]

            corner_separations_deg: list[float] = []
            corner_world_coords: list[Any] = []
            for x_corner, y_corner in corner_pixels:
                corner_world = wcs.pixel_to_world(x_corner, y_corner)
                corner_world_coords.append(corner_world)
                separation_deg = float(center_coord.separation(corner_world).deg)
                if math.isfinite(separation_deg):
                    corner_separations_deg.append(separation_deg)

            if not corner_separations_deg:
                return {
                    "queried": False,
                    "reason": "Could not derive Gaia cone radius from viewport.",
                    "stars_count": 0,
                    "warnings": warnings,
                }

            radius_deg = max(corner_separations_deg) * 1.02
            adql_query = (
                "SELECT "
                f"TOP {self._gaia_row_limit} "
                "source_id, ra, dec, phot_g_mean_mag "
                "FROM gaiadr3.gaia_source "
                "WHERE 1 = CONTAINS(" 
                "POINT('ICRS', ra, dec), "
                f"CIRCLE('ICRS', {center_coord.ra.deg:.10f}, {center_coord.dec.deg:.10f}, {radius_deg:.10f})"
                ") "
                f"AND phot_g_mean_mag <= {magnitude_limit_g:.3f} "
                "ORDER BY random_index"
            )

            job = Gaia.launch_job_async(adql_query)
            table = job.get_results()

            raw_count = int(len(table))
            if raw_count >= self._gaia_row_limit:
                warnings.append(
                    "Gaia result reached row limit and may be truncated."
                )

            stars_overlay: list[dict[str, Any]] = []
            viewport_width = x_max - x_min
            viewport_height = y_max - y_min
            for index, row in enumerate(table, start=1):
                ra_value = float(row["ra"])
                dec_value = float(row["dec"])
                x_coord, y_coord = wcs.world_to_pixel_values(ra_value, dec_value)
                x_value = float(x_coord)
                y_value = float(y_coord)
                if (
                    not math.isfinite(x_value)
                    or not math.isfinite(y_value)
                    or x_value < x_min
                    or y_value < y_min
                    or x_value > x_max
                    or y_value > y_max
                ):
                    continue

                star_overlay = {
                    "star_id": f"gaia-{index}",
                    "x_px": x_value,
                    "y_px": y_value,
                    "ra_deg": ra_value,
                    "dec_deg": dec_value,
                }

                source_id = row["source_id"] if "source_id" in table.colnames else None
                if source_id is not None:
                    source_id_value = str(source_id)
                    star_overlay["source_id"] = source_id_value
                    star_overlay["display_name"] = f"Gaia DR3 {source_id_value}"

                g_mag = row["phot_g_mean_mag"] if "phot_g_mean_mag" in table.colnames else None
                if g_mag is not None:
                    g_mag_value = float(g_mag)
                    if math.isfinite(g_mag_value):
                        star_overlay["g_mag"] = g_mag_value

                if "display_name" not in star_overlay:
                    star_overlay["display_name"] = star_overlay["star_id"]

                stars_overlay.append(star_overlay)

            stars_overlay.sort(
                key=lambda star: star.get("g_mag", float("inf"))
            )

            if len(stars_overlay) > self._gaia_overlay_hard_cap:
                warnings.append(
                    "Gaia overlay was capped for dashboard rendering performance."
                )
                stars_overlay = stars_overlay[: self._gaia_overlay_hard_cap]

            fov_width_deg = None
            fov_height_deg = None
            try:
                top_left = corner_world_coords[0]
                top_right = corner_world_coords[1]
                bottom_left = corner_world_coords[2]
                fov_width_deg = float(top_left.separation(top_right).deg)
                fov_height_deg = float(top_left.separation(bottom_left).deg)
            except Exception:  # noqa: BLE001
                pass

            return {
                "queried": True,
                "stars_count": len(stars_overlay),
                "stars_count_raw": raw_count,
                "radius_deg": float(radius_deg),
                "row_limit": self._gaia_row_limit,
                "magnitude_limit_g": float(magnitude_limit_g),
                "stars_overlay": stars_overlay,
                "stars_overlay_count": len(stars_overlay),
                "viewport": {
                    "x_min_px": float(x_min),
                    "y_min_px": float(y_min),
                    "x_max_px": float(x_max),
                    "y_max_px": float(y_max),
                    "width_px": float(viewport_width),
                    "height_px": float(viewport_height),
                    "fov_width_deg": fov_width_deg,
                    "fov_height_deg": fov_height_deg,
                },
                "warnings": warnings,
                "note": "Gaia DR3 query uses current viewport FOV and magnitude limit.",
            }
        except Exception as error:  # noqa: BLE001
            return {
                "queried": False,
                "reason": f"Gaia query failed: {error}",
                "stars_count": 0,
                "warnings": warnings,
            }

    def _detect_streaks(self, fits_path: Path) -> dict[str, Any]:
        wcs = None
        has_celestial_wcs = False
        try:
            from astropy.io import fits
            from astropy.wcs import WCS

            with fits.open(fits_path) as hdul:
                wcs = WCS(hdul[0].header)
                has_celestial_wcs = bool(wcs.has_celestial)
        except Exception:  # noqa: BLE001
            wcs = None
            has_celestial_wcs = False

        streak_class = self._load_astride_streak_class()
        if streak_class is None:
            return {
                "ran": False,
                "reason": "astride is not available yet in this environment.",
                "candidates": [],
                "candidates_count": 0,
            }

        try:
            detector = streak_class(str(fits_path))
            detector.detect()
            streaks = getattr(detector, "streaks", [])
            candidates = []
            for index, streak in enumerate(streaks, start=1):
                slope_value = streak.get("slope") if isinstance(streak, dict) else getattr(streak, "slope", None)
                intercept_value = (
                    streak.get("intercept") if isinstance(streak, dict) else getattr(streak, "intercept", None)
                )
                shape_factor_value = (
                    streak.get("shape_factor") if isinstance(streak, dict) else getattr(streak, "shape_factor", None)
                )

                candidate: dict[str, Any] = {
                    "candidate_id": f"raw-{index}",
                    "classification": "pending",
                    "slope": float(slope_value) if slope_value is not None else None,
                    "intercept": float(intercept_value) if intercept_value is not None else None,
                    "detection_score": (
                        float(shape_factor_value) if shape_factor_value is not None else None
                    ),
                }

                bbox = self._extract_streak_bbox(streak)
                if bbox is not None:
                    candidate["bbox_px"] = bbox

                candidates.append(candidate)

            merged_candidates = self._merge_colinear_candidates(candidates)
            for index, candidate in enumerate(merged_candidates, start=1):
                candidate["candidate_id"] = f"cand-{index}"

                bbox = candidate.get("bbox_px")
                if bbox is not None and has_celestial_wcs and wcs is not None:
                    center_x = bbox["x_min"] + (bbox["width"] / 2.0)
                    center_y = bbox["y_min"] + (bbox["height"] / 2.0)
                    try:
                        sky_coord = wcs.pixel_to_world(center_x, center_y)
                        candidate["center_ra_deg"] = float(sky_coord.ra.deg)
                        candidate["center_dec_deg"] = float(sky_coord.dec.deg)
                    except Exception:  # noqa: BLE001
                        pass

            return {
                "ran": True,
                "candidates_count": len(merged_candidates),
                "candidates": merged_candidates,
            }
        except Exception as error:  # noqa: BLE001
            return {
                "ran": False,
                "reason": f"ASTRiDE processing failed: {error}",
                "candidates": [],
                "candidates_count": 0,
            }

    def _load_astride_streak_class(self) -> Any | None:
        try:
            from astride import Streak
            return Streak
        except ImportError:
            pass

        # Compatibility shim for newer photutils where Background2D moved
        # from top-level namespace to photutils.background.
        try:
            import photutils
            import sys
            from photutils.background import Background2D, MedianBackground

            setattr(photutils, "Background2D", Background2D)
            setattr(photutils, "MedianBackground", MedianBackground)

            for module_name in list(sys.modules.keys()):
                if module_name == "astride" or module_name.startswith("astride."):
                    del sys.modules[module_name]

            from astride import Streak

            return Streak
        except Exception:  # noqa: BLE001
            return None

    def _extract_streak_bbox(self, streak: Any) -> dict[str, float] | None:
        if isinstance(streak, dict):
            x_min = streak.get("x_min")
            x_max = streak.get("x_max")
            y_min = streak.get("y_min")
            y_max = streak.get("y_max")
        else:
            x_min = getattr(streak, "x_min", None)
            x_max = getattr(streak, "x_max", None)
            y_min = getattr(streak, "y_min", None)
            y_max = getattr(streak, "y_max", None)

            if x_min is None:
                x_min = getattr(streak, "xmin", None)
            if x_max is None:
                x_max = getattr(streak, "xmax", None)
            if y_min is None:
                y_min = getattr(streak, "ymin", None)
            if y_max is None:
                y_max = getattr(streak, "ymax", None)

        if all(value is not None for value in (x_min, x_max, y_min, y_max)):
            width = float(x_max) - float(x_min)
            height = float(y_max) - float(y_min)
            if width > 0 and height > 0:
                return {
                    "x_min": float(x_min),
                    "y_min": float(y_min),
                    "x_max": float(x_max),
                    "y_max": float(y_max),
                    "width": width,
                    "height": height,
                }

        try:
            import numpy as np
        except ImportError:
            return None

        if isinstance(streak, dict):
            x_values = streak.get("x")
            y_values = streak.get("y")
        else:
            x_values = getattr(streak, "x", None)
            y_values = getattr(streak, "y", None)
        if x_values is None or y_values is None:
            return None

        x_array = np.asarray(x_values).flatten()
        y_array = np.asarray(y_values).flatten()
        if x_array.size == 0 or y_array.size == 0:
            return None

        valid_mask = np.isfinite(x_array) & np.isfinite(y_array)
        if not valid_mask.any():
            return None

        x_valid = x_array[valid_mask]
        y_valid = y_array[valid_mask]

        x_min_value = float(np.min(x_valid))
        x_max_value = float(np.max(x_valid))
        y_min_value = float(np.min(y_valid))
        y_max_value = float(np.max(y_valid))

        width = x_max_value - x_min_value
        height = y_max_value - y_min_value
        if width <= 0 or height <= 0:
            return None

        return {
            "x_min": x_min_value,
            "y_min": y_min_value,
            "x_max": x_max_value,
            "y_max": y_max_value,
            "width": width,
            "height": height,
        }

    def _merge_colinear_candidates(
        self,
        candidates: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if len(candidates) <= 1:
            return [dict(candidate) for candidate in candidates]

        parent = list(range(len(candidates)))

        def find(index: int) -> int:
            while parent[index] != index:
                parent[index] = parent[parent[index]]
                index = parent[index]
            return index

        def union(left: int, right: int) -> None:
            root_left = find(left)
            root_right = find(right)
            if root_left != root_right:
                parent[root_right] = root_left

        for left_index in range(len(candidates)):
            for right_index in range(left_index + 1, len(candidates)):
                if self._should_merge_streak_candidates(
                    candidates[left_index],
                    candidates[right_index],
                ):
                    union(left_index, right_index)

        grouped: dict[int, list[dict[str, Any]]] = {}
        for index, candidate in enumerate(candidates):
            root = find(index)
            grouped.setdefault(root, []).append(candidate)

        merged_candidates: list[dict[str, Any]] = []
        for group_candidates in grouped.values():
            merged_candidates.append(self._merge_candidate_group(group_candidates))

        def candidate_sort_key(candidate: dict[str, Any]) -> tuple[float, float]:
            bbox = candidate.get("bbox_px") or {}
            return (
                float(bbox.get("y_min", 0.0)),
                float(bbox.get("x_min", 0.0)),
            )

        merged_candidates.sort(key=candidate_sort_key)
        return merged_candidates

    def _should_merge_streak_candidates(
        self,
        left: dict[str, Any],
        right: dict[str, Any],
    ) -> bool:
        left_bbox = left.get("bbox_px")
        right_bbox = right.get("bbox_px")
        if not isinstance(left_bbox, dict) or not isinstance(right_bbox, dict):
            return False

        left_slope = left.get("slope")
        left_intercept = left.get("intercept")
        right_slope = right.get("slope")
        right_intercept = right.get("intercept")
        if not all(
            self._is_finite_number(value)
            for value in (left_slope, left_intercept, right_slope, right_intercept)
        ):
            return False

        angle_left = math.atan(float(left_slope))
        angle_right = math.atan(float(right_slope))
        angle_delta = abs(angle_left - angle_right)
        angle_delta = min(angle_delta, math.pi - angle_delta)
        if angle_delta > math.radians(self.STREAK_MERGE_MAX_ANGLE_DEG):
            return False

        left_center = self._bbox_center(left_bbox)
        right_center = self._bbox_center(right_bbox)
        if left_center is None or right_center is None:
            return False

        left_distance_to_right = self._point_to_line_distance(
            left_center[0],
            left_center[1],
            float(right_slope),
            float(right_intercept),
        )
        right_distance_to_left = self._point_to_line_distance(
            right_center[0],
            right_center[1],
            float(left_slope),
            float(left_intercept),
        )

        left_diag = math.hypot(float(left_bbox["width"]), float(left_bbox["height"]))
        right_diag = math.hypot(float(right_bbox["width"]), float(right_bbox["height"]))
        line_distance_limit = max(
            self.STREAK_MERGE_MIN_LINE_DISTANCE_PX,
            0.35 * min(left_diag, right_diag),
        )
        if max(left_distance_to_right, right_distance_to_left) > line_distance_limit:
            return False

        gap = self._bbox_gap_distance(left_bbox, right_bbox)
        gap_limit = max(
            self.STREAK_MERGE_MAX_GAP_PX,
            0.45 * ((left_diag + right_diag) / 2.0),
        )
        if gap > gap_limit:
            return False

        return True

    @staticmethod
    def _is_finite_number(value: Any) -> bool:
        return isinstance(value, (int, float)) and math.isfinite(float(value))

    @staticmethod
    def _bbox_center(bbox: dict[str, Any]) -> tuple[float, float] | None:
        try:
            center_x = float(bbox["x_min"]) + (float(bbox["width"]) / 2.0)
            center_y = float(bbox["y_min"]) + (float(bbox["height"]) / 2.0)
            return (center_x, center_y)
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _point_to_line_distance(
        point_x: float,
        point_y: float,
        slope: float,
        intercept: float,
    ) -> float:
        return abs((slope * point_x) - point_y + intercept) / math.sqrt((slope * slope) + 1.0)

    @staticmethod
    def _bbox_gap_distance(
        left_bbox: dict[str, Any],
        right_bbox: dict[str, Any],
    ) -> float:
        left_x_min = float(left_bbox["x_min"])
        left_x_max = float(left_bbox["x_max"])
        left_y_min = float(left_bbox["y_min"])
        left_y_max = float(left_bbox["y_max"])

        right_x_min = float(right_bbox["x_min"])
        right_x_max = float(right_bbox["x_max"])
        right_y_min = float(right_bbox["y_min"])
        right_y_max = float(right_bbox["y_max"])

        gap_x = max(0.0, max(right_x_min - left_x_max, left_x_min - right_x_max))
        gap_y = max(0.0, max(right_y_min - left_y_max, left_y_min - right_y_max))
        return math.hypot(gap_x, gap_y)

    def _merge_candidate_group(
        self,
        group_candidates: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if len(group_candidates) == 1:
            return dict(group_candidates[0])

        merged_candidate: dict[str, Any] = {
            "classification": "pending",
        }

        bbox_values = [
            candidate.get("bbox_px")
            for candidate in group_candidates
            if isinstance(candidate.get("bbox_px"), dict)
        ]
        if bbox_values:
            x_min = min(float(bbox["x_min"]) for bbox in bbox_values)
            y_min = min(float(bbox["y_min"]) for bbox in bbox_values)
            x_max = max(float(bbox["x_max"]) for bbox in bbox_values)
            y_max = max(float(bbox["y_max"]) for bbox in bbox_values)
            merged_candidate["bbox_px"] = {
                "x_min": x_min,
                "y_min": y_min,
                "x_max": x_max,
                "y_max": y_max,
                "width": x_max - x_min,
                "height": y_max - y_min,
            }

        weighted_slope = 0.0
        weighted_intercept = 0.0
        total_weight = 0.0
        for candidate in group_candidates:
            bbox = candidate.get("bbox_px") or {}
            slope = candidate.get("slope")
            intercept = candidate.get("intercept")
            if not all(self._is_finite_number(value) for value in (slope, intercept)):
                continue

            width = float(bbox.get("width", 0.0))
            height = float(bbox.get("height", 0.0))
            weight = max(1.0, math.hypot(width, height))
            weighted_slope += float(slope) * weight
            weighted_intercept += float(intercept) * weight
            total_weight += weight

        if total_weight > 0:
            merged_candidate["slope"] = weighted_slope / total_weight
            merged_candidate["intercept"] = weighted_intercept / total_weight
        else:
            merged_candidate["slope"] = None
            merged_candidate["intercept"] = None

        scores = [
            float(candidate["detection_score"])
            for candidate in group_candidates
            if self._is_finite_number(candidate.get("detection_score"))
        ]
        merged_candidate["detection_score"] = max(scores) if scores else None

        merged_candidate["merged_from"] = [
            str(candidate.get("candidate_id", ""))
            for candidate in group_candidates
            if candidate.get("candidate_id")
        ]

        return merged_candidate
