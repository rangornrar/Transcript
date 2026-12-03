"""Seconde passe locale ciblée sur les passages réellement incertains."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from transcription_app.domain.models import Segment, WordToken
from transcription_app.infrastructure.quality import AccuracyProfile
from transcription_app.infrastructure.transcription import TranscriptionEngine


class TranscriptRefiner:
    """Compare une nouvelle hypothèse au texte initial sans inventer de contenu."""

    def refine(
        self,
        engine: TranscriptionEngine,
        source: Path,
        segments: list[Segment],
        language: str,
        model: str,
        profile: AccuracyProfile,
        progress: Callable[[float], None],
        cancel: Callable[[], bool],
        log: Callable[[str], None],
        source_paths: list[Path] | None = None,
    ) -> list[Segment]:
        ffmpeg = shutil.which("ffmpeg")
        candidates = sorted(
            (
                (index, segment)
                for index, segment in enumerate(segments)
                if segment.uncertain
                and not segment.manually_edited
                and segment.end - segment.start <= 45.0
                and "boucle de répétition inter-segments détectée" not in segment.confidence_reasons
            ),
            key=lambda item: item[1].confidence if item[1].confidence is not None else 0.0,
        )[:12]
        if not ffmpeg:
            log("Seconde passe ignorée : FFmpeg est indisponible.")
            return segments
        if not candidates:
            log("Seconde passe inutile : aucun passage incertain.")
            return segments

        changed = 0
        deadline = time.monotonic() + 10 * 60
        refinement_profile = replace(
            profile,
            beam_size=min(profile.beam_size, 5),
            best_of=min(profile.best_of, 3),
            condition_on_previous_text=False,
            chunk_seconds=900,
        )
        with tempfile.TemporaryDirectory(prefix="transcript_refine_") as directory:
            for order, (index, original) in enumerate(candidates):
                if cancel():
                    raise InterruptedError("Seconde passe interrompue")
                if time.monotonic() >= deadline:
                    log(
                        "Budget de 10 minutes atteint : les passages restants sont laissés à vérifier."
                    )
                    break
                log(
                    f"Seconde passe {order + 1}/{len(candidates)} · passage à {original.start:.1f}s"
                )
                # Une fenêtre plus large permet à Whisper de résoudre les
                # pronoms, les noms propres et les débuts de phrase coupés.
                clip_start = max(0.0, original.start - 8.0)
                clip_end = original.end + 8.0
                refinement_source = source
                if source_paths and original.source_channel:
                    channel_index = original.source_channel - 1
                    if 0 <= channel_index < len(source_paths):
                        refinement_source = source_paths[channel_index]
                clip = Path(directory) / f"passage_{index:04d}.wav"
                result = subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-v",
                        "error",
                        "-ss",
                        f"{clip_start:.3f}",
                        "-i",
                        str(refinement_source),
                        "-t",
                        f"{max(0.5, clip_end - clip_start):.3f}",
                        "-ac",
                        "1",
                        "-ar",
                        "16000",
                        str(clip),
                    ],
                    capture_output=True,
                    check=False,
                )
                if result.returncode != 0:
                    continue
                clip_deadline = min(deadline, time.monotonic() + 90)

                def clip_cancel() -> bool:
                    return cancel() or time.monotonic() >= clip_deadline

                try:
                    hypotheses = engine.transcribe(
                        clip,
                        language,
                        model,
                        lambda value, current=order: progress((current + value) / len(candidates)),
                        clip_cancel,
                        refinement_profile,
                    )
                except InterruptedError:
                    if cancel():
                        raise
                    log(
                        f"Passage à {original.start:.1f}s abandonné après "
                        "90 secondes ; transcription principale conservée."
                    )
                    continue
                except Exception as exc:
                    log(f"Seconde hypothèse impossible pour {original.start:.1f}s : {exc}")
                    continue
                candidate = self._candidate_for_interval(
                    hypotheses,
                    clip_start,
                    original.start,
                    original.end,
                )
                if candidate is not None:
                    alternatives = list(
                        dict.fromkeys(original.alternatives + [original.text, candidate.text])
                    )
                    original.alternatives = alternatives
                    if self._prefer_candidate(original, candidate, profile.vocabulary):
                        original.text = candidate.text
                        original.words = candidate.words
                        original.confidence = candidate.confidence
                        original.confidence_reasons = candidate.confidence_reasons
                        original.uncertain = candidate.uncertain
                        changed += 1
                progress((order + 1) / len(candidates))
        log(
            f"Seconde passe : {len(candidates)} passage(s) comparé(s), "
            f"{changed} hypothèse(s) retenue(s)."
        )
        return segments

    @staticmethod
    def _candidate_for_interval(
        hypotheses: list[Segment],
        offset: float,
        target_start: float,
        target_end: float,
    ) -> Segment | None:
        for hypothesis in hypotheses:
            hypothesis.start += offset
            hypothesis.end += offset
            for word in hypothesis.words:
                word.start += offset
                word.end += offset

        words = [
            WordToken.from_dict(word)
            for hypothesis in hypotheses
            for word in hypothesis.words
            if target_start <= (word.start + word.end) / 2.0 <= target_end
        ]
        if words:
            probabilities = [word.probability for word in words if word.probability is not None]
            confidence = sum(probabilities) / len(probabilities) if probabilities else None
            return Segment(
                target_start,
                target_end,
                _join_words(words),
                confidence=confidence,
                uncertain=confidence is None or confidence < 0.68,
                confidence_reasons=[]
                if confidence is not None and confidence >= 0.68
                else ["seconde hypothèse encore incertaine"],
                words=words,
            )

        overlapping = [
            hypothesis
            for hypothesis in hypotheses
            if min(hypothesis.end, target_end) > max(hypothesis.start, target_start)
        ]
        if not overlapping:
            return None
        best = max(
            overlapping,
            key=lambda hypothesis: (
                min(hypothesis.end, target_end) - max(hypothesis.start, target_start)
            ),
        )
        return Segment(
            target_start,
            target_end,
            best.text,
            confidence=best.confidence,
            confidence_reasons=list(best.confidence_reasons),
            uncertain=best.uncertain,
        )

    @staticmethod
    def _prefer_candidate(
        original: Segment,
        candidate: Segment,
        vocabulary: list[str],
    ) -> bool:
        if _normalize(original.text) == _normalize(candidate.text):
            return False
        original_score = original.confidence or 0.0
        candidate_score = candidate.confidence or 0.0
        for term in vocabulary:
            normalized_term = _normalize(term)
            if normalized_term and normalized_term in _normalize(candidate.text):
                candidate_score += 0.035
            if normalized_term and normalized_term in _normalize(original.text):
                original_score += 0.035
        if "répétition ou hallucination possible" in original.confidence_reasons:
            candidate_score += 0.08
        return candidate_score >= original_score + 0.025


def _normalize(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def _join_words(words: list[WordToken]) -> str:
    text = ""
    for word in words:
        token = word.text
        if text and not token.startswith((" ", ".", ",", ";", ":", "!", "?", "’", "'")):
            text += " "
        text += token
    return re.sub(r"\s+([,.;:!?])", r"\1", text).strip()
