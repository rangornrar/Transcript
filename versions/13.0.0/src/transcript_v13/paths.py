"""Résolution centralisée des chemins, indépendante du répertoire courant."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Mapping


@dataclass(frozen=True, slots=True)
class AppPaths:
    data_dir: Path
    config_dir: Path
    models_dir: Path
    logs_dir: Path
    temp_dir: Path

    @property
    def database(self) -> Path:
        return self.data_dir / "projects-v13.db"

    @property
    def speaker_profiles(self) -> Path:
        return self.config_dir / "speaker_profiles.json"

    @property
    def settings(self) -> Path:
        return self.config_dir / "settings-v13.json"

    def ensure_runtime_dirs(self) -> None:
        for path in (
            self.data_dir,
            self.config_dir,
            self.models_dir,
            self.logs_dir,
            self.temp_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


def resolve_paths(
    environ: Mapping[str, str] | None = None,
    *,
    user_home: Path | None = None,
) -> AppPaths:
    """Retourne les chemins V12 sans créer de fichier.

    `TRANSCRIPTPRO_HOME` est volontairement prioritaire afin que les tests et
    un éventuel mode portable n'écrivent jamais dans le code installé.
    """

    env = os.environ if environ is None else environ
    override = env.get("TRANSCRIPTPRO_HOME")
    if override:
        root = Path(override).expanduser().resolve()
        return AppPaths(
            data_dir=root / "data",
            config_dir=root / "config",
            models_dir=root / "models",
            logs_dir=root / "logs",
            temp_dir=root / "tmp",
        )

    home = (user_home or Path.home()).expanduser()
    if os.name == "nt" or env.get("LOCALAPPDATA"):
        local = Path(env.get("LOCALAPPDATA", home / "AppData" / "Local"))
        roaming = Path(env.get("APPDATA", home / "AppData" / "Roaming"))
        local_root = local / "TranscriptPro"
        return AppPaths(
            data_dir=local_root / "data" / "v13",
            config_dir=roaming / "TranscriptPro",
            models_dir=local_root / "models",
            logs_dir=local_root / "logs",
            temp_dir=local_root / "tmp",
        )

    data_root = Path(env.get("XDG_DATA_HOME", home / ".local" / "share")) / "transcript-pro"
    config_root = Path(env.get("XDG_CONFIG_HOME", home / ".config")) / "transcript-pro"
    cache_root = Path(env.get("XDG_CACHE_HOME", home / ".cache")) / "transcript-pro"
    return AppPaths(
        data_dir=data_root / "v13",
        config_dir=config_root,
        models_dir=data_root / "models",
        logs_dir=cache_root / "logs",
        temp_dir=cache_root / "tmp",
    )

