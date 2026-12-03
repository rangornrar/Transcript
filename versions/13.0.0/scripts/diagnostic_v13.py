"""Diagnostic de l'installation V13 : GPU, moteurs, modèles, FFmpeg.

Usage : .venv\\Scripts\\python.exe scripts\\diagnostic_v13.py
"""

from __future__ import annotations

from importlib import metadata
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def line(ok: bool | None, label: str, detail: str = "") -> None:
    mark = "OK " if ok else ("-- " if ok is None else "KO ")
    print(f"  [{mark}] {label}" + (f" : {detail}" if detail else ""))


def version(package: str) -> str | None:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def main() -> int:
    print("Transcript V13 — diagnostic\n")
    print(f"  Python {sys.version.split()[0]} · {sys.executable}")
    from transcript_v13.bundle import activate_bundled_tools, bundled_pyannote_dir

    bundled_ffmpeg = activate_bundled_tools()
    ffmpeg = shutil.which("ffmpeg")
    line(bool(ffmpeg), "FFmpeg", (ffmpeg or "absent du PATH") + (" (livré avec l'application)" if bundled_ffmpeg else ""))
    bundled_model = bundled_pyannote_dir()
    line(None if bundled_model is None else True, "pyannote livré", str(bundled_model) if bundled_model else "non (jeton Hugging Face au premier lancement)")

    try:
        import torch

        cuda = torch.cuda.is_available()
        detail = f"torch {torch.__version__}"
        if cuda:
            props = torch.cuda.get_device_properties(0)
            detail += f" · {props.name} · {props.total_memory / 2**30:.1f} Go"
        line(cuda, "PyTorch CUDA (OpenAI Whisper, pyannote)", detail)
    except Exception as exc:  # noqa: BLE001
        line(False, "PyTorch", str(exc))

    from transcript_v13.infrastructure.asr import detect_cuda_runtime

    status = detect_cuda_runtime()
    line(
        status.available,
        "CTranslate2 CUDA (Faster-Whisper)",
        f"ctranslate2 {version('ctranslate2')} · {status.detail}"
        + (f" · manquantes : {', '.join(status.missing_libraries)}" if status.missing_libraries else ""),
    )
    for package in ("openai-whisper", "faster-whisper", "pyannote.audio", "resemblyzer", "PySide6"):
        found = version(package)
        line(found is not None if package != "resemblyzer" else (True if found else None), package, found or "non installé")

    from transcript_v13.application.controller import ApplicationController
    from transcript_v13.paths import resolve_paths

    controller = ApplicationController(resolve_paths())
    ready, reason = controller.pyannote_status()
    line(ready, "Modèle pyannote community-1", str(controller.config.pyannote_dir(controller.paths)) if ready else reason)
    openai_models = sorted(item.model_id for item in controller.models if item.backend == "openai-whisper")
    faster_models = sorted(item.model_id for item in controller.models if item.backend == "faster-whisper")
    line(bool(openai_models), "Modèles OpenAI Whisper en cache", ", ".join(openai_models) or "aucun")
    line(bool(faster_models) or None, "Modèles Faster-Whisper en cache", ", ".join(faster_models) or "aucun")
    print(f"\n  Réglages : {controller.paths.settings}")
    print(f"  Données   : {controller.paths.data_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
