"""Import additif depuis `.transcript`, toujours en lecture seule côté source."""

from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
from collections.abc import Iterator
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from ..domain.models import Engine, Job, JobSpec, JobStatus, Language
from .sqlite_store import V12Store


@dataclass(frozen=True, slots=True)
class LegacyInventory:
    root: Path
    database: Path | None
    settings: Path | None
    speaker_profiles: Path | None
    job_count: int


@dataclass(frozen=True, slots=True)
class LegacyMigrationReport:
    imported_jobs: int = 0
    skipped_jobs: int = 0
    failed_jobs: int = 0
    imported_artifacts: int = 0


class LegacyMigrator:
    def __init__(self, source_root: Path, target: V12Store) -> None:
        self.source_root = Path(source_root).resolve()
        self.target = target

    def inventory(self) -> LegacyInventory:
        database = self._existing("projects.db")
        settings = self._existing("settings.json")
        profiles = self._existing("speaker_profiles.json")
        count = 0
        if database:
            with _read_only_database(database) as legacy:
                table = legacy.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'"
                ).fetchone()
                if table:
                    count = int(legacy.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
        return LegacyInventory(self.source_root, database, settings, profiles, count)

    def migrate(self) -> LegacyMigrationReport:
        inventory = self.inventory()
        imported = skipped = failed = artifacts = 0
        if inventory.database:
            with _read_only_database(inventory.database) as legacy:
                rows = legacy.execute("SELECT id, payload, updated FROM jobs ORDER BY updated").fetchall()
                for row in rows:
                    try:
                        outcome = self._import_job(
                            source=inventory.database,
                            source_key=str(row[0]),
                            payload=json.loads(row[1]),
                            updated=float(row[2]),
                        )
                        if outcome:
                            imported += 1
                        else:
                            skipped += 1
                    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                        failed += 1
        for artifact in (inventory.settings, inventory.speaker_profiles):
            if artifact and self._import_artifact(artifact):
                artifacts += 1
        return LegacyMigrationReport(imported, skipped, failed, artifacts)

    def _import_job(
        self,
        *,
        source: Path,
        source_key: str,
        payload: dict[str, Any],
        updated: float,
    ) -> bool:
        source_id = str(source.resolve())
        with self.target.connect() as database:
            exists = database.execute(
                "SELECT 1 FROM legacy_imports WHERE source_path=? AND source_key=?",
                (source_id, source_key),
            ).fetchone()
            if exists:
                return False

        target_id = "legacy-" + hashlib.sha256(
            f"{source_id}\0{source_key}".encode("utf-8")
        ).hexdigest()[:24]
        job = Job(
            id=target_id,
            spec=_legacy_spec(payload),
            status=_legacy_status(payload.get("status")),
            progress=_bounded_progress(payload.get("progress", 0.0)),
            stage=str(payload.get("stage", "imported")),
            error=payload.get("error"),
            created_at=float(payload.get("created_at", updated)),
            updated_at=updated,
        )
        with self.target.connect() as database:
            database.execute("BEGIN IMMEDIATE")
            database.execute(
                """
                INSERT INTO jobs (
                    id, spec_json, status, progress, stage, error,
                    created_at, updated_at, legacy_payload
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    json.dumps(payload, ensure_ascii=False),
                ),
            )
            database.execute(
                "INSERT INTO legacy_imports(source_path, source_key, target_job_id) VALUES (?, ?, ?)",
                (source_id, source_key, target_id),
            )
        return True

    def _import_artifact(self, path: Path) -> bool:
        payload = path.read_text(encoding="utf-8")
        json.loads(payload)
        with self.target.connect() as database:
            cursor = database.execute(
                """
                INSERT OR IGNORE INTO legacy_artifacts(source_path, artifact_name, payload)
                VALUES (?, ?, ?)
                """,
                (str(path.resolve()), path.name, payload),
            )
        return cursor.rowcount > 0

    def _existing(self, name: str) -> Path | None:
        candidate = self.source_root / name
        return candidate if candidate.is_file() else None


@contextmanager
def _read_only_database(path: Path) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        yield connection
    finally:
        connection.close()


def _legacy_spec(payload: dict[str, Any]) -> JobSpec:
    language_raw = str(payload.get("language", "")).lower()
    # Une ancienne valeur auto ne déclenche jamais une nouvelle détection : elle
    # est marquée français par défaut uniquement pour rendre l'archive lisible.
    # L'UI future devra exiger une confirmation FR/EN avant toute reprise.
    language = Language.ENGLISH if language_raw in {"en", "english", "anglais"} else Language.FRENCH
    requires_confirmation = language_raw not in {
        "fr",
        "french",
        "français",
        "francais",
        "en",
        "english",
        "anglais",
    }
    engine_raw = str(payload.get("engine", "")).lower()
    engine = Engine.OPENAI_WHISPER if "openai" in engine_raw else Engine.FASTER_WHISPER
    exports = tuple(str(item).lower() for item in payload.get("exports", ["txt"]))
    if "txt" not in exports:
        exports = ("txt", *exports)
    return JobSpec(
        source=Path(str(payload.get("source", "legacy-source-missing"))),
        language=language,
        engine=engine,
        model=str(payload.get("model", "large-v3")),
        diarization=bool(payload.get("diarization", False)),
        word_timestamps=True,
        speaker_count=_legacy_speaker_count(payload.get("speaker_count")),
        second_pass=bool(payload.get("second_pass_enabled", True)),
        audio_enhancement=str(payload.get("audio_enhancement_mode", "auto-prudent")),
        stereo_mode=str(payload.get("stereo_mode", "auto")),
        exports=exports,
        output_dir=Path(payload["output_dir"]) if payload.get("output_dir") else None,
        vocabulary=tuple(payload.get("vocabulary", ())),
        context=str(payload.get("context", "")),
        participants=tuple(payload.get("participants", ())),
        requires_language_confirmation=requires_confirmation,
    )


def _legacy_speaker_count(value: Any) -> int | None:
    try:
        count = int(value)
    except (TypeError, ValueError):
        return None
    return count if 1 <= count <= 10 else None


def _bounded_progress(value: Any) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def _legacy_status(value: Any) -> JobStatus:
    normalized = str(value or "").lower()
    mapping = {
        "en attente": JobStatus.QUEUED,
        "préparation": JobStatus.PREPARING,
        "transcription": JobStatus.TRANSCRIBING,
        "séparation des voix": JobStatus.DIARIZING,
        "export": JobStatus.EXPORTING,
        "terminé": JobStatus.COMPLETED,
        "annulé": JobStatus.CANCELLED,
        "erreur": JobStatus.ERROR,
    }
    return mapping.get(normalized, JobStatus.ERROR)
