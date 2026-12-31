"""Drive the real producer and callback in a fixed order, without devices or sleeps."""
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.effects import new_instance
from sib_studio.core.realtime import LiveRack
from sib_studio.gui import audio_engine


def test_variable_callback_can_overlap_the_planned_gap_and_ready_audio():
    e = audio_engine.AudioEngine()
    r, q = e.runner, e.runner._queue
    q.resume_at = q.produced = 128
    r._produce(q)
    # A single callback spanning the end of the gap uses fallback throughout.
    assert r.take(np.empty((256, 2), np.float32), e.tracks) == (False, None)
    assert r.misses == 1 and not q.missed_deadline
    assert r.take(np.empty((384, 2), np.float32), e.tracks) == (True, None)
    assert r.take(np.empty((128, 2), np.float32), e.tracks) == (False, None)
    assert r.misses == 2 and q.missed_deadline


@pytest.mark.parametrize("device_frames", [128, 512])
@pytest.mark.parametrize("overloaded", [False, True])
def test_stall_reserve_and_resumption(monkeypatch, device_frames, overloaded):
    e = audio_engine.AudioEngine()
    e.blocksize = device_frames
    r = e.runner
    x = np.repeat(np.linspace(.01, .2, e.sr * 2, dtype=np.float32)[:, None], 2, axis=1)
    rack = LiveRack(e.sr, [new_instance("gain", gain_db=-6)])
    e.set_tracks([dict(id="v", off=0, data=x, volume_db=0.0, pan=0.0, audible=True, rack=rack)])
    r.reposition(0, None)
    e.playing = r.running = True
    while r.queued_frames < r.lead:
        r._produce(r._queue)
    prefill = r.queued_frames
    heard = []
    now = 0.0

    def consume(frames):
        nonlocal now
        for _ in range(frames // device_frames):
            out = np.empty((device_frames, 2), np.float32)
            e._out_cb(out, len(out), None, None)
            heard.append(out)
            now += device_frames / e.sr

    # Hold the worker through the prefill and six additional DSP chunks.
    stalled = 6 * r.block
    consume(prefill + stalled)
    assert r.fallback_frames == stalled
    stop = threading.Event()
    produce = r._produce
    reserves = []

    def step(q):
        nonlocal now
        produce(q)
        reserves.append(r.lead_s)
        # A healthy worker matches playback. A saturated one takes twice
        # the device period, missing even the promised resumption deadline.
        consume((2 if overloaded else 1) * r.block)
        if not overloaded and len(reserves) in (10, 11):
            now += 12  # advance through two stable reserve decay intervals
        if len(reserves) == 24:
            stop.set()

    monkeypatch.setattr(audio_engine, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(r, "_produce", step)
    # A regression should fail the simulation immediately instead of waiting for a device.
    monkeypatch.setattr(r, "_wake", SimpleNamespace(empty=lambda: False,
                        get=lambda timeout: pytest.fail("worker idled during fixed-rate playback")))
    r._run(stop)
    assert e.callback_errors == r.effect_errors == 0, e.error
    assert r.fallback_frames == r.misses * device_frames
    if overloaded:
        assert r.lead_s == r.MAX_LEAD_S
        assert r.fallback_frames > stalled + 6 * r.block
        return

    # The full 60 ms gap is rounded up to the next device period. At 512
    # frames this gives six additional dry callbacks after the six late ones.
    guard = ((int(.06 * e.sr) + device_frames - 1) // device_frames) * device_frames
    assert r.fallback_frames == r.longest_fallback == stalled + guard
    assert reserves[:10] == pytest.approx([r.LEAD_S * 1.4] * 10)
    assert r.LEAD_S < reserves[10] < reserves[9]
    assert r.lead_s == r.LEAD_S
    actual = np.concatenate(heard)
    expected = x[:len(actual)] * 10 ** (-6 / 20)
    resume = prefill + stalled + guard
    expected[prefill:resume] = x[prefill:resume]
    np.testing.assert_allclose(actual, expected, atol=2e-6)
