from __future__ import annotations

import multiprocessing
from pathlib import Path
import time

from transcript_v12.infrastructure.asr import ASRSettings
from transcript_v12.infrastructure.live_transcription import LiveTranscriptionSession


def _wait_for(session: LiveTranscriptionSession, kind: str, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    seen = []
    while time.monotonic() < deadline:
        seen.extend(session.poll())
        match = next((event for event in seen if event["type"] == kind), None)
        if match:
            return match
        time.sleep(0.02)
    raise AssertionError(f"Événement {kind!r} absent; reçus={seen!r}")


def test_live_session_transcribes_pcm_and_adjusts_offset(tmp_path: Path) -> None:
    session = LiveTranscriptionSession(
        ASRSettings(backend="dummy", dummy_text="Bonjour en direct."),
        language="fr",
        temp_dir=tmp_path,
        context=multiprocessing.get_context("spawn"),
    )
    session.start()
    ready = _wait_for(session, "ready")
    assert ready["device"] == "cpu"
    assert session.submit(b"\x00\x00" * 16_000, 5.0)
    partial = _wait_for(session, "partial")
    assert partial["text"] == "Bonjour en direct."
    assert partial["segments"][0]["start"] == 5.0
    session.finish()
    assert not session.is_alive
    assert not list(tmp_path.glob("*.wav"))


def test_live_session_rejects_automatic_language(tmp_path: Path) -> None:
    try:
        LiveTranscriptionSession(
            ASRSettings(backend="dummy"), language="auto", temp_dir=tmp_path
        )
    except ValueError as exc:
        assert "explicitly" in str(exc)
    else:
        raise AssertionError("La détection automatique ne doit pas être acceptée")
