"""Contrôleur applicatif entre l'interface, le worker et la persistence."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from queue import Empty
from typing import Any, Iterable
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
        self._worker_config: WorkerSettings | None = None
        self._inflight: set[str] = set()
        self._rediarizing: set[str] = set()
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
        self._ensure_worker(require_current_settings=True)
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
                    profile=spec.profile,
                    enhancement=spec.audio_enhancement,
                    vocabulary=spec.vocabulary,
                    participants=spec.participants,
                    context=spec.context,
                    diarization_backend=spec.diarization_backend,
                    min_speakers=spec.min_speakers,
                    max_speakers=spec.max_speakers,
                )
            )
            self._inflight.add(job.id)
            submitted.append(job)
        self.pending.clear()
        return submitted

    def _ensure_worker(self, *, require_current_settings: bool) -> None:
        """Ouvre le worker, ou réutilise celui qui tourne (modèle déjà chargé)."""

        settings = self._worker_settings()
        if self._worker and self._worker.is_alive:
            if require_current_settings and settings != self._worker_config:
                # Moteur, modèle ou matériel modifiés : ils sont figés dans le
                # worker. On ne le remplace que s'il n'a plus rien à traiter.
                if self.busy():
                    raise RuntimeError(
                        "Le moteur, le modèle ou le matériel ont changé pendant qu'une transcription "
                        "est en cours. Attendez la fin de la file, puis relancez ces fichiers."
                    )
                self._worker.shutdown()
                self._worker = None
        if not (self._worker and self._worker.is_alive):
            self._worker = TranscriptionWorker(settings)
            self._worker.start()
            self._worker_config = settings

    def can_rediarize(self, job_id: str) -> tuple[bool, str]:
        result = self.result(job_id) or {}
        job = self.jobs.get(job_id)
        if job is None:
            return False, "Transcription introuvable."
        if job_id in self._inflight:
            return False, "Ce fichier est déjà en cours de traitement."
        if not result.get("raw_segments"):
            return False, "Aucune transcription brute n'est enregistrée pour ce fichier (ancienne version ?)."
        source = Path(str(result.get("source") or job.spec.source))
        if not source.is_file():
            return False, f"Le fichier audio d'origine est introuvable : {source}"
        return True, ""

    def rediarize(
        self,
        job_id: str,
        *,
        speaker_count: int | None = None,
        min_speakers: int | None = None,
        max_speakers: int | None = None,
        backend: str | None = None,
    ) -> None:
        """Relance la seule séparation des voix sur une transcription enregistrée."""

        ok, reason = self.can_rediarize(job_id)
        if not ok:
            raise RuntimeError(reason)
        job = self.jobs[job_id]
        result = self.result(job_id) or {}
        self._ensure_worker(require_current_settings=False)
        self._rediarizing.add(job_id)
        self._inflight.add(job_id)
        job.status = JobStatus.DIARIZING
        job.stage = "Séparation des voix"
        job.progress = 0.0
        job.updated_at = time.time()
        self.store.save_job(job)
        assert self._worker is not None
        self._worker.rediarize(
            {
                "job_id": job_id,
                "input_path": str(result.get("source") or job.spec.source),
                "language": job.spec.language.value,
                "exports": list(job.spec.exports),
                "output_dir": str(job.spec.output_dir) if job.spec.output_dir else None,
                "diarization_backend": backend or self.config.diarization_backend,
                "speaker_count": speaker_count,
                "min_speakers": min_speakers,
                "max_speakers": max_speakers,
                "raw_segments": result.get("raw_segments") or [],
                "metadata": result.get("metadata") or {},
                "previous_output_paths": result.get("output_paths") or [],
            }
        )

    def is_inflight(self, job_id: str) -> bool:
        return job_id in self._inflight

    def busy(self) -> bool:
        """Vrai tant qu'un fichier soumis n'est ni terminé, ni annulé, ni en erreur."""

        return bool(self._inflight)

    def reload_jobs(self) -> None:
        """Recharge l'historique après un import (les travaux en cours sont conservés)."""

        for job in self.store.list_jobs():
            self.jobs.setdefault(job.id, job)

    # ---- Diarisation et relecture -------------------------------------------
    def pyannote_status(self) -> tuple[bool, str]:
        from ..infrastructure.diarization import PyannoteDiarizer

        return PyannoteDiarizer(self.config.pyannote_dir(self.paths)).available()

    def download_pyannote(self, token: str) -> Path:
        from ..infrastructure.diarization import download_pyannote_model

        return download_pyannote_model(self.config.pyannote_dir(self.paths), token)

    def profile_store(self):
        from ..infrastructure.diarization import SpeakerProfileStore

        return SpeakerProfileStore(self.paths.speaker_profiles)

    def enroll_speaker(self, job_id: str, speaker_id: str, name: str) -> None:
        """Mémorise l'empreinte d'une voix d'un résultat sous un nom choisi."""

        result = self.result(job_id) or {}
        speaker = (result.get("speakers") or {}).get(speaker_id)
        if not speaker or not speaker.get("embedding"):
            raise RuntimeError("Aucune empreinte vocale n'est disponible pour cette voix.")
        self.profile_store().enroll(name, str(speaker.get("backend", "pyannote")), speaker["embedding"])

    def save_corrections(
        self,
        job_id: str,
        segments: list[dict[str, Any]],
        speaker_names: dict[str, str],
    ) -> list[str]:
        """Conserve les corrections et produit des exports « __corrige » avec intervenants."""

        from ..infrastructure.exporting import TranscriptDocument, TranscriptSegment, export_document

        result = self.result(job_id)
        job = self.jobs.get(job_id)
        if result is None:
            raise RuntimeError("Résultat introuvable")
        result["corrected_segments"] = segments
        result["speaker_names"] = dict(speaker_names)
        for speaker_id, name in speaker_names.items():
            if speaker_id in (result.get("speakers") or {}):
                result["speakers"][speaker_id]["name"] = name
        source = Path(str(result.get("source") or (job.spec.source if job else "transcription")))
        exports = job.spec.exports if job else ("txt",)
        destination = (job.spec.output_dir if job and job.spec.output_dir else None) or source.parent
        document = TranscriptDocument.from_segments(
            source.stem,
            (
                TranscriptSegment(
                    float(item["start"]),
                    max(float(item["start"]), float(item["end"])),
                    str(item.get("text", "")),
                    speaker_names.get(str(item.get("speaker_id") or ""), item.get("speaker_name")),
                )
                for item in segments
                if str(item.get("text", "")).strip()
            ),
            source_name=source.name,
            metadata={"manually_edited": True, "language": result.get("language", "fr")},
        )
        paths = [
            str(export_document(document, destination, format_name, stem=f"{source.stem}__corrige"))
            for format_name in exports
        ]
        paths.append(str(_write_reference(destination, source, segments, speaker_names)))
        result["manual_output_paths"] = paths
        self.store.save_result(job_id, result)
        self.results[job_id] = result
        return paths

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
        if kind in {"job_completed", "job_cancelled", "job_failed"}:
            self._inflight.discard(job_id)
        elif kind in {"worker_failed", "worker_stopped"}:
            self._inflight.clear()
        job = self.jobs.get(job_id)
        if job_id in self._rediarizing and kind in {"job_cancelled", "job_failed"} and job:
            # La relance a échoué ou a été annulée : le résultat précédent reste valable.
            self._rediarizing.discard(job_id)
            job.status = JobStatus.COMPLETED
            job.stage = "Terminé"
            job.progress = 1.0
            job.updated_at = time.time()
            self.store.save_job(job)
            return
        if kind == "job_checkpoint" and job:
            # Transcription brute disponible avant la séparation des voix.
            partial = dict(event.get("result") or {})
            self.results[job_id] = partial
            self.store.save_result(job_id, partial)
            return
        if kind == "job_completed" and job_id in self._rediarizing:
            self._rediarizing.discard(job_id)
            previous = self.result(job_id) or {}
            if previous.get("corrected_segments"):
                event = dict(event)
                event["result"] = {
                    **dict(event.get("result") or {}),
                    "previous_corrected_segments": previous["corrected_segments"],
                }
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
        if loaded is None:
            loaded = _result_from_legacy(self.store.load_legacy_payload(job_id))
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
        self._inflight.clear()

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
            audio_enhancement=self.config.enhancement,
            vocabulary=self.config.vocabulary,
            participants=self.config.participants,
            context=self.config.context,
            profile=self.config.profile,
            diarization_backend=self.config.diarization_backend,
            min_speakers=self.config.min_speakers,
            max_speakers=self.config.max_speakers,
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
            pyannote_dir=str(self.config.pyannote_dir(self.paths)),
            profiles_path=str(self.paths.speaker_profiles),
            diarization_device=self.config.device,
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


