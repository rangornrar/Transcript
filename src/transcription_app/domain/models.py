"""Objets métier sans dépendance à l'interface graphique."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
from pathlib import Path
from typing import Any
import time
import uuid


class JobStatus(str, Enum):
    QUEUED = "En attente"
    PREPARING = "Préparation"
    TRANSCRIBING = "Transcription"
    DIARIZING = "Diarisation"
    EXPORTING = "Export"
    COMPLETED = "Terminé"
    PAUSED = "Suspendu"
    CANCELLED = "Annulé"
    ERROR = "Erreur"


@dataclass
class WordToken:
    start: float
    end: float
    text: str
    probability: float | None = None

    @classmethod
    def from_dict(cls, payload: dict[str, Any] | "WordToken") -> "WordToken":
        if isinstance(payload, cls):
            return cls(payload.start, payload.end, payload.text, payload.probability)
        return cls(
            start=float(payload.get("start", 0.0)),
            end=float(payload.get("end", payload.get("start", 0.0))),
            text=str(payload.get("text", payload.get("word", ""))),
            probability=payload.get("probability"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "end": self.end,
            "text": self.text,
            "probability": self.probability,
        }


@dataclass
class Segment:
    start: float
    end: float
    text: str
    speaker: str | None = None
    speaker_id: str | None = None
    confidence: float | None = None
    confidence_reasons: list[str] = field(default_factory=list)
    uncertain: bool = False
    alternatives: list[str] = field(default_factory=list)
    speaker_confidence: float | None = None
    speaker_uncertain: bool = False
    source_channel: int | None = None
    manually_edited: bool = False
    words: list[WordToken] = field(default_factory=list)

    def __post_init__(self) -> None:
        if (
            not math.isfinite(self.start)
            or not math.isfinite(self.end)
            or self.start < 0
            or self.end < self.start
        ):
            raise ValueError("Les horodatages du segment sont invalides")

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "end": self.end,
            "text": self.text,
            "speaker": self.speaker,
            "speaker_id": self.speaker_id,
            "confidence": self.confidence,
            "confidence_reasons": self.confidence_reasons,
            "uncertain": self.uncertain,
            "alternatives": self.alternatives,
            "speaker_confidence": self.speaker_confidence,
            "speaker_uncertain": self.speaker_uncertain,
            "source_channel": self.source_channel,
            "manually_edited": self.manually_edited,
            "words": [word.to_dict() for word in self.words],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "Segment":
        speaker = payload.get("speaker")
        start = float(payload.get("start", 0.0))
        end = float(payload.get("end", start))

        # Des projets créés par des versions antérieures peuvent contenir un
        # segment tronqué dont la fin précède le début.  Le conserver avec une
        # durée nulle permet d'afficher et d'exporter le reste de l'historique
        # sans empêcher l'application de démarrer.
        if not math.isfinite(start) or start < 0:
            start = 0.0
        if not math.isfinite(end) or end < start:
            end = start

        return cls(
            start=start,
            end=end,
            text=str(payload.get("text", "")),
            speaker=speaker,
            speaker_id=payload.get("speaker_id") or speaker,
            confidence=payload.get("confidence"),
            confidence_reasons=list(payload.get("confidence_reasons", [])),
            uncertain=bool(payload.get("uncertain", False)),
            alternatives=list(payload.get("alternatives", [])),
            speaker_confidence=payload.get("speaker_confidence"),
            speaker_uncertain=bool(payload.get("speaker_uncertain", False)),
            source_channel=payload.get("source_channel"),
            manually_edited=bool(payload.get("manually_edited", False)),
            words=[WordToken.from_dict(item) for item in payload.get("words", [])],
        )


@dataclass
class Speaker:
    key: str
    name: str | None = None
    color: str = "#6C8CFF"
    confidence: float | None = None

    @property
    def label(self) -> str:
        return self.name or self.key


@dataclass
class TranscriptionJob:
    source: Path
    engine: str = "auto"
    model: str = "large-v3"
    language: str = "auto"
    diarization: bool = False
    speaker_count: str = "Auto"
    preset: str = "Precision"
    audio_enhancement_mode: str = "Auto (prudent)"
    resume_enabled: bool = True
    vocabulary: list[str] = field(default_factory=list)
    context: str = ""
    participants: list[str] = field(default_factory=list)
    second_pass_enabled: bool = True
    stereo_mode: str = "Auto"
    output_dir: str = ""
    exports: list[str] = field(default_factory=lambda: ["txt", "json", "srt"])
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: JobStatus = JobStatus.QUEUED
    progress: float = 0.0
    stage: str = "En attente"
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    segments: list[Segment] = field(default_factory=list)
    raw_segments: list[Segment] = field(default_factory=list)
    output_paths: list[str] = field(default_factory=list)
    runtime_device: str = ""
    audio_analysis: dict[str, Any] = field(default_factory=dict)
    channel_mode: str = "Mono"
    refinement_complete: bool = False

    @property
    def display_name(self) -> str:
        return self.source.name

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": str(self.source),
            "engine": self.engine,
            "model": self.model,
            "language": self.language,
            "diarization": self.diarization,
            "speaker_count": self.speaker_count,
            "preset": self.preset,
            "audio_enhancement_mode": self.audio_enhancement_mode,
            "resume_enabled": self.resume_enabled,
            "vocabulary": self.vocabulary,
            "context": self.context,
            "participants": self.participants,
            "second_pass_enabled": self.second_pass_enabled,
            "stereo_mode": self.stereo_mode,
            "output_dir": self.output_dir,
            "exports": self.exports,
            "status": self.status.value,
            "progress": self.progress,
            "stage": self.stage,
            "error": self.error,
            "created_at": self.created_at,
            "segments": [s.to_dict() for s in self.segments],
            "raw_segments": [s.to_dict() for s in self.raw_segments],
            "output_paths": self.output_paths,
            "runtime_device": self.runtime_device,
            "audio_analysis": self.audio_analysis,
            "channel_mode": self.channel_mode,
            "refinement_complete": self.refinement_complete,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "TranscriptionJob":
        status_value = str(payload.get("status", JobStatus.QUEUED.value))
        try:
            status = JobStatus(status_value)
        except ValueError:
            status = JobStatus.ERROR
        return cls(
            source=Path(str(payload.get("source", ""))),
            engine=str(payload.get("engine", "auto")),
            model=str(payload.get("model", "base")),
            language=str(payload.get("language", "auto")),
            diarization=bool(payload.get("diarization", False)),
            speaker_count=str(payload.get("speaker_count", "Auto")),
            preset=str(payload.get("preset", "Precision")),
            audio_enhancement_mode=str(payload.get("audio_enhancement_mode", "Auto (prudent)")),
            resume_enabled=bool(payload.get("resume_enabled", True)),
            vocabulary=list(payload.get("vocabulary", [])),
            context=str(payload.get("context", "")),
            participants=list(payload.get("participants", [])),
            second_pass_enabled=bool(payload.get("second_pass_enabled", True)),
            stereo_mode=str(payload.get("stereo_mode", "Auto")),
            output_dir=str(payload.get("output_dir", "")),
            exports=list(payload.get("exports", ["txt", "json", "srt"])),
            id=str(payload.get("id") or uuid.uuid4().hex[:12]),
            status=status,
            progress=float(payload.get("progress", 0.0)),
            stage=str(payload.get("stage", status.value)),
            error=payload.get("error"),
            created_at=float(payload.get("created_at", time.time())),
            segments=[Segment.from_dict(item) for item in payload.get("segments", [])],
            raw_segments=[Segment.from_dict(item) for item in payload.get("raw_segments", [])],
            output_paths=list(payload.get("output_paths", [])),
            runtime_device=str(payload.get("runtime_device", "")),
            audio_analysis=dict(payload.get("audio_analysis", {})),
            channel_mode=str(payload.get("channel_mode", "Mono")),
            refinement_complete=bool(payload.get("refinement_complete", False)),
        )
