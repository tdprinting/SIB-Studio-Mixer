"""Offscreen director previews, beat alignment and cue-safe edits."""

import copy
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from sib_studio.core.project import Project
from sib_studio.gui import flow_panel, lyrics_panel
from sib_studio.gui.state import StudioState


@pytest.fixture
def panel(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(lyrics_panel, "run_task", lambda *args: None)
    monkeypatch.setattr(flow_panel, "run_task", lambda *args: None)
    monkeypatch.setattr(Project, "remove_folder_if_unused", lambda *args: False)
    state = StudioState()
    state.set_project(Project("Notebook", 16000, folder=str(Path(__file__).parent)))
    state.project.lyrics.update(
        text="[Verse]\nFirst\n[Hook]\nAgain\n[Verse]\n{2} Last 🌙 line\n\n[Hook]\nAgain",
        timings={"1": 16000, "5": 128000, "8": 161000}, section_bars={"7": 15})
    widget = lyrics_panel.LyricsPanel(state)
    widget.resize(400, 690)
    widget.set_beat_map(dict(flow=1, bpm=144., style="trap", mood="sad",
                             form=[["Verse", 4], ["Hook", 4], ["Verse", 4], ["Hook", 4]],
                             bars=[[65, 256, 21845, 0, 0]]*16), "<b>Work in progress</b>")
    widget.show()
    widget.edit.setTextCursor(QTextCursor(widget.edit.document().findBlockByNumber(6)))
    widget.open_director()
    app.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_preview_follows_visit_without_writing_or_moving_cues(panel):
    d = panel.director
    before = copy.deepcopy(panel.data())
    assert d.section.hasFocus()
    assert d.heading.text().startswith("Verse 2")
    assert d.result["bar"] == 11 and d.result["half_time"]
    assert d.result["written"]["placements"][0]["bar"] == 9
    assert d.result["written"]["bars"] == 2
    assert d.note.textFormat() == Qt.PlainText and "<b>" in d.note.text()
    assert d.counts.accessibleDescription()
    d.topic.setCurrentText("Hometown")
    pairs = set()
    for i in range(5):
        pairs.add(d.pair.text())
        d.next_btn.click()
    assert len(pairs) == 5
    d.section.setCurrentText("Hook 2")
    assert d.result["bar"] == 13 and d.result["theme"] == "Hometown"
    d.section.setCurrentIndex(0)
    panel.edit.moveCursor(QTextCursor.End)
    d.refresh()
    assert d.result["bar"] == 16
    assert panel.data() == before and not panel.state.project.dirty
    panel.director_btn.click()
    assert panel.rhyme_finder.isVisible() and panel.edit.hasFocus()


def test_reverse_selection_inserts_after_whole_lines_and_undo_restores_timing(panel):
    d = panel.director
    before = copy.deepcopy(panel.data())
    c = QTextCursor(panel.edit.document().findBlockByNumber(5))
    c.movePosition(QTextCursor.EndOfBlock)
    c.setPosition(panel.edit.document().findBlockByNumber(3).position(), QTextCursor.KeepAnchor)
    panel.edit.setTextCursor(c)
    d.refresh()
    original = before["text"].splitlines()
    pair = d.result["lines"]
    QTest.keyClick(d.use_btn, Qt.Key_Space)
    assert panel.edit.hasFocus() and panel.state.project.dirty
    assert panel.data()["text"].splitlines() == original[:6] + pair + original[7:]
    assert panel.data()["timings"] == {"1": 16000, "5": 128000, "9": 161000}
    assert panel.data()["section_bars"] == {"8": 15}
    QTest.keyClick(panel.edit, Qt.Key_Z, Qt.ControlModifier)
    assert panel.data() == before
    panel.edit.redo()
    assert panel.data()["section_bars"] == {"8": 15}


def test_fill_two_template_slots_and_reject_stale_preview(panel):
    d = panel.director
    panel.edit.setPlainText("[Hook]\n\n\n[Verse]\nNext")
    panel.edit.moveCursor(QTextCursor.Start)
    d._insert()
    assert panel.edit.toPlainText() == "[Hook]\n\n\n[Verse]\nNext"
    panel.sync_btn.setChecked(True)
    d.refresh()
    assert not d.use_btn.isEnabled()
    panel.sync_btn.setChecked(False)
    d.refresh()
    d.use_btn.click()
    assert panel.edit.toPlainText().splitlines() == ["[Hook]", *d.result["lines"], "[Verse]", "Next"]
    panel.edit.undo()
    assert panel.edit.toPlainText() == "[Hook]\n\n\n[Verse]\nNext"


def test_project_change_clears_context_and_never_arranges_input(panel):
    d = panel.director
    d.topic.setCurrentText("Family")
    project = Project("Blank", 16000, folder=str(Path(__file__).parent))
    project.bpm = 85
    panel.state.set_project(project)
    d.refresh()
    assert d.result["bpm"] == 85 and "Practice" in d.heading.text()
    assert "Work in progress" not in d.note.text() and d.topic.currentIndex() == 0
    panel.set_beat_map({"design": {}, "bpm": 190}, "ignored")
    assert d.result["bpm"] == 85
    assert not project.dirty
    panel.bpl.setValue(1.5)
    d.refresh()
    assert d.result["bars_per_line"] == 1.5
    assert not d.grab().isNull()
