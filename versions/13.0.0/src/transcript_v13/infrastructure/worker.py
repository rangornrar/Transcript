"""Supervisable sequential transcription worker for Transcript V12."""

from __future__ import annotations

from dataclasses import dataclass
from multiprocessing.context import BaseContext
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Lock, Thread
from typing import Any
import multiprocessing
import traceback

from .asr import (
    ASRSegment,
    ASRSettings,
    TranscriptionCancelled,
    create_engine,
    validate_language,
)
from .audio import AudioSettings, create_audio_chunker
from .pipeline import PipelineRequest, TranscriptionPipeline
from .exporting import TranscriptDocument, TranscriptSegment, export_document
from ..domain.models import Segment, WordToken


PROTOCOL_VERSION = 1


def _message(kind: str, **payload: Any) -> dict[str, Any]:
    return {"version": PROTOCOL_VERSION, "type": kind, **payload}


@dataclass(frozen=True, slots=True)
class WorkerSettings:
    asr: ASRSettings
    audio: AudioSettings
    pyannote_dir: str | None = None
    profiles_path: str | None = None
    diarization_device: str = "auto"


@dataclass(frozen=True, slots=True)
class TranscriptionJob:
    job_id: str
    input_path: str
    language: str
    diarization: bool = False
    speaker_count: int | None = None
    exports: tuple[str, ...] = ("txt",)
    output_dir: str | None = None
    profile: str = "prudent"
    enhancement: str = "prudent"
    vocabulary: tuple[str, ...] = ()
    participants: tuple[str, ...] = ()
    context: str = ""
    diarization_backend: str = "pyannote"
    min_speakers: int | None = None
    max_speakers: int | None = None

    def __post_init__(self) -> None:
        if not self.job_id.strip():
            raise ValueError("job_id must not be empty")
        validate_language(self.language)
        if not self.exports or "txt" not in self.exports:
            raise ValueError("TXT must remain selected")
        if self.speaker_count is not None and not 1 <= self.speaker_count <= 10:
            raise ValueError("speaker_count must be between 1 and 10")

    def to_message(self) -> dict[str, Any]:
        return _message(
            "submit",
            job_id=self.job_id,
            input_path=self.input_path,
            language=self.language,
            diarization=self.diarization,
            speaker_count=self.speaker_count,
            exports=list(self.exports),
            output_dir=self.output_dir,
            profile=self.profile,
            enhancement=self.enhancement,
            vocabulary=list(self.vocabulary),
            participants=list(self.participants),
            context=self.context,
            diarization_backend=self.diarization_backend,
            min_speakers=self.min_speakers,
            max_speakers=self.max_speakers,
        )


class TranscriptionWorker:
    """Parent-side handle for one restartable worker process."""

    def __init__(
        self,
        settings: WorkerSettings,
        *,
        context: BaseContext | None = None,
    ) -> None:
        self._settings = settings
        self._context = context or multiprocessing.get_context("spawn")
        self._commands: Any = self._context.Queue()
        self._events: Any = self._context.Queue()
        self._process: multiprocessing.Process | None = None

    @property
    def pid(self) -> int | None:
        return self._process.pid if self._process else None

    @property
    def is_alive(self) -> bool:
        return bool(self._process and self._process.is_alive())

    @property
    def exitcode(self) -> int | None:
        return self._process.exitcode if self._process else None

    def start(self) -> None:
        if self.is_alive:
            return
        self._process = self._context.Process(
            target=worker_process_main,
            args=(self._commands, self._events, self._settings),
            name="transcript-v13-worker",
            daemon=True,
        )
        self._process.start()

    def submit(self, job: TranscriptionJob) -> None:
        if not self.is_alive:
            raise RuntimeError("worker is not running")
        self._commands.put(job.to_message())

    def rediarize(self, payload: dict[str, Any]) -> None:
        """Relance la séparation des voix (message « rediarize »)."""

        if not self.is_alive:
            raise RuntimeError("worker is not running")
        self._commands.put(_message("rediarize", **payload))

    def cancel(self, job_id: str) -> None:
        if not self.is_alive:
            raise RuntimeError("worker is not running")
        self._commands.put(_message("cancel", job_id=job_id))

    def get_event(self, timeout: float | None = None) -> dict[str, Any]:
        return self._events.get(timeout=timeout)

    def shutdown(self, timeout: float = 5.0) -> None:
        process = self._process
        if not process:
            return
        if process.is_alive():
            self._commands.put(_message("shutdown"))
            process.join(timeout)
        if process.is_alive():
            process.terminate()
            process.join(timeout)
        self._process = None

    def __enter__(self) -> "TranscriptionWorker":
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.shutdown()


