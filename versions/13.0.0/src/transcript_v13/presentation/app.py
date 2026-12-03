"""Bootstrap et câblage de l'application desktop V12."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from threading import Thread
from typing import Any
import os
import sys

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from .. import __version__
from ..application.controller import ApplicationController
from ..bundle import activate_bundled_tools
from ..infrastructure.microphone import MicrophoneConfig, MicrophoneRecorder, MicrophoneUnavailable
from ..infrastructure.live_transcription import LiveTranscriptionSession
from ..infrastructure.asr import detect_cuda_runtime
from ..infrastructure.exporting import (
    TranscriptDocument,
    TranscriptSegment,
    export_document,
)
from ..paths import resolve_paths
from .main_window import MainWindow
from .theme import apply_theme


class DesktopRuntime(QObject):
    downloadFinished = Signal(bool, str)
    pyannoteFinished = Signal(bool, str)
    accelerationFinished = Signal(bool, str, str)
    microphoneEvent = Signal(dict)
    microphoneFinalized = Signal(bool, str, str)

    def __init__(self, window: MainWindow, controller: ApplicationController) -> None:
        super().__init__(window)
        self.window = window
        self.controller = controller
        self.microphone: MicrophoneRecorder | None = None
        self.live_session: LiveTranscriptionSession | None = None
        self._job_meta: dict[str, str] = {}
        self.timer = QTimer(self)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self._poll)
        self.timer.start()
        self.downloadFinished.connect(self._download_finished)
        self.accelerationFinished.connect(self._acceleration_finished)
        self.microphoneEvent.connect(self._handle_microphone_event)
        self.microphoneFinalized.connect(self._microphone_finalized)
        self.pyannoteFinished.connect(self._pyannote_finished)
        self._connect()
        self._refresh_settings()
        self._refresh_history()
        self._refresh_pyannote()
        self._refresh_profiles()
        self.window.show_acceleration_status(None, "GPU : détection en cours…")
        Thread(target=self._detect_acceleration, daemon=True).start()

    def _connect(self) -> None:
        self.window.filesRequested.connect(self._add_files)
        self.window.startQueueRequested.connect(self._start_queue)
        self.window.clearQueueRequested.connect(self._clear_queue)
        self.window.removeRequested.connect(self._remove)
        self.window.cancelRequested.connect(self.controller.cancel)
        self.window.resultRequested.connect(self._show_result)
        self.window.openFolderRequested.connect(self._open_folder)
        self.window.settingsRequested.connect(lambda: self.window.set_page("Réglages"))
        self.window.settingsSaveRequested.connect(self._save_settings)
        self.window.resultSaveRequested.connect(self._save_manual_result)
        self.window.correctionsSaveRequested.connect(self._save_corrections)
        self.window.enrollRequested.connect(self._enroll_speaker)
        self.window.rediarizeRequested.connect(self._rediarize)
        self.window.pyannoteDownloadRequested.connect(self._download_pyannote)
        self.window.profileRemoveRequested.connect(self._remove_profile)
        self.window.settingsResetRequested.connect(self._refresh_settings)
        self.window.legacyImportRequested.connect(self._import_legacy)
        self.window.microphoneStartRequested.connect(self._start_microphone)
        self.window.microphoneStopRequested.connect(self._stop_microphone)

    def _add_files(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(
            self.window,
            "Ajouter des fichiers audio ou vidéo",
            "",
            "Audio et vidéo (*.wav *.mp3 *.m4a *.mp4 *.flac *.webm *.mkv);;Tous les fichiers (*)",
        )
        for item in self.controller.add_files(names):
            size = item.source.stat().st_size / (1024 * 1024)
            self.window.add_job(
                item.id,
                item.source.name,
                media_info=f"{item.source.suffix.upper().lstrip('.')} · {size:.1f} Mo",
            )

    def _start_queue(self) -> None:
        valid, reason = self.controller.preflight()
        if not valid and "modèle" in reason.casefold():
            answer = QMessageBox.question(
                self.window,
                "Modèle absent",
                reason + "\n\nTélécharger maintenant le modèle recommandé ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self.window.set_state("active", "Téléchargement explicite du modèle…")
                Thread(target=self._download_model, daemon=True).start()
            return
        if not valid:
            QMessageBox.information(self.window, "File non prête", reason)
            return
        pending_ids = list(self.controller.pending)
        try:
            submitted = self.controller.start_queue()
        except Exception as exc:
            QMessageBox.critical(self.window, "Démarrage impossible", str(exc))
            return
        # On ne retire que les lignes « à lancer » : les fichiers en cours ou
        # terminés restent visibles dans la file.
        for item_id in pending_ids:
            self.window.remove_job(item_id)
        for job in submitted:
            self.window.add_job(
                job.id,
                job.spec.source.name,
                media_info=job.spec.source.suffix.upper().lstrip("."),
            )
        self._refresh_history()

    def _download_model(self) -> None:
        try:
            self.controller.download_recommended_model()
        except Exception as exc:
            self.downloadFinished.emit(False, str(exc))
        else:
            self.downloadFinished.emit(True, "Modèle téléchargé et validé dans le cache commun.")

    def _download_finished(self, success: bool, message: str) -> None:
        if success:
            QMessageBox.information(self.window, "Modèle disponible", message)
            self.window.set_state("ready")
        else:
            QMessageBox.critical(self.window, "Téléchargement impossible", message)
            self.window.set_state("error")

    def _detect_acceleration(self) -> None:
        status = detect_cuda_runtime()
        detail = status.detail
        if status.missing_libraries:
            detail += " · Manquantes : " + ", ".join(status.missing_libraries)
        self.accelerationFinished.emit(status.available, status.display_text, detail)

    def _acceleration_finished(self, available: bool, message: str, detail: str) -> None:
        self.window.show_acceleration_status(available, message, detail=detail)

    def _poll(self) -> None:
        if self.live_session:
            for event in self.live_session.poll():
                self._handle_microphone_event(event)
        for event in self.controller.poll():
            kind = event.get("type")
            job_id = str(event.get("job_id", ""))
            job = self.controller.jobs.get(job_id)
            if kind == "job_started" and job:
                engine = {"openai-whisper": "OpenAI Whisper", "faster-whisper": "Faster-Whisper"}.get(
                    str(event.get("backend", "")), str(event.get("backend", ""))
                )
                self._job_meta[job_id] = " · ".join(
                    part
                    for part in (
                        job.spec.source.suffix.upper().lstrip("."),
                        f"{engine} {job.spec.model}".strip(),
                        str(event.get("device", "")).upper(),
                    )
                    if part
                )
                self.window.update_job(job_id, status="En cours", progress=0)
                self.window.show_active_task(
                    job_id,
                    job.spec.source.name,
                    media_info=self._job_meta[job_id],
                    phase="Préparation",
                    detail="Décodage du média",
                    elapsed="0 s",
                    remaining="calcul en cours",
                )
            elif kind == "job_progress" and job:
                progress = float(event.get("progress", 0.0)) * 100
                stage = _stage_label(str(event.get("stage", "transcription")))
                self.window.update_job(job_id, status=stage, progress=progress)
                elapsed = self.controller.elapsed(job_id)
                fraction = float(event.get("progress", 0.0))
                remaining = (
                    "≈ " + _duration(elapsed * (1 - fraction) / fraction)
                    if elapsed and fraction >= 0.12
                    else "calcul en cours"
                )
                self.window.show_active_task(
                    job_id,
                    job.spec.source.name,
                    media_info=self._job_meta.get(job_id, job.spec.source.suffix.upper().lstrip(".")),
                    progress=progress,
                    phase=stage,
                    detail=str(event.get("detail") or "Traitement local en cours"),
                    elapsed=_duration(elapsed),
                    remaining=remaining,
                )
            elif kind == "job_completed" and job:
                self.window.update_job(job_id, status="Terminé", progress=100)
                result = self.controller.result(job_id) or {}
                self._display_result(job_id, result, job)
                self._refresh_history()
            elif kind == "job_cancelled" and job:
                self.window.update_job(job_id, status="Annulé")
                self.window.set_state("ready", "Transcription annulée")
            elif kind == "job_failed" and job:
                self.window.update_job(job_id, status="Erreur")
                self.window.show_error(
                    job_id, str(event.get("error", "Erreur inconnue")), technical=str(event.get("traceback") or "")
                )
                self._refresh_history()
            elif kind == "worker_failed":
                self.window.show_error(
                    "", str(event.get("error", "Le worker n'a pas démarré")), technical=str(event.get("traceback") or "")
                )

    def _remove(self, item_id: str) -> None:
        if item_id in self.controller.pending:
            self.controller.remove_pending(item_id)
        elif self.controller.is_inflight(item_id):
            answer = QMessageBox.question(
                self.window,
                "Fichier en cours",
                "Ce fichier est en cours ou en attente de traitement. L'annuler ?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self.controller.cancel(item_id)
            return
        self.window.remove_job(item_id)

    def _clear_queue(self) -> None:
        """Retire les fichiers non lancés et les lignes terminées, jamais le fichier en cours."""

        self.controller.clear_pending()
        for job_id in self.window.queue_job_ids():
            job = self.controller.jobs.get(job_id)
            if job is None or job.status.value in {"completed", "cancelled", "error"}:
                self.window.remove_job(job_id)

    def _show_result(self, job_id: str) -> None:
        if not job_id:
            return
        result = self.controller.result(job_id)
        job = self.controller.jobs.get(job_id)
        if result and job:
            self._display_result(job_id, result, job)

    def _display_result(self, job_id: str, result: dict[str, Any], job: Any) -> None:
        editor = self.window.review_editor
        if editor.job_id and editor.job_id != job_id and editor.has_unsaved_changes():
            answer = QMessageBox.question(
                self.window,
                "Corrections non enregistrées",
                "La relecture en cours contient des corrections non enregistrées. Les abandonner ?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.window.show_result(
            job_id,
            result,
            title=job.spec.source.name,
            source=str(result.get("source") or job.spec.source),
        )
        self.window.review_editor.set_rediarize_state(*self.controller.can_rediarize(job_id))

    def _rediarize(self, job_id: str, speaker_count: object) -> None:
        try:
            self.controller.rediarize(job_id, speaker_count=int(speaker_count) if speaker_count else None)
        except Exception as exc:
            QMessageBox.warning(self.window, "Séparation des voix", str(exc))
            return
        self.window.review_editor.set_rediarize_state(False, "Séparation des voix en cours…")
        self.window.set_page("Transcrire")

    def _save_corrections(self, job_id: str, segments: list, speaker_names: dict) -> None:
        try:
            paths = self.controller.save_corrections(job_id, segments, speaker_names)
        except Exception as exc:
            QMessageBox.critical(self.window, "Enregistrement impossible", str(exc))
            return
        self.window.review_editor.mark_saved()
        QMessageBox.information(
            self.window,
            "Corrections enregistrées",
            "Le résultat d'origine reste intact. Fichiers créés :\n" + "\n".join(paths),
        )

    def _enroll_speaker(self, job_id: str, speaker_id: str, name: str) -> None:
        try:
            self.controller.enroll_speaker(job_id, speaker_id, name)
        except Exception as exc:
            QMessageBox.warning(self.window, "Voix non mémorisée", str(exc))
            return
        self._refresh_profiles()
        QMessageBox.information(
            self.window,
            "Voix mémorisée",
            f"« {name} » sera reconnu(e) automatiquement dans les prochaines transcriptions "
            "réalisées avec la même méthode de séparation des voix.",
        )

    def _remove_profile(self, name: str) -> None:
        answer = QMessageBox.question(self.window, "Oublier la voix", f"Supprimer l'empreinte de « {name} » ?")
        if answer == QMessageBox.StandardButton.Yes:
            self.controller.profile_store().remove(name)
            self._refresh_profiles()

    def _refresh_profiles(self) -> None:
        self.window.show_profiles(sorted(self.controller.profile_store().load()))

    def _refresh_pyannote(self) -> None:
        ready, message = self.controller.pyannote_status()
        self.window.show_pyannote_status(ready, "Modèle installé, utilisé hors ligne" if ready else message)

    def _download_pyannote(self, token: str) -> None:
        if not token.strip():
            QMessageBox.information(self.window, "Jeton requis", "Collez votre jeton Hugging Face (hf_…).")
            return
        self.window.show_pyannote_status(False, "Téléchargement en cours…")
        Thread(target=self._download_pyannote_worker, args=(token,), daemon=True).start()

    def _download_pyannote_worker(self, token: str) -> None:
        try:
            self.controller.download_pyannote(token)
        except Exception as exc:
            self.pyannoteFinished.emit(False, str(exc))
        else:
            self.pyannoteFinished.emit(True, "Modèle pyannote installé.")

    def _pyannote_finished(self, success: bool, message: str) -> None:
        self._refresh_pyannote()
        if success:
            self.window.pyannote_token_edit.clear()
            QMessageBox.information(self.window, "Séparation des voix", message)
        else:
            QMessageBox.critical(self.window, "Téléchargement impossible", message)

    def _save_manual_result(self, job_id: str, text: str) -> None:
        result = self.controller.result(job_id)
        if not result:
            return
        result["manual_text"] = text
        self.controller.store.save_result(job_id, result)
        job = self.controller.jobs.get(job_id)
        paths: list[str] = []
        if job:
            original_segments = result.get("final_segments") or result.get("segments") or ()
            end = max((float(item.get("end", 0.0)) for item in original_segments), default=0.1)
            document = TranscriptDocument.from_segments(
                job.spec.source.stem,
                (TranscriptSegment(0.0, max(0.1, end), text),),
                source_name=job.spec.source.name,
                metadata={"manually_edited": True},
            )
            destination = job.spec.output_dir or job.spec.source.parent
            try:
                for format_name in job.spec.exports:
                    paths.append(
                        str(
                            export_document(
                                document,
                                destination,
                                format_name,
                                stem=f"{job.spec.source.stem}__corrige",
                            )
                        )
                    )
            except Exception as exc:
                QMessageBox.warning(
                    self.window,
                    "Correction enregistrée, export incomplet",
                    f"Le texte est conservé dans l'historique, mais l'export a échoué : {exc}",
                )
                return
        result["manual_output_paths"] = paths
        self.controller.store.save_result(job_id, result)
        QMessageBox.information(
            self.window,
            "Corrections enregistrées",
            "Le brut reste intact et une nouvelle sortie corrigée a été créée.",
        )

    def _open_folder(self, job_id: str) -> None:
        job = self.controller.jobs.get(job_id)
        if not job:
            return
        result = self.controller.result(job_id) or {}
        outputs = result.get("output_paths") or ()
        folder = Path(outputs[0]).parent if outputs else (job.spec.output_dir or job.spec.source.parent)
        if os.name == "nt":
            os.startfile(folder)  # type: ignore[attr-defined]

    def _save_settings(self, values: dict[str, Any]) -> None:
        try:
            config = replace(
                self.controller.config,
                language=str(values["language"]),
                engine=str(values["engine"]),
                model=str(values["model"]),
                device=str(values["device"]),
                diarization=bool(values["diarization"]),
                speaker_count=values.get("speaker_count"),
                default_exports=tuple(values["default_exports"]),
                profile=str(values.get("profile", "prudent")),
                enhancement=str(values.get("enhancement", "prudent")),
                diarization_backend=str(values.get("diarization_backend", "pyannote")),
                min_speakers=values.get("min_speakers"),
                max_speakers=values.get("max_speakers"),
                vocabulary=tuple(values.get("vocabulary", ())),
                participants=tuple(values.get("participants", ())),
                context=str(values.get("context", "")),
                theme=str(values.get("theme", self.controller.config.theme)),
            )
            previous_theme = self.controller.config.theme
            self.controller.save_config(config)
        except Exception as exc:
            QMessageBox.critical(self.window, "Réglages invalides", str(exc))
            return
        self._refresh_settings()
        if config.theme != previous_theme:
            answer = QMessageBox.question(
                self.window,
                "Thème",
                "Le nouveau thème s'applique au redémarrage de l'application. Redémarrer maintenant ?",
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._restart()
            return
        self.window.footer_status.setText("Réglages enregistrés pour les prochains fichiers")

    def _restart(self) -> None:
        if self.window.review_editor.has_unsaved_changes():
            QMessageBox.information(self.window, "Thème", "Enregistrez d'abord vos corrections, puis redémarrez.")
            return
        from PySide6.QtCore import QProcess

        QProcess.startDetached(sys.executable, sys.argv)
        QApplication.instance().quit()

    def _import_legacy(self) -> None:
        from ..persistence import LegacyMigrator

        default = Path(__file__).resolve().parents[4] / ".." / ".." / ".transcript"
        folder = QFileDialog.getExistingDirectory(
            self.window,
            "Dossier .transcript de la V11",
            str(default.resolve()) if default.exists() else str(Path.home()),
        )
        if not folder:
            return
        try:
            report = LegacyMigrator(Path(folder), self.controller.store).migrate()
        except Exception as exc:
            QMessageBox.critical(self.window, "Import impossible", str(exc))
            return
        self.controller.reload_jobs()
        self._refresh_history()
        QMessageBox.information(
            self.window,
            "Historique importé",
            f"{report.imported_jobs} transcription(s) importée(s), {report.skipped_jobs} déjà présente(s), "
            f"{report.failed_jobs} illisible(s). La base V11 n'a pas été modifiée.",
        )

    def _refresh_settings(self) -> None:
        config = self.controller.config
        self.window.show_settings(
            {
                "language": config.language,
                "engine": config.engine,
                "model": config.model,
                "device": config.device,
                "diarization": config.diarization,
                "speaker_count": config.speaker_count,
                "default_exports": config.default_exports,
                "formats": ", ".join(value.upper() for value in config.default_exports),
                "profile": config.profile,
                "profile_label": {"prudent": "Prudent", "equilibre": "Équilibré", "rapide": "Rapide"}[config.profile],
                "enhancement": config.enhancement,
                "diarization_backend": config.diarization_backend,
                "min_speakers": config.min_speakers,
                "max_speakers": config.max_speakers,
                "vocabulary": config.vocabulary,
                "participants": config.participants,
                "context": config.context,
                "theme": config.theme,
            }
        )

    def _refresh_history(self) -> None:
        entries = []
        for job in self.controller.store.list_jobs():
            entries.append(
                {
                    "id": job.id,
                    "filename": job.spec.source.name,
                    "status": _status_label(job.status.value),
                    "date": datetime.fromtimestamp(job.updated_at).strftime("%d/%m/%Y %H:%M"),
                }
            )
        self.window.show_history(entries)

    def _start_microphone(self) -> None:
        if self.microphone and self.microphone.running:
            QMessageBox.information(self.window, "Microphone", "Un enregistrement est déjà actif.")
            return
        valid, reason = self.controller.model_preflight()
        if not valid:
            QMessageBox.warning(
                self.window,
                "Modèle local requis",
                reason + "\n\nInstallez ou sélectionnez le modèle dans Réglages avant le direct.",
            )
            return
        output = self.controller.paths.data_dir / "recordings" / (
            datetime.now().strftime("microphone-%Y%m%d-%H%M%S") + ".wav"
        )
        live_dir = self.controller.paths.temp_dir / "live"
        self.live_session = LiveTranscriptionSession(
            self.controller.worker_settings().asr,
            language=self.controller.config.language,
            temp_dir=live_dir,
        )
        self.microphone = MicrophoneRecorder(
            output,
            config=MicrophoneConfig(preview_seconds=5.0),
            on_preview=self.live_session.submit,
            on_status=lambda message: self.microphoneEvent.emit(
                {"type": "recorder_status", "message": message}
            ),
            on_error=lambda message: self.microphoneEvent.emit(
                {"type": "recorder_error", "message": message}
            ),
        )
        self.window.reset_live_transcript(language=self.controller.config.language)
        self.window.set_page("Microphone")
        try:
            self.live_session.start()
            self.microphone.start()
        except MicrophoneUnavailable as exc:
            QMessageBox.warning(self.window, "Microphone indisponible", str(exc))
            self.live_session.shutdown()
            self.live_session = None
            self.microphone = None
            self.window.set_microphone_state("error", "Microphone indisponible")
            return
        except Exception as exc:
            if self.live_session:
                self.live_session.shutdown()
            self.live_session = None
            self.microphone = None
            self.window.set_microphone_state("error", "Démarrage impossible")
            QMessageBox.critical(self.window, "Direct impossible", str(exc))
            return
        self.window.set_state("active", "Enregistrement et transcription locale en direct")

    def _stop_microphone(self) -> None:
        if not self.microphone:
            return
        recorder = self.microphone
        live = self.live_session
        self.microphone = None
        self.window.set_microphone_state(
            "finalizing", "Finalisation du direct et préparation du fichier complet…"
        )
        Thread(target=self._finalize_microphone, args=(recorder, live), daemon=True).start()

    def _finalize_microphone(
        self,
        recorder: MicrophoneRecorder,
        live: LiveTranscriptionSession | None,
    ) -> None:
        try:
            output = recorder.stop(timeout=15.0)
            if live:
                live.finish(timeout=45.0)
        except Exception as exc:
            self.microphoneFinalized.emit(False, "", str(exc))
            return
        self.microphoneFinalized.emit(True, str(output), "")

    def _microphone_finalized(self, success: bool, output_path: str, message: str) -> None:
        if self.live_session:
            for event in self.live_session.poll():
                self._handle_microphone_event(event)
        self.live_session = None
        if not success:
            self.window.set_microphone_state("error", "Arrêt ou finalisation impossible")
            QMessageBox.critical(self.window, "Arrêt micro impossible", message)
            return
        output = Path(output_path)
        for item in self.controller.add_files([output]):
            self.window.add_job(item.id, item.source.name, media_info="WAV · microphone")
        self.window.set_microphone_state(
            "idle", "Enregistrement terminé · transcription complète en cours"
        )
        self.window.set_page("Transcrire")
        self.window.set_state("ready", "Enregistrement terminé · lancement de la transcription complète")
        self._start_queue()

    def _handle_microphone_event(self, event: dict[str, Any]) -> None:
        kind = str(event.get("type", ""))
        if kind == "ready":
            device = str(event.get("device", "cpu")).upper()
            self.window.set_microphone_state(
                "recording", f"● Enregistrement actif · direct local sur {device}"
            )
        elif kind == "partial":
            for segment in event.get("segments", ()):
                self.window.append_live_segment(
                    str(segment.get("text", "")),
                    float(segment.get("start", 0.0)),
                    float(segment.get("end", 0.0)),
                )
        elif kind == "lag":
            self.window.set_microphone_state(
                "recording", "● Enregistrement actif · le texte en direct rattrape son retard"
            )
        elif kind in {"chunk_error", "error"}:
            self.window.set_microphone_state(
                "recording", "● Audio enregistré · direct momentanément indisponible"
            )
            self.window.set_state("active", str(event.get("message", "Erreur de transcription directe")))
        elif kind == "recorder_error":
            self.window.set_microphone_state("error", str(event.get("message", "Erreur micro")))

    def shutdown(self) -> None:
        self.timer.stop()
        if self.microphone and self.microphone.running:
            try:
                self.microphone.stop(timeout=3)
            except Exception:
                pass
        if self.live_session:
            self.live_session.shutdown(timeout=3)
        self.controller.shutdown()


def main() -> int:
    # Traitement strictement local : pas de métriques d'usage pyannote, et le
    # worker (processus enfant) hérite de ce réglage.
    os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
    # FFmpeg livré avec la distribution (sans effet en développement).
    activate_bundled_tools()
    application = QApplication(sys.argv)
    application.setApplicationName("Transcript")
    application.setApplicationVersion(__version__)
    controller = ApplicationController(resolve_paths())
    apply_theme(application, controller.config.theme)
    window = MainWindow()
    runtime = DesktopRuntime(window, controller)
    application.aboutToQuit.connect(runtime.shutdown)
    window.show()
    return application.exec()


def _stage_label(value: str) -> str:
    return {
        "audio": "Préparation audio",
        "vad": "Repérage de la parole",
        "transcription": "Transcription",
        "diarization": "Séparation des voix",
        "export": "Export",
    }.get(value, value.capitalize())


def _status_label(value: str) -> str:
    return {
        "queued": "En attente",
        "preparing": "Préparation",
        "transcribing": "Transcription",
        "diarizing": "Séparation des voix",
        "exporting": "Export",
        "completed": "Terminé",
        "cancelled": "Annulé",
        "error": "Erreur",
    }.get(value, value)


def _duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    minutes, value = divmod(int(seconds), 60)
    return f"{minutes} min {value:02d} s" if minutes else f"{value} s"


__all__ = ["DesktopRuntime", "main"]
