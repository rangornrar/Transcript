"""Pipeline complet d'une transcription V13 (exécuté dans le worker).

audio → VAD → fenêtres ≤ 30 s → Whisper (relances anti-boucle, seconde passe)
      → diarisation (pyannote ou V9.5) → attribution des mots → segments finaux
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Sequence
import logging
import time

from ..domain.models import FLAG_LOOP, FLAG_LOW_CONFIDENCE, FLAG_RETRY, FLAG_SECOND_PASS, Segment, WordToken
from .asr import ASRSegment, TranscriptionCancelled, WindowTranscript
from .audio import cleanup_prepared, load_pcm16_wav, prepare_full_audio
from .decoding import DecodingProfile, profile_for
from .diarization import (
    ClassicDiarizer,
    DiarizationCancelled,
    DiarizationOutput,
    DiarizationRequest,
    SpeakerProfileStore,
    create_diarizer,
    cuda_free_gib,
    is_out_of_memory,
)
from .speaker_alignment import align, default_speaker_name, renumber_speakers, speaking_time
from .text_quality import collapse_repetition, find_repetition, is_known_hallucination, looks_like_loop
from .vad import SAMPLE_RATE, DecodeWindow, coverage, detect_speech, pack_windows


LOGGER = logging.getLogger("transcript.pipeline")
StageProgress = Callable[[str, float, str], None]
CancelCheck = Callable[[], bool]


@dataclass(frozen=True, slots=True)
class PipelineRequest:
    source: Path
    language: str
    profile: str = "prudent"
    enhancement: str = "prudent"
    vocabulary: tuple[str, ...] = ()
    participants: tuple[str, ...] = ()
    context: str = ""
    diarization: bool = True
    diarization_backend: str = "pyannote"
    num_speakers: int | None = None
    min_speakers: int | None = None
    max_speakers: int | None = None


@dataclass(slots=True)
class _Window:
    window: DecodeWindow
    result: WindowTranscript
    flags: list[str] = field(default_factory=list)
    removed: int = 0


class TranscriptionPipeline:
    def __init__(
        self,
        engine: Any,
        *,
        backend: str,
        device: str,
        workspace: Path,
        pyannote_dir: Path,
        profiles_path: Path | None = None,
        diarization_device: str = "auto",
        ffmpeg: str = "ffmpeg",
        ffprobe: str = "ffprobe",
    ) -> None:
        self.engine = engine
        self.backend = backend
        self.device = device
        self.workspace = Path(workspace)
        self.pyannote_dir = Path(pyannote_dir)
        self.profiles = SpeakerProfileStore(profiles_path) if profiles_path else None
        self.diarization_device = diarization_device
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self._diarizers: dict[str, Any] = {}

    # ------------------------------------------------------------------
    def run(
        self,
        request: PipelineRequest,
        *,
        progress: StageProgress = lambda _stage, _value, _detail: None,
        cancelled: CancelCheck = lambda: False,
        checkpoint: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Transcrit puis sépare les voix.

        ``checkpoint`` reçoit la transcription brute dès la fin de l'ASR, avant la
        séparation des voix : une erreur ultérieure ne fait plus perdre le calcul.
        Un échec de la séparation des voix n'interrompt pas le traitement : le
        résultat est livré sans intervenants, avec un avertissement, et la
        séparation peut être relancée (:meth:`rediarize`).
        """

        timings: dict[str, float] = {}
        metadata: dict[str, Any] = {
            "engine": self.backend,
            "device": self.device,
            "profile": request.profile,
            "enhancement": request.enhancement,
            "warnings": [],
        }
        started = time.monotonic()
        prepared = None
        try:
            progress("audio", 0.0, "Décodage du média")
            prepared = prepare_full_audio(
                request.source,
                workspace=self.workspace,
                enhancement=request.enhancement,
                ffmpeg=self.ffmpeg,
                ffprobe=self.ffprobe,
                progress=lambda value: progress("audio", 0.05 * value, "Décodage du média"),
                cancelled=cancelled,
            )
            metadata["duration"] = prepared.duration
            raw_audio = load_pcm16_wav(prepared.raw_path)
            asr_audio = raw_audio if prepared.asr_path == prepared.raw_path else load_pcm16_wav(prepared.asr_path)
            timings["audio"] = time.monotonic() - started

            step = time.monotonic()
            profile = profile_for(request.profile).with_context(
                vocabulary=request.vocabulary,
                participants=request.participants,
                context=request.context,
            )
            progress("vad", 0.05, "Repérage de la parole")
            regions = detect_speech(raw_audio)
            windows = pack_windows(regions, max_seconds=profile.window_seconds, max_gap=profile.window_max_gap)
            metadata["speech_seconds"] = round(sum(region.duration for region in regions), 1)
            metadata["windows"] = len(windows)
            timings["vad"] = time.monotonic() - step

            step = time.monotonic()
            decoded = self._decode_all(asr_audio, windows, request.language, profile, progress, cancelled, metadata)
            timings["transcription"] = time.monotonic() - step
            raw_segments = _to_domain(decoded)
            metadata["covered_seconds"] = round(coverage([item.window for item in decoded if item.result.segments]), 1)

            if checkpoint is not None:
                try:
                    checkpoint(
                        {
                            "language": request.language,
                            "raw_segments": [segment.to_dict() for segment in raw_segments],
                            "final_segments": [segment.to_dict() for segment in align(raw_segments, ())],
                            "speakers": {},
                            "metadata": {**metadata, "partial": True},
                        }
                    )
                except Exception:  # noqa: BLE001 - la sauvegarde ne doit jamais casser le traitement
                    LOGGER.exception("checkpoint failed")

            speakers: dict[str, dict[str, Any]] = {}
            final_segments: list[Segment]
            if request.diarization and raw_segments:
                step = time.monotonic()
                final_segments, speakers = self._speaker_stage(
                    raw_audio, raw_segments, request, progress, cancelled, metadata, strict=False
                )
                timings["diarization"] = time.monotonic() - step
            else:
                final_segments = align(raw_segments, ())
            metadata["timings"] = {key: round(value, 1) for key, value in timings.items()}
            metadata["total_seconds"] = round(time.monotonic() - started, 1)
            return {
                "language": request.language,
                "raw_segments": [segment.to_dict() for segment in raw_segments],
                "final_segments": [segment.to_dict() for segment in final_segments],
                "speakers": speakers,
                "metadata": metadata,
            }
        finally:
            cleanup_prepared(prepared, self.workspace)

    def rediarize(
        self,
        request: PipelineRequest,
        raw_segments: Sequence[Segment],
        *,
        metadata: dict[str, Any] | None = None,
        progress: StageProgress = lambda _stage, _value, _detail: None,
        cancelled: CancelCheck = lambda: False,
    ) -> dict[str, Any]:
        """Relance la seule séparation des voix sur une transcription existante."""

        started = time.monotonic()
        details: dict[str, Any] = {**(metadata or {})}
        details["warnings"] = [
            warning for warning in details.get("warnings", []) if "voix" not in str(warning).casefold()
        ]
        details.pop("diarization_error", None)
        details.pop("partial", None)
        prepared = None
        try:
            progress("audio", 0.0, "Décodage du média")
            prepared = prepare_full_audio(
                request.source,
                workspace=self.workspace,
                enhancement="off",
                ffmpeg=self.ffmpeg,
                ffprobe=self.ffprobe,
                progress=lambda value: progress("audio", 0.1 * value, "Décodage du média"),
                cancelled=cancelled,
            )
            raw_audio = load_pcm16_wav(prepared.raw_path)
            final_segments, speakers = self._speaker_stage(
                raw_audio, list(raw_segments), request, progress, cancelled, details, strict=True
            )
            details.setdefault("timings", {})["diarization"] = round(time.monotonic() - started, 1)
            details["rediarized"] = True
            return {
                "language": request.language,
                "raw_segments": [segment.to_dict() for segment in raw_segments],
                "final_segments": [segment.to_dict() for segment in final_segments],
                "speakers": speakers,
                "metadata": details,
            }
        finally:
            cleanup_prepared(prepared, self.workspace)

    def _speaker_stage(
        self,
        raw_audio: Any,
        raw_segments: list[Segment],
        request: PipelineRequest,
        progress: StageProgress,
        cancelled: CancelCheck,
        metadata: dict[str, Any],
        *,
        strict: bool,
    ) -> tuple[list[Segment], dict[str, dict[str, Any]]]:
        try:
            output = self._diarize(raw_audio, request, progress, cancelled, metadata)
        except TranscriptionCancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            if strict:
                raise
            LOGGER.exception("speaker separation failed")
            metadata["diarization_error"] = f"{type(exc).__name__}: {exc}"
            metadata["warnings"].append(
                "La séparation des voix a échoué : la transcription est livrée sans intervenants. "
                "Utilisez « Relancer la séparation des voix » dans la relecture."
            )
            return align(raw_segments, ()), {}
        if output is None or not output.turns:
            if strict:
                raise RuntimeError("La séparation des voix n'a produit aucun tour de parole.")
            return align(raw_segments, ()), {}
        aligned = align(raw_segments, output.turns)
        final_segments, mapping = renumber_speakers(aligned)
        final_segments, speakers = self._name_speakers(final_segments, mapping, output)
        metadata["diarization"] = {
            "backend": output.backend,
            "device": output.device,
            "speakers": len(speakers),
            "overlap_seconds": round(output.overlap_seconds, 1),
        }
        return final_segments, speakers

    # ------------------------------------------------------------------
    def _decode_all(
        self,
        audio: Any,
        windows: Sequence[DecodeWindow],
        language: str,
        profile: DecodingProfile,
        progress: StageProgress,
        cancelled: CancelCheck,
        metadata: dict[str, Any],
    ) -> list[_Window]:
        total = max(1, len(windows))
        decoded: list[_Window] = []
        loops = retries = hallucinations = 0
        for index, window in enumerate(windows):
            if cancelled():
                raise TranscriptionCancelled("transcription cancelled")
            item = self._decode_window(audio, window, language, profile, cancelled)
            hallucinations += item.removed
            if FLAG_RETRY in item.flags:
                retries += 1
            if FLAG_LOOP in item.flags:
                loops += 1
            decoded.append(item)
            progress(
                "transcription",
                0.08 + 0.64 * (index + 1) / total,
                f"Fenêtre {index + 1} / {total}",
            )

        # Seconde passe sur les fenêtres les moins sûres, bornée.
        second = 0
        if profile.second_pass_ratio > 0 and decoded:
            candidates = sorted(
                (
                    (item.result.score, index)
                    for index, item in enumerate(decoded)
                    if item.result.segments
                    and item.result.score < profile.second_pass_threshold
                    and FLAG_LOOP not in item.flags
                ),
            )[: max(1, int(len(decoded) * profile.second_pass_ratio))]
            stronger = profile.for_second_pass()
            for position, (score, index) in enumerate(candidates):
                if cancelled():
                    raise TranscriptionCancelled("transcription cancelled")
                current = decoded[index]
                attempt = self._decode_window(audio, current.window, language, stronger, cancelled)
                if attempt.result.score > score + 0.02 and FLAG_LOOP not in attempt.flags:
                    attempt.flags.append(FLAG_SECOND_PASS)
                    decoded[index] = attempt
                    second += 1
                elif score < 0.45:
                    current.flags.append(FLAG_LOW_CONFIDENCE)
                progress(
                    "transcription",
                    0.72 + 0.06 * (position + 1) / max(1, len(candidates)),
                    f"Seconde passe {position + 1} / {len(candidates)}",
                )
        metadata.update(
            {
                "loop_windows": loops,
                "retried_windows": retries,
                "second_pass_improved": second,
                "hallucinations_removed": hallucinations,
            }
        )
        return decoded

    def _decode_window(
        self,
        audio: Any,
        window: DecodeWindow,
        language: str,
        profile: DecodingProfile,
        cancelled: CancelCheck,
    ) -> _Window:
        start = int(window.start * SAMPLE_RATE)
        stop = int(window.end * SAMPLE_RATE)
        piece = audio[start:stop]
        attempts: list[WindowTranscript] = []
        flags: list[str] = []
        removed = 0
        for attempt in range(profile.loop_retries + 1):
            current = profile if attempt == 0 else profile.for_retry(attempt)
            result = self.engine.transcribe_window(
                piece, offset=window.start, language=language, profile=current, cancelled=cancelled
            )
            result, dropped = _drop_hallucinations(result)
            removed += dropped
            attempts.append(result)
            if not looks_like_loop(result.text):
                if attempt:
                    flags.append(FLAG_RETRY)
                return _Window(window, result, flags, removed)
        # Toutes les tentatives bouclent : on garde la meilleure et on retire
        # uniquement les répétitions en excès, jamais tout le passage.
        best = max(attempts, key=lambda item: item.score)
        return _Window(window, _collapse_loops(best), [FLAG_LOOP], removed)

    # ------------------------------------------------------------------
    def _diarizer(self, backend: str) -> Any:
        if backend not in self._diarizers:
            self._diarizers[backend] = create_diarizer(
                backend, model_dir=self.pyannote_dir, device=self.diarization_device
            )
        return self._diarizers[backend]

    def _diarize(
        self,
        audio: Any,
        request: PipelineRequest,
        progress: StageProgress,
        cancelled: CancelCheck,
        metadata: dict[str, Any],
    ) -> DiarizationOutput | None:
        diar_request = DiarizationRequest(request.num_speakers, request.min_speakers, request.max_speakers)
        backend = request.diarization_backend
        diarizer = self._diarizer(backend)
        ok, reason = diarizer.available()
        if not ok and backend == "pyannote":
            metadata["warnings"].append(f"pyannote indisponible ({reason}) : méthode V9.5 utilisée")
            diarizer = self._diarizer("classique")
            ok, reason = diarizer.available()
        if not ok:
            metadata["warnings"].append(f"Diarisation impossible : {reason}")
            return None

        # RTX 3080 10 Go : OpenAI Whisper large-v3 occupe ~6-7 Go. On libère
        # Whisper avant pyannote quand il reste trop peu de mémoire, plutôt que
        # d'attendre une erreur en cours de route.
        if diarizer.name == "pyannote":
            free = cuda_free_gib()
            if free is not None and free < 3.0:
                unload = getattr(self.engine, "unload", None)
                if callable(unload):
                    unload()
                    metadata["asr_unloaded_for_diarization"] = True

        def report(value: float) -> None:
            progress("diarization", 0.8 + 0.15 * value, f"Séparation des voix ({diarizer.name})")

        def guarded() -> bool:
            return cancelled()

        try:
            return diarizer.run(audio, diar_request, progress=report, cancelled=guarded)
        except DiarizationCancelled as exc:
            raise TranscriptionCancelled(str(exc)) from exc
        except Exception as exc:
            if not is_out_of_memory(exc):
                if isinstance(diarizer, ClassicDiarizer):
                    raise
                metadata["warnings"].append(f"pyannote a échoué ({exc}) : méthode V9.5 utilisée")
                LOGGER.exception("pyannote failure")
                return self._diarizer("classique").run(audio, diar_request, progress=report, cancelled=guarded)
        # Mémoire GPU saturée : on libère Whisper puis on réessaie.
        metadata["warnings"].append("VRAM saturée : modèle Whisper libéré pendant la diarisation")
        diarizer.unload()
        unload = getattr(self.engine, "unload", None)
        if callable(unload):
            unload()
        try:
            return diarizer.run(audio, diar_request, progress=report, cancelled=guarded)
        except DiarizationCancelled as exc:
            raise TranscriptionCancelled(str(exc)) from exc

    def _name_speakers(
        self,
        segments: list[Segment],
        mapping: dict[str, str],
        output: DiarizationOutput,
    ) -> tuple[list[Segment], dict[str, dict[str, Any]]]:
        matches: dict[str, str] = {}
        if self.profiles is not None and output.embeddings:
            try:
                matches = self.profiles.match(output.embeddings, output.backend)
            except Exception:
                LOGGER.exception("speaker profile matching failed")
        totals = speaking_time(segments)
        speakers: dict[str, dict[str, Any]] = {}
        for original, new_id in mapping.items():
            name = matches.get(original) or default_speaker_name(new_id)
            speakers[new_id] = {
                "name": name,
                "seconds": round(totals.get(new_id, 0.0), 1),
                "profile": matches.get(original),
                "backend": output.backend,
                "embedding": list(output.embeddings.get(original, ())),
            }
        named = [
            replace(segment, speaker_name=speakers.get(segment.speaker_id or "", {}).get("name"))
            for segment in segments
        ]
        return named, speakers


