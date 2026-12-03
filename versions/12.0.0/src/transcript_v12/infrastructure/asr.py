"""ASR engines and engine-independent transcript values for Transcript V12.

Optional native dependencies are imported lazily.  Importing this module is
therefore safe in the UI process and in test environments without Whisper.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence
import ctypes
import os
import time


ProgressCallback = Callable[[float], None]
CancelCheck = Callable[[], bool]


class ASRError(RuntimeError):
    """Base error for a transcription engine failure."""


class ASRDependencyError(ASRError):
    """An optional ASR dependency is unavailable."""


class ASRDeviceError(ASRError):
    """The requested execution device cannot be used."""


class TranscriptionCancelled(ASRError):
    """Cooperative cancellation was requested."""


def validate_language(language: str) -> str:
    """Accept only the two explicit V12 languages; never auto-detect."""

    normalized = language.strip().lower()
    if normalized not in {"fr", "en"}:
        raise ValueError("language must be explicitly set to 'fr' or 'en'")
    return normalized


def _check_cancel(cancelled: CancelCheck) -> None:
    if cancelled():
        raise TranscriptionCancelled("transcription cancelled")


@dataclass(frozen=True, slots=True)
class ASRSegment:
    start: float
    end: float
    text: str
    words: tuple[Mapping[str, Any], ...] = ()

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < self.start:
            raise ValueError("invalid ASR segment timestamps")

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "end": self.end,
            "text": self.text,
            "words": [dict(word) for word in self.words],
        }


@dataclass(frozen=True, slots=True)
class ASRResult:
    language: str
    segments: tuple[ASRSegment, ...]
    duration: float | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "duration": self.duration,
            "segments": [segment.to_dict() for segment in self.segments],
            "metadata": dict(self.metadata),
        }


class ASREngine(Protocol):
    name: str
    device: str

    def transcribe(
        self,
        audio_path: Path,
        *,
        language: str,
        progress: ProgressCallback,
        cancelled: CancelCheck,
    ) -> ASRResult: ...


@dataclass(frozen=True, slots=True)
class ASRSettings:
    """Serializable settings used to construct an engine inside a worker."""

    backend: str = "faster-whisper"
    model: str = "large-v3-turbo"
    device: str = "auto"
    compute_type: str = "auto"
    faster_whisper_cache: str | None = None
    openai_whisper_cache: str | None = None
    allow_openai_fallback: bool = True
    word_timestamps: bool = True
    dummy_text: str = "Transcription factice."
    dummy_steps: int = 4
    dummy_step_delay: float = 0.0

    def __post_init__(self) -> None:
        if self.backend not in {"faster-whisper", "openai-whisper", "dummy"}:
            raise ValueError("unsupported ASR backend")
        if self.device not in {"auto", "cpu", "cuda"}:
            raise ValueError("device must be 'auto', 'cpu' or 'cuda'")
        if self.dummy_steps < 1 or self.dummy_step_delay < 0:
            raise ValueError("invalid dummy engine timing")
        if self.backend == "faster-whisper" and not self.faster_whisper_cache:
            raise ValueError("faster_whisper_cache must be injected")
        if (
            self.backend == "openai-whisper"
            or (self.backend == "faster-whisper" and self.allow_openai_fallback)
        ) and not self.openai_whisper_cache:
            raise ValueError("openai_whisper_cache must be injected")


@dataclass(frozen=True, slots=True)
class EngineSelection:
    engine: ASREngine
    backend: str
    device: str
    fallback_reason: str | None = None


def _torch_cuda_available() -> bool:
    try:
        import torch
    except ImportError:
        return False
    return bool(torch.cuda.is_available())


def _ctranslate_cuda_available() -> bool:
    try:
        import ctranslate2
    except ImportError:
        return False
    try:
        if int(ctranslate2.get_cuda_device_count()) <= 0:
            return False
    except (AttributeError, RuntimeError):
        return False
    if os.name == "nt":
        # CTranslate2 can enumerate an NVIDIA adapter before its inference DLLs
        # are loadable.  Probe them now so auto mode can safely choose CPU and
        # explicit CUDA can fail in Python instead of aborting the worker.
        for library in ("cublas64_12.dll", "cudnn_ops_infer64_8.dll"):
            try:
                ctypes.WinDLL(library)
            except OSError:
                return False
    return True


def resolve_device(requested: str, *, cuda_available: Callable[[], bool]) -> str:
    """Resolve ``auto`` while refusing to silently downgrade explicit CUDA."""

    if requested == "cpu":
        return "cpu"
    available = cuda_available()
    if requested == "cuda":
        if not available:
            raise ASRDeviceError(
                "CUDA was explicitly requested but the adapter or required "
                "CUDA/cuDNN runtime libraries are unavailable"
            )
        return "cuda"
    if requested == "auto":
        return "cuda" if available else "cpu"
    raise ValueError("device must be 'auto', 'cpu' or 'cuda'")


def resolve_compute_type(requested: str, device: str) -> str:
    """Choose a conservative numeric format after the device is resolved."""

    if requested != "auto":
        return requested
    if device == "cuda":
        return "float16"
    if device == "cpu":
        return "int8"
    raise ValueError("resolved device must be 'cpu' or 'cuda'")


class FasterWhisperEngine:
    name = "faster-whisper"

    def __init__(self, settings: ASRSettings) -> None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise ASRDependencyError("faster-whisper is not installed") from exc

        self.device = resolve_device(settings.device, cuda_available=_ctranslate_cuda_available)
        compute_type = resolve_compute_type(settings.compute_type, self.device)
        try:
            self._model = WhisperModel(
                settings.model,
                device=self.device,
                compute_type=compute_type,
                download_root=settings.faster_whisper_cache,
            )
        except Exception as exc:
            raise ASRError(f"unable to initialize faster-whisper: {exc}") from exc
        self._word_timestamps = settings.word_timestamps

    def transcribe(
        self,
        audio_path: Path,
        *,
        language: str,
        progress: ProgressCallback,
        cancelled: CancelCheck,
    ) -> ASRResult:
        language = validate_language(language)
        _check_cancel(cancelled)
        segments_iter, info = self._model.transcribe(
            str(audio_path),
            language=language,
            word_timestamps=self._word_timestamps,
        )
        duration = float(getattr(info, "duration", 0.0) or 0.0)
        output: list[ASRSegment] = []
        for segment in segments_iter:
            _check_cancel(cancelled)
            words = tuple(
                {
                    "start": float(word.start),
                    "end": float(word.end),
                    "word": str(word.word),
                    "probability": float(word.probability),
                }
                for word in (getattr(segment, "words", None) or ())
            )
            output.append(
                ASRSegment(float(segment.start), float(segment.end), str(segment.text), words)
            )
            if duration > 0:
                progress(min(1.0, float(segment.end) / duration))
        progress(1.0)
        return ASRResult(language, tuple(output), duration or None, {"engine": self.name})


class OpenAIWhisperEngine:
    name = "openai-whisper"

    def __init__(self, settings: ASRSettings) -> None:
        try:
            import whisper
        except ImportError as exc:
            raise ASRDependencyError("openai-whisper is not installed") from exc

        self.device = resolve_device(settings.device, cuda_available=_torch_cuda_available)
        try:
            self._model = whisper.load_model(
                settings.model,
                device=self.device,
                download_root=settings.openai_whisper_cache,
            )
        except Exception as exc:
            raise ASRError(f"unable to initialize openai-whisper: {exc}") from exc
        self._word_timestamps = settings.word_timestamps

    def transcribe(
        self,
        audio_path: Path,
        *,
        language: str,
        progress: ProgressCallback,
        cancelled: CancelCheck,
    ) -> ASRResult:
        language = validate_language(language)
        _check_cancel(cancelled)
        raw = self._model.transcribe(
            str(audio_path),
            language=language,
            word_timestamps=self._word_timestamps,
            verbose=False,
        )
        _check_cancel(cancelled)
        segments = tuple(
            ASRSegment(
                float(item["start"]),
                float(item["end"]),
                str(item["text"]),
                tuple(dict(word) for word in item.get("words", ())),
            )
            for item in raw.get("segments", ())
        )
        progress(1.0)
        return ASRResult(language, segments, metadata={"engine": self.name})


class DummyEngine:
    """Dependency-free deterministic engine used by tests and diagnostics."""

    name = "dummy"
    device = "cpu"

    def __init__(self, settings: ASRSettings) -> None:
        self._text = settings.dummy_text
        self._steps = settings.dummy_steps
        self._delay = settings.dummy_step_delay

    def transcribe(
        self,
        audio_path: Path,
        *,
        language: str,
        progress: ProgressCallback,
        cancelled: CancelCheck,
    ) -> ASRResult:
        language = validate_language(language)
        for step in range(self._steps):
            _check_cancel(cancelled)
            if self._delay:
                time.sleep(self._delay)
            progress((step + 1) / self._steps)
        _check_cancel(cancelled)
        text = self._text.format(filename=audio_path.name, language=language)
        return ASRResult(
            language,
            (ASRSegment(0.0, 1.0, text),),
            1.0,
            {"engine": self.name},
        )


def create_engine(settings: ASRSettings) -> EngineSelection:
    """Create the requested engine and report every backend fallback.

    An explicit CUDA request is never converted to CPU.  If Faster-Whisper is
    unavailable, OpenAI Whisper is attempted with the same device request.
    """

    if settings.backend == "dummy":
        engine = DummyEngine(settings)
        return EngineSelection(engine, engine.name, engine.device)
    if settings.backend == "openai-whisper":
        engine = OpenAIWhisperEngine(settings)
        return EngineSelection(engine, engine.name, engine.device)

    try:
        engine = FasterWhisperEngine(settings)
        return EngineSelection(engine, engine.name, engine.device)
    except ASRDeviceError:
        raise
    except (ASRDependencyError, ASRError) as primary_error:
        if not settings.allow_openai_fallback:
            raise
        fallback = OpenAIWhisperEngine(settings)
        return EngineSelection(
            fallback,
            fallback.name,
            fallback.device,
            f"faster-whisper unavailable: {primary_error}",
        )


__all__ = [
    "ASRDependencyError",
    "ASRDeviceError",
    "ASREngine",
    "ASRError",
    "ASRResult",
    "ASRSegment",
    "ASRSettings",
    "DummyEngine",
    "EngineSelection",
    "TranscriptionCancelled",
    "create_engine",
    "resolve_compute_type",
    "resolve_device",
    "validate_language",
]
