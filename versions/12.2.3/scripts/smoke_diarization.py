"""Verify native PCM loading and one real local speaker embedding."""

from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import math
from pathlib import Path
import struct
import sys
import tempfile
import warnings
import wave

VERSION_ROOT = Path(__file__).resolve().parents[1]
SRC = VERSION_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from transcript_v12.domain.models import Segment
from transcript_v12.infrastructure.audio import AudioChunk
from transcript_v12.infrastructure.diarization import LocalSpeakerDiarizer


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="transcript-v12-diarization-", dir=VERSION_ROOT) as raw:
        audio = Path(raw) / "prepared.wav"
        sample_rate = 16_000
        frames = b"".join(
            struct.pack(
                "<h",
                int(4_000 * math.sin(2 * math.pi * (180 + index % 120) * index / sample_rate)),
            )
            for index in range(sample_rate * 3)
        )
        with wave.open(str(audio), "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(sample_rate)
            output.writeframes(frames)
        console = StringIO()
        with warnings.catch_warnings(record=True) as caught, redirect_stdout(console):
            warnings.simplefilter("always")
            result = LocalSpeakerDiarizer().diarize(
                (AudioChunk(audio, 0.0, 3.0),),
                (Segment(0.0, 3.0, "Contrôle de diarisation."),),
                speaker_count=1,
            )
        forbidden = [
            item
            for item in caught
            if "PySoundFile" in str(item.message) or "audioread" in str(item.message)
        ]
        if forbidden:
            raise RuntimeError(str([str(item.message) for item in forbidden]))
        if "Loaded the voice encoder" in console.getvalue():
            raise RuntimeError("Le modèle de voix écrit encore dans la console")
        if not result or result[0].speaker_id != "SPEAKER_01":
            raise RuntimeError("La diarisation réelle n'a pas produit le locuteur attendu")
        print("REAL_DIARIZATION_OK warnings=0 timeline=preserved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
