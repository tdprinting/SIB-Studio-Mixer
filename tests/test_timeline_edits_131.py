"""Synthetic timeline edits against offscreen lanes, saved projects and preview readers."""
import json
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication

from sib_studio.core import projects, vocal_source
from sib_studio.core.project import Clip, Project, UndoStack, delete_range, split_clip
from sib_studio.gui.main_window import MainWindow
from sib_studio.gui.reference_monitor import _source_key
from sib_studio.gui.state import StudioState
from sib_studio.gui.timeline import Lanes, Ruler, View, WaveCache


def _take(folder):
    p = Project("Clips", sr=16000, folder=str(folder))
    t = p.add_track("Lead")
    t.fx, t.volume_db, t.pan = [], 0., 0.
    x = np.linspace(-.35, .35, 1120, dtype=np.float32)
    p.add_clip_from_array(t, np.column_stack((x, x[::-1])), 0, "Under", take=1)
    top = p.add_clip_from_array(t, np.column_stack((.2 - x, .1 + x)), 149, "Top", take=2)
    top.src_in, top.length, top.gain_db = 87, 617, -2.
    top.fade_in, top.fade_out, top.is_comp = 411, 322, True
    return p, t, top


@pytest.fixture
def editor(tmp_path):
    app = QApplication.instance() or QApplication([])
    p, lead, _ = _take(tmp_path)
    harmony = p.add_track("Harmony")
    p.add_clip_from_array(harmony, np.full((390, 2), .2, np.float32), 450)
    state = StudioState()
    state.set_project(p)
    state.snap = False
    view = View()
    view.spp = 1.
    lanes = Lanes(state, view, WaveCache())
    stub = SimpleNamespace(refresh=lambda: None, rebuild=lambda: None, sync=lambda: None, loop=None)
    window = SimpleNamespace(state=state, lanes=lanes, timeline=stub, fx=stub, auto=stub, mixer=stub,
                             engine=stub, breaths=stub, _typing=lambda *_: False, _update_undo=lambda: None)
    for name in ("_sel_clips", "copy", "paste", "select_all", "cut", "delete", "_after_undo", "undo", "redo"):
        setattr(window, name, getattr(MainWindow, name).__get__(window))
    yield window
    lanes.deleteLater()
    app.processEvents()


def _event(x, y, modifiers=Qt.NoModifier):
    return SimpleNamespace(position=lambda: QPointF(x, y), button=lambda: Qt.LeftButton,
                           modifiers=lambda: modifiers)


def _drag(editor, start, stop, modifiers=Qt.NoModifier):
    editor.lanes.mousePressEvent(_event(*start, modifiers))
    editor.lanes.mouseMoveEvent(_event(*stop, modifiers))
    editor.lanes.mouseReleaseEvent(_event(*stop, modifiers))


@pytest.mark.parametrize("command", ["delete", "cut"])
def test_clip_click_replaces_select_all_before_destructive_command(editor, command):
    p = editor.state.project
    before = [[c.id for c in t.clips] for t in p.tracks]
    editor.select_all()
    _drag(editor, (270, 45), (270, 45))
    getattr(editor, command)()
    assert [[c.id for c in t.clips] for t in p.tracks] == [before[0][:1], before[1]]
    assert not editor.state.has_range and not editor.state.sel_tracks
    editor.undo()
    assert [[c.id for c in t.clips] for t in p.tracks] == before
    editor.redo()
    assert [[c.id for c in t.clips] for t in p.tracks] == [before[0][:1], before[1]]


def test_group_drag_clamps_once_and_deselect_never_moves_a_take(editor):
    lead, harmony = editor.state.project.tracks
    top, other = lead.clips[-1], harmony.clips[0]
    editor.state.selected_clips = {top.id, other.id}
    _drag(editor, (540, 145), (0, 145))
    assert (top.start, other.start, top.src_in) == (0, 301, 87)
    _drag(editor, (390, 145), (75, 45), Qt.ControlModifier)
    assert editor.state.selected_clips == {top.id}
    assert other in harmony.clips and (top.start, other.start) == (0, 301)
    editor.undo()
    assert [t.clips[-1].start for t in editor.state.project.tracks] == [149, 450]


