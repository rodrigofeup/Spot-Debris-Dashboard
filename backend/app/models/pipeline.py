from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


@dataclass(slots=True)
class PipelineRun:
    run_id: str
    filename: str
    stored_path: str
    status: str
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    result: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "filename": self.filename,
            "stored_path": self.stored_path,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "error": self.error,
            "result": self.result,
        }


@dataclass(slots=True)
class RunCollection:
    runs: list[PipelineRun] = field(default_factory=list)

    def to_list(self) -> list[dict[str, Any]]:
        return [run.to_dict() for run in self.runs]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def generate_run_id() -> str:
    return f"run-{uuid4().hex[:12]}"
