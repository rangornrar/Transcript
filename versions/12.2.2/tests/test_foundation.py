from __future__ import annotations

from dataclasses import FrozenInstanceError
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from transcript_v12.config import AppConfig, ConfigStore
from transcript_v12.domain.models import Job, JobSpec, Language
from transcript_v12.models.registry import ModelManager, ModelSource
from transcript_v12.paths import resolve_paths
from transcript_v12.persistence import LegacyMigrator, V12Store


class PathAndConfigTests(unittest.TestCase):
    def test_override_keeps_runtime_data_outside_code(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            paths = resolve_paths({"TRANSCRIPTPRO_HOME": str(root)})
            self.assertEqual(paths.database, root / "data" / "projects-v12.db")
            paths.ensure_runtime_dirs()
            self.assertTrue(paths.models_dir.is_dir())

    def test_config_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            store = ConfigStore(Path(raw) / "settings.json")
            expected = AppConfig(language="en", default_exports=("txt", "csv"))
            store.save(expected)
            self.assertEqual(store.load(), expected)


class DomainTests(unittest.TestCase):
    def test_job_spec_is_immutable_and_has_no_auto_language(self) -> None:
        spec = JobSpec(
            source=Path("meeting.wav"),
            language=Language.FRENCH,
            exports=["txt"],  # type: ignore[arg-type]
        )
        self.assertIsInstance(spec.exports, tuple)
        with self.assertRaises(FrozenInstanceError):
            spec.model = "small"  # type: ignore[misc]
        with self.assertRaises(ValueError):
            JobSpec.from_dict({"source": "x.wav", "language": "auto"})


class ModelManagerTests(unittest.TestCase):
    def test_discovers_legacy_caches_without_moving_them(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            openai_weight = home / ".cache" / "whisper" / "medium.pt"
            openai_weight.parent.mkdir(parents=True)
            openai_weight.write_bytes(b"weight")
            snapshot = (
                home
                / ".cache"
                / "huggingface"
                / "hub"
                / "models--Systran--faster-whisper-large-v3"
                / "snapshots"
                / "abc123"
            )
            snapshot.mkdir(parents=True)
            manager = ModelManager(Path(raw) / "shared")
            found = manager.discover_existing(user_home=home)
            self.assertEqual(len(found), 2)
            self.assertTrue(openai_weight.exists())
            self.assertIn(ModelSource.OPENAI_CACHE, {item.source for item in found})

    def test_download_requires_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            manager = ModelManager(Path(raw) / "shared")
            called = False

            def downloader(_model_id: str, target: Path) -> None:
                nonlocal called
                called = True
                (target / "model.bin").write_bytes(b"ok")

            with self.assertRaises(PermissionError):
                manager.download(
                    backend="faster-whisper",
                    model_id="org/model",
                    downloader=downloader,
                )
            self.assertFalse(called)
            descriptor = manager.download(
                backend="faster-whisper",
                model_id="org/model",
                downloader=downloader,
                confirmed=True,
            )
            self.assertTrue(descriptor.path.is_dir())


class PersistenceTests(unittest.TestCase):
    def test_v12_store_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            store = V12Store(Path(raw) / "v12.db")
            job = Job(JobSpec(source=Path("audio.wav"), language=Language.ENGLISH))
            store.save_job(job)
            self.assertEqual(store.load_job(job.id).spec, job.spec)  # type: ignore[union-attr]

    def test_legacy_migration_is_idempotent_and_source_is_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            legacy_root = root / ".transcript"
            legacy_root.mkdir()
            legacy_db = legacy_root / "projects.db"
            payload = {
                "id": "old-1",
                "source": "meeting.wav",
                "language": "fr",
                "engine": "openai-whisper",
                "model": "medium",
                "exports": ["txt", "csv"],
                "status": "Terminé",
                "progress": 1.0,
                "created_at": 10.0,
            }
            with closing(sqlite3.connect(legacy_db)) as database:
                with database:
                    database.execute(
                        "CREATE TABLE jobs (id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated REAL NOT NULL)"
                    )
                    database.execute(
                        "INSERT INTO jobs VALUES (?, ?, ?)",
                        ("old-1", json.dumps(payload), 20.0),
                    )
            (legacy_root / "settings.json").write_text('{"model":"medium"}', encoding="utf-8")
            original = legacy_db.read_bytes()
            target = V12Store(root / "new" / "v12.db")
            migrator = LegacyMigrator(legacy_root, target)
            first = migrator.migrate()
            second = migrator.migrate()
            self.assertEqual(first.imported_jobs, 1)
            self.assertEqual(first.imported_artifacts, 1)
            self.assertEqual(second.skipped_jobs, 1)
            self.assertEqual(legacy_db.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
