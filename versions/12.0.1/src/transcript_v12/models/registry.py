"""Découverte en lecture seule et téléchargement explicitement confirmé."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
import shutil
import tempfile


class ModelSource(StrEnum):
    SHARED = "shared"
    OPENAI_CACHE = "openai-cache"
    HUGGINGFACE_CACHE = "huggingface-cache"
    DOWNLOADED = "downloaded"


@dataclass(frozen=True, slots=True)
class ModelDescriptor:
    backend: str
    model_id: str
    path: Path
    source: ModelSource
    revision: str | None = None

    @property
    def key(self) -> tuple[str, str, str | None]:
        return self.backend, self.model_id, self.revision


class ModelRegistry:
    def __init__(self) -> None:
        self._models: dict[tuple[str, str, str | None], ModelDescriptor] = {}

    def register(self, descriptor: ModelDescriptor) -> None:
        current = self._models.get(descriptor.key)
        if current is None or _source_priority(descriptor.source) > _source_priority(current.source):
            self._models[descriptor.key] = descriptor

    def all(self) -> tuple[ModelDescriptor, ...]:
        return tuple(
            sorted(
                self._models.values(),
                key=lambda item: (item.backend, item.model_id, item.revision or ""),
            )
        )

    def find(self, backend: str, model_id: str) -> tuple[ModelDescriptor, ...]:
        return tuple(
            item for item in self.all() if item.backend == backend and item.model_id == model_id
        )


class ModelManager:
    def __init__(self, shared_models_dir: Path, registry: ModelRegistry | None = None) -> None:
        self.shared_models_dir = Path(shared_models_dir)
        self.registry = registry or ModelRegistry()

    def discover_existing(self, *, user_home: Path | None = None) -> tuple[ModelDescriptor, ...]:
        """Inventorie les caches connus sans écrire, déplacer ni copier."""

        home = (user_home or Path.home()).expanduser()
        self._discover_openai(home / ".cache" / "whisper", ModelSource.OPENAI_CACHE)
        self._discover_huggingface(
            home / ".cache" / "huggingface" / "hub", ModelSource.HUGGINGFACE_CACHE
        )
        self._discover_shared()
        return self.registry.all()

    def _discover_openai(self, root: Path, source: ModelSource) -> None:
        if not root.is_dir():
            return
        for weight in root.glob("*.pt"):
            self.registry.register(
                ModelDescriptor("openai-whisper", weight.stem, weight, source)
            )

    def _discover_huggingface(self, root: Path, source: ModelSource) -> None:
        if not root.is_dir():
            return
        for repository in root.glob("models--*--*"):
            if not repository.is_dir():
                continue
            model_id = repository.name.removeprefix("models--").replace("--", "/")
            snapshots = repository / "snapshots"
            if not snapshots.is_dir():
                continue
            for snapshot in snapshots.iterdir():
                if snapshot.is_dir():
                    self.registry.register(
                        ModelDescriptor(
                            "faster-whisper",
                            model_id,
                            snapshot,
                            source,
                            revision=snapshot.name,
                        )
                    )

    def _discover_shared(self) -> None:
        if not self.shared_models_dir.is_dir():
            return
        for backend in self.shared_models_dir.iterdir():
            if not backend.is_dir():
                continue
            for model in backend.iterdir():
                if model.is_dir() or model.suffix == ".pt":
                    self.registry.register(
                        ModelDescriptor(backend.name, model.stem, model, ModelSource.SHARED)
                    )

    def download(
        self,
        *,
        backend: str,
        model_id: str,
        downloader: Callable[[str, Path], None],
        confirmed: bool = False,
    ) -> ModelDescriptor:
        """Télécharge via un adaptateur fourni, uniquement après confirmation.

        L'adaptateur reçoit l'identifiant et un répertoire temporaire vide. La
        publication dans le cache partagé n'a lieu qu'après son retour réussi.
        """

        if not confirmed:
            raise PermissionError("Le téléchargement d'un modèle exige une confirmation explicite")
        safe_name = _safe_component(model_id)
        destination = self.shared_models_dir / backend / safe_name
        if destination.exists():
            raise FileExistsError(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="model-download-", dir=destination.parent) as raw:
            staging = Path(raw) / "payload"
            staging.mkdir()
            downloader(model_id, staging)
            if not any(staging.iterdir()):
                raise RuntimeError("Le téléchargement n'a produit aucun fichier")
            shutil.move(str(staging), str(destination))
        descriptor = ModelDescriptor(backend, model_id, destination, ModelSource.DOWNLOADED)
        self.registry.register(descriptor)
        return descriptor


def _safe_component(value: str) -> str:
    cleaned = "".join(character if character.isalnum() or character in "._-" else "_" for character in value)
    if not cleaned or cleaned in {".", ".."}:
        raise ValueError("Identifiant de modèle invalide")
    return cleaned


def _source_priority(source: ModelSource) -> int:
    return {
        ModelSource.OPENAI_CACHE: 1,
        ModelSource.HUGGINGFACE_CACHE: 1,
        ModelSource.SHARED: 2,
        ModelSource.DOWNLOADED: 3,
    }[source]
