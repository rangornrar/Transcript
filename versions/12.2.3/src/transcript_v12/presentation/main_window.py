"""Native PySide6 main window for Transcript V12.

This module is presentation-only: every user intent is emitted as a Qt signal,
and all application state is supplied through public methods.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .theme import COLORS, application_stylesheet
from .widgets import Card, EmptyState, LabeledValue, NavigationButton, ProgressCell, standard_icon


class MainWindow(QMainWindow):
    """Controller-neutral V12 shell matching the selected queue direction."""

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
    navigationRequested = Signal(str)
    microphoneStartRequested = Signal()
    microphoneStopRequested = Signal()
    resultSaveRequested = Signal(str, str)

    PAGE_NAMES = ("Transcrire", "File", "Résultats", "Historique", "Microphone", "Réglages")

    def __init__(self, *, demo: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Transcript V12.2.3")
        self.resize(1488, 1058)
        self.setMinimumSize(1080, 720)
        self.setStyleSheet(application_stylesheet())
        self._jobs: dict[str, int] = {}
        self._progress_cells: dict[str, ProgressCell] = {}
        self._active_job_id = ""
        self._active_state = "empty"
        self._pages: dict[str, QWidget] = {}
        self._nav_buttons: dict[str, NavigationButton] = {}
        self._build_ui()
        self._install_shortcuts()
        self.set_state("empty")
        if demo:
            self.load_demo_state()

    # ---- Public controller API -------------------------------------------------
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
        """Append a queue row or update it when *job_id* already exists."""

        if job_id in self._jobs:
            self.update_job(
                job_id,
                filename=filename,
                media_info=media_info,
                duration=duration,
                status=status,
                progress=progress,
            )
            return
        row = self.queue_table.rowCount()
        self.queue_table.insertRow(row)
        self._jobs[job_id] = row
        number = QTableWidgetItem(str(row + 1))
        number.setData(Qt.ItemDataRole.UserRole, job_id)
        self.queue_table.setItem(row, 0, number)
        self.queue_table.setItem(row, 1, QTableWidgetItem(self._file_cell_text(filename, media_info)))
        self.queue_table.setItem(row, 2, QTableWidgetItem(duration))
        status_item = QTableWidgetItem(status)
        self.queue_table.setItem(row, 3, status_item)
        progress_cell = ProgressCell(progress)
        self._progress_cells[job_id] = progress_cell
        self.queue_table.setCellWidget(row, 4, progress_cell)
        self.queue_table.setCellWidget(row, 5, self._row_actions(job_id))
        self.queue_table.setRowHeight(row, 70)
        self._style_status(status_item, status)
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
            raise KeyError(f"Unknown queue job: {job_id}")
        if filename is not None or media_info is not None:
            current = self.queue_table.item(row, 1).text().split("\n", 1)
            self.queue_table.item(row, 1).setText(
                self._file_cell_text(filename or current[0], media_info if media_info is not None else (current[1] if len(current) > 1 else ""))
            )
        if duration is not None:
            self.queue_table.item(row, 2).setText(duration)
        if status is not None:
            item = self.queue_table.item(row, 3)
            item.setText(status)
            self._style_status(item, status)
        if progress is not None:
            self._progress_cells[job_id].set_progress(progress)

    def remove_job(self, job_id: str) -> None:
        row = self._jobs.get(job_id)
        if row is None:
            return
        self.queue_table.removeRow(row)
        self._progress_cells.pop(job_id, None)
        self._reindex_jobs()
        self._refresh_queue_heading()
        if not self._jobs and not self._active_job_id:
            self.set_state("empty")

    def clear_jobs(self) -> None:
        self.queue_table.setRowCount(0)
        self._jobs.clear()
        self._progress_cells.clear()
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
        self.active_filename.setText(filename)
        self.active_meta.setText(media_info)
        self.active_progress.setValue(max(0, min(100, round(float(progress)))))
        self.active_percent.setText(f"{self.active_progress.value()}%")
        self.active_phase.setText(phase)
        self.active_detail.setText(detail)
        self.active_elapsed.setText(f"Temps écoulé : {elapsed}")
        self.active_remaining.setText(f"Temps restant estimé : {remaining}")
        self.active_stack.setCurrentWidget(self.active_content)
        self.view_result_button.setEnabled(False)
        self.set_state("active")
        row = self._jobs.get(job_id)
        if row is not None:
            self.queue_table.selectRow(row)

    def show_result(self, job_id: str, text: str, *, title: str = "Résultat") -> None:
        self._active_job_id = job_id
        self.result_title.setText(title)
        self.result_text.setPlainText(text)
        self.view_result_button.setEnabled(True)
        self.active_progress.setValue(100)
        self.active_percent.setText("100%")
        self.active_phase.setText("Transcription terminée")
        self.active_stack.setCurrentWidget(self.active_content)
        self.set_state("completed")
        self.set_page("Résultats")

    def show_error(self, job_id: str, message: str, *, recoverable: bool = True) -> None:
        self._active_job_id = job_id
        self.error_message.setText(message)
        self.error_hint.setText(
            "Vous pouvez corriger le problème puis relancer ce fichier."
            if recoverable
            else "Consultez les détails avant de poursuivre."
        )
        self.active_stack.setCurrentWidget(self.error_state)
        self.set_state("error")

    def show_settings(self, settings: Mapping[str, Any]) -> None:
        """Update the inspector and the dedicated settings summary page."""

        aliases = {
            "language": "Langue",
            "engine": "Moteur IA",
            "model": "Modèle",
            "device": "GPU",
            "diarization": "Séparation des voix",
            "speaker_count": "Nombre de voix",
            "formats": "Formats de sortie",
        }
        for key, label in aliases.items():
            if key in settings:
                self._setting_rows[label].set_value(settings[key])
        self.settings_summary.clear()
        for key, value in settings.items():
            self.settings_summary.addItem(f"{aliases.get(key, key)} : {value}")
        if "language" in settings:
            index = self.language_combo.findData(settings["language"])
            if index >= 0:
                self.language_combo.setCurrentIndex(index)
        if "engine" in settings:
            index = self.engine_combo.findData(settings["engine"])
            if index >= 0:
                self.engine_combo.setCurrentIndex(index)
        if "model" in settings:
            index = self.model_combo.findText(str(settings["model"]))
            if index >= 0:
                self.model_combo.setCurrentIndex(index)
        if "device" in settings:
            index = self.device_combo.findData(settings["device"])
            if index >= 0:
                self.device_combo.setCurrentIndex(index)
        if "diarization" in settings:
            self.diarization_check.setChecked(bool(settings["diarization"]))
        if "speaker_count" in settings:
            index = self.speaker_count_combo.findData(settings["speaker_count"])
            if index >= 0:
                self.speaker_count_combo.setCurrentIndex(index)
        raw_formats = settings.get("default_exports", settings.get("formats", ()))
        if isinstance(raw_formats, str):
            raw_formats = raw_formats.replace(",", " ").split()
        selected_formats = {str(value).lower() for value in raw_formats}
        if selected_formats:
            for name, control in self.format_checks.items():
                control.setChecked(name == "txt" or name in selected_formats)

    def show_history(self, entries: Iterable[Mapping[str, Any]]) -> None:
        self.history_list.clear()
        for entry in entries:
            title = entry.get("filename", entry.get("title", "Transcription"))
            status = entry.get("status", "")
            date = entry.get("date", "")
            from PySide6.QtWidgets import QListWidgetItem

            item = QListWidgetItem("  ·  ".join(str(part) for part in (title, status, date) if part))
            item.setData(Qt.ItemDataRole.UserRole, str(entry.get("id", "")))
            self.history_list.addItem(item)
        if self.history_list.count() == 0:
            self.history_list.addItem("Aucune transcription dans l’historique")

    def show_acceleration_status(
        self,
        available: bool | None,
        message: str,
        *,
        detail: str = "",
    ) -> None:
        """Display the runtime result instead of a permanent placeholder."""

        color = COLORS["muted"] if available is None else (
            COLORS["success"] if available else COLORS["warning"]
        )
        self.gpu_status_label.setText(f"●  {message}")
        self.gpu_status_label.setStyleSheet(f"color: {color};")
        self.gpu_status_label.setToolTip(detail)
        self.gpu_status_label.setAccessibleDescription(detail or message)

    def reset_live_transcript(self, *, language: str) -> None:
        self.live_text.clear()
        self.live_text.setPlaceholderText(
            "Parlez normalement : les phrases apparaîtront ici toutes les quelques secondes."
        )
        label = "Français" if language == "fr" else "English"
        self.live_language_label.setText(f"Langue imposée : {label} · aucune détection automatique")
        self.set_microphone_state("loading", "Chargement du modèle local…")

    def append_live_segment(self, text: str, start: float, end: float) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        stamp = f"[{_clock(start)} – {_clock(end)}]"
        self.live_text.append(f"{stamp}  {cleaned}")
        scrollbar = self.live_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def set_microphone_state(self, state: str, message: str) -> None:
        if state not in {"idle", "loading", "recording", "finalizing", "error"}:
            raise ValueError(f"Unknown microphone state: {state}")
        self.microphone_status.setText(message)
        self.microphone_status.setObjectName(
            "errorText" if state == "error" else "successText" if state == "recording" else "muted"
        )
        self.microphone_status.style().unpolish(self.microphone_status)
        self.microphone_status.style().polish(self.microphone_status)
        self.microphone_start_button.setEnabled(state in {"idle", "error"})
        self.microphone_stop_button.setEnabled(state in {"loading", "recording"})
        self.live_text.setReadOnly(state in {"loading", "recording", "finalizing"})

    def current_settings(self) -> dict[str, Any]:
        formats = ["txt"]
        for name, control in self.format_checks.items():
            if name != "txt" and control.isChecked():
                formats.append(name)
        count = self.speaker_count_combo.currentData()
        return {
            "language": self.language_combo.currentData(),
            "engine": self.engine_combo.currentData(),
            "model": self.model_combo.currentText(),
            "device": self.device_combo.currentData(),
            "diarization": self.diarization_check.isChecked(),
            "speaker_count": count,
            "default_exports": tuple(formats),
        }

    def set_page(self, name: str) -> None:
        if name not in self._pages:
            raise KeyError(f"Unknown page: {name}")
        self.content_stack.setCurrentWidget(self._pages[name])
        self._nav_buttons[name].setChecked(True)
        self.navigationRequested.emit(name)

    def set_state(self, state: str, message: str = "") -> None:
        """Set one of: empty, ready, active, error or completed."""

        if state not in {"empty", "ready", "active", "error", "completed"}:
            raise ValueError(f"Unknown presentation state: {state}")
        self._active_state = state
        if state == "empty":
            self.active_stack.setCurrentWidget(self.active_empty)
            self.footer_status.setText("Prêt · Ajoutez un fichier pour commencer")
        elif state == "ready":
            self.active_stack.setCurrentWidget(self.active_empty)
            self.footer_status.setText(message or "Fichiers prêts à être transcrits")
        elif state == "active":
            self.active_stack.setCurrentWidget(self.active_content)
            self.footer_status.setText(message or "Traitement local · Aucun audio envoyé")
        elif state == "error":
            self.active_stack.setCurrentWidget(self.error_state)
            self.footer_status.setText(message or "Une intervention est nécessaire")
        else:
            self.footer_status.setText(message or "Transcription terminée")

    def load_demo_state(self) -> None:
        self.show_settings(
            {
                "language": "Français",
                "engine": "Faster-Whisper (local)",
                "model": "large-v3",
                "device": "NVIDIA GeForce RTX 3080",
                "diarization": "Activée",
                "speaker_count": "Automatique",
                "formats": "TXT, DOCX, PDF, CSV",
            }
        )
        self.add_job("demo-1", "reunion-client.wav", media_info="WAV  ·  2,8 Go", duration="1 h 24 min", status="En cours", progress=63)
        self.add_job("demo-2", "atelier-architecture.mp3", media_info="MP3  ·  1,1 Go", duration="52 min")
        self.add_job("demo-3", "compta.mp4", media_info="MP4  ·  1,6 Go", duration="1 h 12 min")
        self.show_active_task(
            "demo-1",
            "reunion-client.wav",
            media_info="WAV  ·  2,8 Go  ·  1 h 24 min",
            progress=63,
            phase="Transcription · segment 8 sur 13",
            detail="Préparation de la sortie structurée…",
            elapsed="24 min 17 s",
            remaining="14 min",
        )

    def closeEvent(self, event) -> None:  # noqa: N802 - API Qt
        if self._active_state == "active":
            answer = QMessageBox.question(
                self,
                "Traitement en cours",
                "Une transcription est active. Fermer l'application annulera le worker après son étape courante. Continuer ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        event.accept()

    # ---- Construction ----------------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._build_top_bar())
        self.content_stack = QStackedWidget()
        transcribe = self._build_transcribe_page()
        self._pages["Transcrire"] = transcribe
        self.content_stack.addWidget(transcribe)
        self._pages["File"] = self._build_queue_page()
        self._pages["Résultats"] = self._build_results_page()
        self._pages["Historique"] = self._build_history_page()
        self._pages["Microphone"] = self._build_microphone_page()
        self._pages["Réglages"] = self._build_settings_page()
        for name in self.PAGE_NAMES[1:]:
            self.content_stack.addWidget(self._pages[name])
        root_layout.addWidget(self.content_stack, 1)
        root_layout.addWidget(self._build_footer())
        self.setCentralWidget(root)

    def _build_top_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("topBar")
        bar.setFixedHeight(74)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(26, 10, 24, 10)
        layout.setSpacing(8)
        brand_icon = QLabel()
        brand_icon.setPixmap(standard_icon(self, QStyle.StandardPixmap.SP_MediaVolume).pixmap(34, 34))
        brand = QLabel("Transcript")
        brand.setObjectName("brand")
        layout.addWidget(brand_icon)
        layout.addWidget(brand)
        layout.addSpacing(30)
        icons = (
            QStyle.StandardPixmap.SP_MediaPlay,
            QStyle.StandardPixmap.SP_FileDialogListView,
            QStyle.StandardPixmap.SP_FileDialogDetailedView,
            QStyle.StandardPixmap.SP_BrowserReload,
            QStyle.StandardPixmap.SP_MediaVolume,
            QStyle.StandardPixmap.SP_ComputerIcon,
        )
        for index, (name, icon) in enumerate(zip(self.PAGE_NAMES, icons), 1):
            button = NavigationButton(name, standard_icon(self, icon), f"Alt+{index}")
            button.clicked.connect(lambda _checked=False, page=name: self.set_page(page))
            self._nav_buttons[name] = button
            layout.addWidget(button)
        layout.addStretch(1)
        self._nav_buttons["Transcrire"].setChecked(True)
        return bar

    def _build_transcribe_page(self) -> QWidget:
        page = QWidget()
        layout = QGridLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setHorizontalSpacing(16)
        layout.setVerticalSpacing(16)
        layout.setColumnStretch(0, 7)
        layout.setColumnStretch(1, 3)
        active = self._build_active_card()
        queue = self._build_queue_card()
        inspector = self._build_inspector()
        layout.addWidget(active, 0, 0)
        layout.addWidget(queue, 1, 0)
        layout.addWidget(inspector, 0, 1, 2, 1)
        layout.setRowStretch(1, 1)
        return page

    def _build_active_card(self) -> QWidget:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 15, 22, 16)
        title = QLabel("Transcription en cours")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        self.active_stack = QStackedWidget()
        self.active_empty = EmptyState(
            "Aucun fichier en cours",
            "Ajoutez des fichiers à la file. La tâche active, sa progression et son estimation apparaîtront ici.",
            standard_icon(self, QStyle.StandardPixmap.SP_FileIcon),
        )
        self.active_content = QWidget()
        content = QVBoxLayout(self.active_content)
        content.setContentsMargins(0, 10, 0, 0)
        file_row = QHBoxLayout()
        file_icon_container = QFrame()
        file_icon_container.setObjectName("fileIconContainer")
        file_icon_container.setFixedSize(76, 76)
        file_icon_layout = QVBoxLayout(file_icon_container)
        file_icon_layout.setContentsMargins(9, 9, 9, 9)
        file_icon = QLabel()
        file_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        file_icon.setPixmap(standard_icon(self, QStyle.StandardPixmap.SP_FileIcon).pixmap(48, 48))
        file_icon_layout.addWidget(file_icon)
        labels = QVBoxLayout()
        self.active_filename = QLabel("—")
        self.active_filename.setObjectName("fileTitle")
        self.active_meta = QLabel("—")
        self.active_meta.setObjectName("muted")
        labels.addWidget(self.active_filename)
        labels.addWidget(self.active_meta)
        file_row.addWidget(file_icon_container)
        file_row.addLayout(labels, 1)
        content.addLayout(file_row)
        progress_row = QHBoxLayout()
        self.active_progress = QProgressBar()
        self.active_progress.setRange(0, 100)
        self.active_progress.setTextVisible(False)
        self.active_progress.setAccessibleName("Progression de la transcription active")
        self.active_percent = QLabel("0%")
        self.active_percent.setObjectName("percentage")
        progress_row.addWidget(self.active_progress, 1)
        progress_row.addWidget(self.active_percent)
        content.addLayout(progress_row)
        self.active_phase = QLabel("Préparation")
        self.active_detail = QLabel("")
        self.active_detail.setObjectName("muted")
        content.addWidget(self.active_phase)
        content.addWidget(self.active_detail)
        timing = QHBoxLayout()
        self.active_elapsed = QLabel("Temps écoulé : —")
        self.active_remaining = QLabel("Temps restant estimé : —")
        timing.addWidget(self.active_elapsed)
        timing.addWidget(self.active_remaining)
        timing.addStretch(1)
        cancel = QPushButton("Annuler ce fichier")
        cancel.setObjectName("dangerButton")
        cancel.setIcon(standard_icon(self, QStyle.StandardPixmap.SP_DialogCancelButton))
        cancel.setAccessibleDescription("Demande l’annulation de la transcription active")
        cancel.clicked.connect(lambda: self.cancelRequested.emit(self._active_job_id))
        timing.addWidget(cancel)
        content.addLayout(timing)
        self.error_state = QWidget()
        error_layout = QVBoxLayout(self.error_state)
        error_layout.setContentsMargins(24, 30, 24, 30)
        self.error_message = QLabel()
        self.error_message.setObjectName("errorText")
        self.error_message.setWordWrap(True)
        self.error_hint = QLabel()
        self.error_hint.setObjectName("muted")
        self.error_hint.setWordWrap(True)
        error_layout.addWidget(self.error_message)
        error_layout.addWidget(self.error_hint)
        error_layout.addStretch(1)
        for widget in (self.active_empty, self.active_content, self.error_state):
            self.active_stack.addWidget(widget)
        layout.addWidget(self.active_stack)
        return card

    def _build_queue_card(self) -> QWidget:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 12, 20, 10)
        header = QHBoxLayout()
        self.queue_heading = QLabel("File de transcription (0)")
        self.queue_heading.setObjectName("pageTitle")
        add = QPushButton("Ajouter des fichiers")
        add.setObjectName("primaryButton")
        add.setIcon(standard_icon(self, QStyle.StandardPixmap.SP_FileDialogNewFolder))
        add.setShortcut(QKeySequence.StandardKey.Open)
        add.clicked.connect(self.filesRequested)
        start = QPushButton("Démarrer la transcription")
        start.setObjectName("primaryActionButton")
        start.setIcon(standard_icon(self, QStyle.StandardPixmap.SP_MediaPlay))
        start.clicked.connect(self.startQueueRequested)
        clear = QPushButton("Vider la file")
        clear.setIcon(standard_icon(self, QStyle.StandardPixmap.SP_TrashIcon))
        clear.clicked.connect(self.clearQueueRequested)
        header.addWidget(self.queue_heading)
        header.addStretch(1)
        header.addWidget(add)
        header.addWidget(start)
        header.addWidget(clear)
        layout.addLayout(header)
        self.queue_table = QTableWidget(0, 6)
        self.queue_table.setHorizontalHeaderLabels(["#", "Fichier", "Durée", "Statut", "Progression", "Actions"])
        self.queue_table.verticalHeader().setVisible(False)
        self.queue_table.setShowGrid(False)
        self.queue_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.queue_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.queue_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.queue_table.setAlternatingRowColors(False)
        self.queue_table.setAccessibleName("File de transcription")
        header_view = self.queue_table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.queue_table, 1)
        return card

    def _build_inspector(self) -> QWidget:
        card = Card()
        card.setMinimumWidth(330)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 14, 20, 18)
        heading = QHBoxLayout()
        title = QLabel("Paramètres actuels")
        title.setObjectName("pageTitle")
        edit = QPushButton("Modifier")
        edit.setObjectName("primaryButton")
        edit.setIcon(standard_icon(self, QStyle.StandardPixmap.SP_ComputerIcon))
        edit.clicked.connect(self.settingsRequested)
        heading.addWidget(title)
        heading.addStretch(1)
        heading.addWidget(edit)
        layout.addLayout(heading)
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet(f"color: {COLORS['border']};")
        layout.addWidget(divider)
        specifications = (
            ("Langue", QStyle.StandardPixmap.SP_DialogHelpButton),
            ("Moteur IA", QStyle.StandardPixmap.SP_ComputerIcon),
            ("Modèle", QStyle.StandardPixmap.SP_DriveHDIcon),
            ("GPU", QStyle.StandardPixmap.SP_DesktopIcon),
            ("Séparation des voix", QStyle.StandardPixmap.SP_MediaVolume),
            ("Nombre de voix", QStyle.StandardPixmap.SP_FileDialogListView),
            ("Formats de sortie", QStyle.StandardPixmap.SP_FileIcon),
        )
        self._setting_rows: dict[str, LabeledValue] = {}
        for name, icon in specifications:
            row = LabeledValue(name, "—", standard_icon(self, icon))
            self._setting_rows[name] = row
            layout.addWidget(row)
        layout.addStretch(1)
        divider2 = QFrame()
        divider2.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(divider2)
        privacy = QLabel("Traitement local · Aucun audio envoyé")
        privacy.setStyleSheet("font-weight: 700;")
        privacy.setWordWrap(True)
        explanation = QLabel("Toutes les transcriptions sont réalisées sur votre ordinateur. Aucune donnée n’est envoyée vers un service en ligne.")
        explanation.setObjectName("muted")
        explanation.setWordWrap(True)
        layout.addWidget(privacy)
        layout.addWidget(explanation)
        return card

    def _build_queue_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 18, 20, 18)
        title = QLabel("File de transcription")
        title.setObjectName("pageTitle")
        note = QLabel("La file complète reste disponible dans l’écran Transcrire pour garder le suivi et les paramètres côte à côte.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        open_transcribe = QPushButton("Afficher la file")
        open_transcribe.setObjectName("primaryButton")
        open_transcribe.clicked.connect(lambda: self.set_page("Transcrire"))
        layout.addWidget(title)
        layout.addWidget(note)
        layout.addWidget(open_transcribe, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        return page

    def _build_results_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        header = QHBoxLayout()
        self.result_title = QLabel("Résultats")
        self.result_title.setObjectName("pageTitle")
        header.addWidget(self.result_title)
        header.addStretch(1)
        layout.addLayout(header)
        self.result_text = QTextEdit()
        self.result_text.setReadOnly(False)
        self.result_text.setPlaceholderText("Le résultat de la transcription apparaîtra ici.")
        self.result_text.setAccessibleName("Texte de la transcription")
        layout.addWidget(self.result_text, 1)
        save = QPushButton("Enregistrer les corrections")
        save.setObjectName("primaryButton")
        save.clicked.connect(
            lambda: self.resultSaveRequested.emit(self._active_job_id, self.result_text.toPlainText())
        )
        layout.addWidget(save, alignment=Qt.AlignmentFlag.AlignRight)
        return page

    def _build_history_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        title = QLabel("Historique")
        title.setObjectName("pageTitle")
        self.history_list = QListWidget()
        self.history_list.setAccessibleName("Historique des transcriptions")
        layout.addWidget(title)
        layout.addWidget(self.history_list, 1)
        self.history_list.itemDoubleClicked.connect(
            lambda item: self.resultRequested.emit(str(item.data(Qt.ItemDataRole.UserRole) or ""))
        )
        return page

    def _build_microphone_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        title = QLabel("Microphone")
        title.setObjectName("pageTitle")
        description = QLabel(
            "L’audio reste sur cet ordinateur. Une transcription progressive apparaît pendant "
            "l’enregistrement, puis le fichier complet est vérifié à l’arrêt."
        )
        description.setObjectName("muted")
        description.setWordWrap(True)
        live_card = Card()
        live_layout = QVBoxLayout(live_card)
        live_layout.setContentsMargins(20, 16, 20, 20)
        live_header = QHBoxLayout()
        live_title = QLabel("Transcription en direct")
        live_title.setObjectName("sectionTitle")
        self.microphone_status = QLabel("Prêt à enregistrer")
        self.microphone_status.setObjectName("muted")
        live_header.addWidget(live_title)
        live_header.addStretch(1)
        live_header.addWidget(self.microphone_status)
        self.live_language_label = QLabel("Langue imposée par les réglages")
        self.live_language_label.setObjectName("muted")
        self.live_text = QTextEdit()
        self.live_text.setReadOnly(False)
        self.live_text.setPlaceholderText("Le texte prononcé apparaîtra ici.")
        self.live_text.setAccessibleName("Transcription micro en direct")
        live_layout.addLayout(live_header)
        live_layout.addWidget(self.live_language_label)
        live_layout.addWidget(self.live_text, 1)
        controls = QHBoxLayout()
        self.microphone_start_button = QPushButton("Démarrer l’enregistrement + direct")
        self.microphone_start_button.setObjectName("primaryActionButton")
        self.microphone_start_button.setIcon(standard_icon(self, QStyle.StandardPixmap.SP_MediaPlay))
        self.microphone_start_button.clicked.connect(self.microphoneStartRequested)
        self.microphone_stop_button = QPushButton("Arrêter et finaliser")
        self.microphone_stop_button.setObjectName("dangerButton")
        self.microphone_stop_button.setIcon(standard_icon(self, QStyle.StandardPixmap.SP_MediaStop))
        self.microphone_stop_button.clicked.connect(self.microphoneStopRequested)
        self.microphone_stop_button.setEnabled(False)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addWidget(live_card, 1)
        controls.addStretch(1)
        controls.addWidget(self.microphone_start_button)
        controls.addWidget(self.microphone_stop_button)
        controls.addStretch(1)
        layout.addLayout(controls)
        return page

    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        title = QLabel("Réglages")
        title.setObjectName("pageTitle")
        note = QLabel("Ces réglages sont figés pour chaque lot au moment du lancement.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        form_card = Card()
        form = QFormLayout(form_card)
        form.setContentsMargins(24, 20, 24, 20)
        form.setSpacing(14)
        self.language_combo = QComboBox()
        self.language_combo.addItem("Français", "fr")
        self.language_combo.addItem("English", "en")
        self.engine_combo = QComboBox()
        self.engine_combo.addItem("Faster-Whisper (recommandé)", "faster-whisper")
        self.engine_combo.addItem("OpenAI Whisper (compatibilité)", "openai-whisper")
        self.model_combo = QComboBox()
        self.model_combo.addItems(["large-v3-turbo", "large-v3", "medium", "small"])
        self.device_combo = QComboBox()
        self.device_combo.addItem("CPU (stable)", "cpu")
        self.device_combo.addItem("Automatique", "auto")
        self.device_combo.addItem("NVIDIA CUDA", "cuda")
        self.diarization_check = QCheckBox("Séparer les voix")
        self.diarization_check.setChecked(True)
        self.speaker_count_combo = QComboBox()
        self.speaker_count_combo.addItem("Automatique", None)
        for count in range(1, 11):
            self.speaker_count_combo.addItem(str(count), count)
        formats = QWidget()
        formats_layout = QHBoxLayout(formats)
        formats_layout.setContentsMargins(0, 0, 0, 0)
        self.format_checks: dict[str, QCheckBox] = {}
        for name in ("txt", "docx", "pdf", "csv"):
            check = QCheckBox(name.upper())
            check.setChecked(name == "txt")
            check.setEnabled(name != "txt")
            self.format_checks[name] = check
            formats_layout.addWidget(check)
        formats_layout.addStretch(1)
        form.addRow("Langue", self.language_combo)
        form.addRow("Moteur", self.engine_combo)
        form.addRow("Modèle", self.model_combo)
        form.addRow("Matériel", self.device_combo)
        form.addRow("Intervenants", self.diarization_check)
        form.addRow("Nombre de voix", self.speaker_count_combo)
        form.addRow("Exports", formats)
        apply_button = QPushButton("Appliquer les réglages")
        apply_button.setObjectName("primaryActionButton")
        apply_button.clicked.connect(lambda: self.settingsSaveRequested.emit(self.current_settings()))
        form.addRow("", apply_button)
        self.settings_summary = QListWidget()
        self.settings_summary.setAccessibleName("Résumé des réglages")
        layout.addWidget(title)
        layout.addWidget(note)
        layout.addWidget(form_card)
        layout.addWidget(self.settings_summary, 1)
        return page

    def _build_footer(self) -> QWidget:
        footer = QFrame()
        footer.setObjectName("footer")
        footer.setFixedHeight(76)
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(26, 10, 24, 10)
        self.gpu_status_label = QLabel("●  GPU : détection en cours…")
        self.gpu_status_label.setStyleSheet(f"color: {COLORS['muted']};")
        self.footer_status = QLabel("Traitement local · Aucun audio envoyé")
        self.footer_status.setObjectName("muted")
        self.view_result_button = QPushButton("Voir le résultat")
        self.view_result_button.setIcon(standard_icon(self, QStyle.StandardPixmap.SP_FileDialogDetailedView))
        self.view_result_button.clicked.connect(lambda: self.resultRequested.emit(self._active_job_id))
        self.view_result_button.setEnabled(False)
        open_folder = QPushButton("Ouvrir le dossier")
        open_folder.setObjectName("primaryButton")
        open_folder.setIcon(standard_icon(self, QStyle.StandardPixmap.SP_DirOpenIcon))
        open_folder.clicked.connect(lambda: self.openFolderRequested.emit(self._active_job_id))
        layout.addWidget(self.gpu_status_label)
        layout.addSpacing(26)
        layout.addWidget(self.footer_status)
        layout.addStretch(1)
        layout.addWidget(self.view_result_button)
        layout.addWidget(open_folder)
        return footer

    def _row_actions(self, job_id: str) -> QWidget:
        actions = QWidget()
        layout = QHBoxLayout(actions)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        definitions = (
            (QStyle.StandardPixmap.SP_ArrowUp, "Monter", lambda: self.moveRequested.emit(job_id, -1)),
            (QStyle.StandardPixmap.SP_ArrowDown, "Descendre", lambda: self.moveRequested.emit(job_id, 1)),
            (QStyle.StandardPixmap.SP_TrashIcon, "Retirer", lambda: self.removeRequested.emit(job_id)),
        )
        for icon, label, callback in definitions:
            button = QToolButton()
            button.setObjectName("actionButton")
            if label in {"Monter", "Descendre"}:
                button.setText("↑" if label == "Monter" else "↓")
            else:
                button.setIcon(standard_icon(self, icon))
            button.setToolTip(label)
            button.setAccessibleName(f"{label} {job_id}")
            button.clicked.connect(callback)
            layout.addWidget(button)
        return actions

    def _install_shortcuts(self) -> None:
        clear = QAction(self)
        clear.setShortcut(QKeySequence("Ctrl+Shift+Delete"))
        clear.triggered.connect(self.clearQueueRequested)
        self.addAction(clear)
        settings = QAction(self)
        settings.setShortcut(QKeySequence("Ctrl+,"))
        settings.triggered.connect(lambda: self.set_page("Réglages"))
        self.addAction(settings)
        results = QAction(self)
        results.setShortcut(QKeySequence("Ctrl+R"))
        results.triggered.connect(lambda: self.set_page("Résultats"))
        self.addAction(results)
        cancel = QAction(self)
        cancel.setShortcut(QKeySequence("Escape"))
        cancel.triggered.connect(lambda: self.cancelRequested.emit(self._active_job_id) if self._active_job_id else None)
        self.addAction(cancel)

    # ---- Helpers ---------------------------------------------------------------
    @staticmethod
    def _file_cell_text(filename: str, media_info: str) -> str:
        return f"{filename}\n{media_info}" if media_info else filename

    @staticmethod
    def _style_status(item: QTableWidgetItem, status: str) -> None:
        normalized = status.casefold()
        if "erreur" in normalized:
            color = COLORS["danger"]
        elif "termin" in normalized:
            color = COLORS["success"]
        elif "cours" in normalized:
            color = COLORS["blue"]
        else:
            color = COLORS["text"]
        item.setForeground(QColor(color))

    def _refresh_queue_heading(self) -> None:
        self.queue_heading.setText(f"File de transcription ({len(self._jobs)})")

    def _reindex_jobs(self) -> None:
        self._jobs.clear()
        for row in range(self.queue_table.rowCount()):
            item = self.queue_table.item(row, 0)
            item.setText(str(row + 1))
            job_id = str(item.data(Qt.ItemDataRole.UserRole))
            self._jobs[job_id] = row


__all__ = ["MainWindow"]


def _clock(seconds: float) -> str:
    minutes, remainder = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{remainder:02d}" if hours else f"{minutes:02d}:{remainder:02d}"
