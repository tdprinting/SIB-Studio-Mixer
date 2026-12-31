"""Real-time effects, the multi-device clock bridge and the live track runner (no audio hardware needed)."""
import time

import numpy as np
import pytest

from sib_studio.core import dsp, realtime as rt
from sib_studio.core.effects import REGISTRY, new_instance

SR = 44100
CTX = dict(bpm=90.0, key_root=9, key_scale="Minor", a4=440.0)


def _voice(seconds=4.0, f=140.0):
    n = int(SR * seconds)
    t = np.arange(n) / SR
    ph = 2 * np.pi * np.cumsum(f * (1 + 0.03 * np.sin(2 * np.pi * 0.7 * t))) / SR
    v = sum(np.sin(k * ph) / k for k in range(1, 10))
    env = (np.sin(2 * np.pi * 1.3 * t) > -0.2) * (0.3 + 0.7 * np.abs(np.sin(2 * np.pi * 2.1 * t)))
    m = (v * env * 0.25).astype(np.float32)
    return np.stack([m, np.roll(m, 40) * 0.9], axis=1).astype(np.float32)


def _run_live(chain, x, block=512, ctx=CTX):
    rack = rt.LiveRack(SR, chain, ctx)
    lat = rack.latency
    xin = np.vstack([x, np.zeros((lat + block, 2), np.float32)])
    out = [rack.process(xin[s:s + block]) for s in range(0, len(xin) - block + 1, block)]
    return np.concatenate(out)[lat:lat + len(x)]


def _err_db(a, b):
    k = int(0.5 * SR)
    a, b = a[k:-k], b[k:-k]
    return 20 * np.log10(np.sqrt(np.mean((a - b) ** 2)) / max(np.sqrt(np.mean(b ** 2)), 1e-9) + 1e-12)


@pytest.mark.parametrize("eid", ["eq", "compressor", "gate", "limiter", "saturation", "reverb", "delay", "chorus",
                                 "phaser", "multiband", "tube_comp", "doubler"])
def test_live_effect_matches_offline_render(eid):
    x = _voice()
    inst = new_instance(eid)
    d = REGISTRY[eid]
    ref = dsp.as2d(d.fn(x.copy(), SR, {**d.defaults(), **inst["params"]}, CTX))
    if ref.shape[1] == 1:
        ref = np.repeat(ref, 2, axis=1)
    assert _err_db(_run_live([inst], x), ref) < -40


def test_a_stacked_lead_chain_matches_and_is_fast_enough():
    x = _voice(6.0)
    chain = [new_instance(e) for e in ("eq", "compressor", "deesser", "saturation", "delay", "reverb", "limiter")]
    from sib_studio.core.effects import process_chain
    ref = process_chain(x.copy(), SR, chain, CTX)
    t0 = time.perf_counter()
    y = _run_live(chain, x)
    per_block = (time.perf_counter() - t0) / (len(x) / 512)
    assert _err_db(y, ref) < -30
    assert per_block < 512 / SR          # faster than real time (one 11.6 ms block)


def test_split_chain_renders_only_up_to_the_last_offline_effect():
    ch = [new_instance("noise_reduction"), new_instance("sib_tune"), new_instance("eq"), new_instance("reverb")]
    assert rt.split_chain(ch) == 2
    ch[1]["enabled"] = False
    assert rt.split_chain(ch) == 1
    assert rt.split_chain([new_instance("eq"), new_instance("compressor")]) == 0


def test_settings_change_is_heard_on_the_next_block():
    x = np.full((2048, 2), 0.25, np.float32)
    inst = new_instance("gain", gain_db=0.0)
    rack = rt.LiveRack(SR, [inst], CTX)
    a = rack.process(x[:512])
    rack.prepare_block()
    inst["params"]["gain_db"] = -6.0
    rack.update([inst], CTX)
    # A producer may already have measured the previous revision's latency for this block.
    np.testing.assert_allclose(rack.process_prepared(x[:512]), a)
    b = rack.process(x[512:1024])
    assert np.allclose(a, 0.25) and np.allclose(b, 0.25 * 10 ** (-6 / 20), atol=1e-4)


