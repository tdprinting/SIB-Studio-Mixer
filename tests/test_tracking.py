"""Shared sends, compensated capture and session playback modes."""
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core import dsp, realtime as rt
from sib_studio.core.capture import CaptureLane, add_takes, usable_takes
from sib_studio.core.effects import new_instance
from sib_studio.core.project import Project
from sib_studio.gui.audio_engine import AudioEngine
from sib_studio.gui.features import FeatureMixin


def test_capture_buffer_preserves_audio_after_an_overrun():
    lane = CaptureLane(4, start=120)
    lane.push(np.array([1, 2, 3, 4]), 4)
    lane.push(np.array([5, 6, 7]), 3)
    lane.drain()
    lane.push(np.array([8, 9]), 2)
    lane.select(0, 9)
    [(start, samples)] = lane.finish(0)
    assert start == 120
    assert lane.gaps == [(4, 7)]
    np.testing.assert_array_equal(samples, [1, 2, 3, 4, 0, 0, 0, 8, 9])


def test_latency_compensation_uses_input_after_a_loop_boundary():
    lane = CaptureLane(32, start=10)
    lane.push(np.arange(15), 15)
    lane.select(1, 5)
    lane.end_take(7)
    lane.select(6, 8)
    takes = lane.finish(2)
    assert [start for start, _ in takes] == [10, 7]
    np.testing.assert_array_equal(takes[0][1], np.arange(3, 8))
    np.testing.assert_array_equal(takes[1][1], np.arange(8, 15))


def test_short_punch_is_saved_and_blends_into_the_original_take(tmp_path):
    project = Project("Punch", sr=8000, folder=str(tmp_path))
    track = project.add_track("Lead")
    original = project.add_clip_from_array(track, np.full(1600, 0.2, np.float32), 0, "Original")
    audio = np.full(480, -0.3, np.float32)
    assert not usable_takes([(400, audio)], project.sr)
    add_takes(project, track, usable_takes([(400, audio)], project.sr, punch=True), punch=True)
    assert track.clips[0] is original
    new_take = track.clips[-1]
    assert (new_take.start, new_take.end, new_take.take) == (400, 880, 2)
    assert new_take.fade_in == new_take.fade_out == 48
    _, rendered = project.render_track_dry(track)
    np.testing.assert_allclose(rendered[[399, 400, 879, 880]], 0.2)
    np.testing.assert_allclose(rendered[448:832], -0.3)


class HeadphoneTestEffect(rt.Proc):
    latency = 3

    def init_state(self):
        self.delay = rt.DelayLine(self.latency)

    def run(self, x):
        return self.delay(x) * 2


@pytest.mark.parametrize("printed", [False, True])
def test_headphone_effects_only_enter_opt_in_recordings(printed, monkeypatch):
    monkeypatch.setitem(rt.LIVE, "gain", HeadphoneTestEffect)
    engine = AudioEngine()
    rack = rt.LiveRack(44100, [new_instance("gain")], mode="input")
    person = dict(id="producer", _in=None, _out=None, in_ch=0, rack_obj=rack, _needs_in=True,
                  _monitor=True, _mon_g=1.0, _rec=True, print_fx=printed)
    engine._graph = dict(duplex=-1, in_bufs={}, out_bufs={}, outs=[-1], main=-1, people=[person])
    monkeypatch.setattr(engine, "person_latency_samples", lambda pid: 2)
    engine.playing = engine.recording = True
    engine._begin_capture()
    engine.rec_start = 0
    engine.rec_end = 5
    data = np.arange(12, dtype=np.float32) * 0.02
    output = np.empty((len(data), 2), np.float32)
    engine._duplex_cb(data[:, None], output, len(data), None, None)
    [(start, take)] = engine.stop()
    assert start == 0
    np.testing.assert_allclose(output[3:, 0], data[:-3] * 2)
    np.testing.assert_allclose(take, data[2:7] * (2 if printed else 1))


