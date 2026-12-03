"""Éditeur de relecture : texte par passage, intervenants et lecture audio.

Pensé pour obtenir une transcription parfaite rapidement :

* un clic sur un passage le fait entendre (Ctrl+Entrée), la lecture continue
  surligne le passage en cours ;
* le texte se corrige directement dans le tableau (double-clic ou F2) ;
* l'intervenant se change par passage ou pour une sélection, les voix se
  renomment, se fusionnent et peuvent être mémorisées pour les prochaines fois ;
* F3 passe au prochain passage « à vérifier » (boucle corrigée, audio difficile,
  confiance faible ou voix incertaine).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
import copy

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..domain.models import REVIEW_FLAGS
from . import icons
from .theme import COLORS, speaker_color
from .widgets import Card, Pill, SpeakerTimeline, repolish


COLUMN_TIME, COLUMN_SPEAKER, COLUMN_TEXT, COLUMN_STATE = range(4)
UNDO_LIMIT = 200
COMPACT_WIDTH = 1180  # sous cette largeur, le panneau des voix se replie


def clock(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, value = divmod(remainder, 60)
    return f"{hours:d}:{minutes:02d}:{value:02d}" if hours else f"{minutes:02d}:{value:02d}"


def review_reasons(segment: Mapping[str, Any]) -> list[str]:
    reasons = [flag for flag in segment.get("flags") or () if flag in REVIEW_FLAGS]
    confidence = segment.get("confidence")
    if confidence is not None and float(confidence) < 0.6:
        reasons.append("mots peu sûrs")
    speaker_confidence = segment.get("speaker_confidence")
    if speaker_confidence is not None and float(speaker_confidence) < 0.5:
        reasons.append("voix incertaine")
    return reasons


class _SpeakerDelegate(QStyledItemDelegate):
    def __init__(self, editor: "ReviewEditor") -> None:
        super().__init__(editor)
        self._editor = editor

    def createEditor(self, parent, _option, _index):  # noqa: N802 - API Qt
        combo = QComboBox(parent)
        for speaker_id, name in self._editor.speaker_choices():
            combo.addItem(name, speaker_id)
        return combo

    def setEditorData(self, editor, index):  # noqa: N802
        current = index.data(Qt.ItemDataRole.UserRole)
        position = editor.findData(current)
        editor.setCurrentIndex(max(0, position))

    def setModelData(self, editor, _model, index):  # noqa: N802
        row, speaker = index.row(), str(editor.currentData())
        # Le tableau est reconstruit : on attend la fin de l'édition en cours.
        QTimer.singleShot(0, lambda: self._editor.assign_speaker([row], speaker))


class ReviewEditor(QWidget):
    saveRequested = Signal(str, list, dict)
    enrollRequested = Signal(str, str, str)
    reviewCountChanged = Signal(int)
    backRequested = Signal()
    rediarizeRequested = Signal(str, object)  # job_id, nombre de voix (None = automatique)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.job_id = ""
        self.source: Path | None = None
        self.segments: list[dict[str, Any]] = []
        self.speaker_names: dict[str, str] = {}
        self.speaker_info: dict[str, dict[str, Any]] = {}
        self._dirty = False
        self._play_until: float | None = None
        self._player: Any = None
        self._audio_output: Any = None
        self._loading = False
        self._player_failed = False
        self._media_duration = 0.0
        self._undo: list[tuple[list[dict[str, Any]], dict[str, str]]] = []
        self._redo: list[tuple[list[dict[str, Any]], dict[str, str]]] = []
        self._row_of: dict[int, int] = {}
        self._colors: dict[str, QColor] = {}
        self._side_forced: bool | None = None
        self._build()

    # ------------------------------------------------------------------ API
    def load(
        self,
        job_id: str,
        result: Mapping[str, Any],
        *,
        title: str = "",
        source: str | Path | None = None,
    ) -> None:
        self.job_id = job_id
        segments = result.get("corrected_segments") or result.get("final_segments") or result.get("segments") or ()
        self.segments = [copy.deepcopy(dict(item)) for item in segments]
        for item in self.segments:
            item.setdefault("speaker_id", None)
            item.setdefault("flags", [])
        self.speaker_info = {key: dict(value) for key, value in (result.get("speakers") or {}).items()}
        self.speaker_names = {key: str(value.get("name") or key) for key, value in self.speaker_info.items()}
        self.speaker_names.update(result.get("speaker_names") or {})
        for item in self.segments:
            speaker = item.get("speaker_id")
            if speaker and speaker not in self.speaker_names:
                self.speaker_names[speaker] = str(item.get("speaker_name") or speaker)
        self.title_label.setText(title or "Relecture")
        self._selected_speaker_id = None
        self._media_duration = float((result.get("metadata") or {}).get("duration") or 0.0)
        self.source = Path(str(source or result.get("source") or "")) if (source or result.get("source")) else None
        self._set_media()
        self._refresh_table()
        self._refresh_speakers()
        self._update_summary(result.get("metadata") or {})
        self._undo.clear()
        self._redo.clear()
        self._update_undo_buttons()
        self._dirty = False
        self._update_save_state()

    def has_unsaved_changes(self) -> bool:
        return self._dirty

    def speaker_choices(self) -> list[tuple[str, str]]:
        return [(speaker_id, self.speaker_names.get(speaker_id, speaker_id)) for speaker_id in self._speaker_order()]

    def current_segments(self) -> list[dict[str, Any]]:
        output = []
        for item in self.segments:
            copied = copy.deepcopy(item)
            copied["speaker_name"] = self.speaker_names.get(str(item.get("speaker_id") or ""), item.get("speaker_name"))
            output.append(copied)
        return output

    # ------------------------------------------------------- Annuler/Rétablir
    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> None:
        if not self._undo:
            return
        self._commit_editor()
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())

    def redo(self) -> None:
        if not self._redo:
            return
        self._commit_editor()
        self._undo.append(self._snapshot())
        self._restore(self._redo.pop())

    def _snapshot(self) -> tuple[list[dict[str, Any]], dict[str, str]]:
        # Copie superficielle : les actions remplacent les listes (mots, drapeaux)
        # au lieu de les modifier, la copie de chaque dictionnaire suffit.
        return [dict(item) for item in self.segments], dict(self.speaker_names)

    def _push_undo(self) -> None:
        self._undo.append(self._snapshot())
        del self._undo[:-UNDO_LIMIT]
        self._redo.clear()
        self._update_undo_buttons()

    def _restore(self, state: tuple[list[dict[str, Any]], dict[str, str]]) -> None:
        segments, names = state
        self.segments = [dict(item) for item in segments]
        self.speaker_names = dict(names)
        self._mark_dirty()
        self._refresh_table()
        self._refresh_speakers()
        self._update_undo_buttons()

    def _commit_editor(self) -> None:
        # Un texte en cours de saisie est validé (perte de focus) avant d'annuler.
        if self.table.state() == QAbstractItemView.State.EditingState:
            self.table.setFocus()

    def _update_undo_buttons(self) -> None:
        self.undo_button.setEnabled(bool(self._undo))
        self.redo_button.setEnabled(bool(self._redo))

    # --------------------------------------------------------------- Actions
    def assign_speaker(self, rows: Sequence[int], speaker_id: str) -> None:
        indexes = [index for index in (self._segment_index(row) for row in rows) if index is not None]
        changed = [index for index in indexes if self.segments[index].get("speaker_id") != speaker_id]
        if not changed:
            return
        self._push_undo()
        for index in changed:
            self.segments[index]["speaker_id"] = speaker_id
            self.segments[index]["speaker_confidence"] = 1.0
            self.segments[index]["manually_edited"] = True
        self._mark_dirty()
        self._update_rows(changed, keep_rows=rows)
        self._refresh_speakers()

    def rename_speaker(self, speaker_id: str, name: str) -> None:
        name = name.strip()
        if not name or self.speaker_names.get(speaker_id) == name:
            return
        self._push_undo()
        self.speaker_names[speaker_id] = name
        self._mark_dirty()
        self._update_rows([index for index, item in enumerate(self.segments) if item.get("speaker_id") == speaker_id])
        self._refresh_speakers()

    def merge_speakers(self, source_id: str, target_id: str) -> int:
        if source_id == target_id:
            return 0
        changed = [index for index, item in enumerate(self.segments) if item.get("speaker_id") == source_id]
        if changed:
            self._push_undo()
            for index in changed:
                self.segments[index]["speaker_id"] = target_id
                self.segments[index]["manually_edited"] = True
            self._mark_dirty()
            self._update_rows(changed)
        self._refresh_speakers()
        return len(changed)

    def add_speaker(self, name: str) -> str:
        existing = {key for key in self.speaker_names}
        number = 1
        while f"SPK{number:02d}" in existing:
            number += 1
        speaker_id = f"SPK{number:02d}"
        self._push_undo()
        self.speaker_names[speaker_id] = name.strip() or f"Intervenant {number}"
        self._refresh_speakers()
        return speaker_id

    def merge_rows(self, rows: Sequence[int]) -> None:
        indexes = sorted({index for index in (self._segment_index(row) for row in rows) if index is not None})
        if len(indexes) < 2 or indexes != list(range(indexes[0], indexes[-1] + 1)):
            QMessageBox.information(self, "Fusion", "Sélectionnez au moins deux passages consécutifs.")
            return
        self._push_undo()
        first = dict(self.segments[indexes[0]])
        self.segments[indexes[0]] = first
        for index in indexes[1:]:
            other = self.segments[index]
            first["text"] = (str(first.get("text", "")).rstrip() + " " + str(other.get("text", "")).lstrip()).strip()
            first["end"] = max(float(first["end"]), float(other["end"]))
            first["words"] = list(first.get("words") or ()) + list(other.get("words") or ())
            first["flags"] = sorted(set(first.get("flags") or ()) | set(other.get("flags") or ()))
        first["manually_edited"] = True
        for index in reversed(indexes[1:]):
            del self.segments[index]
        self._mark_dirty()
        self._refresh_table(keep_rows=[indexes[0]])

    def split_row(self, row: int, at_word: int) -> None:
        index = self._segment_index(row)
        if index is None:
            return
        item = self.segments[index]
        words = list(item.get("words") or ())
        tokens = str(item.get("text", "")).split()
        if len(words) != len(tokens) or not 0 < at_word < len(words):
            if not 0 < at_word < len(tokens):
                return
            ratio = at_word / len(tokens)
            middle = float(item["start"]) + (float(item["end"]) - float(item["start"])) * ratio
            left_text, right_text = " ".join(tokens[:at_word]), " ".join(tokens[at_word:])
            left_words: list[Any] = []
            right_words: list[Any] = []
        else:
            middle = float(words[at_word]["start"])
            left_words, right_words = words[:at_word], words[at_word:]
            left_text = "".join(str(w.get("text", w.get("word", ""))) for w in left_words).strip()
            right_text = "".join(str(w.get("text", w.get("word", ""))) for w in right_words).strip()
        self._push_undo()
        item = dict(item)
        self.segments[index] = item
        right = copy.deepcopy(item)
        item.update({"text": left_text, "end": middle, "words": left_words, "manually_edited": True})
        right.update({"text": right_text, "start": middle, "words": right_words, "manually_edited": True})
        self.segments.insert(index + 1, right)
        self._mark_dirty()
        self._refresh_table(keep_rows=[index, index + 1])

    def next_review(self) -> None:
        start = (self.table.currentRow() + 1) if self.table.currentRow() >= 0 else 0
        for offset in range(self.table.rowCount()):
            row = (start + offset) % max(1, self.table.rowCount())
            index = self._segment_index(row)
            if index is not None and review_reasons(self.segments[index]):
                self.table.selectRow(row)
                self.table.scrollToItem(self.table.item(row, COLUMN_TEXT), QAbstractItemView.ScrollHint.PositionAtCenter)
                self.play_row(row)
                return
        QMessageBox.information(self, "Relecture", "Aucun passage à vérifier.")

    def play_row(self, row: int | None = None) -> None:
        if self._player is None:
            return
        row = self.table.currentRow() if row is None else row
        index = self._segment_index(row)
        if index is None:
            return
        item = self.segments[index]
        self._play_until = float(item["end"]) + 0.15
        self._player.setPosition(int(max(0.0, float(item["start"]) - 0.25) * 1000))
        self._player.play()

    def toggle_play(self) -> None:
        if self._player is None:
            return
        from PySide6.QtMultimedia import QMediaPlayer

        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        else:
            self._play_until = None
            if self.table.currentRow() >= 0 and self._player.position() == 0:
                index = self._segment_index(self.table.currentRow())
                if index is not None:
                    self._player.setPosition(int(float(self.segments[index]["start"]) * 1000))
            self._player.play()

    def seek_relative(self, seconds: float) -> None:
        if self._player is not None:
            self._player.setPosition(max(0, self._player.position() + int(seconds * 1000)))

    # ------------------------------------------------------------- Interface
    def review_count(self) -> int:
        return sum(1 for item in self.segments if review_reasons(item))

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # En-tête
        header = QFrame()
        header.setObjectName("pageHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(32, 16, 32, 16)
        header_layout.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        back = QPushButton("←  Historique")
        back.setObjectName("linkButton")
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        back.clicked.connect(self.backRequested)
        self.title_label = QLabel("Relecture")
        self.title_label.setObjectName("pageTitle")
        self.summary_label = QLabel("Ouvrez une transcription depuis l'historique ou à la fin d'un traitement.")
        self.summary_label.setObjectName("pageSubtitle")
        self.summary_label.setWordWrap(True)
        texts.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
        texts.addWidget(self.title_label)
        texts.addWidget(self.summary_label)
        header_layout.addLayout(texts, 1)
        self.undo_button = QPushButton("Annuler")
        self.undo_button.setIcon(icons.icon("undo", COLORS["text"]))
        self.undo_button.setToolTip("Annuler la dernière correction (Ctrl+Z)")
        self.undo_button.clicked.connect(self.undo)
        self.redo_button = QPushButton("Rétablir")
        self.redo_button.setIcon(icons.icon("redo", COLORS["text"]))
        self.redo_button.setToolTip("Rétablir la correction annulée (Ctrl+Y)")
        self.redo_button.clicked.connect(self.redo)
        for button in (self.undo_button, self.redo_button):
            button.setEnabled(False)
            header_layout.addWidget(button, 0, Qt.AlignmentFlag.AlignBottom)
        self.save_button = QPushButton("Enregistrer les corrections")
        self.save_button.setObjectName("primaryButton")
        self.save_button.setIcon(icons.icon("save", COLORS["on_accent"]))
        self.save_button.setShortcut(QKeySequence.StandardKey.Save)
        self.save_button.setToolTip("Enregistrer et exporter les corrections (Ctrl+S)")
        self.save_button.clicked.connect(self._save)
        header_layout.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(header)

        # Lecteur
        player = QFrame()
        player.setObjectName("playerBar")
        player_layout = QVBoxLayout(player)
        player_layout.setContentsMargins(32, 14, 32, 12)
        player_layout.setSpacing(10)
        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.play_button = QPushButton()
        self.play_button.setObjectName("playButton")
        self.play_button.setIcon(icons.icon("play", COLORS["on_accent"], 18))
        self.play_button.setAccessibleName("Lecture ou pause")
        self.play_button.setToolTip("Lecture / pause (Ctrl+Espace)")
        self.play_button.clicked.connect(self.toggle_play)
        back5 = QPushButton("−5 s")
        back5.setToolTip("Reculer de 5 secondes (Ctrl+←)")
        back5.clicked.connect(lambda: self.seek_relative(-5))
        forward5 = QPushButton("+5 s")
        forward5.setToolTip("Avancer de 5 secondes (Ctrl+→)")
        forward5.clicked.connect(lambda: self.seek_relative(5))
        self.play_segment_button = QPushButton("Écouter")
        self.play_segment_button.setToolTip("Écouter le passage sélectionné (Ctrl+Entrée)")
        self.play_segment_button.clicked.connect(lambda: self.play_row())
        self.position_label = QLabel("00:00 / 00:00")
        self.position_label.setObjectName("mono")
        self.speed_combo = QComboBox()
        self.speed_combo.setAccessibleName("Vitesse de lecture")
        for value in (0.75, 1.0, 1.25, 1.5, 1.75):
            self.speed_combo.addItem(f"Vitesse × {value:g}".replace(".", ","), value)
        self.speed_combo.setCurrentIndex(1)
        self.speed_combo.currentIndexChanged.connect(self._apply_speed)
        self.follow_check = QCheckBox("Suivre la lecture")
        self.follow_check.setChecked(True)
        self.review_button = QPushButton("À vérifier suivant")
        self.review_button.setObjectName("warningButton")
        self.review_button.setIcon(icons.icon("warning", COLORS["warning"], 16))
        self.review_button.setToolTip("Passage à vérifier suivant (F3)")
        self.review_button.clicked.connect(self.next_review)
        for widget in (self.play_button, back5, forward5, self.play_segment_button, self.position_label, self.speed_combo, self.follow_check):
            controls.addWidget(widget)
        controls.addStretch(1)
        controls.addWidget(self.review_button)
        player_layout.addLayout(controls)
        self.timeline = SpeakerTimeline()
        self.timeline.seekRequested.connect(self._seek_to)
        player_layout.addWidget(self.timeline)
        layout.addWidget(player)

        # Corps
        body = QHBoxLayout()
        body.setContentsMargins(32, 20, 32, 20)
        body.setSpacing(24)
        table_card = Card()
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)
        toolbar = QFrame()
        toolbar.setObjectName("tableToolbar")
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(16, 12, 16, 12)
        toolbar_layout.setSpacing(12)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Rechercher dans le texte")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.addAction(icons.icon("search", COLORS["muted"]), QLineEdit.ActionPosition.LeadingPosition)
        self.search_edit.textChanged.connect(lambda _t: self._refresh_table())
        self.filter_combo = QComboBox()
        self.filter_combo.setAccessibleName("Filtre des passages")
        self.filter_combo.setMinimumWidth(220)
        self.filter_combo.currentIndexChanged.connect(lambda _i: self._refresh_table())
        self.search_edit.setToolTip("Double-clic sur un texte pour le corriger · clic droit : couper, fusionner, attribuer")
        toolbar_layout.addWidget(self.search_edit, 1)
        toolbar_layout.addWidget(self.filter_combo)
        table_layout.addWidget(toolbar)
        self.side_toggle = QPushButton("Voix")
        self.side_toggle.setCheckable(True)
        self.side_toggle.setChecked(True)
        self.side_toggle.setToolTip("Afficher ou masquer le panneau des intervenants")
        self.side_toggle.toggled.connect(self._toggle_side)
        toolbar_layout.addWidget(self.side_toggle)
        self._mono = QFont("Cascadia Mono")
        self._mono.setStyleHint(QFont.StyleHint.Monospace)
        self._mono.setPointSizeF(9.5)
        self._bold = QFont()
        self._bold.setBold(True)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["HEURE", "INTERVENANT", "TEXTE", "À VÉRIFIER"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setWordWrap(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setAccessibleName("Passages de la transcription")
        header_view = self.table.horizontalHeader()
        header_view.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header_view.setSectionResizeMode(COLUMN_TIME, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(COLUMN_SPEAKER, QHeaderView.ResizeMode.Interactive)
        header_view.setSectionResizeMode(COLUMN_TEXT, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(COLUMN_STATE, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(COLUMN_TIME, 84)
        self.table.setColumnWidth(COLUMN_SPEAKER, 180)
        self.table.setColumnWidth(COLUMN_STATE, 170)
        self.table.setItemDelegateForColumn(COLUMN_SPEAKER, _SpeakerDelegate(self))
        self.table.itemChanged.connect(self._item_changed)
        self.table.cellClicked.connect(self._cell_clicked)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        table_layout.addWidget(self.table, 1)
        body.addWidget(table_card, 1)

        side = QWidget()
        side.setFixedWidth(300)
        self.side_panel = side
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(12)
        title = QLabel("Intervenants")
        title.setObjectName("sectionTitle")
        side_layout.addWidget(title)
        self.speakers_box = QVBoxLayout()
        self.speakers_box.setSpacing(10)
        side_layout.addLayout(self.speakers_box)
        grid = QGridLayout()
        grid.setSpacing(8)
        assign = QPushButton("Attribuer la sélection")
        assign.setToolTip("Attribue les passages sélectionnés à la voix choisie ci-dessus")
        assign.clicked.connect(self._assign_selection_to_selected_speaker)
        rename = QPushButton("Renommer…")
        rename.clicked.connect(self._rename_selected_speaker)
        merge = QPushButton("Fusionner…")
        merge.setToolTip("Toutes les répliques de cette voix sont attribuées à une autre voix")
        merge.clicked.connect(self._merge_selected_speaker)
        add = QPushButton("Nouvelle voix…")
        add.clicked.connect(self._add_speaker_dialog)
        self.enroll_button = QPushButton("Mémoriser…")
        self.enroll_button.setToolTip("Enregistre l'empreinte vocale pour reconnaître cette personne automatiquement")
        self.enroll_button.clicked.connect(self._enroll_selected_speaker)
        grid.addWidget(assign, 0, 0, 1, 2)
        grid.addWidget(rename, 1, 0)
        grid.addWidget(merge, 1, 1)
        grid.addWidget(add, 2, 0)
        grid.addWidget(self.enroll_button, 2, 1)
        self.rediarize_button = QPushButton("Relancer la séparation des voix…")
        self.rediarize_button.setToolTip(
            "Refait uniquement la séparation des voix, sans retranscrire l'audio "
            "(utile si le nombre de voix est faux ou si la séparation a échoué)"
        )
        self.rediarize_button.clicked.connect(self._rediarize_dialog)
        self.rediarize_button.setEnabled(False)
        grid.addWidget(self.rediarize_button, 3, 0, 1, 2)
        side_layout.addLayout(grid)
        shortcuts = Card()
        shortcuts_layout = QVBoxLayout(shortcuts)
        shortcuts_layout.setContentsMargins(14, 12, 14, 12)
        shortcuts_layout.setSpacing(6)
        shortcuts_title = QLabel("Raccourcis")
        shortcuts_title.setObjectName("strong")
        shortcuts_layout.addWidget(shortcuts_title)
        for keys, text in (
            ("Ctrl+Espace", "Lecture / pause"),
            ("Ctrl+Entrée", "Écouter le passage"),
            ("F3", "À vérifier suivant"),
            ("F2", "Corriger le texte"),
            ("Ctrl+Z / Ctrl+Y", "Annuler / rétablir"),
            ("Ctrl+S", "Enregistrer"),
        ):
            row = QHBoxLayout()
            name = QLabel(text)
            name.setObjectName("small")
            key = QLabel(keys)
            key.setObjectName("mono")
            row.addWidget(name, 1)
            row.addWidget(key)
            shortcuts_layout.addLayout(row)
        side_layout.addWidget(shortcuts)
        side_layout.addStretch(1)
        body.addWidget(side)
        layout.addLayout(body, 1)

        footer = QFrame()
        footer.setObjectName("footerBar")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(32, 10, 32, 10)
        self.dirty_dot = QLabel()
        self.dirty_dot.setPixmap(icons.dot("#F59E0B", 8))
        self.dirty_label = QLabel("")
        self.dirty_label.setObjectName("muted")
        local = QLabel("Traitement local · aucun envoi réseau")
        local.setObjectName("small")
        footer_layout.addWidget(self.dirty_dot)
        footer_layout.addWidget(self.dirty_label, 1)
        footer_layout.addWidget(local)
        layout.addWidget(footer)

        for sequence, callback in (
            ("Ctrl+Space", self.toggle_play),
            ("Ctrl+Return", lambda: self.play_row()),
            ("F3", self.next_review),
            ("Ctrl+Left", lambda: self.seek_relative(-5)),
            ("Ctrl+Right", lambda: self.seek_relative(5)),
            ("Ctrl+Z", self.undo),
            ("Ctrl+Y", self.redo),
            ("Ctrl+Shift+Z", self.redo),
        ):
            action = QAction(self)
            action.setShortcut(QKeySequence(sequence))
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            action.triggered.connect(callback)
            self.addAction(action)
        self._selected_speaker_id: str | None = None
        self._update_save_state()

    # ---------------------------------------------------------------- Lecteur
    def _init_player(self) -> None:
        if self._player is not None or self._player_failed:
            return
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        except ImportError:
            self._player_failed = True
            return
        self._player = QMediaPlayer(self)
        self._audio_output = QAudioOutput(self)
        self._player.setAudioOutput(self._audio_output)
        self._player.positionChanged.connect(self._position_changed)
        self._player.playbackStateChanged.connect(self._playback_state_changed)

    def _set_media(self) -> None:
        available = bool(self.source and self.source.is_file())
        if available:
            self._init_player()
        enabled = available and self._player is not None
        for widget in (self.play_button, self.play_segment_button):
            widget.setEnabled(enabled)
            if not enabled:
                widget.setToolTip("Fichier source introuvable : lecture impossible")
        if self._player is not None:
            self._player.stop()
            self._player.setSource(QUrl.fromLocalFile(str(self.source)) if available else QUrl())

    def _apply_speed(self) -> None:
        if self._player is not None:
            self._player.setPlaybackRate(float(self.speed_combo.currentData()))

    def _seek_to(self, seconds: float) -> None:
        if self._player is not None:
            self._play_until = None
            self._player.setPosition(int(seconds * 1000))
        self.timeline.set_position(seconds)

    def _playback_state_changed(self, _state: Any) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        playing = self._player is not None and self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setIcon(icons.icon("pause" if playing else "play", COLORS["on_accent"], 18))

    def _duration(self) -> float:
        return max(
            [self._media_duration] + [float(item.get("end", 0.0)) for item in self.segments]
        )

    def _position_changed(self, position: int) -> None:
        seconds = position / 1000
        self.position_label.setText(f"{clock(seconds)} / {clock(self._duration())}")
        self.timeline.set_position(seconds)
        if self._play_until is not None and seconds >= self._play_until:
            self._player.pause()
            self._play_until = None
            return
        if self.follow_check.isChecked() and self._play_until is None:
            for row in range(self.table.rowCount()):
                index = self._segment_index(row)
                if index is None:
                    continue
                item = self.segments[index]
                if float(item["start"]) <= seconds < float(item["end"]) + 0.3:
                    if self.table.currentRow() != row:
                        with QSignalBlocker(self.table):
                            self.table.selectRow(row)
                        self.table.scrollToItem(self.table.item(row, COLUMN_TEXT))
                    break

    # ----------------------------------------------------------- Rendu table
    def _speaker_order(self) -> list[str]:
        seen = sorted(self.speaker_names)
        for item in self.segments:
            speaker = item.get("speaker_id")
            if speaker and speaker not in seen:
                seen.append(speaker)
        return seen

    def _color_map(self) -> dict[str, QColor]:
        return {speaker: QColor(speaker_color(position)) for position, speaker in enumerate(self._speaker_order())}

    def _color(self, speaker_id: str | None) -> QColor:
        # Couleurs mises en cache par rendu : _speaker_order parcourt tous les passages.
        if not speaker_id:
            return QColor(COLORS["muted"])
        color = self._colors.get(speaker_id)
        if color is None:
            self._colors = self._color_map()
            color = self._colors.get(speaker_id, QColor(speaker_color(0)))
        return color

    def _visible_indexes(self) -> list[int]:
        mode = self.filter_combo.currentData() or "all"
        query = self.search_edit.text().strip().casefold()
        indexes: list[int] = []
        for index, item in enumerate(self.segments):
            if mode == "review" and not review_reasons(item):
                continue
            if isinstance(mode, str) and mode.startswith("speaker:") and item.get("speaker_id") != mode[8:]:
                continue
            if query and query not in str(item.get("text", "")).casefold():
                continue
            indexes.append(index)
        return indexes

    def _refresh_table(self, keep_rows: Sequence[int] | None = None) -> None:
        """Reconstruit tout le tableau (chargement, filtre, recherche, annulation)."""

        self._loading = True
        current = self.table.currentRow()
        self._colors = self._color_map()
        with QSignalBlocker(self.table):
            visible = self._visible_indexes()
            self._row_of = {index: row for row, index in enumerate(visible)}
            self.table.setRowCount(len(visible))
            for row, index in enumerate(visible):
                self._fill_row(row, index)
        self._loading = False
        QTimer.singleShot(0, self._resize_rows)
        target = keep_rows[0] if keep_rows else current
        if 0 <= target < self.table.rowCount():
            self.table.selectRow(target)
        self._after_change()

    def _update_rows(self, indexes: Sequence[int], keep_rows: Sequence[int] | None = None) -> None:
        """Met à jour seulement les lignes touchées (rapide sur les longues réunions).

        Si un filtre ou une recherche est actif, la visibilité des lignes peut
        changer : on reconstruit alors le tableau.
        """

        mode = self.filter_combo.currentData() or "all"
        if mode != "all" or self.search_edit.text().strip():
            self._refresh_table(keep_rows=keep_rows)
            return
        self._loading = True
        self._colors = self._color_map()
        touched = []
        with QSignalBlocker(self.table):
            for index in indexes:
                row = self._row_of.get(index)
                if row is not None:
                    self._fill_row(row, index)
                    touched.append(row)
        self._loading = False
        for row in touched[:200]:
            self._resize_row(row)
        if len(touched) > 200:
            QTimer.singleShot(0, self._resize_rows)
        self._after_change()

    def _after_change(self) -> None:
        self._refresh_filter_choices()
        count = self.review_count()
        self.review_button.setText(f"À vérifier suivant · {count}")
        self.review_button.setEnabled(count > 0)
        self._refresh_timeline()
        self.reviewCountChanged.emit(count)

    def _fill_row(self, row: int, index: int) -> None:
        item = self.segments[index]
        time_item = QTableWidgetItem(clock(float(item.get("start", 0.0))))
        time_item.setFlags(time_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        time_item.setData(Qt.ItemDataRole.UserRole, index)
        time_item.setFont(self._mono)
        time_item.setForeground(QBrush(QColor(COLORS["accent_text"])))
        time_item.setToolTip("Cliquer pour écouter ce passage")
        time_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        speaker_id = item.get("speaker_id")
        speaker_name = self.speaker_names.get(str(speaker_id), "—") if speaker_id else "Sans voix"
        speaker_item = QTableWidgetItem(f"●  {speaker_name}")
        speaker_item.setData(Qt.ItemDataRole.UserRole, speaker_id)
        speaker_item.setForeground(QBrush(self._color(speaker_id)))
        speaker_item.setToolTip("Cliquer pour changer l'intervenant")
        speaker_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        speaker_item.setFont(self._bold)
        text_item = QTableWidgetItem(str(item.get("text", "")))
        text_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        reasons = review_reasons(item)
        state_text = ("⚠ " + " · ".join(reasons)) if reasons else ("✎ corrigé" if item.get("manually_edited") else "")
        state_item = QTableWidgetItem(state_text)
        state_item.setFlags(state_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        state_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        if reasons:
            tint = QBrush(QColor(COLORS["warning_soft"]))
            for cell in (time_item, speaker_item, text_item, state_item):
                cell.setBackground(tint)
            state_item.setForeground(QBrush(QColor(COLORS["warning"])))
            state_item.setFont(self._bold)
        else:
            state_item.setForeground(QBrush(QColor(COLORS["muted"])))
        self.table.setItem(row, COLUMN_TIME, time_item)
        self.table.setItem(row, COLUMN_SPEAKER, speaker_item)
        self.table.setItem(row, COLUMN_TEXT, text_item)
        self.table.setItem(row, COLUMN_STATE, state_item)

    def _resize_row(self, row: int) -> None:
        self.table.resizeRowToContents(row)
        self.table.setRowHeight(row, max(44, self.table.rowHeight(row) + 12))

    def _resize_rows(self) -> None:
        self.table.resizeRowsToContents()
        for row in range(self.table.rowCount()):
            self.table.setRowHeight(row, max(44, self.table.rowHeight(row) + 12))

    def _refresh_timeline(self) -> None:
        self._colors = self._color_map()
        segments = [
            (float(item["start"]), float(item["end"]), self._color(item.get("speaker_id")).name())
            for item in self.segments
            if item.get("speaker_id")
        ]
        markers = [float(item["start"]) for item in self.segments if review_reasons(item)]
        self.timeline.set_data(self._duration(), segments, markers)
        self.position_label.setText(f"{clock(self.timeline.position)} / {clock(self._duration())}")

    def _refresh_filter_choices(self) -> None:
        current = self.filter_combo.currentData()
        with QSignalBlocker(self.filter_combo):
            self.filter_combo.clear()
            self.filter_combo.addItem(f"Tous les passages ({len(self.segments)})", "all")
            self.filter_combo.addItem(f"À vérifier ({self.review_count()})", "review")
            for speaker_id, name in self.speaker_choices():
                self.filter_combo.addItem(QIcon(icons.dot(self._color(speaker_id).name(), 10)), name, f"speaker:{speaker_id}")
            position = self.filter_combo.findData(current)
            self.filter_combo.setCurrentIndex(max(0, position))

    def _refresh_speakers(self) -> None:
        while self.speakers_box.count():
            child = self.speakers_box.takeAt(0).widget()
            if child is not None:
                child.deleteLater()
        totals: dict[str, float] = {}
        counts: dict[str, int] = {}
        for item in self.segments:
            speaker = item.get("speaker_id")
            if speaker:
                totals[speaker] = totals.get(speaker, 0.0) + float(item["end"]) - float(item["start"])
                counts[speaker] = counts.get(speaker, 0) + 1
        overall = sum(totals.values()) or 1.0
        order = self._speaker_order()
        self._colors = self._color_map()
        if self._selected_speaker_id not in order:
            self._selected_speaker_id = order[0] if order else None
        for speaker_id in order:
            card = QFrame()
            card.setObjectName("speakerCard")
            card.setProperty("selected", "true" if speaker_id == self._selected_speaker_id else "false")
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setAccessibleName(f"Intervenant {self.speaker_names.get(speaker_id, speaker_id)}")
            inner = QVBoxLayout(card)
            inner.setContentsMargins(12, 10, 12, 10)
            inner.setSpacing(6)
            top = QHBoxLayout()
            dot_label = QLabel()
            dot_label.setPixmap(icons.dot(self._color(speaker_id).name(), 12))
            name = QLabel(self.speaker_names.get(speaker_id, speaker_id))
            name.setObjectName("strong")
            top.addWidget(dot_label)
            top.addWidget(name, 1)
            if (self.speaker_info.get(speaker_id) or {}).get("profile"):
                top.addWidget(Pill("Reconnue", "done"))
            inner.addLayout(top)
            share = round(100 * totals.get(speaker_id, 0.0) / overall)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(share)
            bar.setTextVisible(False)
            bar.setStyleSheet(
                f"QProgressBar {{ max-height: 6px; min-height: 6px; border-radius: 3px; background: {COLORS['track']}; }}"
                f"QProgressBar::chunk {{ border-radius: 3px; background: {self._color(speaker_id).name()}; }}"
            )
            inner.addWidget(bar)
            detail = QLabel(
                f"{clock(totals.get(speaker_id, 0.0))} · {share} % · {counts.get(speaker_id, 0)} passages"
                if counts.get(speaker_id)
                else "Aucune réplique"
            )
            detail.setObjectName("small")
            inner.addWidget(detail)
            card.mousePressEvent = lambda _event, value=speaker_id: self._select_speaker(value)  # type: ignore[method-assign]
            self.speakers_box.addWidget(card)
        self._refresh_filter_choices()

    def _select_speaker(self, speaker_id: str) -> None:
        self._selected_speaker_id = speaker_id
        for position in range(self.speakers_box.count()):
            widget = self.speakers_box.itemAt(position).widget()
            if widget is not None:
                selected = widget.accessibleName() == f"Intervenant {self.speaker_names.get(speaker_id, speaker_id)}"
                widget.setProperty("selected", "true" if selected else "false")
                repolish(widget)

    def _update_summary(self, metadata: Mapping[str, Any]) -> None:
        parts = []
        if metadata.get("duration"):
            parts.append(clock(float(metadata["duration"])))
        if metadata.get("engine"):
            parts.append(f"{metadata.get('engine')} · {str(metadata.get('device', '')).upper()}".strip(" ·"))
        diarization = metadata.get("diarization") or {}
        if diarization:
            parts.append(f"{diarization.get('backend')} · {diarization.get('speakers')} voix")
        if metadata.get("loop_windows"):
            parts.append(f"{metadata['loop_windows']} boucle(s) corrigée(s)")
        if metadata.get("total_seconds"):
            parts.append(f"traité en {clock(float(metadata['total_seconds']))}")
        for warning in metadata.get("warnings") or ():
            parts.append(f"⚠ {warning}")
        self.summary_label.setText("  ·  ".join(parts) or " ")

    # ------------------------------------------------------------ Événements
    def _segment_index(self, row: int) -> int | None:
        item = self.table.item(row, COLUMN_TIME) if row >= 0 else None
        value = item.data(Qt.ItemDataRole.UserRole) if item else None
        return int(value) if value is not None else None

    def _item_changed(self, cell: QTableWidgetItem) -> None:
        if self._loading or cell.column() != COLUMN_TEXT:
            return
        index = self._segment_index(cell.row())
        if index is None:
            return
        text = cell.text().strip()
        if text != str(self.segments[index].get("text", "")):
            self._push_undo()
            self.segments[index]["text"] = text
            self.segments[index]["manually_edited"] = True
            self.segments[index]["words"] = []
            self._mark_dirty()

    def _cell_clicked(self, row: int, column: int) -> None:
        if column == COLUMN_SPEAKER:
            self.table.editItem(self.table.item(row, column))
        elif column == COLUMN_TIME:
            self.play_row(row)

    def _selected_rows(self) -> list[int]:
        return sorted({index.row() for index in self.table.selectionModel().selectedRows()})

    def _selected_speaker(self) -> str | None:
        return self._selected_speaker_id

    def _context_menu(self, position) -> None:  # noqa: ANN001
        rows = self._selected_rows()
        if not rows:
            return
        menu = QMenu(self)
        listen = menu.addAction("Écouter le passage")
        listen.triggered.connect(lambda: self.play_row(rows[0]))
        assign = menu.addMenu("Attribuer à")
        for speaker_id, name in self.speaker_choices():
            action = assign.addAction(QIcon(icons.dot(self._color(speaker_id).name(), 10)), name)
            action.triggered.connect(lambda _c=False, s=speaker_id: self.assign_speaker(rows, s))
        new_voice = assign.addAction("Nouvelle voix…")
        new_voice.triggered.connect(lambda: self._assign_new_speaker(rows))
        menu.addSeparator()
        if len(rows) > 1:
            merge = menu.addAction("Fusionner ces passages")
            merge.triggered.connect(lambda: self.merge_rows(rows))
        else:
            split = menu.addAction("Couper ce passage…")
            split.triggered.connect(lambda: self._split_dialog(rows[0]))
        menu.exec(self.table.viewport().mapToGlobal(position))

    def _assign_new_speaker(self, rows: Sequence[int]) -> None:
        name, ok = QInputDialog.getText(self, "Nouvelle voix", "Nom de l'intervenant :")
        if ok and name.strip():
            speaker_id = self.add_speaker(name)
            self.assign_speaker(rows, speaker_id)

    def _split_dialog(self, row: int) -> None:
        index = self._segment_index(row)
        if index is None:
            return
        tokens = str(self.segments[index].get("text", "")).split()
        if len(tokens) < 2:
            return
        choices = [
            f"{position} — …{' '.join(tokens[max(0, position - 3):position])} | {' '.join(tokens[position:position + 3])}…"
            for position in range(1, len(tokens))
        ]
        choice, ok = QInputDialog.getItem(self, "Couper le passage", "Couper avant le mot :", choices, 0, False)
        if ok and choice:
            self.split_row(row, int(choice.split(" — ", 1)[0]))

    def _rename_selected_speaker(self) -> None:
        speaker_id = self._selected_speaker()
        if not speaker_id:
            return
        name, ok = QInputDialog.getText(self, "Renommer", "Nom de l'intervenant :", text=self.speaker_names.get(speaker_id, ""))
        if ok:
            self.rename_speaker(speaker_id, name)

    def _merge_selected_speaker(self) -> None:
        speaker_id = self._selected_speaker()
        if not speaker_id:
            return
        targets = [(key, name) for key, name in self.speaker_choices() if key != speaker_id]
        if not targets:
            return
        labels = [name for _key, name in targets]
        choice, ok = QInputDialog.getItem(
            self, "Fusionner", f"Attribuer toutes les répliques de « {self.speaker_names.get(speaker_id)} » à :", labels, 0, False
        )
        if ok and choice:
            self.merge_speakers(speaker_id, targets[labels.index(choice)][0])

    def _add_speaker_dialog(self) -> None:
        name, ok = QInputDialog.getText(self, "Nouvelle voix", "Nom de l'intervenant :")
        if ok and name.strip():
            self.add_speaker(name)

    def _assign_selection_to_selected_speaker(self) -> None:
        speaker_id = self._selected_speaker()
        rows = self._selected_rows()
        if speaker_id and rows:
            self.assign_speaker(rows, speaker_id)

    def _enroll_selected_speaker(self) -> None:
        speaker_id = self._selected_speaker()
        if not speaker_id:
            return
        if not (self.speaker_info.get(speaker_id) or {}).get("embedding"):
            QMessageBox.information(
                self,
                "Mémoriser une voix",
                "Aucune empreinte n'est disponible pour cette voix (voix ajoutée à la main ou ancienne transcription).",
            )
            return
        name, ok = QInputDialog.getText(
            self, "Mémoriser cette voix", "Nom de la personne (reconnue automatiquement ensuite) :",
            text=self.speaker_names.get(speaker_id, ""),
        )
        if ok and name.strip():
            self.rename_speaker(speaker_id, name)
            self.enrollRequested.emit(self.job_id, speaker_id, name.strip())

    # ----------------------------------------------- Séparation des voix
    def set_rediarize_state(self, available: bool, reason: str = "") -> None:
        self.rediarize_button.setEnabled(available)
        if not available and reason:
            self.rediarize_button.setToolTip(reason)

    def _rediarize_dialog(self) -> None:
        if not self.job_id:
            return
        choices = ["Détection automatique"] + [f"{count} voix" for count in range(1, 9)]
        current = len(self._speaker_order())
        default = current if 1 <= current <= 8 else 0
        choice, ok = QInputDialog.getItem(
            self,
            "Relancer la séparation des voix",
            "La transcription est conservée ; seules les voix sont recalculées.\nNombre de personnes :",
            choices,
            default,
            False,
        )
        if not ok:
            return
        if self._dirty or any(item.get("manually_edited") for item in self.segments):
            answer = QMessageBox.question(
                self,
                "Corrections en cours",
                "Les attributions de voix seront recalculées. Les corrections déjà enregistrées restent "
                "disponibles dans les exports « __corrige ». Continuer ?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        count = None if choice == choices[0] else int(choice.split()[0])
        self.rediarizeRequested.emit(self.job_id, count)

    # ------------------------------------------------------ Largeur réduite
    def _toggle_side(self, visible: bool) -> None:
        self._side_forced = visible
        self.side_panel.setVisible(visible)

    def resizeEvent(self, event) -> None:  # noqa: ANN001, N802 - API Qt
        super().resizeEvent(event)
        if self._side_forced is None:
            wide = self.width() >= COMPACT_WIDTH
            self.side_panel.setVisible(wide)
            with QSignalBlocker(self.side_toggle):
                self.side_toggle.setChecked(wide)

    def _mark_dirty(self) -> None:
        self._dirty = True
        self._update_save_state()

    def _update_save_state(self) -> None:
        self.dirty_label.setText(
            "Corrections non enregistrées · l'original reste intact, export en « __corrige »"
            if self._dirty
            else ("Aucune modification" if self.job_id else "Aucune transcription ouverte")
        )
        self.dirty_dot.setVisible(self._dirty)
        self.save_button.setEnabled(bool(self.job_id))

    def mark_saved(self) -> None:
        self._dirty = False
        self._update_save_state()

    def _save(self) -> None:
        if self.job_id:
            self.saveRequested.emit(self.job_id, self.current_segments(), dict(self.speaker_names))


__all__ = ["ReviewEditor", "clock", "review_reasons"]
