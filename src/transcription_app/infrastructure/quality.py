"""Réglages d'inférence orientés qualité, sans cacher les compromis."""

from dataclasses import dataclass, field


TemperatureSchedule = float | tuple[float, ...]


@dataclass(frozen=True)
class AccuracyProfile:
    name: str
    beam_size: int
    best_of: int
    condition_on_previous_text: bool
    vad_filter: bool
    word_timestamps: bool = True
    temperature: TemperatureSchedule = (0.0, 0.2, 0.4, 0.6, 0.8)
    vocabulary: list[str] = field(default_factory=list)
    context: str = ""
    participants: list[str] = field(default_factory=list)
    chunk_seconds: int = 300
    overlap_seconds: float = 1.5

    @property
    def prompt(self) -> str | None:
        words = [word.strip() for word in self.vocabulary if word.strip()]
        participants = [name.strip() for name in self.participants if name.strip()]
        parts = ["Transcription fidèle, sans ajouter de contenu."]
        if self.context.strip():
            parts.append(f"Contexte : {self.context.strip()}.")
        if participants:
            parts.append("Participants : " + ", ".join(dict.fromkeys(participants)) + ".")
        if words:
            parts.append("Termes attendus : " + ", ".join(dict.fromkeys(words)) + ".")
        return " ".join(parts) if len(parts) > 1 else None


def profile_for(
    name: str,
    vocabulary: list[str] | None = None,
    context: str = "",
    participants: list[str] | None = None,
) -> AccuracyProfile:
    vocabulary = vocabulary or []
    participants = participants or []
    profiles = {
        "Precision": AccuracyProfile(
            "Precision",
            8,
            5,
            True,
            True,
            vocabulary=vocabulary,
            context=context,
            participants=participants,
            chunk_seconds=300,
        ),
        "Équilibré": AccuracyProfile(
            "Équilibré",
            5,
            3,
            True,
            True,
            vocabulary=vocabulary,
            context=context,
            participants=participants,
            chunk_seconds=600,
        ),
        "Rapide": AccuracyProfile(
            "Rapide",
            3,
            1,
            False,
            True,
            vocabulary=vocabulary,
            context=context,
            participants=participants,
            chunk_seconds=900,
        ),
    }
    return profiles.get(name, profiles["Precision"])
