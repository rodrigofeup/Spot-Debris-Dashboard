from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile, status

router = APIRouter()

ALLOWED_EXTENSION = ".fits"


@router.post("/uploads/fits")
async def upload_fits_file(file: UploadFile = File(...)) -> dict[str, str]:
    """Accept only FITS files and return a navigation target for the frontend."""
    filename = file.filename or ""
    extension = Path(filename).suffix.lower()

    if extension != ALLOWED_EXTENSION:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please upload only .fits files.",
        )

    # Prototype stage: file bytes are read to validate transfer only.
    await file.read()

    return {
        "message": "FITS file accepted. Pipeline is currently mocked.",
        "filename": filename,
        "redirect_to": "/dashboard/main",
    }
