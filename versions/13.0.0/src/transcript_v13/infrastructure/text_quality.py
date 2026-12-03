"""Détection des boucles et hallucinations Whisper, sans jamais effacer de parole.

Les anciennes versions supprimaient les « cascades » détectées, ce qui pouvait
retirer plus de la moitié d'un enregistrement. Ici, on travaille sur des
fenêtres d'au plus 30 secondes : une boucle est d'abord re-décodée, puis, si
elle persiste, seules les répétitions excédentaires sont retirées et le passage
reste signalé « à vérifier ».
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
import zlib


# Formules apprises sur des sous-titres et produites sur du silence ou du bruit.
KNOWN_HALLUCINATIONS = (
    "sous-titrage st' 501",
    "sous-titrage st 501",
    "sous-titres réalisés par la communauté d'amara.org",
    "sous-titrage société radio-canada",
    "sous-titrage fr ?",
    "merci d'avoir regardé cette vidéo",
    "merci d'avoir regardé",
    "abonnez-vous",
    "n'oubliez pas de vous abonner",
    "thank you for watching",
    "thanks for watching",
    "subtitles by the amara.org community",
    "please subscribe",
)

_WORD = re.compile(r"[\w'’-]+", re.UNICODE)


def normalize(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    folded = re.sub(r"[«»\"“”.,;:!?…()\[\]]", " ", folded)
    return re.sub(r"\s+", " ", folded).strip()


def compression_ratio(text: str) -> float:
    data = text.encode("utf-8")
    if not data:
        return 0.0
    return len(data) / max(1, len(zlib.compress(data)))


def is_known_hallucination(text: str) -> bool:
    cleaned = normalize(text)
    if not cleaned:
        return False
    for item in KNOWN_HALLUCINATIONS:
        reference = normalize(item)
        if cleaned == reference:
            return True
        # Variante suivie d'un ou deux mots parasites (« … cette vidéo et à bientôt »).
        if cleaned.startswith(reference) and len(cleaned[len(reference):].split()) <= 2 and len(reference.split()) >= 3:
            return True
    return False


@dataclass(frozen=True, slots=True)
class Repetition:
    start_word: int
    ngram: int
    repeats: int

    @property
    def span(self) -> int:
        return self.ngram * self.repeats


def find_repetition(tokens: list[str], *, min_span: int = 8) -> Repetition | None:
    """Trouve la plus longue répétition consécutive d'un n-gramme (1 à 8 mots).

    Les tics oraux courts (« c'est, c'est, c'est ») ne sont pas des boucles :
    il faut au moins quatre occurrences d'un groupe de deux mots ou plus, ou
    six occurrences d'un mot seul, et une étendue de ``min_span`` mots.
    """

    words = [normalize(token) for token in tokens]
    best: Repetition | None = None
    count = len(words)
    for ngram in range(1, 9):
        minimum_repeats = 6 if ngram == 1 else 4 if ngram <= 3 else 3
        index = 0
        while index + ngram * 2 <= count:
            unit = words[index : index + ngram]
            repeats = 1
            cursor = index + ngram
            while cursor + ngram <= count and words[cursor : cursor + ngram] == unit:
                repeats += 1
                cursor += ngram
            if repeats >= minimum_repeats and ngram * repeats >= min_span:
                candidate = Repetition(index, ngram, repeats)
                if best is None or candidate.span > best.span:
                    best = candidate
                index = cursor
            else:
                index += 1
    return best


def looks_like_loop(text: str) -> bool:
    tokens = _WORD.findall(text)
    if find_repetition(tokens) is not None:
        return True
    return len(text) > 120 and compression_ratio(text) > 2.6


def collapse_repetition(words: list[dict], repetition: Repetition, *, keep: int = 2) -> list[dict]:
    """Retire seulement les occurrences en excès d'une boucle, horodatages conservés."""

    start = repetition.start_word + repetition.ngram * keep
    end = repetition.start_word + repetition.span
    return words[:start] + words[end:]


__all__ = [
    "KNOWN_HALLUCINATIONS",
    "Repetition",
    "collapse_repetition",
    "compression_ratio",
    "find_repetition",
    "is_known_hallucination",
    "looks_like_loop",
    "normalize",
]
