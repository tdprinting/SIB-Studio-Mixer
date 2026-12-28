"""Deterministic microphone-like signals for offline melody entry."""
import numpy as np
import pytest

from sib_studio.core.beatgen.humming import detect


def _hum(sr, key, length=.38, volume=.18, vibrato=.32, second=.57, attack=True):
    t = np.arange(round(sr * length)) / sr
    pitch = key + vibrato * np.sin(2 * np.pi * 5.1 * t)
    phase = 2 * np.pi * np.cumsum(440 * 2**((pitch-69)/12)) / sr
    env = volume * (1 + .08 * np.sin(2*np.pi*3.3*t))
    if attack:
        env *= np.minimum(1, t/.018) * np.minimum(1, (length-t)/.025)
    return env * (np.sin(phase) + second*np.sin(2*phase+.43) + .2*np.sin(3*phase+1.35))


@pytest.mark.parametrize("sr", [8000, 16000, 44100, 48000])
def test_absolute_timing_velocity_breaths_and_noise(sr):
    rng = np.random.default_rng(72)
    breath = rng.normal(0, .042, round(.17*sr))
    x = np.concatenate((np.zeros(round(.29*sr)), _hum(sr, 45), breath,
                        _hum(sr, 52, volume=.064), breath, _hum(sr, 59), breath))
    # Add DC offset, fan hum and broadband microphone noise.
    x += .18 + .022*np.sin(np.arange(len(x))*2*np.pi*60/sr) + rng.normal(0, .017, len(x))
    original = x.copy()
    notes = detect(x, sr)
    np.testing.assert_array_equal(original, x)
    assert [n[2] for n in notes] == [45, 52, 59]
    assert [n[0] for n in notes] == pytest.approx([.29, .84, 1.39], abs=.03)
    assert [n[1] for n in notes] == pytest.approx([.38]*3, abs=.04)
    assert notes[1][3] < min(notes[0][3], notes[2][3])
    assert all(1 <= v <= 127 and isinstance(v, int) and isinstance(key, int)
               for _, _, key, v in notes)


def test_legato_semitones_and_slide_are_not_chromatic_runs():
    sr = 16000
    line = np.concatenate([_hum(sr, k, .24, attack=False) for k in (60, 61, 62, 64, 60)])
    notes = detect(line, sr)
    assert [n[2] for n in notes] == [60, 61, 62, 64, 60]
    assert [n[0] for n in notes] == pytest.approx(np.arange(5)*.24, abs=.03)
    t = np.arange(sr) / sr
    melody = 55 + 7*np.clip((t-.45)/.1, 0, 1)
    pitch = 440 * 2**((melody-69)/12)
    notes = detect(.2*np.sin(2*np.pi*np.cumsum(pitch)/sr), sr)
    assert [n[2] for n in notes] == [55, 62]
    assert notes[1][0] == pytest.approx(.5, abs=.04)


def test_repeated_syllables_and_vibrato():
    sr = 22050
    rng = np.random.default_rng(1)
    x = np.concatenate([_hum(sr, 57, .24)]*3 + [_hum(sr, 62, 1.4, vibrato=.61)])
    x += rng.normal(0, .017, len(x))
    notes = detect(x, sr)
    assert [n[2] for n in notes] == [57, 57, 57, 62]
    assert [n[0] for n in notes] == pytest.approx([0, .24, .48, .72], abs=.025)
    assert 1.36 < notes[-1][1] <= 1.43


def test_quiet_recording_shared_tuning_and_strong_second_harmonic():
    sr = 44100
    x = np.concatenate([np.r_[_hum(sr, k, volume=.001, second=1.8, vibrato=.17),
                             np.zeros(sr//10)] for k in (40.26, 54.31, 62.54, 71.27, 79.28)])
    x = np.column_stack((x, .7*x)).astype(np.float32)
    assert [n[2] for n in detect(x, sr)] == [40, 54, 62, 71, 79]


def test_silence_noise_and_transients_do_not_become_notes():
    sr = 16000
    rng = np.random.default_rng(4)
    clicks = np.zeros(sr)
    clicks[::sr//4] = 1.
    for x in ([], [np.nan, np.inf], np.zeros(sr), np.full(sr, .16),
              rng.normal(0, .12, sr*2), clicks, _hum(sr, 60, .035),
              .12*np.sin(np.arange(sr)*2*np.pi*60/sr)):
        assert detect(x, sr) == []


def test_bounded_capture_no_normalization_of_leading_rests():
    sr = 8000
    x = np.r_[np.zeros(sr*35), _hum(sr, 48, 1.), _hum(sr, 60, 2.)]
    notes = detect(x, sr)
    assert len(notes) == 1 and notes[0][2] == 48
    assert notes[0][0] == pytest.approx(35, abs=.02)
    assert notes[0][0] + notes[0][1] <= 36.
