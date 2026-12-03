"""ASR engines and engine-independent transcript values for Transcript V12.

Optional native dependencies are imported lazily.  Importing this module is
therefore safe in the UI process and in test environments without Whisper.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence
import ctypes
import os
import subprocess
import time
import warnings

from .decoding import DecodingProfile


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


@dataclass(frozen=True, slots=True)
class CudaRuntimeStatus:
    """Result of the lightweight Windows CUDA runtime diagnostic."""

    available: bool
    device_count: int = 0
    device_name: str = ""
    missing_libraries: tuple[str, ...] = ()
    detail: str = ""

    @property
    def display_text(self) -> str:
        if self.available:
            suffix = f" · {self.device_name}" if self.device_name else ""
            return f"GPU : CUDA disponible{suffix}"
        if self.missing_libraries:
            return "GPU : CPU actif · DLL CUDA manquantes"
        return "GPU : CPU actif · CUDA indisponible"


_CUDA_DLL_HANDLES: list[Any] = []
_CUDA_LIBRARY_HANDLES: list[Any] = []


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


@dataclass(frozen=True, slots=True)
class WindowTranscript:
    """Résultat du décodage d'une fenêtre VAD, horodaté en absolu."""

    segments: tuple[ASRSegment, ...]
    avg_logprob: float | None = None
    no_speech_prob: float | None = None
    temperature: float | None = None

    @property
    def text(self) -> str:
        return " ".join(segment.text.strip() for segment in self.segments).strip()

    @property
    def mean_word_probability(self) -> float | None:
        values = [
            float(word["probability"])
            for segment in self.segments
            for word in segment.words
            if word.get("probability") is not None
        ]
        return sum(values) / len(values) if values else None

    @property
    def score(self) -> float:
        probability = self.mean_word_probability
        if probability is not None:
            return probability
        if self.avg_logprob is not None:
            import math

            return math.exp(self.avg_logprob)
        return 0.0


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


def _windows_cuda_bin_directories() -> tuple[Path, ...]:
    if os.name != "nt":
        return ()
    candidates: list[Path] = []
    configured = os.environ.get("CUDA_PATH")
    if configured:
        candidates.append(Path(configured) / "bin")
    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    toolkit_root = program_files / "NVIDIA GPU Computing Toolkit" / "CUDA"
    if toolkit_root.is_dir():
        candidates.extend(
            path / "bin"
            for path in sorted(toolkit_root.glob("v12.*"), reverse=True)
            if path.is_dir()
        )
    cudnn_root = program_files / "NVIDIA" / "CUDNN"
    if cudnn_root.is_dir():
        candidates.extend(path for path in cudnn_root.glob("v*/*") if path.name == "bin")
        candidates.extend(path for path in cudnn_root.glob("v*/bin/*") if path.is_dir())
    # Les roues PyTorch CUDA embarquent cuBLAS et cuDNN 9 dans torch/lib :
    # CTranslate2 >= 4.5 peut les réutiliser sans installation CUDA séparée.
    candidates.extend(_python_package_library_directories())
    candidates.extend(Path(item) for item in os.environ.get("PATH", "").split(os.pathsep) if item)
    unique: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate).casefold()
        try:
            is_directory = candidate.is_dir()
        except OSError:
            is_directory = False
        if is_directory and key not in seen:
            seen.add(key)
            unique.append(candidate)
    return tuple(unique)


def _python_package_library_directories() -> list[Path]:
    import importlib.util

    directories: list[Path] = []
    spec = importlib.util.find_spec("torch")
    if spec and spec.origin:
        directories.append(Path(spec.origin).parent / "lib")
    nvidia = importlib.util.find_spec("nvidia")
    if nvidia and nvidia.submodule_search_locations:
        for root in nvidia.submodule_search_locations:
            directories.extend(path for path in Path(root).glob("*/bin") if path.is_dir())
    return directories


def _preload_torch() -> None:
    """Importe PyTorch avant CTranslate2 pour que ses DLL soient les premières chargées."""

    try:
        import torch  # noqa: F401
    except Exception:  # noqa: BLE001 - PyTorch absent ou inutilisable : CTranslate2 seul
        return


