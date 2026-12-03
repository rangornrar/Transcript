"""Attribution des mots aux tours de parole, puis reconstruction des segments.

Principes tirés de l'analyse des transcriptions V11 :

* les fragments produits par Whisper (« C » + « 'est », « là » + « -bas ») sont
  recollés avant toute attribution, sinon une moitié de mot change de voix ;
* aucun mot ne reste sans intervenant : à défaut de recouvrement, on prend le
  tour le plus proche, puis le voisin ;
* un changement de voix de un ou deux mots, au milieu d'une phrase et sans
  pause, est presque toujours une erreur de frontière : il est absorbé. Une
  vraie réponse courte (« Oui. ») est conservée dès qu'elle est séparée par une
  pause ou qu'elle forme une phrase ;
* les segments sont recoupés aux changements de voix et aux pauses, jamais au
  milieu d'un mot.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence

from ..domain.models import Segment, WordToken


MIN_WORD_SECONDS = 0.08
SENTENCE_END = (".", "?", "!", "…")


@dataclass(frozen=True, slots=True)
class SpeakerTurn:
    start: float
    end: float
    speaker: str


@dataclass(slots=True)
class _Word:
    start: float
    end: float
    text: str
    probability: float | None
    speaker: str | None = None
    coverage: float = 0.0
    sources: list[float | None] = field(default_factory=list)

    @property
    def clean(self) -> str:
        return self.text.strip()

    @property
    def ends_sentence(self) -> bool:
        return self.clean.endswith(SENTENCE_END)


@dataclass(frozen=True, slots=True)
class AlignmentOptions:
    short_run_words: int = 2
    short_run_seconds: float = 1.0
    pause_keeps_short_reply: float = 0.35
    nearest_turn_tolerance: float = 1.0
    split_gap: float = 1.2
    soft_max_seconds: float = 20.0
    hard_max_seconds: float = 40.0


# ---------------------------------------------------------------------------
# Mots
# ---------------------------------------------------------------------------


def _is_fragment(text: str) -> bool:
    stripped = text.strip()
    return bool(stripped) and (
        stripped[0] in "'’-"
        or (stripped[0] in ",.;:!?…)»" and len(stripped) <= 2)
    )


def collect_words(segments: Sequence[Segment]) -> list[_Word]:
    """Aplati les mots ASR et recolle les fragments d'un même mot."""

    words: list[_Word] = []
    for segment in segments:
        tokens = list(segment.words)
        if not tokens:
            tokens = _synthetic_words(segment)
        for token in tokens:
            text = token.text
            if not text.strip():
                continue
            start = float(token.start)
            end = max(start, float(token.end))
            previous = words[-1] if words else None
            glue = previous is not None and start - previous.end < 0.5 and (
                _is_fragment(text) or previous.clean.endswith(("'", "’", "-"))
            )
            if glue:
                previous.text = previous.text.rstrip() + text.strip()
                previous.end = max(previous.end, end)
                previous.sources.append(token.probability)
                continue
            words.append(_Word(start, end, text, token.probability, sources=[token.probability]))
    for word in words:
        probabilities = [value for value in word.sources if value is not None]
        word.probability = min(probabilities) if probabilities else None
    return words


def _synthetic_words(segment: Segment) -> list[WordToken]:
    parts = segment.text.split()
    if not parts:
        return []
    step = max(0.0, segment.end - segment.start) / len(parts)
    return [
        WordToken(
            segment.start + index * step,
            segment.start + (index + 1) * step,
            (" " if index else "") + part,
            segment.confidence,
        )
        for index, part in enumerate(parts)
    ]


# ---------------------------------------------------------------------------
# Attribution
# ---------------------------------------------------------------------------


def _assign_words(words: list[_Word], turns: Sequence[SpeakerTurn], options: AlignmentOptions) -> None:
    ordered = sorted((turn for turn in turns if turn.end > turn.start), key=lambda item: item.start)
    if not ordered:
        return
    longest = max(turn.end - turn.start for turn in ordered)
    pointer = 0
    for word in words:
        start, end = word.start, word.end
        if end - start < MIN_WORD_SECONDS:
            middle = (start + end) / 2
            start, end = middle - MIN_WORD_SECONDS / 2, middle + MIN_WORD_SECONDS / 2
        while pointer < len(ordered) and ordered[pointer].start + longest < start - options.nearest_turn_tolerance:
            pointer += 1
        overlaps: dict[str, float] = {}
        nearest: tuple[float, str] | None = None
        index = pointer
        while index < len(ordered) and ordered[index].start <= end + options.nearest_turn_tolerance:
            turn = ordered[index]
            overlap = min(end, turn.end) - max(start, turn.start)
            if overlap > 0:
                overlaps[turn.speaker] = overlaps.get(turn.speaker, 0.0) + overlap
            else:
                distance = max(turn.start - end, start - turn.end)
                if distance <= options.nearest_turn_tolerance and (nearest is None or distance < nearest[0]):
                    nearest = (distance, turn.speaker)
            index += 1
        if overlaps:
            speaker, value = max(overlaps.items(), key=lambda item: item[1])
            word.speaker = speaker
            word.coverage = min(1.0, value / (end - start))
        elif nearest is not None:
            word.speaker = nearest[1]
            word.coverage = 0.0


def _fill_missing(words: list[_Word]) -> None:
    last: str | None = None
    for word in words:
        if word.speaker is None:
            word.speaker = last
        else:
            last = word.speaker
    following: str | None = None
    for word in reversed(words):
        if word.speaker is None:
            word.speaker = following
        else:
            following = word.speaker


