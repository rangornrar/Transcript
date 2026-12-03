"""Relecture : annuler/rétablir, mises à jour ligne par ligne, relance des voix."""

import time

import pytest
from PySide6.QtWidgets import QApplication

from transcript_v13.presentation.review_editor import ReviewEditor
from transcript_v13.presentation.main_window import MainWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _result(count=4):
    return {
        "source": "",
        "metadata": {"duration": count * 3},
        "speakers": {"SPK01": {"name": "Hélène"}, "SPK02": {"name": "Patrick"}},
        "final_segments": [
            {"start": i * 3.0, "end": i * 3.0 + 2.5, "text": f"Phrase numéro {i} assez longue pour passer à la ligne.",
             "speaker_id": "SPK01" if i % 2 else "SPK02", "confidence": 0.9, "flags": [],
             "words": [{"start": i * 3.0, "end": i * 3.0 + 1, "text": " Phrase"}]}
            for i in range(count)
        ],
    }


def _editor(app, count=4):
    editor = ReviewEditor()
    editor.resize(1400, 900)
    editor.load("job", _result(count), title="a.wav")
    return editor


def test_undo_redo_covers_every_action(app):
    editor = _editor(app)
    original = editor.current_segments()
    assert not editor.can_undo()
    editor.assign_speaker([0], "SPK01")
    editor.rename_speaker("SPK01", "Hélène M.")
    editor.merge_rows([2, 3])
    editor.split_row(0, 2)
    editor.table.item(1, 2).setText("Texte corrigé")
    assert editor.segments[1]["text"] == "Texte corrigé"
    for _ in range(5):
        editor.undo()
    assert editor.current_segments() == original
    assert not editor.can_undo() and editor.can_redo()
    for _ in range(5):
        editor.redo()
    assert editor.segments[1]["text"] == "Texte corrigé"
    assert editor.speaker_names["SPK01"] == "Hélène M."
    assert len(editor.segments) == 4  # 4 − 1 fusion + 1 coupe
    editor.undo()
    editor.assign_speaker([0], "SPK02")
    assert not editor.can_redo(), "une nouvelle action vide la pile « Rétablir »"


def test_undo_is_reset_when_another_transcript_is_loaded(app):
    editor = _editor(app)
    editor.assign_speaker([0], "SPK01")
    editor.load("other", _result(), title="b.wav")
    assert not editor.can_undo()
    assert not editor.undo_button.isEnabled()


def test_speaker_change_on_a_long_meeting_is_fast(app):
    editor = _editor(app, 1100)
    QApplication.processEvents()
    started = time.perf_counter()
    editor.assign_speaker([500], "SPK01" if editor.segments[500]["speaker_id"] == "SPK02" else "SPK02")
    elapsed = time.perf_counter() - started
    assert editor.table.item(500, 1).text().endswith(editor.speaker_names[editor.segments[500]["speaker_id"]])
    assert elapsed < 0.15, f"{elapsed:.3f} s"


def test_filtered_view_still_refreshes_visibility(app):
    editor = _editor(app, 6)
    editor.filter_combo.setCurrentIndex(editor.filter_combo.findData("speaker:SPK01"))
    visible = editor.table.rowCount()
    editor.assign_speaker([0], "SPK02")
    assert editor.table.rowCount() == visible - 1


def test_side_panel_folds_on_small_widths(app):
    editor = _editor(app)
    editor.show()
    editor.resize(1000, 700)
    QApplication.processEvents()
    assert not editor.side_panel.isVisible()
    editor.side_toggle.setChecked(True)
    assert editor.side_panel.isVisible()
    editor.hide()


def test_rediarize_signal_carries_speaker_count(app, monkeypatch):
    editor = _editor(app)
    editor.set_rediarize_state(True)
    received = []
    editor.rediarizeRequested.connect(lambda job_id, count: received.append((job_id, count)))
    monkeypatch.setattr(
        "transcript_v13.presentation.review_editor.QInputDialog.getItem",
        lambda *a, **k: ("3 voix", True),
    )
    editor._rediarize_dialog()
    assert received == [("job", 3)]


def test_error_panel_explains_and_keeps_technical_details(app):
    window = MainWindow()
    window.show_error("job", "CUDA out of memory. Tried to allocate 2 GiB", technical="Traceback (most recent call last)")
    assert window.error_title.text() == "Mémoire de la carte graphique saturée"
    assert window.error_hint.text().startswith("À faire")
    assert "Traceback" in window.error_report()
    window._copy_error_report()
    assert "CUDA out of memory" in QApplication.clipboard().text()


def test_main_window_compact_mode(app):
    window = MainWindow(demo=True)
    window.show()
    window.resize(1024, 768)
    QApplication.processEvents()
    assert window.sidebar.width() == 72
    assert not window.inspector.isVisible()
    window.inspector_toggle.setChecked(True)
    assert window.inspector.isVisible()
    window.resize(1440, 900)
    QApplication.processEvents()
    assert window.sidebar.width() == 236 and window.inspector.isVisible()
    assert not window.inspector_toggle.isVisible()
    window.hide()
