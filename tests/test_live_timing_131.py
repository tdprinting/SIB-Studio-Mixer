"""Exercise the queued mixer without opening a device or loading plug-ins."""
import numpy as np
import pytest

from sib_studio.core import dsp, transport
from sib_studio.core.effects import new_instance, process_chain
from sib_studio.core.realtime import LiveRack
from sib_studio.gui.audio_engine import AudioEngine


SR = 16000


def _route(name, rack, samples, **kwargs):
    return dict(id=name, rack=rack, off=0, data=samples, volume_db=0.0, pan=0.0, audible=True, **kwargs)


def _start(engine, start=0, loop=None):
    # Only the producer thread is replaced. Exercise the actual transport and callback.
    engine.set_loop(loop, loop is not None)
    engine.pos = start
    engine.runner.reposition(start, loop)
    engine.playing = engine.runner.running = True
    return engine.runner._queue


def _pull(engine, frames):
    out = np.empty((frames, 2), np.float32)
    engine._out_cb(out, frames, None, None)
    assert not engine.runner.effect_errors and not engine.callback_errors, engine.error
    assert not engine.runner.fallback_frames
    return out


@pytest.mark.parametrize("seek", [0, 3117])
def test_latency_before_modulation_keeps_export_phase_and_insert_envelope(seek):
    engine = AudioEngine()
    engine.configure(sr=SR)
    ctx = {"bpm": 120.0}
    chain = [new_instance("gate", hold_ms=60, ratio=1.0),
             new_instance("tremolo", mode="auto-pan", sync=True, shape="sine", depth=.9),
             new_instance("limiter", lookahead_ms=3, input_db=0.0)]
    off = 137
    chain[1]["automation"] = {"wet": [(0, .3), (5000, .9)]}
    x = np.full((7400, 2), .15, np.float32)
    expected = process_chain(x.copy(), SR, chain, ctx, start=off)
    rack = LiveRack(SR, chain, ctx)
    engine.set_tracks([dict(_route("lead", rack, x), off=off)])
    queue = _start(engine, off + seek)
    for _ in range(5):
        engine.runner._produce(queue)
    heard = np.concatenate([_pull(engine, n) for n in (192, 513, 1001)])
    np.testing.assert_allclose(heard, expected[seek:seek + len(heard)], atol=2e-6)


def test_modulation_added_during_play_inherits_the_delayed_input_clock():
    gate = new_instance("gate", hold_ms=60, ratio=1.0)
    wave = new_instance("tremolo", sync=False, shape="sine", depth=.8)
    x = np.full((2700, 2), .12, np.float32)
    rack = LiveRack(SR, [gate])
    for start in range(0, 1536, 512):
        rack.process(x[start:start + 512])
    rack.update([gate, wave])
    heard = rack.process(x[1536:2048])
    first = 1536 - rack.latency
    expected = process_chain(x, SR, [gate, wave])
    np.testing.assert_allclose(heard, expected[first:first + 512], atol=2e-6)


@pytest.mark.parametrize("was_live", [False, True])
def test_fader_edit_crossing_insert_bypass_keeps_both_sides(was_live):
    engine = AudioEngine()
    engine.configure(sr=SR)
    insert = new_instance("gain", gain_db=6)
    rack = LiveRack(SR, [insert] if was_live else [])
    x = np.repeat(np.linspace(.01, .22, 2500, dtype=np.float32)[:, None], 2, axis=1)
    loop = (100, 725)
    engine.set_tracks([_route("lead", rack, x),
                       _route("other", LiveRack(SR, [new_instance("gain")]), np.zeros_like(x))])
    queue = _start(engine, 100, loop)
    engine.runner._produce(queue)
    rack.update([] if was_live else [insert])
    engine.runner._produce(queue)
    _pull(engine, 387)
    engine.update_track_params("lead", -3.0, 0, True)
    plan = transport.block(engine.pos, 480, loop)
    expected = np.concatenate([x[p:p + n] for p, n, _ in plan.spans])
    expected *= dsp.db_to_lin(-3.0)
    split = engine.runner.block - 387
    expected[:split] *= dsp.db_to_lin(6 if was_live else 0)
    expected[split:] *= dsp.db_to_lin(0 if was_live else 6)
    np.testing.assert_allclose(_pull(engine, 480), expected, atol=2e-6)


@pytest.mark.parametrize("switch", ["mute", "send_off", "automation_off", "source", "pan"])
def test_later_seek_miss_cannot_replay_a_muted_send(switch):
    engine = AudioEngine()
    engine.configure(sr=SR)
    lead = np.full((12000, 2), .12, np.float32)
    harmony = np.full_like(lead, .035)
    # Unity buses isolate stale audio from intentional decay or delay tails.
    engine.set_tracks([
        _route("lead", None, lead, sends={"reverb": 0}),
        _route("harmony", None, harmony, sends={"delay": 0}),
        _route("__send_reverb__", None, lead, bus_rack=LiveRack(SR, [])),
        _route("__send_delay__", None, harmony, bus_rack=LiveRack(SR, [])),
    ])
    queue = _start(engine)
    engine.runner._produce(queue)
    np.testing.assert_allclose(_pull(engine, 512), .31, atol=1e-6)
    engine.update_track_params("lead", 0, -.6 if switch == "pan" else 0, switch != "mute",
                               {"reverb": -60 if switch == "send_off" else 0},
                               {"reverb": [(0, -60)]} if switch == "automation_off" else {})
    if switch == "source":
        engine.replace_track_data("lead", 0, np.zeros_like(lead))
    # Let the producer and output both move past the old settings.
    for _ in range(6):
        engine.runner._produce(queue)
        steady = _pull(engine, 512)
    if switch != "pan":
        np.testing.assert_allclose(steady, .07 if switch in {"mute", "source"} else .19, atol=1e-6)
    engine.seek(7200)
    for _ in range(2):
        out = np.empty((128, 2), np.float32)
        engine._out_cb(out, len(out), None, None)
        np.testing.assert_allclose(out, steady[:len(out)], atol=1e-6)
    assert engine.runner.fallback_frames == 256
