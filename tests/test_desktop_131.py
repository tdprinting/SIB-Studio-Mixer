"""Synthetic desktop sessions, no input or output devices."""
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core import dsp
from sib_studio.core.effects import new_instance
from sib_studio.core.project import Project, UndoStack, delete_range, split_clip
from sib_studio.core.realtime import LiveRack
from sib_studio.gui import main_window as gui
from sib_studio.gui.audio_engine import AudioEngine
from sib_studio.gui.panels import ChannelStrip, ReturnStrip
from sib_studio.gui.state import StudioState
from sib_studio.gui.timeline import TrackHeader


def test_split_and_remove_range_preserve_take_order(tmp_path):
    project = Project(folder=str(tmp_path))
    track = project.add_track("Takes")
    old = project.add_clip_from_array(track, np.full(200, .1, np.float32), 0)
    new = project.add_clip_from_array(track, np.full(125, .2, np.float32), 25)
    before = project.render_track_dry(track)[1]
    split_clip(project, track, old, 70)
    assert track.clips[-1] is new
    np.testing.assert_array_equal(project.render_track_dry(track)[1], before)
    delete_range(project, [track], 80, 90)
    before[80:90] = 0
    np.testing.assert_array_equal(project.render_track_dry(track)[1], before)


def test_undo_does_not_restore_old_save_as_name(tmp_path):
    project = Project("Original", folder=str(tmp_path))
    history = UndoStack(project)
    history.push("Add lead")
    project.add_track("Lead")
    project.save(tmp_path / "New Song.sibproj")
    assert not project.dirty
    history.do_undo()
    assert project.dirty and project.name == "New Song" and not project.tracks
    history.do_redo()
    assert project.name == "New Song" and project.tracks[0].name == "Lead"


@pytest.mark.parametrize("dry", [False, True])
@pytest.mark.parametrize("fades", [(0, 0), (1, 1), (30, 77), (140, 96), (640, 580)])
def test_window_reads_only_requested_samples_and_preroll(monkeypatch, tmp_path, dry, fades):
    project = Project(sr=16000, folder=str(tmp_path))
    track = project.add_track("Lead")
    track.fx = [new_instance("gain", gain_db=4.)]
    track.fx_bypass = dry
    track.automation = [[0, -1.2], [700, -8.0]]
    project.add_clip_from_array(track, np.full(450, .125, np.float32), 270)
    samples = np.linspace(-.3, .4, 240, dtype=np.float32)
    clip = project.add_clip_from_array(track, samples, 300)
    clip.src_in, clip.length, clip.gain_db = 12, 170, -2.0
    clip.fade_in, clip.fade_out = fades
    weights = dsp.apply_fade(np.ones(clip.length, np.float32), *fades)[:, 0]
    expected = np.full(450, .125, np.float32)
    expected[30:200] *= 1.0 - weights
    expected[30:200] += samples[12:182] * dsp.db_to_lin(-2.) * weights
    np.testing.assert_allclose(project.render_track_dry(track)[1][:, 0], expected, atol=1e-7)
    if not dry:
        expected *= dsp.db_to_lin(4.)
    expected *= project.automation_gain(track.automation, 270, len(expected))
    expected = np.pad(expected, (270, 200))
    original = project.render_track_dry
    requests = []

    def observe(t, start=None, end=None):
        requests.append((start, end))
        return original(t, start, end)

    monkeypatch.setattr(project, "render_track_dry", observe)
    for start in (280, 300, 328, 410, 453, 520, 705, 750):
        offset, part = project.render_track_window(track, start, start + 45, preroll_s=20 / project.sr)
        assert requests[-1] == (start if dry else max(270, start - 20), start + 45)
        assert offset == start
        np.testing.assert_allclose(part[:, 0], expected[start:start + 45], atol=1e-7)


@pytest.fixture
def session(tmp_path):
    state = StudioState()
    project = Project(sr=16000, folder=str(tmp_path))
    project.add_track("Lead")
    state.set_project(project)
    return SimpleNamespace(state=state, engine=SimpleNamespace(recording=False), _busy=False,
                           _typing=lambda *args: False, _cur=lambda: project.tracks[0],
                           rec_track=project.tracks[0], _error=pytest.fail)


