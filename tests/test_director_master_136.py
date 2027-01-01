"""Transient headroom, gain accounting and compatibility on automatic masters."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import finisher as finish


def _plan(**overrides):
    data = dict(style="trap", director=dict(version=1, mode="pulse", pocket=2),
                design=dict(studio_finisher=1, session_mix=1, mix_pass=1, print_dynamics=1))
    data.update(overrides)
    return data


def _signal(sr):
    t = np.arange(4*sr)/sr
    kick = .48*np.sin(2*np.pi*62*t)*np.exp(-31*(t % .5))
    hold = .087*np.sin(2*np.pi*48*t) + .024*np.sin(2*np.pi*360*t)
    return np.column_stack((kick+hold, kick+.89*hold)).astype(np.float32)


def test_gain_budget_is_bounded_and_uses_both_channels():
    x = _signal(24000)
    for a in (x, x[:, ::-1], x*1.e-6, x*10, np.zeros_like(x), x[:0]):
        for g in (-9., 0., 1., 5., 11.):
            total, early = finish._split_gain(a, g, -1.4, 1.1)
            if g <= 0:
                assert (total, early) == (g, 0.)
            else:
                assert 0 <= early <= min(10.5, total) and g-1.4 <= total <= g
                if not a.size or np.max(abs(a)) < .001:
                    assert (total, early) == (g, 0.)
    assert finish._split_gain(x, 10., -1.4, 1.1) == finish._split_gain(x[:, ::-1], 10., -1.4, 1.1)
    assert finish._split_gain(np.full_like(x, .85), 10., -1.4, 1.1) == (10., 0.)


@pytest.mark.parametrize("sr", (12000, 24000, 44100))
def test_protect_attacks_and_tell_the_truth_about_both_gains(sr):
    x = _signal(sr)
    p = _plan()
    before, source = deepcopy(p), x.copy()
    new, g, report = finish.finish_master(x, sr, p, return_gain=True, return_report=True)
    old, prev = finish.finish_master(x, sr, _plan(director={}), return_report=True)
    assert report.gain_db == round(g, 2) and report.gain_db >= report.pre_limit_db > 0.
    assert "Drum attack" in report.summary() and not prev.pre_limit_db
    assert np.isfinite(new).all() and report.after.true_peak_db <= -1.38
    assert abs(report.after.lufs-prev.after.lufs) < 2.5
    def contrast(a):
        bars = a.reshape(8, sr//2, 2)[1:-1]
        return 20*np.log10(bars[:, :round(.08*sr)].std()/bars[:, round(.23*sr):round(.32*sr)].std())
    assert contrast(new) > contrast(old) + 1.
    np.testing.assert_array_equal(x, source)
    assert p == before


def test_auto_settings_and_bypasses_are_stable():
    sr = 12000
    x = _signal(sr)
    p = _plan()
    def read(plan, **overrides):
        return finish.finish_master(x, sr, plan, return_report=True, **overrides)[1].pre_limit_db
    assert read(p) > 0.
    assert read(_plan(style="rage", design=dict(p["design"], print_dynamics=0))) > 0.
    assert read(_plan(edited_parts=["drums"], gains=dict(melody=.1))) == read(p)
    assert read(p, profile_override="modern_punch") == 0.
    assert read(p, target_lufs=-15.) == 0.
    for path in (None, _plan(director={}), _plan(director={"pocket": 1, "version": 1}),
                 _plan(director=dict(p["director"], mode="classic")), _plan(style="country"),
                 _plan(vocal_fit=True), _plan(instrument_clip=True), _plan(sketch=True),
                 _plan(design=dict(p["design"], session_mix=0)),
                 _plan(finisher=dict(unmask=False)), _plan(finisher=dict(profile="vocal_ready"))):
        assert not read(path)


def test_no_gain_or_nan_from_silence():
    audio = np.zeros((24000, 2), dtype=np.float32)
    out, r = finish.finish_master(audio, 24000, _plan(), return_report=True)
    np.testing.assert_array_equal(out, audio)
    assert not r.pre_limit_db
