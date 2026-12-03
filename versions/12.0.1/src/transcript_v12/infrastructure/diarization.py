"""Diarisation locale optionnelle et fonctions d'alignement sans dépendance lourde."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from importlib.util import find_spec
import math
from pathlib import Path
from typing import Any

from ..domain.models import Segment


class DiarizationUnavailable(RuntimeError):
    """La diarisation a été demandée mais son environnement est incomplet."""


@dataclass(frozen=True, slots=True)
class SpeakerProfile:
    profile_id: str
    name: str
    embedding: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class ProfileMatch:
    profile: SpeakerProfile
    similarity: float


@dataclass(frozen=True, slots=True)
class SpeakerWindow:
    start: float
    end: float
    speaker_id: str
    confidence: float | None = None
    embedding: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if not math.isfinite(self.start) or not math.isfinite(self.end):
            raise ValueError("Horodatages de fenêtre non finis")
        if self.start < 0 or self.end < self.start:
            raise ValueError("Horodatages de fenêtre invalides")
        if not self.speaker_id:
            raise ValueError("Une fenêtre doit avoir un identifiant de voix")


@dataclass(frozen=True, slots=True)
class DiarizationConfig:
    sample_rate: int = 16_000
    window_seconds: float = 1.5
    hop_seconds: float = 0.75
    min_speakers: int = 1
    max_speakers: int = 10
    profile_similarity_threshold: float = 0.82
    profile_minimum_margin: float = 0.05

    def __post_init__(self) -> None:
        if self.sample_rate <= 0 or self.window_seconds <= 0 or self.hop_seconds <= 0:
            raise ValueError("Configuration temporelle invalide")
        if not 1 <= self.min_speakers <= self.max_speakers:
            raise ValueError("Bornes du nombre de voix invalides")
        if not 0.0 <= self.profile_similarity_threshold <= 1.0:
            raise ValueError("Seuil de profil invalide")


def dependency_diagnostics(
    spec_finder: Callable[[str], Any] = find_spec,
) -> tuple[str, ...]:
    """Retourne des messages actionnables sans importer les bibliothèques."""

    missing: list[str] = []
    for module, package in (
        ("numpy", "numpy"),
        ("resemblyzer", "resemblyzer"),
        ("sklearn", "scikit-learn"),
    ):
        if spec_finder(module) is None:
            missing.append(f"{module} absent (installer le paquet optionnel '{package}')")
    return tuple(missing)


def require_dependencies() -> None:
    diagnostics = dependency_diagnostics()
    if diagnostics:
        raise DiarizationUnavailable("Diarisation locale indisponible : " + "; ".join(diagnostics))


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or len(left) != len(right):
        return -1.0
    dot = sum(float(a) * float(b) for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(float(value) ** 2 for value in left))
    right_norm = math.sqrt(sum(float(value) ** 2 for value in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return -1.0
    return max(-1.0, min(1.0, dot / (left_norm * right_norm)))


def match_profile(
    embedding: Sequence[float],
    profiles: Iterable[SpeakerProfile],
    *,
    threshold: float = 0.82,
    minimum_margin: float = 0.05,
) -> ProfileMatch | None:
    """Accepte un profil uniquement si le score et sa marge sont prudents."""

    candidates = sorted(
        (
            ProfileMatch(profile, cosine_similarity(embedding, profile.embedding))
            for profile in profiles
        ),
        key=lambda item: item.similarity,
        reverse=True,
    )
    if not candidates or candidates[0].similarity < threshold:
        return None
    if len(candidates) > 1 and candidates[0].similarity - candidates[1].similarity < minimum_margin:
        return None
    return candidates[0]


def align_speakers(
    segments: Sequence[Segment],
    windows: Sequence[SpeakerWindow],
    *,
    speaker_names: dict[str, str] | None = None,
) -> tuple[Segment, ...]:
    """Retourne de nouveaux segments, en privilégiant l'alignement mot à mot.

    Chaque mot vote pour la fenêtre qui le recouvre le plus. Le locuteur
    majoritaire est ensuite appliqué au segment immuable. Sans mots, le vote est
    calculé sur le recouvrement du segment complet.
    """

    names = speaker_names or {}
    ordered_windows = tuple(sorted(windows, key=lambda item: (item.start, item.end)))
    aligned: list[Segment] = []
    for segment in segments:
        votes: Counter[str] = Counter()
        if segment.words:
            for word in segment.words:
                speaker, weight = _best_overlap(word.start, word.end, ordered_windows)
                if speaker:
                    votes[speaker] += max(weight, 0.001)
        else:
            for window in ordered_windows:
                overlap = _overlap(segment.start, segment.end, window.start, window.end)
                if overlap > 0:
                    votes[window.speaker_id] += overlap
        if not votes:
            aligned.append(segment)
            continue
        speaker_id = sorted(votes.items(), key=lambda item: (-item[1], item[0]))[0][0]
        aligned.append(
            replace(
                segment,
                speaker_id=speaker_id,
                speaker_name=names.get(speaker_id),
            )
        )
    return tuple(aligned)


class LocalSpeakerDiarizer:
    """Adaptateur local Resemblyzer + clustering sklearn, chargé à la demande."""

    def __init__(self, config: DiarizationConfig | None = None) -> None:
        self.config = config or DiarizationConfig()

    def available(self) -> bool:
        return not dependency_diagnostics()

    def diarize(
        self,
        wav_path: Path,
        segments: Sequence[Segment],
        *,
        speaker_count: int | None = None,
        profiles: Sequence[SpeakerProfile] = (),
    ) -> tuple[Segment, ...]:
        require_dependencies()
        if speaker_count is not None and not 1 <= speaker_count <= self.config.max_speakers:
            raise ValueError("Le nombre de voix demandé est invalide")
        if not Path(wav_path).is_file():
            raise FileNotFoundError(wav_path)
        if not segments:
            return ()

        import numpy as np
        from resemblyzer import VoiceEncoder, preprocess_wav
        from sklearn.cluster import AgglomerativeClustering
        from sklearn.metrics import silhouette_score

        waveform = preprocess_wav(Path(wav_path))
        encoder = VoiceEncoder("cpu")
        windows, embeddings = self._embed_windows(waveform, encoder)
        if not embeddings:
            return tuple(segments)
        matrix = np.asarray(embeddings, dtype=np.float32)
        clusters = speaker_count or _choose_cluster_count(
            matrix,
            self.config.min_speakers,
            self.config.max_speakers,
            AgglomerativeClustering,
            silhouette_score,
        )
        if clusters == 1:
            labels = np.zeros(len(matrix), dtype=int)
        else:
            labels = _cluster(matrix, clusters, AgglomerativeClustering)

        named: dict[str, str] = {}
        speaker_windows: list[SpeakerWindow] = []
        for index, ((start, end), embedding, label) in enumerate(
            zip(windows, embeddings, labels, strict=True)
        ):
            speaker_id = f"SPEAKER_{int(label) + 1:02d}"
            speaker_windows.append(
                SpeakerWindow(start, end, speaker_id, embedding=tuple(float(v) for v in embedding))
            )
        for label in sorted(set(int(item) for item in labels)):
            centroid = matrix[labels == label].mean(axis=0)
            match = match_profile(
                centroid,
                profiles,
                threshold=self.config.profile_similarity_threshold,
                minimum_margin=self.config.profile_minimum_margin,
            )
            if match:
                named[f"SPEAKER_{label + 1:02d}"] = match.profile.name
        return align_speakers(segments, speaker_windows, speaker_names=named)

    def _embed_windows(self, waveform: Any, encoder: Any) -> tuple[list[tuple[float, float]], list[Any]]:
        window_samples = int(self.config.window_seconds * self.config.sample_rate)
        hop_samples = int(self.config.hop_seconds * self.config.sample_rate)
        windows: list[tuple[float, float]] = []
        embeddings: list[Any] = []
        for start in range(0, max(1, len(waveform) - window_samples + 1), hop_samples):
            chunk = waveform[start : start + window_samples]
            if len(chunk) < self.config.sample_rate // 2:
                continue
            energy = sum(float(value) ** 2 for value in chunk) / len(chunk)
            if energy < 1e-7:
                continue
            embeddings.append(encoder.embed_utterance(chunk))
            windows.append((start / self.config.sample_rate, (start + len(chunk)) / self.config.sample_rate))
        return windows, embeddings


def _best_overlap(
    start: float,
    end: float,
    windows: Sequence[SpeakerWindow],
) -> tuple[str | None, float]:
    best_id: str | None = None
    best_weight = 0.0
    midpoint = (start + end) / 2.0
    for window in windows:
        weight = _overlap(start, end, window.start, window.end)
        if start == end and window.start <= midpoint <= window.end:
            weight = 0.001
        if weight > best_weight:
            best_id, best_weight = window.speaker_id, weight
    return best_id, best_weight


def _overlap(left_start: float, left_end: float, right_start: float, right_end: float) -> float:
    return max(0.0, min(left_end, right_end) - max(left_start, right_start))


def _cluster(matrix: Any, count: int, clustering_type: Any) -> Any:
    try:
        model = clustering_type(n_clusters=count, metric="cosine", linkage="average")
    except TypeError:  # compatibilité avec les anciennes versions sklearn
        model = clustering_type(n_clusters=count, affinity="cosine", linkage="average")
    return model.fit_predict(matrix)


def _choose_cluster_count(
    matrix: Any,
    minimum: int,
    maximum: int,
    clustering_type: Any,
    score_function: Callable[..., float],
) -> int:
    sample_count = len(matrix)
    if sample_count < 3:
        return 1
    upper = min(maximum, sample_count - 1)
    lower = max(2, minimum)
    if lower > upper:
        return 1
    best_count, best_score = lower, float("-inf")
    for count in range(lower, upper + 1):
        labels = _cluster(matrix, count, clustering_type)
        score = float(score_function(matrix, labels, metric="cosine"))
        if score > best_score:
            best_count, best_score = count, score
    return best_count

