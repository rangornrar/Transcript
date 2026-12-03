"""Modèles métier indépendants de l'interface et des moteurs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
import math
from pathlib import Path
from typing import Any
import time
import uuid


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
    audio_enhancement: str = "auto-prudent"
    stereo_mode: str = "auto"
    exports: tuple[str, ...] = ("txt",)
    output_dir: Path | None = None
    vocabulary: tuple[str, ...] = ()
    context: str = ""
    participants: tuple[str, ...] = ()
    requires_language_confirmation: bool = False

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
            audio_enhancement=str(payload.get("audio_enhancement", "auto-prudent")),
            stereo_mode=str(payload.get("stereo_mode", "auto")),
            exports=tuple(payload.get("exports", ("txt",))),
            output_dir=Path(payload["output_dir"]) if payload.get("output_dir") else None,
            vocabulary=tuple(payload.get("vocabulary", ())),
            context=str(payload.get("context", "")),
            participants=tuple(payload.get("participants", ())),
            requires_language_confirmation=bool(
                payload.get("requires_language_confirmation", False)
            ),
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

    def __post_init__(self) -> None:
        _validate_times(self.start, self.end)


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
