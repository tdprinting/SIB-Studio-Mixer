"""Personal lyrics over a loaded beat. No rendering, device access or network."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from mobile import notebook
from sib_studio.core.beatgen import flow_coach as coach


def chart():
    return dict(flow=1, bpm=120, form=[["Verse", 8], ["Hook", 8]], bars=[[65, 256, 21845, 0, 0]]*16)


def query():
    return dict(text="[Verse]\n{2} my dad’s red truck\n\n\n[Hook]\nNext", line=2, concept="Arizona",
                bars=1, bpm=90, start=1, scheme=0, sections={"4": 9},
                director=dict(row=2, material="line", map=chart(), times={"1": .5}))


def phone(q):
    return json.loads(notebook.analyze(json.dumps(q)))["director"]


def test_hook_tag_preserves_the_thought_and_drums_place_the_stress():
    text = "I left my boots by the back door"
    a = coach.suggest(chart(), material="idea", section="Verse", concept=text)
    b = coach.suggest(chart(), material="idea", section="Hook", concept=text)
    assert " ".join(a["lines"]) == text
    assert b["bar"] == 9 and b["lines"] == ["I left my boots", "by the back door, by the back door"]
    assert b["insert"] == b["lines"]
    assert any(e["stress"] and e["accent"] == "kick" for e in b["placements"][0])
    assert b["half_time"] and b["bars_per_line"] == 2
    assert "bar 11" in b["cue"] and "kick" in b["cue"]


def test_personal_idea_is_not_just_the_nearest_broad_theme():
    phrase = "my dad’s red truck"
    items = [coach.suggest(chart(), material="idea", concept=phrase, take=i) for i in range(5)]
    assert len({tuple(result["lines"]) for result in items}) == 5
    assert all(phrase in item["lines"] for item in items)
    assert any("motor" in line or "dash" in line for item in items for line in item["lines"])
    assert coach.suggest(None, material="idea", concept="Arizona")["lines"][0] == "Arizona"
    assert coach.suggest(None, material="idea", concept="My brother", section="Verse")["insert"]


def test_negative_is_not_separated_from_the_repeated_action():
    phrase = "I never came home, I stayed on the train"
    a = coach.suggest(chart(), material="idea", concept=phrase, section="Hook")
    assert " ".join(a["lines"]) == phrase
    for i in range(5):
        b = coach.suggest(chart(), material="idea", concept=phrase, section="Hook", take=i)
        assert phrase in " ".join(b["lines"])
        assert b["treatment"] not in ("Echo the ending", "Double the tag")


@pytest.mark.parametrize("raw", ("", "{4} hi", "[Hook]", "first\nlast", "http://x", "<bad>", "x"*241))
def test_bad_or_missing_idea_never_becomes_an_insert(raw):
    x = coach.suggest(None, concept=raw, material="idea")
    assert x["blocked"] and x["insert"] == [] and not any(x["lines"])
    assert coach.suggest(None, material="line", text="[Verse]\n")["insert"] == []


def test_phone_reply_preserves_original_and_starts_on_the_tap():
    q = query()
    x = phone(q)
    assert x["lines"][0] == "my dad’s red truck" and x["insert"] == x["lines"][1:]
    assert x["lanes"] == [[4, 32], [36, 16]]
    assert x["placements"][0][0]["step"] == 4 and "tap" in x["note"]
    assert x["placements"][1][0]["bar"] == 3
    # Deliberately previewing another section overrides the tap.
    q["director"]["section"] = "Hook"
    y = phone(q)
    assert y["bar"] == 9 and y["lanes"][0] == [0, 32]
    q["director"].update(material="idea", section="")
    z = phone(q)
    assert z["bar"] == 3 and z["insert"] == z["lines"] and "Arizona" in z["insert"]


def test_phone_fractional_grid_and_stale_taps():
    q = query()
    q["director"]["times"] = {"1": 90000}
    q["text"] = "[Verse]\n{0.5} A blue light\nI came home"
    x = phone(q)
    assert x["lanes"] == [[8, 16], [24, 16]]
    assert all(8 <= e["step"] < 24 for e in x["placements"][0])
    assert "tap" not in x["note"]


def test_qt_source_switch_reply_only_and_undo(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication
    from sib_studio.core.project import Project
    from sib_studio.gui import flow_panel, lyrics_panel
    from sib_studio.gui.state import StudioState

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(lyrics_panel, "run_task", lambda *a: None)
    monkeypatch.setattr(flow_panel, "run_task", lambda *a: None)
    monkeypatch.setattr(Project, "remove_folder_if_unused", lambda *a: False)
    state = StudioState()
    state.set_project(Project("Writing", 16000, folder=str(Path(__file__).parent)))
    q = query()
    state.project.lyrics.update(text=q["text"], timings={"1": 8000, "5": 96000},
                                section_bars=q["sections"], concept="Arizona")
    panel = lyrics_panel.LyricsPanel(state)
    panel.resize(380, 600)
    try:
        panel.set_beat_map(chart(), "Practice song")
        panel.show()
        panel.edit.setTextCursor(QTextCursor(panel.edit.document().findBlockByNumber(1)))
        panel.open_director()
        app.processEvents()
        d = panel.director
        before = deepcopy(panel.data())
        d.mode.button(2).click()
        assert d.use_btn.text() == "Use reply" and d.result["lanes"] == [(4, 32), (36, 16)]
        assert d.result["lines"] == phone(q)["lines"]
        assert d.result["placements"][0][0]["step"] == 4
        assert not d.grab().isNull()
        answer, = d.result["insert"]
        assert panel.data() == before
        d.use_btn.click()
        words = q["text"].splitlines()
        words[2] = answer
        assert panel.data()["text"] == "\n".join(words)
        assert panel.data()["timings"] == before["timings"]
        assert panel.data()["section_bars"] == before["section_bars"]
        panel.edit.undo()
        assert panel.data() == before
        d.mode.button(1).click()
        assert d.use_btn.text() == "Use pair" and "Arizona" in d.result["lines"]
        panel.concept.setText("other words")
        d._insert()
        assert panel.data()["text"] == before["text"]
        panel.concept.clear()
        d.refresh()
        assert d.result["blocked"] and not d.use_btn.isEnabled()
        d.mode.button(0).click()
        assert d.result["choices"] == 5 and d.use_btn.isEnabled()
    finally:
        panel.close()
        panel.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
