"""Détection de la parole et découpage en fenêtres Whisper d'au plus 30 secondes.

Whisper n'a été entraîné que sur des extraits de 30 secondes. Lui donner une
heure d'audio d'un bloc le force à enchaîner ses propres fenêtres glissantes, et
c'est dans ces enchaînements, surtout au-dessus des silences, que naissent les
boucles et les « Sous-titrage ST' 501 ». On localise donc d'abord la parole
(Silero VAD, livré avec faster-whisper et exécuté sur CPU via ONNX), puis on
regroupe les passages voisins en fenêtres décodées indépendamment.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np


SAMPLE_RATE = 16_000


@dataclass(frozen=True, slots=True)
class SpeechRegion:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass(frozen=True, slots=True)
class DecodeWindow:
    start: float
    end: float
    regions: tuple[SpeechRegion, ...]

    @property
    def duration(self) -> float:
        return self.end - self.start


def detect_speech(
    audio: np.ndarray,
    *,
    threshold: float = 0.4,
    min_silence_ms: int = 600,
    speech_pad_ms: int = 250,
    max_region_seconds: float = 27.0,
) -> list[SpeechRegion]:
    """Retourne les passages de parole. Seuil volontairement bas : rater de la
    parole coûte plus cher que décoder un peu de bruit."""

    if audio.size == 0:
        return []
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
    except ImportError:
        return energy_speech_regions(audio)
    options = VadOptions(
        threshold=threshold,
        min_speech_duration_ms=150,
        max_speech_duration_s=max_region_seconds,
        min_silence_duration_ms=min_silence_ms,
        speech_pad_ms=speech_pad_ms,
    )
    stamps = get_speech_timestamps(audio.astype(np.float32, copy=False), options)
    total = audio.size / SAMPLE_RATE
    regions = [
        SpeechRegion(max(0.0, item["start"] / SAMPLE_RATE), min(total, item["end"] / SAMPLE_RATE))
        for item in stamps
        if item["end"] > item["start"]
    ]
    # Filet de sécurité : si Silero ne reconnaît presque rien alors que le signal
    # est manifestement actif (enregistrement atypique), on ne jette pas l'audio.
    energy = energy_speech_regions(audio, max_region_seconds=max_region_seconds)
    silero_total = sum(region.duration for region in regions)
    energy_total = sum(region.duration for region in energy)
    if energy_total > 5.0 and silero_total < 0.2 * energy_total:
        return split_long_regions(merge_overlapping([*regions, *energy]), max_region_seconds)
    return regions


def energy_speech_regions(
    audio: np.ndarray,
    *,
    frame_seconds: float = 0.03,
    min_silence: float = 0.6,
    pad: float = 0.25,
    max_region_seconds: float = 27.0,
) -> list[SpeechRegion]:
    """Repli sans dépendance : seuil d'énergie adaptatif au bruit de fond."""

    frame = max(1, int(frame_seconds * SAMPLE_RATE))
    count = audio.size // frame
    if count == 0:
        return []
    frames = audio[: count * frame].reshape(count, frame).astype(np.float64)
    rms = np.sqrt(np.mean(frames**2, axis=1)) + 1e-9
    db = 20 * np.log10(rms)
    noise = float(np.percentile(db, 15))
    voiced = db > max(noise + 8.0, -55.0)
    regions: list[SpeechRegion] = []
    start: int | None = None
    silence = 0
    min_silence_frames = int(min_silence / frame_seconds)
    for index, flag in enumerate(voiced):
        if flag:
            if start is None:
                start = index
            silence = 0
        elif start is not None:
            silence += 1
            if silence >= min_silence_frames:
                regions.append(SpeechRegion(start * frame_seconds, (index - silence + 1) * frame_seconds))
                start = None
                silence = 0
    if start is not None:
        regions.append(SpeechRegion(start * frame_seconds, count * frame_seconds))
    total = audio.size / SAMPLE_RATE
    padded = [
        SpeechRegion(max(0.0, region.start - pad), min(total, region.end + pad))
        for region in regions
        if region.duration >= 0.15
    ]
    return split_long_regions(merge_overlapping(padded), max_region_seconds)


def merge_overlapping(regions: Sequence[SpeechRegion]) -> list[SpeechRegion]:
    merged: list[SpeechRegion] = []
    for region in sorted(regions, key=lambda item: item.start):
        if merged and region.start <= merged[-1].end:
            merged[-1] = SpeechRegion(merged[-1].start, max(merged[-1].end, region.end))
        else:
            merged.append(region)
    return merged


def split_long_regions(regions: Sequence[SpeechRegion], max_seconds: float) -> list[SpeechRegion]:
    output: list[SpeechRegion] = []
    for region in regions:
        cursor = region.start
        while region.end - cursor > max_seconds:
            output.append(SpeechRegion(cursor, cursor + max_seconds))
            cursor += max_seconds
        output.append(SpeechRegion(cursor, region.end))
    return output


def pack_windows(
    regions: Sequence[SpeechRegion],
    *,
    max_seconds: float = 28.0,
    max_gap: float = 2.0,
) -> list[DecodeWindow]:
    """Regroupe les passages consécutifs tant que la fenêtre reste sous 30 s.

    Un silence plus long que ``max_gap`` ferme la fenêtre : Whisper hallucine
    surtout lorsqu'il doit « remplir » un long blanc au milieu d'un extrait.
    """

    windows: list[DecodeWindow] = []
    current: list[SpeechRegion] = []
    for region in split_long_regions(merge_overlapping(regions), max_seconds):
        if current:
            gap = region.start - current[-1].end
            span = region.end - current[0].start
            if gap <= max_gap and span <= max_seconds:
                current.append(region)
                continue
            windows.append(DecodeWindow(current[0].start, current[-1].end, tuple(current)))
        current = [region]
    if current:
        windows.append(DecodeWindow(current[0].start, current[-1].end, tuple(current)))
    return windows


def coverage(windows: Sequence[DecodeWindow]) -> float:
    return float(sum(window.duration for window in windows))


__all__ = [
    "DecodeWindow",
    "SAMPLE_RATE",
    "SpeechRegion",
    "coverage",
    "detect_speech",
    "energy_speech_regions",
    "merge_overlapping",
    "pack_windows",
    "split_long_regions",
]
