"""Regression: native Qt controls must be able to reuse a positive point size."""

from PySide6.QtCore import qInstallMessageHandler
from PySide6.QtWidgets import QApplication, QWidget

from transcript_v12.presentation import MainWindow


def test_fonts_remain_valid_during_navigation_and_microphone_states():
    app = QApplication.instance() or QApplication([])
    messages = []
    previous = qInstallMessageHandler(lambda _kind, _context, text: messages.append(text))
    window = None
    try:
        window = MainWindow(demo=True)
        window.show()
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
    finally:
        if window is not None:
            window.set_state("ready")
            window.close()
            window.deleteLater()
            app.processEvents()
        qInstallMessageHandler(previous)
