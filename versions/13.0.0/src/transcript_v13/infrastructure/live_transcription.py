"""Transcription micro progressive dans un processus ASR dédié."""

from __future__ import annotations

from multiprocessing.context import BaseContext
from pathlib import Path
from queue import Empty, Full
from typing import Any
import multiprocessing
import wave

from .asr import ASRSettings, create_engine, validate_language


PROTOCOL_VERSION = 1


def _event(kind: str, **payload: Any) -> dict[str, Any]:
    return {"version": PROTOCOL_VERSION, "type": kind, **payload}


class LiveTranscriptionSession:
    """Parent-side handle for one live microphone ASR process."""

    def __init__(
        self,
        settings: ASRSettings,
        *,
        language: str,
        temp_dir: Path,
        context: BaseContext | None = None,
        max_pending_chunks: int = 4,
    ) -> None:
        self.settings = settings
        self.language = validate_language(language)
        self.temp_dir = Path(temp_dir)
        self._context = context or multiprocessing.get_context("spawn")
        self._commands: Any = self._context.Queue(maxsize=max_pending_chunks)
        self._events: Any = self._context.Queue()
        self._process: multiprocessing.Process | None = None

    @property
    def is_alive(self) -> bool:
        return bool(self._process and self._process.is_alive())

    @property
    def exitcode(self) -> int | None:
        return self._process.exitcode if self._process else None

    def start(self) -> None:
        if self.is_alive:
            return
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self._process = self._context.Process(
            target=live_process_main,
            args=(self._commands, self._events, self.settings, self.language, str(self.temp_dir)),
            name="transcript-v13-live",
            daemon=True,
        )
        self._process.start()

    def submit(self, pcm: bytes, offset: float) -> bool:
        """Queue one PCM window without ever blocking the audio capture path."""

        if not self.is_alive:
            return False
        command = {"type": "audio", "pcm": pcm, "offset": float(offset)}
        try:
            self._commands.put_nowait(command)
            return True
        except Full:
            self._events.put(_event("lag", message="Transcription en retard : un bloc a été ignoré."))
            return False

    def finish(self, timeout: float = 30.0) -> None:
        process = self._process
        if not process:
            return
        if process.is_alive():
            # Preserve already queued speech: wait for one command slot instead of dropping it.
            try:
                self._commands.put({"type": "finish"}, timeout=max(1.0, timeout))
            except Full:
                self._events.put(
                    _event("error", message="Le direct n'a pas pu vider tous ses blocs à temps.")
                )
            else:
                process.join(timeout)
        if process.is_alive():
            process.terminate()
            process.join(5.0)
            self._events.put(_event("error", message="La finalisation du direct a dépassé le délai."))
        self._process = None

    def poll(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        while True:
            try:
                events.append(self._events.get_nowait())
            except Empty:
                return events

    def shutdown(self, timeout: float = 5.0) -> None:
        process = self._process
        if not process:
            return
        if process.is_alive():
            try:
                self._commands.put_nowait({"type": "shutdown"})
            except Full:
                pass
            process.join(timeout)
        if process.is_alive():
            process.terminate()
            process.join(timeout)
        self._process = None


def live_process_main(
    commands: Any,
    events: Any,
    settings: ASRSettings,
    language: str,
    temp_dir: str,
) -> None:
    """Load the ASR engine once, then transcribe sequential PCM windows."""

    workspace = Path(temp_dir)
    try:
        selection = create_engine(settings)
        events.put(
            _event(
                "ready",
                backend=selection.backend,
                device=selection.device,
                fallback_reason=selection.fallback_reason,
            )
        )
        sequence = 0
        while True:
            command = commands.get()
            kind = command.get("type")
            if kind in {"finish", "shutdown"}:
                events.put(_event("finished"))
                return
            if kind != "audio":
                continue
            sequence += 1
            offset = float(command.get("offset", 0.0))
            chunk_path = workspace / f"live-{sequence:06d}.wav"
            try:
                _write_pcm_wav(chunk_path, bytes(command["pcm"]))
                result = selection.engine.transcribe(
                    chunk_path,
                    language=language,
                    progress=lambda _value: None,
                    cancelled=lambda: False,
                )
                segments = [
                    {
                        "start": offset + segment.start,
                        "end": offset + segment.end,
                        "text": segment.text.strip(),
                    }
                    for segment in result.segments
                    if segment.text.strip()
                ]
                if segments:
                    events.put(
                        _event(
                            "partial",
                            offset=offset,
                            text=" ".join(item["text"] for item in segments),
                            segments=segments,
                        )
                    )
            except Exception as exc:
                events.put(_event("chunk_error", offset=offset, message=str(exc)))
            finally:
                chunk_path.unlink(missing_ok=True)
    except Exception as exc:
        events.put(_event("error", message=str(exc)))


def _write_pcm_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16_000)
        output.writeframes(pcm)


__all__ = ["LiveTranscriptionSession", "live_process_main"]
