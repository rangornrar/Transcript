"""Transcript V13 : transcription audio et vidéo locale avec séparation des voix.

La version a une seule source : le champ ``version`` de ``pyproject.toml``.
Le fichier est lu directement (développement, et distribution figée où le
script de construction le copie à côté de l'exécutable) ; les métadonnées du
paquet installé ne servent qu'en dernier recours, car une installation
« editable » garde la version du jour de l'installation.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys


def _read_version() -> str:
    candidates = [Path(__file__).resolve().parents[2] / "pyproject.toml"]
    frozen_root = getattr(sys, "_MEIPASS", None)
    if frozen_root:
        candidates.insert(0, Path(frozen_root) / "pyproject.toml")
    for candidate in candidates:
        try:
            text = candidate.read_text(encoding="utf-8")
        except OSError:
            continue
        match = re.search(r'^\s*version\s*=\s*"([^"]+)"', text, re.MULTILINE)
        if match:
            return match.group(1)
    try:
        from importlib.metadata import version

        return version("transcript-v13")
    except Exception:  # noqa: BLE001 - paquet non installé
        return "0.0.0+inconnue"


__version__ = _read_version()
