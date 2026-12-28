"""Beat Maker guitar effects, including their wet signal in isolation."""
import numpy as np
import pytest

from sib_studio.core.beatgen import motion


def _print(a, mode, sr=16000, bpm=120, depth=1.):
    fx = dict(mode=mode, depth=depth, phase=0, period=3, version=1)
    return motion.process(a, sr, dict(effect=fx, bpm=bpm), motion.PART[mode])


def _tone(sr=16000, hz=440):
    t = np.arange(sr)/sr
    return np.repeat((.5*np.sin(2*np.pi*hz*t)).astype(np.float32)[:, None], 2, axis=1)


def _rms(x):
    return np.sqrt(np.mean(x*x))


@pytest.mark.parametrize("mode", ["dusk", "twin"])
@pytest.mark.parametrize("sr,n", [(8000, 0), (22050, 1), (48000, 140017)])
def test_short_buffers_silence_and_zero_depth(mode, sr, n):
    a = np.zeros((n, 2), np.float32)
    np.testing.assert_array_equal(_print(a, mode, sr), a)
    if n:
        a[-1] = 1
        np.testing.assert_array_equal(_print(a, mode, sr), a)
        a[0] = .5
        np.testing.assert_array_equal(_print(a, mode, sr, depth=0), a)


@pytest.mark.parametrize("sr,bpm", [(16000, 120), (44100, 97)])
def test_echo_timing_stereo_and_tone(sr, bpm):
    delay = round(3*15*sr/bpm)
    a = _tone(sr)
    a[sr//5:] = 0
    y = _print(a, "dusk", sr, bpm)
    np.testing.assert_array_equal(y[:delay], a[:delay])
    near = y[delay:delay+sr//100]
    assert _rms(near[:, 0]) > .05 and not near[:, 1].any()
    assert _rms(y[delay+sr//40:delay+sr//10, 1]) > .02
    bright = _tone(sr, 6200)
    bright[sr//5:] = 0
    tail = slice(delay+sr//40, delay+sr//10)
    assert _rms(_print(bright, "dusk", sr, bpm)[tail]) < .18*_rms(y[tail])


def test_echo_yields_to_a_new_note_then_recovers_in_the_gap():
    a = _tone()
    a[4800:] = 0
    busy = a.copy()
    busy[5600:8000, 1] = _tone(hz=659)[5600:8000, 1]
    clear = _print(a, "dusk")-a
    ducked = _print(busy, "dusk")-busy
    # Compare the same first echo before the new note can echo in turn.
    for side in (0, 1):
        assert _rms(ducked[6600:7900, side]) < .2*_rms(clear[6600:7900, side])
        assert _rms(ducked[9400:9900, side]) > .65*_rms(clear[9400:9900, side])


def test_amp_double_keeps_the_pick_and_center_and_moves_over_time():
    sr = 44100
    a = np.tile(_tone(sr, 220), (4, 1))
    y = _print(a, "twin", sr)
    np.testing.assert_array_equal(y[:sr//100], a[:sr//100])
    returns = y-a
    assert _rms(returns[:, 0]-returns[:, 1]) > .06
    assert _rms(returns[sr:2*sr]-returns[2*sr:3*sr]) > .04
    assert .8 < _rms(y.mean(axis=1))/_rms(a) < 1.2
    np.testing.assert_array_equal(y, _print(a, "twin", sr))
    np.testing.assert_array_equal(y[:3*sr], _print(a[:3*sr], "twin", sr))