class _ControlState:
    def __init__(self) -> None:
        self.pending: Queue[dict[str, Any] | None] = Queue()
        self.shutdown = Event()
        self.current_cancel = Event()
        self.current_job: str | None = None
        self.cancelled_jobs: set[str] = set()
        self.lock = Lock()

    def cancelled(self, job_id: str) -> bool:
        with self.lock:
            return job_id in self.cancelled_jobs or (
                self.current_job == job_id and self.current_cancel.is_set()
            )


def _listen_for_commands(commands: Any, state: _ControlState) -> None:
    while not state.shutdown.is_set():
        command = commands.get()
        kind = command.get("type")
        if kind in {"submit", "rediarize"}:
            state.pending.put(command)
        elif kind == "cancel":
            job_id = str(command.get("job_id", ""))
            with state.lock:
                state.cancelled_jobs.add(job_id)
                if state.current_job == job_id:
                    state.current_cancel.set()
        elif kind == "shutdown":
            state.shutdown.set()
            state.current_cancel.set()
            state.pending.put(None)
            return


def worker_process_main(commands: Any, events: Any, settings: WorkerSettings) -> None:
    """Process entry point. Every emitted value is JSON-compatible."""

    from ..bundle import activate_bundled_tools

    activate_bundled_tools()
    state = _ControlState()
    listener = Thread(target=_listen_for_commands, args=(commands, state), daemon=True)
    listener.start()
    events.put(_message("worker_started"))
    try:
        # PyTorch d'abord : ses DLL CUDA/cuDNN servent ensuite à CTranslate2,
        # pyannote et OpenAI Whisper, sans mélange de versions.
        from .asr import _preload_torch

        _preload_torch()
        selection = create_engine(settings.asr)
        chunker = create_audio_chunker(settings.audio)
        pipeline = None
        if settings.audio.backend == "ffmpeg":
            workspace = Path(str(settings.audio.workspace_cache))
            pipeline = TranscriptionPipeline(
                selection.engine,
                backend=selection.backend,
                device=selection.device,
                workspace=workspace,
                pyannote_dir=Path(settings.pyannote_dir or workspace / "pyannote"),
                profiles_path=Path(settings.profiles_path) if settings.profiles_path else None,
                diarization_device=settings.diarization_device,
                ffmpeg=settings.audio.ffmpeg_executable,
                ffprobe=settings.audio.ffprobe_executable,
            )
    except Exception as exc:
        events.put(_message("worker_failed", error=str(exc), exception=type(exc).__name__))
        return

    while not state.shutdown.is_set():
        try:
            command = state.pending.get(timeout=0.1)
        except Empty:
            continue
        if command is None:
            break
        job_id = str(command["job_id"])
        language = str(command["language"])
        source = Path(str(command["input_path"]))
        diarization = bool(command.get("diarization", False))
        exports = tuple(str(value).lower() for value in command.get("exports", ("txt",)))
        output_dir = Path(str(command["output_dir"])) if command.get("output_dir") else source.parent
        with state.lock:
            state.current_job = job_id
            state.current_cancel.clear()
            pre_cancelled = job_id in state.cancelled_jobs
        if pre_cancelled:
            events.put(_message("job_cancelled", job_id=job_id))
            _finish_job(state, job_id)
            continue

        events.put(
            _message(
                "job_started",
                job_id=job_id,
                backend=selection.backend,
                device=selection.device,
                fallback_reason=selection.fallback_reason,
            )
        )
        chunks = ()

        def cancelled(job_id: str = job_id) -> bool:
            return state.shutdown.is_set() or state.cancelled(job_id)

        if pipeline is not None:
            if command.get("type") == "rediarize":
                _run_rediarize_job(pipeline, command, events, cancelled)
            else:
                _run_pipeline_job(pipeline, selection, command, events, cancelled)
            _finish_job(state, job_id)
            continue
        try:
            chunks = chunker.prepare(
                source,
                progress=lambda value: events.put(
                    _message(
                        "job_progress",
                        job_id=job_id,
                        stage="audio",
                        progress=round(0.1 * max(0.0, min(1.0, value)), 6),
                    )
                ),
                cancelled=cancelled,
            )
            all_segments: list[ASRSegment] = []
            count = len(chunks)
            for index, chunk in enumerate(chunks):
                if cancelled():
                    raise TranscriptionCancelled("transcription cancelled")

                def on_chunk_progress(value: float, *, _index: int = index) -> None:
                    fraction = (_index + max(0.0, min(1.0, value))) / count
                    events.put(
                        _message(
                            "job_progress",
                            job_id=job_id,
                            stage="transcription",
                            progress=round(0.1 + 0.68 * fraction, 6),
                        )
                    )

                result = selection.engine.transcribe(
                    chunk.path,
                    language=language,
                    progress=on_chunk_progress,
                    cancelled=cancelled,
                )
                all_segments.extend(
                    ASRSegment(
                        segment.start + chunk.offset,
                        segment.end + chunk.offset,
                        segment.text,
                        tuple(
                            {
                                **dict(word),
                                "start": float(word["start"]) + chunk.offset,
                                "end": float(word["end"]) + chunk.offset,
                            }
                            if "start" in word and "end" in word
                            else dict(word)
                            for word in segment.words
                        ),
                    )
                    for segment in result.segments
                )
            raw_segments = tuple(_domain_segment(segment) for segment in all_segments)
            final_segments = raw_segments
            # La diarisation est réservée au pipeline FFmpeg (V13).

            events.put(
                _message(
                    "job_progress",
                    job_id=job_id,
                    stage="export",
                    progress=0.94,
                )
            )
            raw_document = _export_document(source, raw_segments, language)
            final_document = _export_document(source, final_segments, language)
            output_paths = [
                str(export_document(raw_document, output_dir, "txt", stem=f"{source.stem}__brut"))
            ]
            for format_name in exports:
                output_paths.append(
                    str(export_document(final_document, output_dir, format_name, stem=source.stem))
                )

            events.put(
                _message(
                    "job_completed",
                    job_id=job_id,
                    result={
                        "language": validate_language(language),
                        "segments": [segment.to_dict() for segment in all_segments],
                        "metadata": {
                            "engine": selection.backend,
                            "device": selection.device,
                            "fallback_reason": selection.fallback_reason,
                            "diarization": diarization,
                        },
                        "final_segments": [_segment_dict(segment) for segment in final_segments],
                        "output_paths": output_paths,
                    },
                )
            )
        except TranscriptionCancelled:
            events.put(_message("job_cancelled", job_id=job_id))
        except Exception as exc:
            events.put(
                _message(
                    "job_failed",
                    job_id=job_id,
                    error=str(exc),
                    exception=type(exc).__name__,
                    traceback="".join(traceback.format_exception(exc))[-4000:],
                )
            )
        finally:
            chunker.cleanup(chunks)
            _finish_job(state, job_id)
    events.put(_message("worker_stopped"))


