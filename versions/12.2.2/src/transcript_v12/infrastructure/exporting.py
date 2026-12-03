"""Canonical transcript exports for Transcript V12.

The module deliberately depends on no other V12 package so exports can be
tested and reused independently from the transcription engines and the UI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping
import csv
import os
import re
import tempfile


class ExportError(RuntimeError):
    """Base error raised when an export cannot be produced."""


class ExportDependencyError(ExportError):
    """A requested export needs an optional dependency that is unavailable."""


@dataclass(frozen=True, slots=True)
class TranscriptSegment:
    """One ordered passage in the canonical export representation."""

    start: float
    end: float
    text: str
    speaker: str | None = None

    def __post_init__(self) -> None:
        if self.start < 0:
            raise ValueError("segment start must be non-negative")
        if self.end < self.start:
            raise ValueError("segment end must not precede its start")


@dataclass(frozen=True, slots=True)
class TranscriptDocument:
    """Engine-independent content consumed by every V12 exporter."""

    title: str
    segments: tuple[TranscriptSegment, ...]
    source_name: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_segments(
        cls,
        title: str,
        segments: Iterable[TranscriptSegment],
        *,
        source_name: str = "",
        metadata: Mapping[str, Any] | None = None,
    ) -> "TranscriptDocument":
        return cls(title, tuple(segments), source_name, dict(metadata or {}))


def export_document(
    document: TranscriptDocument,
    output_dir: Path | str,
    format: str,
    *,
    stem: str | None = None,
) -> Path:
    """Export *document* atomically without replacing an existing result.

    A destination is reserved with exclusive creation before the temporary
    file is built. This keeps the usual ``name_2`` behaviour race-safe and
    ensures an existing user document is never overwritten.
    """

    normalized_format = format.strip().lower().lstrip(".")
    writers: dict[str, Callable[[TranscriptDocument, Path], None]] = {
        "txt": _write_txt,
        "csv": _write_csv,
        "docx": _write_docx,
        "pdf": _write_pdf,
    }
    if normalized_format not in writers:
        raise ExportError(
            f"Unsupported export format {format!r}; expected TXT, CSV, DOCX or PDF."
        )

    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    base = safe_stem(stem or document.source_name or document.title or "transcription")
    destination = _reserve_destination(directory, base, normalized_format)
    temporary: Path | None = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{destination.stem}-",
            suffix=f".{normalized_format}.tmp",
            dir=directory,
        )
        os.close(descriptor)
        temporary = Path(temporary_name)
        writers[normalized_format](document, temporary)
        if not temporary.exists() or temporary.stat().st_size == 0:
            raise ExportError(f"The {normalized_format.upper()} exporter produced an empty file.")
        os.replace(temporary, destination)
        temporary = None
        return destination
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError(f"Unable to export {normalized_format.upper()}: {exc}") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        # The reserved zero-byte destination is replaced only on success.
        if destination.exists() and destination.stat().st_size == 0:
            destination.unlink(missing_ok=True)


def safe_stem(value: str) -> str:
    """Return a portable file stem while preserving readable Unicode text."""

    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    reserved = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{number}" for number in range(1, 10)),
        *(f"LPT{number}" for number in range(1, 10)),
    }
    if not cleaned:
        return "transcription"
    if cleaned.upper() in reserved:
        cleaned = f"_{cleaned}"
    return cleaned[:180].rstrip(" .") or "transcription"


def _reserve_destination(directory: Path, stem: str, extension: str) -> Path:
    index = 1
    while True:
        suffix = "" if index == 1 else f"_{index}"
        candidate = directory / f"{stem}{suffix}.{extension}"
        try:
            descriptor = os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            index += 1
            continue
        os.close(descriptor)
        return candidate


def _timestamp(seconds: float) -> str:
    milliseconds = max(0, round(seconds * 1000))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    whole_seconds, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d}.{milliseconds:03d}"


def _segment_line(segment: TranscriptSegment) -> str:
    speaker = f" {segment.speaker}" if segment.speaker else ""
    return f"[{_timestamp(segment.start)} → {_timestamp(segment.end)}]{speaker}\n{segment.text}"


def _write_txt(document: TranscriptDocument, path: Path) -> None:
    heading = f"{document.title}\n\n" if document.title else ""
    body = "\n\n".join(_segment_line(segment) for segment in document.segments)
    path.write_text(heading + body + ("\n" if heading or body else ""), encoding="utf-8", newline="\n")


def _write_csv(document: TranscriptDocument, path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["start_seconds", "end_seconds", "speaker", "text"])
        for segment in document.segments:
            writer.writerow(
                [f"{segment.start:.3f}", f"{segment.end:.3f}", segment.speaker or "", segment.text]
            )


def _write_docx(document: TranscriptDocument, path: Path) -> None:
    try:
        from docx import Document
    except ImportError as exc:
        raise ExportDependencyError(
            "DOCX export requires the optional dependency 'python-docx'."
        ) from exc

    output = Document()
    if document.title:
        output.add_heading(document.title, level=0)
    if document.source_name:
        output.add_paragraph(f"Source: {document.source_name}")
    for segment in document.segments:
        label = f"{_timestamp(segment.start)} → {_timestamp(segment.end)}"
        if segment.speaker:
            label += f" · {segment.speaker}"
        output.add_heading(label, level=2)
        output.add_paragraph(segment.text)
    output.save(path)


def _write_pdf(document: TranscriptDocument, path: Path) -> None:
    try:
        from reportlab.lib.enums import TA_CENTER
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError as exc:
        raise ExportDependencyError(
            "PDF export requires the optional dependency 'reportlab'."
        ) from exc

    from xml.sax.saxutils import escape

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TranscriptTitle",
        parent=styles["Title"],
        alignment=TA_CENTER,
        spaceAfter=8 * mm,
    )
    story = []
    if document.title:
        story.append(Paragraph(escape(document.title), title_style))
    if document.source_name:
        story.extend([Paragraph(f"Source: {escape(document.source_name)}", styles["Normal"]), Spacer(1, 4 * mm)])
    for segment in document.segments:
        label = f"{_timestamp(segment.start)} → {_timestamp(segment.end)}"
        if segment.speaker:
            label += f" · {segment.speaker}"
        story.append(Paragraph(escape(label), styles["Heading3"]))
        story.append(Paragraph(escape(segment.text).replace("\n", "<br/>"), styles["BodyText"]))
        story.append(Spacer(1, 3 * mm))

    pdf = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=document.title,
        author="Transcript V12",
    )
    pdf.build(story)


__all__ = [
    "ExportDependencyError",
    "ExportError",
    "TranscriptDocument",
    "TranscriptSegment",
    "export_document",
    "safe_stem",
]