def _result_from_legacy(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Ouvre une transcription V11 importée dans l'éditeur (lecture de l'ancien format)."""

    if not payload or not payload.get("segments"):
        return None
    from ..domain.models import FLAG_LOW_CONFIDENCE

    segments = []
    names: dict[str, str] = {}
    for item in payload["segments"]:
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        speaker_id = item.get("speaker_id") or item.get("speaker")
        if speaker_id:
            names.setdefault(str(speaker_id), str(item.get("speaker") or speaker_id))
        start = float(item.get("start", 0.0))
        segments.append(
            {
                "start": start,
                "end": max(start, float(item.get("end", start))),
                "text": text,
                "speaker_id": speaker_id,
                "speaker_name": names.get(str(speaker_id)) if speaker_id else None,
                "confidence": item.get("confidence"),
                "speaker_confidence": item.get("speaker_confidence"),
                "flags": [FLAG_LOW_CONFIDENCE] if item.get("uncertain") else [],
                "words": [],
            }
        )
    return {
        "language": payload.get("language", "fr"),
        "source": payload.get("source"),
        "final_segments": segments,
        "speakers": {key: {"name": value} for key, value in names.items()},
        "metadata": {"engine": f"V11 · {payload.get('engine', '')}", "warnings": ["Transcription importée de la V11"]},
    }


def _write_reference(directory: Path, source: Path, segments: list[dict[str, Any]], names: dict[str, str]) -> Path:
    """Texte et voix corrigés : référence pour scripts/compare_engines.py."""

    import json

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    payload = {
        "source": str(source),
        "segments": [
            {
                "start": float(item["start"]),
                "end": float(item["end"]),
                "text": str(item.get("text", "")),
                "speaker_name": names.get(str(item.get("speaker_id") or ""), item.get("speaker_name")),
            }
            for item in segments
            if str(item.get("text", "")).strip()
        ],
    }
    path = directory / f"{source.stem}__reference.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)
    return path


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
