"""Exercise command handlers against a real project without opening audio devices."""
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.project import Project
from sib_studio.gui import main_window as gui
from sib_studio.gui.pitch_editor import PitchEditor
from sib_studio.gui.state import StudioState


@pytest.fixture
def editor(tmp_path):
    project = Project(sr=8000, folder=str(tmp_path))
    lead = project.add_track("Lead")
    double = project.add_track("Double")
    for track, start in ((lead, 40), (double, 100)):
        project.add_clip_from_array(track, np.full(320, .25, np.float32), start)
    state = StudioState()
    state.set_project(project)
    stub = SimpleNamespace(refresh=lambda: None, rebuild=lambda: None, sync=lambda: None, loop=project.loop)
    win = SimpleNamespace(state=state, engine=stub, timeline=stub, fx=stub, breaths=stub, mixer=stub,
                          auto=stub, _typing=lambda *_: False, _update_undo=lambda: None, _error=pytest.fail)
    for name in ("_sel_clips", "copy", "cut", "paste", "delete", "select_all", "deselect", "_after_undo",
                 "undo", "redo", "split", "duplicate_clip", "nudge", "_targets", "_process_targets",
                 "_process", "_process_bg"):
        setattr(win, name, getattr(gui.MainWindow, name).__get__(win))
    return win


def test_multi_track_cut_paste_and_project_switch(editor):
    st = editor.state
    p = st.project
    editor.select_all()
    editor.cut()
    assert all(not t.clips for t in p.tracks)
    st.playhead = 800
    editor.paste()
    assert [[c.start for c in t.clips] for t in p.tracks] == [[840], [900]]
    editor.undo()
    assert all(not t.clips for t in p.tracks)
    editor.redo()
    assert [t.clips[0].start for t in p.tracks] == [840, 900]
    editor.undo()
    editor.undo()
    assert [t.clips[0].start for t in p.tracks] == [40, 100]
    st.set_project(Project(sr=p.sr, folder=p.folder))
    assert not st.clipboard


def test_single_range_can_move_between_tracks(editor):
    st = editor.state
    lead, double = st.project.tracks
    st.sel_tracks = {double.id}
    st.sel_start, st.sel_end = 110, 130
    editor.cut()
    st.playhead = 500
    editor.paste()
    assert [(c.start, c.length, c.src_in) for c in lead.clips] == [(40, 320, 0), (500, 20, 10)]
    assert sum(c.length for c in double.clips) == 300


def test_group_timing_and_empty_history(editor):
    st = editor.state
    p = st.project
    p.dirty = False
    editor.redo()
    editor.split()
    editor._process("Empty", lambda a: -a)
    assert not p.dirty and not st.undo.can_undo()
    st.selected_clips = {c.id for t in p.tracks for c in t.clips}
    editor.nudge(-10)
    editor.duplicate_clip()
    assert [[c.start for c in t.clips] for t in p.tracks] == [[0, 380], [60, 440]]
    editor.undo()
    assert not st.selected_clips
    assert not editor.copy()
    assert st.undo.can_redo()


@pytest.mark.parametrize("mode", ["single", "multiple", "range"])
def test_overlap_process_once_and_pitch_staleness(editor, monkeypatch, mode):
    monkeypatch.setattr(gui, "run_task", lambda job, done, error: done(job(None)))
    st = editor.state
    p = st.project
    t = p.tracks[0]
    a = t.clips[0]
    b = p.add_clip_from_array(t, np.full(320, .5, np.float32), a.start)
    before = a.file_id, a.src_in, a.length
    check = lambda: PitchEditor._source_current(editor, t, a, before)
    assert check()
    if mode == "range":
        st.sel_start, st.sel_end = a.start, a.end
    else:
        st.selected_clips = {a.id} if mode == "single" else {a.id, b.id}
    if mode == "multiple":
        editor._process_bg("Invert", lambda x, sr: -x)
    else:
        editor._process("Invert", lambda x: -x)
    assert not check()
    np.testing.assert_allclose(p.pool.get(a.file_id), -.25)
    np.testing.assert_allclose(p.pool.get(b.file_id), .5 if mode == "single" else -.5)
    editor.undo()
    assert not check()  # the original objects are no longer in the session
    np.testing.assert_allclose(p.pool.get(p.tracks[0].clips[0].file_id), .25)
