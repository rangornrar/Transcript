"""Composants réutilisables de l'interface V13."""

from __future__ import annotations

from typing import Any, Sequence

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .theme import COLORS, CURRENT


def standard_icon(widget: QWidget, pixmap: QStyle.StandardPixmap) -> QIcon:
    return widget.style().standardIcon(pixmap)


def repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")


def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("divider")
    line.setFixedHeight(1)
    return line


def label(text: str = "", name: str | None = None, *, wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


class Pill(QLabel):
    """Pastille d'état : run, wait, done, error, review."""

    def __init__(self, text: str = "", kind: str = "wait") -> None:
        super().__init__(text)
        self.setObjectName("pill")
        self.setFixedHeight(24)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.set(text, kind)

    def set(self, text: str, kind: str) -> None:
        self.setText(text)
        self.setProperty("kind", kind)
        self.setAccessibleName(text)
        repolish(self)


def status_kind(status: str) -> str:
    value = status.casefold()
    if "erreur" in value or "échec" in value:
        return "error"
    if "vérifier" in value:
        return "review"
    if "termin" in value or "corrig" in value:
        return "done"
    if "attente" in value or "annul" in value or "import" in value:
        return "wait"
    return "run"


class PageHeader(QFrame):
    def __init__(self, title: str, subtitle: str = "") -> None:
        super().__init__()
        self.setObjectName("pageHeader")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(32, 20, 32, 20)
        layout.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title = label(title, "pageTitle")
        self.subtitle = label(subtitle, "pageSubtitle")
        self.subtitle.setVisible(bool(subtitle))
        texts.addWidget(self.title)
        texts.addWidget(self.subtitle)
        layout.addLayout(texts, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(10)
        layout.addLayout(self.actions)

    def set_subtitle(self, text: str) -> None:
        self.subtitle.setText(text)
        self.subtitle.setVisible(bool(text))

    def add_action(self, widget: QWidget) -> QWidget:
        self.actions.addWidget(widget)
        return widget


class NavigationButton(QToolButton):
    def __init__(self, text: str, icon: QIcon, shortcut: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("navButton")
        self.setText(text)
        self.setIcon(icon)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setShortcut(shortcut)
        self.setAccessibleName(text)
        self.setToolTip(f"{text} ({shortcut})")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class LabeledValue(QWidget):
    """Ligne clé / valeur du récapitulatif des réglages."""

    def __init__(self, label_text: str, value: str = "—", icon: QIcon | None = None) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        row = QHBoxLayout()
        row.setContentsMargins(0, 9, 0, 9)
        row.setSpacing(12)
        self.name_label = label(label_text, "muted")
        self.value_label = label(value, "strong", wrap=True)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(self.name_label)
        row.addWidget(self.value_label, 1)
        layout.addLayout(row)
        layout.addWidget(divider())

    def set_value(self, value: object) -> None:
        self.value_label.setText(str(value))


class ProgressCell(QWidget):
    def __init__(self, progress: int = 0) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(10)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.label = label("", "muted")
        self.label.setMinimumWidth(40)
        layout.addWidget(self.bar, 1)
        layout.addWidget(self.label)
        self.set_progress(progress)

    def set_progress(self, value: int | float) -> None:
        bounded = max(0, min(100, round(float(value))))
        self.bar.setValue(bounded)
        self.label.setText(f"{bounded} %")
        self.setAccessibleName(f"Progression {bounded} pour cent")


class EmptyState(QWidget):
    def __init__(self, title: str, body: str, icon: QIcon | None = None) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 28, 24, 28)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if icon is not None:
            icon_label = QLabel()
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_label.setPixmap(icon.pixmap(40, 40))
            layout.addWidget(icon_label)
        title_label = label(title, "emptyTitle")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body_label = label(body, "emptyBody", wrap=True)
        body_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body_label.setMaximumWidth(460)
        layout.addWidget(title_label)
        layout.addWidget(body_label, alignment=Qt.AlignmentFlag.AlignCenter)


class StepIndicator(QWidget):
    """Étapes du traitement : terminées, en cours, à venir."""

    STEPS = ("Décodage", "Repérage de la parole", "Transcription", "Seconde passe", "Séparation des voix", "Exports")

    def __init__(self) -> None:
        super().__init__()
        self.current = -1
        self.finished = False
        self.setMinimumHeight(64)
        self.setAccessibleName("Étapes du traitement")

    def set_current(self, index: int, *, finished: bool = False) -> None:
        self.current = index
        self.finished = finished
        self.setAccessibleDescription(
            "Terminé" if finished else (f"Étape en cours : {self.STEPS[index]}" if 0 <= index < len(self.STEPS) else "")
        )
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - API Qt
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        count = len(self.STEPS)
        width = self.width() / count
        y = 14
        for index in range(count - 1):
            x1 = width * index + width / 2 + 14
            x2 = width * (index + 1) + width / 2 - 14
            done = self.finished or index < self.current
            painter.setPen(QPen(QColor(COLORS["success" if done else "border"]), 2))
            painter.drawLine(int(x1), y, int(x2), y)
        font = painter.font()
        for index, name in enumerate(self.STEPS):
            cx = width * index + width / 2
            done = self.finished or index < self.current
            now = not self.finished and index == self.current
            if done:
                painter.setPen(Qt.PenStyle.NoPen)
                light = CURRENT["name"] == "clair"
                painter.setBrush(QColor("#15803D" if light else "#22C55E"))
                painter.drawEllipse(QRectF(cx - 11, y - 11, 22, 22))
                painter.setPen(QPen(QColor("#FFFFFF" if light else "#0B1220"), 2.4))
                painter.drawLine(int(cx - 5), y, int(cx - 1), y + 4)
                painter.drawLine(int(cx - 1), y + 4, int(cx + 6), y - 4)
            elif now:
                painter.setPen(QPen(QColor(COLORS["accent_soft"]), 4))
                painter.setBrush(QColor(COLORS["accent"]))
                painter.drawEllipse(QRectF(cx - 11, y - 11, 22, 22))
            else:
                painter.setPen(QPen(QColor(COLORS["input_border"]), 2))
                painter.setBrush(QColor(COLORS["surface"]))
                painter.drawEllipse(QRectF(cx - 10, y - 10, 20, 20))
            font.setBold(now)
            font.setPointSizeF(9.25)
            painter.setFont(font)
            painter.setPen(QColor(COLORS["text"] if now else (COLORS["text2"] if done else COLORS["muted"])))
            painter.drawText(
                QRectF(cx - width / 2 + 2, y + 16, width - 4, 34),
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
                name,
            )
        painter.end()


class ChoiceCards(QWidget):
    """Choix exclusif présenté en cartes (titre + explication).

    Expose la même API qu'un QComboBox pour les données : currentData(),
    findData(), setCurrentIndex(), currentIndexChanged.
    """

    currentIndexChanged = Signal(int)

    def __init__(self, choices: Sequence[tuple[str, str, Any]], *, accessible_name: str = "") -> None:
        super().__init__()
        self._values: list[Any] = []
        self._cards: list[QFrame] = []
        self._buttons = QButtonGroup(self)
        self._buttons.setExclusive(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        for index, (title, body, value) in enumerate(choices):
            card = QFrame()
            card.setObjectName("choiceCard")
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            inner = QHBoxLayout(card)
            inner.setContentsMargins(12, 10, 12, 10)
            inner.setSpacing(8)
            radio = QRadioButton()
            radio.setAccessibleName(f"{title}. {body}")
            texts = QVBoxLayout()
            texts.setSpacing(2)
            title_label = label(title, "choiceTitle")
            body_label = label(body, "choiceBody", wrap=True)
            texts.addWidget(title_label)
            if body:
                texts.addWidget(body_label)
            inner.addWidget(radio, alignment=Qt.AlignmentFlag.AlignTop)
            inner.addLayout(texts, 1)
            card.mousePressEvent = lambda _event, button=radio: button.setChecked(True)  # type: ignore[method-assign]
            self._buttons.addButton(radio, index)
            self._values.append(value)
            self._cards.append(card)
            layout.addWidget(card, 1)
        if accessible_name:
            self.setAccessibleName(accessible_name)
        self._buttons.idToggled.connect(self._toggled)
        if self._values:
            self._buttons.button(0).setChecked(True)

    def _toggled(self, index: int, checked: bool) -> None:
        self._cards[index].setProperty("checked", "true" if checked else "false")
        repolish(self._cards[index])
        if checked:
            self.currentIndexChanged.emit(index)

    def currentData(self) -> Any:  # noqa: N802 - même API que QComboBox
        index = self._buttons.checkedId()
        return self._values[index] if 0 <= index < len(self._values) else None

    def currentIndex(self) -> int:  # noqa: N802
        return self._buttons.checkedId()

    def findData(self, value: Any) -> int:  # noqa: N802
        return self._values.index(value) if value in self._values else -1

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        button = self._buttons.button(index)
        if button is not None:
            button.setChecked(True)


class Segmented(QFrame):
    """Contrôle segmenté (ex. Français / English), API de type QComboBox."""

    currentIndexChanged = Signal(int)

    def __init__(self, choices: Sequence[tuple[str, Any]], *, accessible_name: str = "") -> None:
        super().__init__()
        self.setObjectName("segmented")
        self._values = [value for _label, value in choices]
        self._group = QButtonGroup(self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        for index, (text, _value) in enumerate(choices):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            self._group.addButton(button, index)
            layout.addWidget(button)
        self._group.button(0).setChecked(True)
        self._group.idClicked.connect(self.currentIndexChanged)
        self.setAccessibleName(accessible_name)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def currentData(self) -> Any:  # noqa: N802
        return self._values[self._group.checkedId()]

    def findData(self, value: Any) -> int:  # noqa: N802
        return self._values.index(value) if value in self._values else -1

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        button = self._group.button(index)
        if button is not None:
            button.setChecked(True)


class FormRow(QWidget):
    """Ligne de réglage : libellé et aide à gauche, contrôle à droite."""

    def __init__(self, title: str, help_text: str, control: QWidget, *, first: bool = False) -> None:
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        if not first:
            outer.addWidget(divider())
        row = QHBoxLayout()
        row.setContentsMargins(0, 14, 0, 14)
        row.setSpacing(24)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        name = label(title, "fieldLabel", wrap=True)
        texts.addWidget(name)
        if help_text:
            texts.addWidget(label(help_text, "fieldHelp", wrap=True))
        texts.addStretch(1)
        holder = QWidget()
        holder.setFixedWidth(260)
        holder.setLayout(texts)
        row.addWidget(holder, 0, Qt.AlignmentFlag.AlignTop)
        if control.maximumWidth() < 16_000:
            # Contrôle de largeur bornée : aligné à gauche, pas centré.
            wrapper = QWidget()
            wrapper_layout = QHBoxLayout(wrapper)
            wrapper_layout.setContentsMargins(0, 0, 0, 0)
            wrapper_layout.addWidget(control, 1)
            wrapper_layout.addStretch(0)
            wrapper.setMaximumWidth(16_777_215)
            control_holder = wrapper
            row.addWidget(control_holder, 1, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        else:
            row.addWidget(control, 1)
        outer.addLayout(row)
        name.setBuddy(control)


class SpeakerTimeline(QWidget):
    """Frise des tours de parole, repères « à vérifier » et tête de lecture."""

    seekRequested = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self.duration = 0.0
        self.position = 0.0
        self.segments: list[tuple[float, float, str]] = []
        self.markers: list[float] = []
        self.setMinimumHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Frise des intervenants : cliquer pour se placer")
        self.setToolTip("Cliquer pour se placer dans l'enregistrement")

    def set_data(self, duration: float, segments: list[tuple[float, float, str]], markers: list[float]) -> None:
        self.duration = max(0.0, duration)
        self.segments = segments
        self.markers = markers
        self.update()

    def set_position(self, seconds: float) -> None:
        self.position = seconds
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.duration > 0:
            ratio = min(1.0, max(0.0, event.position().x() / max(1, self.width())))
            self.seekRequested.emit(ratio * self.duration)

    def paintEvent(self, _event) -> None:  # noqa: N802
        from .review_editor import clock

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self.width()
        bar = QRectF(0, 6, width, 12)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(COLORS["track"]))
        painter.drawRoundedRect(bar, 6, 6)
        if self.duration > 0:
            painter.save()
            from PySide6.QtGui import QPainterPath

            clip = QPainterPath()
            clip.addRoundedRect(bar, 6, 6)
            painter.setClipPath(clip)
            for start, end, color in self.segments:
                x = start / self.duration * width
                w = max(1.0, (end - start) / self.duration * width)
                painter.setBrush(QColor(color))
                painter.drawRect(QRectF(x, bar.top(), w, bar.height()))
            painter.restore()
            painter.setBrush(QColor("#F59E0B"))
            for marker in self.markers:
                x = marker / self.duration * width
                painter.drawRect(QRectF(x - 1, 1, 2, 22))
            x = self.position / self.duration * width
            painter.setBrush(QColor(COLORS["text"]))
            painter.drawRoundedRect(QRectF(x - 1.5, 0, 3, 24), 1.5, 1.5)
        font = painter.font()
        font.setPointSizeF(8.5)
        painter.setFont(font)
        painter.setPen(QColor(COLORS["muted"]))
        if self.duration > 0:
            for index in range(5):
                ratio = index / 4
                text = clock(self.duration * ratio)
                align = Qt.AlignmentFlag.AlignLeft if index == 0 else (
                    Qt.AlignmentFlag.AlignRight if index == 4 else Qt.AlignmentFlag.AlignHCenter
                )
                rect = QRectF(width * ratio - (0 if index == 0 else 60 if index == 4 else 30), 24, 60, 16)
                painter.drawText(rect, int(align | Qt.AlignmentFlag.AlignVCenter), text)
        painter.end()


__all__ = [
    "Card",
    "ChoiceCards",
    "EmptyState",
    "FormRow",
    "LabeledValue",
    "NavigationButton",
    "PageHeader",
    "Pill",
    "ProgressCell",
    "Segmented",
    "SpeakerTimeline",
    "StepIndicator",
    "divider",
    "label",
    "repolish",
    "standard_icon",
    "status_kind",
]