def _runs(words: list[_Word]) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    start = 0
    for index in range(1, len(words) + 1):
        if index == len(words) or words[index].speaker != words[start].speaker:
            runs.append((start, index))
            start = index
    return runs


def _smooth(words: list[_Word], options: AlignmentOptions) -> None:
    for _ in range(3):
        changed = False
        runs = _runs(words)
        for position, (start, stop) in enumerate(runs):
            if len(runs) < 2:
                break
            length = stop - start
            duration = words[stop - 1].end - words[start].start
            if length > options.short_run_words and duration >= options.short_run_seconds:
                continue
            gap_before = words[start].start - words[start - 1].end if start > 0 else 99.0
            gap_after = words[stop].start - words[stop - 1].end if stop < len(words) else 99.0
            sentence_start = start == 0 or words[start - 1].ends_sentence
            complete_sentence = sentence_start and words[stop - 1].ends_sentence
            isolated = gap_before >= options.pause_keeps_short_reply or gap_after >= options.pause_keeps_short_reply
            if complete_sentence or (isolated and sentence_start):
                continue
            before = runs[position - 1] if position > 0 else None
            after = runs[position + 1] if position + 1 < len(runs) else None
            if before and after and words[before[0]].speaker == words[after[0]].speaker:
                target = words[before[0]].speaker
            elif before and (not after or gap_before <= gap_after):
                target = words[before[0]].speaker
            elif after:
                target = words[after[0]].speaker
            else:
                continue
            for word in words[start:stop]:
                word.speaker = target
            changed = True
            break
        if not changed:
            break


# ---------------------------------------------------------------------------
# Reconstruction des segments
# ---------------------------------------------------------------------------


def _build_segments(words: list[_Word], options: AlignmentOptions) -> list[Segment]:
    output: list[Segment] = []
    current: list[_Word] = []

    def flush() -> None:
        if not current:
            return
        text = "".join(word.text for word in current).strip()
        if not text:
            current.clear()
            return
        probabilities = [word.probability for word in current if word.probability is not None]
        speaker = current[0].speaker
        coverage = sum(word.coverage * max(MIN_WORD_SECONDS, word.end - word.start) for word in current)
        span = sum(max(MIN_WORD_SECONDS, word.end - word.start) for word in current)
        output.append(
            Segment(
                start=current[0].start,
                end=max(current[0].start, current[-1].end),
                text=text,
                speaker_id=speaker,
                confidence=(sum(probabilities) / len(probabilities)) if probabilities else None,
                speaker_confidence=round(coverage / span, 3) if speaker and span else None,
                words=tuple(
                    WordToken(word.start, max(word.start, word.end), word.text, word.probability)
                    for word in current
                ),
            )
        )
        current.clear()

    for word in words:
        if current:
            previous = current[-1]
            duration = previous.end - current[0].start
            if (
                word.speaker != previous.speaker
                or word.start - previous.end >= options.split_gap
                or (duration >= options.soft_max_seconds and previous.ends_sentence)
                or duration >= options.hard_max_seconds
            ):
                flush()
        current.append(word)
    flush()
    return output


def align(
    segments: Sequence[Segment],
    turns: Iterable[SpeakerTurn] = (),
    *,
    options: AlignmentOptions | None = None,
) -> list[Segment]:
    """Retourne des segments lisibles, chacun porté par un seul intervenant."""

    options = options or AlignmentOptions()
    words = collect_words(segments)
    if not words:
        return []
    turn_list = list(turns)
    if turn_list:
        _assign_words(words, turn_list, options)
        _fill_missing(words)
        _smooth(words, options)
    rebuilt = _build_segments(words, options)
    return _carry_flags(segments, rebuilt)


def _carry_flags(original: Sequence[Segment], rebuilt: list[Segment]) -> list[Segment]:
    """Reporte les signalements ASR (boucle, relance…) sur les segments recoupés."""

    flagged = [segment for segment in original if segment.flags]
    if not flagged:
        return rebuilt
    output: list[Segment] = []
    for segment in rebuilt:
        flags: list[str] = []
        for source in flagged:
            if min(segment.end, source.end) - max(segment.start, source.start) > 0:
                flags.extend(flag for flag in source.flags if flag not in flags)
        output.append(_replace_flags(segment, tuple(flags)) if flags else segment)
    return output


def _replace_flags(segment: Segment, flags: tuple[str, ...]) -> Segment:
    from dataclasses import replace

    return replace(segment, flags=flags)


def speaking_time(segments: Iterable[Segment]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for segment in segments:
        if segment.speaker_id:
            totals[segment.speaker_id] = totals.get(segment.speaker_id, 0.0) + segment.end - segment.start
    return totals


def renumber_speakers(
    segments: Sequence[Segment],
    turns: Sequence[SpeakerTurn] = (),
) -> tuple[list[Segment], dict[str, str]]:
    """Renomme les voix « Intervenant 1…n » par temps de parole décroissant."""

    from dataclasses import replace

    totals = speaking_time(segments)
    order = sorted(totals, key=lambda key: totals[key], reverse=True)
    mapping = {old: f"SPK{index + 1:02d}" for index, old in enumerate(order)}
    renamed = [
        replace(segment, speaker_id=mapping.get(segment.speaker_id, segment.speaker_id))
        for segment in segments
    ]
    return renamed, mapping


def default_speaker_name(speaker_id: str | None) -> str | None:
    if not speaker_id:
        return None
    if speaker_id.startswith("SPK") and speaker_id[3:].isdigit():
        return f"Intervenant {int(speaker_id[3:])}"
    return speaker_id


__all__ = [
    "AlignmentOptions",
    "SpeakerTurn",
    "align",
    "collect_words",
    "default_speaker_name",
    "renumber_speakers",
    "speaking_time",
]
