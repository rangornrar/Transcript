"""Ressources livrées avec une distribution empaquetée (FFmpeg, modèle pyannote, licences).

En développement, rien de tout cela n'existe à côté du code : chaque fonction
retourne alors `None` (ou ne fait rien) et le comportement historique est
conservé (FFmpeg pris dans le PATH, modèle pyannote téléchargé avec un jeton).

Organisation attendue d'une distribution (voir docs/EMPAQUETAGE.md) :

    <racine>/ffmpeg/            ffmpeg.exe, ffprobe.exe et DLL (build LGPL « shared »)
    <racine>/models/pyannote/speaker-diarization-community-1/config.yaml …
    <racine>/licenses/          textes de licence des composants tiers
    <racine>/THIRD_PARTY_NOTICES.md
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any, Mapping

PYANNOTE_SUBDIR = Path("models") / "pyannote" / "speaker-diarization-community-1"
NOTICES_NAME = "THIRD_PARTY_NOTICES.md"

_DLL_HANDLES: list[Any] = []


def resource_root(environ: Mapping[str, str] | None = None) -> Path:
    """Dossier des ressources : `_MEIPASS` une fois figé, racine de la V13 sinon."""

    env = os.environ if environ is None else environ
    override = env.get("TRANSCRIPT_RESOURCES")
    if override:
        return Path(override).expanduser().resolve()
    frozen_root = getattr(sys, "_MEIPASS", None)
    if frozen_root:
        return Path(frozen_root)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def bundled_ffmpeg_dir(root: Path | None = None) -> Path | None:
    directory = (root or resource_root()) / "ffmpeg"
    executable = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    return directory if (directory / executable).is_file() else None


def bundled_pyannote_dir(root: Path | None = None) -> Path | None:
    directory = (root or resource_root()) / PYANNOTE_SUBDIR
    return directory if (directory / "config.yaml").is_file() else None


def notices_path(root: Path | None = None) -> Path | None:
    path = (root or resource_root()) / NOTICES_NAME
    return path if path.is_file() else None


def licenses_dir(root: Path | None = None) -> Path | None:
    path = (root or resource_root()) / "licenses"
    return path if path.is_dir() else None


def activate_bundled_tools(root: Path | None = None) -> Path | None:
    """Rend le FFmpeg livré prioritaire, pour ce processus et ses enfants.

    Le PATH sert à `ffmpeg`/`ffprobe` (découpage audio, OpenAI Whisper) et est
    hérité par les processus de travail ; `add_dll_directory` sert à torchcodec
    (importé par pyannote), qui charge les DLL FFmpeg. Idempotent.
    """

    directory = bundled_ffmpeg_dir(root)
    if directory is None:
        return None
    entries = os.environ.get("PATH", "").split(os.pathsep)
    if str(directory) not in entries:
        os.environ["PATH"] = os.pathsep.join([str(directory), *[entry for entry in entries if entry]])
    os.environ.setdefault("TORCHCODEC_FFMPEG_DIR", str(directory))
    add_dll_directory = getattr(os, "add_dll_directory", None)
    if add_dll_directory is not None and not _DLL_HANDLES:
        try:
            _DLL_HANDLES.append(add_dll_directory(str(directory)))
        except OSError:
            pass
    return directory


__all__ = [
    "activate_bundled_tools",
    "bundled_ffmpeg_dir",
    "bundled_pyannote_dir",
    "licenses_dir",
    "notices_path",
    "resource_root",
]
