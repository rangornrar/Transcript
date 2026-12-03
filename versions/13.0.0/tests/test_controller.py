from __future__ import annotations

from pathlib import Path
from queue import Empty, Queue
import tempfile
import unittest
from unittest.mock import patch

from transcript_v13.application.controller import ApplicationController
from transcript_v13.config import AppConfig
from transcript_v13.models import ModelDescriptor, ModelSource
from transcript_v13.paths import resolve_paths


class FakeWorker:
    def __init__(self, _settings) -> None:
        self.is_alive = False
        self.events: Queue[dict] = Queue()
        self.submitted = []

    def start(self) -> None:
        self.is_alive = True

    def submit(self, job) -> None:
        self.submitted.append(job)

    def cancel(self, job_id: str) -> None:
        self.events.put({"type": "job_cancelled", "job_id": job_id})

    def get_event(self, timeout=0):
        try:
            return self.events.get_nowait()
        except Empty:
            raise

    def shutdown(self) -> None:
        self.is_alive = False


class ControllerTests(unittest.TestCase):
    def test_launch_freezes_current_settings_and_persists_result(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "meeting.wav"
            source.write_bytes(b"RIFFfake")
            controller = ApplicationController(
                resolve_paths({"TRANSCRIPTPRO_HOME": str(root / "runtime")})
            )
            controller.config = AppConfig(
                language="en",
                engine="openai-whisper",
                model="medium",
                diarization=False,
                default_exports=("txt", "csv"),
            )
            model = root / "medium.pt"
            model.write_bytes(b"model")
            controller.models = (
                ModelDescriptor("openai-whisper", "medium", model, ModelSource.OPENAI_CACHE),
            )
            pending = controller.add_files([source])
            self.assertEqual(len(pending), 1)

            with patch("transcript_v13.application.controller.TranscriptionWorker", FakeWorker):
                jobs = controller.start_queue()
            self.assertEqual(len(jobs), 1)
            self.assertEqual(jobs[0].spec.language.value, "en")
            self.assertEqual(jobs[0].spec.exports, ("txt", "csv"))

            worker = controller._worker
            worker.events.put(  # type: ignore[union-attr]
                {
                    "type": "job_completed",
                    "job_id": jobs[0].id,
                    "result": {"segments": [], "output_paths": ["result.txt"]},
                }
            )
            controller.poll()
            self.assertEqual(controller.store.load_job(jobs[0].id).status.value, "completed")
            self.assertEqual(controller.store.load_result(jobs[0].id)["output_paths"], ["result.txt"])

    def test_missing_model_is_actionable_and_source_is_not_modified(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "audio.wav"
            source.write_bytes(b"original")
            controller = ApplicationController(
                resolve_paths({"TRANSCRIPTPRO_HOME": str(root / "runtime")})
            )
            controller.add_files([source])
            controller.models = ()
            valid, reason = controller.preflight()
            self.assertFalse(valid)
            self.assertIn("modèle", reason.lower())
            self.assertEqual(source.read_bytes(), b"original")

    def test_files_added_after_a_batch_reuse_the_running_worker(self) -> None:
        """Régression : « Une file est déjà active » en ajoutant un fichier après un lot."""

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            first, second, third = (root / name for name in ("a.wav", "b.wav", "c.wav"))
            for path in (first, second, third):
                path.write_bytes(b"RIFFfake")
            controller = ApplicationController(resolve_paths({"TRANSCRIPTPRO_HOME": str(root / "runtime")}))
            controller.config = AppConfig(language="fr", engine="openai-whisper", model="medium", diarization=False)
            model = root / "medium.pt"
            model.write_bytes(b"model")
            controller.models = (ModelDescriptor("openai-whisper", "medium", model, ModelSource.OPENAI_CACHE),)
            created = []

            def factory(settings):
                worker = FakeWorker(settings)
                created.append(worker)
                return worker

            with patch("transcript_v13.application.controller.TranscriptionWorker", factory):
                controller.add_files([first])
                batch_one = controller.start_queue()
                self.assertTrue(controller.busy())
                # Ajout pendant le traitement : même worker, modèle déjà chargé.
                controller.add_files([second])
                batch_two = controller.start_queue()
                self.assertEqual(len(created), 1)
                self.assertEqual(len(created[0].submitted), 2)
                for job in (*batch_one, *batch_two):
                    created[0].events.put({"type": "job_completed", "job_id": job.id, "result": {}})
                controller.poll()
                self.assertFalse(controller.busy())
                # Réglage du moteur modifié une fois la file terminée : nouveau worker.
                controller.config = AppConfig(language="fr", engine="openai-whisper", model="medium", diarization=False, device="cpu")
                controller.add_files([third])
                controller.start_queue()
                self.assertEqual(len(created), 2)
                self.assertFalse(created[0].is_alive)

    def test_engine_change_while_busy_is_refused_with_explanation(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            first, second = root / "a.wav", root / "b.wav"
            for path in (first, second):
                path.write_bytes(b"RIFFfake")
            controller = ApplicationController(resolve_paths({"TRANSCRIPTPRO_HOME": str(root / "runtime")}))
            controller.config = AppConfig(language="fr", engine="openai-whisper", model="medium", diarization=False)
            model = root / "medium.pt"
            model.write_bytes(b"model")
            controller.models = (ModelDescriptor("openai-whisper", "medium", model, ModelSource.OPENAI_CACHE),)
            with patch("transcript_v13.application.controller.TranscriptionWorker", FakeWorker):
                controller.add_files([first])
                controller.start_queue()
                controller.config = AppConfig(language="fr", engine="openai-whisper", model="medium", diarization=False, device="cpu")
                controller.add_files([second])
                with self.assertRaisesRegex(RuntimeError, "changé"):
                    controller.start_queue()
                self.assertEqual(len(controller.pending), 1)


if __name__ == "__main__":
    unittest.main()
