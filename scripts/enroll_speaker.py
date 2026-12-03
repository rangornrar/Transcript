"""Enrôle un locuteur à partir d'un fichier audio."""

from __future__ import annotations

import argparse
from pathlib import Path

from transcription_app.infrastructure.diarization import LocalSpeakerDiarizer
from transcription_app.infrastructure.speaker_profiles import SpeakerProfileStore


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="Nom stable du locuteur")
    parser.add_argument("audio", type=Path, help="Audio contenant principalement ce locuteur")
    parser.add_argument("--store", type=Path, default=Path(".transcript/speaker_profiles.json"))
    args = parser.parse_args()
    waveform, sample_rate = LocalSpeakerDiarizer._load_audio(args.audio)
    from resemblyzer import VoiceEncoder

    embedding = VoiceEncoder(device="cpu").embed_utterance(waveform)
    store = SpeakerProfileStore(args.store)
    profiles = store.load()
    profiles[args.name] = [float(value) for value in embedding]
    store.save(profiles)
    print(f"Profil enregistré : {args.name} ({sample_rate} Hz)")


if __name__ == "__main__":
    main()
