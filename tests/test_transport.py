"""Transport, capture, and playback through the real callback without an audio device."""
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core import dsp, realtime as rt, transport
from sib_studio.core.effects import new_instance
from sib_studio.gui.audio_engine import AudioEngine


@pytest.mark.parametrize(("pos", "frames", "loop", "stop", "expected"), [
    (512, 512, (136, 700), None, ([(512, 188, True), (136, 324, False)], 460, False)),
    (-3, 8, (2, 4), None, ([(-3, 7, True), (2, 1, False)], 3, False)),
    (4, 5, (2, 4), None, ([(2, 2, True), (2, 2, True), (2, 1, False)], 3, False)),
    (2, 5, None, 4, ([(2, 2, False)], 4, True)),
])
def test_transport_block_preserves_all_frames_up_to_stop(pos, frames, loop, stop, expected):
    result = transport.block(pos, frames, loop, stop)
    assert (list(result.spans), result.next_position, result.ended) == expected
    if stop is None:
        assert transport.advance(pos, frames, loop) == result.next_position


def test_master_preview_repeats_short_loop_inside_callback_and_stops_at_end():
    engine = AudioEngine()
    engine.master_buffer = np.repeat(np.linspace(0, 0.9, 10, dtype=np.float32)[:, None], 2, axis=1)
    engine.pos = 4
    engine.loop = (2, 5)
    engine.loop_enabled = True
    engine.playing = True
    out = np.empty((8, 2), np.float32)
    engine._out_cb(out, len(out), None, None)
    np.testing.assert_array_equal(out, engine.master_buffer[[4, 2, 3, 4, 2, 3, 4, 2]])
    assert engine.pos == 3

    engine.stop_at = 6
    engine.loop_enabled = False
    engine.seek(5)
    engine._out_cb(out, len(out), None, None)
    np.testing.assert_array_equal(out[0], engine.master_buffer[5])
    assert not out[1:].any()
    assert engine.pos == 6
    assert not engine.playing


def capture(engine, source, frames):
    engine._graph = {
        "duplex": -1, "in_bufs": {}, "outs": [-1], "main": -1,
        "people": [{"id": "producer", "_in": None, "_out": None, "in_ch": 0, "_needs_in": True,
                    "_monitor": False, "_rec": True}],
    }
    engine._begin_capture()
    engine.playing = engine.recording = True
    engine._duplex_cb(source[:, None], np.empty((frames, 2), np.float32), frames, None, None)
    # The fake graph has no device latency.
    engine._graph = None
    return engine.stop()


def test_capture_splits_takes_at_exact_loop_boundaries():
    engine = AudioEngine()
    engine.rec_start = engine.pos = 5
    engine.loop = (2, 7)
    engine.loop_enabled = True
    source = np.arange(11, dtype=np.float32)
    takes = capture(engine, source, len(source))
    assert [pos for pos, _ in takes] == [5, 2, 2]
    assert [len(samples) for _, samples in takes] == [2, 5, 4]
    np.testing.assert_array_equal(np.concatenate([samples for _, samples in takes]), source)


def test_count_in_and_punch_capture_only_the_requested_samples():
    engine = AudioEngine()
    engine.pos = -2
    engine.rec_start = 1
    engine.rec_end = 5
    engine.stop_at = 6
    engine.loop = (2, 4)
    engine.loop_enabled = True
    source = np.arange(10, dtype=np.float32)
    [(position, samples)] = capture(engine, source, len(source))
    assert position == 1
    assert engine.pos == 6
    np.testing.assert_array_equal(samples, source[3:7])


def test_punch_waits_for_compensated_input_and_restores_loop(monkeypatch):
    engine = AudioEngine()
    engine.configure(sr=8000)
    engine.set_loop((100, 200), True)
    graph = {
        "duplex": -1, "in_bufs": {}, "outs": [-1], "main": -1,
        "people": [{"id": "producer", "_in": None, "_out": None, "in_ch": 0,
                    "_needs_in": True, "_monitor": False, "_rec": True}],
    }
    monkeypatch.setattr(engine, "_open", lambda need_input: setattr(engine, "_graph", graph))
    monkeypatch.setattr(engine, "person_latency_samples", lambda pid: 4700)
    engine.record(300, punch_out=900, preroll=100)
    assert engine.active_loop is None
    assert engine.stop_at == 5600
    source = np.arange(5400, dtype=np.float32) / 8000
    for start in range(0, len(source), 256):
        block = source[start:start + 256]
        engine._duplex_cb(block[:, None], np.empty((len(block), 2), np.float32), len(block), None, None)
    assert engine.pos == 5600 and not engine.playing
    [(start, take)] = engine.stop()
    assert start == 300
    np.testing.assert_array_equal(take, source[4800:5400])
    assert engine.active_loop == (100, 200)


