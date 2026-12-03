from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from transcript_v13.presentation.app import main

if __name__ == "__main__":
    # Indispensable une fois figé (PyInstaller) : les processus de travail
    # sont lancés en mode « spawn » et réexécutent ce point d'entrée.
    import multiprocessing

    multiprocessing.freeze_support()
    raise SystemExit(main())
