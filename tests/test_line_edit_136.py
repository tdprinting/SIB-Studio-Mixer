"""Writer-owned wording, beat cues and one-step undo on the desktop and phone."""
from copy import deepcopy
import json

import pytest

from mobile import notebook
from sib_studio.core.beatgen import line_edit


def chart(bpm=94):
    return dict(flow=1, bpm=bpm, style="rap", form=[["Hook", 4], ["Verse", 4]],
                bars=[[65, 4112, 21845, 0, 0] for _ in range(8)])


def edits(result):
    return {v["label"]: v["text"] for v in result["choices"]}


def test_rhyme_and_practice_marks_follow_real_drum_placements():
    raw = "I heard the rain on the train"
    data = chart()
    result = line_edit.preview(raw, chart=data)
    assert result["raw"] == raw and "Bar 5" in result["clock"]
    assert "backbeat" in result["cue"] and "rain" in result["cue"] and "train" in result["cue"]
    marked = edits(result)["Mark the accent"]
    assert marked.casefold() == raw.casefold() and marked != raw
    quiet = line_edit.preview(raw, chart=dict(data, bars=[[0]*5]*8))
    assert "backbeat" not in quiet["cue"] and "Mark the accent" not in edits(quiet)


def test_tighten_and_breath_preserve_authored_spans_and_punctuation():
    raw = "  {2} We are still here, and we will keep singing!  "
    result = line_edit.preview(raw, chart=chart())
    assert edits(result)["Tighter wording"] == "  {2} We're still here, and we'll keep singing!  "
    assert edits(result)["Mark a breath"].replace("/ ", "") == raw
    assert "Spread over two bars" not in edits(result)
    marked = line_edit.preview(edits(result)["Mark a breath"], chart=chart())
    assert "Mark a breath" not in edits(marked)
    assert edits(line_edit.preview("I am waiting, um, for the rain 🌙", chart=chart()))[
        "Tighter wording"] == "I'm waiting for the rain 🌙"


@pytest.mark.parametrize("raw", [
    "I am not coming home", "I don't ever want to go", "I can’t believe I am walking",
    "I will never forget it", "I just like the way you move", "My name is Will",
    "There I am", "I am", "I have a dream", "I AM RUNNING", "We are, we are",
])
def test_no_unchecked_filler_negation_or_end_word_substitution(raw):
    result = line_edit.preview(raw, chart=chart())
    assert "Tighter wording" not in edits(result)
    assert all(v["text"].replace("{2} ", "").replace("/ ", "").lower() == raw.lower()
               for v in result["choices"])


def test_reject_partial_or_unsafe_rows_and_never_expand_past_fixed_cues():
    for raw in ("", "[Verse 2]", "Verse 1:", "<img src=x>", "one\ntwo", "a"*5000):
        assert line_edit.preview(raw) is None
    raw = "I heard the river rushing past the window in the middle of the night"
    assert edits(line_edit.preview(raw, chart=chart(145)))["Spread over two bars"] == "{2} " + raw
    assert "Spread over two bars" not in edits(line_edit.preview(raw, chart=chart(145), fixed=True))


def test_phone_proposals_use_the_actual_draft_bar_and_honor_cues():
    raw = "I am running late, but I will catch the train"
    args = dict(text="[Verse]\n"+raw+"\n", line=2, start=1, bars=1, bpm=91, concept="home", scheme=0,
                director=dict(row=2, map=chart(155), timed=True))
    answer = json.loads(notebook.analyze(json.dumps(args)))["director"]
    assert answer["line_number"] == 2 and answer["bar"] == 6
    personal = answer["personal"]
    assert "Bar 5" in personal["clock"] and personal["raw"] == raw
    assert edits(personal)["Tighter wording"] == "I'm running late, but I'll catch the train"
    assert "Spread over two bars" not in edits(personal)


def test_windows_preview_apply_undo_and_stale_guard(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication, QDialog, QPushButton
    from sib_studio.core.project import Project
    from sib_studio.gui import lyrics_panel, flow_panel
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(lyrics_panel, "run_task", lambda *a: None)
    monkeypatch.setattr(flow_panel, "run_task", lambda *a: None)
    state = StudioState()
    state.set_project(Project("Edit", 16000, folder=str(tmp_path/"edit")))
    raw = "🌙 I am waiting for the last train"
    state.project.lyrics.update(text="[Verse]\n"+raw+"\nSame line", timings={"1": 42000, "2": 89000},
                                section_bars={"0": 5})
    panel = lyrics_panel.LyricsPanel(state)
    before = deepcopy(panel.data())

    def preview():
        d = panel.director
        d.refresh()
        d.shape_btn.click()
        app.processEvents()
        dialog = next(v for v in d.findChildren(QDialog) if v.isVisible())
        return next(v for v in dialog.findChildren(QPushButton) if v.text().startswith("Apply"))

    try:
        panel.show()
        panel.edit.setTextCursor(QTextCursor(panel.edit.document().findBlockByNumber(1)))
        panel.set_beat_map(chart())
        panel.open_director()
        app.processEvents()
        apply = preview()
        assert panel.data() == before and not state.project.dirty
        apply.click()
        assert panel.data()["text"] == before["text"].replace("I am", "I'm")
        assert panel.data()["timings"] == before["timings"]
        assert panel.data()["section_bars"] == before["section_bars"]
        panel.edit.undo()
        assert panel.data() == before
        apply = preview()
        panel.edit.insertPlainText("Edited ")
        after = deepcopy(panel.data())
        apply.click()
        assert panel.data() == after
        panel.sync_btn.setChecked(True)
        panel.director.refresh()
        assert not panel.director.shape_btn.isEnabled()
    finally:
        panel.close()
        panel.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
