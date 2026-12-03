"""Audio probing and long-file chunk preparation for Transcript V12."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Protocol, Sequence
import json
import shutil
import subprocess
import time
import uuid

from .asr import TranscriptionCancelled

if TYPE_CHECKING:
    import numpy as np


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


ENHANCEMENT_FILTERS = {
    "off": None,
    # Nivellement doux : remonte les voix lointaines d'un dictaphone sans
    # débruitage agressif (qui dégrade Whisper) ni déplacement temporel.
    "prudent": "highpass=f=70,dynaudnorm=f=250:g=15:p=0.9:m=10",
    # Chaîne « voix difficile » héritée de la V9.5.
    "voix-difficile": (
        "highpass=f=80,lowpass=f=8000,afftdn=nf=-28:nt=w,"
        "acompressor=threshold=-27dB:ratio=2.2:attack=15:release=250:makeup=1.2,"
        "dynaudnorm=f=120:g=10:p=0.95:m=8,alimiter=limit=0.93"
    ),
}
ENHANCEMENT_LABELS = {
    "off": "Désactivé",
    "prudent": "Prudent (recommandé)",
    "voix-difficile": "Voix difficile",
}


def normalize_enhancement(value: str | None) -> str:
    key = (value or "prudent").strip().lower()
    aliases = {
        "auto-prudent": "prudent",
        "auto (prudent)": "prudent",
        "desactive": "off",
        "désactivé": "off",
        "voix difficile": "voix-difficile",
        "toujours": "voix-difficile",
    }
    key = aliases.get(key, key)
    return key if key in ENHANCEMENT_FILTERS else "prudent"


@dataclass(frozen=True, slots=True)
class PreparedAudio:
    """WAV 16 kHz mono de tout le fichier : brut (diarisation) et ASR."""

    raw_path: Path
    asr_path: Path
    duration: float
    enhancement: str

    @property
    def directory(self) -> Path:
        return self.raw_path.parent


def load_pcm16_wav(path: Path) -> "np.ndarray":
    """Lit un WAV PCM 16 bits mono en float32 [-1, 1] sans dépendance audio."""

    import wave

    import numpy as np

    with wave.open(str(path), "rb") as handle:
        if handle.getsampwidth() != 2 or handle.getnchannels() != 1:
            raise AudioError("WAV PCM 16 bits mono attendu")
        frames = handle.readframes(handle.getnframes())
    return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0


def prepare_full_audio(
    source: Path,
    *,
    workspace: Path,
    enhancement: str = "prudent",
    ffmpeg: str = "ffmpeg",
    ffprobe: str = "ffprobe",
    progress: ProgressCallback = lambda _value: None,
    cancelled: CancelCheck = lambda: False,
) -> PreparedAudio:
    """Décode le média une seule fois, chronologie strictement conservée."""

    source = Path(source).resolve()
    if not source.is_file():
        raise AudioError(f"input file does not exist: {source}")
    enhancement = normalize_enhancement(enhancement)
    workspace = Path(workspace).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    session = workspace / f"chunks-{uuid.uuid4().hex}"
    session.mkdir(parents=False)
    try:
        chunker = FFmpegAudioChunker(
            AudioSettings(
                workspace_cache=str(workspace),
                ffmpeg_executable=ffmpeg,
                ffprobe_executable=ffprobe,
            )
        )
        duration = chunker._probe_duration(source)
        raw = session / "raw.wav"
        base = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(source), "-vn"]
        output = ["-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-y"]
        FFmpegAudioChunker._run_cooperatively([*base, *output, str(raw)], cancelled)
        progress(0.5)
        asr = raw
        audio_filter = ENHANCEMENT_FILTERS[enhancement]
        if audio_filter:
            asr = session / "asr.wav"
            FFmpegAudioChunker._run_cooperatively(
                [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(raw),
                 "-af", audio_filter, *output, str(asr)],
                cancelled,
            )
        progress(1.0)
        return PreparedAudio(raw, asr, duration, enhancement)
    except Exception:
        shutil.rmtree(session, ignore_errors=True)
        raise


def cleanup_prepared(prepared: PreparedAudio | None, workspace: Path) -> None:
    if prepared is None:
        return
    directory = prepared.directory.resolve()
    try:
        directory.relative_to(Path(workspace).resolve())
    except ValueError:
        return
    if directory.name.startswith("chunks-"):
        shutil.rmtree(directory, ignore_errors=True)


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
    "ENHANCEMENT_FILTERS",
    "ENHANCEMENT_LABELS",
    "PreparedAudio",
    "cleanup_prepared",
    "create_audio_chunker",
    "load_pcm16_wav",
    "normalize_enhancement",
    "prepare_full_audio",
]
