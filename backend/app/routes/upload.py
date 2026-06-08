import csv
import io
import json
import math
from pathlib import Path
from shutil import copyfileobj
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Body,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, Response

from app.services.pipeline_engine import PipelineEngine
from app.services.run_store import RunStore

router = APIRouter()

ALLOWED_EXTENSION = ".fits"
run_store = RunStore()
pipeline_engine = PipelineEngine(run_store)


@router.post("/uploads/fits")
async def upload_fits_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """Accept FITS file, create run_id and trigger background pipeline."""
    filename = file.filename or ""
    extension = Path(filename).suffix.lower()

    if extension != ALLOWED_EXTENSION:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please upload only .fits files.",
        )

    run = run_store.create_run(filename=filename, stored_path="")
    stored_file_path = run_store.uploads_dir / f"{run.run_id}_{filename}"

    with stored_file_path.open("wb") as output_file:
        copyfileobj(file.file, output_file)

    updated_run = run_store.update_run(
        run.run_id,
        {
            "stored_path": str(stored_file_path),
        },
    )

    background_tasks.add_task(
        pipeline_engine.process_run,
        run.run_id,
        stored_file_path,
    )

    return {
        "message": "FITS file accepted and queued for processing.",
        "run_id": run.run_id,
        "filename": filename,
        "status": updated_run["status"] if updated_run else "queued",
        "redirect_to": "/dashboard/main",
    }


@router.get("/runs")
def list_pipeline_runs() -> dict[str, list[dict[str, Any]]]:
    """List all pipeline runs for dashboard history view."""
    runs = run_store.list_runs()
    return {"runs": runs}


@router.delete("/runs")
def clear_pipeline_runs() -> dict[str, Any]:
    """Clear all stored runs and generated files from previous batches."""
    cleanup_summary = run_store.clear_all_runs()
    return {
        "message": "All previous runs were cleared.",
        **cleanup_summary,
    }


@router.get("/runs/{run_id}")
def get_pipeline_run(run_id: str) -> dict[str, Any]:
    """Get status metadata for a single run."""
    run = run_store.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found.",
        )
    return run


@router.get("/runs/{run_id}/result")
def get_pipeline_result(run_id: str) -> dict[str, Any]:
    """Get computed result payload for a completed run."""
    run = run_store.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found.",
        )
    return {
        "run_id": run_id,
        "status": run["status"],
        "result": run.get("result"),
        "error": run.get("error"),
    }


@router.get("/runs/{run_id}/preview")
def get_pipeline_preview(
    run_id: str,
    stretch: str = Query(PipelineEngine.PREVIEW_STRETCH_LINEAR_ZSCALE),
    colormap: str = Query(PipelineEngine.PREVIEW_COLORMAP_GRAY),
    gamma: float = Query(1.0),
) -> FileResponse:
    """Get generated FITS preview image for a run."""
    run = run_store.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found.",
        )

    if stretch not in PipelineEngine.PREVIEW_STRETCH_MODES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Unsupported stretch mode. "
                f"Use one of: {sorted(PipelineEngine.PREVIEW_STRETCH_MODES)}"
            ),
        )

    if colormap not in PipelineEngine.PREVIEW_COLORMAP_MODES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Unsupported colormap mode. "
                f"Use one of: {sorted(PipelineEngine.PREVIEW_COLORMAP_MODES)}"
            ),
        )

    if not math.isfinite(gamma) or gamma <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Gamma must be a finite value greater than zero.",
        )

    result = run.get("result") or {}
    fits_data = result.get("fits") or {}
    preview_image_path = fits_data.get("preview_image_path")

    if (
        stretch == PipelineEngine.PREVIEW_STRETCH_LINEAR_ZSCALE
        and colormap == PipelineEngine.PREVIEW_COLORMAP_GRAY
        and abs(gamma - 1.0) < 1e-9
    ):
        if not preview_image_path:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Preview image not available for this run.",
            )

        preview_path = Path(preview_image_path)
        if not preview_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Preview image file was not found on server.",
            )

        return FileResponse(path=preview_path, media_type="image/png")

    stored_path = run.get("stored_path")
    if not stored_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Stored FITS path is unavailable for this run.",
        )

    fits_path = Path(stored_path)
    if not fits_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored FITS file not found on server.",
        )

    preview_summary = pipeline_engine.render_fits_preview_with_stretch(
        run_id,
        fits_path,
        stretch,
        colormap,
        gamma,
    )
    if not preview_summary.get("generated"):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=preview_summary.get("reason", "Failed to generate FITS preview."),
        )

    preview_variant_path_raw = preview_summary.get("preview_image_path")
    if not preview_variant_path_raw:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Preview generation did not return a file path.",
        )

    preview_variant_path = Path(preview_variant_path_raw)
    if not preview_variant_path.exists():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Generated preview image file was not found on server.",
        )

    return FileResponse(path=preview_variant_path, media_type="image/png")