class Session(FeatureMixin):
    def __init__(self, project):
        self.state = SimpleNamespace(project=project)
        self.ab_dry = self.ref_mode = False

    def _live_mode(self):
        return not self.ab_dry


def test_live_sends_match_export_after_inserts_automation_and_fader(tmp_path, monkeypatch):
    p = Project("Tracking", sr=16000, folder=str(tmp_path))
    t = p.add_track("Hook")
    t.fx = [new_instance("gain", gain_db=3)]
    t.volume_db = -6.0
    t.pan = -1.0
    t.automation = [[0, -9], [1000, -3]]
    t.sends = {"reverb": -3.0, "delay": -60.0}
    t.send_automation = {"delay": [[0, -60], [650, -60], [880, -3], [1300, -12], [2100, -60]]}
    p.sends["reverb"]["fx"] = [new_instance("reverb", decay_s=4.0, wet_only=True, mix=100)]
    p.sends["delay"]["fx"] = [new_instance("delay", sync=False, time_ms=25, wet_only=True, mix=100)]
    x = np.zeros((2300, 2), np.float32)
    x[[21, 880, 2260]] = 0.2
    p.add_clip_from_array(t, x, 180, "Hook")
    assert p.mix_end() > p.length + 3 * p.sr

    session = Session(p)
    routes = session._engine_tracks()
    assert session._stale_sends() == []
    assert len([t for t in routes if t.get("bus_rack") is not None]) == 2
    engine = AudioEngine()
    engine.configure(sr=p.sr, blocksize=256)
    engine.set_tracks(routes)
    monkeypatch.setattr(engine.runner, "_run", lambda stop: None)
    engine._start_runner()
    engine.playing = True
    expected = p.mixdown(master=False)
    out = np.empty_like(expected)
    try:
        for start in range(0, len(out), 256):
            block = out[start:start + 256]
            queue = engine.runner._queue
            while queue.produced < queue.consumed + len(block):
                engine.runner._produce(queue)
            engine._out_cb(block, len(block), None, None)
        assert engine.runner.fallback_frames == 0
        assert out[:, 1].max() > 0.0001  # a hard-left track still sends before pan
        assert np.max(np.abs(out[p.length + 3 * p.sr:])) > 1e-6
        np.testing.assert_allclose(out, expected, atol=1e-5)
    finally:
        engine.stop()


def test_freeze_keeps_effects_and_clips_and_survives_reopen(tmp_path):
    p = Project("Freeze", folder=str(tmp_path))
    t = p.add_track("Lead")
    t.fx = [new_instance("gain", gain_db=5)]
    p.add_clip_from_array(t, np.full((900, 2), 0.08, np.float32), 0, "Lead")
    t.frozen = True
    p.render_track(t)
    entry = next(route for route in Session(p)._engine_tracks() if route["id"] == t.id)
    assert not entry.get("rack")
    np.testing.assert_allclose(entry["data"], 0.08 * dsp.db_to_lin(5), atol=1e-6)
    reopened = Project.open(p.save()).tracks[0]
    assert reopened.frozen
    assert reopened.fx == t.fx
    assert reopened.clips[0].file_id == t.clips[0].file_id


def test_edited_plugin_state_is_prepared_before_the_processing_block(monkeypatch):
    from sib_studio.core import plugins

    loaded = []
    monkeypatch.setattr(plugins, "available", lambda: True)

    def load(path, name, state):
        loaded.append((path, state))
        return SimpleNamespace(process=lambda a, sr, reset: a * (2 if state == "second" else 1))

    monkeypatch.setattr(plugins, "load", load)
    effect = new_instance("vst3", path="test.vst3", state="first")
    track = rt.LiveRack(48000, [effect])
    effect["params"]["state"] = "second"
    track.update([effect])
    assert loaded == [("test.vst3", "first"), ("test.vst3", "second")]
    x = np.full((512, 2), 0.1, np.float32)
    np.testing.assert_allclose(track.process(x), 0.2)
    assert len(loaded) == 2
    assert not rt.LiveRack(48000, [effect], mode="input")
    assert not rt.can_print_input([effect])
