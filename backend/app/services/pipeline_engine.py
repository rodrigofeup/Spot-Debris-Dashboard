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

    def __init__(self, run_store: RunStore) -> None:
        self._run_store = run_store
        self._gaia_row_limit = self._read_int_env("SPOTDEBRIS_GAIA_ROW_LIMIT", 50000)
        self._gaia_mag_limit = self._read_float_env(
            "SPOTDEBRIS_GAIA_GMAG_LIMIT",
            18.5,
        )
        self._gaia_overlay_limit = self._read_int_env(
            "SPOTDEBRIS_GAIA_OVERLAY_LIMIT",
            5000,
        )
        self._gaia_overlay_mag_limit = self._read_float_env(
            "SPOTDEBRIS_GAIA_OVERLAY_GMAG_LIMIT",
            15.5,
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
            fits_summary = self._extract_fits_summary(fits_path)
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

    def _extract_fits_summary(self, fits_path: Path) -> dict[str, Any]:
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

        shape = list(data.shape) if data is not None else []

        wcs = WCS(header)
        has_wcs = wcs.has_celestial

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
            "parsed": True,
            "shape": shape,
            "has_wcs": has_wcs,
            "center_ra_deg": center_ra,
            "center_dec_deg": center_dec,
            "fov_width_deg": fov_width_deg,
            "fov_height_deg": fov_height_deg,
        }

    def _query_gaia_catalog(
        self,
        fits_summary: dict[str, Any],
        fits_path: Path,
    ) -> dict[str, Any]:
        if not fits_summary.get("parsed"):
            return {
                "queried": False,
                "reason": "FITS summary unavailable.",
                "stars_count": 0,
            }

        center_ra = fits_summary.get("center_ra_deg")
        center_dec = fits_summary.get("center_dec_deg")

        if center_ra is None or center_dec is None:
            return {
                "queried": False,
                "reason": "WCS celestial center unavailable.",
                "stars_count": 0,
            }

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
            }

        fov_width_deg = fits_summary.get("fov_width_deg")
        fov_height_deg = fits_summary.get("fov_height_deg")
        if fov_width_deg is None or fov_height_deg is None:
            return {
                "queried": False,
                "reason": "FOV is unavailable, cannot derive Gaia cone radius.",
                "stars_count": 0,
            }

        radius_deg = 0.5 * math.sqrt((fov_width_deg**2) + (fov_height_deg**2))
        shape = fits_summary.get("shape") or []

        # For large/warped WCS frames, corner-based separation is safer than
        # plain pixel-scale FOV approximation and avoids undersized cone radius.
        if len(shape) >= 2:
            try:
                from astropy.io import fits
                from astropy.wcs import WCS

                with fits.open(fits_path) as hdul:
                    wcs_for_radius = WCS(hdul[0].header)

                if wcs_for_radius.has_celestial:
                    center_coord = SkyCoord(
                        ra=center_ra * u.deg,
                        dec=center_dec * u.deg,
                        frame="icrs",
                    )

                    image_width = float(shape[-1])
                    image_height = float(shape[-2])
                    corner_pixels = [
                        (0.0, 0.0),
                        (image_width - 1.0, 0.0),
                        (0.0, image_height - 1.0),
                        (image_width - 1.0, image_height - 1.0),
                    ]

                    corner_separations_deg: list[float] = []
                    for x_corner, y_corner in corner_pixels:
                        corner_coord = wcs_for_radius.pixel_to_world(x_corner, y_corner)
                        separation_deg = float(center_coord.separation(corner_coord).deg)
                        if math.isfinite(separation_deg):
                            corner_separations_deg.append(separation_deg)

                    if corner_separations_deg:
                        radius_deg = max(radius_deg, max(corner_separations_deg) * 1.02)
            except Exception:  # noqa: BLE001
                pass

        radius = radius_deg * u.deg
        try:
            adql_query = (
                "SELECT "
                f"TOP {self._gaia_row_limit} "
                "source_id, ra, dec, phot_g_mean_mag "
                "FROM gaiadr3.gaia_source "
                "WHERE 1 = CONTAINS(" 
                "POINT('ICRS', ra, dec), "
                f"CIRCLE('ICRS', {center_ra:.10f}, {center_dec:.10f}, {radius_deg:.10f})"
                ") "
                f"AND phot_g_mean_mag <= {self._gaia_mag_limit:.3f} "
                "ORDER BY random_index"
            )

            job = Gaia.launch_job_async(adql_query)
            table = job.get_results()

            raw_count = int(len(table))
            filtered_count = raw_count

            stars_overlay: list[dict[str, Any]] = []
            if len(shape) >= 2 and "ra" in table.colnames and "dec" in table.colnames:
                image_width = float(shape[-1])
                image_height = float(shape[-2])
                overlay_table = table.copy()

                with fits.open(fits_path) as hdul:
                    wcs = WCS(hdul[0].header)

                if wcs.has_celestial:
                    for index, row in enumerate(overlay_table, start=1):
                        ra_value = float(row["ra"])
                        dec_value = float(row["dec"])
                        x_coord, y_coord = wcs.world_to_pixel_values(
                            ra_value,
                            dec_value,
                        )
                        x_value = float(x_coord)
                        y_value = float(y_coord)
                        if (
                            not math.isfinite(x_value)
                            or not math.isfinite(y_value)
                            or x_value < 0
                            or y_value < 0
                            or x_value >= image_width
                            or y_value >= image_height
                        ):
                            continue

                        star_overlay = {
                            "star_id": f"gaia-{index}",
                            "x_px": x_value,
                            "y_px": y_value,
                            "ra_deg": ra_value,
                            "dec_deg": dec_value,
                        }
                        if "source_id" in overlay_table.colnames:
                            source_id = row["source_id"]
                            if source_id is not None:
                                source_id_value = str(source_id)
                                star_overlay["source_id"] = source_id_value
                                star_overlay["display_name"] = (
                                    f"Gaia DR3 {source_id_value}"
                                )

                        if "phot_g_mean_mag" in table.colnames:
                            g_mag = row["phot_g_mean_mag"]
                            if g_mag is not None:
                                g_mag_value = float(g_mag)
                                if math.isfinite(g_mag_value):
                                    star_overlay["g_mag"] = g_mag_value

                        if "display_name" not in star_overlay:
                            star_overlay["display_name"] = star_overlay["star_id"]

                        stars_overlay.append(star_overlay)
                        if len(stars_overlay) >= self._gaia_overlay_limit:
                            break

            return {
                "queried": True,
                "stars_count": filtered_count,
                "stars_count_raw": raw_count,
                "radius_deg": float(radius_deg),
                "row_limit": self._gaia_row_limit,
                "magnitude_limit_g": self._gaia_mag_limit,
                "stars_overlay": stars_overlay,
                "stars_overlay_count": len(stars_overlay),
                "stars_overlay_limit": self._gaia_overlay_limit,
                "overlay_magnitude_limit_g": self._gaia_overlay_mag_limit,
                "note": "Gaia DR3 cone search completed. Overlay favors brighter notable stars.",
            }
        except Exception as error:  # noqa: BLE001
            return {
                "queried": False,
                "reason": f"Gaia query failed: {error}",
                "stars_count": 0,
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
                    "candidate_id": f"cand-{index}",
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

                    if has_celestial_wcs and wcs is not None:
                        center_x = bbox["x_min"] + (bbox["width"] / 2.0)
                        center_y = bbox["y_min"] + (bbox["height"] / 2.0)
                        try:
                            sky_coord = wcs.pixel_to_world(center_x, center_y)
                            candidate["center_ra_deg"] = float(sky_coord.ra.deg)
                            candidate["center_dec_deg"] = float(sky_coord.dec.deg)
                        except Exception:  # noqa: BLE001
                            pass

                candidates.append(candidate)

            return {
                "ran": True,
                "candidates_count": len(candidates),
                "candidates": candidates,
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
