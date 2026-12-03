from __future__ import annotations

from pathlib import Path
import builtins
import csv
import sys

import pytest


SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from transcript_v13.infrastructure import exporting
from transcript_v13.infrastructure.exporting import (
    ExportDependencyError,
    ExportError,
    TranscriptDocument,
    TranscriptSegment,
    export_document,
    safe_stem,
)


@pytest.fixture
def transcript() -> TranscriptDocument:
    return TranscriptDocument.from_segments(
        "Réunion architecture",
        [
            TranscriptSegment(0.0, 1.25, "Bonjour à toutes et tous.", "Alice"),
            TranscriptSegment(1.25, 3.5, "Décision: lancer la V12.\nMerci!", "Bob"),
        ],
        source_name="réunion.m4a",
        metadata={"language": "fr"},
    )


def test_txt_export_is_utf8_atomic_and_non_destructive(tmp_path, transcript):
    existing = tmp_path / "réunion.m4a.txt"
    existing.write_text("contenu utilisateur", encoding="utf-8")

    exported = export_document(transcript, tmp_path, "TXT")

    assert exported.name == "réunion.m4a_2.txt"
    assert existing.read_text(encoding="utf-8") == "contenu utilisateur"
    text = exported.read_text(encoding="utf-8")
    assert "Réunion architecture" in text
    assert "[00:00:00.000 → 00:00:01.250] Alice" in text
    assert "Décision: lancer la V12." in text
    assert not list(tmp_path.glob("*.tmp"))


def test_csv_export_has_stable_columns_and_multiline_text(tmp_path, transcript):
    exported = export_document(transcript, tmp_path, "csv", stem="résultat")

    with exported.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert list(rows[0]) == ["start_seconds", "end_seconds", "speaker", "text"]
    assert rows[0] == {
        "start_seconds": "0.000",
        "end_seconds": "1.250",
        "speaker": "Alice",
        "text": "Bonjour à toutes et tous.",
    }
    assert rows[1]["text"] == "Décision: lancer la V12.\nMerci!"


def test_docx_export_can_be_reopened(tmp_path, transcript):
    docx = pytest.importorskip("docx")
    exported = export_document(transcript, tmp_path, "docx")

    reopened = docx.Document(exported)
    content = "\n".join(paragraph.text for paragraph in reopened.paragraphs)
    assert "Réunion architecture" in content
    assert "Alice" in content
    assert "Bonjour à toutes et tous." in content


def test_pdf_export_can_be_reopened(tmp_path, transcript):
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")
    exported = export_document(transcript, tmp_path, "pdf")

    reader = pypdf.PdfReader(exported)
    assert len(reader.pages) >= 1
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Réunion architecture" in text
    assert "Alice" in text


@pytest.mark.parametrize(
    ("blocked_root", "format", "message"),
    [
        ("docx", "docx", "python-docx"),
        ("reportlab", "pdf", "reportlab"),
    ],
)
def test_optional_dependency_errors_are_clear(
    tmp_path, transcript, monkeypatch, blocked_root, format, message
):
    original_import = builtins.__import__

    def blocked_import(name, *args, **kwargs):
        if name == blocked_root or name.startswith(blocked_root + "."):
            raise ImportError(f"blocked {blocked_root}")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked_import)
    with pytest.raises(ExportDependencyError, match=message):
        export_document(transcript, tmp_path, format)
    assert not list(tmp_path.glob(f"*.{format}"))
    assert not list(tmp_path.glob("*.tmp"))


def test_failed_writer_leaves_no_reserved_or_temporary_file(tmp_path, transcript, monkeypatch):
    def fail(_document, _path):
        raise OSError("disk full")

    monkeypatch.setattr(exporting, "_write_txt", fail)
    with pytest.raises(ExportError, match="disk full"):
        export_document(transcript, tmp_path, "txt", stem="failure")
    assert list(tmp_path.iterdir()) == []


def test_safe_stem_handles_invalid_and_reserved_names():
    assert safe_stem(' compte:rendu*final? ') == "compte_rendu_final_"
    assert safe_stem("CON") == "_CON"
    assert safe_stem("...   ") == "transcription"


def test_segment_rejects_invalid_timestamps():
    with pytest.raises(ValueError, match="non-negative"):
        TranscriptSegment(-0.1, 1.0, "invalid")
    with pytest.raises(ValueError, match="must not precede"):
        TranscriptSegment(2.0, 1.0, "invalid")
