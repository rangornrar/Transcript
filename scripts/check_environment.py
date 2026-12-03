"""Vérification lisible de l'environnement Windows/Linux/macOS."""

from importlib.util import find_spec
import shutil
import sys


def main() -> int:
    print(f"Python {sys.version.split()[0]} — {sys.platform}")
    checks = {
        "Tkinter": find_spec("tkinter") is not None,
        "Whisper local (optionnel)": find_spec("whisper") is not None,
        "Faster-Whisper (recommandé)": find_spec("faster_whisper") is not None,
        "FFmpeg (optionnel)": shutil.which("ffmpeg") is not None,
    }
    for label, present in checks.items():
        print(f"{'OK' if present else 'ABSENT':7} {label}")
    try:
        import torch

        if torch.cuda.is_available():
            print(f"OK      CUDA PyTorch {torch.version.cuda} — {torch.cuda.get_device_name(0)}")
        else:
            print("ABSENT  CUDA PyTorch — traitement CPU")
    except ImportError:
        print("ABSENT  PyTorch")
    try:
        import ctranslate2

        print(f"OK      CTranslate2 — {ctranslate2.get_cuda_device_count()} GPU CUDA détecté(s)")
    except ImportError:
        print("ABSENT  CTranslate2")
    print("Les composants optionnels absents sont signalés sans empêcher le démarrage de l'outil.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
