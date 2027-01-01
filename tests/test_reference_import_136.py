"""Streaming analysis, original-rate sampling and a hit-free import."""
import json

import numpy as np
import pytest
from scipy import signal

from sib_studio.core.beatgen import drums, reference as R


def _song(sr=22050, bpm=144, bars=40):
    step = 15/bpm
    x = np.zeros(round(sr*(bars*16*step+.4)), np.float32)
    kit = {k: drums.synth_hit(k, sr) for k in ("kick", "snare", "hat")}

    def tap(at, voice, gain):
        j = round((.25+at*step)*sr)
        section = x[j:j+len(kit[voice])]
        section += kit[voice][:len(section)]*gain

    for bar in range(bars):
        base = 16*bar
        if bar < 4 or 16 <= bar < 20 or bar >= 36:
            tap(base, "hat", .04)
            continue
        hook = 8 <= bar < 16 or 24 <= bar < 32
        for k in ((0, 3, 6, 10) if bar%2 else (0, 6, 11)):
            tap(base+k, "kick", .8 if hook else .55)
        tap(base+8, "snare", .7)
        for j in range(0, 16, 2 if hook else 4):
            tap(base+j, "hat", .36 if hook else .18)
    return x


def test_kit_free_import_has_the_same_clock_and_cuts_no_audio(monkeypatch):
    x = _song()
    full, hits = R.analyse(x, 22050)
    assert "kick" in hits and full["kit_id"] == R.kit_id(hits, 22050)
    for name in ("extract_hits", "_extract_808", "kit_id"):
        monkeypatch.setattr(R, name, lambda *a: pytest.fail("Kit extraction ran during a hit-free import"))
    ticks = []
    clean, empty = R.analyse(x, 22050, lambda step, t: ticks.append(t), kit=False)
    assert empty == {} and clean["kit"] == [] and "kit_id" not in clean
    for name in ("bpm", "key_name", "offset", "progression", "grids", "style", "half", "shape", "balance"):
        assert full[name] == clean[name]
    assert len(clean["balance"]) == 6
    assert clean["bpm"] == pytest.approx(144, abs=.1) and clean["half"] is True
    assert clean["offset"] == pytest.approx(.25, abs=.035)
    shape = clean["shape"]
    assert len(shape["bars"]) == sum(s[1] for s in shape["sections"]) == 40
    assert ticks == sorted(ticks) and ticks[-1] == 1.
    json.dumps(clean, allow_nan=False)


@pytest.mark.parametrize("sr", [16000, 44100, 48000])
def test_resampling_tiling_and_stereo_kit(sr):
    rng = np.random.default_rng(21)
    x = rng.uniform(-.2, .2, size=(12*sr+907, 2)).astype(np.float32)
    a = R._audio(x, sr)
    np.testing.assert_allclose(a, signal.resample_poly(x.mean(axis=1), R.TSR, sr), atol=1e-6)
    for size, step in ((1024, R.HOP), (4096, 1024)):
        tiles = [s for _, _, s in R._spectra(a, R.TSR, size, step)]
        _, _, z = signal.stft(a, fs=R.TSR, nperseg=size, noverlap=size-step)
        np.testing.assert_allclose(np.hstack(tiles), abs(z), atol=1e-6)
    hits = R.extract_hits(x, sr, {"kick": [.25], "snare": [.8], "hat": [1.]}, None, None)
    assert len(hits["kick"]) == int(.42*sr) and hits["kick"].ndim == 1
    assert all(np.isfinite(voice).all() for voice in hits.values())


def test_reject_silence_and_corrupt_media_and_omit_form_when_incomplete(monkeypatch):
    for bad in (np.zeros(5*16000), np.full(5*16000, np.nan), np.ones(16000)):
        with pytest.raises(ValueError):
            R.analyse(bad, 16000, kit=False)
    x = _song()
    monkeypatch.setattr(R, "MAX_SECONDS", 48)
    features, _ = R.analyse(x, 22050, kit=False)
    assert features["duration"] == 48. and "shape" not in features
    monkeypatch.setattr(R, "MAX_SECONDS", 480)
    monkeypatch.setattr(R, "MAX_BARS", 24)
    features, _ = R.analyse(x, 22050, kit=False)
    assert features["n_bars"] > 24 and "shape" not in features


def test_major_key_uses_major_scale_for_progression():
    # detect_key reports title case, theory.SCALES uses lower case.
    source = np.zeros(5*22050, np.float32)
    assert R._progression(source, 120, 0., 0, "Major") == [0, 5, 3, 4]
    assert R._progression(source, 120, 0., 0, "Minor") == [0, 5, 6, 4]
