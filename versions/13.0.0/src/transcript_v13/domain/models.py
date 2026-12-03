"""Modèles métier indépendants de l'interface et des moteurs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
import math
from pathlib import Path
from typing import Any
import time
import uuid


FLAG_LOOP = "boucle corrigée — à vérifier"
FLAG_LOW_CONFIDENCE = "audio difficile"
FLAG_RETRY = "relu après boucle"
FLAG_SECOND_PASS = "seconde passe"
REVIEW_FLAGS = frozenset({FLAG_LOOP, FLAG_LOW_CONFIDENCE})


class Language(StrEnum):
    FRENCH = "fr"
    ENGLISH = "en"


class Engine(StrEnum):
    FASTER_WHISPER = "faster-whisper"
    OPENAI_WHISPER = "openai-whisper"


class JobStatus(StrEnum):
    QUEUED = "queued"
    PREPARING = "preparing"
    TRANSCRIBING = "transcribing"
    DIARIZING = "diarizing"
    EXPORTING = "exporting"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class JobSpec:
    source: Path
    language: Language
    engine: Engine = Engine.FASTER_WHISPER
    model: str = "large-v3-turbo"
    device: str = "auto"
    compute_type: str = "auto"
    diarization: bool = False
    word_timestamps: bool = True
    speaker_count: int | None = None
    second_pass: bool = True
    audio_enhancement: str = "prudent"
    stereo_mode: str = "auto"
    exports: tuple[str, ...] = ("txt",)
    output_dir: Path | None = None
    vocabulary: tuple[str, ...] = ()
    context: str = ""
    participants: tuple[str, ...] = ()
    requires_language_confirmation: bool = False
    profile: str = "prudent"
    diarization_backend: str = "pyannote"
    min_speakers: int | None = None
    max_speakers: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "source", Path(self.source))
        object.__setattr__(self, "language", Language(self.language))
        object.__setattr__(self, "engine", Engine(self.engine))
        object.__setattr__(self, "exports", tuple(self.exports))
        object.__setattr__(self, "vocabulary", tuple(self.vocabulary))
        object.__setattr__(self, "participants", tuple(self.participants))
        if self.output_dir is not None:
            object.__setattr__(self, "output_dir", Path(self.output_dir))
        if self.device not in {"auto", "cpu", "cuda"}:
            raise ValueError("Périphérique non pris en charge")
        if not self.model.strip():
            raise ValueError("Un modèle est obligatoire")
        if self.speaker_count is not None and not 1 <= self.speaker_count <= 10:
            raise ValueError("Le nombre de voix doit être compris entre 1 et 10")
        if not self.exports or "txt" not in self.exports:
            raise ValueError("TXT doit rester sélectionné")
        if self.diarization and not self.word_timestamps:
            raise ValueError("La diarisation exige les horodatages de mots")
        if self.profile not in {"prudent", "equilibre", "rapide"}:
            raise ValueError("Profil de décodage inconnu")
        if self.diarization_backend not in {"pyannote", "classique"}:
            raise ValueError("Moteur de diarisation inconnu")
        for bound in (self.min_speakers, self.max_speakers):
            if bound is not None and not 1 <= bound <= 10:
                raise ValueError("Les bornes de voix doivent être comprises entre 1 et 10")
        if self.min_speakers and self.max_speakers and self.min_speakers > self.max_speakers:
            raise ValueError("Le minimum de voix dépasse le maximum")

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["source"] = str(self.source)
        payload["output_dir"] = str(self.output_dir) if self.output_dir else None
        payload["language"] = self.language.value
        payload["engine"] = self.engine.value
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "JobSpec":
        return cls(
            source=Path(str(payload["source"])),
            language=Language(payload["language"]),
            engine=Engine(payload.get("engine", Engine.FASTER_WHISPER.value)),
            model=str(payload.get("model", "large-v3-turbo")),
            device=str(payload.get("device", "auto")),
            compute_type=str(payload.get("compute_type", "auto")),
            diarization=bool(payload.get("diarization", False)),
            word_timestamps=bool(payload.get("word_timestamps", True)),
            speaker_count=payload.get("speaker_count"),
            second_pass=bool(payload.get("second_pass", True)),
            audio_enhancement=str(payload.get("audio_enhancement", "prudent")),
            stereo_mode=str(payload.get("stereo_mode", "auto")),
            exports=tuple(payload.get("exports", ("txt",))),
            output_dir=Path(payload["output_dir"]) if payload.get("output_dir") else None,
            vocabulary=tuple(payload.get("vocabulary", ())),
            context=str(payload.get("context", "")),
            participants=tuple(payload.get("participants", ())),
            requires_language_confirmation=bool(
                payload.get("requires_language_confirmation", False)
            ),
            profile=str(payload.get("profile", "prudent")),
            diarization_backend=str(payload.get("diarization_backend", "pyannote")),
            min_speakers=payload.get("min_speakers"),
            max_speakers=payload.get("max_speakers"),
        )


@dataclass(frozen=True, slots=True)
class WordToken:
    start: float
    end: float
    text: str
    probability: float | None = None

    def __post_init__(self) -> None:
        _validate_times(self.start, self.end)


@dataclass(frozen=True, slots=True)
class Segment:
    start: float
    end: float
    text: str
    speaker_id: str | None = None
    speaker_name: str | None = None
    confidence: float | None = None
    words: tuple[WordToken, ...] = ()
    manually_edited: bool = False
    speaker_confidence: float | None = None
    flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_times(self.start, self.end)
        object.__setattr__(self, "flags", tuple(self.flags))

    @property
    def needs_review(self) -> bool:
        return bool(REVIEW_FLAGS.intersection(self.flags)) or (
            self.confidence is not None and self.confidence < 0.6
        ) or (self.speaker_confidence is not None and self.speaker_confidence < 0.5)

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "end": self.end,
            "text": self.text,
            "speaker_id": self.speaker_id,
            "speaker_name": self.speaker_name,
            "confidence": self.confidence,
            "speaker_confidence": self.speaker_confidence,
            "flags": list(self.flags),
            "manually_edited": self.manually_edited,
            "words": [
                {"start": w.start, "end": w.end, "text": w.text, "probability": w.probability}
                for w in self.words
            ],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "Segment":
        start = float(payload.get("start", 0.0))
        end = max(start, float(payload.get("end", start)))
        words = []
        for word in payload.get("words") or ():
            if word.get("start") is None or word.get("end") is None:
                continue
            word_start = max(0.0, float(word["start"]))
            words.append(
                WordToken(
                    word_start,
                    max(word_start, float(word["end"])),
                    str(word.get("text", word.get("word", ""))),
                    float(word["probability"]) if word.get("probability") is not None else None,
                )
            )
        return cls(
            start=start,
            end=end,
            text=str(payload.get("text", "")),
            speaker_id=payload.get("speaker_id"),
            speaker_name=payload.get("speaker_name"),
            confidence=payload.get("confidence"),
            words=tuple(words),
            manually_edited=bool(payload.get("manually_edited", False)),
            speaker_confidence=payload.get("speaker_confidence"),
            flags=tuple(payload.get("flags") or ()),
        )


@dataclass(slots=True)
class Job:
    spec: JobSpec
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: JobStatus = JobStatus.QUEUED
    progress: float = 0.0
    stage: str = "queued"
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if not 0.0 <= self.progress <= 1.0:
            raise ValueError("La progression doit être comprise entre 0 et 1")


def _validate_times(start: float, end: float) -> None:
    if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end < start:
        raise ValueError("Horodatages invalides")