def test_vertical_drag_preserves_time_and_stale_drag_cannot_cross_songs(editor, tmp_path):
    editor.state.snap = True
    p = editor.state.project
    lead, harmony = p.tracks
    top = lead.clips[-1]
    _drag(editor, (280, 45), (280, 145))
    assert harmony.clips[-1] is top and (top.start, top.src_in) == (149, 87)
    editor.lanes.mousePressEvent(_event(280, 145))
    editor.undo()
    editor.lanes.mouseMoveEvent(_event(350, 45))
    editor.lanes.mouseReleaseEvent(_event(350, 45))
    assert [len(t.clips) for t in p.tracks] == [2, 1]
    editor.lanes.mousePressEvent(_event(280, 45))
    new, _, _ = _take(tmp_path / "other")
    editor.state.set_project(new)
    editor.lanes.mouseMoveEvent(_event(370, 45))
    editor.lanes.mouseReleaseEvent(_event(370, 45))
    assert new.tracks[0].clips[1].start == 149 and not editor.state.undo.can_undo()


def test_paste_then_delete_keeps_original_range_and_take_fades(editor):
    state = editor.state
    p, lead = state.project, state.project.tracks[0]
    before = p.render_track_dry(lead)[1]
    state.sel_start, state.sel_end = 233, 694
    state.sel_tracks = {lead.id}
    assert editor.copy()
    state.playhead = 1300
    editor.paste()
    assert not state.has_range and state.selected_clips == {c.id for c in lead.clips[2:]}
    np.testing.assert_array_equal(p.render_track_dry(lead, 1300, 1761)[1], before[233:694])
    editor.delete()
    np.testing.assert_array_equal(p.render_track_dry(lead)[1], before)
    assert len(lead.clips) == 2


def test_tiny_clip_trim_cannot_create_negative_positions_or_fades(editor):
    top = editor.state.project.tracks[0].clips[-1]
    top.start, top.length, top.src_in = 3, 21, 0
    _drag(editor, (3, 40), (-120, 40))
    assert (top.start, top.length, top.src_in) == (3, 21, 0)
    assert 0 <= top.fade_in <= 21 and 0 <= top.fade_out <= 21


@pytest.mark.parametrize("lane", ["volume", "delay"])
def test_automation_click_preserves_redo_and_drag_undo_restores_exact_level(editor, lane):
    state = editor.state
    p = state.project
    lead = p.tracks[0]
    lead.show_automation = True
    lead.automation_lane = lane
    lead.set_envelope(lane, [[210, -7.127]])
    state.push_undo("Change fader")
    lead.volume_db = -5
    editor.undo()
    y = int(editor.lanes._db_to_y(-7.127, 0, lead.height, lane))
    _drag(editor, (210, y), (210, y))
    assert state.undo.can_redo() and not state.undo.can_undo()
    assert p.tracks[0].envelope_points(lane) == [[210, -7.127]]
    _drag(editor, (210, y), (298, y + 3))
    assert not state.undo.can_redo() and p.tracks[0].envelope_points(lane)[0][0] == 298
    editor.undo()
    assert p.tracks[0].envelope_points(lane) == [[210, -7.127]]


def test_range_drag_covers_skipped_lanes_and_shrinks_back_before_cut(editor):
    state = editor.state
    p = state.project
    third = p.add_track("Third")
    p.add_clip_from_array(third, np.full(700, .1, np.float32), 550)
    editor.lanes.mousePressEvent(_event(1350, 40))
    editor.lanes.mouseMoveEvent(_event(500, 240))
    assert state.sel_tracks == {t.id for t in p.tracks}
    editor.lanes.mouseMoveEvent(_event(500, 40))
    editor.lanes.mouseReleaseEvent(_event(500, 40))
    editor.cut()
    assert [t.end for t in p.tracks] == [500, 840, 1250]


