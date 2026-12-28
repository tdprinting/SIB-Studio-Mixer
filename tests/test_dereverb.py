import numpy as np
import pytest
from scipy import signal

from sib_studio.core import dereverb, dsp, realtime
from sib_studio.core.effects import new_instance, process_chain
from sib_studio.core.fx_audition import render_preview
from sib_studio.core.project import Project


def vocal_fixture(sr):
    """Three articulated syllables and a deterministic diffuse room response."""
    dry = np.zeros(round(2.6 * sr), np.float32)
    starts, durations = (.20, .90, 1.62), (.24, .29, .22)
    attack = np.zeros(len(dry), dtype=bool)
    body = attack.copy()
    tail = attack.copy()
    for i, (start, length) in enumerate(zip(starts, durations)):
        t = np.arange(round(sr * length)) / sr
        phase = 2 * np.pi * ((134 + 10 * i) * t + 2 * t * t)
        syllable = sum(.12 * np.sin(h * phase) / h for h in range(1, 18))
        syllable *= np.clip(t / .012, 0, 1) * np.clip((length - t) / .028, 0, 1)
        a = round(start * sr)
        dry[a:a + len(t)] = syllable * (.8 + .2 * np.sin(2 * np.pi * 5.2 * t))
        attack[a:a + round(.07 * sr)] = True
        body[a + round(.07 * sr):a + len(t) - round(.03 * sr)] = True
        tail[a + len(t) + round(.012 * sr):a + len(t) + round(.15 * sr)] = True
    t = np.arange(round(.70 * sr)) / sr
    room = np.random.default_rng(910).standard_normal(len(t)) * np.exp(-6.9078 * t / .68)
    room[:round(sr * .034)] = 0
    room *= .72 / np.linalg.norm(room)
    room[0] = 1
    wet = signal.fftconvolve(dry, room)[:len(dry)].astype(np.float32)
    return dry, wet, attack, body, tail


def _change_db(before, after, mask):
    return float(dsp.lin_to_db(np.linalg.norm(after[mask]) / np.linalg.norm(before[mask])))


def test_dereverb_tames_synthetic_tails_and_preserves_attacks_and_voicing():
    sr = 24000
    dry, wet, attack, body, tail = vocal_fixture(sr)
    before = new_instance("dereverb", amount=0)
    np.testing.assert_array_equal(process_chain(wet, sr, [before])[:, 0], wet)
    normal = dereverb.suppress(wet, sr)[:, 0]
    strong = dereverb.suppress(wet, sr, amount=100)[:, 0]
    assert _change_db(wet, normal, tail) < -2.4
    assert _change_db(wet, strong, tail) < _change_db(wet, normal, tail) - .8
    assert abs(_change_db(wet, strong, attack)) < .15
    assert abs(_change_db(wet, strong, body)) < .15
    assert abs(_change_db(dry, dereverb.suppress(dry, sr)[:, 0], body)) < .15


@pytest.mark.parametrize("sr", [8000, 44100, 96000])
def test_short_silent_and_stereo_signals_preserve_shape_and_alignment(sr):
    assert dereverb.suppress(np.empty(0), sr).shape == (0, 1)
    np.testing.assert_array_equal(dereverb.suppress(np.zeros((241, 2), np.float32), sr), 0)
    short = np.array([.1, -.2, .3], np.float32)
    np.testing.assert_array_equal(dereverb.suppress(short, sr)[:, 0], short)
    x = vocal_fixture(sr)[1][:sr]
    stereo = np.column_stack((x, -.5 * x))
    y = dereverb.suppress(stereo, sr, focus="Mid")
    assert y.shape == stereo.shape and np.isfinite(y).all()
    np.testing.assert_allclose(y[:, 1], -.5 * y[:, 0], atol=2e-7)


def test_focus_decay_and_batch_state_change_the_expected_tail(monkeypatch):
    sr = 24000
    t = np.arange(round(sr * .65)) / sr
    region = (t > .26) & (t < .43)
    amp = np.where(t < .23, 1.0, .18 * np.exp(-5 * (t - .23)))
    tone = (.18 * amp * (np.sin(2 * np.pi * 192 * t) + np.sin(2 * np.pi * 4700 * t))).astype(np.float32)
    low = dereverb.suppress(tone, sr, amount=80, focus="Low")[:, 0]
    high = dereverb.suppress(tone, sr, amount=80, focus="High")[:, 0]
    slow = dereverb.suppress(tone, sr, amount=80, decay_s=1.5)[:, 0]
    fast = dereverb.suppress(tone, sr, amount=80, decay_s=.3)[:, 0]
    assert np.linalg.norm(slow[region]) < np.linalg.norm(fast[region])
    lowpass = lambda a: dsp.lowpass(a, sr, 500, order=4)[region]
    highpass = lambda a: dsp.highpass(a, sr, 3000, order=4)[region]
    assert np.linalg.norm(lowpass(low)) < np.linalg.norm(lowpass(high)) * .72
    assert np.linalg.norm(highpass(high)) < np.linalg.norm(highpass(low)) * .72
    monkeypatch.setattr(dereverb, "_FFT_BATCH", 7)
    np.testing.assert_allclose(dereverb.suppress(tone, sr, amount=80, focus="Low")[:, 0], low, atol=2e-7)


def test_project_render_audition_automation_and_cancellation(tmp_path):
    sr = 16000
    p = Project("Room Cleanup", sr=sr, folder=str(tmp_path))
    track = p.add_track("Lead")
    effect = new_instance("dereverb", amount=65, output_db=4)
    track.fx = [effect, new_instance("gain", gain_db=-2)]
    off = sr // 3
    p.add_clip_from_array(track, vocal_fixture(sr)[1], off)
    assert realtime.split_chain(track.fx) == 1
    assert not realtime.can_print_input([effect])
    base = p.live_input(track)
    assert base is not None and base[0] == off and base[2] == 1
    rendered = p.render_track(track)[1]
    finished_live = realtime.LiveRack(sr, track.fx[1:]).process(base[1])
    np.testing.assert_allclose(finished_live[:len(rendered)], rendered, atol=2e-7)
    [(_, wet_stem)] = list(p.stems(end=off + len(rendered)))
    np.testing.assert_allclose(wet_stem, p.mixdown(end=off + len(rendered), master=False), atol=2e-7)
    span = (off, off + 2 * sr)
    with_trim = render_preview(p, "track", track, track.fx, 0, span).buffers
    effect["params"]["output_db"] = 0
    without_trim = render_preview(p, "track", track, track.fx, 0, span).buffers
    assert np.max(np.abs(with_trim[2])) > .002
    np.testing.assert_array_equal(with_trim[2], without_trim[2])
    effect["automation"] = {"wet": [[0, 0.0]]}
    np.testing.assert_array_equal(render_preview(p, "track", track, track.fx, 0, span).buffers[2], 0)
    reopened = Project.open(p.save())
    assert reopened.track(track.id).fx[0]["params"] == effect["params"]
    del effect["automation"]
    checks = iter([False, False, True])
    with pytest.raises(InterruptedError):
        process_chain(np.tile(rendered, (3, 1)), sr, [effect], cancel=lambda: next(checks))
