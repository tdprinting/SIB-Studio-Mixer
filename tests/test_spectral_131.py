"""Spectral repair on synthetic layers. No playback or physical devices."""
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from sib_studio.core import dsp
from sib_studio.core.project import Project
from sib_studio.gui import main_window
from sib_studio.gui.features import FeatureMixin
from sib_studio.gui.state import StudioState
from sib_studio.gui.tool_panels import SpectralPanel


SR = 8000


def tone(n, gain=.3):
    return (gain * np.cos(2 * np.pi * 1000 * np.arange(n) / SR)).astype(np.float32)


@pytest.mark.parametrize("length", [0, 1, 3, 19, 75, 392, 1023, 1024, 2047])
def test_short_or_empty_spectral_data_is_finite(length):
    x = np.column_stack([tone(length), -tone(length)])
    f, t, db = dsp.spectrogram_db(x, SR)
    assert db.shape == (len(f), len(t)) and np.isfinite(db).all()
    if length:
        assert db.max() > -60  # Opposing stereo channels still have energy.
    y = dsp.spectral_attenuate(x, SR, 0, length, 700, 1300, -40)
    assert y.shape == x.shape and np.isfinite(y).all()
    np.testing.assert_allclose(y[:, 0], -y[:, 1], atol=1e-6)


def test_small_box_between_fft_frames_changes_only_requested_samples():
    x = tone(8000)[:, None]
    y = dsp.spectral_attenuate(x, SR, 672, 832, 800, 1200, -35)
    np.testing.assert_array_equal(y[:672], x[:672])
    np.testing.assert_array_equal(y[832:], x[832:])
    assert np.max(abs(y[710:790])) < .03
    for args in ((0, 0, 400, 2000, -20), (-100, -50, 0, 800, -20),
                 (0, 800, 1000, 1000, -20), (0, 800, 800, 1200, 0)):
        np.testing.assert_array_equal(dsp.spectral_attenuate(x, SR, *args), x)


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    song = Project("Spectral", SR, folder=str(tmp_path / "song"))
    track = song.add_track("Lead")
    state = StudioState()
    state.set_project(song)
    panel = SpectralPanel(state)
    panel.canvas.resize(400, 240)
    win = SimpleNamespace(state=state, spectral=panel, engine=SimpleNamespace(recording=False),
                          _busy=False, _error=pytest.fail, track=track, jobs=[])
    win._process_bg = main_window.MainWindow._process_bg.__get__(win)
    panel.apply_box.connect(lambda data: FeatureMixin._apply_spectral(win, data))
    monkeypatch.setattr(main_window, "run_task", lambda job, done, error: win.jobs.append((job, done)))
    yield win
    panel.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert app is QApplication.instance()


def drag(canvas, start, end):
    for kind, pos, buttons in ((QEvent.MouseButtonPress, start, Qt.LeftButton),
                               (QEvent.MouseButtonRelease, end, Qt.NoButton)):
        point = QPointF(*pos)
        event = QMouseEvent(kind, point, point, Qt.LeftButton, buttons, Qt.NoModifier)
        QCoreApplication.sendEvent(canvas, event)


def test_reverse_outside_drag_clamps_and_bad_second_drag_disarms_box(studio):
    panel = studio.spectral
    studio.state.project.add_clip_from_array(studio.track, tone(29), 335)
    panel.show_spec()
    assert not panel.canvas.img.isNull()
    drag(panel.canvas, (400, 240), (-120, -25))
    assert panel.sel == pytest.approx((0., 29 / SR, 40., SR / 2))
    assert panel.apply_btn.isEnabled()
    panel.gain.setValue(0)
    assert not panel.apply_btn.isEnabled()
    panel.gain.setValue(-20)
    drag(panel.canvas, (50, 40), (250, 40))
    assert panel.sel is None and panel.canvas.box is None and not panel.apply_btn.isEnabled()
    panel._apply()
    assert not studio.jobs


