from __future__ import annotations

from pathlib import Path
import tempfile
import threading
import time
import unittest
import wave

from transcript_v13.infrastructure.microphone import MicrophoneConfig, MicrophoneRecorder


class FakeStream:
    def __init__(self, callback, blocks: list[bytes]) -> None:
        self.callback = callback
        self.blocks = blocks
        self.thread: threading.Thread | None = None

    def __enter__(self):
        def produce() -> None:
            for block in self.blocks:
                self.callback(block, len(block) // 2, None, None)

        self.thread = threading.Thread(target=produce)
        self.thread.start()
        return self

    def __exit__(self, _type, _value, _traceback) -> None:
        if self.thread:
            self.thread.join()


class MicrophoneTests(unittest.TestCase):
    def test_fake_capture_writes_valid_16khz_mono_wav_and_preview(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            output = Path(raw) / "capture.wav"
            block = b"\x01\x00" * 1_600
            blocks = [block, block, block]
            previews: list[tuple[bytes, float]] = []
            config = MicrophoneConfig(
                preview_seconds=0.1,
                queue_max_blocks=4,
                preview_queue_size=2,
            )
            recorder = MicrophoneRecorder(
                output,
                config=config,
                on_preview=lambda pcm, offset: previews.append((pcm, offset)),
                stream_factory=lambda callback: FakeStream(callback, blocks),
            )
            recorder.start()
            time.sleep(0.05)
            recorder.stop()
            with wave.open(str(output), "rb") as wav:
                self.assertEqual(wav.getframerate(), 16_000)
                self.assertEqual(wav.getnchannels(), 1)
                self.assertEqual(wav.getsampwidth(), 2)
                self.assertEqual(wav.getnframes(), 4_800)
            self.assertTrue(previews)

    def test_pcm_queue_is_bounded_and_overflow_is_counted(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            recorder = MicrophoneRecorder(
                Path(raw) / "capture.wav",
                config=MicrophoneConfig(queue_max_blocks=1),
                stream_factory=lambda callback: FakeStream(callback, []),
            )
            recorder._audio_callback(b"\x00\x00", 1, None, None)
            recorder._audio_callback(b"\x00\x00", 1, None, None)
            self.assertEqual(recorder._pcm.maxsize, 1)
            self.assertEqual(recorder.dropped_blocks, 1)

    def test_stop_is_idempotent_after_completion(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            output = Path(raw) / "capture.wav"
            recorder = MicrophoneRecorder(
                output,
                stream_factory=lambda callback: FakeStream(callback, [b"\x00\x00" * 10]),
            )
            recorder.start()
            time.sleep(0.02)
            self.assertEqual(recorder.stop(), output)
            self.assertEqual(recorder.stop(), output)


if __name__ == "__main__":
    unittest.main()
