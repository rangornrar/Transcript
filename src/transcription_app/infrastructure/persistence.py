"""SQLite minimal pour projets, checkpoints et reprise."""

import json
import sqlite3
from pathlib import Path
from typing import Any
from transcription_app.domain.models import TranscriptionJob


def _json_safe(value: Any) -> Any:
    """Convertit aussi les scalaires de bibliothèques numériques en types JSON natifs."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]

    # numpy.bool_, numpy.float32, etc. exposent item() sans imposer NumPy comme
    # dépendance de l'application.
    item = getattr(value, "item", None)
    if callable(item):
        return _json_safe(item())
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


class ProjectStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated REAL NOT NULL)"
            )

    def save_job(self, job: TranscriptionJob) -> None:
        import time

        with sqlite3.connect(self.path) as db:
            db.execute(
                "INSERT OR REPLACE INTO jobs VALUES (?, ?, ?)",
                (job.id, json.dumps(_json_safe(job.to_dict()), ensure_ascii=False), time.time()),
            )

    def load_job(self, job_id: str) -> TranscriptionJob | None:
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT payload FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return TranscriptionJob.from_dict(json.loads(row[0])) if row else None

    def list_jobs(self) -> list[TranscriptionJob]:
        return [job for job, _updated in self.list_jobs_with_updated()]

    def list_jobs_with_updated(self) -> list[tuple[TranscriptionJob, float]]:
        with sqlite3.connect(self.path) as db:
            rows = db.execute("SELECT payload, updated FROM jobs ORDER BY updated DESC").fetchall()
        return [
            (TranscriptionJob.from_dict(json.loads(payload)), float(updated))
            for payload, updated in rows
        ]
