"""Beat-aware rehearsal is a navigation tool. It never commits a lyric or a tap."""
from copy import deepcopy
import json

import pytest

from mobile import notebook
from sib_studio.core import lyrics
from sib_studio.core.beatgen import section_coach as coach


def chart(style="trap", bpm=120):
    return dict(flow=1, style=style, bpm=bpm, form=[["Intro", 2], ["Verse", 8], ["Hook", 4],
                ["Verse", 8], ["Hook", 4]], swing=[0, .12, 0, .12],
                bars=[[1, 256 if style == "trap" else 4112, 21845, 0, 0] for _ in range(26)])


@pytest.mark.parametrize("style,tempo,title,long", [
    ("trap", 138, "Keys on the table",
     "I am running that last wooden crate all the way to the back of the basement"),
    ("rnb", 78, "Take the long way",
     "I am waiting on the last note of the record that you gave me"),
    ("country", 104, "A screen door swings twice",
     "I swear I heard his boots hit the gravel just as I turned the stove down low"),
])
def test_the_writers_own_refrain_and_tight_spot_are_in_the_selected_visit(style, tempo, title, long):
    text = f"[Verse]\nOther song words\n[Hook]\nOther hook\n[Verse]\n{title}\n\n{long}\n{title}\n[Hook]\nStop"
    snap = chart(style, tempo)
    sheet = lyrics.parse(text)
    before = deepcopy((sheet, snap))
    result = coach.review(sheet, 5, chart=snap)
    assert result["title"].startswith("Verse 2")
    assert [v["index"] for v in result["lines"]] == [5, 7, 8]
    assert result["lines"][1]["status"] == "Tighten" and "line 8" in result["summary"]
    assert "Bar 15" in result["lines"][0]["label"]
    hook = result["hook"]
    assert hook["text"] == title and hook["index"] == 5
    assert "Bar 23" in hook["label"]
    assert "backbeat" in hook["cue"] or "kick" in hook["cue"]
    assert coach.review(sheet, 9, chart=snap)["hook"] is None
    assert before == (sheet, snap)


def test_next_tap_shortens_the_available_phrase_and_changed_kit_changes_the_advice():
    snap = chart()
    text = "[Verse]\nWe heard the rain against the train\nLeave the meter running"
    sheet = lyrics.parse(text)
    free = coach.review(sheet, 1, chart=snap)
    assert free["lines"][0]["status"] != "Tighten"
    taps = {"1": 4., "2": 5.}
    first = coach.review(sheet, 1, chart=snap, times=taps)
    cue = first["lines"][0]
    assert cue["status"] == "Tighten" and "backbeat on 3" in cue["cue"] and "2 beats" in cue["cue"]
    snap["bars"][2] = [257, 0, 0, 0, 0]
    assert "kick on 3" in coach.review(sheet, 1, chart=snap, times=taps)["lines"][0]["cue"]
    samples = {k: int(v*44100) for k, v in taps.items()}
    snap["bars"][2] = [1, 256, 21845, 0, 0]
    assert coach.review(sheet, 1, chart=snap, times=samples, rate=44100) == first
    assert coach.review(sheet, 1, chart=snap, times={"1": 4., "2": 4.})["lines"][0]["status"] == "Check cue"


def test_room_for_a_lead_and_no_fictional_hits_in_the_practice_grid():
    snap = chart()
    snap["bars"][2] = [0, 0, 0, 1 << 14, 3 << 14]
    sheet = lyrics.parse("We stay\nYou go")
    one = coach.review(sheet, 0, chart=snap)
    assert "lead on 4&" in one["lines"][0]["cue"]
    for data in (None, {"design": {"private": True}}, dict(snap, bars=[[999999]*5])):
        fallback = coach.review(sheet, 0, chart=data, bpm=91)
        assert "Practice" in fallback["summary"] and "91 BPM" in fallback["title"]
        assert not any(term in str(fallback) for term in ("kick", "backbeat", "lead", "private"))