def _request_from_command(command: dict[str, Any]) -> PipelineRequest:
    speaker_count = command.get("speaker_count")
    return PipelineRequest(
        source=Path(str(command["input_path"])),
        language=validate_language(str(command["language"])),
        profile=str(command.get("profile", "prudent")),
        enhancement=str(command.get("enhancement", "prudent")),
        vocabulary=tuple(command.get("vocabulary") or ()),
        participants=tuple(command.get("participants") or ()),
        context=str(command.get("context") or ""),
        diarization=bool(command.get("diarization", False)),
        diarization_backend=str(command.get("diarization_backend", "pyannote")),
        num_speakers=int(speaker_count) if speaker_count else None,
        min_speakers=command.get("min_speakers"),
        max_speakers=command.get("max_speakers"),
    )


def _progress_reporter(events: Any, job_id: str) -> Any:
    def progress(stage: str, value: float, detail: str) -> None:
        events.put(
            _message(
                "job_progress",
                job_id=job_id,
                stage=stage,
                progress=round(max(0.0, min(1.0, value)), 6),
                detail=detail,
            )
        )

    return progress


def _failure(job_id: str, exc: BaseException) -> dict[str, Any]:
    return _message(
        "job_failed",
        job_id=job_id,
        error=str(exc),
        exception=type(exc).__name__,
        traceback="".join(traceback.format_exception(exc))[-4000:],
    )