def _bundled_cuda_directories() -> tuple[Path, ...]:
    """Dossier torch/lib s'il contient un runtime CUDA 12 + cuDNN 9 complet."""

    if os.name != "nt":
        return ()
    for directory in _python_package_library_directories():
        if (directory / "cublas64_12.dll").is_file() and (directory / "cudnn_ops64_9.dll").is_file():
            return (directory,)
    return ()


def _register_windows_cuda_directories(directories: Sequence[Path]) -> None:
    if os.name != "nt" or not hasattr(os, "add_dll_directory"):
        return
    registered = {str(getattr(handle, "path", "")).casefold() for handle in _CUDA_DLL_HANDLES}
    for directory in directories:
        if str(directory).casefold() in registered:
            continue
        try:
            _CUDA_DLL_HANDLES.append(os.add_dll_directory(str(directory)))
        except OSError:
            continue


def _load_windows_library(name: str, directories: Sequence[Path]) -> bool:
    for directory in directories:
        candidate = directory / name
        if not candidate.is_file():
            continue
        try:
            _CUDA_LIBRARY_HANDLES.append(ctypes.WinDLL(str(candidate)))
        except OSError:
            continue
        return True
    return False


def _nvidia_device_name() -> str:
    try:
        completed = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout.splitlines()[0].strip() if completed.returncode == 0 and completed.stdout else ""


@lru_cache(maxsize=1)
def detect_cuda_runtime() -> CudaRuntimeStatus:
    """Detect a usable CTranslate2 CUDA runtime without loading a model."""

    # Un seul jeu de DLL CUDA/cuDNN par processus. Si PyTorch fournit les
    # siennes, on les charge EN PREMIER et on ignore les installations
    # système : mélanger un cuDNN 9 système plus ancien avec celui de PyTorch
    # provoque « WinError 127 … cudnn_engines_precompiled64_9.dll » dès que
    # pyannote ou OpenAI Whisper utilisent cuDNN.
    _preload_torch()
    bundled = _bundled_cuda_directories()
    directories = bundled or _windows_cuda_bin_directories()
    _register_windows_cuda_directories(directories)
    missing: tuple[str, ...] = ()
    if os.name == "nt":
        absent: list[str] = []
        if not _load_windows_library("cublas64_12.dll", directories):
            absent.append("cublas64_12.dll")
        # CTranslate2 4.4 utilise cuDNN 8, CTranslate2 >= 4.5 utilise cuDNN 9.
        if not (
            _load_windows_library("cudnn_ops64_9.dll", directories)
            or _load_windows_library("cudnn_ops_infer64_8.dll", directories)
        ):
            absent.append("cudnn_ops64_9.dll")
        missing = tuple(absent)
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message="pkg_resources is deprecated as an API.*",
                category=UserWarning,
            )
            import ctranslate2
    except (ImportError, OSError) as exc:
        return CudaRuntimeStatus(False, missing_libraries=missing, detail=str(exc))
    try:
        count = int(ctranslate2.get_cuda_device_count())
    except (AttributeError, RuntimeError) as exc:
        return CudaRuntimeStatus(False, missing_libraries=missing, detail=str(exc))
    available = count > 0 and not missing
    detail = "CUDA prêt pour CTranslate2" if available else "CUDA incomplet ou aucun périphérique"
    return CudaRuntimeStatus(available, count, _nvidia_device_name(), missing, detail)


def _ctranslate_cuda_available() -> bool:
    return detect_cuda_runtime().available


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


def _release_cuda_memory() -> None:
    import gc

    gc.collect()
    try:
        import torch
    except ImportError:
        return
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def _mean(values: Sequence[float | None]) -> float | None:
    cleaned = [float(value) for value in values if value is not None]
    return sum(cleaned) / len(cleaned) if cleaned else None


def _absolute_segment(start: float, end: float, text: str, words: Sequence[Mapping[str, Any]], offset: float) -> ASRSegment:
    absolute_start = max(0.0, offset + float(start))
    absolute_end = max(absolute_start, offset + float(end))
    absolute_words = []
    for word in words:
        if word.get("start") is None or word.get("end") is None:
            continue
        word_start = max(0.0, offset + float(word["start"]))
        absolute_words.append(
            {
                "start": word_start,
                "end": max(word_start, offset + float(word["end"])),
                "word": str(word.get("word", word.get("text", ""))),
                "probability": (
                    float(word["probability"]) if word.get("probability") is not None else None
                ),
            }
        )
    return ASRSegment(absolute_start, absolute_end, str(text), tuple(absolute_words))