def test_custom_anchors_loop_wrap_and_late_draft_windows():
    snap = chart()
    text = "[Verse]\n{0.5} Take a turn\n{2} Take another\nThe last one\n[Hook]\nNo more"
    sheet = lyrics.parse(text, section_bars={"0": 5, "4": 7})
    lines = coach.review(sheet, 1, chart=snap, anchors={"0": 5, "4": 7})["lines"]
    assert "Bar 5" in lines[1]["label"] and lines[2]["status"] == "Check cue"
    loop = dict(snap, bars=snap["bars"][:2], form=[["Loop", 2]])
    labels = [r["label"] for r in coach.review(lyrics.parse("Walk on\nLift up\nLook back"), 1, chart=loop)["lines"]]
    assert all(f"Bar {n}" in v for n, v in zip((1, 2, 1), labels))
    assert not coach.review(lyrics.parse("[Verse]\n\n[Hook]\nOnly here"), 1, chart=snap)["lines"]
    result = coach.review(lyrics.parse("Stay here\n"*120), 114, chart=loop)
    assert len(result["lines"]) <= 24 and any(x["index"] == 114 for x in result["lines"])
    assert "of 120" in result["summary"]


def test_mobile_check_is_separate_from_generating_or_editing_a_pair():
    text = "I don’t ever want to be late again\nStay for the rain"
    snap = chart()
    check = dict(map=snap, times={"0": 0, "1": .5})
    args = dict(text=text, line=0, start=1, bars=1, bpm=91, concept="", check=check)
    result = json.loads(notebook.analyze(json.dumps(args)))
    assert set(result) == {"sectionCheck"}
    report = result["sectionCheck"]
    assert report == coach.review(lyrics.parse(text), 0, chart=snap, times=check["times"])
    assert report["lines"][0]["text"] == text.splitlines()[0]
    assert report["lines"][0]["status"] == "Tighten"
    check.update(times={}, passage=dict(part="Hook", bar=22))
    at = json.loads(notebook.analyze(json.dumps(args)))["sectionCheck"]
    assert at["title"].startswith("Hook") and "Bar 23" in at["lines"][0]["label"]


def test_desktop_jumps_to_the_end_of_a_line_and_cannot_act_on_a_stale_verse(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton
    from sib_studio.core.project import Project
    from sib_studio.gui import lyrics_panel, flow_panel
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(lyrics_panel, "run_task", lambda *a: None)
    monkeypatch.setattr(flow_panel, "run_task", lambda *a: None)
    state = StudioState()
    state.set_project(Project("Check", 16000, folder=str(tmp_path/"check")))
    state.project.lyrics.update(text="[Verse]\n<b>A bus ticket</b>\n🌙 Keys on the table\nKeys on the table",
                                timings={"1": 64000, "2": 96000}, section_bars={"0": 3})
    panel = lyrics_panel.LyricsPanel(state)
    d = panel.director
    before = deepcopy(panel.data())

    def open_report():
        d.refresh()
        d.check_btn.click()
        app.processEvents()
        dialog = next(v for v in d.findChildren(QDialog) if v.isVisible())
        assert any(lbl.textFormat() == Qt.PlainText and "<b>" in lbl.text() for lbl in dialog.findChildren(QLabel))
        return next(v for v in dialog.findChildren(QPushButton) if v.text().startswith("Line 3 "))

    try:
        panel.resize(830, 485)
        panel.show()
        panel.edit.setTextCursor(QTextCursor(panel.edit.document().findBlockByNumber(1)))
        panel.set_beat_map(chart())
        panel.open_director()
        app.processEvents()
        open_report().click()
        app.processEvents()
        cursor = panel.edit.textCursor()
        assert cursor.blockNumber() == 2 and cursor.atBlockEnd() and not cursor.hasSelection()
        assert d.mode.checkedId() == 2 and d.section.currentIndex() == 0
        assert panel.data() == before and not state.project.dirty
        jump = open_report()
        panel.edit.moveCursor(QTextCursor.Start)
        jump.click()
        assert panel.edit.textCursor().blockNumber() == 0 and panel.data() == before
        panel.sync_btn.setChecked(True)
        d.refresh()
        assert not d.check_btn.isEnabled()
    finally:
        panel.close()
        panel.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