@pytest.mark.parametrize("prime", ["none", "pending", "late"])
def test_deesser_frequency_change_measures_only_the_new_band(prime):
    inst = new_instance("deesser", freq=3500)
    rack = rt.LiveRack(SR, [inst], CTX)
    x = _voice(.20, f=530)
    rack.process(x[:4096])
    detector = rack.revision[0].processor
    low = detector.thr_auto
    assert low is not None
    inst["params"]["threshold_db"] = -3
    rack.update([inst], CTX)
    rack.process(x[4096:4352])
    assert detector.thr_auto == low
    if prime != "none":
        rack.prime(x)
        measured = detector._primed
        assert measured is not None
    inst["params"]["freq"] = 11000
    rack.update([inst], CTX)
    if prime == "late":
        # Simulate an old-band measurement finishing just after the edit.
        rack.prepare_block()
        detector._primed = measured
    quiet = np.zeros((256, 2), np.float32)
    rack.process(quiet)
    assert detector.thr_auto is None
    rack.process(x[:2048])
    fresh = rt.LiveRack(SR, [inst], CTX)
    fresh.process(quiet)
    fresh.process(x[:2048])
    assert detector.thr_auto == pytest.approx(fresh.revision[0].processor.thr_auto, abs=.01)
    assert detector.thr_auto < low - 12


def test_deesser_rate_limits_empty_percentile_retries_then_recovers(monkeypatch):
    rack = rt.LiveRack(SR, [new_instance("deesser")], CTX, mode="input")
    detector = rack.revision[0].processor
    analyze = detector._auto_thr
    calls = []

    def count(levels, full):
        calls.append(len(full))
        return analyze(levels, full)

    monkeypatch.setattr(detector, "_auto_thr", count)
    steady = np.full((256, 2), .05, np.float32)
    for _ in range(24):
        rack.process(steady)
    assert detector.thr_auto is None and len(calls) == 1
    for block in np.split(_voice(.3)[:48 * 256], 48):
        rack.process(block)
    assert detector.thr_auto is not None and len(calls) == 2


@pytest.mark.parametrize("active", [(2, 3, 4, 5, 6), (0, 1, 2), (3,), (1, 4, 6), (), tuple(range(7))])
def test_predelayed_partition_history_wraps_without_changing_the_sound(active):
    from scipy.signal import fftconvolve

    rng = np.random.default_rng(1537)
    block = 32
    ir = np.zeros((7, block, 2), np.float32)
    for index in active:
        ir[index] = rng.standard_normal((block, 2)) * .02
    ir = ir.reshape(-1, 2)[:-5]
    x = rng.standard_normal((block*41, 2)).astype(np.float32)
    conv = rt.PConv(block)
    conv.set_ir(ir)
    if active:
        contiguous = active[-1]-active[0]+1 == len(active)
        assert (conv.dense or conv.span is not None) == contiguous
    actual = np.concatenate([conv(x[i:i+block]) for i in range(0, len(x), block)])
    np.testing.assert_allclose(actual, fftconvolve(x, ir, axes=0)[:len(x)], atol=2e-6)
    conv.reset()
    assert not conv(np.zeros((block, 2), np.float32)).any()


def test_convolution_shares_partitions_but_keeps_independent_resettable_histories():
    from scipy.signal import fftconvolve

    rng = np.random.default_rng(223)
    ir = rng.standard_normal((400, 2)).astype(np.float32) * 0.03
    impulse = rt._Impulse(ir)
    first, other = (rt.TwoStageConv(B=32, factor=3) for _ in range(2))
    for conv in (first, other):
        conv.set_ir(impulse)
    assert first.head.spectra is other.head.spectra
    assert first.tail.spectra is other.tail.spectra
    x = rng.standard_normal((768, 2)).astype(np.float32)
    first.phase = 2
    first.reset()
    actual = np.concatenate([first(x[i:i + 32]) for i in range(0, len(x), 32)])
    target = fftconvolve(x, ir, axes=0)[:len(x)]
    np.testing.assert_allclose(actual, target, atol=2e-6)
    zeros = np.zeros((32, 2), np.float32)
    assert not other(zeros).any()
    first.reset()
    assert not first(zeros).any()