def test_ruler_snap_does_not_arm_a_loop_before_song_start(editor):
    state = editor.state
    state.snap = True
    state.project.beat_offset_s = .4
    view = View()
    view.spp = 100
    ruler = Ruler(state, view)
    ruler.mousePressEvent(_event(80, 3))
    ruler.mouseMoveEvent(_event(0, 3))
    ruler.mouseReleaseEvent(_event(0, 3))
    assert state.project.loop == (0, 6400)
    editor.undo()
    assert state.project.loop is None
    ruler.deleteLater()


def _split_front(p, track, top):
    origin = top.start
    for distance in (155, 342, 519):
        top = split_clip(p, track, top, origin + distance)


def test_handle_on_a_partial_tail_replaces_the_fade_and_undo_restores_it(editor):
    p = editor.state.project
    t = p.tracks[0]
    _split_front(p, t, t.clips[-1])
    tail = t.clips[-1]
    assert tail.fade_out == tail.length and tail.fade_out_curve == (0, 322)
    _drag(editor, (tail.start, 6), (tail.start + 40, 6))
    assert tail.fade_in == 0 and tail.fade_out == tail.length - 40 and tail.fade_out_curve is None
    editor.undo()
    assert p.tracks[0].clips[-1].fade_out_curve == (0, 322)
    editor.redo()
    assert p.tracks[0].clips[-1].fade_out_curve is None


@pytest.mark.parametrize("rate", [16000, 11025, 24000])
def test_split_fade_keeps_stereo_blend_on_disk_in_readers_and_in_undo(tmp_path, rate):
    p, t, top = _take(tmp_path)
    before = p.render_track_dry(t)[1]
    path = p.save()
    preview, _ = projects.rough_mix(path, sr=rate)
    original = top.to_dict()
    assert "fade_in_curve" not in original and "fade_out_curve" not in original
    undo = UndoStack(p)
    undo.push("Split")
    _split_front(p, t, top)
    assert all(c.is_comp and c.take == 2 for c in t.clips[1:])
    np.testing.assert_array_equal(p.render_track_dry(t)[1], before)
    for a, b in [(180, 363), (461, 646), (610, 702)]:
        np.testing.assert_array_equal(p.render_track_dry(t, a, b)[1], before[a:b])
    p.save()
    with open(path, encoding="utf-8") as stream:
        saved = json.load(stream)
    assert saved["version"] == 1
    assert saved["tracks"][0]["clips"][2]["fade_in_curve"] == [155, 411]
    reopened = Project.open(path)
    np.testing.assert_array_equal(reopened.render_track_dry(reopened.tracks[0])[1], before)
    np.testing.assert_allclose(vocal_source.load_take(path, f"track:{t.id}", p.sr).audio, before, atol=1e-7)
    np.testing.assert_allclose(projects.rough_mix(path, sr=rate)[0], preview, atol=1e-7)
    np.testing.assert_allclose(projects.rough_mix(path, max_seconds=.031, sr=rate)[0],
                               preview[:round(.031 * rate)], atol=1e-7)
    assert undo.do_undo() == "Split" and p.tracks[0].clips[-1].to_dict() == original
    assert undo.do_redo() == "Split"
    np.testing.assert_array_equal(p.render_track_dry(p.tracks[0])[1], before)


def test_delete_preserves_outside_fades_and_new_fade_invalidates_cache(tmp_path):
    p, t, top = _take(tmp_path)
    before = p.render_track_dry(t)[1]
    delete_range(p, [t], 300, 531)
    before[300:531] = 0
    np.testing.assert_array_equal(p.render_track_dry(t)[1], before)
    piece = t.clips[-1]
    assert piece.fade_in_curve and piece.fade_out_curve
    old = p._track_render_key(t), p._fx_base_key(t), _source_key(t)
    duration = piece.fade_in
    piece.fade_in = 0
    assert piece.fade_in_curve is None and piece.fade_out_curve
    piece.fade_in = duration
    new = p._track_render_key(t), p._fx_base_key(t), _source_key(t)
    assert all(a != b for a, b in zip(old, new))
    # Malformed optional metadata must not disturb ordinary or legacy clips.
    data = dict(piece.to_dict(), fade_in_curve=[-1, 0], future_setting=8)
    assert Clip.from_dict(data).fade_in_curve is None
