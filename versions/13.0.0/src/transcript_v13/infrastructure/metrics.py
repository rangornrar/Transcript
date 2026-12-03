"""Mesures objectives : taux d'erreur de mots (WER) et de diarisation (DER).

La référence est un extrait corrigé dans l'éditeur de relecture (fichier
``__reference.json``) : texte exact et intervenant de chaque passage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence
import re
import unicodedata


Turn = tuple[float, float, str]


def normalize_words(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    folded = re.sub(r"[^\w' -]", " ", folded)
    folded = folded.replace("-", " ").replace("'", "' ")
    return [token for token in folded.split() if token]


@dataclass(frozen=True, slots=True)
class WordErrors:
    substitutions: int
    deletions: int
    insertions: int
    reference_words: int

    @property
    def wer(self) -> float:
        return (self.substitutions + self.deletions + self.insertions) / max(1, self.reference_words)


def word_errors(reference: str, hypothesis: str) -> WordErrors:
    ref = normalize_words(reference)
    hyp = normalize_words(hypothesis)
    # Programmation dynamique ligne par ligne : mémoire O(len(hyp)).
    previous = [(j, 0, 0, j) for j in range(len(hyp) + 1)]  # (coût, sub, del, ins)
    for i in range(1, len(ref) + 1):
        current = [(i, 0, i, 0)]
        for j in range(1, len(hyp) + 1):
            if ref[i - 1] == hyp[j - 1]:
                current.append(previous[j - 1])
                continue
            sub = previous[j - 1]
            dele = previous[j]
            ins = current[j - 1]
            best = min(
                (sub[0] + 1, sub[1] + 1, sub[2], sub[3]),
                (dele[0] + 1, dele[1], dele[2] + 1, dele[3]),
                (ins[0] + 1, ins[1], ins[2], ins[3] + 1),
            )
            current.append(best)
        previous = current
    _cost, substitutions, deletions, insertions = previous[-1]
    return WordErrors(substitutions, deletions, insertions, len(ref))


def turns_from_segments(segments: Iterable[Mapping[str, object]]) -> list[Turn]:
    turns: list[Turn] = []
    for item in segments:
        speaker = item.get("speaker_name") or item.get("speaker_id") or item.get("speaker")
        if speaker:
            turns.append((float(item["start"]), float(item["end"]), str(speaker)))  # type: ignore[arg-type]
    return turns


@dataclass(frozen=True, slots=True)
class DiarizationErrors:
    miss: float
    false_alarm: float
    confusion: float
    mapping: Mapping[str, str]

    @property
    def der(self) -> float:
        return self.miss + self.false_alarm + self.confusion


def diarization_errors(
    reference: Sequence[Turn],
    hypothesis: Sequence[Turn],
    *,
    frame: float = 0.05,
    collar: float = 0.25,
) -> DiarizationErrors:
    """DER image par image, avec appariement optimal des étiquettes."""

    import numpy as np

    if not reference:
        raise ValueError("La référence ne contient aucun tour de parole")
    end = max(max(t[1] for t in reference), max((t[1] for t in hypothesis), default=0.0))
    count = int(end / frame) + 1
    ref_names = sorted({t[2] for t in reference})
    hyp_names = sorted({t[2] for t in hypothesis})
    ref = np.full(count, -1)
    hyp = np.full(count, -1)
    ignore = np.zeros(count, dtype=bool)
    for start, stop, name in reference:
        ref[int(start / frame) : int(stop / frame)] = ref_names.index(name)
        for boundary in (start, stop):
            ignore[max(0, int((boundary - collar) / frame)) : int((boundary + collar) / frame)] = True
    for start, stop, name in hypothesis:
        hyp[int(start / frame) : int(stop / frame)] = hyp_names.index(name)
    keep = ~ignore
    ref, hyp = ref[keep], hyp[keep]
    speech = max(1, int(np.sum(ref >= 0)))
    miss = int(np.sum((ref >= 0) & (hyp < 0)))
    false_alarm = int(np.sum((ref < 0) & (hyp >= 0)))
    both = (ref >= 0) & (hyp >= 0)
    matrix = np.zeros((len(hyp_names), len(ref_names)), dtype=int)
    for h, r in zip(hyp[both], ref[both]):
        matrix[h, r] += 1
    mapping: dict[str, str] = {}
    matched = 0
    if matrix.size:
        from scipy.optimize import linear_sum_assignment

        rows, cols = linear_sum_assignment(-matrix)
        matched = int(matrix[rows, cols].sum())
        mapping = {hyp_names[r]: ref_names[c] for r, c in zip(rows, cols)}
    confusion = int(np.sum(both)) - matched
    return DiarizationErrors(miss / speech, false_alarm / speech, confusion / speech, mapping)


__all__ = [
    "DiarizationErrors",
    "WordErrors",
    "diarization_errors",
    "normalize_words",
    "turns_from_segments",
    "word_errors",
]