def test_live_tune_pulls_a_sharp_note_into_key():
    n = int(SR * 1.5)
    t = np.arange(n) / SR
    f_in = 220.0 * 2 ** (0.4 / 12)                       # A3, 40 cents sharp (A is in A minor)
    ph = 2 * np.pi * f_in * t
    x = (0.3 * (np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph))).astype(np.float32)
    inst = new_instance("sib_tune", retune_ms=0.0, key="A", scale="Minor")
    rack = rt.LiveRack(SR, [inst], CTX, mode="input")
    st = np.repeat(x[:, None], 2, axis=1)
    out = np.concatenate([rack.process(st[s:s + 256]) for s in range(0, n - 255, 256)])[:, 0]
    f_out, _ = rt._yin(out[int(0.8 * SR): int(0.8 * SR) + 2048], SR, 60, 900)
    cents = 1200 * np.log2(f_out / 220.0)
    assert abs(cents) < 12, cents


def test_drift_buffer_keeps_two_clocks_in_step():
    from sib_studio.gui.audio_engine import DriftBuffer
    for speed in (1.002, 0.998):             # the reader's device clock runs 0.2 % fast, then 0.2 % slow
        buf = DriftBuffer(2, SR)
        block = np.zeros((512, 2), np.float32)
        w, t_real, fills = 0, 0.0, []
        for step in range(int(60 * SR / 480)):          # one minute of audio
            t_real += 480 / (SR * speed)                # writer: 512-sample blocks on its own clock
            while w + 512 <= t_real * SR + 512:
                buf.write(block)
                w += 512
            buf.read(480)
            if step > 500:
                fills.append(buf.w - buf.r)
        assert buf.underruns <= 1
        assert max(fills) < 3 * buf.target and min(fills) > 0


def _reverb_engine(x):
    from sib_studio.gui.audio_engine import AudioEngine
    e = AudioEngine()
    inst = new_instance("reverb", mix=40.0)
    rack = rt.LiveRack(SR, [inst], CTX)
    e.set_tracks([dict(id="v", off=0, data=x, volume_db=0.0, pan=0.0, audible=True, rack=rack)])
    e.pos = 0
    e.playing = True
    return e, inst


def test_reverb_runner_meets_two_ms_processing_budget():
    # Retain the accelerated test's 2 ms budget for the actual work. Time both
    # paths on one thread so scheduler delays cannot count against DSP speed.
    e, _ = _reverb_engine(_voice(3.0))
    r = e.runner
    r.reposition(0, None)
    r.running = True
    while r.queued_frames < r.lead:
        r._produce(r._queue)
    out = np.zeros((512, 2), np.float32)
    blocks = int(2.0 * SR / len(out))
    start = time.thread_time()
    for _ in range(blocks):
        e._out_cb(out, len(out), None, None)
        r._produce(r._queue)
    elapsed = time.thread_time() - start
    assert e.callback_errors == r.effect_errors == r.misses == 0, e.error
    assert elapsed / blocks < 0.002


def test_engine_plays_live_racks_through_the_runner():
    x = _voice(3.0)
    e, inst = _reverb_engine(x)
    e.runner.start(0)
    try:
        out = np.zeros((512, 2), np.float32)
        got = []
        for _ in range(int(2.0 * SR / 512)):
            # The device consumes 512 samples per period. A 2 ms timer drained
            # the 100 ms reserve in 18 ms and measured unrelated host stalls.
            deadline = time.monotonic() + len(out) / SR
            e._out_cb(out, 512, None, None)
            got.append(out.copy())
            time.sleep(max(0, deadline - time.monotonic()))
        y = np.concatenate(got)
    finally:
        e.runner.stop()
        e.playing = False
    ref = REGISTRY["reverb"].fn(x.copy(), SR, {**REGISTRY["reverb"].defaults(), **inst["params"]}, CTX)
    k = int(0.5 * SR)
    n = len(y)
    assert e.callback_errors == e.runner.effect_errors == 0, e.error
    assert e.runner.misses <= 2
    assert _err_db(y[k:n], ref[k:n]) < -30