class SampleDelay(rt.Proc):
    """An exact latency-reporting processor with no gain or tone changes."""

    def init_state(self):
        self.latency = int(self.sr // 750)
        self.delay = rt.DelayLine(self.latency)

    def clear(self):
        self.delay.reset()

    def run(self, x):
        return self.delay(x)


def test_live_alignment_includes_first_samples_and_survives_variable_callbacks(monkeypatch):
    monkeypatch.setitem(rt.LIVE, "gain", SampleDelay)
    engine = AudioEngine()
    engine.configure(sr=48000, blocksize=128)
    engine.loop = (401, 844)
    engine.loop_enabled = True
    mono = (np.arange(1000) % 117 * 0.006).astype(np.float32)
    mono[0] = 0.75
    audio = np.repeat(mono[:, None], 2, axis=1)
    racks = [rt.LiveRack(48000, [new_instance("gain") for _ in range(count)]) for count in (1, 2)]
    engine.set_tracks([dict(id=str(i), off=0, data=audio, volume_db=-6.020599913, pan=0.0, audible=True, rack=rack)
                       for i, rack in enumerate(racks)])
    engine._start_runner()
    engine.playing = True
    try:
        for frames in (129, 444, 127, 821):
            out = np.empty((frames, 2), np.float32)
            plan = transport.block(engine.pos, frames, engine.loop)
            expected = np.concatenate([audio[p:p + n] for p, n, _ in plan.spans])
            engine._out_cb(out, frames, None, None)
            np.testing.assert_allclose(out, expected, atol=1e-6)
        assert engine.runner.fallback_frames == 0
    finally:
        engine.stop()


def test_seek_discards_prepared_blocks_from_the_previous_timeline(monkeypatch):
    engine = AudioEngine()
    engine.set_tracks([dict(id="v", off=0, data=np.full((3000, 2), 0.1, np.float32), volume_db=0.0,
                            pan=0.0, audible=True, rack=rt.LiveRack(44100, [new_instance("gain", gain_db=6.0)]))])
    # Drive production explicitly to test the first callback after a seek without worker races.
    monkeypatch.setattr(engine.runner, "_run", lambda stop: None)
    engine._start_runner()
    engine.playing = True
    out = np.empty((128, 2), np.float32)
    try:
        engine._out_cb(out, 128, None, None)
        assert out[0, 0] > 0.19
        engine.seek(800)
        for _ in range(2):
            engine._out_cb(out, 128, None, None)
            np.testing.assert_allclose(out, 0.1)
        assert engine.pos == 1056
        assert engine.runner.fallback_frames == engine.runner.longest_fallback == 256
    finally:
        engine.stop()


def test_prepared_mix_keeps_wet_tracks_through_an_immediate_fader_edit(monkeypatch):
    engine = AudioEngine()
    audio = np.full((3000, 2), 0.12, np.float32)
    fx = new_instance("gain", gain_db=6.0)
    extra = np.full((3000, 2), 0.025, np.float32)
    points = [[0, -12.0], [1000, 0.0]]
    engine.set_tracks([dict(id="lead", off=0, data=audio, volume_db=0.0, pan=0.0, audible=True,
                            auto=points, extra=(0, extra), rack=rt.LiveRack(44100, [fx]))])
    monkeypatch.setattr(engine.runner, "_run", lambda stop: None)
    engine._start_runner()
    engine.playing = True
    try:
        for frames, pan, trim in ((210, 0.0, 0.0), (435, -0.6, -7.0)):
            engine.update_track_params("lead", trim, pan, True)
            pos = engine.pos
            out = np.empty((frames, 2), np.float32)
            envelope = dsp.db_to_lin(np.interp(np.arange(pos, pos + frames), [0, 1000], [-12.0, 0.0]))
            expected = (audio[pos:pos + frames] * dsp.db_to_lin(6.0) + extra[pos:pos + frames])
            expected = expected * envelope[:, None] * np.asarray(dsp.pan_gains(pan)) * dsp.db_to_lin(trim)
            engine._out_cb(out, frames, None, None)
            np.testing.assert_allclose(out, expected, atol=1e-6)
        assert engine.runner.fallback_frames == 0
    finally:
        engine.stop()


def test_deadline_miss_prefers_a_matching_track_render(monkeypatch):
    engine = AudioEngine()
    fx = new_instance("gain", gain_db=6.0)
    rack = rt.LiveRack(44100, [fx])
    data = np.full((3000, 2), 0.1, np.float32)
    extra = np.full((3000, 2), 0.023, np.float32)
    cached = np.full((3000, 2), 0.224, np.float32)
    engine.set_tracks([dict(id="lead", off=0, data=data, volume_db=0.0, pan=0.0, audible=True,
                            rack=rack, extra=(0, extra), fallback=(rack.revision, 0, cached))])
    monkeypatch.setattr(engine.runner, "_run", lambda stop: None)
    engine._start_runner()
    engine.playing = True
    out = np.empty((128, 2), np.float32)
    try:
        engine.seek(800)
        engine._out_cb(out, 128, None, None)
        np.testing.assert_allclose(out, 0.224)
        fx["params"]["gain_db"] = 2
        rack.update([fx])
        engine._out_cb(out, 128, None, None)
        np.testing.assert_allclose(out, 0.123)
        assert engine.runner.fallback_frames == 256
    finally:
        engine.stop()


def test_callback_reports_device_flags_and_finishes_after_a_failure(monkeypatch):
    engine = AudioEngine()
    engine.playing = True
    out = np.ones((64, 2), np.float32)

    def fail(*args):
        raise RuntimeError("test failure")

    monkeypatch.setattr(engine, "_process", fail)
    engine._out_cb(out, len(out), None, SimpleNamespace(input_overflow=True, output_underflow=True))
    assert engine.callback_errors == engine.input_overflows == engine.output_underflows == 1
    assert not engine.playing and not out.any()
    assert "test failure" in engine.error
