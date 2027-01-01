"""The lyric grid follows an actual beat without taking ownership of the draft."""
from copy import deepcopy
import json
from types import SimpleNamespace

import numpy as np

from mobile import notebook
from sib_studio.core import lyric_transfer
from sib_studio.core.beatgen import flow_coach as coach
from sib_studio.core.project import Project, UndoStack


def chart(bpm=144):
    return dict(flow=1, bpm=bpm, style="trap", mood="sad", form=[["Loop", 4]],
                bars=[[1 << i, 256, 21845, 0, 0] for i in range(4)], swing=[0., .1, 0., .1])


def test_phone_uses_current_passage_for_unheaded_draft_and_wraps_loops():
    data = chart()
    assert [coach.suggest(data, bar=i)["bar"] for i in (3, 4, 5, 8)] == [4, 1, 2, 1]
    data.update(form=[["Hook", 4], ["Verse", 8], ["Hook", 8]], bars=data["bars"]*5)
    q = dict(text="Only one line", line=0, concept="home", start=1, bars=1, bpm=90, scheme=0,
             director=dict(row=0, map=data, passage=dict(part="Final hook ending", bar=16)))

    def check():
        return json.loads(notebook.analyze(json.dumps(q)))["director"]

    assert check()["section"] == "Hook" and check()["bar"] == 18
    q.update(text="[Verse]\nOnly one line", line=1)
    q["director"]["row"] = 1
    assert check()["bar"] == 6
    q["start"] = 3
    assert check()["bar"] == 4
    q["sections"] = {"0": 10}
    assert check()["bar"] == 11


def test_commit_replacement_undo_redo_and_sheet_round_trip(tmp_path, monkeypatch):
    from sib_studio.gui import beatmaker_panel as ui

    p = Project("Writing", sr=16000, folder=str(tmp_path))
    p.lyrics.update(text="[Verse]\nOld line", section_bars={"0": 5}, timings={"1": 32000})
    stack = UndoStack(p)
    state = SimpleNamespace(project=p, push_undo=stack.push,
                            tracks_changed=SimpleNamespace(emit=lambda: None), modified=lambda: None)
    view = SimpleNamespace(state=state, sr=p.sr, win=None, add_btn=None,
                           keep_project_beat=SimpleNamespace(isChecked=lambda: True),
                           preview_btn=SimpleNamespace(setChecked=lambda b: None), _status=lambda s: None)
    monkeypatch.setattr(ui.QMessageBox, "question", lambda *args: ui.QMessageBox.Yes)
    monkeypatch.setattr(ui.glass, "flash", lambda *args: None)
    monkeypatch.setattr(ui.E, "section_markers", lambda p: [])

    def commit(bpm):
        view.plan = dict(title="New beat", root=0, scale="minor", bpm=bpm)
        view._unit_proc_stems = SimpleNamespace(flow=chart(bpm))
        ui.BeatMakerPanel._commit(view, [("New beat", np.full((128, 2), .1, np.float32))], False)

    commit(144)
    commit(92)
    p.lyrics["text"] += "\nNew line"
    unchanged = deepcopy(p.lyrics)
    assert coach.project_map(p)["bpm"] == 92
    stack.do_undo()
    assert coach.project_map(p)["bpm"] == 144
    stack.do_undo()
    assert coach.project_map(p) is None
    stack.do_redo()
    stack.do_redo()
    assert coach.project_map(p)["bpm"] == 92 and p.lyrics == unchanged
    dest = tmp_path/"Writing.sibproj"
    p.save(dest)
    restored = Project.open(dest)
    assert coach.project_map(restored)["bpm"] == 92
    document = lyric_transfer.lyric_project(restored)
    assert not document["tracks"] and not document["files"]
    assert "files" not in document["lyrics"]["flow"]
    sheet = lyric_transfer.import_sheet(document, 24000)
    assert sheet["timings"] == {"1": 48000}
    assert sheet["flow"]["bpm"] == 92 and sheet["section_bars"] == {"0": 5}
    track = next(t for t in restored.beat_tracks() if not t.mute)
    track.clips[0].start = 42
    assert coach.project_map(restored) is None
    assert "flow" not in lyric_transfer.lyric_project(restored)["lyrics"]
    track.clips[0].start = 0
    track.mute = True
    assert coach.project_map(restored) is None


