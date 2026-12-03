"""Préférences V12 avec écriture atomique et valeurs strictes."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path

from .paths import AppPaths


@dataclass(frozen=True, slots=True)
class AppConfig:
    schema_version: int = 1
    language: str = "fr"
    engine: str = "faster-whisper"
    model: str = "large-v3-turbo"
    device: str = "auto"
    compute_type: str = "auto"
    models_dir: str = ""
    default_exports: tuple[str, ...] = ("txt",)
    output_next_to_source: bool = True
    diarization: bool = True
    speaker_count: int | None = None
    word_timestamps: bool = True
    second_pass: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "default_exports", tuple(self.default_exports))
        if self.language not in {"fr", "en"}:
            raise ValueError("La langue doit être 'fr' ou 'en'; la détection automatique est désactivée")
        if self.device not in {"auto", "cpu", "cuda"}:
            raise ValueError("Le périphérique doit être auto, cpu ou cuda")
        if not self.default_exports or "txt" not in self.default_exports:
            raise ValueError("TXT doit rester un export par défaut")
        if self.speaker_count is not None and not 1 <= self.speaker_count <= 10:
            raise ValueError("Le nombre de voix doit être compris entre 1 et 10")
        if self.diarization and not self.word_timestamps:
            raise ValueError("La diarisation exige les horodatages de mots")

    def effective_models_dir(self, paths: AppPaths) -> Path:
        return Path(self.models_dir).expanduser() if self.models_dir else paths.models_dir


class ConfigStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> AppConfig:
        if not self.path.exists():
            return AppConfig()
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        payload["default_exports"] = tuple(payload.get("default_exports", ("txt",)))
        allowed = set(AppConfig.__dataclass_fields__)
        return AppConfig(**{key: value for key, value in payload.items() if key in allowed})

    def save(self, config: AppConfig) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(asdict(config), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(self.path)
