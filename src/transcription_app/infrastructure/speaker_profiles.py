"""Stockage local de profils vocaux d'enrôlement."""

from __future__ import annotations

import json
from pathlib import Path


class SpeakerProfileStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict[str, list[float]]:
        if not self.path.exists():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return {
            str(name): [float(value) for value in vector]
            for name, vector in payload.items()
            if isinstance(vector, list)
        }

    def save(self, profiles: dict[str, list[float]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(profiles, ensure_ascii=False, indent=2), encoding="utf-8"
        )
