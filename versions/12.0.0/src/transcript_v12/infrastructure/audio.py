"""Audio probing and long-file chunk preparation for Transcript V12."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol, Sequence
import json
import shutil
import subprocess
import time
import uuid

from .asr import TranscriptionCancelled


CancelCheck = Callable[[], bool]
ProgressCallback = Callable[[float], None]


class AudioError(RuntimeError):
    """Audio probing or conversion failed."""


@dataclass(frozen=True, slots=True)
class AudioChunk:
    path: Path
    offset: float
    duration: float


class AudioChunker(Protocol):
    def prepare(
        self,
        source: Path,
        *,
        progress: ProgressCallback,
        cancelled: CancelCheck,
    ) -> Sequence[AudioChunk]: ...

    def cleanup(self, chunks: Sequence[AudioChunk]) -> None: ...


@dataclass(frozen=True, slots=True)
class AudioSettings:
    backend: str = "ffmpeg"
    workspace_cache: str | None = None
    ffmpeg_executable: str = "ffmpeg"
    ffprobe_executable: str = "ffprobe"
    chunk_seconds: float = 1_200.0
    passthrough_duration: float = 1.0

    def __post_init__(self) -> None:
        if self.backend not in {"ffmpeg", "passthrough"}:
            raise ValueError("unsupported audio backend")
        if self.chunk_seconds <= 0 or self.passthrough_duration <= 0:
            raise ValueError("audio durations must be positive")
        if self.backend == "ffmpeg" and not self.workspace_cache:
            raise ValueError("workspace_cache must be injected for FFmpeg audio processing")


class PassthroughAudioChunker:
    """Dependency-free chunker for tests or already prepared short audio."""

    def __init__(self, duration: float = 1.0) -> None:
        self._duration = duration

    def prepare(
        self,
        source: Path,
        *,
        progress: ProgressCallback,
        cancelled: CancelCheck,
    ) -> Sequence[AudioChunk]:
        if cancelled():
            raise TranscriptionCancelled("audio preparation cancelled")
        if not source.is_file():
            raise AudioError(f"input file does not exist: {source}")
        progress(1.0)
        return (AudioChunk(source, 0.0, self._duration),)

    def cleanup(self, chunks: Sequence[AudioChunk]) -> None:
        return None


class FFmpegAudioChunker:
    """Create normalized mono WAV chunks using explicitly selected tools."""

    def __init__(self, settings: AudioSettings) -> None:
        if not settings.workspace_cache:
            raise ValueError("workspace_cache must be injected")
        self._workspace = Path(settings.workspace_cache).resolve()
        self._workspace.mkdir(parents=True, exist_ok=True)
        self._ffmpeg = settings.ffmpeg_executable
        self._ffprobe = settings.ffprobe_executable
        self._chunk_seconds = settings.chunk_seconds

    def prepare(
        self,
        source: Path,
        *,
        progress: ProgressCallback,
        cancelled: CancelCheck,
    ) -> Sequence[AudioChunk]:
        source = source.resolve()
        if not source.is_file():
            raise AudioError(f"input file does not exist: {source}")
        duration = self._probe_duration(source)
        session = self._workspace / f"chunks-{uuid.uuid4().hex}"
        session.mkdir(parents=False)
        chunks: list[AudioChunk] = []
        try:
            count = max(1, int((duration + self._chunk_seconds - 1e-9) // self._chunk_seconds))
            for index in range(count):
                if cancelled():
                    raise TranscriptionCancelled("audio preparation cancelled")
                offset = index * self._chunk_seconds
                length = min(self._chunk_seconds, duration - offset)
                output = session / f"chunk-{index:04d}.wav"
                command = [
                    self._ffmpeg,
                    "-nostdin",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{offset:.3f}",
                    "-i",
                    str(source),
                    "-t",
                    f"{length:.3f}",
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-c:a",
                    "pcm_s16le",
                    "-y",
                    str(output),
                ]
                self._run_cooperatively(command, cancelled)
                if not output.is_file() or output.stat().st_size == 0:
                    raise AudioError("FFmpeg produced an empty audio chunk")
                chunks.append(AudioChunk(output, offset, length))
                progress((index + 1) / count)
            return tuple(chunks)
        except Exception:
            shutil.rmtree(session, ignore_errors=True)
            raise

    def cleanup(self, chunks: Sequence[AudioChunk]) -> None:
        if not chunks:
            return
        directory = chunks[0].path.parent.resolve()
        try:
            directory.relative_to(self._workspace)
        except ValueError:
            return
        if directory.name.startswith("chunks-"):
            shutil.rmtree(directory, ignore_errors=True)

    def _probe_duration(self, source: Path) -> float:
        command = [
            self._ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(source),
        ]
        try:
            completed = subprocess.run(command, capture_output=True, text=True, check=True)
            duration = float(json.loads(completed.stdout)["format"]["duration"])
        except (OSError, subprocess.CalledProcessError, KeyError, ValueError, json.JSONDecodeError) as exc:
            raise AudioError(f"unable to determine audio duration: {exc}") from exc
        if duration <= 0:
            raise AudioError("audio duration must be positive")
        return duration

    @staticmethod
    def _run_cooperatively(command: list[str], cancelled: CancelCheck) -> None:
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
        except OSError as exc:
            raise AudioError(f"unable to start FFmpeg: {exc}") from exc
        while process.poll() is None:
            if cancelled():
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                raise TranscriptionCancelled("audio preparation cancelled")
            time.sleep(0.05)
        stderr = process.stderr.read() if process.stderr else ""
        if process.returncode:
            raise AudioError(f"FFmpeg failed ({process.returncode}): {stderr.strip()}")


def create_audio_chunker(settings: AudioSettings) -> AudioChunker:
    if settings.backend == "passthrough":
        return PassthroughAudioChunker(settings.passthrough_duration)
    return FFmpegAudioChunker(settings)


__all__ = [
    "AudioChunk",
    "AudioChunker",
    "AudioError",
    "AudioSettings",
    "FFmpegAudioChunker",
    "PassthroughAudioChunker",
    "create_audio_chunker",
]
