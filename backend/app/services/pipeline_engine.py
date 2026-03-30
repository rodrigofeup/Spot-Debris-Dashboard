from pathlib import Path
from typing import Any

from app.models.pipeline import utc_now_iso
from app.services.run_store import RunStore


class PipelineEngine:
    """Coordinates FITS parsing, Gaia DR3 query and streak detection."""

    def __init__(self, run_store: RunStore) -> None:
        self._run_store = run_store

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
            gaia_summary = self._query_gaia_catalog(fits_summary)
            streak_summary = self._detect_streaks(fits_path)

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

    def _extract_fits_summary(self, fits_path: Path) -> dict[str, Any]:
        try:
            from astropy.io import fits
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
        if has_wcs and len(shape) >= 2:
            center_x = shape[-1] / 2
            center_y = shape[-2] / 2
            center = wcs.pixel_to_world(center_x, center_y)
            center_ra = float(center.ra.deg)
            center_dec = float(center.dec.deg)

        return {
            "file": str(fits_path),
            "parsed": True,
            "shape": shape,
            "has_wcs": has_wcs,
            "center_ra_deg": center_ra,
            "center_dec_deg": center_dec,
        }

    def _query_gaia_catalog(self, fits_summary: dict[str, Any]) -> dict[str, Any]:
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
            from astroquery.gaia import Gaia
        except ImportError:
            return {
                "queried": False,
                "reason": "astroquery or astropy units are not available.",
                "stars_count": 0,
            }

        radius = 0.2 * u.deg
        center = SkyCoord(ra=center_ra * u.deg, dec=center_dec * u.deg, frame="icrs")

        try:
            job = Gaia.cone_search_async(center, radius=radius)
            table = job.get_results()
            return {
                "queried": True,
                "stars_count": int(len(table)),
                "radius_deg": float(radius.value),
                "note": "Gaia DR3 cone search completed.",
            }
        except Exception as error:  # noqa: BLE001
            return {
                "queried": False,
                "reason": f"Gaia query failed: {error}",
                "stars_count": 0,
            }

    def _detect_streaks(self, fits_path: Path) -> dict[str, Any]:
        try:
            from astride import Streak
        except ImportError:
            return {
                "ran": False,
                "reason": "astride is not available yet in this environment.",
                "candidates": [],
                "candidates_count": 0,
            }

        try:
            detector = Streak(str(fits_path))
            detector.detect()
            streaks = getattr(detector, "streaks", [])
            candidates = []
            for streak in streaks:
                candidates.append(
                    {
                        "slope": getattr(streak, "slope", None),
                        "intercept": getattr(streak, "intercept", None),
                    },
                )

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
