"""Base SQLite propre à V12, indépendante des bases historiques."""

from __future__ import annotations

import json
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path
import sqlite3
from typing import Any

from ..domain.models import Job, JobSpec, JobStatus


SCHEMA_VERSION = 1


class V12Store:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA busy_timeout = 5000")
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self.connect() as database:
            database.execute("PRAGMA journal_mode = WAL")
            database.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    spec_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress REAL NOT NULL,
                    stage TEXT NOT NULL,
                    error TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    legacy_payload TEXT
                );
                CREATE TABLE IF NOT EXISTS legacy_imports (
                    source_path TEXT NOT NULL,
                    source_key TEXT NOT NULL,
                    target_job_id TEXT,
                    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (source_path, source_key)
                );
                CREATE TABLE IF NOT EXISTS legacy_artifacts (
                    source_path TEXT NOT NULL,
                    artifact_name TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (source_path, artifact_name)
                );
                CREATE TABLE IF NOT EXISTS job_results (
                    job_id TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
                    result_json TEXT NOT NULL,
                    saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            database.execute(
                "INSERT OR IGNORE INTO schema_migrations(version) VALUES (?)", (SCHEMA_VERSION,)
            )

    def save_job(self, job: Job, *, legacy_payload: dict[str, Any] | None = None) -> None:
        with self.connect() as database:
            database.execute(
                """
                INSERT INTO jobs (
                    id, spec_json, status, progress, stage, error,
                    created_at, updated_at, legacy_payload
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    spec_json=excluded.spec_json,
                    status=excluded.status,
                    progress=excluded.progress,
                    stage=excluded.stage,
                    error=excluded.error,
                    updated_at=excluded.updated_at,
                    legacy_payload=COALESCE(excluded.legacy_payload, jobs.legacy_payload)
                """,
                (
                    job.id,
                    json.dumps(job.spec.to_dict(), ensure_ascii=False),
                    job.status.value,
                    job.progress,
                    job.stage,
                    job.error,
                    job.created_at,
                    job.updated_at,
                    json.dumps(legacy_payload, ensure_ascii=False) if legacy_payload is not None else None,
                ),
            )

    def load_job(self, job_id: str) -> Job | None:
        with self.connect() as database:
            row = database.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            return None
        return Job(
            id=row["id"],
            spec=JobSpec.from_dict(json.loads(row["spec_json"])),
            status=JobStatus(row["status"]),
            progress=float(row["progress"]),
            stage=row["stage"],
            error=row["error"],
            created_at=float(row["created_at"]),
            updated_at=float(row["updated_at"]),
        )

    def list_jobs(self) -> list[Job]:
        with self.connect() as database:
            rows = database.execute("SELECT * FROM jobs ORDER BY updated_at DESC").fetchall()
        return [
            Job(
                id=row["id"],
                spec=JobSpec.from_dict(json.loads(row["spec_json"])),
                status=JobStatus(row["status"]),
                progress=float(row["progress"]),
                stage=row["stage"],
                error=row["error"],
                created_at=float(row["created_at"]),
                updated_at=float(row["updated_at"]),
            )
            for row in rows
        ]

    def save_result(self, job_id: str, result: dict[str, Any]) -> None:
        with self.connect() as database:
            database.execute(
                """
                INSERT INTO job_results(job_id, result_json) VALUES (?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    result_json=excluded.result_json,
                    saved_at=CURRENT_TIMESTAMP
                """,
                (job_id, json.dumps(result, ensure_ascii=False)),
            )

    def load_result(self, job_id: str) -> dict[str, Any] | None:
        with self.connect() as database:
            row = database.execute(
                "SELECT result_json FROM job_results WHERE job_id = ?", (job_id,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def load_legacy_payload(self, job_id: str) -> dict[str, Any] | None:
        with self.connect() as database:
            row = database.execute(
                "SELECT legacy_payload FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
        if not row or not row[0]:
            return None
        try:
            payload = json.loads(row[0])
        except json.JSONDecodeError:
            return None
        return payload if isinstance(payload, dict) else None
