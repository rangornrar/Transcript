"""Load the real local model in live mode and process one synthetic PCM window."""

from __future__ import annotations

import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import time

VERSION_ROOT = Path(__file__).resolve().parents[1]
SRC = VERSION_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from transcript_v13.application.controller import ApplicationController
from transcript_v13.infrastructure.live_transcription import LiveTranscriptionSession
from transcript_v13.paths import resolve_paths


def main() -> int:
    frames = b"".join(
        struct.pack("<h", int(3_000 * math.sin(2 * math.pi * 440 * index / 16_000)))
        for index in range(16_000)
    )
    with tempfile.TemporaryDirectory(prefix="transcript-v13-live-", dir=VERSION_ROOT) as directory:
        previous = os.environ.get("TRANSCRIPTPRO_HOME")
        os.environ["TRANSCRIPTPRO_HOME"] = str(Path(directory) / "profile")
        controller: ApplicationController | None = None
        session: LiveTranscriptionSession | None = None
        try:
            controller = ApplicationController(resolve_paths())
            session = LiveTranscriptionSession(
                controller.worker_settings().asr,
                language=controller.config.language,
                temp_dir=Path(directory) / "chunks",
            )
            session.start()
            deadline = time.monotonic() + 120
            ready = None
            while time.monotonic() < deadline and ready is None:
                for event in session.poll():
                    if event["type"] == "error":
                        raise RuntimeError(event["message"])
                    if event["type"] == "ready":
                        ready = event
                time.sleep(0.05)
            if ready is None:
                raise TimeoutError("Le modèle direct n'a pas été chargé à temps")
            if not session.submit(frames, 0.0):
                raise RuntimeError("Le bloc audio direct n'a pas été accepté")
            session.finish(timeout=120)
            errors = [
                event for event in session.poll() if event["type"] in {"error", "chunk_error"}
            ]
            if errors:
                raise RuntimeError(str(errors))
            print(f"REAL_LIVE_OK device={ready['device']} backend={ready['backend']}")
        finally:
            if session is not None:
                session.shutdown()
            if controller is not None:
                controller.shutdown()
            if previous is None:
                os.environ.pop("TRANSCRIPTPRO_HOME", None)
            else:
                os.environ["TRANSCRIPTPRO_HOME"] = previous
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
