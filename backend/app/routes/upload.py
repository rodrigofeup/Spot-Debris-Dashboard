from pathlib import Path
from shutil import copyfileobj
from typing import Any

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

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
def get_pipeline_preview(run_id: str) -> FileResponse:
    """Get generated FITS preview image for a run."""
    run = run_store.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found.",
        )

    result = run.get("result") or {}
    fits_data = result.get("fits") or {}
    preview_image_path = fits_data.get("preview_image_path")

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