@router.get("/runs/{run_id}/cursor-coordinates")
def get_cursor_sky_coordinates(
    run_id: str,
    x_px: float = Query(...),
    y_px: float = Query(...),
) -> dict[str, Any]:
    """Convert FITS image pixel coordinates into celestial RA/DEC using WCS."""
    run = run_store.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found.",
        )

    stored_path = run.get("stored_path")
    if not stored_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Stored FITS path is unavailable for this run.",
        )

    fits_path = Path(stored_path)
    if not fits_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored FITS file not found on server.",
        )

    if not math.isfinite(x_px) or not math.isfinite(y_px):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="x_px and y_px must be finite numeric values.",
        )

    try:
        from astropy.io import fits
        from astropy.wcs import WCS
    except ImportError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Astropy runtime dependency missing: {error}",
        ) from error

    try:
        with fits.open(fits_path) as hdul:
            image_hdu = hdul[0]
            data = image_hdu.data
            wcs = WCS(image_hdu.header)

        if data is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="FITS payload is unavailable for this run.",
            )

        if not wcs.has_celestial:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="FITS WCS does not provide celestial coordinates.",
            )

        image_shape = list(data.shape)
        if len(image_shape) < 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="FITS payload is not a 2D frame.",
            )

        frame_width = float(image_shape[-1])
        frame_height = float(image_shape[-2])
        in_frame = 0 <= x_px < frame_width and 0 <= y_px < frame_height

        if not in_frame:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cursor pixel coordinates are outside frame boundaries.",
            )

        sky_coord = wcs.pixel_to_world(x_px, y_px)
        return {
            "run_id": run_id,
            "x_px": float(x_px),
            "y_px": float(y_px),
            "ra_deg": float(sky_coord.ra.deg),
            "dec_deg": float(sky_coord.dec.deg),
        }
    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to resolve WCS cursor coordinates: {error}",
        ) from error


@router.get("/runs/{run_id}/gaia-stars")
def get_gaia_stars_for_viewport(
    run_id: str,
    magnitude_limit_g: float = Query(15.5),
    x_px: float | None = Query(None),
    y_px: float | None = Query(None),
    width_px: float | None = Query(None),
    height_px: float | None = Query(None),
) -> dict[str, Any]:
    """Query Gaia DR3 for the current preview viewport using FOV and magnitude limit."""
    run = run_store.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found.",
        )

    if run.get("status") != "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Gaia viewport query is available only for completed runs.",
        )

    stored_path = run.get("stored_path")
    if not stored_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Stored FITS path is unavailable for this run.",
        )

    fits_path = Path(stored_path)
    if not fits_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored FITS file not found on server.",
        )

    fits_result = (run.get("result") or {}).get("fits") or {}
    shape = fits_result.get("shape") or []
    if len(shape) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="FITS shape is unavailable for viewport Gaia query.",
        )

    frame_width = float(shape[-1])
    frame_height = float(shape[-2])
    viewport_x_px = 0.0 if x_px is None else x_px
    viewport_y_px = 0.0 if y_px is None else y_px
    viewport_width_px = frame_width if width_px is None else width_px
    viewport_height_px = frame_height if height_px is None else height_px

    gaia_summary = pipeline_engine.query_gaia_stars_for_viewport(
        fits_path=fits_path,
        viewport_x_px=viewport_x_px,
        viewport_y_px=viewport_y_px,
        viewport_width_px=viewport_width_px,
        viewport_height_px=viewport_height_px,
        magnitude_limit_g=magnitude_limit_g,
    )
    return gaia_summary


@router.patch("/runs/{run_id}/candidates/{candidate_id}")
def classify_pipeline_candidate(
    run_id: str,
    candidate_id: str,
    classification: str = Body(..., embed=True),
) -> dict[str, Any]:
    """Set candidate classification status for human-in-the-loop validation."""
    if classification not in {"pending", "confirmed", "rejected"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="classification must be one of: pending, confirmed, rejected.",
        )

    run = run_store.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found.",
        )

    result = run.get("result")
    if not isinstance(result, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Run result is not available yet.",
        )

    astride_result = result.get("astride")
    if not isinstance(astride_result, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="ASTRiDE results are unavailable for this run.",
        )

    candidates = astride_result.get("candidates")
    if not isinstance(candidates, list):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No candidates are available for this run.",
        )

    updated = False
    for candidate in candidates:
        if candidate.get("candidate_id") == candidate_id:
            candidate["classification"] = classification
            updated = True
            break

    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Candidate not found.",
        )

    astride_result["candidates"] = candidates
    result["astride"] = astride_result
    run_store.update_run(run_id, {"result": result})

    return {
        "run_id": run_id,
        "candidate_id": candidate_id,
        "classification": classification,
    }


