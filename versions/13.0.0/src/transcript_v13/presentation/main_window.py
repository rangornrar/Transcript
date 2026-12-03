"""Fenêtre principale V13 : navigation latérale et écrans selon les maquettes validées."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..application.errors import explain_error
from . import icons
from .review_editor import ReviewEditor
from .theme import COLORS, SIDEBAR
from .widgets import (
    Card,
    ChoiceCards,
    EmptyState,
    FormRow,
    LabeledValue,
    NavigationButton,
    PageHeader,
    Pill,
    ProgressCell,
    Segmented,
    StepIndicator,
    divider,
    label,
    repolish,
    status_kind,
)


STAGE_INDEX = {
    "Préparation": 0,
    "Préparation audio": 0,
    "Repérage de la parole": 1,
    "Transcription": 2,
    "Seconde passe": 3,
    "Séparation des voix": 4,
    "Export": 5,
}


class MainWindow(QMainWindow):
    PAGE_NAMES = ("Transcrire", "Résultats", "Microphone", "Historique", "Réglages")
    PAGE_LABELS = {"Résultats": "Relecture"}

    filesRequested = Signal()
    startQueueRequested = Signal()
    clearQueueRequested = Signal()
    cancelRequested = Signal(str)
    removeRequested = Signal(str)
    moveRequested = Signal(str, int)
    resultRequested = Signal(str)
    openFolderRequested = Signal(str)
    settingsRequested = Signal()
    settingsSaveRequested = Signal(dict)
    settingsResetRequested = Signal()
    navigationRequested = Signal(str)
    microphoneStartRequested = Signal()
    microphoneStopRequested = Signal()
    resultSaveRequested = Signal(str, str)
    correctionsSaveRequested = Signal(str, list, dict)
    enrollRequested = Signal(str, str, str)
    pyannoteDownloadRequested = Signal(str)
    profileRemoveRequested = Signal(str)
    legacyImportRequested = Signal()
    rediarizeRequested = Signal(str, object)

    def __init__(self, *, demo: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Transcript 13")
        self.resize(1440, 940)
        # Utilisable dès 1024 × 640 : en dessous de COMPACT_WIDTH la barre latérale
        # ne garde que les icônes et les réglages du lot passent dans un bouton.
        self.setMinimumSize(1000, 640)
        self._compact: bool | None = None
        self._jobs: dict[str, int] = {}
        self._job_info: dict[str, dict[str, Any]] = {}
        self._progress_cells: dict[str, ProgressCell] = {}
        self._pills: dict[str, Pill] = {}
        self._history_entries: list[Mapping[str, Any]] = []
        self._active_job_id = ""
        self._active_state = "empty"
        self._pages: dict[str, QWidget] = {}
        self._nav_buttons: dict[str, NavigationButton] = {}
        self._settings_snapshot: dict[str, Any] = {}
        self._build_ui()
        self._install_shortcuts()
        self.set_state("empty")
        if demo:
            self.load_demo_state()

    # ======================================================================
    # API utilisée par le contrôleur
    # ======================================================================
    def add_job(
        self,
        job_id: str,
        filename: str,
        *,
        media_info: str = "",
        duration: str = "—",
        status: str = "En attente",
        progress: int | float = 0,
    ) -> None:
        if job_id in self._jobs:
            self.update_job(job_id, filename=filename, media_info=media_info, duration=duration, status=status, progress=progress)
            return
        row = self.queue_table.rowCount()
        self.queue_table.insertRow(row)
        self._jobs[job_id] = row
        self._job_info[job_id] = {"filename": filename, "media_info": media_info}
        key = QTableWidgetItem("")
        key.setData(Qt.ItemDataRole.UserRole, job_id)
        # Le nom est affiché par la cellule personnalisée : l'élément ne porte
        # que l'identifiant (sinon le nom apparaît en double à la sélection).
        key.setData(Qt.ItemDataRole.AccessibleTextRole, filename)
        self.queue_table.setItem(row, 0, key)
        self.queue_table.setCellWidget(row, 0, self._file_cell(filename, media_info))
        duration_item = QTableWidgetItem(duration)
        self.queue_table.setItem(row, 1, duration_item)
        pill = Pill(status, status_kind(status))
        self._pills[job_id] = pill
        holder = QWidget()
        holder_layout = QHBoxLayout(holder)
        holder_layout.setContentsMargins(12, 0, 12, 0)
        holder_layout.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)
        holder_layout.addStretch(1)
        self.queue_table.setCellWidget(row, 2, holder)
        cell = ProgressCell(progress)
        self._progress_cells[job_id] = cell
        self.queue_table.setCellWidget(row, 3, cell)
        self.queue_table.setCellWidget(row, 4, self._row_actions(job_id))
        self.queue_table.setRowHeight(row, 60)
        self._refresh_queue_heading()
        if self._active_state == "empty":
            self.set_state("ready")

    def update_job(
        self,
        job_id: str,
        *,
        filename: str | None = None,
        media_info: str | None = None,
        duration: str | None = None,
        status: str | None = None,
        progress: int | float | None = None,
    ) -> None:
        row = self._jobs.get(job_id)
        if row is None:
            # Fichier rouvert depuis l'historique (relance de la séparation des voix) :
            # il n'a pas de ligne dans la file.
            return
        info = self._job_info[job_id]
        if filename is not None or media_info is not None:
            info["filename"] = filename or info["filename"]
            if media_info is not None:
                info["media_info"] = media_info
            self.queue_table.setCellWidget(row, 0, self._file_cell(info["filename"], info["media_info"]))
        if duration is not None:
            self.queue_table.item(row, 1).setText(duration)
        if status is not None:
            self._pills[job_id].set(status, status_kind(status))
        if progress is not None:
            self._progress_cells[job_id].set_progress(progress)

    def queue_job_ids(self) -> list[str]:
        return list(self._jobs)

    def remove_job(self, job_id: str) -> None:
        row = self._jobs.get(job_id)
        if row is None:
            return
        self.queue_table.removeRow(row)
        for store in (self._progress_cells, self._pills, self._job_info):
            store.pop(job_id, None)
        self._reindex_jobs()
        self._refresh_queue_heading()
        if not self._jobs and not self._active_job_id:
            self.set_state("empty")

    def clear_jobs(self) -> None:
        self.queue_table.setRowCount(0)
        for store in (self._jobs, self._job_info, self._progress_cells, self._pills):
            store.clear()
        self._refresh_queue_heading()
        if not self._active_job_id:
            self.set_state("empty")

    def show_active_task(
        self,
        job_id: str,
        filename: str,
        *,
        media_info: str = "",
        progress: int | float = 0,
        phase: str = "Préparation",
        detail: str = "",
        elapsed: str = "—",
        remaining: str = "—",
    ) -> None:
        self._active_job_id = job_id
        self.active_overline.setText("EN COURS")
        self.active_filename.setText(filename)
        self.active_meta.setText(media_info)
        value = max(0, min(100, round(float(progress))))
        self.active_progress.setValue(value)
        self.active_percent.setText(f"{value} %")
        step = STAGE_INDEX.get(phase, 2)
        if step == 2 and detail.startswith("Seconde passe"):
            step = 3
        self.steps.set_current(step)
        self.active_phase.setText(detail or phase)
        self.active_elapsed.setText(f"Écoulé  {elapsed}")
        self.active_remaining.setText(f"Restant estimé  {remaining}")
        self.cancel_button.setVisible(True)
        self.view_result_button.setVisible(False)
        self.open_folder_button.setVisible(False)
        self.active_stack.setCurrentWidget(self.active_content)
        self.set_state("active")

    def show_result(
        self,
        job_id: str,
        result: Mapping[str, Any] | str,
        *,
        title: str = "Résultat",
        source: str | None = None,
    ) -> None:
        self._active_job_id = job_id
        if isinstance(result, str):
            result = {"final_segments": [{"start": 0.0, "end": 0.0, "text": result, "flags": []}]}
        self.review_editor.load(job_id, result, title=title, source=source)
        self.set_review_count(self.review_editor.review_count())
        self.active_overline.setText("TERMINÉ")
        self.active_filename.setText(title)
        self.active_progress.setValue(100)
        self.active_percent.setText("100 %")
        self.active_phase.setText("Transcription terminée : prête pour la relecture")
        self.steps.set_current(len(StepIndicator.STEPS), finished=True)
        self.cancel_button.setVisible(False)
        self.view_result_button.setVisible(True)
        self.open_folder_button.setVisible(True)
        self.active_stack.setCurrentWidget(self.active_content)
        self.set_state("completed")
        self.set_page("Résultats")

    def show_error(self, job_id: str, message: str, *, technical: str = "", recoverable: bool = True) -> None:
        """Affiche l'erreur en clair : ce qui s'est passé, quoi faire, détails copiables."""

        explanation = explain_error(message, technical)
        self._active_job_id = job_id
        self._error_report = explanation.as_text()
        self.error_title.setText(explanation.title)
        self.error_message.setText(explanation.message)
        self.error_hint.setText("À faire : " + explanation.action)
        self.error_details.setPlainText(explanation.technical)
        self.error_details.setVisible(False)
        self.error_details_button.setChecked(False)
        self.error_details_button.setVisible(bool(explanation.technical))
        self.active_stack.setCurrentWidget(self.error_state)
        self.set_state("error", explanation.title)

    def error_report(self) -> str:
        return self._error_report

    def _copy_error_report(self) -> None:
        QApplication.clipboard().setText(self._error_report)
        self.copy_error_button.setText("Copié")

    def show_settings(self, settings: Mapping[str, Any]) -> None:
        self._settings_snapshot = dict(settings)
        summary = {
            "Langue": {"fr": "Français", "en": "English"}.get(str(settings.get("language")), settings.get("language", "—")),
            "Profil": settings.get("profile_label", "—"),
            "Moteur IA": _engine_label(settings.get("engine")),
            "Modèle": settings.get("model", "—"),
            "GPU": {"auto": "Automatique", "cuda": "CUDA", "cpu": "CPU"}.get(str(settings.get("device")), settings.get("device", "—")),
            "Amélioration audio": {"prudent": "Prudente", "voix-difficile": "Voix difficile", "off": "Aucune"}.get(
                str(settings.get("enhancement")), "—"
            ),
            "Séparation des voix": _diarization_label(settings),
            "Vocabulaire": f"{len(settings.get('vocabulary') or ())} terme(s)",
            "Formats de sortie": settings.get("formats", "TXT"),
        }
        for key, value in summary.items():
            if key in self._setting_rows:
                self._setting_rows[key].set_value(value)
        for key, control in (
            ("language", self.language_combo),
            ("engine", self.engine_combo),
            ("device", self.device_combo),
            ("speaker_count", self.speaker_count_combo),
            ("profile", self.profile_combo),
            ("enhancement", self.enhancement_combo),
            ("diarization_backend", self.diarization_backend_combo),
            ("min_speakers", self.min_speakers_combo),
            ("max_speakers", self.max_speakers_combo),
            ("theme", self.theme_combo),
        ):
            if key in settings:
                index = control.findData(settings[key])
                if index >= 0:
                    control.setCurrentIndex(index)
        if "model" in settings:
            index = self.model_combo.findData(str(settings["model"]))
            if index >= 0:
                self.model_combo.setCurrentIndex(index)
        if "diarization" in settings:
            self.diarization_check.setChecked(bool(settings["diarization"]))
        if "vocabulary" in settings:
            self.vocabulary_edit.setPlainText("\n".join(settings["vocabulary"] or ()))
        if "participants" in settings:
            self.participants_edit.setText(", ".join(settings["participants"] or ()))
        if "context" in settings:
            self.context_edit.setText(str(settings["context"] or ""))
        raw_formats = settings.get("default_exports", settings.get("formats", ()))
        if isinstance(raw_formats, str):
            raw_formats = raw_formats.replace(",", " ").split()
        selected = {str(value).lower() for value in raw_formats}
        if selected:
            for name, control in self.format_checks.items():
                control.setChecked(name == "txt" or name in selected)
        if any(key in settings for key in ("speaker_count", "min_speakers", "max_speakers")):
            self.show_count_settings(settings.get("speaker_count"), settings.get("min_speakers"), settings.get("max_speakers"))
            for key, combo in (("min_speakers", self.min_speakers_combo), ("max_speakers", self.max_speakers_combo)):
                index = combo.findData(settings.get(key))
                if index >= 0:
                    combo.setCurrentIndex(index)
        self._refresh_queue_heading()

    def show_history(self, entries: Iterable[Mapping[str, Any]]) -> None:
        self._history_entries = list(entries)
        self._render_history()

    def show_acceleration_status(self, available: bool | None, message: str, *, detail: str = "") -> None:
        color = SIDEBAR["muted"] if available is None else (SIDEBAR["ok"] if available else SIDEBAR["warn"])
        self.gpu_dot.setPixmap(icons.dot(color, 8))
        text = message.replace("GPU : ", "")
        self.gpu_title.setText(text)
        self.gpu_title.setToolTip(detail)
        self.gpu_card.setAccessibleDescription(detail or message)

    def reset_live_transcript(self, *, language: str) -> None:
        self.live_text.clear()
        self.live_text.setPlaceholderText("Parlez normalement : les phrases apparaissent ici toutes les quelques secondes.")
        self.live_language_label.setText(
            f"Langue imposée : {'Français' if language == 'fr' else 'English'} · aucune détection automatique"
        )
        self.set_microphone_state("loading", "Chargement du modèle local…")

    def append_live_segment(self, text: str, start: float, end: float) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        self.live_text.append(f"[{_clock(start)} – {_clock(end)}]  {cleaned}")
        scrollbar = self.live_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def set_microphone_state(self, state: str, message: str) -> None:
        if state not in {"idle", "loading", "recording", "finalizing", "error"}:
            raise ValueError(f"Unknown microphone state: {state}")
        kind = {"recording": "run", "error": "error", "finalizing": "review", "loading": "wait"}.get(state, "wait")
        self.microphone_status.set(message, kind)
        self.microphone_start_button.setEnabled(state in {"idle", "error"})
        self.microphone_stop_button.setEnabled(state in {"loading", "recording"})
        self.live_text.setReadOnly(state in {"loading", "recording", "finalizing"})

    def current_settings(self) -> dict[str, Any]:
        formats = ["txt"] + [name for name, control in self.format_checks.items() if name != "txt" and control.isChecked()]
        vocabulary = [
            item.strip()
            for raw in self.vocabulary_edit.toPlainText().splitlines()
            for item in raw.split(",")
            if item.strip()
        ]
        participants = [name.strip() for name in self.participants_edit.text().split(",") if name.strip()]
        count_mode = self.count_mode_combo.currentData()
        return {
            "language": self.language_combo.currentData(),
            "engine": self.engine_combo.currentData(),
            "model": self.model_combo.currentData(),
            "device": self.device_combo.currentData(),
            "diarization": self.diarization_check.isChecked(),
            "speaker_count": self.speaker_count_combo.currentData() if count_mode == "exact" else None,
            "default_exports": tuple(formats),
            "profile": self.profile_combo.currentData(),
            "enhancement": self.enhancement_combo.currentData(),
            "diarization_backend": self.diarization_backend_combo.currentData(),
            "min_speakers": self.min_speakers_combo.currentData() if count_mode == "bounds" else None,
            "max_speakers": self.max_speakers_combo.currentData() if count_mode == "bounds" else None,
            "vocabulary": tuple(vocabulary),
            "participants": tuple(participants),
            "context": self.context_edit.text().strip(),
            "theme": self.theme_combo.currentData(),
        }

    def show_pyannote_status(self, ready: bool, message: str) -> None:
        self.pyannote_banner.setProperty("kind", "ok" if ready else "error")
        self.pyannote_status.setText(message)
        repolish(self.pyannote_banner)
        for child in self.pyannote_banner.findChildren(QLabel):
            repolish(child)
        self.pyannote_download_row.setVisible(not ready)

    def show_profiles(self, names: Iterable[str]) -> None:
        self.profiles_list.clear()
        for name in names:
            self.profiles_list.addItem(name)
        if self.profiles_list.count() == 0:
            self.profiles_list.addItem("Aucune voix mémorisée")

    def set_review_count(self, count: int) -> None:
        self.review_badge.setText(str(count))
        self.review_badge.setVisible(count > 0 and not self._compact)
        self._nav_buttons["Résultats"].setToolTip(f"Relecture · {count} passage(s) à vérifier (Alt+2)")

    def set_page(self, name: str) -> None:
        if name not in self._pages:
            raise KeyError(f"Unknown page: {name}")
        self.content_stack.setCurrentWidget(self._pages[name])
        self._nav_buttons[name].setChecked(True)
        self.navigationRequested.emit(name)

    # ---- Largeur réduite ------------------------------------------------------
    COMPACT_WIDTH = 1280

    def resizeEvent(self, event) -> None:  # noqa: ANN001, N802 - API Qt
        super().resizeEvent(event)
        self.set_compact(self.width() < self.COMPACT_WIDTH)

    def set_compact(self, compact: bool) -> None:
        if compact == self._compact:
            return
        self._compact = compact
        self.sidebar.setFixedWidth(72 if compact else 236)
        self.brand_names.setVisible(not compact)
        self.gpu_card.setVisible(not compact)
        for button in self._nav_buttons.values():
            button.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonIconOnly if compact else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
            )
        self.review_badge.setVisible(not compact and self.review_badge.text() not in {"", "0"})
        self.inspector_toggle.setVisible(compact)
        self.inspector_toggle.setChecked(False)
        self.inspector.setVisible(not compact)

    def set_state(self, state: str, message: str = "") -> None:
        if state not in {"empty", "ready", "active", "error", "completed"}:
            raise ValueError(f"Unknown presentation state: {state}")
        self._active_state = state
        if state in {"empty", "ready"}:
            self.active_stack.setCurrentWidget(self.active_empty)
        elif state == "error":
            self.active_stack.setCurrentWidget(self.error_state)
        elif state == "active":
            self.active_stack.setCurrentWidget(self.active_content)
        self.footer_status.setText(
            message
            or {
                "empty": "Prêt · ajoutez un fichier",
                "ready": "Fichiers prêts à être transcrits",
                "active": "Traitement local en cours",
                "error": "Une intervention est nécessaire",
                "completed": "Transcription terminée",
            }[state]
        )

    def load_demo_state(self) -> None:
        self.show_settings(
            {"language": "fr", "profile": "prudent", "profile_label": "Prudent", "engine": "openai-whisper",
             "model": "large-v3", "device": "auto", "enhancement": "prudent", "diarization": True,
             "diarization_backend": "pyannote", "vocabulary": ("Nexus", "HLDD"), "formats": "TXT, DOCX"}
        )
        self.add_job("demo-1", "reunion-equipe-2026-11-03.wav", media_info="WAV · 113 Mo", duration="59 min", status="En cours", progress=46)
        self.add_job("demo-2", "entretien-client.m4a", media_info="M4A · 41 Mo", duration="38 min")
        self.add_job("demo-3", "point-hebdo.wav", media_info="WAV · 21 Mo", duration="12 min", status="Terminé", progress=100)
        self.show_active_task(
            "demo-1", "reunion-equipe-2026-11-03.wav", media_info="WAV · 59 min 04 s · OpenAI Whisper large-v3 · CUDA",
            progress=46, phase="Transcription", detail="Fenêtre 61 sur 131", elapsed="6 min 12 s", remaining="≈ 8 min",
        )
        self.show_acceleration_status(True, "RTX 3080 · CUDA prêt", detail="démo")

    def closeEvent(self, event) -> None:  # noqa: N802 - API Qt
        if self._active_state == "active":
            answer = QMessageBox.question(
                self,
                "Traitement en cours",
                "Une transcription est active. Fermer l'application l'annulera. Continuer ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        if self.review_editor.has_unsaved_changes():
            answer = QMessageBox.question(
                self,
                "Corrections non enregistrées",
                "La relecture contient des corrections non enregistrées. Quitter quand même ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        event.accept()

    # ======================================================================
    # Construction
    # ======================================================================
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_sidebar())
        self.content_stack = QStackedWidget()
        self.content_stack.setObjectName("contentStack")
        builders = {
            "Transcrire": self._build_transcribe_page,
            "Résultats": self._build_results_page,
            "Microphone": self._build_microphone_page,
            "Historique": self._build_history_page,
            "Réglages": self._build_settings_page,
        }
        for name in self.PAGE_NAMES:
            page = builders[name]()
            page.setObjectName("page")
            self._pages[name] = page
            self.content_stack.addWidget(page)
        layout.addWidget(self.content_stack, 1)
        self.setCentralWidget(root)

    def _build_sidebar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("sidebar")
        bar.setFixedWidth(236)
        self.sidebar = bar
        layout = QVBoxLayout(bar)
        layout.setContentsMargins(14, 20, 14, 18)
        layout.setSpacing(4)
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 8, 18)
        brand.setSpacing(10)
        mark = QFrame()
        mark.setObjectName("brandMark")
        mark.setFixedSize(32, 32)
        mark_layout = QVBoxLayout(mark)
        mark_layout.setContentsMargins(7, 7, 7, 7)
        mark_icon = QLabel()
        mark_icon.setPixmap(icons.pixmap("wave", "#FFFFFF", 18, 2.0))
        mark_layout.addWidget(mark_icon)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label("Transcript", "brandName"))
        names.addWidget(label(f"Version {__version__}", "brandVersion"))
        self.brand_names = QWidget()
        self.brand_names.setLayout(names)
        brand.addWidget(mark)
        brand.addWidget(self.brand_names, 1)
        layout.addLayout(brand)
        icon_names = {"Transcrire": "transcrire", "Résultats": "relecture", "Microphone": "micro", "Historique": "historique", "Réglages": "reglages"}
        for index, name in enumerate(self.PAGE_NAMES, 1):
            button = NavigationButton(
                self.PAGE_LABELS.get(name, name),
                icons.icon(icon_names[name], SIDEBAR["text"], checked_color="#FFFFFF"),
                f"Alt+{index}",
            )
            button.clicked.connect(lambda _checked=False, page=name: self.set_page(page))
            self._nav_buttons[name] = button
            if name == "Résultats":
                holder = QWidget()
                holder_layout = QGridLayout(holder)
                holder_layout.setContentsMargins(0, 0, 0, 0)
                holder_layout.addWidget(button, 0, 0)
                self.review_badge = label("0", "navBadge")
                self.review_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.review_badge.setToolTip("Passages à vérifier")
                self.review_badge.setVisible(False)
                self.review_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                holder_layout.addWidget(self.review_badge, 0, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                holder_layout.setContentsMargins(0, 0, 10, 0)
                layout.addWidget(holder)
            else:
                layout.addWidget(button)
        self._nav_buttons["Transcrire"].setChecked(True)
        layout.addStretch(1)
        self.gpu_card = QFrame()
        self.gpu_card.setObjectName("gpuCard")
        card = QVBoxLayout(self.gpu_card)
        card.setContentsMargins(14, 12, 14, 12)
        card.setSpacing(4)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.gpu_dot = QLabel()
        self.gpu_dot.setPixmap(icons.dot(SIDEBAR["muted"], 8))
        self.gpu_title = label("Détection du GPU…", "gpuTitle", wrap=True)
        title_row.addWidget(self.gpu_dot)
        title_row.addWidget(self.gpu_title, 1)
        card.addLayout(title_row)
        self.footer_status = label("Prêt", "gpuDetail", wrap=True)
        card.addWidget(self.footer_status)
        card.addWidget(label("Traitement 100 % local", "gpuDetail"))
        layout.addWidget(self.gpu_card)
        return bar

    # ---- Transcrire -------------------------------------------------------
    def _build_transcribe_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.transcribe_header = PageHeader("Transcrire", "Aucun fichier dans la file")
        add = QPushButton("Ajouter des fichiers")
        add.setIcon(icons.icon("plus", COLORS["text"]))
        add.setShortcut(QKeySequence.StandardKey.Open)
        add.setToolTip("Ajouter des fichiers (Ctrl+O)")
        add.clicked.connect(self.filesRequested)
        start = QPushButton("Démarrer la file")
        start.setObjectName("primaryButton")
        start.clicked.connect(self.startQueueRequested)
        self.inspector_toggle = QPushButton("Réglages du lot")
        self.inspector_toggle.setIcon(icons.icon("reglages", COLORS["text"]))
        self.inspector_toggle.setCheckable(True)
        self.inspector_toggle.setToolTip("Afficher les réglages appliqués aux fichiers de la file")
        self.inspector_toggle.setVisible(False)
        self.inspector_toggle.toggled.connect(lambda on: self.inspector.setVisible(on))
        self.transcribe_header.add_action(self.inspector_toggle)
        self.transcribe_header.add_action(add)
        self.transcribe_header.add_action(start)
        outer.addWidget(self.transcribe_header)
        body = QHBoxLayout()
        body.setContentsMargins(32, 24, 32, 24)
        body.setSpacing(24)
        left = QVBoxLayout()
        left.setSpacing(24)
        left.addWidget(self._build_active_card())
        left.addWidget(self._build_queue_card(), 1)
        body.addLayout(left, 1)
        self.inspector = self._build_inspector()
        body.addWidget(self.inspector, 0, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(body, 1)
        return page

    def _build_active_card(self) -> QWidget:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 22, 24, 22)
        self.active_stack = QStackedWidget()
        self.active_empty = EmptyState(
            "Aucun fichier en cours",
            "Ajoutez des fichiers audio ou vidéo puis démarrez la file. Le suivi détaillé apparaîtra ici.",
            icons.icon("wave", COLORS["muted"], 40),
        )
        self.active_content = QWidget()
        content = QVBoxLayout(self.active_content)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(18)
        top = QHBoxLayout()
        top.setSpacing(16)
        tile = QFrame()
        tile.setObjectName("iconTile")
        tile.setFixedSize(46, 46)
        tile_layout = QVBoxLayout(tile)
        tile_layout.setContentsMargins(11, 11, 11, 11)
        tile_icon = QLabel()
        tile_icon.setPixmap(icons.pixmap("wave", COLORS["accent"], 24))
        tile_layout.addWidget(tile_icon)
        names = QVBoxLayout()
        names.setSpacing(2)
        self.active_overline = label("EN COURS", "overline")
        self.active_filename = label("—", "fileTitle", wrap=True)
        self.active_meta = label("—", "muted", wrap=True)
        names.addWidget(self.active_overline)
        names.addWidget(self.active_filename)
        names.addWidget(self.active_meta)
        self.cancel_button = QPushButton("Annuler")
        self.cancel_button.setObjectName("dangerButton")
        self.cancel_button.setToolTip("Annuler le fichier en cours (Échap)")
        self.cancel_button.clicked.connect(lambda: self.cancelRequested.emit(self._active_job_id))
        self.view_result_button = QPushButton("Ouvrir la relecture")
        self.view_result_button.setObjectName("primaryButton")
        self.view_result_button.clicked.connect(lambda: self.resultRequested.emit(self._active_job_id))
        self.open_folder_button = QPushButton("Ouvrir le dossier")
        self.open_folder_button.setIcon(icons.icon("folder", COLORS["text"]))
        self.open_folder_button.clicked.connect(lambda: self.openFolderRequested.emit(self._active_job_id))
        top.addWidget(tile, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(names, 1)
        for button in (self.cancel_button, self.open_folder_button, self.view_result_button):
            top.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
        content.addLayout(top)
        self.steps = StepIndicator()
        content.addWidget(self.steps)
        progress_row = QHBoxLayout()
        self.active_phase = label("Préparation", "strong")
        self.active_percent = label("0 %", "percentage")
        progress_row.addWidget(self.active_phase, 1)
        progress_row.addWidget(self.active_percent)
        content.addLayout(progress_row)
        self.active_progress = QProgressBar()
        self.active_progress.setRange(0, 100)
        self.active_progress.setTextVisible(False)
        self.active_progress.setAccessibleName("Progression du fichier en cours")
        content.addWidget(self.active_progress)
        timing = QHBoxLayout()
        timing.setSpacing(28)
        self.active_elapsed = label("Écoulé  —", "muted")
        self.active_remaining = label("Restant estimé  —", "muted")
        timing.addWidget(self.active_elapsed)
        timing.addWidget(self.active_remaining)
        timing.addStretch(1)
        content.addLayout(timing)
        self.error_state = QWidget()
        error_layout = QVBoxLayout(self.error_state)
        error_layout.setContentsMargins(0, 4, 0, 4)
        banner = QFrame()
        banner.setObjectName("banner")
        banner.setProperty("kind", "error")
        banner_layout = QVBoxLayout(banner)
        banner_layout.setContentsMargins(16, 12, 16, 12)
        self.error_message = label("", "errorText", wrap=True)
        self.error_message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        banner_layout.addWidget(self.error_message)
        self.error_hint = label("", "strong", wrap=True)
        self.error_title = label("Le traitement a échoué", "sectionTitle")
        self._error_report = ""
        error_layout.addWidget(self.error_title)
        error_layout.addWidget(banner)
        error_layout.addWidget(self.error_hint)
        error_buttons = QHBoxLayout()
        self.error_details_button = QPushButton("Détails techniques")
        self.error_details_button.setCheckable(True)
        self.copy_error_button = QPushButton("Copier le rapport")
        self.copy_error_button.setToolTip("Copie le message et les détails techniques pour les signaler")
        self.copy_error_button.clicked.connect(self._copy_error_report)
        error_buttons.addWidget(self.error_details_button)
        error_buttons.addWidget(self.copy_error_button)
        error_buttons.addStretch(1)
        error_layout.addLayout(error_buttons)
        self.error_details = QPlainTextEdit()
        self.error_details.setReadOnly(True)
        self.error_details.setObjectName("mono")
        self.error_details.setMaximumHeight(160)
        self.error_details.setVisible(False)
        self.error_details_button.toggled.connect(self.error_details.setVisible)
        self.error_details_button.toggled.connect(lambda _on: self.copy_error_button.setText("Copier le rapport"))
        error_layout.addWidget(self.error_details)
        for widget in (self.active_empty, self.active_content, self.error_state):
            self.active_stack.addWidget(widget)
        layout.addWidget(self.active_stack)
        return card

    def _build_queue_card(self) -> QWidget:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(20, 14, 16, 14)
        self.queue_heading = label("File d'attente", "sectionTitle")
        clear = QPushButton("Vider la file")
        clear.setToolTip("Vider la file (Ctrl+Maj+Suppr)")
        clear.clicked.connect(self.clearQueueRequested)
        header.addWidget(self.queue_heading, 1)
        header.addWidget(clear)
        layout.addLayout(header)
        layout.addWidget(divider())
        self.queue_table = QTableWidget(0, 5)
        self.queue_table.setHorizontalHeaderLabels(["FICHIER", "DURÉE", "STATUT", "PROGRESSION", ""])
        self.queue_table.verticalHeader().setVisible(False)
        self.queue_table.setShowGrid(False)
        self.queue_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.queue_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.queue_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.queue_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.queue_table.setAccessibleName("File d'attente")
        header_view = self.queue_table.horizontalHeader()
        header_view.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        header_view.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.queue_table.setColumnWidth(2, 150)
        self.queue_table.setColumnWidth(3, 170)
        self.queue_empty = label("La file est vide. Ajoutez des fichiers avec « Ajouter des fichiers » (Ctrl+O).", "muted", wrap=True)
        self.queue_empty.setContentsMargins(20, 18, 20, 18)
        layout.addWidget(self.queue_empty)
        layout.addWidget(self.queue_table, 1)
        return card

    def _build_inspector(self) -> QWidget:
        card = Card()
        card.setFixedWidth(340)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(0)
        heading = QHBoxLayout()
        heading.addWidget(label("Réglages du lot", "sectionTitle"), 1)
        edit = QPushButton("Modifier")
        edit.setObjectName("linkButton")
        edit.setCursor(Qt.CursorShape.PointingHandCursor)
        edit.clicked.connect(self.settingsRequested)
        heading.addWidget(edit)
        layout.addLayout(heading)
        layout.addSpacing(6)
        self._setting_rows: dict[str, LabeledValue] = {}
        for name in ("Langue", "Profil", "Moteur IA", "Modèle", "GPU", "Amélioration audio", "Séparation des voix", "Vocabulaire", "Formats de sortie"):
            row = LabeledValue(name, "—")
            self._setting_rows[name] = row
            layout.addWidget(row)
        layout.addSpacing(14)
        layout.addWidget(label("Les réglages sont figés au lancement de chaque fichier. Les exports sont créés à côté du média source.", "small", wrap=True))
        return card

    # ---- Relecture ------------------------------------------------------------
    def _build_results_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.review_editor = ReviewEditor()
        self.review_editor.saveRequested.connect(self.correctionsSaveRequested)
        self.review_editor.enrollRequested.connect(self.enrollRequested)
        self.review_editor.rediarizeRequested.connect(self.rediarizeRequested)
        self.review_editor.reviewCountChanged.connect(self.set_review_count)
        self.review_editor.backRequested.connect(lambda: self.set_page("Historique"))
        layout.addWidget(self.review_editor, 1)
        return page

    # ---- Historique -------------------------------------------------------------
    def _build_history_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.history_header = PageHeader("Historique", "")
        import_button = QPushButton("Importer l'historique V11…")
        import_button.clicked.connect(self.legacyImportRequested)
        self.history_header.add_action(import_button)
        outer.addWidget(self.history_header)
        body = QVBoxLayout()
        body.setContentsMargins(32, 24, 32, 24)
        body.setSpacing(16)
        filters = QHBoxLayout()
        filters.setSpacing(12)
        self.history_search = QLineEdit()
        self.history_search.setPlaceholderText("Rechercher un fichier")
        self.history_search.setClearButtonEnabled(True)
        self.history_search.addAction(icons.icon("search", COLORS["muted"]), QLineEdit.ActionPosition.LeadingPosition)
        self.history_search.setMaximumWidth(420)
        self.history_search.textChanged.connect(lambda _text: self._render_history())
        self.history_filter = QComboBox()
        for text, value in (("Tous les états", "all"), ("Terminés", "done"), ("En erreur", "error"), ("En attente ou annulés", "wait")):
            self.history_filter.addItem(text, value)
        self.history_filter.currentIndexChanged.connect(lambda _index: self._render_history())
        filters.addWidget(self.history_search, 1)
        filters.addWidget(self.history_filter)
        filters.addStretch(1)
        body.addLayout(filters)
        card = Card()
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        self.history_table = QTableWidget(0, 4)
        self.history_table.setHorizontalHeaderLabels(["FICHIER", "DATE", "ÉTAT", ""])
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.setShowGrid(False)
        self.history_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.history_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.history_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.history_table.setAccessibleName("Historique des transcriptions")
        header_view = self.history_table.horizontalHeader()
        header_view.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.history_table.setColumnWidth(2, 170)
        self.history_table.cellDoubleClicked.connect(self._history_open_row)
        card_layout.addWidget(self.history_table)
        body.addWidget(card, 1)
        outer.addLayout(body, 1)
        # Compatibilité avec l'ancienne liste (tests, raccourcis).
        self.history_list = self.history_table
        return page

    def _render_history(self) -> None:
        query = self.history_search.text().strip().casefold()
        mode = self.history_filter.currentData()
        rows = []
        for entry in self._history_entries:
            name = str(entry.get("filename", entry.get("title", "Transcription")))
            status = str(entry.get("status", ""))
            kind = status_kind(status)
            if query and query not in name.casefold():
                continue
            if mode not in {None, "all"} and kind != mode and not (mode == "done" and kind == "review"):
                continue
            rows.append((entry, name, status, kind))
        self.history_table.setRowCount(len(rows))
        for row, (entry, name, status, kind) in enumerate(rows):
            job_id = str(entry.get("id", ""))
            item = QTableWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, job_id)
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            self.history_table.setItem(row, 0, item)
            self.history_table.setItem(row, 1, QTableWidgetItem(str(entry.get("date", ""))))
            holder = QWidget()
            holder_layout = QHBoxLayout(holder)
            holder_layout.setContentsMargins(12, 0, 12, 0)
            holder_layout.addWidget(Pill(status or "—", kind), 0, Qt.AlignmentFlag.AlignVCenter)
            holder_layout.addStretch(1)
            self.history_table.setCellWidget(row, 2, holder)
            actions = QWidget()
            actions_layout = QHBoxLayout(actions)
            actions_layout.setContentsMargins(8, 0, 12, 0)
            actions_layout.setSpacing(8)
            open_button = QPushButton("Ouvrir")
            open_button.setEnabled(kind in {"done", "review"})
            open_button.clicked.connect(lambda _checked=False, value=job_id: self.resultRequested.emit(value))
            folder_button = QPushButton("Dossier")
            folder_button.clicked.connect(lambda _checked=False, value=job_id: self.openFolderRequested.emit(value))
            actions_layout.addWidget(open_button)
            actions_layout.addWidget(folder_button)
            self.history_table.setCellWidget(row, 3, actions)
            self.history_table.setRowHeight(row, 54)
        total = len(self._history_entries)
        self.history_header.set_subtitle(
            f"{total} transcription{'s' if total > 1 else ''}" + (f" · {len(rows)} affichée(s)" if len(rows) != total else "")
        )

    def _history_open_row(self, row: int, _column: int) -> None:
        item = self.history_table.item(row, 0)
        if item is not None:
            self.resultRequested.emit(str(item.data(Qt.ItemDataRole.UserRole) or ""))

    # ---- Microphone ---------------------------------------------------------
    def _build_microphone_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = PageHeader(
            "Microphone",
            "Enregistrement local avec transcription progressive ; le fichier complet est retranscrit à l'arrêt.",
        )
        self.microphone_start_button = QPushButton("Démarrer l'enregistrement")
        self.microphone_start_button.setObjectName("primaryButton")
        self.microphone_start_button.setIcon(icons.icon("micro", COLORS["on_accent"]))
        self.microphone_start_button.clicked.connect(self.microphoneStartRequested)
        self.microphone_stop_button = QPushButton("Arrêter et finaliser")
        self.microphone_stop_button.setObjectName("dangerButton")
        self.microphone_stop_button.setIcon(icons.icon("stop", COLORS["danger"]))
        self.microphone_stop_button.clicked.connect(self.microphoneStopRequested)
        self.microphone_stop_button.setEnabled(False)
        header.add_action(self.microphone_stop_button)
        header.add_action(self.microphone_start_button)
        outer.addWidget(header)
        body = QVBoxLayout()
        body.setContentsMargins(32, 24, 32, 24)
        card = Card()
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 18, 20, 20)
        card_layout.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(label("Transcription en direct", "sectionTitle"), 1)
        self.microphone_status = Pill("Prêt à enregistrer", "wait")
        top.addWidget(self.microphone_status)
        card_layout.addLayout(top)
        self.live_language_label = label("Langue imposée par les réglages", "muted")
        card_layout.addWidget(self.live_language_label)
        self.live_text = QTextEdit()
        self.live_text.setPlaceholderText("Le texte prononcé apparaîtra ici.")
        self.live_text.setAccessibleName("Transcription micro en direct")
        card_layout.addWidget(self.live_text, 1)
        body.addWidget(card, 1)
        outer.addLayout(body, 1)
        return page

    # ---- Réglages -------------------------------------------------------------
    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = PageHeader("Réglages", "Valeurs utilisées pour les prochains fichiers")
        reset = QPushButton("Annuler les modifications")
        reset.clicked.connect(self.settingsResetRequested)
        save = QPushButton("Enregistrer")
        save.setObjectName("primaryButton")
        save.setShortcut(QKeySequence("Ctrl+Return"))
        save.clicked.connect(lambda: self.settingsSaveRequested.emit(self.current_settings()))
        header.add_action(reset)
        header.add_action(save)
        outer.addWidget(header)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName("scrollContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 24, 32, 32)
        layout.setSpacing(20)

        # Transcription
        self.language_combo = Segmented([("Français", "fr"), ("English", "en")], accessible_name="Langue")
        self.profile_combo = ChoiceCards(
            [
                ("Prudent", "Faisceau 5, relances anti-boucle, seconde passe sur les passages incertains.", "prudent"),
                ("Équilibré", "Faisceau 5, seconde passe limitée.", "equilibre"),
                ("Rapide", "Brouillon, sans seconde passe.", "rapide"),
            ],
            accessible_name="Profil",
        )
        self.engine_combo = _combo([("OpenAI Whisper", "openai-whisper"), ("Faster-Whisper (2 à 4× plus rapide)", "faster-whisper")])
        self.model_combo = _combo([("large-v3 (recommandé)", "large-v3"), ("large-v3-turbo", "large-v3-turbo"), ("medium", "medium"), ("small", "small")])
        self.device_combo = _combo([("Automatique (GPU si disponible)", "auto"), ("NVIDIA CUDA", "cuda"), ("CPU", "cpu")])
        self.enhancement_combo = ChoiceCards(
            [
                ("Prudente", "Recommandé pour un dictaphone.", "prudent"),
                ("Voix difficile", "Débruitage plus fort.", "voix-difficile"),
                ("Aucune", "Signal d'origine.", "off"),
            ],
            accessible_name="Amélioration audio",
        )
        layout.addWidget(
            _section(
                "Transcription",
                "Appliqué à chaque nouveau fichier ajouté à la file.",
                [
                    ("Langue", "Pas de détection automatique : la langue est imposée.", _left(self.language_combo)),
                    ("Profil", "Prudent est conseillé pour un texte à relire le moins possible.", self.profile_combo),
                    ("Moteur", "Les deux moteurs utilisent les mêmes fenêtres et paramètres.", _limited(self.engine_combo)),
                    ("Modèle", "", _limited(self.model_combo)),
                    ("Matériel", "", _limited(self.device_combo)),
                    ("Amélioration audio", "Nivellement doux du volume, pour la transcription seulement.", self.enhancement_combo),
                ],
            )
        )

        # Vocabulaire
        self.vocabulary_edit = QPlainTextEdit()
        self.vocabulary_edit.setPlaceholderText("Un terme par ligne : noms de projets, sigles, noms propres…")
        self.vocabulary_edit.setFixedHeight(104)
        self.vocabulary_edit.setMaximumWidth(560)
        self.participants_edit = QLineEdit()
        self.participants_edit.setPlaceholderText("Prénoms séparés par des virgules")
        self.context_edit = QLineEdit()
        self.context_edit.setPlaceholderText("Ex. : réunion d'équipe, projet de communication produit")
        layout.addWidget(
            _section(
                "Vocabulaire et contexte",
                "Aide Whisper à orthographier les noms propres et les sigles.",
                [
                    ("Termes attendus", "Un terme par ligne.", self.vocabulary_edit),
                    ("Participants", "Aide à l'orthographe des prénoms.", _limited(self.participants_edit, 560)),
                    ("Contexte", "Une phrase courte.", _limited(self.context_edit, 560)),
                ],
            )
        )

        # Intervenants
        self.diarization_check = QCheckBox("Séparer les voix")
        self.diarization_check.setChecked(True)
        self.diarization_backend_combo = _combo(
            [("pyannote community-1 (recommandé)", "pyannote"), ("Méthode V9.5 (Resemblyzer)", "classique")]
        )
        count_row = QWidget()
        count_layout = QHBoxLayout(count_row)
        count_layout.setContentsMargins(0, 0, 0, 0)
        count_layout.setSpacing(10)
        self.count_mode_combo = _combo([("Automatique", "auto"), ("Nombre exact", "exact"), ("Entre deux bornes", "bounds")])
        self.count_mode_combo.setFixedWidth(200)
        self.speaker_count_combo = _combo([(str(n), n) for n in range(1, 11)])
        self.speaker_count_combo.setCurrentIndex(1)
        self.min_speakers_combo = _combo([("—", None)] + [(str(n), n) for n in range(1, 11)])
        self.max_speakers_combo = _combo([("—", None)] + [(str(n), n) for n in range(1, 11)])
        self.count_exact_label = label("voix", "muted")
        self.count_min_label = label("au moins", "muted")
        self.count_max_label = label("au plus", "muted")
        for widget in (self.speaker_count_combo, self.min_speakers_combo, self.max_speakers_combo):
            widget.setFixedWidth(80)
        for widget in (self.count_mode_combo, self.speaker_count_combo, self.count_exact_label, self.count_min_label,
                       self.min_speakers_combo, self.count_max_label, self.max_speakers_combo):
            count_layout.addWidget(widget)
        count_layout.addStretch(1)
        self.count_mode_combo.currentIndexChanged.connect(lambda _index: self._sync_count_mode())
        self.pyannote_banner = QFrame()
        self.pyannote_banner.setObjectName("banner")
        self.pyannote_banner.setProperty("kind", "ok")
        banner_layout = QHBoxLayout(self.pyannote_banner)
        banner_layout.setContentsMargins(14, 10, 14, 10)
        self.pyannote_status = label("Vérification…", wrap=True)
        banner_layout.addWidget(self.pyannote_status, 1)
        self.pyannote_download_row = QWidget()
        download_layout = QVBoxLayout(self.pyannote_download_row)
        download_layout.setContentsMargins(0, 8, 0, 0)
        download_layout.setSpacing(8)
        token_row = QHBoxLayout()
        self.pyannote_token_edit = QLineEdit()
        self.pyannote_token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pyannote_token_edit.setPlaceholderText("Jeton Hugging Face (hf_…), utilisé une seule fois")
        self.pyannote_download_button = QPushButton("Télécharger le modèle")
        self.pyannote_download_button.clicked.connect(lambda: self.pyannoteDownloadRequested.emit(self.pyannote_token_edit.text()))
        token_row.addWidget(self.pyannote_token_edit, 1)
        token_row.addWidget(self.pyannote_download_button)
        download_layout.addLayout(token_row)
        download_layout.addWidget(
            label(
                "Acceptez d'abord les conditions sur huggingface.co/pyannote/speaker-diarization-community-1, "
                "puis créez un jeton en lecture. Le modèle est ensuite utilisé hors ligne.",
                "fieldHelp",
                wrap=True,
            )
        )
        pyannote_box = QWidget()
        pyannote_layout = QVBoxLayout(pyannote_box)
        pyannote_layout.setContentsMargins(0, 0, 0, 0)
        pyannote_layout.addWidget(self.pyannote_banner)
        pyannote_layout.addWidget(self.pyannote_download_row)
        pyannote_box.setMaximumWidth(620)
        profiles = QWidget()
        profiles_layout = QHBoxLayout(profiles)
        profiles_layout.setContentsMargins(0, 0, 0, 0)
        self.profiles_list = QListWidget()
        self.profiles_list.setFixedHeight(110)
        self.profiles_list.setMaximumWidth(460)
        remove_profile = QPushButton("Oublier la voix")
        remove_profile.clicked.connect(self._remove_selected_profile)
        profiles_layout.addWidget(self.profiles_list, 1)
        profiles_layout.addWidget(remove_profile, 0, Qt.AlignmentFlag.AlignTop)
        profiles_layout.addStretch(1)
        layout.addWidget(
            _section(
                "Intervenants",
                "Séparation des voix et reconnaissance des personnes déjà mémorisées.",
                [
                    ("Séparer les voix", "", self.diarization_check),
                    ("Méthode", "", _limited(self.diarization_backend_combo)),
                    ("Nombre de voix", "Indiquer le nombre exact est le réglage qui améliore le plus le résultat.", count_row),
                    ("Modèle pyannote", "", pyannote_box),
                    ("Voix mémorisées", "Reconnues automatiquement dans les prochaines transcriptions.", profiles),
                ],
            )
        )

        # Exports et apparence
        formats = QWidget()
        formats_layout = QHBoxLayout(formats)
        formats_layout.setContentsMargins(0, 0, 0, 0)
        formats_layout.setSpacing(10)
        self.format_checks: dict[str, QCheckBox] = {}
        for name in ("txt", "docx", "pdf", "csv"):
            check = QCheckBox(name.upper())
            check.setChecked(name == "txt")
            check.setEnabled(name != "txt")
            self.format_checks[name] = check
            formats_layout.addWidget(check)
        formats_layout.addStretch(1)
        self.theme_combo = Segmented([("Clair", "clair"), ("Sombre", "sombre")], accessible_name="Thème")
        layout.addWidget(
            _section(
                "Exports et apparence",
                "Les fichiers sont créés à côté du média, sans jamais écraser un fichier existant.",
                [
                    ("Formats", "TXT est toujours produit, avec une version brute sans intervenants.", formats),
                    ("Thème", "Appliqué immédiatement après l'enregistrement.", _left(self.theme_combo)),
                ],
            )
        )

        # À propos
        licenses_button = QPushButton("Licences et mentions")
        licenses_button.setToolTip("Composants libres utilisés par Transcript et leurs licences")
        licenses_button.clicked.connect(self._show_licenses)
        layout.addWidget(
            _section(
                "À propos",
                f"Transcript {__version__} · traitement 100 % local.",
                [
                    (
                        "Composants tiers",
                        "Whisper, pyannote, Qt, FFmpeg… et leurs licences.",
                        _left(licenses_button),
                    ),
                ],
            )
        )
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        self._sync_count_mode()
        # Compatibilité : ancien résumé de réglages.
        self.settings_summary = QListWidget()
        self.settings_summary.setVisible(False)
        return page

    def _sync_count_mode(self) -> None:
        mode = self.count_mode_combo.currentData()
        for widget in (self.speaker_count_combo, self.count_exact_label):
            widget.setVisible(mode == "exact")
        for widget in (self.min_speakers_combo, self.max_speakers_combo, self.count_min_label, self.count_max_label):
            widget.setVisible(mode == "bounds")

    def show_count_settings(self, speaker_count: int | None, minimum: int | None, maximum: int | None) -> None:
        if speaker_count:
            self.count_mode_combo.setCurrentIndex(1)
            self.speaker_count_combo.setCurrentIndex(self.speaker_count_combo.findData(speaker_count))
        elif minimum or maximum:
            self.count_mode_combo.setCurrentIndex(2)
        else:
            self.count_mode_combo.setCurrentIndex(0)
        self._sync_count_mode()

    def _remove_selected_profile(self) -> None:
        item = self.profiles_list.currentItem()
        if item and item.text() != "Aucune voix mémorisée":
            self.profileRemoveRequested.emit(item.text())

    def _show_licenses(self) -> None:
        from .licenses_dialog import LicensesDialog

        LicensesDialog(self).exec()

    # ---- Divers -----------------------------------------------------------
    def _file_cell(self, filename: str, media_info: str) -> QWidget:
        cell = QWidget()
        layout = QVBoxLayout(cell)
        layout.setContentsMargins(14, 6, 8, 6)
        layout.setSpacing(1)
        name = label(filename, "strong")
        name.setToolTip(filename)
        layout.addWidget(name)
        if media_info:
            layout.addWidget(label(media_info, "small"))
        return cell

    def _row_actions(self, job_id: str) -> QWidget:
        actions = QWidget()
        layout = QHBoxLayout(actions)
        layout.setContentsMargins(4, 0, 12, 0)
        layout.setSpacing(6)
        for icon_name, text, callback in (
            ("up", "Monter", lambda: self.moveRequested.emit(job_id, -1)),
            ("down", "Descendre", lambda: self.moveRequested.emit(job_id, 1)),
            ("close", "Retirer", lambda: self.removeRequested.emit(job_id)),
        ):
            button = QToolButton()
            button.setObjectName("actionButton")
            button.setIcon(icons.icon(icon_name, COLORS["text2"], 16))
            button.setFixedSize(34, 34)
            button.setToolTip(text)
            button.setAccessibleName(f"{text} {self._job_info.get(job_id, {}).get('filename', '')}")
            button.clicked.connect(callback)
            layout.addWidget(button)
        return actions

    def _install_shortcuts(self) -> None:
        for sequence, callback in (
            ("Ctrl+Shift+Delete", self.clearQueueRequested.emit),
            ("Ctrl+,", lambda: self.set_page("Réglages")),
            ("Ctrl+R", lambda: self.set_page("Résultats")),
            ("Escape", lambda: self.cancelRequested.emit(self._active_job_id) if self._active_state == "active" else None),
        ):
            action = QAction(self)
            action.setShortcut(QKeySequence(sequence))
            action.triggered.connect(callback)
            self.addAction(action)

    def _refresh_queue_heading(self) -> None:
        count = len(self._jobs)
        self.queue_heading.setText(f"File d'attente · {count}")
        self.queue_empty.setVisible(count == 0)
        self.queue_table.setVisible(count > 0)
        profile = self._settings_snapshot.get("profile_label") or ""
        if count:
            self.transcribe_header.set_subtitle(
                f"{count} fichier{'s' if count > 1 else ''} dans la file" + (f" · profil {profile}" if profile else "")
            )
        else:
            self.transcribe_header.set_subtitle("Aucun fichier dans la file" + (f" · profil {profile}" if profile else ""))

    def _reindex_jobs(self) -> None:
        self._jobs.clear()
        for row in range(self.queue_table.rowCount()):
            item = self.queue_table.item(row, 0)
            self._jobs[str(item.data(Qt.ItemDataRole.UserRole))] = row


# ---------------------------------------------------------------------------


def _combo(items: list[tuple[str, Any]]) -> QComboBox:
    combo = QComboBox()
    for text, value in items:
        combo.addItem(text, value)
    return combo


def _limited(widget: QWidget, width: int = 420) -> QWidget:
    widget.setMaximumWidth(width)
    return widget


def _left(widget: QWidget) -> QWidget:
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(widget)
    layout.addStretch(1)
    return holder


def _section(title: str, subtitle: str, rows: list[tuple[str, str, QWidget]]) -> QWidget:
    card = Card()
    layout = QVBoxLayout(card)
    layout.setContentsMargins(24, 20, 24, 6)
    layout.setSpacing(0)
    layout.addWidget(label(title, "sectionTitle"))
    layout.addSpacing(4)
    layout.addWidget(label(subtitle, "sectionSubtitle", wrap=True))
    layout.addSpacing(10)
    for index, (name, help_text, control) in enumerate(rows):
        layout.addWidget(FormRow(name, help_text, control))
    return card


def _engine_label(value: Any) -> str:
    return {"openai-whisper": "OpenAI Whisper", "faster-whisper": "Faster-Whisper"}.get(str(value), str(value or "—"))


def _diarization_label(settings: Mapping[str, Any]) -> str:
    if not settings.get("diarization", True):
        return "Désactivée"
    backend = "pyannote" if settings.get("diarization_backend", "pyannote") == "pyannote" else "V9.5"
    count = settings.get("speaker_count")
    if count:
        return f"{backend} · {count} voix"
    low, high = settings.get("min_speakers"), settings.get("max_speakers")
    if low or high:
        return f"{backend} · {low or '?'} à {high or '?'} voix"
    return f"{backend} · automatique"


def _clock(seconds: float) -> str:
    minutes, remainder = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{remainder:02d}" if hours else f"{minutes:02d}:{remainder:02d}"


__all__ = ["MainWindow"]
