"""Mesure simple du DER à partir d'un RTTM de référence et d'un JSON produit.

Usage:
    python scripts/evaluate_diarization.py reference.rttm resultat.json

Le JSON peut être une liste de segments ou un objet contenant ``segments``.
Les labels de locuteurs sont remappés automatiquement, car SPEAKER_00 n'est
pas censé avoir le même nom dans la référence et dans l'hypothèse.
"""

from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path


def read_rttm(path: Path) -> list[tuple[float, float, str]]:
    turns = []
    for line in path.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) >= 8 and fields[0].upper() == "SPEAKER":
            start, duration = float(fields[3]), float(fields[4])
            turns.append((start, start + duration, fields[7]))
    return turns


def read_json_turns(path: Path) -> list[tuple[float, float, str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = payload.get("segments", []) if isinstance(payload, dict) else payload
    return [
        (float(item["start"]), float(item["end"]), str(item.get("speaker_id") or item["speaker"]))
        for item in items
        if item.get("speaker_id") or item.get("speaker")
    ]


def der(reference, hypothesis, frame=0.1, collar=0.25):
    if not reference:
        raise ValueError("La référence RTTM ne contient aucun tour de parole")
    end = max(max(turn[1] for turn in reference), max((turn[1] for turn in hypothesis), default=0.0))
    ref_labels, hyp_labels = [], []
    for index in range(int(end / frame) + 1):
        time = (index + 0.5) * frame
        ref = next((speaker for start, stop, speaker in reference if start <= time < stop), None)
        # Le collar retire les frontières de référence, souvent imprécises de
        # quelques centaines de millisecondes.
        if ref is not None and any(abs(time - boundary) < collar for turn in reference for boundary in turn[:2]):
            ref = None
        hyp = next((speaker for start, stop, speaker in hypothesis if start <= time < stop), None)
        ref_labels.append(ref)
        hyp_labels.append(hyp)

    ref_speakers = sorted({speaker for speaker in ref_labels if speaker is not None})
    hyp_speakers = sorted({speaker for speaker in hyp_labels if speaker is not None})
    best_confusion = float("inf")
    for permutation in itertools.permutations(ref_speakers, min(len(ref_speakers), len(hyp_speakers))):
        mapping = dict(zip(hyp_speakers, permutation))
        confusion = sum(
            ref is not None and hyp is not None and mapping.get(hyp, hyp) != ref
            for ref, hyp in zip(ref_labels, hyp_labels)
        )
        best_confusion = min(best_confusion, confusion)
    miss = sum(ref is not None and hyp is None for ref, hyp in zip(ref_labels, hyp_labels))
    false_alarm = sum(ref is None and hyp is not None for ref, hyp in zip(ref_labels, hyp_labels))
    ref_speech = sum(ref is not None for ref in ref_labels)
    confusion = 0 if best_confusion == float("inf") else best_confusion
    return {
        "der": (miss + false_alarm + confusion) / max(1, ref_speech),
        "miss": miss / max(1, ref_speech),
        "false_alarm": false_alarm / max(1, ref_speech),
        "confusion": confusion / max(1, ref_speech),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("hypothesis", type=Path)
    args = parser.parse_args()
    result = der(read_rttm(args.reference), read_json_turns(args.hypothesis))
    print("DER: {der:.2%} (manque: {miss:.2%}, faux positif: {false_alarm:.2%}, confusion: {confusion:.2%})".format(**result))


if __name__ == "__main__":
    main()
