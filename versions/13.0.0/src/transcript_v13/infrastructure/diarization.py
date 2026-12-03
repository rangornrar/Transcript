"""Diarisation locale : pyannote community-1 (principal) et méthode V9.5 (repli).

Les deux moteurs produisent la même chose : des tours de parole exclusifs
(une seule voix à la fois, ce qui simplifie l'alignement avec le texte) et une
empreinte moyenne par voix, utilisée pour reconnaître les profils enregistrés.
L'attribution des mots est faite ensuite par ``speaker_alignment``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
import json
import math
import os
import time
import warnings

from .speaker_alignment import SpeakerTurn


ProgressCallback = Callable[[float], None]
CancelCheck = Callable[[], bool]

PYANNOTE_REPOSITORY = "pyannote/speaker-diarization-community-1"
SAMPLE_RATE = 16_000


class DiarizationUnavailable(RuntimeError):
    """Le moteur de diarisation demandé ne peut pas être utilisé."""


class DiarizationCancelled(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class DiarizationRequest:
    num_speakers: int | None = None
    min_speakers: int | None = None
    max_speakers: int | None = None

    def pyannote_kwargs(self) -> dict[str, int]:
        if self.num_speakers:
            return {"num_speakers": int(self.num_speakers)}
        kwargs: dict[str, int] = {}
        if self.min_speakers:
            kwargs["min_speakers"] = int(self.min_speakers)
        if self.max_speakers:
            kwargs["max_speakers"] = int(self.max_speakers)
        return kwargs


@dataclass(frozen=True, slots=True)
class DiarizationOutput:
    turns: tuple[SpeakerTurn, ...]
    backend: str
    device: str
    embeddings: Mapping[str, tuple[float, ...]] = field(default_factory=dict)
    overlap_seconds: float = 0.0
    seconds: float = 0.0

    @property
    def speakers(self) -> tuple[str, ...]:
        return tuple(sorted({turn.speaker for turn in self.turns}))


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right))
    norm = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / norm if norm > 1e-12 else 0.0


def _torch_device(requested: str) -> str:
    if requested == "cpu":
        return "cpu"
    try:
        import torch
    except ImportError:
        return "cpu"
    if torch.cuda.is_available():
        return "cuda"
    if requested == "cuda":
        raise DiarizationUnavailable("CUDA demandé pour la diarisation mais indisponible")
    return "cpu"


def is_out_of_memory(error: BaseException) -> bool:
    text = str(error).casefold()
    return "out of memory" in text or "cuda error: out of memory" in text or "cublas_status_alloc_failed" in text


def cuda_free_gib() -> float | None:
    try:
        import torch
    except ImportError:
        return None
    if not torch.cuda.is_available():
        return None
    free, _total = torch.cuda.mem_get_info()
    return free / 2**30


def release_cuda() -> None:
    import gc

    gc.collect()
    try:
        import torch
    except ImportError:
        return
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


# ---------------------------------------------------------------------------
# pyannote
# ---------------------------------------------------------------------------


def pyannote_model_ready(model_dir: Path) -> bool:
    return (Path(model_dir) / "config.yaml").is_file()


def download_pyannote_model(model_dir: Path, token: str) -> Path:
    """Téléchargement explicite, une seule fois ; ensuite tout est hors ligne."""

    if not token.strip():
        raise DiarizationUnavailable("Un jeton Hugging Face est nécessaire pour le premier téléchargement")
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise DiarizationUnavailable("huggingface-hub n'est pas installé") from exc
    os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
    model_dir = Path(model_dir)
    model_dir.parent.mkdir(parents=True, exist_ok=True)
    snapshot_download(repo_id=PYANNOTE_REPOSITORY, local_dir=str(model_dir), token=token.strip())
    if not pyannote_model_ready(model_dir):
        raise DiarizationUnavailable(
            "Téléchargement incomplet : acceptez d'abord les conditions du modèle sur "
            "https://huggingface.co/pyannote/speaker-diarization-community-1"
        )
    return model_dir


class PyannoteDiarizer:
    name = "pyannote"

    def __init__(self, model_dir: Path, *, device: str = "auto") -> None:
        self.model_dir = Path(model_dir)
        self.requested_device = device
        self._pipeline: Any = None
        self.device = "cpu"

    def available(self) -> tuple[bool, str]:
        # Vérification sans import : charger pyannote (et ses DLL torchcodec)
        # dans l'interface peut afficher une erreur Windows bloquante.
        import importlib.util

        try:
            found = importlib.util.find_spec("pyannote") is not None and importlib.util.find_spec("pyannote.audio") is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            return False, "pyannote.audio n'est pas installé"
        if not pyannote_model_ready(self.model_dir):
            return False, "modèle pyannote community-1 non téléchargé"
        return True, "prêt"

    def _load(self) -> Any:
        if self._pipeline is None:
            ok, reason = self.available()
            if not ok:
                raise DiarizationUnavailable(reason)
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            # Application locale : aucune métrique d'usage envoyée à pyannote.
            os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
            import torch
            from pyannote.audio import Pipeline

            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                pipeline = Pipeline.from_pretrained(str(self.model_dir))
            self.device = _torch_device(self.requested_device)
            pipeline.to(torch.device(self.device))
            self._pipeline = pipeline
        return self._pipeline

    def unload(self) -> None:
        self._pipeline = None
        release_cuda()

    def run(
        self,
        waveform: Any,
        request: DiarizationRequest,
        *,
        progress: ProgressCallback = lambda _value: None,
        cancelled: CancelCheck = lambda: False,
    ) -> DiarizationOutput:
        import numpy as np
        import torch

        started = time.monotonic()
        pipeline = self._load()
        tensor = torch.from_numpy(np.ascontiguousarray(waveform, dtype=np.float32))[None, :]
        steps = {"segmentation": 0.0, "speaker_counting": 0.35, "embeddings": 0.4, "discrete_diarization": 0.95}

        def hook(step_name: str, _artifact: Any, file: Any = None, total: int | None = None, completed: int | None = None) -> None:
            if cancelled():
                raise DiarizationCancelled("diarisation annulée")
            base = steps.get(step_name, 0.0)
            width = 0.55 if step_name == "embeddings" else 0.35 if step_name == "segmentation" else 0.05
            fraction = (completed / total) if total and completed is not None else 1.0
            progress(min(0.99, base + width * fraction))

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            output = pipeline(
                {"waveform": tensor, "sample_rate": SAMPLE_RATE},
                hook=hook,
                **request.pyannote_kwargs(),
            )
        regular = getattr(output, "speaker_diarization", output)
        exclusive = getattr(output, "exclusive_speaker_diarization", None) or regular
        turns = tuple(
            SpeakerTurn(float(segment.start), float(segment.end), str(label))
            for segment, _track, label in exclusive.itertracks(yield_label=True)
        )
        embeddings: dict[str, tuple[float, ...]] = {}
        raw_embeddings = getattr(output, "speaker_embeddings", None)
        if raw_embeddings is not None:
            for label, vector in zip(regular.labels(), raw_embeddings):
                values = [float(value) for value in np.asarray(vector).ravel()]
                if values and all(math.isfinite(value) for value in values):
                    embeddings[str(label)] = tuple(values)
        overlap = 0.0
        try:
            overlap = float(regular.get_overlap().duration())
        except Exception:
            overlap = 0.0
        progress(1.0)
        return DiarizationOutput(
            turns, self.name, self.device, embeddings, overlap, time.monotonic() - started
        )


# ---------------------------------------------------------------------------
# Méthode V9.5 (Resemblyzer + clustering agglomératif + silhouette)
# ---------------------------------------------------------------------------


class ClassicDiarizer:
    """Reprise fidèle de l'algorithme V9.5, jugé le meilleur avant la V13."""

    name = "classique"
    device = "cpu"

    def available(self) -> tuple[bool, str]:
        try:
            import resemblyzer  # noqa: F401
            import sklearn  # noqa: F401
        except ImportError as exc:
            return False, f"dépendance absente : {exc}"
        return True, "prêt"

    def unload(self) -> None:
        return None

    def run(
        self,
        waveform: Any,
        request: DiarizationRequest,
        *,
        progress: ProgressCallback = lambda _value: None,
        cancelled: CancelCheck = lambda: False,
    ) -> DiarizationOutput:
        import numpy as np

        ok, reason = self.available()
        if not ok:
            raise DiarizationUnavailable(reason)
        from resemblyzer import VoiceEncoder
        from resemblyzer.audio import normalize_volume

        started = time.monotonic()
        wav = np.asarray(waveform, dtype=np.float32)
        try:
            wav = normalize_volume(wav, -30, increase_only=True)
        except Exception:
            pass
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            encoder = VoiceEncoder("cpu", verbose=False)
        progress(0.1)
        partials: list[Any] = []
        slices: list[tuple[float, float]] = []
        block = 300 * SAMPLE_RATE
        overlap = 2 * SAMPLE_RATE
        cursor = 0
        while cursor < wav.size:
            if cancelled():
                raise DiarizationCancelled("diarisation annulée")
            stop = min(wav.size, cursor + block + overlap)
            piece = wav[cursor:stop]
            if piece.size >= SAMPLE_RATE:
                _, embeds, wav_slices = encoder.embed_utterance(
                    piece, return_partials=True, rate=2.0, min_coverage=0.6
                )
                for embed, item in zip(embeds, wav_slices):
                    start = (cursor + item.start) / SAMPLE_RATE
                    end = (cursor + item.stop) / SAMPLE_RATE
                    if slices and start < slices[-1][0] + 0.25:
                        continue
                    partials.append(embed)
                    slices.append((start, end))
            cursor += block
            progress(0.1 + 0.6 * min(1.0, cursor / max(1, wav.size)))
        if not partials:
            return DiarizationOutput((), self.name, self.device)
        matrix = np.asarray(partials)
        labels = _smooth_labels(_cluster_v95(matrix, request))
        progress(0.9)
        turns: list[SpeakerTurn] = []
        for (start, end), label in zip(slices, labels):
            middle = (start + end) / 2
            core_start, core_end = middle - 0.25, middle + 0.25
            speaker = f"C{int(label)}"
            if turns and turns[-1].speaker == speaker and core_start - turns[-1].end < 0.3:
                turns[-1] = SpeakerTurn(turns[-1].start, core_end, speaker)
            else:
                turns.append(SpeakerTurn(max(0.0, core_start), core_end, speaker))
        embeddings = {
            f"C{int(label)}": tuple(float(v) for v in matrix[labels == label].mean(axis=0))
            for label in sorted(set(labels.tolist()))
        }
        progress(1.0)
        return DiarizationOutput(
            tuple(turns), self.name, self.device, embeddings, 0.0, time.monotonic() - started
        )


