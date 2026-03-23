from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.upload import router as upload_router

app = FastAPI(
    title="SpotDebris API",
    description="Backend service for FITS upload and dashboard orchestration.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(upload_router, prefix="/api/v1", tags=["uploads"])


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    """Simple health endpoint for Docker and service checks."""
    return {"status": "ok"}
