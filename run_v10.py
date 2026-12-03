from pathlib import Path
import sys

# Permet le lancement direct depuis l'explorateur Windows, même sans
# installation editable du paquet.
PROJECT_ROOT = Path(__file__).resolve().parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from transcription_app.ui.app import main

if __name__ == "__main__":
    main()
