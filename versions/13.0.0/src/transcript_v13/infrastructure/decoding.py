"""Profils de décodage Whisper partagés par les deux moteurs.

Le profil « prudent » privilégie l'exactitude : recherche en faisceau large,
relance à température croissante quand le décodage échoue, et surtout aucun
conditionnement sur le texte précédent. Avec Whisper, ce conditionnement est la
première cause des boucles de répétition sur les enregistrements longs ; la
continuité est assurée à la place par un prompt fixe (vocabulaire, participants,
contexte) et par des fenêtres de parole d'au plus 30 secondes issues du VAD.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any


PROFILE_NAMES = ("prudent", "equilibre", "rapide")
PROFILE_LABELS = {
    "prudent": "Prudent — qualité maximale",
    "equilibre": "Équilibré",
    "rapide": "Rapide — brouillon",
}


@dataclass(frozen=True, slots=True)
class DecodingProfile:
    name: str = "prudent"
    beam_size: int = 5
    best_of: int = 5
    patience: float = 1.0
    temperatures: tuple[float, ...] = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)
    compression_ratio_threshold: float = 2.4
    log_prob_threshold: float = -1.0
    no_speech_threshold: float = 0.6
    condition_on_previous_text: bool = False
    # Fenêtres VAD : durée maximale d'une fenêtre décodée et pause qui force
    # une nouvelle fenêtre.
    window_seconds: float = 28.0
    window_max_gap: float = 2.0
    # Seconde passe sur les fenêtres les moins sûres (0 = désactivée).
    second_pass_ratio: float = 0.25
    second_pass_beam: int = 8
    second_pass_threshold: float = 0.62
    # Nombre de relances si une boucle est détectée dans une fenêtre.
    loop_retries: int = 2
    vocabulary: tuple[str, ...] = ()
    participants: tuple[str, ...] = ()
    context: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.name not in PROFILE_NAMES:
            raise ValueError(f"profil inconnu : {self.name}")
        if self.beam_size < 1 or self.best_of < 1:
            raise ValueError("beam_size et best_of doivent être positifs")
        if not 5.0 <= self.window_seconds <= 30.0:
            raise ValueError("une fenêtre Whisper doit durer entre 5 et 30 secondes")
        if not 0.0 <= self.second_pass_ratio <= 1.0:
            raise ValueError("second_pass_ratio doit être compris entre 0 et 1")

    @property
    def prompt(self) -> str | None:
        """Prompt initial stable, jamais alimenté par le texte transcrit."""

        parts: list[str] = []
        context = self.context.strip()
        if context:
            parts.append(context.rstrip(".") + ".")
        names = [name.strip() for name in self.participants if name.strip()]
        if names:
            parts.append("Participants : " + ", ".join(dict.fromkeys(names)) + ".")
        words = [word.strip() for word in self.vocabulary if word.strip()]
        if words:
            parts.append("Vocabulaire : " + ", ".join(dict.fromkeys(words)) + ".")
        if not parts:
            return None
        # Whisper ne lit qu'environ 224 jetons de prompt ; on borne la taille.
        return " ".join(parts)[:600]

    def with_context(
        self,
        *,
        vocabulary: tuple[str, ...] | list[str] = (),
        participants: tuple[str, ...] | list[str] = (),
        context: str = "",
    ) -> "DecodingProfile":
        return replace(
            self,
            vocabulary=tuple(vocabulary),
            participants=tuple(participants),
            context=context,
        )

    def for_retry(self, attempt: int) -> "DecodingProfile":
        """Variante plus exploratoire utilisée après une boucle détectée."""

        temperatures = tuple(t for t in self.temperatures if t >= 0.2 * attempt) or (1.0,)
        return replace(self, temperatures=temperatures, best_of=max(self.best_of, 5))

    def for_second_pass(self) -> "DecodingProfile":
        return replace(
            self,
            beam_size=max(self.beam_size, self.second_pass_beam),
            best_of=max(self.best_of, self.second_pass_beam),
            patience=max(self.patience, 1.5),
        )


def profile_for(name: str) -> DecodingProfile:
    normalized = (name or "prudent").strip().lower()
    normalized = {"précision": "prudent", "precision": "prudent", "équilibré": "equilibre"}.get(
        normalized, normalized
    )
    if normalized == "rapide":
        return DecodingProfile(
            name="rapide",
            beam_size=1,
            best_of=1,
            temperatures=(0.0, 0.4, 0.8),
            second_pass_ratio=0.0,
            loop_retries=1,
        )
    if normalized == "equilibre":
        return DecodingProfile(
            name="equilibre",
            beam_size=5,
            best_of=3,
            second_pass_ratio=0.1,
            loop_retries=1,
        )
    return DecodingProfile()


__all__ = ["DecodingProfile", "PROFILE_LABELS", "PROFILE_NAMES", "profile_for"]
