"""Préférences V13 avec écriture atomique et valeurs strictes."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path

from .paths import AppPaths


@dataclass(frozen=True, slots=True)
class AppConfig:
    schema_version: int = 2
    language: str = "fr"
    # OpenAI Whisper reste le moteur par défaut : c'est celui que l'utilisateur
    # juge le meilleur. scripts/compare_engines.py permet de le vérifier.
    engine: str = "openai-whisper"
    model: str = "large-v3"
    device: str = "auto"
    compute_type: str = "auto"
    models_dir: str = ""
    default_exports: tuple[str, ...] = ("txt",)
    output_next_to_source: bool = True
    diarization: bool = True
    speaker_count: int | None = None
    word_timestamps: bool = True
    second_pass: bool = True
    profile: str = "prudent"
    enhancement: str = "prudent"
    diarization_backend: str = "pyannote"
    min_speakers: int | None = None
    max_speakers: int | None = None
    vocabulary: tuple[str, ...] = ()
    participants: tuple[str, ...] = ()
    context: str = ""
    theme: str = "clair"

    def __post_init__(self) -> None:
        object.__setattr__(self, "default_exports", tuple(self.default_exports))
        object.__setattr__(self, "vocabulary", tuple(v for v in self.vocabulary if str(v).strip()))
        object.__setattr__(self, "participants", tuple(v for v in self.participants if str(v).strip()))
        if self.profile not in {"prudent", "equilibre", "rapide"}:
            raise ValueError("Profil inconnu")
        if self.enhancement not in {"off", "prudent", "voix-difficile"}:
            raise ValueError("Amélioration audio inconnue")
        if self.theme not in {"clair", "sombre"}:
            raise ValueError("Thème inconnu")
        if self.diarization_backend not in {"pyannote", "classique"}:
            raise ValueError("Moteur de diarisation inconnu")
        for bound in (self.min_speakers, self.max_speakers):
            if bound is not None and not 1 <= bound <= 10:
                raise ValueError("Les bornes de voix doivent être comprises entre 1 et 10")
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

    def pyannote_dir(self, paths: AppPaths) -> Path:
        user_dir = self.effective_models_dir(paths) / "pyannote" / "speaker-diarization-community-1"
        if (user_dir / "config.yaml").is_file():
            return user_dir
        # Distribution commerciale : modèle livré avec l'application, sans jeton Hugging Face.
        from .bundle import bundled_pyannote_dir

        return bundled_pyannote_dir() or user_dir


class ConfigStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> AppConfig:
        if not self.path.exists():
            return AppConfig()
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        payload["default_exports"] = tuple(payload.get("default_exports", ("txt",)))
        for key in ("vocabulary", "participants"):
            payload[key] = tuple(payload.get(key) or ())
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
