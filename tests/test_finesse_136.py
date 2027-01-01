"""Adaptive center detail on directed stereo prints."""
import numpy as np
import pytest

from sib_studio.core import analysis
from sib_studio.core.beatgen import finisher as F, session_finish as G


def _plan(**kw):
    return dict(style="trap", design=dict(studio_finisher=1, mix_pass=1,
                                         session_mix=1, print_dynamics=1), **kw)


def _guide():
    return G.targets(_plan(), F.resolve_profile(_plan()))


def _song(sr, upper=.006):
    t = np.arange(sr*5)/sr

    def note(hz):
        return np.sin(2*np.pi*hz*t)

    center = .08*note(50)+.1*note(420)+.028*note(1250)+upper*note(2400)
    side = .035*note(600)+.009*note(2200)
    # A few loud, short backbeats and a written rest.
    center[sr:sr+sr//30] += .46*note(2400)[sr:sr+sr//30]
    x = np.column_stack((center+side, center-side)).astype(np.float32)
    x[-sr//2:] = 0.
    return x


@pytest.mark.parametrize("sr", [16000, 24000, 44100, 48000])
def test_detail_rides_between_backbeats_and_preserves_bass_stereo_and_rests(sr):
    x = _song(sr)
    y = x.copy()
    amount = G.center_detail(y, sr, _guide())
    assert .3 < amount <= 3.8
    np.testing.assert_allclose(y[:, 0]-y[:, 1], x[:, 0]-x[:, 1], atol=6.e-8)
    assert not y[-sr//2:].any()

    def change(a, b, hz):
        def level(z):
            return abs(np.fft.rfft(z[a:b].mean(axis=1))[round(hz*(b-a)/sr)])
        return 20*np.log10(level(y)/level(x))

    assert 1. < change(2*sr, 3*sr, 2400) <= amount+.05
    assert abs(change(2*sr, 3*sr, 50)) < .01
    assert abs(change(sr+sr//100, sr+sr//50, 2400)) < .15
    # Periodic center across a block join with the same phase one second earlier.
    a = round(2.8*sr/65536)*65536
    np.testing.assert_allclose(y[a-16:a+16], y[a-sr-16:a-sr+16], atol=3.e-6)


def test_detail_does_not_fill_an_empty_band_or_push_a_bright_mix():
    sr = 24000
    for x in (_song(sr, .04), _song(sr, 0.), _song(sr)[:sr*2],
              np.zeros_like(_song(sr)), _song(sr)*.002):
        before = x.copy()
        assert G.center_detail(x, sr, _guide()) == 0.
        np.testing.assert_array_equal(x, before)


def test_detail_finisher_guards_and_print_ceiling(monkeypatch):
    sr = 24000
    p = _plan()
    x = _song(sr)
    original = x.copy()
    y, report = F.finish_master(x, sr, p, return_report=True)
    np.testing.assert_array_equal(x, original)
    assert any(name.startswith("Center detail") for name, hz, db in report.eq_moves)
    assert y.dtype == np.float32 and np.all(np.isfinite(y))
    assert analysis.true_peak_db(y, sr) <= -1.38

    def unexpected(*args):
        pytest.fail("The protected print must skip the detail ride")

    monkeypatch.setattr(G, "center_detail", unexpected)
    F.finish_master(x, sr, p, spectral_balance=False)
    F.finish_master(x, sr, p, profile_override="vocal_ready")
    F.finish_master(x, sr, p, profile_override="nashville_warm")
    F.finish_master(x, sr, _plan(length="loop"))
    F.finish_master(x, sr, _plan(sounds={"counter": "live:voxair"}))
    F.finish_master(x, sr, _plan(vocal_fit={"take": 1}))
    F.finish_master(x, sr, dict(p, design=dict(p["design"], session_mix=0)))
