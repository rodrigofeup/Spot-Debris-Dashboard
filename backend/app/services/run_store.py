import json
import os
from pathlib import Path
from threading import Lock
from typing import Any

from app.models.pipeline import PipelineRun, generate_run_id, utc_now_iso


class RunStore:
    """Persistent run store using JSON files for thesis prototype stage."""

    def __init__(self) -> None:
        base_dir = Path(os.getenv("SPOTDEBRIS_DATA_DIR", "data")).resolve()
        self._uploads_dir = base_dir / "uploads"
        self._previews_dir = base_dir / "previews"
        self._runs_dir = base_dir / "runs"
        self._runs_index_path = self._runs_dir / "index.json"
        self._lock = Lock()

        self._uploads_dir.mkdir(parents=True, exist_ok=True)
        self._previews_dir.mkdir(parents=True, exist_ok=True)
        self._runs_dir.mkdir(parents=True, exist_ok=True)

        if not self._runs_index_path.exists():
            self._runs_index_path.write_text("[]", encoding="utf-8")

    @property
    def uploads_dir(self) -> Path:
        return self._uploads_dir

    @property
    def previews_dir(self) -> Path:
        return self._previews_dir

    def create_run(self, filename: str, stored_path: str) -> PipelineRun:
        run = PipelineRun(
            run_id=generate_run_id(),
            filename=filename,
            stored_path=stored_path,
            status="queued",
            created_at=utc_now_iso(),
        )
        runs = self._read_runs_index()
        runs.insert(0, run.to_dict())
        self._write_runs_index(runs)
        return run

    def list_runs(self) -> list[dict[str, Any]]:
        return self._read_runs_index()

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        for run in self._read_runs_index():
            if run["run_id"] == run_id:
                return run
        return None

    def update_run(self, run_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        runs = self._read_runs_index()
        for index, run in enumerate(runs):
            if run["run_id"] == run_id:
                updated = {**run, **patch}
                runs[index] = updated
                self._write_runs_index(runs)
                return updated
        return None

    def clear_all_runs(self) -> dict[str, int]:
        runs = self._read_runs_index()
        cleared_runs = len(runs)
        self._write_runs_index([])

        deleted_upload_files = self._delete_files_in_directory(self._uploads_dir)
        deleted_preview_files = self._delete_files_in_directory(self._previews_dir)

        return {
            "cleared_runs": cleared_runs,
            "deleted_upload_files": deleted_upload_files,
            "deleted_preview_files": deleted_preview_files,
        }

    def _read_runs_index(self) -> list[dict[str, Any]]:
        with self._lock:
            content = self._runs_index_path.read_text(encoding="utf-8")
        return json.loads(content)

    def _write_runs_index(self, runs: list[dict[str, Any]]) -> None:
        with self._lock:
            self._runs_index_path.write_text(
                json.dumps(runs, indent=2, ensure_ascii=True),
                encoding="utf-8",
            )

    @staticmethod
    def _delete_files_in_directory(directory: Path) -> int:
        deleted_count = 0
        for child in directory.iterdir():
            if child.is_file():
                child.unlink(missing_ok=True)
                deleted_count += 1
        return deleted_count
