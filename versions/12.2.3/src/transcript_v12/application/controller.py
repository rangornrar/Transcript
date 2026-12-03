"""Contrôleur applicatif entre l'interface, le worker et la persistence."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from queue import Empty
from typing import Any, Iterable
import os
import time
import uuid

from ..config import AppConfig, ConfigStore
from ..domain.models import Engine, Job, JobSpec, JobStatus, Language
from ..infrastructure.asr import ASRSettings
from ..infrastructure.audio import AudioSettings
from ..infrastructure.worker import (
    TranscriptionJob,
    TranscriptionWorker,
    WorkerSettings,
)
from ..models import ModelManager
from ..paths import AppPaths
from ..persistence import V12Store


@dataclass(frozen=True, slots=True)
class PendingFile:
    id: str
    source: Path


class ApplicationController:
    """État applicatif testable sans widgets Qt.

    Les fichiers restent de simples éléments en attente jusqu'au clic de
    lancement. À ce moment, les réglages sont figés dans un ``JobSpec``.
    """

    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths
        self.paths.ensure_runtime_dirs()
        self.config_store = ConfigStore(paths.settings)
        self.config = self.config_store.load()
        self.store = V12Store(paths.database)
        self.model_manager = ModelManager(self.config.effective_models_dir(paths))
        self.models = self.model_manager.discover_existing()
        self.pending: dict[str, PendingFile] = {}
        self.jobs: dict[str, Job] = {job.id: job for job in self.store.list_jobs()}
        self.results: dict[str, dict[str, Any]] = {}
        self._worker: TranscriptionWorker | None = None
        self._started_at: dict[str, float] = {}

    def add_files(self, paths: Iterable[Path | str]) -> list[PendingFile]:
        added: list[PendingFile] = []
        known = {item.source.resolve() for item in self.pending.values()}
        for value in paths:
            source = Path(value).expanduser().resolve()
            if not source.is_file() or source in known:
                continue
            item = PendingFile(uuid.uuid4().hex, source)
            self.pending[item.id] = item
            known.add(source)
            added.append(item)
        return added

    def remove_pending(self, item_id: str) -> None:
        self.pending.pop(item_id, None)

    def clear_pending(self) -> None:
        self.pending.clear()

    def save_config(self, config: AppConfig) -> None:
        self.config_store.save(config)
        self.config = config
        self.model_manager = ModelManager(config.effective_models_dir(self.paths))
        self.models = self.model_manager.discover_existing()

    def preflight(self) -> tuple[bool, str]:
        if not self.pending:
            return False, "Ajoutez au moins un fichier audio ou vidéo."
        engine = self.config.engine
        model = self.config.model
        if self._selected_descriptor() is None:
            return (
                False,
                f"Le modèle {model} n'est pas installé dans un cache connu. "
                "Ouvrez Réglages pour choisir le répertoire commun ou lancer un téléchargement explicite.",
            )
        return True, "Prêt"

    def model_preflight(self) -> tuple[bool, str]:
        """Validate the selected local model without requiring queued files."""

        if self._selected_descriptor() is None:
            return (
                False,
                f"Le modèle {self.config.model} n'est pas installé dans un cache connu.",
            )
        return True, "Prêt"

    def worker_settings(self) -> WorkerSettings:
        """Return the serializable settings used by batch and live workers."""

        return self._worker_settings()

    def download_recommended_model(self) -> None:
        if self.config.engine != "faster-whisper":
            raise RuntimeError(
                "Le téléchargement guidé est disponible pour Faster-Whisper. "
                "Les modèles OpenAI Whisper existants restent détectés en lecture seule."
            )
        repository = _faster_repository(self.config.model)

        def downloader(model_id: str, target: Path) -> None:
            try:
                from huggingface_hub import snapshot_download
            except ImportError as exc:
                raise RuntimeError("huggingface-hub est requis pour télécharger ce modèle") from exc
            snapshot_download(repo_id=model_id, local_dir=target)

        self.model_manager.download(
            backend="faster-whisper",
            model_id=repository,
            downloader=downloader,
            confirmed=True,
        )
        self.models = self.model_manager.discover_existing()

    def start_queue(self) -> list[Job]:
        valid, reason = self.preflight()
        if not valid:
            raise RuntimeError(reason)
        if self._worker and self._worker.is_alive:
            raise RuntimeError("Une file est déjà active")
        self._worker = TranscriptionWorker(self._worker_settings())
        self._worker.start()
        submitted: list[Job] = []
        for item in tuple(self.pending.values()):
            spec = self._job_spec(item.source)
            job = Job(spec)
            self.jobs[job.id] = job
            self.store.save_job(job)
            self._worker.submit(
                TranscriptionJob(
                    job_id=job.id,
                    input_path=str(spec.source),
                    language=spec.language.value,
                    diarization=spec.diarization,
                    speaker_count=spec.speaker_count,
                    exports=spec.exports,
                    output_dir=str(spec.output_dir) if spec.output_dir else None,
                )
            )
            submitted.append(job)
        self.pending.clear()
        return submitted

    def cancel(self, job_id: str) -> None:
        if self._worker and self._worker.is_alive:
            self._worker.cancel(job_id)

    def poll(self, limit: int = 100) -> list[dict[str, Any]]:
        if not self._worker:
            return []
        events: list[dict[str, Any]] = []
        for _ in range(limit):
            try:
                event = self._worker.get_event(timeout=0)
            except Empty:
                break
            events.append(event)
            self._apply_event(event)
        return events

    def _apply_event(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        job_id = str(event.get("job_id", ""))
        job = self.jobs.get(job_id)
        if kind == "job_started" and job:
            job.status = JobStatus.TRANSCRIBING
            job.stage = "Transcription"
            job.updated_at = time.time()
            self._started_at[job_id] = time.monotonic()
            self.store.save_job(job)
        elif kind == "job_progress" and job:
            stage = str(event.get("stage", "transcription"))
            job.status = {
                "audio": JobStatus.PREPARING,
                "transcription": JobStatus.TRANSCRIBING,
                "diarization": JobStatus.DIARIZING,
                "export": JobStatus.EXPORTING,
            }.get(stage, JobStatus.TRANSCRIBING)
            job.stage = stage
            job.progress = max(0.0, min(1.0, float(event.get("progress", 0.0))))
            job.updated_at = time.time()
            self.store.save_job(job)
        elif kind == "job_completed" and job:
            result = dict(event.get("result") or {})
            job.status = JobStatus.COMPLETED
            job.stage = "Terminé"
            job.progress = 1.0
            job.updated_at = time.time()
            self.results[job_id] = result
            self.store.save_job(job)
            self.store.save_result(job_id, result)
        elif kind == "job_cancelled" and job:
            job.status = JobStatus.CANCELLED
            job.stage = "Annulé"
            job.updated_at = time.time()
            self.store.save_job(job)
        elif kind == "job_failed" and job:
            job.status = JobStatus.ERROR
            job.stage = "Erreur"
            job.error = str(event.get("error", "Erreur inconnue"))
            job.updated_at = time.time()
            self.store.save_job(job)

    def result(self, job_id: str) -> dict[str, Any] | None:
        if job_id in self.results:
            return self.results[job_id]
        loaded = self.store.load_result(job_id)
        if loaded is not None:
            self.results[job_id] = loaded
        return loaded

    def elapsed(self, job_id: str) -> float | None:
        started = self._started_at.get(job_id)
        return time.monotonic() - started if started is not None else None

    def shutdown(self) -> None:
        if self._worker:
            self._worker.shutdown()
            self._worker = None

    def _job_spec(self, source: Path) -> JobSpec:
        output = None if self.config.output_next_to_source else self.paths.data_dir / "exports"
        return JobSpec(
            source=source,
            language=Language(self.config.language),
            engine=Engine(self.config.engine),
            model=self.config.model,
            device=self.config.device,
            compute_type=self.config.compute_type,
            diarization=self.config.diarization,
            word_timestamps=self.config.word_timestamps,
            speaker_count=self.config.speaker_count,
            second_pass=self.config.second_pass,
            exports=self.config.default_exports,
            output_dir=output,
        )

    def _worker_settings(self) -> WorkerSettings:
        home = Path.home()
        shared = self.config.effective_models_dir(self.paths)
        hf_cache = home / ".cache" / "huggingface" / "hub"
        openai_cache = home / ".cache" / "whisper"
        if not hf_cache.exists():
            hf_cache = shared / "huggingface" / "hub"
        if not openai_cache.exists():
            openai_cache = shared / "whisper"
        descriptor = self._selected_descriptor()
        model_reference = str(descriptor.path) if descriptor is not None else self.config.model
        return WorkerSettings(
            asr=ASRSettings(
                backend=self.config.engine,
                model=model_reference,
                device=self.config.device,
                compute_type=self.config.compute_type,
                faster_whisper_cache=str(hf_cache),
                openai_whisper_cache=str(openai_cache),
                allow_openai_fallback=self.config.engine == "faster-whisper",
                word_timestamps=self.config.word_timestamps,
            ),
            audio=AudioSettings(
                backend="ffmpeg",
                workspace_cache=str(self.paths.temp_dir),
                chunk_seconds=900.0,
            ),
        )

    def _selected_descriptor(self):
        if self.config.engine == "openai-whisper":
            return next(
                (
                    item
                    for item in self.models
                    if item.backend == "openai-whisper" and item.model_id == self.config.model
                ),
                None,
            )
        suffix = f"faster-whisper-{self.config.model}".casefold()
        if self.config.model in {"large-v3-turbo", "turbo"}:
            suffix = "faster-whisper-large-v3-turbo"
        return next(
            (
                item
                for item in self.models
                if item.backend == "faster-whisper"
                and (
                    item.model_id.casefold() == _faster_repository(self.config.model).casefold()
                    or item.model_id.casefold().endswith(suffix)
                    or (item.source.value in {"shared", "downloaded"} and item.model_id == _faster_repository(self.config.model))
                )
            ),
            None,
        )


def _faster_repository(model: str) -> str:
    return {
        "large-v3-turbo": "dropbox-dash/faster-whisper-large-v3-turbo",
        "turbo": "dropbox-dash/faster-whisper-large-v3-turbo",
        "large-v3": "Systran/faster-whisper-large-v3",
        "distil-large-v3": "Systran/faster-distil-whisper-large-v3",
    }.get(model, f"Systran/faster-whisper-{model}")


def format_result_text(result: dict[str, Any]) -> str:
    lines: list[str] = []
    for segment in result.get("final_segments") or result.get("segments") or ():
        start = _timestamp(float(segment.get("start", 0.0)))
        speaker = segment.get("speaker_name") or segment.get("speaker_id")
        prefix = f"[{start}]" + (f" {speaker}" if speaker else "")
        lines.append(f"{prefix}\n{str(segment.get('text', '')).strip()}")
    return "\n\n".join(lines)


def _timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, value = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{value:02d}"
