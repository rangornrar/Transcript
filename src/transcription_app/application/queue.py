"""Orchestrateur en arrière-plan : aucun traitement lourd sur le thread Tk."""

from collections.abc import Callable
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock, Thread
import math
import time
from transcription_app.domain.models import JobStatus, TranscriptionJob
from transcription_app.domain.segments import (
    collapse_repetition_cascades,
    merge_channel_segments,
)
from transcription_app.infrastructure.export import export_segments
from transcription_app.infrastructure.persistence import ProjectStore
from transcription_app.infrastructure.transcription import TranscriptionEngine
from transcription_app.infrastructure.quality import profile_for
from transcription_app.infrastructure.diarization import LocalSpeakerDiarizer
from transcription_app.infrastructure.speaker_profiles import SpeakerProfileStore
from transcription_app.infrastructure.audio import AudioPreprocessor, PreparedSource
from transcription_app.infrastructure.refinement import TranscriptRefiner


class JobQueue:
    def __init__(
        self,
        engine: TranscriptionEngine,
        store: ProjectStore,
        on_update: Callable[[TranscriptionJob], None],
    ) -> None:
        self.engine, self.store, self.on_update = engine, store, on_update
        self.diarizer = LocalSpeakerDiarizer()
        self.speaker_profiles = SpeakerProfileStore(Path(".transcript") / "speaker_profiles.json")
        self.audio = AudioPreprocessor()
        self.refiner = TranscriptRefiner()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="transcript")
        self._cancel: dict[str, Event] = {}
        self._lock = Lock()
        self._notify_lock = Lock()

    def submit(self, job: TranscriptionJob) -> None:
        with self._lock:
            self._cancel[job.id] = Event()
        self.store.save_job(job)
        self.on_update(job)
        # Le moteur est capturé ici : un changement ultérieur dans l'UI ne peut
        # pas modifier une tâche déjà soumise.
        try:
            self.executor.submit(self._run, job, self.engine)
        except RuntimeError as exc:
            job.status = JobStatus.ERROR
            job.stage = "Impossible de démarrer le traitement"
            job.error = str(exc)
            self._notify(job)

    def cancel(self, job_id: str) -> None:
        with self._lock:
            if job_id in self._cancel:
                self._cancel[job_id].set()

    def _run(self, job: TranscriptionJob, engine: TranscriptionEngine) -> None:
        with self._lock:
            token = self._cancel.setdefault(job.id, Event())
        prepared = PreparedSource(job.source, job.source)
        heartbeat_stop = Event()
        heartbeat = Thread(
            target=self._heartbeat_loop,
            args=(job, heartbeat_stop),
            name=f"heartbeat-{job.id}",
            daemon=True,
        )
        heartbeat.start()
        try:
            has_word_timestamps = any(segment.words for segment in job.raw_segments)
            resume_from_transcription = (
                job.resume_enabled
                and bool(job.raw_segments)
                and (not job.diarization or has_word_timestamps)
            )
            job.error = None
            job.status = JobStatus.PREPARING
            job.stage = "Analyse du fichier"
            job.progress = 0.02
            self._notify(job)
            if token.is_set():
                raise InterruptedError("Traitement annulé avant démarrage")
            if not job.source.exists():
                raise FileNotFoundError(job.source)
            if (
                job.resume_enabled
                and job.raw_segments
                and job.diarization
                and not has_word_timestamps
            ):
                self._log(
                    job,
                    "Ancien checkpoint sans timestamps de mots : nouvelle transcription "
                    "nécessaire pour la diarisation avancée.",
                )

            if resume_from_transcription:
                job.stage = "Reprise depuis le checkpoint de transcription"
                job.progress = 0.76
                job.segments = [
                    type(segment).from_dict(segment.to_dict())
                    for segment in (
                        job.segments
                        if job.refinement_complete and job.segments
                        else job.raw_segments
                    )
                ]
                self._notify(job)
            else:
                prepared = self.audio.prepare(
                    job.source,
                    job.audio_enhancement_mode,
                    lambda message: self._log(job, message),
                    lambda value: self._prepare_progress(job, value),
                    token.is_set,
                    job.stereo_mode,
                )
                job.audio_analysis = dict(prepared.analysis)

                job.status = JobStatus.TRANSCRIBING
                job.stage = "Transcription"
                job.runtime_device = getattr(engine, "runtime_device", lambda: "")()
                profile = profile_for(
                    job.preset,
                    job.vocabulary,
                    job.context,
                    job.participants,
                )
                # Les timestamps mot a mot sont necessaires pour aligner les
                # intervenants, mais ils ralentissent fortement Whisper large.
                # Les timestamps de segments restent toujours disponibles.
                if not job.diarization:
                    profile = replace(profile, word_timestamps=False)
                processing_paths = prepared.channel_paths or [prepared.processing_path]
                channel_results: list[list[object]] = []
                for channel_index, processing_path in enumerate(processing_paths, 1):
                    channel_segments = engine.transcribe(
                        processing_path,
                        job.language,
                        job.model,
                        lambda value, index=channel_index: self._channel_progress(
                            job, value, index, len(processing_paths)
                        ),
                        token.is_set,
                        profile,
                    )
                    for segment in channel_segments:
                        segment.source_channel = (
                            channel_index if len(processing_paths) > 1 else None
                        )
                        if len(processing_paths) > 1 and not job.diarization:
                            segment.speaker_id = f"CANAL_{channel_index}"
                            segment.speaker = f"Canal {channel_index}"
                    channel_results.append(channel_segments)
                job.channel_mode = (
                    f"{len(processing_paths)} canaux séparés"
                    if len(processing_paths) > 1
                    else "Mono"
                )
                job.segments = (
                    merge_channel_segments(channel_results)
                    if len(channel_results) > 1
                    else channel_results[0]
                )
                job.raw_segments = [
                    type(segment).from_dict(segment.to_dict()) for segment in job.segments
                ]
                job.segments, cascades = collapse_repetition_cascades(job.segments)
                if cascades:
                    self._log(
                        job,
                        f"{len(cascades)} boucle(s) de répétition détectée(s) et isolée(s). "
                        "La transcription brute reste conservée.",
                    )
                job.refinement_complete = False
                self._notify(job)  # checkpoint immédiatement après l'inférence
            profile = profile_for(
                job.preset,
                job.vocabulary,
                job.context,
                job.participants,
            )
            if not job.diarization:
                profile = replace(profile, word_timestamps=False)
            if job.second_pass_enabled and not job.refinement_complete:
                job.stage = "Seconde passe sur les passages incertains"
                job.progress = 0.70
                self._notify(job)
                job.segments = self.refiner.refine(
                    engine,
                    prepared.processing_path,
                    job.segments,
                    job.language,
                    job.model,
                    profile,
                    lambda value: self._refinement_progress(job, value),
                    token.is_set,
                    lambda message: self._log(job, message),
                    source_paths=prepared.channel_paths or None,
                )
                job.refinement_complete = True
                self._notify(job)
            if token.is_set():
                job.status, job.stage = JobStatus.CANCELLED, "Annulé"
                self._notify(job)
                return
            if job.diarization:
                job.status, job.stage, job.progress = (
                    JobStatus.DIARIZING,
                    "Séparation des voix",
                    0.78,
                )
                self._notify(job)
                job.segments = self.diarizer.assign(
                    prepared.processing_path,
                    job.segments,
                    job.speaker_count,
                    self.speaker_profiles.load(),
                    lambda message: self._log(job, message),
                    lambda value: self._diar_progress(job, value),
                    token.is_set,
                )
            job.status = JobStatus.EXPORTING
            job.stage = "Export"
            job.progress = 0.92
            self._notify(job)
            export_dir = Path(job.output_dir) if job.output_dir else job.source.parent
            raw_path = export_segments(
                job.raw_segments, job.source, export_dir, "txt", name_suffix="__brut"
            )
            job.output_paths = [str(raw_path)]
            for fmt in job.exports:
                job.output_paths.append(
                    str(export_segments(job.segments, job.source, export_dir, fmt))
                )
            job.status, job.stage, job.progress = JobStatus.COMPLETED, "Terminé", 1.0
        except InterruptedError:
            job.status, job.stage = JobStatus.CANCELLED, "Annulé"
        except Exception as exc:  # surfaced to UI and persisted; never silent
            job.status, job.stage, job.error = JobStatus.ERROR, "Erreur", str(exc)
        finally:
            heartbeat_stop.set()
            heartbeat.join(timeout=1.0)
            try:
                prepared.cleanup()
            except Exception as exc:
                if job.status == JobStatus.COMPLETED:
                    job.status = JobStatus.ERROR
                    job.stage = "Nettoyage des fichiers temporaires impossible"
                    job.error = str(exc)
                elif not job.error:
                    job.error = f"Nettoyage des fichiers temporaires impossible : {exc}"
            self._notify(job)

    def _prepare_progress(self, job: TranscriptionJob, progress: float) -> None:
        job.progress = min(0.14, 0.02 + self._normalized_progress(progress) * 0.12)
        self._notify(job)

    def _progress(self, job: TranscriptionJob, progress: float) -> None:
        job.progress = min(0.69, 0.14 + self._normalized_progress(progress) * 0.55)
        self._notify(job)

    def _channel_progress(
        self,
        job: TranscriptionJob,
        progress: float,
        channel_index: int,
        channel_count: int,
    ) -> None:
        combined = ((channel_index - 1) + progress) / max(1, channel_count)
        self._progress(job, combined)

    def _refinement_progress(self, job: TranscriptionJob, progress: float) -> None:
        job.progress = min(0.77, 0.70 + self._normalized_progress(progress) * 0.07)
        self._notify(job)

    def _diar_progress(self, job: TranscriptionJob, progress: float) -> None:
        job.progress = min(0.91, 0.78 + self._normalized_progress(progress) * 0.13)
        self._notify(job)

    def _log(self, job: TranscriptionJob, message: str) -> None:
        job.stage = message
        self._notify(job)

    def _notify(self, job: TranscriptionJob) -> None:
        # La publication UI reste garantie même si SQLite est momentanément
        # indisponible (fichier verrouillé, disque plein, fermeture en cours).
        with self._notify_lock:
            try:
                self.store.save_job(job)
            except Exception as exc:
                if job.status not in {JobStatus.ERROR, JobStatus.CANCELLED}:
                    job.stage = f"{job.stage} · sauvegarde à vérifier"
                job.error = job.error or f"Sauvegarde du projet impossible : {exc}"
            try:
                self.on_update(job)
            except Exception:
                # Un callback d'interface défaillant ne doit jamais interrompre
                # le worker ni masquer l'erreur réelle du traitement.
                pass

    @staticmethod
    def _normalized_progress(value: float) -> float:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, numeric)) if math.isfinite(numeric) else 0.0

    def _heartbeat_loop(self, job: TranscriptionJob, stop: Event) -> None:
        started = time.monotonic()
        while not stop.wait(10.0):
            if job.status not in {
                JobStatus.PREPARING,
                JobStatus.TRANSCRIBING,
                JobStatus.DIARIZING,
                JobStatus.EXPORTING,
            }:
                continue
            elapsed = int(time.monotonic() - started)
            job.stage = f"{job.stage.split(' · toujours en cours')[0]} · toujours en cours ({elapsed}s)"
            # Un moteur peut rester plusieurs dizaines de secondes dans un
            # appel natif sans rappeler progress(). Cet événement rend cette
            # situation visible dans l'UI et rafraîchit le checkpoint SQLite.
            self._notify(job)

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