def _export_formats(
    document: TranscriptDocument,
    output_dir: Path,
    formats: tuple[str, ...],
    stem: str,
    warnings: list[str],
) -> list[str]:
    """Exporte chaque format ; un format en échec devient un avertissement, pas une perte."""

    paths: list[str] = []
    for format_name in formats:
        try:
            paths.append(str(export_document(document, output_dir, format_name, stem=stem)))
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Export {format_name.upper()} impossible : {exc}")
    return paths


def _run_pipeline_job(
    pipeline: TranscriptionPipeline,
    selection: Any,
    command: dict[str, Any],
    events: Any,
    cancelled: Any,
) -> None:
    job_id = str(command["job_id"])
    request = _request_from_command(command)
    source, language = request.source, request.language
    exports = tuple(str(value).lower() for value in command.get("exports", ("txt",)))
    output_dir = Path(str(command["output_dir"])) if command.get("output_dir") else source.parent
    progress = _progress_reporter(events, job_id)
    raw_paths: list[str] = []

    def checkpoint(partial: dict[str, Any]) -> None:
        # Point de reprise : la transcription brute est écrite sur disque et
        # enregistrée dans l'historique avant la séparation des voix.
        raw = tuple(Segment.from_dict(item) for item in partial["raw_segments"])
        raw_paths.append(
            str(export_document(_export_document(source, raw, language), output_dir, "txt", stem=f"{source.stem}__brut"))
        )
        partial["source"] = str(source)
        partial["output_paths"] = list(raw_paths)
        events.put(_message("job_checkpoint", job_id=job_id, result=partial))

    try:
        result = pipeline.run(request, progress=progress, cancelled=cancelled, checkpoint=checkpoint)
        progress("export", 0.96, "Écriture des fichiers")
        warnings: list[str] = result["metadata"].setdefault("warnings", [])
        if not raw_paths:
            raw = tuple(Segment.from_dict(item) for item in result["raw_segments"])
            raw_paths.extend(
                _export_formats(_export_document(source, raw, language), output_dir, ("txt",), f"{source.stem}__brut", warnings)
            )
        final = tuple(Segment.from_dict(item) for item in result["final_segments"])
        output_paths = raw_paths + _export_formats(
            _export_document(source, final, language), output_dir, exports, source.stem, warnings
        )
        result["output_paths"] = output_paths
        result["source"] = str(source)
        result["metadata"]["fallback_reason"] = selection.fallback_reason
        result["metadata"]["diarization_requested"] = request.diarization
        events.put(_message("job_completed", job_id=job_id, result=result))
    except TranscriptionCancelled:
        events.put(_message("job_cancelled", job_id=job_id))
    except Exception as exc:
        events.put(_failure(job_id, exc))


