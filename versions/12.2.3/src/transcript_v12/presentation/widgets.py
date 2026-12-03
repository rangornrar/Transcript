"""Small reusable PySide6 widgets for the V12 desktop presentation layer."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


def standard_icon(widget: QWidget, pixmap: QStyle.StandardPixmap) -> QIcon:
    """Resolve an icon through the active platform style."""

    return widget.style().standardIcon(pixmap)


class Card(QFrame):
    """White rounded surface matching the cards in the selected mockup."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")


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


class LabeledValue(QWidget):
    """Two-column label/value row used by the current settings inspector."""

    def __init__(self, label: str, value: str = "—", icon: QIcon | None = None) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 5, 0, 5)
        layout.setSpacing(10)
        icon_label = QLabel()
        icon_label.setFixedSize(24, 24)
        if icon is not None:
            icon_label.setPixmap(icon.pixmap(20, 20))
        layout.addWidget(icon_label)
        name = QLabel(label)
        name.setMinimumWidth(112)
        name.setWordWrap(True)
        layout.addWidget(name)
        self.value_label = QLabel(value)
        self.value_label.setWordWrap(True)
        self.value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.value_label, 1)

    def set_value(self, value: object) -> None:
        self.value_label.setText(str(value))


class ProgressCell(QWidget):
    """Compact progress bar plus percentage for queue rows."""

    def __init__(self, progress: int = 0) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.label = QLabel()
        self.label.setMinimumWidth(35)
        layout.addWidget(self.bar, 1)
        layout.addWidget(self.label)
        self.set_progress(progress)

    def set_progress(self, value: int | float) -> None:
        bounded = max(0, min(100, round(float(value))))
        self.bar.setValue(bounded)
        self.label.setText(f"{bounded}%")
        self.setAccessibleName(f"Progression {bounded} pour cent")


class EmptyState(QWidget):
    def __init__(self, title: str, body: str, icon: QIcon | None = None) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_label = QLabel()
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if icon is not None:
            icon_label.setPixmap(icon.pixmap(52, 52))
        title_label = QLabel(title)
        title_label.setObjectName("emptyTitle")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body_label = QLabel(body)
        body_label.setObjectName("emptyBody")
        body_label.setWordWrap(True)
        body_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body_label.setMaximumWidth(460)
        body_label.setMinimumHeight(72)
        layout.addWidget(icon_label)
        layout.addWidget(title_label)
        layout.addWidget(body_label)