# ---------------------------------------------------------------------------


def _drop_hallucinations(result: WindowTranscript) -> tuple[WindowTranscript, int]:
    kept = tuple(segment for segment in result.segments if not is_known_hallucination(segment.text))
    removed = len(result.segments) - len(kept)
    return (replace(result, segments=kept) if removed else result), removed


def _collapse_loops(result: WindowTranscript) -> WindowTranscript:
    segments: list[ASRSegment] = []
    for segment in result.segments:
        words = [dict(word) for word in segment.words]
        while words:
            repetition = find_repetition([str(word.get("word", "")) for word in words])
            if repetition is None:
                break
            words = collapse_repetition(words, repetition)
        if segment.words:
            text = "".join(str(word.get("word", "")) for word in words).strip()
            end = max([segment.start] + [float(word["end"]) for word in words])
            segments.append(ASRSegment(segment.start, end, text, tuple(words)))
        else:
            segments.append(segment)
    return replace(result, segments=tuple(segments))


def _to_domain(decoded: Sequence[_Window]) -> list[Segment]:
    output: list[Segment] = []
    for item in decoded:
        for segment in item.result.segments:
            text = segment.text.strip()
            if not text:
                continue
            words = tuple(
                WordToken(
                    float(word["start"]),
                    max(float(word["start"]), float(word["end"])),
                    str(word.get("word", "")),
                    word.get("probability"),
                )
                for word in segment.words
            )
            probabilities = [word.probability for word in words if word.probability is not None]
            output.append(
                Segment(
                    segment.start,
                    max(segment.start, segment.end),
                    text,
                    confidence=(sum(probabilities) / len(probabilities)) if probabilities else None,
                    words=words,
                    flags=tuple(item.flags),
                )
            )
    output.sort(key=lambda segment: segment.start)
    return output


__all__ = ["PipelineRequest", "TranscriptionPipeline"]