def _run_rediarize_job(
    pipeline: TranscriptionPipeline,
    command: dict[str, Any],
    events: Any,
    cancelled: Any,
) -> None:
    """Relance la séparation des voix sur une transcription déjà enregistrée."""

    job_id = str(command["job_id"])
    request = _request_from_command({**command, "diarization": True})
    source, language = request.source, request.language
    exports = tuple(str(value).lower() for value in command.get("exports", ("txt",)))
    output_dir = Path(str(command["output_dir"])) if command.get("output_dir") else source.parent
    progress = _progress_reporter(events, job_id)
    events.put(_message("job_started", job_id=job_id, backend="séparation des voix", device="", fallback_reason=None))
    try:
        raw = [Segment.from_dict(item) for item in command.get("raw_segments") or ()]
        if not raw:
            raise RuntimeError("Aucune transcription brute n'est enregistrée pour ce fichier.")
        result = pipeline.rediarize(
            request,
            raw,
            metadata=dict(command.get("metadata") or {}),
            progress=progress,
            cancelled=cancelled,
        )
        progress("export", 0.96, "Écriture des fichiers")
        warnings: list[str] = result["metadata"].setdefault("warnings", [])
        final = tuple(Segment.from_dict(item) for item in result["final_segments"])
        result["output_paths"] = list(command.get("previous_output_paths") or ()) + _export_formats(
            _export_document(source, final, language), output_dir, exports, f"{source.stem}__voix", warnings
        )
        result["source"] = str(source)
        events.put(_message("job_completed", job_id=job_id, result=result))
    except TranscriptionCancelled:
        events.put(_message("job_cancelled", job_id=job_id))
    except Exception as exc:
        events.put(_failure(job_id, exc))


def _finish_job(state: _ControlState, job_id: str) -> None:
    with state.lock:
        state.cancelled_jobs.discard(job_id)
        state.current_job = None
        state.current_cancel.clear()


def _domain_segment(segment: ASRSegment) -> Segment:
    words = tuple(
        WordToken(
            start=float(word.get("start", segment.start)),
            end=float(word.get("end", segment.end)),
            text=str(word.get("word", word.get("text", ""))),
            probability=(
                float(word["probability"]) if word.get("probability") is not None else None
            ),
        )
        for word in segment.words
    )
    probabilities = [word.probability for word in words if word.probability is not None]
    confidence = sum(probabilities) / len(probabilities) if probabilities else None
    return Segment(segment.start, segment.end, segment.text.strip(), confidence=confidence, words=words)


def _export_document(
    source: Path,
    segments: tuple[Segment, ...],
    language: str,
) -> TranscriptDocument:
    return TranscriptDocument.from_segments(
        source.stem,
        (
            TranscriptSegment(
                segment.start,
                segment.end,
                segment.text,
                segment.speaker_name or segment.speaker_id,
            )
            for segment in segments
        ),
        source_name=source.name,
        metadata={"language": language},
    )


def _segment_dict(segment: Segment) -> dict[str, Any]:
    return {
        "start": segment.start,
        "end": segment.end,
        "text": segment.text,
        "speaker_id": segment.speaker_id,
        "speaker_name": segment.speaker_name,
        "confidence": segment.confidence,
        "words": [
            {
                "start": word.start,
                "end": word.end,
                "text": word.text,
                "probability": word.probability,
            }
            for word in segment.words
        ],
        "speaker_confidence": segment.speaker_confidence,
        "flags": list(segment.flags),
    }


__all__ = [
    "PROTOCOL_VERSION",
    "TranscriptionJob",
    "TranscriptionWorker",
    "WorkerSettings",
    "worker_process_main",
]
