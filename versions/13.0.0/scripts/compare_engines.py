"""Banc d'essai : compare les moteurs de transcription et de séparation des voix.

Méthode conseillée (une seule fois, environ 20 minutes de relecture) :

1. Créer un extrait représentatif de 10 minutes :
       python scripts\\compare_engines.py "D:\\audio\\reunion.WAV" --extrait 10:00-20:00 --seulement-extrait
2. Transcrire cet extrait dans l'application, puis le corriger parfaitement dans
   « Résultats » (texte et intervenants) et cliquer « Enregistrer et exporter ».
   Un fichier ``…__reference.json`` est créé à côté de l'extrait.
3. Lancer la comparaison :
       python scripts\\compare_engines.py "D:\\audio\\reunion__extrait_0600-1200.wav" ^
           --reference "D:\\audio\\reunion__extrait_0600-1200__reference.json"

Le rapport (HTML + textes) est écrit dans un dossier ``…__comparaison``.
Sans référence, le script compare quand même la durée, les boucles et la
couverture de la parole, et produit les textes côte à côte.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
import html
import json
from pathlib import Path
import os
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
sys.path.insert(0, str(ROOT / "src"))

from transcript_v13.application.controller import ApplicationController  # noqa: E402
from transcript_v13.infrastructure.asr import create_engine  # noqa: E402
from transcript_v13.infrastructure.audio import cleanup_prepared, load_pcm16_wav, prepare_full_audio  # noqa: E402
from transcript_v13.infrastructure.decoding import profile_for  # noqa: E402
from transcript_v13.infrastructure.diarization import DiarizationRequest, create_diarizer  # noqa: E402
from transcript_v13.infrastructure.metrics import (  # noqa: E402
    diarization_errors,
    turns_from_segments,
    word_errors,
)
from transcript_v13.infrastructure.pipeline import TranscriptionPipeline, _to_domain  # noqa: E402
from transcript_v13.infrastructure.speaker_alignment import align, default_speaker_name, renumber_speakers  # noqa: E402
from transcript_v13.infrastructure.vad import coverage, detect_speech, pack_windows  # noqa: E402
from transcript_v13.paths import resolve_paths  # noqa: E402


def parse_clock(value: str) -> float:
    parts = [float(item) for item in value.strip().split(":")]
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + part
    return seconds


def make_excerpt(source: Path, spec: str) -> Path:
    start_text, end_text = spec.split("-", 1)
    start, end = parse_clock(start_text), parse_clock(end_text)
    if end <= start:
        raise SystemExit("--extrait : la fin doit suivre le début (ex. 10:00-20:00)")
    tag = f"{int(start // 60):02d}{int(start % 60):02d}-{int(end // 60):02d}{int(end % 60):02d}"
    output = source.with_name(f"{source.stem}__extrait_{tag}.wav")
    subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", str(source),
         "-t", f"{end - start:.3f}", "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-y", str(output)],
        check=True,
    )
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--reference", type=Path, help="…__reference.json exporté par l'éditeur")
    parser.add_argument("--extrait", help="Découpe d'abord un extrait, ex. 10:00-20:00")
    parser.add_argument("--seulement-extrait", action="store_true", help="Crée l'extrait puis s'arrête")
    parser.add_argument(
        "--moteurs",
        default="openai-whisper:large-v3,faster-whisper:large-v3",
        help="Liste moteur:modèle séparée par des virgules",
    )
    parser.add_argument("--voix", default="pyannote,classique", help="pyannote, classique ou aucun")
    parser.add_argument("--profil", default="prudent")
    parser.add_argument("--langue", default="fr")
    parser.add_argument("--nb-voix", type=int, default=None)
    args = parser.parse_args()

    audio = args.audio.resolve()
    if args.extrait:
        audio = make_excerpt(audio, args.extrait)
        print(f"Extrait créé : {audio}")
        if args.seulement_extrait:
            print("Transcrivez et corrigez cet extrait dans l'application, puis relancez avec --reference.")
            return 0

    reference = json.loads(args.reference.read_text(encoding="utf-8")) if args.reference else None
    controller = ApplicationController(resolve_paths())
    base = controller.worker_settings()
    output_dir = audio.with_name(f"{audio.stem}__comparaison")
    output_dir.mkdir(exist_ok=True)

    prepared = prepare_full_audio(audio, workspace=controller.paths.temp_dir, enhancement=controller.config.enhancement)
    try:
        raw_audio = load_pcm16_wav(prepared.raw_path)
        asr_audio = load_pcm16_wav(prepared.asr_path)
        profile = profile_for(args.profil).with_context(
            vocabulary=controller.config.vocabulary,
            participants=controller.config.participants,
            context=controller.config.context,
        )
        windows = pack_windows(detect_speech(raw_audio), max_seconds=profile.window_seconds, max_gap=profile.window_max_gap)
        print(f"Durée {prepared.duration / 60:.1f} min · {len(windows)} fenêtres de parole")

        transcripts: dict[str, dict] = {}
        for spec in [item.strip() for item in args.moteurs.split(",") if item.strip()]:
            backend, _, model = spec.partition(":")
            settings = replace(base.asr, backend=backend, model=model or "large-v3", allow_openai_fallback=False)
            print(f"\n▶ Transcription : {backend} {settings.model}")
            started = time.monotonic()
            selection = create_engine(settings)
            loaded = time.monotonic() - started
            pipeline = TranscriptionPipeline(
                selection.engine, backend=backend, device=selection.device,
                workspace=controller.paths.temp_dir, pyannote_dir=Path(str(base.pyannote_dir)),
            )
            metadata: dict = {}
            started = time.monotonic()
            decoded = pipeline._decode_all(
                asr_audio, windows, args.langue, profile,
                lambda _s, value, detail: print(f"\r   {value * 100:5.1f} % {detail:<30}", end=""),
                lambda: False, metadata,
            )
            elapsed = time.monotonic() - started
            print()
            raw_segments = _to_domain(decoded)
            transcripts[spec] = {
                "segments": raw_segments,
                "seconds": elapsed,
                "load_seconds": loaded,
                "device": selection.device,
                "covered": coverage([item.window for item in decoded if item.result.segments]),
                **metadata,
            }
            selection.engine.unload()
            del selection, pipeline

        diarizations: dict[str, object] = {}
        for backend in [item.strip() for item in args.voix.split(",") if item.strip() and item.strip() != "aucun"]:
            diarizer = create_diarizer(backend, model_dir=Path(str(base.pyannote_dir)), device=base.diarization_device)
            ok, reason = diarizer.available()
            if not ok:
                print(f"\n✖ Séparation des voix {backend} indisponible : {reason}")
                continue
            print(f"\n▶ Séparation des voix : {backend}")
            started = time.monotonic()
            output = diarizer.run(raw_audio, DiarizationRequest(args.nb_voix))
            diarizations[backend] = (output, time.monotonic() - started)
            diarizer.unload()

        rows = []
        reference_text = " ".join(item["text"] for item in reference["segments"]) if reference else ""
        reference_turns = turns_from_segments(reference["segments"]) if reference else []
        for spec, data in transcripts.items():
            hypothesis_text = " ".join(segment.text for segment in data["segments"])
            errors = word_errors(reference_text, hypothesis_text) if reference else None
            for backend, value in (diarizations or {"aucun": None}).items():
                if value is None:
                    final = align(data["segments"], ())
                    der = None
                    diar_seconds = 0.0
                else:
                    output, diar_seconds = value
                    final, _mapping = renumber_speakers(align(data["segments"], output.turns))
                    final = [replace(item, speaker_name=default_speaker_name(item.speaker_id)) for item in final]
                    der = (
                        diarization_errors(reference_turns, turns_from_segments([item.to_dict() for item in final]))
                        if reference_turns
                        else None
                    )
                name = f"{spec.replace(':', '-')}__{backend}"
                lines = [
                    f"[{int(item.start // 60):02d}:{int(item.start % 60):02d}] {item.speaker_name or ''}\n{item.text}"
                    for item in final
                ]
                (output_dir / f"{name}.txt").write_text("\n\n".join(lines), encoding="utf-8")
                rows.append(
                    {
                        "config": f"{spec} + {backend}",
                        "wer": errors.wer if errors else None,
                        "der": der.der if der else None,
                        "confusion": der.confusion if der else None,
                        "asr_seconds": data["seconds"],
                        "diar_seconds": diar_seconds,
                        "loops": data.get("loop_windows", 0),
                        "covered": data["covered"],
                        "speakers": len({item.speaker_id for item in final if item.speaker_id}),
                        "file": f"{name}.txt",
                    }
                )
        write_report(output_dir / "rapport.html", audio, prepared.duration, rows, reference is not None)
        print("\nRésultats :")
        for row in rows:
            wer = f"WER {row['wer'] * 100:5.1f} %" if row["wer"] is not None else "WER  —   "
            der = f"DER {row['der'] * 100:5.1f} %" if row["der"] is not None else "DER  —   "
            print(f"  {row['config']:<50} {wer}  {der}  ASR {row['asr_seconds']:6.0f} s  voix {row['speakers']}")
        print(f"\nRapport : {output_dir / 'rapport.html'}")
    finally:
        cleanup_prepared(prepared, controller.paths.temp_dir)
    return 0


def write_report(path: Path, audio: Path, duration: float, rows: list[dict], has_reference: bool) -> None:
    def pct(value: float | None) -> str:
        return "—" if value is None else f"{value * 100:.1f} %"

    body = "".join(
        "<tr>"
        f"<td>{html.escape(row['config'])}</td><td>{pct(row['wer'])}</td><td>{pct(row['der'])}</td>"
        f"<td>{pct(row['confusion'])}</td><td>{row['asr_seconds']:.0f} s</td><td>{row['diar_seconds']:.0f} s</td>"
        f"<td>{row['loops']}</td><td>{row['speakers']}</td>"
        f"<td><a href=\"{html.escape(row['file'])}\">texte</a></td></tr>"
        for row in sorted(rows, key=lambda r: (r["wer"] if r["wer"] is not None else 9, r["der"] if r["der"] is not None else 9))
    )
    note = (
        "WER : part de mots erronés par rapport à la référence corrigée. DER : part du temps de parole mal attribué "
        "(manqué, en trop ou au mauvais intervenant). Plus c'est bas, mieux c'est."
        if has_reference
        else "Aucune référence fournie : comparez les textes à l'écoute. Corrigez un extrait dans l'éditeur pour obtenir WER et DER."
    )
    path.write_text(
        f"""<!DOCTYPE html><html lang="fr"><meta charset="utf-8"><title>Comparaison — {html.escape(audio.name)}</title>
<style>body{{font-family:Segoe UI,system-ui,sans-serif;margin:32px;color:#102A43}}table{{border-collapse:collapse}}
td,th{{padding:8px 14px;border-bottom:1px solid #DCE4EB;text-align:left}}th{{background:#F2F6F9}}p{{color:#60748A;max-width:760px}}</style>
<h1>Comparaison — {html.escape(audio.name)}</h1><p>Durée : {duration / 60:.1f} min. {html.escape(note)}</p>
<table><tr><th>Configuration</th><th>WER</th><th>DER</th><th>dont confusion</th><th>Transcription</th><th>Voix</th>
<th>Boucles</th><th>Intervenants</th><th></th></tr>{body}</table></html>""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    raise SystemExit(main())
