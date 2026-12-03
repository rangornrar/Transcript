from __future__ import annotations

from pathlib import Path
from queue import Empty
import json
import multiprocessing
import sys
import time
import unittest


SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from transcript_v13.infrastructure.asr import (
    ASRDeviceError,
    ASRSettings,
    CudaRuntimeStatus,
    resolve_compute_type,
    resolve_device,
)
from transcript_v13.infrastructure.audio import AudioSettings
from transcript_v13.infrastructure.worker import (
    TranscriptionJob,
    TranscriptionWorker,
    WorkerSettings,
)


def _settings(*, delay: float = 0.0, steps: int = 4) -> WorkerSettings:
    return WorkerSettings(
        asr=ASRSettings(
            backend="dummy",
            dummy_text="{language}:{filename}",
            dummy_steps=steps,
            dummy_step_delay=delay,
        ),
        audio=AudioSettings(backend="passthrough", passthrough_duration=1.0),
    )


class WorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.context = multiprocessing.get_context("spawn")

    def _wait_for(self, worker: TranscriptionWorker, kind: str, timeout: float = 8.0):
        deadline = time.monotonic() + timeout
        seen = []
        while time.monotonic() < deadline:
            try:
                event = worker.get_event(timeout=min(0.5, deadline - time.monotonic()))
            except Empty:
                continue
            json.dumps(event)
            seen.append(event)
            if event["type"] == kind:
                return event, seen
        self.fail(f"event {kind!r} not received; seen={seen!r}")

    def test_jobs_are_sequential_and_messages_are_serializable(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "one.wav"
            second = Path(directory) / "two.wav"
            first.write_bytes(b"one")
            second.write_bytes(b"two")
            worker = TranscriptionWorker(_settings(), context=self.context)
            try:
                worker.start()
                self._wait_for(worker, "worker_started")
                worker.submit(TranscriptionJob("first", str(first), "fr"))
                worker.submit(TranscriptionJob("second", str(second), "en"))
                completed = []
                progress = []
                deadline = time.monotonic() + 8
                while len(completed) < 2 and time.monotonic() < deadline:
                    event = worker.get_event(timeout=1)
                    json.dumps(event)
                    if event["type"] == "job_progress":
                        progress.append(event)
                    elif event["type"] == "job_completed":
                        completed.append(event)
                self.assertEqual([event["job_id"] for event in completed], ["first", "second"])
                self.assertEqual(completed[0]["result"]["language"], "fr")
                self.assertEqual(completed[1]["result"]["language"], "en")
                self.assertEqual(completed[0]["result"]["segments"][0]["text"], "fr:one.wav")
                self.assertTrue(progress)
                self.assertTrue(all(0.0 <= event["progress"] <= 1.0 for event in progress))
                self.assertTrue(worker.is_alive)
            finally:
                worker.shutdown()

    def test_active_job_can_be_cancelled_without_killing_worker(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "long.wav"
            source.write_bytes(b"audio")
            worker = TranscriptionWorker(_settings(delay=0.03, steps=100), context=self.context)
            try:
                worker.start()
                self._wait_for(worker, "worker_started")
                worker.submit(TranscriptionJob("cancel-me", str(source), "fr"))
                self._wait_for(worker, "job_started")
                worker.cancel("cancel-me")
                cancelled, _ = self._wait_for(worker, "job_cancelled")
                self.assertEqual(cancelled["job_id"], "cancel-me")
                self.assertTrue(worker.is_alive)
            finally:
                worker.shutdown()

    def test_job_rejects_language_auto_detection(self) -> None:
        with self.assertRaisesRegex(ValueError, "explicitly"):
            TranscriptionJob("bad-language", "audio.wav", "auto")

    def test_explicit_cuda_never_falls_back_to_cpu(self) -> None:
        with self.assertRaises(ASRDeviceError):
            resolve_device("cuda", cuda_available=lambda: False)
        self.assertEqual(resolve_device("auto", cuda_available=lambda: False), "cpu")
        self.assertEqual(resolve_device("auto", cuda_available=lambda: True), "cuda")

    def test_auto_compute_type_tracks_resolved_device(self) -> None:
        self.assertEqual(resolve_compute_type("auto", "cpu"), "int8")
        self.assertEqual(resolve_compute_type("auto", "cuda"), "float16")
        self.assertEqual(resolve_compute_type("float32", "cpu"), "float32")

    def test_cuda_status_has_clear_user_facing_labels(self) -> None:
        available = CudaRuntimeStatus(True, 1, "NVIDIA Test GPU")
        missing = CudaRuntimeStatus(False, missing_libraries=("cudnn.dll",))
        self.assertIn("CUDA disponible", available.display_text)
        self.assertIn("NVIDIA Test GPU", available.display_text)
        self.assertIn("DLL CUDA manquantes", missing.display_text)


if __name__ == "__main__":
    unittest.main()
