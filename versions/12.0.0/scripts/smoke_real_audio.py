"""Run one real local Faster-Whisper inference on a generated WAV tone."""

from __future__ import annotations

import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import wave

VERSION_ROOT = Path(__file__).resolve().parents[1]
SRC = VERSION_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from transcript_v12.application.controller import ApplicationController
from transcript_v12.infrastructure.asr import create_engine
from transcript_v12.paths import resolve_paths


def _write_tone(path: Path, *, sample_rate: int = 16_000) -> None:
    frames = (
        struct.pack("<h", int(3_000 * math.sin(2 * math.pi * 440 * index / sample_rate)))
        for index in range(sample_rate)
    )
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        output.writeframes(b"".join(frames))


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="transcript-v12-smoke-", dir=VERSION_ROOT) as directory:
        root = Path(directory)
        audio = root / "tone.wav"
        _write_tone(audio)
        previous = os.environ.get("TRANSCRIPTPRO_HOME")
        os.environ["TRANSCRIPTPRO_HOME"] = str(root / "profile")
        controller: ApplicationController | None = None
        try:
            controller = ApplicationController(resolve_paths())
            selection = create_engine(controller._worker_settings().asr)
            result = selection.engine.transcribe(
                audio,
                language="fr",
                progress=lambda _value: None,
                cancelled=lambda: False,
            )
            print(f"REAL_AUDIO_OK device={selection.device} segments={len(result.segments)}")
        finally:
            if controller is not None:
                controller.shutdown()
            if previous is None:
                os.environ.pop("TRANSCRIPTPRO_HOME", None)
            else:
                os.environ["TRANSCRIPTPRO_HOME"] = previous
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