@pytest.mark.parametrize("preparing", [True, False])
def test_recording_targets_survive_project_history_and_preview_commands(session, preparing):
    session.engine.recording = not preparing
    session._busy = preparing
    state = session.state
    state.push_undo("First edit")
    state.push_undo("Second edit")
    state.undo.do_undo()
    lead = session.rec_track = state.project.tracks[0]
    toggles = []
    session.a_ab = session.a_master_prev = SimpleNamespace(setChecked=toggles.append)
    session.ab_dry = False
    for name in ("undo", "redo", "delete_track"):
        getattr(gui.MainWindow, name)(session)
    gui.MainWindow.restore_version(session, "unused")
    gui.MainWindow._ab_toggled(session, True)
    gui.MainWindow._master_prev_toggled(session, True)
    assert toggles == [False, False]
    assert state.project.track(lead.id) is lead
    assert len(state.undo.undo) == len(state.undo.redo) == 1


@pytest.mark.parametrize("action", ["replace", "vocals"])
def test_import_failure_and_project_switch_leave_timeline_intact(session, action, monkeypatch, tmp_path):
    project = session.state.project
    beat = project.add_track("Beat", kind="beat")
    clip = project.add_clip_from_array(beat, np.full(100, .2, np.float32), 75)
    project.dirty = False
    callbacks = []
    monkeypatch.setattr(gui, "run_task", lambda job, done, err: callbacks.append((done, err)))
    errors = []
    session._error = errors.append
    if action == "replace":
        gui.MainWindow._import_beat_file(session, "new.wav", beat)
    else:
        gui.MainWindow._import_vocals(session, ["a.wav", "b.wav"], None, 20)
    done, failed = callbacks[0]
    failed("decode failure")
    assert errors == ["decode failure"]
    assert beat.clips == [clip] and len(project.tracks) == 2
    assert not project.dirty and not session.state.undo.can_undo()
    other = Project(folder=str(tmp_path / "other"))
    session.state.set_project(other)
    done(clip.file_id if action == "replace" else [clip.file_id])
    assert not other.dirty and not other.tracks
    assert beat.clips == [clip]


def test_rapid_gain_and_envelope_changes_are_both_audible_on_next_block():
    slot = new_instance("gain", gain_db=0.)
    rack = LiveRack(48000, [slot])
    slot["params"]["gain_db"] = -6.
    rack.update([slot])
    slot["automation"] = {"wet": [[0, .5]]}
    rack.update([slot])
    source = np.ones((512, 2), np.float32)
    np.testing.assert_allclose(rack.process(source), .5 + .5 * dsp.db_to_lin(-6.), atol=1e-7)


def test_reenabling_live_rack_uses_current_audio_even_if_another_lane_stayed_live():
    engine = AudioEngine()
    slot = new_instance("gain", gain_db=-6.)
    rack = LiveRack(engine.sr, [slot])
    audio = np.repeat(np.arange(4096, dtype=np.float32)[:, None] / 8192, 2, axis=1)
    engine.set_tracks([dict(id=tid, off=0, data=audio, volume_db=0., pan=0., audible=True, rack=fx)
                       for tid, fx in (("vocal", rack), ("beat", LiveRack(engine.sr, [new_instance("gain")])))])
    runner = engine.runner
    runner.reposition(0, None)
    queue = runner._queue
    runner._produce(queue)
    rack.update([])
    runner._produce(queue)
    runner._produce(queue)
    rack.update([slot])
    runner._produce(queue)
    expected = audio[3 * runner.block:4 * runner.block] * dsp.db_to_lin(-6.)
    np.testing.assert_allclose(queue.fifo[-1].wet["vocal"], expected, atol=1e-7)
    assert runner.effect_errors == 0