def _cluster_v95(matrix: Any, request: DiarizationRequest) -> Any:
    import numpy as np
    from sklearn.cluster import AgglomerativeClustering
    from sklearn.metrics import silhouette_score

    count = len(matrix)
    if count <= 1:
        return np.zeros(count, dtype=int)
    if request.num_speakers:
        clusters = max(1, min(int(request.num_speakers), count))
        if clusters == 1:
            return np.zeros(count, dtype=int)
        return AgglomerativeClustering(n_clusters=clusters, metric="cosine", linkage="average").fit_predict(matrix)
    if count < 4:
        return np.zeros(count, dtype=int)
    # Silhouette sur un échantillon pour rester rapide sur 2 h d'audio.
    rng = np.random.default_rng(0)
    sample = rng.choice(count, size=min(count, 4000), replace=False)
    low = max(2, request.min_speakers or 2)
    high = min(request.max_speakers or 6, count - 1)
    best_score, best = -1.0, np.zeros(count, dtype=int)
    for clusters in range(low, max(low, high) + 1):
        labels = AgglomerativeClustering(n_clusters=clusters, metric="cosine", linkage="average").fit_predict(matrix)
        if len(set(labels.tolist())) < 2:
            continue
        try:
            score = float(silhouette_score(matrix[sample], labels[sample], metric="cosine"))
        except Exception:
            continue
        if score > best_score:
            best_score, best = score, labels
    if best_score < 0.16 and not request.min_speakers:
        return np.zeros(count, dtype=int)
    return best


