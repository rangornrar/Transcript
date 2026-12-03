"""Algorithmes déterministes pour fichiers longs et corrections d'intervenants."""

from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
import re
from .models import Segment


@dataclass(frozen=True)
class RepetitionCascade:
    start: float
    end: float
    text: str
    count: int


def merge_segments(chunks: Iterable[Iterable[Segment]], overlap: float = 0.8) -> list[Segment]:
    """Fusionne des morceaux déjà décalés dans le temps et retire les doublons de frontière."""
    result: list[Segment] = []
    for chunk in chunks:
        for segment in chunk:
            if result and segment.end <= result[-1].end + 0.05:
                continue
            if result and segment.start < result[-1].end + overlap:
                if _text_similarity(segment.text, result[-1].text) >= 0.86:
                    continue
                duplicated_words = _boundary_word_overlap(result[-1].text, segment.text)
                if duplicated_words >= 2:
                    if len(segment.words) > duplicated_words:
                        segment.words = segment.words[duplicated_words:]
                        segment.start = segment.words[0].start
                        segment.text = _join_tokens(word.text for word in segment.words)
                    else:
                        tokens = segment.text.split()
                        segment.text = " ".join(tokens[duplicated_words:]).strip()
                    if not segment.text:
                        continue
            result.append(segment)
    return result


def merge_channel_segments(channels: Iterable[Iterable[Segment]]) -> list[Segment]:
    """Fusionne des pistes synchronisées tout en conservant les paroles simultanées."""
    candidates = sorted(
        (segment for channel in channels for segment in channel),
        key=lambda segment: (segment.start, segment.end),
    )
    result: list[Segment] = []
    for segment in candidates:
        duplicate_index = next(
            (
                index
                for index in range(max(0, len(result) - 4), len(result))
                if _time_overlap(result[index], segment) > 0.45
                and _text_similarity(result[index].text, segment.text) >= 0.82
            ),
            None,
        )
        if duplicate_index is None:
            result.append(segment)
            continue
        existing = result[duplicate_index]
        if (segment.confidence or 0.0) > (existing.confidence or 0.0):
            result[duplicate_index] = segment
    return sorted(result, key=lambda segment: (segment.start, segment.end))


def find_repetition_cascades(
    segments: Iterable[Segment],
    *,
    minimum_count: int = 4,
    minimum_span: float = 8.0,
) -> list[RepetitionCascade]:
    """Repère les boucles Whisper impossibles sans confondre une répétition humaine brève."""
    ordered = list(segments)
    cascades: list[RepetitionCascade] = []
    index = 0
    while index < len(ordered):
        reference = _normalized_text(ordered[index].text)
        end = index + 1
        while end < len(ordered):
            candidate = _normalized_text(ordered[end].text)
            if (
                reference
                and candidate
                and SequenceMatcher(None, reference, candidate).ratio() >= 0.94
            ):
                end += 1
            else:
                break
        count = end - index
        span = ordered[end - 1].end - ordered[index].start
        if count >= minimum_count and span >= minimum_span:
            candidate = RepetitionCascade(
                ordered[index].start,
                ordered[end - 1].end,
                ordered[index].text,
                count,
            )
            if (
                cascades
                and candidate.start - cascades[-1].end <= 3.0
                and _text_similarity(candidate.text, cascades[-1].text) >= 0.72
            ):
                previous = cascades[-1]
                cascades[-1] = RepetitionCascade(
                    previous.start,
                    candidate.end,
                    previous.text,
                    previous.count + candidate.count,
                )
            else:
                cascades.append(candidate)
        index = end
    return cascades


def collapse_repetition_cascades(
    segments: Iterable[Segment],
    detection_source: Iterable[Segment] | None = None,
) -> tuple[list[Segment], list[RepetitionCascade]]:
    """Remplace une cascade par un avertissement unique et conserve les corrections manuelles."""
    items = list(segments)
    source = list(detection_source) if detection_source is not None else items
    cascades = find_repetition_cascades(source)
    if not cascades:
        return items, []

    result: list[Segment] = []
    marker_added: set[int] = set()
    for segment in items:
        matching = next(
            (
                (index, cascade)
                for index, cascade in enumerate(cascades)
                if segment.start <= cascade.end and segment.end >= cascade.start
            ),
            None,
        )
        if matching is None:
            result.append(segment)
            continue
        cascade_index, cascade = matching
        if segment.manually_edited:
            result.append(segment)
            continue
        if cascade_index in marker_added:
            continue
        marker_added.add(cascade_index)
        result.append(
            Segment(
                start=cascade.start,
                end=cascade.end,
                text=(
                    "⚠ Passage à retranscrire : une boucle de répétition automatique "
                    f"de {cascade.count} segments a été supprimée."
                ),
                confidence=0.0,
                confidence_reasons=["boucle de répétition inter-segments détectée"],
                uncertain=True,
                alternatives=[cascade.text],
                speaker_uncertain=True,
            )
        )
    return sorted(result, key=lambda item: (item.start, item.end)), cascades


def _time_overlap(left: Segment, right: Segment) -> float:
    overlap = max(0.0, min(left.end, right.end) - max(left.start, right.start))
    shortest = max(0.05, min(left.end - left.start, right.end - right.start))
    return overlap / shortest


def _text_similarity(left: str, right: str) -> float:
    def normalize(value: str) -> str:
        return re.sub(r"\W+", " ", value.lower()).strip()

    return SequenceMatcher(None, normalize(left), normalize(right)).ratio()


def _normalized_text(value: str) -> str:
    return re.sub(r"\W+", " ", value.lower()).strip()


def _boundary_word_overlap(left: str, right: str) -> int:
    def normalize(value: str) -> str:
        return re.sub(r"[^\wÀ-ÿ'-]+", "", value.lower())

    left_words = [normalize(word) for word in left.split()]
    right_words = [normalize(word) for word in right.split()]
    limit = min(16, len(left_words), len(right_words))
    for size in range(limit, 1, -1):
        if left_words[-size:] == right_words[:size]:
            return size
    return 0


def _join_tokens(tokens: Iterable[str]) -> str:
    text = ""
    for token in tokens:
        if text and not token.startswith((" ", ".", ",", ";", ":", "!", "?", "’", "'")):
            text += " "
        text += token
    return re.sub(r"\s+([,.;:!?])", r"\1", text).strip()


def rename_speaker(segments: Iterable[Segment], old: str, new: str) -> int:
    count = 0
    for segment in segments:
        if segment.speaker == old or segment.speaker_id == old:
            if segment.speaker_id is None:
                segment.speaker_id = old
            segment.speaker = new
            segment.manually_edited = True
            count += 1
    return count


def merge_speakers(
    segments: Iterable[Segment],
    source: str,
    target: str,
    display_name: str | None = None,
) -> int:
    """Fusionne réellement deux identifiants de voix sous un identifiant stable."""
    count = 0
    for segment in segments:
        identity = segment.speaker_id or segment.speaker
        if identity in {source, target}:
            segment.speaker_id = target
            segment.speaker = display_name or target
            segment.manually_edited = True
            segment.speaker_uncertain = False
            count += 1
    return count
