"""Régressions d'interface : polices valides et lisibilité, même si Windows est en mode sombre."""

import pytest
from PySide6.QtCore import qInstallMessageHandler
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTextEdit,
    QWidget,
)

from transcript_v13.presentation import MainWindow
from transcript_v13.presentation.theme import THEMES, apply_theme, contrast_ratio


def _windows_dark_palette() -> QPalette:
    """Palette telle que Windows la fournit en mode sombre."""

    palette = QPalette()
    for role, value in (
        (QPalette.ColorRole.Window, "#202020"),
        (QPalette.ColorRole.Base, "#191919"),
        (QPalette.ColorRole.Button, "#2B2B2B"),
        (QPalette.ColorRole.WindowText, "#FFFFFF"),
        (QPalette.ColorRole.Text, "#FFFFFF"),
        (QPalette.ColorRole.ButtonText, "#FFFFFF"),
        (QPalette.ColorRole.Highlight, "#0078D4"),
    ):
        palette.setColor(role, QColor(value))
    return palette


def _result():
    return {
        "source": "",
        "metadata": {"engine": "openai-whisper", "device": "cuda", "duration": 30},
        "speakers": {"SPK01": {"name": "Hélène", "embedding": [0.1]}, "SPK02": {"name": "Intervenant 2"}},
        "final_segments": [
            {"start": 0, "end": 5, "text": "Bonjour à tous.", "speaker_id": "SPK01", "confidence": 0.9, "flags": []},
            {"start": 6, "end": 7, "text": "Oui.", "speaker_id": "SPK02", "confidence": 0.4, "flags": []},
        ],
    }


@pytest.mark.parametrize("theme", ["clair", "sombre"])
def test_every_text_widget_is_readable_with_windows_dark_mode(theme):
    app = QApplication.instance() or QApplication([])
    original_palette, original_sheet, original_style = app.palette(), app.styleSheet(), app.style().name()
    app.setPalette(_windows_dark_palette())
    apply_theme(app, theme)
    tokens = THEMES[theme]
    window = MainWindow(demo=True)
    try:
        window.show()
        window.show_result("job", _result(), title="test.wav")
        window.show_pyannote_status(False, "modèle non téléchargé")
        app.processEvents()
        for page in window.PAGE_NAMES:
            window.set_page(page)
            app.processEvents()
        failures = []
        for widget in window.findChildren(QWidget):
            widget.ensurePolished()
            palette = widget.palette()
            if isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QAbstractItemView)):
                pairs = [(palette.color(QPalette.ColorRole.Text), palette.color(QPalette.ColorRole.Base))]
            elif isinstance(widget, (QPushButton, QCheckBox)):
                pairs = [(palette.color(QPalette.ColorRole.ButtonText), palette.color(QPalette.ColorRole.Button))]
            elif isinstance(widget, QLabel) and widget.text() and widget.isVisibleTo(window):
                # Libellés transparents : lisibles sur le fond de page et sur les cartes.
                background = widget.parentWidget()
                in_sidebar = False
                while background is not None:
                    if background.objectName() == "sidebar":
                        in_sidebar = True
                        break
                    background = background.parentWidget()
                if in_sidebar:
                    surfaces = ["#0F172A", "#1E293B"]
                elif widget.objectName() in {"pill", "navBadge"} or widget.parentWidget().objectName() == "banner":
                    continue
                else:
                    surfaces = [tokens["bg"], tokens["surface"]]
                color = palette.color(QPalette.ColorRole.WindowText).name()
                pairs = [(QColor(color), QColor(surface)) for surface in surfaces]
            else:
                continue
            expanded = []
            for foreground, background in pairs:
                if background.alpha() == 0:
                    # Fond transparent : c'est la surface parente qui compte.
                    expanded.extend((foreground, QColor(surface)) for surface in (tokens["bg"], tokens["surface"]))
                else:
                    expanded.append((foreground, background))
            for foreground, background in expanded:
                if foreground.alpha() == 0 or not widget.isEnabled():
                    continue
                ratio = contrast_ratio(foreground.name(), background.name())
                if ratio < 4.5:
                    failures.append((type(widget).__name__, widget.objectName(), getattr(widget, "text", lambda: "")(), foreground.name(), background.name(), round(ratio, 2)))
        assert not failures, failures[:15]
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()
        app.setStyleSheet(original_sheet)
        app.setPalette(original_palette)
        app.setStyle(original_style)


def test_fonts_remain_valid_during_navigation_and_microphone_states():
    app = QApplication.instance() or QApplication([])
    messages = []
    previous = qInstallMessageHandler(lambda _kind, _context, text: messages.append(text))
    apply_theme(app, "clair")
    window = None
    try:
        window = MainWindow(demo=True)
        window.show()
        app.processEvents()
        assert window.queue_table.rowCount() == 3
        for page in window.PAGE_NAMES:
            window.set_page(page)
            app.processEvents()
        window.reset_live_transcript(language="fr")
        window.append_live_segment("Texte de contrôle.", 0, 3)
        for state in ("recording", "finalizing", "idle", "error"):
            window.set_microphone_state(state, "Contrôle")
            app.processEvents()
        for widget in [window, *window.findChildren(QWidget)]:
            widget.ensurePolished()
            assert widget.font().pointSizeF() > 0, (type(widget).__name__, widget.objectName())
        assert not [message for message in messages if "QFont::setPointSize" in message]
        settings = window.current_settings()
        assert settings["profile"] == "prudent" and settings["theme"] == "clair"
        assert isinstance(window.queue_table, QTableWidget)
    finally:
        if window is not None:
            window.set_state("ready")
            window.close()
            window.deleteLater()
            app.processEvents()
        qInstallMessageHandler(previous)
        app.setStyleSheet("")
