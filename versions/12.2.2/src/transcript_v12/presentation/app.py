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

from ..application.controller import ApplicationController, format_result_text
from ..config import AppConfig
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


class DesktopRuntime(QObject):
    downloadFinished = Signal(bool, str)
    accelerationFinished = Signal(bool, str, str)
    microphoneEvent = Signal(dict)
    microphoneFinalized = Signal(bool, str, str)

    def __init__(self, window: MainWindow, controller: ApplicationController) -> None:
        super().__init__(window)
        self.window = window
        self.controller = controller
        self.microphone: MicrophoneRecorder | None = None
        self.live_session: LiveTranscriptionSession | None = None
        self.timer = QTimer(self)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self._poll)
        self.timer.start()
        self.downloadFinished.connect(self._download_finished)
        self.accelerationFinished.connect(self._acceleration_finished)
        self.microphoneEvent.connect(self._handle_microphone_event)
        self.microphoneFinalized.connect(self._microphone_finalized)
        self._connect()
        self._refresh_settings()
        self._refresh_history()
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
        try:
            submitted = self.controller.start_queue()
        except Exception as exc:
            QMessageBox.critical(self.window, "Démarrage impossible", str(exc))
            return
        self.window.clear_jobs()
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
                self.window.update_job(job_id, status="En cours", progress=0)
                self.window.show_active_task(
                    job_id,
                    job.spec.source.name,
                    media_info=job.spec.source.suffix.upper().lstrip("."),
                    phase="Préparation",
                    detail=f"{event.get('backend', '')} · {event.get('device', '')}",
                    elapsed="0 s",
                    remaining="estimation en apprentissage",
                )
            elif kind == "job_progress" and job:
                progress = float(event.get("progress", 0.0)) * 100
                stage = _stage_label(str(event.get("stage", "transcription")))
                self.window.update_job(job_id, status=stage, progress=progress)
                elapsed = self.controller.elapsed(job_id)
                self.window.show_active_task(
                    job_id,
                    job.spec.source.name,
                    media_info=job.spec.source.suffix.upper().lstrip("."),
                    progress=progress,
                    phase=stage,
                    detail="Traitement local en cours",
                    elapsed=_duration(elapsed),
                    remaining="estimation en apprentissage",
                )
            elif kind == "job_completed" and job:
                self.window.update_job(job_id, status="Terminé", progress=100)
                result = self.controller.result(job_id) or {}
                self.window.show_result(job_id, format_result_text(result), title=job.spec.source.name)
                self._refresh_history()
            elif kind == "job_cancelled" and job:
                self.window.update_job(job_id, status="Annulé")
                self.window.set_state("ready", "Transcription annulée")
            elif kind == "job_failed" and job:
                self.window.update_job(job_id, status="Erreur")
                self.window.show_error(job_id, str(event.get("error", "Erreur inconnue")))
                self._refresh_history()
            elif kind == "worker_failed":
                self.window.show_error("", str(event.get("error", "Le worker n'a pas démarré")))

    def _remove(self, item_id: str) -> None:
        self.controller.remove_pending(item_id)
        self.window.remove_job(item_id)

    def _clear_queue(self) -> None:
        self.controller.clear_pending()
        self.window.clear_jobs()

    def _show_result(self, job_id: str) -> None:
        if not job_id:
            return
        result = self.controller.result(job_id)
        job = self.controller.jobs.get(job_id)
        if result and job:
            self.window.show_result(job_id, format_result_text(result), title=job.spec.source.name)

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
            )
            self.controller.save_config(config)
        except Exception as exc:
            QMessageBox.critical(self.window, "Réglages invalides", str(exc))
            return
        self._refresh_settings()
        QMessageBox.information(self.window, "Réglages", "Réglages enregistrés pour les prochains lots.")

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
    application = QApplication(sys.argv)
    application.setApplicationName("Transcript")
    application.setApplicationVersion("12.2.2")
    controller = ApplicationController(resolve_paths())
    window = MainWindow()
    runtime = DesktopRuntime(window, controller)
    application.aboutToQuit.connect(runtime.shutdown)
    window.show()
    return application.exec()


def _stage_label(value: str) -> str:
    return {
        "audio": "Préparation audio",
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
