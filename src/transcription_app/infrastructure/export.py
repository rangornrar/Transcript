"""Exports sûrs, atomiques et UTF-8."""

import csv
import json
from pathlib import Path
from .models import Segment


def _json_scalar(value: object) -> object:
    """Convertit les scalaires NumPy/Torch avant un export JSON."""
    item = getattr(value, "item", None)
    if callable(item):
        return item()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def timestamp(seconds: float, comma: bool = True) -> str:
    ms = max(0, int(round(seconds * 1000)))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{',' if comma else '.'}{ms:03d}"


def safe_stem(source: Path) -> str:
    cleaned = "".join(c if c.isalnum() or c in " _-." else "_" for c in source.stem).strip(" .")
    return cleaned or "transcription"


def export_segments(
    segments: list[Segment],
    source: Path,
    output_dir: Path,
    fmt: str,
    *,
    name_suffix: str = "",
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    extension = "md" if fmt in {"md", "report"} else fmt
    suffix = name_suffix or ("__compte-rendu" if fmt == "report" else "")
    path = output_dir / f"{safe_stem(source)}{suffix}.{extension}"
    if path.exists():
        index = 2
        while (
            candidate := output_dir / f"{safe_stem(source)}{suffix}_{index}.{extension}"
        ).exists():
            index += 1
        path = candidate
    if fmt == "json":
        content = json.dumps(
            [s.to_dict() for s in segments],
            ensure_ascii=False,
            indent=2,
            default=_json_scalar,
        )
    elif fmt == "csv":
        rows = [["start", "end", "speaker", "text"]] + [
            [s.start, s.end, s.speaker or "", s.text] for s in segments
        ]
        import io

        buffer = io.StringIO()
        csv.writer(buffer).writerows(rows)
        content = buffer.getvalue()
    elif fmt in {"md", "report"}:
        paragraphs = "\n\n".join(
            (f"### {s.speaker}\n" if s.speaker else "") + s.text for s in segments
        )
        if fmt == "report":
            decisions = [
                s.text
                for s in segments
                if any(
                    word in s.text.lower() for word in ("décide", "décision", "valide", "retenu")
                )
            ]
            actions = [
                s.text
                for s in segments
                if any(
                    word in s.text.lower()
                    for word in ("il faut", "action", "à faire", "todo", "je vais")
                )
            ]
            content = (
                "# Compte-rendu\n\n> Document généré automatiquement. Les éléments ci-dessous doivent être vérifiés.\n\n## Transcription\n\n"
                + paragraphs
                + "\n\n## Décisions candidates\n\n"
                + "\n".join(f"- {item}" for item in decisions or ["Aucune détectée"])
                + "\n\n## Actions candidates\n\n"
                + "\n".join(f"- {item}" for item in actions or ["Aucune détectée"])
            )
        else:
            content = "# Transcription\n\n" + paragraphs
    elif fmt in {"srt", "vtt"}:
        blocks = ["WEBVTT", ""] if fmt == "vtt" else []
        for i, s in enumerate(segments, 1):
            label = f"{s.speaker} — " if s.speaker else ""
            blocks.extend(
                ([str(i)] if fmt == "srt" else [])
                + [
                    f"{timestamp(s.start, fmt == 'srt')} --> {timestamp(s.end, fmt == 'srt')}",
                    label + s.text,
                    "",
                ]
            )
        content = "\n".join(blocks)
    else:
        content = "\n\n".join(
            (f"[{timestamp(s.start)[:-1]}] {s.speaker}\n" if s.speaker else "") + s.text
            for s in segments
        )
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(content, encoding="utf-8", newline="\n")
    temp.replace(path)
    return path
