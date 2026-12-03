"""Diarisation locale optionnelle et fonctions d'alignement sans dépendance lourde."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from importlib.util import find_spec
import math
from pathlib import Path
from typing import Any
import wave

from ..domain.models import Segment
from .audio import AudioChunk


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
    minimum_confirmed_turn_seconds: float = 1.2
    short_turn_seconds: float = 1.5
    short_turn_words: int = 4
    silence_switch_seconds: float = 0.7
    merge_gap_seconds: float = 1.0
    maximum_merged_turn_seconds: float = 45.0

    def __post_init__(self) -> None:
        if self.sample_rate <= 0 or self.window_seconds <= 0 or self.hop_seconds <= 0:
            raise ValueError("Configuration temporelle invalide")
        if not 1 <= self.min_speakers <= self.max_speakers:
            raise ValueError("Bornes du nombre de voix invalides")
        if not 0.0 <= self.profile_similarity_threshold <= 1.0:
            raise ValueError("Seuil de profil invalide")
        if self.minimum_confirmed_turn_seconds <= 0 or self.short_turn_seconds <= 0:
            raise ValueError("Durée minimale de tour invalide")
        if self.short_turn_words < 1:
            raise ValueError("Nombre minimal de mots invalide")
        if self.silence_switch_seconds < 0 or self.merge_gap_seconds < 0:
            raise ValueError("Seuil de silence invalide")
        if self.maximum_merged_turn_seconds <= 0:
            raise ValueError("Durée maximale de paragraphe invalide")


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


def smooth_speaker_windows(
    windows: Sequence[SpeakerWindow],
    *,
    maximum_gap: float = 0.7,
) -> tuple[SpeakerWindow, ...]:
    """Remove an isolated A/B/A window when the surrounding speech is continuous."""

    ordered = list(sorted(windows, key=lambda item: (item.start, item.end)))
    if len(ordered) < 3:
        return tuple(ordered)
    smoothed = list(ordered)
    for index in range(1, len(ordered) - 1):
        previous, current, following = ordered[index - 1 : index + 2]
        continuous_before = current.start - previous.end <= maximum_gap
        continuous_after = following.start - current.end <= maximum_gap
        if (
            previous.speaker_id == following.speaker_id
            and current.speaker_id != previous.speaker_id
            and continuous_before
            and continuous_after
        ):
            smoothed[index] = replace(
                current,
                speaker_id=previous.speaker_id,
                confidence=previous.confidence,
            )
    return tuple(smoothed)


def post_process_speaker_turns(
    segments: Sequence[Segment],
    config: DiarizationConfig | None = None,
) -> tuple[Segment, ...]:
    """Stabilize speaker changes and merge ASR fragments into readable turns.

    The operation is deliberately conservative: a clear silence validates a
    switch immediately, while a very short continuous candidate must persist
    before it replaces the current speaker.
    """

    settings = config or DiarizationConfig()
    ordered = list(sorted(segments, key=lambda item: (item.start, item.end)))
    if not ordered:
        return ()

    # First remove the common A/B/A spike produced around a word boundary.
    for start, end, speaker_id in _speaker_runs(ordered):
        if start == 0 or end == len(ordered) or speaker_id is None:
            continue
        previous = ordered[start - 1]
        following = ordered[end]
        duration, words = _run_size(ordered[start:end])
        if (
            previous.speaker_id == following.speaker_id
            and previous.speaker_id != speaker_id
            and ordered[start].start - previous.end <= settings.merge_gap_seconds
            and following.start - ordered[end - 1].end <= settings.merge_gap_seconds
            and (duration <= settings.short_turn_seconds or words <= settings.short_turn_words)
        ):
            _relabel(ordered, start, end, previous.speaker_id, previous.speaker_name)

    # Then require persistence for a tiny candidate unless a real silence
    # separates it from the preceding speaker.
    for start, end, speaker_id in _speaker_runs(ordered):
        if start == 0 or speaker_id is None:
            continue
        previous = ordered[start - 1]
        if previous.speaker_id in {None, speaker_id}:
            continue
        gap = ordered[start].start - previous.end
        duration, words = _run_size(ordered[start:end])
        if (
            gap < settings.silence_switch_seconds
            and duration < settings.minimum_confirmed_turn_seconds
            and words <= settings.short_turn_words
        ):
            _relabel(ordered, start, end, previous.speaker_id, previous.speaker_name)

    return merge_speaker_turns(ordered, settings)


def merge_speaker_turns(
    segments: Sequence[Segment],
    config: DiarizationConfig | None = None,
) -> tuple[Segment, ...]:
    """Merge nearby ASR segments belonging to the same stable speaker."""

    settings = config or DiarizationConfig()
    merged: list[Segment] = []
    for segment in sorted(segments, key=lambda item: (item.start, item.end)):
        if not merged:
            merged.append(segment)
            continue
        previous = merged[-1]
        gap = segment.start - previous.end
        combined_duration = segment.end - previous.start
        same_speaker = (
            previous.speaker_id is not None
            and previous.speaker_id == segment.speaker_id
            and previous.speaker_name == segment.speaker_name
        )
        if (
            same_speaker
            and gap <= settings.merge_gap_seconds
            and combined_duration <= settings.maximum_merged_turn_seconds
        ):
            confidences = [
                value for value in (previous.confidence, segment.confidence) if value is not None
            ]
            merged[-1] = Segment(
                start=previous.start,
                end=max(previous.end, segment.end),
                text=_join_text(previous.text, segment.text),
                speaker_id=previous.speaker_id,
                speaker_name=previous.speaker_name,
                confidence=(sum(confidences) / len(confidences) if confidences else None),
                words=previous.words + segment.words,
                manually_edited=previous.manually_edited or segment.manually_edited,
            )
        else:
            merged.append(segment)
    return tuple(merged)


def _speaker_runs(segments: Sequence[Segment]) -> list[tuple[int, int, str | None]]:
    runs: list[tuple[int, int, str | None]] = []
    start = 0
    for index in range(1, len(segments) + 1):
        if index == len(segments) or segments[index].speaker_id != segments[start].speaker_id:
            runs.append((start, index, segments[start].speaker_id))
            start = index
    return runs


def _run_size(segments: Sequence[Segment]) -> tuple[float, int]:
    if not segments:
        return 0.0, 0
    duration = max(0.0, segments[-1].end - segments[0].start)
    words = sum(len(segment.words) or len(segment.text.split()) for segment in segments)
    return duration, words


def _relabel(
    segments: list[Segment],
    start: int,
    end: int,
    speaker_id: str | None,
    speaker_name: str | None,
) -> None:
    for index in range(start, end):
        segments[index] = replace(
            segments[index], speaker_id=speaker_id, speaker_name=speaker_name
        )


def _join_text(left: str, right: str) -> str:
    return " ".join(part.strip() for part in (left, right) if part.strip())


class LocalSpeakerDiarizer:
    """Adaptateur local Resemblyzer + clustering sklearn, chargé à la demande."""

    def __init__(self, config: DiarizationConfig | None = None) -> None:
        self.config = config or DiarizationConfig()

    def available(self) -> bool:
        return not dependency_diagnostics()

    def diarize(
        self,
        audio: Path | Sequence[AudioChunk],
        segments: Sequence[Segment],
        *,
        speaker_count: int | None = None,
        profiles: Sequence[SpeakerProfile] = (),
    ) -> tuple[Segment, ...]:
        require_dependencies()
        if speaker_count is not None and not 1 <= speaker_count <= self.config.max_speakers:
            raise ValueError("Le nombre de voix demandé est invalide")
        if not segments:
            return ()

        audio_chunks = (
            (AudioChunk(Path(audio), 0.0, 0.0),)
            if isinstance(audio, Path)
            else tuple(audio)
        )
        if not audio_chunks:
            raise ValueError("Aucun WAV préparé pour la diarisation")
        for chunk in audio_chunks:
            if not chunk.path.is_file():
                raise FileNotFoundError(chunk.path)

        import numpy as np
        from resemblyzer import VoiceEncoder
        from sklearn.cluster import AgglomerativeClustering
        from sklearn.metrics import silhouette_score

        encoder = VoiceEncoder("cpu", verbose=False)
        windows: list[tuple[float, float]] = []
        embeddings: list[Any] = []
        for audio_chunk in audio_chunks:
            waveform = read_pcm16_wav(audio_chunk.path, self.config.sample_rate)
            chunk_windows, chunk_embeddings = self._embed_windows(
                waveform,
                encoder,
                offset=audio_chunk.offset,
            )
            windows.extend(chunk_windows)
            embeddings.extend(chunk_embeddings)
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
        stable_windows = smooth_speaker_windows(
            speaker_windows,
            maximum_gap=self.config.silence_switch_seconds,
        )
        aligned = align_speakers(segments, stable_windows, speaker_names=named)
        return post_process_speaker_turns(aligned, self.config)

    def _embed_windows(
        self,
        waveform: Any,
        encoder: Any,
        *,
        offset: float = 0.0,
    ) -> tuple[list[tuple[float, float]], list[Any]]:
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
            windows.append(
                (
                    offset + start / self.config.sample_rate,
                    offset + (start + len(chunk)) / self.config.sample_rate,
                )
            )
        return windows, embeddings


def read_pcm16_wav(path: Path, expected_sample_rate: int = 16_000) -> Any:
    """Read the normalized WAV directly, preserving silence and timestamps."""

    import numpy as np

    try:
        with wave.open(str(path), "rb") as source:
            channels = source.getnchannels()
            sample_width = source.getsampwidth()
            sample_rate = source.getframerate()
            compression = source.getcomptype()
            frames = source.readframes(source.getnframes())
    except (OSError, wave.Error) as exc:
        raise DiarizationUnavailable(f"WAV de diarisation illisible : {exc}") from exc
    if channels != 1 or sample_width != 2 or sample_rate != expected_sample_rate:
        raise DiarizationUnavailable(
            "Le WAV de diarisation doit être PCM 16 kHz, mono, 16 bits"
        )
    if compression != "NONE":
        raise DiarizationUnavailable("Le WAV de diarisation doit être non compressé")
    return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0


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