class FasterWhisperEngine:
    """Faster-Whisper (CTranslate2). Le modèle est chargé à la demande et peut
    être libéré pour laisser la VRAM à la diarisation."""

    name = "faster-whisper"

    def __init__(self, settings: ASRSettings) -> None:
        try:
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message="pkg_resources is deprecated as an API.*",
                    category=UserWarning,
                )
                from faster_whisper import WhisperModel  # noqa: F401
        except ImportError as exc:
            raise ASRDependencyError("faster-whisper is not installed") from exc
        self._settings = settings
        self.device = resolve_device(settings.device, cuda_available=_ctranslate_cuda_available)
        self._compute_type = resolve_compute_type(settings.compute_type, self.device)
        self._model_instance: Any = None
        self._word_timestamps = settings.word_timestamps
        self._model  # chargement immédiat : une erreur de modèle doit apparaître au démarrage

    @property
    def _model(self) -> Any:
        if self._model_instance is None:
            from faster_whisper import WhisperModel

            try:
                self._model_instance = WhisperModel(
                    self._settings.model,
                    device=self.device,
                    compute_type=self._compute_type,
                    download_root=self._settings.faster_whisper_cache,
                )
            except Exception as exc:
                raise ASRError(f"unable to initialize faster-whisper: {exc}") from exc
        return self._model_instance

    def unload(self) -> None:
        self._model_instance = None
        _release_cuda_memory()

    def transcribe_window(
        self,
        audio: Any,
        *,
        offset: float,
        language: str,
        profile: DecodingProfile,
        cancelled: CancelCheck,
    ) -> WindowTranscript:
        language = validate_language(language)
        _check_cancel(cancelled)
        segments_iter, _info = self._model.transcribe(
            audio,
            language=language,
            task="transcribe",
            beam_size=profile.beam_size,
            best_of=profile.best_of,
            patience=profile.patience,
            temperature=list(profile.temperatures),
            compression_ratio_threshold=profile.compression_ratio_threshold,
            log_prob_threshold=profile.log_prob_threshold,
            no_speech_threshold=profile.no_speech_threshold,
            condition_on_previous_text=profile.condition_on_previous_text,
            initial_prompt=profile.prompt,
            word_timestamps=True,
            vad_filter=False,
        )
        segments: list[ASRSegment] = []
        logprobs: list[float | None] = []
        no_speech: list[float | None] = []
        temperature: float | None = None
        for segment in segments_iter:
            _check_cancel(cancelled)
            words = [
                {
                    "start": word.start,
                    "end": word.end,
                    "word": word.word,
                    "probability": word.probability,
                }
                for word in (getattr(segment, "words", None) or ())
            ]
            segments.append(_absolute_segment(segment.start, segment.end, segment.text, words, offset))
            logprobs.append(getattr(segment, "avg_logprob", None))
            no_speech.append(getattr(segment, "no_speech_prob", None))
            temperature = getattr(segment, "temperature", temperature)
        return WindowTranscript(
            tuple(segments),
            _mean(logprobs),
            max((value for value in no_speech if value is not None), default=None),
            temperature,
        )

    def transcribe(
        self,
        audio_path: Path,
        *,
        language: str,
        progress: ProgressCallback,
        cancelled: CancelCheck,
    ) -> ASRResult:
        """Transcription directe d'un fichier (micro en direct, diagnostics)."""

        language = validate_language(language)
        _check_cancel(cancelled)
        segments_iter, info = self._model.transcribe(
            str(audio_path),
            language=language,
            word_timestamps=self._word_timestamps,
            condition_on_previous_text=False,
            vad_filter=True,
        )
        duration = float(getattr(info, "duration", 0.0) or 0.0)
        output: list[ASRSegment] = []
        for segment in segments_iter:
            _check_cancel(cancelled)
            words = [
                {"start": w.start, "end": w.end, "word": w.word, "probability": w.probability}
                for w in (getattr(segment, "words", None) or ())
            ]
            output.append(_absolute_segment(segment.start, segment.end, segment.text, words, 0.0))
            if duration > 0:
                progress(min(1.0, float(segment.end) / duration))
        progress(1.0)
        return ASRResult(language, tuple(output), duration or None, {"engine": self.name})


