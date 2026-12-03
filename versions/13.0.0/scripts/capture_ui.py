"""Démarre l'interface sans moteur ni modèle et enregistre une capture de chaque écran.

Utilisé par la CI (windows-latest) et utilisable à la main :
    .venv\\Scripts\\python.exe scripts\\capture_ui.py captures --theme clair
La fenêtre utilise les données de démonstration intégrées ; rien n'est transcrit.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import tempfile
import os

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("sortie", type=Path)
    parser.add_argument("--theme", choices=("clair", "sombre"), default="clair")
    parser.add_argument("--taille", default="1440x900", help="largeur x hauteur, ex. 1366x768")
    args = parser.parse_args()
    os.environ.setdefault("TRANSCRIPTPRO_HOME", tempfile.mkdtemp(prefix="transcript-ci-"))

    from PySide6.QtWidgets import QApplication

    from transcript_v13.presentation import MainWindow
    from transcript_v13.presentation.theme import apply_theme

    app = QApplication(sys.argv)
    apply_theme(app, args.theme)
    window = MainWindow(demo=True)
    width, height = (int(value) for value in args.taille.lower().split("x"))
    window.resize(width, height)
    window.show()
    window.show_result(
        "demo",
        {
            "metadata": {"engine": "openai-whisper", "device": "cuda", "duration": 120},
            "speakers": {"SPK01": {"name": "Intervenant 1"}, "SPK02": {"name": "Intervenant 2"}},
            "final_segments": [
                {"start": 2, "end": 9, "text": "Bonjour à tous, on commence la réunion.", "speaker_id": "SPK01", "flags": []},
                {"start": 10, "end": 12, "text": "Oui, allons-y.", "speaker_id": "SPK02", "confidence": 0.5, "flags": []},
            ],
        },
        title="démonstration.wav",
    )
    args.sortie.mkdir(parents=True, exist_ok=True)
    written = []
    for page in window.PAGE_NAMES:
        window.set_page(page)
        for _ in range(3):
            app.processEvents()
        target = args.sortie / f"{args.theme}-{width}x{height}-{page}.png"
        if not window.grab().save(str(target)):
            print(f"Capture impossible : {target}", file=sys.stderr)
            return 1
        written.append(target)
    window.set_state("ready")
    window.close()
    for path in written:
        print(f"Capture : {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
