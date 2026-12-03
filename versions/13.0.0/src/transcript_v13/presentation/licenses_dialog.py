"""Fenêtre « Licences et mentions » : attributions exigées par les composants tiers."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from ..bundle import licenses_dir, notices_path

FALLBACK_NOTICES = """\
# Mentions et licences des composants tiers

Le fichier THIRD_PARTY_NOTICES.md est introuvable dans cette installation.

Principaux composants : OpenAI Whisper et Faster-Whisper (MIT), pyannote.audio (MIT),
modèle pyannote speaker-diarization-community-1 (CC-BY-4.0, Hervé Bredin et l'équipe
pyannote), PySide6 / Qt (LGPL v3), FFmpeg (LGPL v2.1+), PyTorch (BSD).
"""


def load_notices(path: Path | None = None) -> str:
    source = path if path is not None else notices_path()
    if source is None or not source.is_file():
        return FALLBACK_NOTICES
    return source.read_text(encoding="utf-8")


class LicensesDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, *, notices: Path | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Licences et mentions")
        self.resize(820, 620)
        layout = QVBoxLayout(self)
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        self.browser.setMarkdown(load_notices(notices))
        self.browser.setAccessibleName("Mentions et licences des composants tiers")
        layout.addWidget(self.browser, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Fermer")
        folder = licenses_dir()
        if folder is not None:
            open_folder = QPushButton("Ouvrir le dossier des licences")
            open_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))))
            buttons.addButton(open_folder, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


__all__ = ["LicensesDialog", "load_notices"]