class OpenAIWhisperEngine:
    """OpenAI Whisper (PyTorch), conservé car apprécié pour sa ponctuation."""

    name = "openai-whisper"

    def __init__(self, settings: ASRSettings) -> None:
        try:
            import whisper  # noqa: F401
        except ImportError as exc:
            raise ASRDependencyError("openai-whisper is not installed") from exc
        self._settings = settings
        self.device = resolve_device(settings.device, cuda_available=_torch_cuda_available)
        self._model_instance: Any = None
        self._word_timestamps = settings.word_timestamps
        self._model

    @property
    def _model(self) -> Any:
        if self._model_instance is None:
            import whisper

            try:
                self._model_instance = whisper.load_model(
                    self._settings.model,
                    device=self.device,
                    download_root=self._settings.openai_whisper_cache,
                )
            except Exception as exc:
                raise ASRError(f"unable to initialize openai-whisper: {exc}") from exc
        return self._model_instance

    def unload(self) -> None:
        self._model_instance = None
        _release_cuda_memory()

    def _run(self, audio: Any, **options: Any) -> dict[str, Any]:
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Failed to launch Triton kernels.*")
            warnings.filterwarnings("ignore", message=".*FP16 is not supported on CPU.*")
            return self._model.transcribe(audio, fp16=self.device == "cuda", verbose=None, **options)

    def transcribe_window(
        self,
        audio: Any,
        *,
        offset: float,
        language: str,
        profile: DecodingProfile,
        cancelled: CancelCheck,
    ) -> WindowTranscript:
        language = validate_language(language)
        _check_cancel(cancelled)
        options: dict[str, Any] = {
            "language": language,
            "task": "transcribe",
            "temperature": tuple(profile.temperatures),
            "compression_ratio_threshold": profile.compression_ratio_threshold,
            "logprob_threshold": profile.log_prob_threshold,
            "no_speech_threshold": profile.no_speech_threshold,
            "condition_on_previous_text": profile.condition_on_previous_text,
            "initial_prompt": profile.prompt,
            "word_timestamps": True,
            "best_of": profile.best_of,
        }
        if profile.beam_size > 1:
            options["beam_size"] = profile.beam_size
            options["patience"] = profile.patience
        raw = self._run(audio, **options)
        _check_cancel(cancelled)
        items = list(raw.get("segments", ()))
        segments = tuple(
            _absolute_segment(
                item.get("start", 0.0),
                item.get("end", 0.0),
                item.get("text", ""),
                item.get("words", ()),
                offset,
            )
            for item in items
        )
        return WindowTranscript(
            segments,
            _mean([item.get("avg_logprob") for item in items]),
            max((float(item["no_speech_prob"]) for item in items if item.get("no_speech_prob") is not None), default=None),
            items[-1].get("temperature") if items else None,
        )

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
        raw = self._run(
            str(audio_path),
            language=language,
            word_timestamps=self._word_timestamps,
            condition_on_previous_text=False,
        )
        _check_cancel(cancelled)
        segments = tuple(
            _absolute_segment(item["start"], item["end"], item["text"], item.get("words", ()), 0.0)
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

    def unload(self) -> None:
        return None

    def transcribe_window(
        self,
        audio: Any,
        *,
        offset: float,
        language: str,
        profile: DecodingProfile,
        cancelled: CancelCheck,
    ) -> WindowTranscript:
        language = validate_language(language)
        _check_cancel(cancelled)
        if self._delay:
            time.sleep(self._delay)
        duration = max(0.2, len(audio) / 16_000) if hasattr(audio, "__len__") else 1.0
        tokens = self._text.format(filename="audio", language=language).split() or ["…"]
        step = duration / len(tokens)
        words = tuple(
            {
                "start": offset + index * step,
                "end": offset + (index + 1) * step,
                "word": (" " if index else "") + token,
                "probability": 0.9,
            }
            for index, token in enumerate(tokens)
        )
        return WindowTranscript(
            (ASRSegment(offset, offset + duration, " ".join(tokens), words),),
            -0.1,
            0.01,
            0.0,
        )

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
    "CudaRuntimeStatus",
    "DummyEngine",
    "EngineSelection",
    "TranscriptionCancelled",
    "WindowTranscript",
    "create_engine",
    "detect_cuda_runtime",
    "resolve_compute_type",
    "resolve_device",
    "validate_language",
]