def _smooth_labels(labels: Any) -> Any:
    import numpy as np

    values = np.asarray(labels, dtype=int).copy()
    for _ in range(2):
        smoothed = values.copy()
        for index in range(1, len(values) - 1):
            if values[index - 1] == values[index + 1] != values[index]:
                smoothed[index] = values[index - 1]
        values = smoothed
    return values


# ---------------------------------------------------------------------------
# Profils de voix persistants
# ---------------------------------------------------------------------------


PROFILE_THRESHOLDS = {"pyannote": (0.55, 0.08), "classique": (0.80, 0.04)}


class SpeakerProfileStore:
    """Empreintes nommées, par moteur (les vecteurs ne sont pas comparables)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, dict[str, Any]]:
        if not self.path.is_file():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def save(self, profiles: Mapping[str, Mapping[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(profiles, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(self.path)

    def enroll(self, name: str, backend: str, embedding: Sequence[float]) -> None:
        """Ajoute ou moyenne l'empreinte d'une personne pour un moteur donné."""

        name = name.strip()
        if not name or not embedding:
            raise ValueError("nom et empreinte obligatoires")
        profiles = self.load()
        entry = profiles.setdefault(name, {})
        current = entry.get(backend)
        vector = _normalized(embedding)
        if current and len(current.get("embedding", ())) == len(vector):
            count = int(current.get("count", 1))
            merged = [(a * count + b) / (count + 1) for a, b in zip(current["embedding"], vector)]
            entry[backend] = {"embedding": _normalized(merged), "count": count + 1}
        else:
            entry[backend] = {"embedding": vector, "count": 1}
        self.save(profiles)

    def remove(self, name: str) -> None:
        profiles = self.load()
        if profiles.pop(name, None) is not None:
            self.save(profiles)

    def match(self, embeddings: Mapping[str, Sequence[float]], backend: str) -> dict[str, str]:
        """Associe chaque voix détectée à au plus un profil, sans doublon."""

        threshold, margin = PROFILE_THRESHOLDS.get(backend, (0.6, 0.08))
        profiles = {
            name: entry[backend]["embedding"]
            for name, entry in self.load().items()
            if isinstance(entry, dict) and backend in entry
        }
        if not profiles or not embeddings:
            return {}
        candidates: list[tuple[float, str, str]] = []
        for label, vector in embeddings.items():
            scores = sorted(
                ((cosine(vector, reference), name) for name, reference in profiles.items()),
                reverse=True,
            )
            best_score, best_name = scores[0]
            runner_up = scores[1][0] if len(scores) > 1 else -1.0
            if best_score >= threshold and best_score - runner_up >= margin:
                candidates.append((best_score, label, best_name))
        mapping: dict[str, str] = {}
        used: set[str] = set()
        for _score, label, name in sorted(candidates, reverse=True):
            if label not in mapping and name not in used:
                mapping[label] = name
                used.add(name)
        return mapping


def _normalized(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(float(v) * float(v) for v in vector))
    return [float(v) / norm for v in vector] if norm > 1e-12 else [float(v) for v in vector]


def create_diarizer(backend: str, *, model_dir: Path, device: str = "auto") -> Any:
    if backend == "classique":
        return ClassicDiarizer()
    return PyannoteDiarizer(model_dir, device=device)


__all__ = [
    "ClassicDiarizer",
    "DiarizationCancelled",
    "DiarizationOutput",
    "DiarizationRequest",
    "DiarizationUnavailable",
    "PYANNOTE_REPOSITORY",
    "PyannoteDiarizer",
    "SpeakerProfileStore",
    "cosine",
    "create_diarizer",
    "download_pyannote_model",
    "is_out_of_memory",
    "pyannote_model_ready",
    "release_cuda",
]