def test_mixer_drag_is_one_undo_point_and_preserves_unmodified_live_audio(session):
    app = gui.QApplication.instance() or gui.QApplication([])
    state = session.state
    project = state.project
    track = session.rec_track
    track.fx = [new_instance("gain")]
    clip = project.add_clip_from_array(track, np.ones(500, np.float32), 0)
    source = project.live_input(track)[1]
    initial_volume = track.volume_db
    strip = ChannelStrip(state, track)
    assert track.name in strip.fader.accessibleName()
    assert track.name in strip.m.accessibleName()
    assert not state.undo.can_undo()
    strip.fader.setSliderDown(True)
    for value in (-45, -41, -32, -27):
        strip.fader.setValue(value)
    strip.fader.setSliderDown(False)
    assert track.volume_db == -2.7 and len(state.undo.undo) == 1
    strip.m.click()
    assert len(state.undo.undo) == 2 and track.mute
    state.undo.do_undo()
    assert not project.track(track.id).mute and project.track(track.id).volume_db == -2.7
    state.undo.do_undo()
    restored = project.track(track.id)
    assert restored.volume_db == initial_volume and restored.clips[0].id == clip.id
    assert project.live_input(restored, compute=False)[1] is source
    state.push_undo("Move a clip")
    restored.clips[0].start += 100
    project.live_input(restored)
    state.undo.do_undo()
    assert project.live_input(project.track(track.id), compute=False) is None
    strip.deleteLater()
    app.processEvents()


def test_role_pan_and_send_controls_are_named_and_undoable(session):
    app = gui.QApplication.instance() or gui.QApplication([])
    state = session.state
    track = session.rec_track
    header = TrackHeader(state, track)
    bus = ReturnStrip(state, "delay")
    master = ChannelStrip(state)
    assert "Lead" in header.r.accessibleName()
    assert "Delay" in bus.fader.accessibleName()
    assert "Master" in master.fader.accessibleName()
    header.role.setCurrentText("Double")
    assert len(state.undo.undo) == 1
    header.pan.setValue(95)
    bus.fader.setValue(-30)
    master.fader.setValue(-35)
    assert len(state.undo.undo) == 4
    for _ in range(4):
        state.undo.do_undo()
    assert state.project.track(track.id).role == "Lead" and state.project.master_volume_db == 0.
    for widget in (header, bus, master):
        widget.deleteLater()
    app.processEvents()


@pytest.mark.parametrize("loop", [None, (41, 265)])
def test_live_meter_follows_heard_audio_including_automation_and_partial_blocks(loop):
    engine = AudioEngine()
    engine.set_loop(loop, loop is not None)
    audio = np.full((4000, 2), .1, np.float32)
    audio[190:210] = .3
    rack = LiveRack(engine.sr, [new_instance("gain", gain_db=6.)])
    engine.set_tracks([dict(id="lead", off=0, data=audio, volume_db=-2., pan=.3, audible=True,
                            rack=rack, auto=[[0, -6.], [255, 0.]])])
    runner = engine.runner
    runner.reposition(0, loop)
    runner.running = engine.playing = True
    try:
        for _ in range(3):
            runner._produce(runner._queue)
        heard = []
        for n in (100, 456, 227, 720):
            block = np.empty((n, 2), np.float32)
            engine._out_cb(block, n, None, None)
            heard.append(block)
            expected = np.max(np.abs(np.concatenate(heard)[-700:]), axis=0)
            np.testing.assert_allclose(engine.track_levels(window=700)["lead"], expected, atol=1e-7)
        assert engine.callback_errors == runner.misses == 0
    finally:
        engine.stop()


@pytest.mark.parametrize("matching_render", [True, False])
def test_meter_abandons_wet_history_on_underrun_and_matches_fallback(matching_render):
    engine = AudioEngine()
    audio = np.full((2000, 2), .2, np.float32)
    rack = LiveRack(engine.sr, [new_instance("gain", gain_db=6.)])
    fallback = (rack.revision if matching_render else object(), 0, audio * .75)
    engine.set_tracks([dict(id="lead", off=0, data=audio, volume_db=-1., pan=-.2, audible=True,
                            rack=rack, fallback=fallback)])
    runner = engine.runner
    runner.reposition(0, None)
    runner.running = engine.playing = True
    try:
        runner._produce(runner._queue)
        for expected_misses in (0, 1):
            out = np.empty((runner.block, 2), np.float32)
            engine._out_cb(out, len(out), None, None)
            assert runner.misses == expected_misses
            np.testing.assert_allclose(engine.track_levels()["lead"], np.max(np.abs(out), axis=0), atol=1e-7)
    finally:
        engine.stop()
