"""Sample-exact render shortcuts for short comparisons and long masters."""
from types import SimpleNamespace

import numpy as np
import pytest
from scipy import signal

from sib_studio.core import dsp, render_dsp
from sib_studio.core.beatgen import engine as E, sends, texture


def _audio(n, channels=2):
    x = np.random.default_rng(453).standard_normal((n, channels)).astype(np.float32)*.135
    x[::23] = 0.
    return x


def test_strikes_share_only_the_same_filter_design(monkeypatch):
    cache = {}
    calls = []

    def original(a, sr, hz, kind):
        sos = butter(2, min(.94, 2*hz/sr), btype=kind, output="sos")
        return signal.sosfilt(sos.astype(np.float32), a, axis=0)

    butter = signal.butter
    def count(*args, **kw):
        calls.append(args)
        return butter(*args, **kw)
    monkeypatch.setattr(signal, "butter", count)
    x = _audio(4800)[:, 0]
    for i, (rate, hz, kind) in enumerate([(24000, 185, "highpass"), (24000, 185, "highpass"),
                                          (24000, 185, "lowpass"), (44100, 185, "lowpass")]):
        wave = x if i == 0 else -x
        expected = original(wave, rate, hz, kind)
        np.testing.assert_array_equal(texture._filter(wave, rate, hz, kind, cache), expected)
    assert len(calls) == 3
    texture._filter(x, 24000, 185, "highpass", {})
    assert len(calls) == 4


def test_room_return_does_not_copy_planar_history_or_change_its_level(monkeypatch):
    sr = 24000
    n = 192*1037+97
    stereo = _audio(n)
    wet = stereo[::-1].copy()
    planar = np.asfortranarray(stereo)
    a, b = wet.copy(), wet.copy()
    sends.duck_return(a, stereo, sr, 101, .48)
    sends.duck_return(b, planar, sr, 101, .48)
    np.testing.assert_array_equal(a, b)

    # The dry signal still belongs to the caller on an automatic room send.
    config = dict(enabled=True, seed=25, tone=1, route="night", air=.73)
    plan = dict(style="trap", sounds={"melody": "live:felt"}, treatment=config, bpm=101)
    route = SimpleNamespace(dry=False, level=.72, duck=True, room="auto", octave=True)
    monkeypatch.setattr(sends, "route", lambda p, k: route)
    monkeypatch.setattr(texture, "_bloom", lambda *args, **kw: wet.copy())
    actual = texture.print_part(planar, sr, plan, "melody")
    expected = wet.copy()
    sends.duck_return(expected, planar, sr, 101, .5)
    np.testing.assert_array_equal(actual, stereo + expected*(.39*.73*.72))
    np.testing.assert_array_equal(planar, stereo)


@pytest.mark.parametrize("channels", [1, 2])
def test_level_and_crossover_are_sample_exact_across_block_joins(channels):
    sr = 24000
    x = _audio(dsp._PRINT_FRAMES+619, channels)
    original = x.copy()
    mag = np.abs(x).max(axis=1)
    pk = float(mag.max())
    active = mag[mag > max(1.e-4, pk*.06)]
    scale = min(.20/float(np.sqrt(np.mean(active**2))), .85/pk)
    np.testing.assert_array_equal(E._rms_level(x), x*scale)

    settings = [dict(threshold_db=-22., ratio=1.7, gain_db=g) for g in (0., -.9, .33)]
    with render_dsp.rendering():
        lo = dsp.sosfilt(signal.butter(4, 200., "lowpass", fs=sr, output="sos"), x)
        rest = x-lo
        hi = dsp.sosfilt(signal.butter(4, 4000., "highpass", fs=sr, output="sos"), rest)
        expected = np.zeros_like(x)
        for piece, setting in zip((lo, rest-hi, hi), settings):
            expected += dsp.compressor(piece, sr, -22., 1.7, 10, 100)*dsp.db_to_lin(setting["gain_db"])
        actual = dsp.multiband_compressor(x, sr, bands=settings)
    np.testing.assert_array_equal(actual, expected)
    np.testing.assert_array_equal(x, original)
    assert actual.dtype == np.float32
