"""Diarisation locale Resemblyzer avec vrais tours de parole.

La segmentation des voix est indépendante des segments Whisper. Les empreintes
sont calculées sur des fenêtres partielles fines, transformées en tours de
parole, puis chaque mot horodaté est affecté au tour qui le recouvre.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from importlib.util import find_spec
import math
from pathlib import Path
from typing import Any
import wave
import warnings

from ..domain.models import Segment, WordToken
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
    gap_before: float = 0.0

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
    embedding_rate: float = 4.0
    embedding_min_coverage: float = 0.5
    analysis_chunk_seconds: float = 300.0
    analysis_overlap_seconds: float = 2.0
    min_speakers: int = 1
    max_speakers: int = 8
    auto_cluster_minimum_score: float = 0.08
    auto_cluster_complexity_penalty: float = 0.012
    profile_similarity_threshold: float = 0.82
    profile_minimum_margin: float = 0.05
    short_island_seconds: float = 0.70
    short_voice_margin: float = 0.06
    silence_switch_seconds: float = 0.70
    merge_gap_seconds: float = 1.0
    maximum_merged_turn_seconds: float = 45.0
    vad_mode: int = 2
    minimum_voiced_ratio: float = 0.35

    def __post_init__(self) -> None:
        if self.sample_rate <= 0 or self.embedding_rate <= 0:
            raise ValueError("Configuration temporelle invalide")
        if not 0.0 < self.embedding_min_coverage <= 1.0:
            raise ValueError("Couverture des empreintes invalide")
        if self.analysis_chunk_seconds <= self.analysis_overlap_seconds:
            raise ValueError("Le bloc d'analyse doit dépasser son chevauchement")
        if not 1 <= self.min_speakers <= self.max_speakers:
            raise ValueError("Bornes du nombre de voix invalides")
        if not 0.0 <= self.profile_similarity_threshold <= 1.0:
            raise ValueError("Seuil de profil invalide")
        if self.short_island_seconds <= 0 or self.short_voice_margin < 0:
            raise ValueError("Réglages des réponses courtes invalides")
        if self.silence_switch_seconds < 0 or self.merge_gap_seconds < 0:
            raise ValueError("Seuil de silence invalide")
        if self.maximum_merged_turn_seconds <= 0:
            raise ValueError("Durée maximale de paragraphe invalide")
        if self.vad_mode not in {0, 1, 2, 3}:
            raise ValueError("Mode VAD invalide")
        if not 0.0 <= self.minimum_voiced_ratio <= 1.0:
            raise ValueError("Ratio de parole invalide")


def dependency_diagnostics(
    spec_finder: Callable[[str], Any] = find_spec,
) -> tuple[str, ...]:
    """Retourne les dépendances indispensables manquantes."""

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


def normalize_waveform(waveform: Any, target_dbfs: float = -30.0) -> Any:
    """Augmente prudemment un signal faible sans retirer les silences."""

    import numpy as np

    values = np.asarray(waveform, dtype=np.float32)
    if values.size == 0:
        return values
    rms = float(np.sqrt(np.mean(np.square(values, dtype=np.float64))))
    if rms <= 1e-8:
        return values.copy()
    current_dbfs = 20.0 * math.log10(rms)
    if current_dbfs >= target_dbfs:
        return values.copy()
    gain = min(10.0, 10.0 ** ((target_dbfs - current_dbfs) / 20.0))
    return np.clip(values * gain, -1.0, 1.0).astype(np.float32)


def align_speakers(
    segments: Sequence[Segment],
    windows: Sequence[SpeakerWindow],
    *,
    speaker_names: dict[str, str] | None = None,
) -> tuple[Segment, ...]:
    """Découpe chaque segment aux changements de voix entre les mots."""

    names = speaker_names or {}
    turns = tuple(sorted(windows, key=lambda item: (item.start, item.end)))
    aligned: list[Segment] = []
    for segment in segments:
        if not segment.words:
            speaker_id, _weight, _confidence = _best_overlap(segment.start, segment.end, turns)
            aligned.append(
                segment
                if speaker_id is None
                else replace(segment, speaker_id=speaker_id, speaker_name=names.get(speaker_id))
            )
            continue

        groups: list[tuple[str | None, list[WordToken]]] = []
        for word in segment.words:
            speaker_id, _weight, _confidence = _best_overlap(word.start, word.end, turns)
            if speaker_id is None and groups:
                speaker_id = groups[-1][0]
            if groups and groups[-1][0] == speaker_id:
                groups[-1][1].append(word)
            else:
                groups.append((speaker_id, [word]))
        for speaker_id, words in groups:
            probabilities = [word.probability for word in words if word.probability is not None]
            confidence = sum(probabilities) / len(probabilities) if probabilities else segment.confidence
            aligned.append(
                Segment(
                    start=words[0].start,
                    end=words[-1].end,
                    text=_join_word_tokens(words),
                    speaker_id=speaker_id,
                    speaker_name=names.get(speaker_id) if speaker_id else None,
                    confidence=confidence,
                    words=tuple(words),
                    manually_edited=segment.manually_edited,
                )
            )
    return tuple(aligned)


def smooth_speaker_windows(
    windows: Sequence[SpeakerWindow],
    *,
    maximum_gap: float = 0.7,
    maximum_island_seconds: float = 0.7,
    minimum_identity_margin: float = 0.06,
) -> tuple[SpeakerWindow, ...]:
    """Corrige un îlot A-B-A seulement si son empreinte ne confirme pas B."""

    import numpy as np

    ordered = list(sorted(windows, key=lambda item: (item.start, item.end)))
    if len(ordered) < 3:
        return tuple(ordered)
    dimensions = {len(item.embedding) for item in ordered if item.embedding}
    centroids: dict[str, Any] = {}
    if len(dimensions) == 1:
        dimension = next(iter(dimensions))
        for speaker_id in {item.speaker_id for item in ordered}:
            vectors = [item.embedding for item in ordered if item.speaker_id == speaker_id and len(item.embedding) == dimension]
            if vectors:
                centroid = np.asarray(vectors, dtype=np.float32).mean(axis=0)
                centroid /= max(float(np.linalg.norm(centroid)), 1e-8)
                centroids[speaker_id] = centroid

    smoothed = list(ordered)
    index = 1
    while index < len(ordered) - 1:
        end = index + 1
        while end < len(ordered) and ordered[end].speaker_id == ordered[index].speaker_id:
            end += 1
        previous = ordered[index - 1]
        following = ordered[end] if end < len(ordered) else None
        current_id = ordered[index].speaker_id
        continuous = (
            following is not None
            and previous.speaker_id == following.speaker_id
            and previous.speaker_id != current_id
            and ordered[index].gap_before < maximum_gap
            and following.gap_before < maximum_gap
        )
        if continuous and _window_run_duration(ordered[index:end]) <= maximum_island_seconds:
            preserve = False
            vectors = [item.embedding for item in ordered[index:end] if item.embedding]
            if vectors and current_id in centroids and previous.speaker_id in centroids:
                vector = np.asarray(vectors, dtype=np.float32).mean(axis=0)
                vector /= max(float(np.linalg.norm(vector)), 1e-8)
                own = float(vector @ centroids[current_id])
                neighbor = float(vector @ centroids[previous.speaker_id])
                preserve = own - neighbor >= minimum_identity_margin
            if not preserve:
                for position in range(index, end):
                    smoothed[position] = replace(
                        ordered[position], speaker_id=previous.speaker_id,
                        confidence=previous.confidence,
                    )
        index = end
    return tuple(smoothed)


def build_speaker_turns(
    windows: Sequence[SpeakerWindow],
    *,
    silence_switch_seconds: float = 0.7,
) -> tuple[SpeakerWindow, ...]:
    """Transforme les fenêtres chevauchantes en tours contigus."""

    ordered = sorted(windows, key=lambda item: (item.start, item.end))
    if not ordered:
        return ()
    centers = [(item.start + item.end) / 2.0 for item in ordered]
    turns: list[SpeakerWindow] = []
    for index, window in enumerate(ordered):
        start = window.start if index == 0 else (centers[index - 1] + centers[index]) / 2.0
        end = window.end if index == len(ordered) - 1 else (centers[index] + centers[index + 1]) / 2.0
        gap_before = window.gap_before
        if gap_before >= silence_switch_seconds:
            expected_half_hop = 0.125
            start = max(start, centers[index] - expected_half_hop)
            if turns:
                turns[-1] = replace(
                    turns[-1], end=min(turns[-1].end, centers[index - 1] + expected_half_hop)
                )
        current = SpeakerWindow(
            max(0.0, start), max(start, end), window.speaker_id,
            window.confidence, window.embedding, gap_before,
        )
        if turns and turns[-1].speaker_id == current.speaker_id and gap_before < silence_switch_seconds:
            prior = turns[-1]
            turns[-1] = SpeakerWindow(
                prior.start, max(prior.end, current.end), prior.speaker_id,
                _mean_optional(prior.confidence, current.confidence), prior.embedding,
                prior.gap_before,
            )
        else:
            turns.append(current)
    return tuple(turns)


def post_process_speaker_turns(
    segments: Sequence[Segment],
    config: DiarizationConfig | None = None,
) -> tuple[Segment, ...]:
    """Fusionne les fragments sans effacer les réponses courtes confirmées."""

    return merge_speaker_turns(segments, config)


def merge_speaker_turns(
    segments: Sequence[Segment],
    config: DiarizationConfig | None = None,
) -> tuple[Segment, ...]:
    settings = config or DiarizationConfig()
    merged: list[Segment] = []
    for segment in sorted(segments, key=lambda item: (item.start, item.end)):
        if not merged:
            merged.append(segment)
            continue
        previous = merged[-1]
        gap = segment.start - previous.end
        same_speaker = (
            previous.speaker_id is not None
            and previous.speaker_id == segment.speaker_id
            and previous.speaker_name == segment.speaker_name
        )
        if (
            same_speaker
            and gap <= settings.merge_gap_seconds
            and segment.end - previous.start <= settings.maximum_merged_turn_seconds
        ):
            confidences = [value for value in (previous.confidence, segment.confidence) if value is not None]
            merged[-1] = Segment(
                previous.start,
                max(previous.end, segment.end),
                _join_text(previous.text, segment.text),
                previous.speaker_id,
                previous.speaker_name,
                sum(confidences) / len(confidences) if confidences else None,
                previous.words + segment.words,
                previous.manually_edited or segment.manually_edited,
            )
        else:
            merged.append(segment)
    return tuple(merged)


class LocalSpeakerDiarizer:
    """Adaptateur local Resemblyzer, VAD et clustering cosinus prudent."""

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
        chunks = (AudioChunk(Path(audio), 0.0, 0.0),) if isinstance(audio, Path) else tuple(audio)
        if not chunks:
            raise ValueError("Aucun WAV préparé pour la diarisation")

        import numpy as np
        from resemblyzer import VoiceEncoder
        from sklearn.cluster import AgglomerativeClustering
        from sklearn.metrics import silhouette_score

        encoder = VoiceEncoder("cpu", verbose=False)
        time_windows: list[tuple[float, float, float]] = []
        embeddings: list[Any] = []
        for chunk in chunks:
            if not chunk.path.is_file():
                raise FileNotFoundError(chunk.path)
            waveform = normalize_waveform(read_pcm16_wav(chunk.path, self.config.sample_rate))
            chunk_windows, chunk_embeddings = self._embed_windows(waveform, encoder, offset=chunk.offset)
            time_windows.extend(chunk_windows)
            embeddings.extend(chunk_embeddings)
        if not embeddings:
            return tuple(segments)

        matrix = _normalize_matrix(np.asarray(embeddings, dtype=np.float32))
        labels = _cluster_embeddings(
            matrix,
            speaker_count,
            self.config,
            AgglomerativeClustering,
            silhouette_score,
        )

        names = self._profile_names(matrix, labels, profiles)
        raw_windows: list[SpeakerWindow] = []
        for (start, end, gap_before), embedding, label in zip(time_windows, matrix, labels, strict=True):
            centroid = matrix[labels == label].mean(axis=0)
            confidence = max(-1.0, min(1.0, float(embedding @ centroid)))
            raw_windows.append(
                SpeakerWindow(
                    start, end, f"SPEAKER_{int(label) + 1:02d}", confidence,
                    tuple(float(value) for value in embedding), gap_before,
                )
            )
        stable = smooth_speaker_windows(
            raw_windows,
            maximum_gap=self.config.silence_switch_seconds,
            maximum_island_seconds=self.config.short_island_seconds,
            minimum_identity_margin=self.config.short_voice_margin,
        )
        turns = build_speaker_turns(stable, silence_switch_seconds=self.config.silence_switch_seconds)
        aligned = align_speakers(segments, turns, speaker_names=names)
        return post_process_speaker_turns(aligned, self.config)

    def _profile_names(
        self, matrix: Any, labels: Any, profiles: Sequence[SpeakerProfile]
    ) -> dict[str, str]:
        names: dict[str, str] = {}
        for label in sorted(set(int(item) for item in labels)):
            centroid = matrix[labels == label].mean(axis=0)
            match = match_profile(
                centroid, profiles,
                threshold=self.config.profile_similarity_threshold,
                minimum_margin=self.config.profile_minimum_margin,
            )
            if match:
                names[f"SPEAKER_{label + 1:02d}"] = match.profile.name
        return names

    def _embed_windows(
        self,
        waveform: Any,
        encoder: Any,
        *,
        offset: float = 0.0,
    ) -> tuple[list[tuple[float, float, float]], list[Any]]:
        """Produit des empreintes à 4 Hz par blocs de cinq minutes."""

        sample_rate = self.config.sample_rate
        block_samples = int(self.config.analysis_chunk_seconds * sample_rate)
        overlap_samples = int(self.config.analysis_overlap_seconds * sample_rate)
        windows: list[tuple[float, float, float]] = []
        embeddings: list[Any] = []
        block_start = 0
        block_index = 0
        while block_start < len(waveform):
            block_end = min(len(waveform), block_start + block_samples)
            block = waveform[block_start:block_end]
            _utterance, partials, slices = encoder.embed_utterance(
                block,
                return_partials=True,
                rate=self.config.embedding_rate,
                min_coverage=self.config.embedding_min_coverage,
            )
            for embedding, local_slice in zip(partials, slices, strict=True):
                start_sample = block_start + int(local_slice.start or 0)
                end_sample = min(len(waveform), block_start + int(local_slice.stop or 0))
                center = (start_sample + end_sample) / 2.0
                if block_index and center < block_start + overlap_samples:
                    continue
                windows.append((
                    offset + start_sample / sample_rate,
                    offset + end_sample / sample_rate,
                    0.0,
                ))
                embeddings.append(embedding)
            if block_end >= len(waveform):
                break
            block_start = block_end - overlap_samples
            block_index += 1

        if not embeddings:
            return [], []
        keep, gaps = _speech_window_filter(waveform, windows, offset, self.config)
        selected_windows: list[tuple[float, float, float]] = []
        selected_embeddings: list[Any] = []
        for index, selected in enumerate(keep):
            if selected:
                start, end, _ = windows[index]
                selected_windows.append((start, end, gaps[index]))
                selected_embeddings.append(embeddings[index])
        if len(selected_embeddings) < 2:
            return windows, embeddings
        return selected_windows, selected_embeddings


def read_pcm16_wav(path: Path, expected_sample_rate: int = 16_000) -> Any:
    """Lit le WAV préparé sans audioread et sans retirer les silences."""

    import numpy as np

    try:
        with wave.open(str(path), "rb") as source:
            channels = source.getnchannels()
            width = source.getsampwidth()
            rate = source.getframerate()
            compression = source.getcomptype()
            frames = source.readframes(source.getnframes())
    except (OSError, wave.Error) as exc:
        raise DiarizationUnavailable(f"WAV de diarisation illisible : {exc}") from exc
    if channels != 1 or width != 2 or rate != expected_sample_rate:
        raise DiarizationUnavailable("Le WAV de diarisation doit être PCM 16 kHz, mono, 16 bits")
    if compression != "NONE":
        raise DiarizationUnavailable("Le WAV de diarisation doit être non compressé")
    return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0


def _speech_window_filter(
    waveform: Any,
    windows: Sequence[tuple[float, float, float]],
    offset: float,
    config: DiarizationConfig,
) -> tuple[list[bool], list[float]]:
    """Filtre VAD/RMS sans modifier les positions temporelles."""

    import numpy as np

    frame_samples = max(1, int(0.03 * config.sample_rate))
    frames = [
        waveform[index : index + frame_samples]
        for index in range(0, len(waveform) - frame_samples + 1, frame_samples)
    ]
    frame_rms = np.asarray(
        [float(np.sqrt(np.mean(np.square(frame, dtype=np.float64)))) for frame in frames],
        dtype=np.float32,
    )
    if not len(frame_rms):
        return [True] * len(windows), [0.0] * len(windows)
    noise_floor = float(np.percentile(frame_rms, 10))
    speech_threshold = max(0.0015, noise_floor * 2.2, float(np.percentile(frame_rms, 35)) * 0.55)
    vad = _webrtc_vad_flags(waveform, config.sample_rate, config.vad_mode)
    keep: list[bool] = []
    centers: list[float] = []
    for start, end, _gap in windows:
        local_start = max(0, int((start - offset) * config.sample_rate))
        local_end = min(len(waveform), int((end - offset) * config.sample_rate))
        first = max(0, local_start // frame_samples)
        last = min(len(frame_rms), math.ceil(local_end / frame_samples))
        local = frame_rms[first:last]
        samples = waveform[local_start:local_end]
        rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64)))) if len(samples) else 0.0
        if vad is None:
            voiced_ratio = float(np.mean(local >= speech_threshold)) if len(local) else 0.0
        else:
            voiced_ratio = float(np.mean(vad[first:last])) if last > first else 0.0
        keep.append(rms >= speech_threshold * 0.75 and voiced_ratio >= config.minimum_voiced_ratio)
        centers.append((start + end) / 2.0)
    gaps: list[float] = []
    previous_center: float | None = None
    expected_hop = 1.0 / config.embedding_rate
    for selected, center in zip(keep, centers, strict=True):
        if not selected:
            gaps.append(0.0)
            continue
        gaps.append(0.0 if previous_center is None else max(0.0, center - previous_center - expected_hop))
        previous_center = center
    return keep, gaps


def _webrtc_vad_flags(waveform: Any, sample_rate: int, mode: int) -> Any | None:
    try:
        import numpy as np
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="pkg_resources is deprecated as an API.*")
            import webrtcvad
    except ImportError:
        return None
    frame_samples = int(0.03 * sample_rate)
    if sample_rate not in {8000, 16000, 32000, 48000} or len(waveform) < frame_samples:
        return None
    pcm = np.clip(waveform * 32767.0, -32768, 32767).astype("<i2").tobytes()
    detector = webrtcvad.Vad(mode)
    return np.asarray(
        [
            detector.is_speech(pcm[start * 2 : (start + frame_samples) * 2], sample_rate)
            for start in range(0, len(waveform) - frame_samples + 1, frame_samples)
        ],
        dtype=bool,
    )


def _best_overlap(
    start: float,
    end: float,
    windows: Sequence[SpeakerWindow],
) -> tuple[str | None, float, float | None]:
    best: SpeakerWindow | None = None
    best_weight = 0.0
    midpoint = (start + end) / 2.0
    nearest_distance = float("inf")
    for window in windows:
        weight = _overlap(start, end, window.start, window.end)
        distance = abs(midpoint - (window.start + window.end) / 2.0)
        if weight > best_weight or (weight == best_weight and weight > 0 and distance < nearest_distance):
            best, best_weight, nearest_distance = window, weight, distance
    return (best.speaker_id, best_weight, best.confidence) if best else (None, 0.0, None)


def _overlap(left_start: float, left_end: float, right_start: float, right_end: float) -> float:
    return max(0.0, min(left_end, right_end) - max(left_start, right_start))


def _cluster(matrix: Any, count: int, clustering_type: Any) -> Any:
    try:
        model = clustering_type(n_clusters=count, metric="cosine", linkage="average")
    except TypeError:
        model = clustering_type(n_clusters=count, affinity="cosine", linkage="average")
    return model.fit_predict(matrix)


def _cluster_embeddings(
    matrix: Any,
    requested_count: int | None,
    config: DiarizationConfig,
    clustering_type: Any,
    score_function: Callable[..., float],
    *,
    maximum_sample_size: int = 3000,
) -> Any:
    """Clusterise un échantillon borné puis réaffecte toutes les fenêtres."""

    import numpy as np

    count = len(matrix)
    if count < 2:
        return np.zeros(count, dtype=int)
    sample_size = min(maximum_sample_size, count)
    indices = np.linspace(0, count - 1, sample_size, dtype=int)
    sample = matrix[indices]
    if requested_count is None:
        clusters = _choose_cluster_count(
            sample,
            config.min_speakers,
            config.max_speakers,
            clustering_type,
            score_function,
            minimum_score=config.auto_cluster_minimum_score,
            complexity_penalty=config.auto_cluster_complexity_penalty,
        )
    else:
        clusters = min(requested_count, sample_size)
    if clusters == 1:
        return np.zeros(count, dtype=int)
    sample_labels = _cluster(sample, clusters, clustering_type)
    centroids = np.asarray(
        [sample[sample_labels == label].mean(axis=0) for label in range(clusters)],
        dtype=np.float32,
    )
    centroids = _normalize_matrix(centroids)
    return np.argmax(matrix @ centroids.T, axis=1)


def _choose_cluster_count(
    matrix: Any,
    minimum: int,
    maximum: int,
    clustering_type: Any,
    score_function: Callable[..., float],
    *,
    minimum_score: float = 0.08,
    complexity_penalty: float = 0.012,
) -> int:
    sample_count = len(matrix)
    if sample_count < 8:
        return 1
    upper = min(maximum, max(2, sample_count // 5), sample_count - 1)
    lower = max(2, minimum)
    if lower > upper:
        return 1
    best_count, best_score = 1, minimum_score
    for count in range(lower, upper + 1):
        labels = _cluster(matrix, count, clustering_type)
        if len(set(int(value) for value in labels)) < 2:
            continue
        score = float(score_function(matrix, labels, metric="cosine"))
        adjusted = score - complexity_penalty * (count - 2)
        if adjusted > best_score:
            best_count, best_score = count, adjusted
    return best_count


def _normalize_matrix(matrix: Any) -> Any:
    import numpy as np

    return matrix / np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-8)


def _window_run_duration(windows: Sequence[SpeakerWindow]) -> float:
    if not windows:
        return 0.0
    if len(windows) == 1:
        return min(windows[0].end - windows[0].start, 0.25)
    centers = [(item.start + item.end) / 2.0 for item in windows]
    return centers[-1] - centers[0] + 0.25


def _join_word_tokens(words: Sequence[WordToken]) -> str:
    text = ""
    punctuation = (".", ",", ";", ":", "!", "?", ")", "]", "}", "…")
    for word in words:
        token = word.text
        if not text or token.startswith((" ", "\n", "\t")) or token.startswith(punctuation):
            text += token
        else:
            text += " " + token
    return text.strip()


def _join_text(left: str, right: str) -> str:
    left, right = left.rstrip(), right.lstrip()
    if not left:
        return right
    if not right:
        return left
    separator = "" if right.startswith((".", ",", ";", ":", "!", "?", "…")) else " "
    return left + separator + right


def _mean_optional(left: float | None, right: float | None) -> float | None:
    values = [value for value in (left, right) if value is not None]
    return sum(values) / len(values) if values else None