@router.get("/runs/{run_id}/report")
def export_pipeline_report(
    run_id: str,
    format: str = Query("json", pattern="^(json|csv)$"),
) -> Response:
    """Export run report for validated debris candidates."""
    run = run_store.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found.",
        )

    result = run.get("result") or {}
    astride_result = result.get("astride") or {}
    gaia_result = result.get("gaia_dr3") or {}
    candidates = astride_result.get("candidates") or []

    report_payload = {
        "run_id": run.get("run_id"),
        "filename": run.get("filename"),
        "status": run.get("status"),
        "created_at": run.get("created_at"),
        "finished_at": run.get("finished_at"),
        "gaia": {
            "stars_count": gaia_result.get("stars_count"),
            "stars_count_raw": gaia_result.get("stars_count_raw"),
            "radius_deg": gaia_result.get("radius_deg"),
            "magnitude_limit_g": gaia_result.get("magnitude_limit_g"),
        },
        "candidates": candidates,
    }

    if format == "json":
        report_json = json.dumps(report_payload, indent=2, ensure_ascii=True)
        return Response(
            content=report_json,
            media_type="application/json",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="spotdebris-report-{run_id}.json"'
                ),
            },
        )

    csv_headers = [
        "run_id",
        "filename",
        "status",
        "created_at",
        "finished_at",

        "candidate_id",
        "classification",
        "slope",
        "intercept",
        "x_min_px",
        "y_min_px",
        "x_max_px",
        "y_max_px",
        "width_px",
        "height_px",

        # FITS / scientific metadata (from result.fits)
        "fits_parsed",
        "fits_shape",
        "fits_has_wcs",
        "fits_center_ra_deg",
        "fits_center_dec_deg",
        "fits_fov_width_deg",
        "fits_fov_height_deg",
        "fits_warnings",
        "sensor_display_name",
        "telescope_name",
        "instrument_name",

        # Gaia summary
        "gaia_stars_count",
        "gaia_radius_deg",
        "gaia_magnitude_limit_g",
    ]

    fits_result = (result or {}).get("fits") or {}
    fits_parsed = bool(fits_result.get("parsed"))
    fits_shape = json.dumps(fits_result.get("shape") or [])
    fits_has_wcs = fits_result.get("has_wcs")
    fits_center_ra_deg = fits_result.get("center_ra_deg")
    fits_center_dec_deg = fits_result.get("center_dec_deg")
    fits_fov_width_deg = fits_result.get("fov_width_deg")
    fits_fov_height_deg = fits_result.get("fov_height_deg")
    fits_warnings = "; ".join(fits_result.get("warnings") or [])
    sensor_display_name = fits_result.get("sensor_display_name")
    telescope_name = fits_result.get("telescope_name")
    instrument_name = fits_result.get("instrument_name")

    gaia_stars_count = gaia_result.get("stars_count")
    gaia_radius_deg = gaia_result.get("radius_deg")
    gaia_magnitude_limit_g = gaia_result.get("magnitude_limit_g")

    csv_buffer = io.StringIO()
    csv_writer = csv.DictWriter(csv_buffer, fieldnames=csv_headers)
    csv_writer.writeheader()
    for candidate in candidates:
        bbox = candidate.get("bbox_px") or {}
        csv_writer.writerow(
            {
                "run_id": run_id,
                "filename": run.get("filename"),
                "status": run.get("status"),
                "created_at": run.get("created_at"),
                "finished_at": run.get("finished_at"),

                "candidate_id": candidate.get("candidate_id"),
                "classification": candidate.get("classification", "pending"),
                "slope": candidate.get("slope"),
                "intercept": candidate.get("intercept"),
                "x_min_px": bbox.get("x_min"),
                "y_min_px": bbox.get("y_min"),
                "x_max_px": bbox.get("x_max"),
                "y_max_px": bbox.get("y_max"),
                "width_px": bbox.get("width"),
                "height_px": bbox.get("height"),

                "fits_parsed": fits_parsed,
                "fits_shape": fits_shape,
                "fits_has_wcs": fits_has_wcs,
                "fits_center_ra_deg": fits_center_ra_deg,
                "fits_center_dec_deg": fits_center_dec_deg,
                "fits_fov_width_deg": fits_fov_width_deg,
                "fits_fov_height_deg": fits_fov_height_deg,
                "fits_warnings": fits_warnings,
                "sensor_display_name": sensor_display_name,
                "telescope_name": telescope_name,
                "instrument_name": instrument_name,

                "gaia_stars_count": gaia_stars_count,
                "gaia_radius_deg": gaia_radius_deg,
                "gaia_magnitude_limit_g": gaia_magnitude_limit_g,
            },
        )

    csv_content = csv_buffer.getvalue()
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="spotdebris-report-{run_id}.csv"',
        },
    )