@pytest.mark.parametrize("reason", ["replace", "track", "trim", "selection", "mute", "silent"])
def test_old_box_cannot_edit_new_material(studio, tmp_path, reason):
    panel, state = studio.spectral, studio.state
    song = state.project
    clip = song.add_clip_from_array(studio.track, tone(3200), 500)
    panel.show_spec()
    panel._box(.03, .24, 500, 1400)
    assert panel.apply_btn.isEnabled()
    if reason == "replace":
        state.set_project(Project(folder=str(tmp_path / "other")))
    elif reason == "track":
        state.set_current_track(song.add_track("Double").id)
    elif reason == "trim":
        clip.length -= 10
        state.modified([studio.track.id])
    elif reason == "selection":
        state.selection_changed.emit()
    elif reason == "mute":
        clip.muted = True
        panel.show_spec()
    else:
        clip.file_id = song.pool.add_array(np.zeros(3200, np.float32), "Silence")
        panel.show_spec()
    panel._apply()
    assert not studio.jobs and panel.src is None and panel.sel is None
    assert panel.canvas.img is None and not panel.apply_btn.isEnabled()


def test_only_audible_parts_of_stacked_takes_are_repaired_and_undoable(studio):
    p, lane, panel = studio.state.project, studio.track, studio.spectral
    under = p.add_clip_from_array(lane, tone(9000), 2000)
    under.src_in, under.length = 200, 6000
    hidden = p.add_clip_from_array(lane, tone(600), 4400)
    top = p.add_clip_from_array(lane, tone(2500, .4), 4000)
    top.src_in, top.length = 300, 2000
    muted = p.add_clip_from_array(lane, tone(5000), 3000)
    muted.muted = True
    adjacent = p.add_clip_from_array(lane, tone(100), 6800)
    studio.state.sel_start, studio.state.sel_end = 2400, 7600
    before = [c.file_id for c in lane.clips]
    panel.show_spec()
    panel._box(800 / SR, 4400 / SR, 800, 1200)
    panel._apply()
    job, done = studio.jobs.pop()
    result = job(None)
    assert [c.file_id for c in lane.clips] == before
    done(result)
    assert [hidden.file_id, muted.file_id, adjacent.file_id] == [before[1], before[3], before[4]]
    for clip, fid, regions in ((under, before[0], [(1400, 2200), (4200, 5000)]),
                               (top, before[2], [(300, 2300)])):
        original, output = p.pool.get(fid), p.pool.get(clip.file_id)
        outside = np.ones(len(output), bool)
        for a, b in regions:
            outside[a:b] = False
            assert np.max(np.abs(output[a + 100:b - 100])) < .04
        np.testing.assert_array_equal(output[outside], original[outside])
    assert len(studio.state.undo.undo) == 1 and not panel.apply_btn.isEnabled()
    assert studio.state.undo.do_undo() == "Spectral repair"
    assert [c.file_id for c in p.tracks[0].clips] == before


def test_crossfade_repairs_both_sources_only_where_audible(studio):
    p, lane, panel = studio.state.project, studio.track, studio.spectral
    lower = p.add_clip_from_array(lane, tone(4000), 0)
    upper = p.add_clip_from_array(lane, tone(2000), 1000)
    upper.fade_in = upper.fade_out = 400
    original = p.pool.get(lower.file_id)
    studio.state.sel_start, studio.state.sel_end = 1000, 3000
    panel.show_spec()
    panel._box(0., .25, 800, 1200)
    panel._apply()
    job, done = studio.jobs.pop()
    done(job(None))
    edited = p.pool.get(lower.file_id)
    np.testing.assert_array_equal(edited[1399:2601], original[1399:2601])
    assert abs(edited[1200, 0]) < .04 and abs(edited[2800, 0]) < .04
    assert abs(p.pool.get(upper.file_id)[900, 0]) < .04


def test_silent_box_and_late_take_cannot_commit_or_clear_redo(studio, tmp_path):
    p, lane, panel = studio.state.project, studio.track, studio.spectral
    p.add_clip_from_array(lane, np.r_[tone(2000), np.zeros(2000, np.float32)], 0)
    studio.state.push_undo("Adjust fader")
    studio.state.undo.do_undo()
    lane = p.tracks[0]
    p.dirty = False
    panel.show_spec()
    panel._box(.31, .49, 700, 1300)
    panel._apply()
    job, done = studio.jobs.pop()
    done(job(None))
    assert not p.dirty and studio.state.undo.can_redo() and len(p.pool.files) == 1
    panel._box(.01, .22, 700, 1300)
    panel._apply()
    job, done = studio.jobs.pop()
    result = job(None)
    p.add_clip_from_array(lane, tone(2000, .4), 0)
    done(result)
    assert studio.state.undo.can_redo() and not studio.state.undo.can_undo()
    assert len(p.pool.files) == 2 and len(list(tmp_path.rglob("*.wav"))) == 2