def test_map_validation_drops_project_fields_and_malformed_masks():
    raw = dict(chart(), design={"idea": "private"}, files=["private file"], recording="private")
    cleaned = coach.clean_snapshot(raw)
    assert cleaned == chart()
    raw["bars"][0][0] = 70000
    assert cleaned["bars"][0][0] == 1
    assert coach.clean_snapshot(raw) is None
    assert coach.clean_snapshot({"design": {}}) is None


def test_late_preview_never_follows_the_wrong_project(tmp_path):
    from sib_studio.gui import beatmaker_panel as ui

    p = Project("Song", folder=str(tmp_path))
    p.lyrics.update(text="[Hook]\nChorus", timings={"1": 5000})
    calls = []
    lyrics = SimpleNamespace(set_beat_map=lambda data, name: calls.append(data),
                             open_director=lambda: calls.append("open"))
    window = SimpleNamespace(lyrics=lyrics, _show_tab=lambda target: calls.append("show"))
    view = SimpleNamespace(win=window, state=SimpleNamespace(project=p), _flow_owner=-1,
                           plan={"title": "Preview"}, _unit_proc_stems=SimpleNamespace(flow=chart()))
    ui.BeatMakerPanel._offer_flow(view)
    assert not calls and not p.dirty
    view._flow_owner = id(p)
    ui.BeatMakerPanel._offer_flow(view)
    assert calls == [chart()] and not p.dirty
    ui.BeatMakerPanel._offer_flow(view, explicit=True)
    assert calls[-3:] == ["show", chart(), "open"]
    assert coach.project_map(p)["bpm"] == 144
    assert p.lyrics["text"] == "[Hook]\nChorus" and p.lyrics["timings"] == {"1": 5000}


def test_muting_a_voice_or_lowering_it_to_zero_removes_its_hints(monkeypatch):
    from sib_studio.core.beatgen import engine
    notes = dict(drums=[(0, "kick", 90)], melody=[(2, 3, 60, 90)], counter=[])
    monkeypatch.setattr(engine, "arrange", lambda _: (notes, 1))
    monkeypatch.setattr(engine, "sections", lambda _: [("Loop", 1)])
    plan = dict(bpm=120, style="trap", swing=0., gains={"melody": 0})
    assert coach.snapshot(plan)["bars"][0] == [1, 0, 0, 0, 0]
    plan["gains"]["melody"] = .8
    assert coach.snapshot(plan, mutes={"drums"})["bars"][0] == [0, 0, 0, 4, 28]


def test_same_project_undo_reloads_visible_director_and_replacement_is_clean(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    from sib_studio.core.project import Clip
    from sib_studio.gui import lyrics_panel, flow_panel
    from sib_studio.gui.state import StudioState

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(lyrics_panel, "run_task", lambda *a: None)
    monkeypatch.setattr(flow_panel, "run_task", lambda *a: None)
    s = StudioState()
    p = Project("One", folder=str(tmp_path/"one"))
    p.bpm = 144
    p.lyrics.update(text="My line", timings={"0": 8000})
    s.set_project(p)
    panel = lyrics_panel.LyricsPanel(s)
    try:
        panel.show()
        panel.open_director()
        app.processEvents()
        assert "Practice" in panel.director.heading.text()
        s.push_undo("Add generated beat")
        p.add_track("Beat", "beat").clips.append(Clip("b", 0, 400))
        p.beat_flow = coach.bind(chart(), ["b"])
        s.tracks_changed.emit()
        assert "Bar " in panel.director.heading.text()
        s.undo.do_undo()
        s.view_changed.emit()
        assert "Practice" in panel.director.heading.text() and p.lyrics["timings"] == {"0": 8000}
        s.undo.do_redo()
        s.view_changed.emit()
        assert "Bar " in panel.director.heading.text()
        other = Project("Two", folder=str(tmp_path/"two"))
        s.set_project(other)
        assert "Practice" in panel.director.heading.text()
        assert not other.dirty and not panel.edit.toPlainText()
    finally:
        panel.close()
        panel.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
