"""Mic timing and sound identification, independent of tempo and the grid."""
import numpy as np
import pytest
from scipy import signal

from sib_studio.core.beatgen.tapping import detect


_TIMES = (.0, .21, .48, .674, .74, .96, 1.13, 1.31, 1.92, 2.33, 2.72)
_VOICES = "khshhskhskh"


def _room(sr, taps=False):
    """Syllable-like bursts or resonant desk taps in a room with a fan."""
    rng = np.random.default_rng(472)
    t = np.arange(3*sr)/sr
    room = .004*rng.standard_normal(len(t)) + .04*np.sin(2*np.pi*60*t)
    dry = np.zeros_like(room)
    u = np.arange(int(.16*sr))/sr
    air = signal.butter(3, min(4050, sr*.375), "highpass", fs=sr, output="sos")
    body = signal.butter(3, [510,3000], "bandpass", fs=sr, output="sos")
    levels = (1,.45,.67,.34,.33,.84,.92,.23,1,.7,.38)
    for at, kind, level in zip(_TIMES, _VOICES, levels):
        hiss = rng.standard_normal(len(u))
        snap = signal.sosfilt(body, hiss)
        if taps:
            note = .7*np.sin(2*np.pi*300*u)*np.exp(-50*u)+.62*hiss*np.exp(-330*u)
        elif kind == "k":
            note = (np.sin(2*np.pi*(165*u-235*u*u))+.15*snap)*np.exp(-25*u)
        elif kind == "s":
            note = (snap+.3*np.sin(2*np.pi*245*u))*np.exp(-31*u)
        else:
            note = signal.sosfilt(air, hiss)*np.exp(-46*u)
        start = round(at*sr)
        dry[start:start+len(note)] += .45*level*note
    for delay, level in ((.018,.24), (.073,.22), (.106,.14)):
        n = round(delay*sr)
        room[n:] += level*dry[:-n]
    return (room+dry).astype(np.float32)


@pytest.mark.parametrize("sr", [8000, 16000, 44100, 48000])
@pytest.mark.parametrize("taps", [False, True])
def test_timing_voices_accents_and_echo_rejection(sr, taps):
    x = _room(sr, taps)
    x.setflags(write=False)
    events = detect(x, sr, beatbox=not taps)
    assert events == detect(x, sr, beatbox=not taps)
    assert [s for s,_,_ in events] == pytest.approx(_TIMES, abs=.009)
    voices = {"k":"kick", "s":"snare", "h":"hat"}
    assert [v for _,v,_ in events] == ["kick" if taps else voices[k] for k in _VOICES]
    assert all(isinstance(v, int) and 1 <= v <= 127 for _,_,v in events)
    assert events[0][2] > events[7][2]


def test_leading_silence_and_two_part_vocal_kick():
    sr = 16000
    t = np.arange(sr)/sr
    x = np.zeros_like(t)
    x[8000:8160] = np.sin(2*np.pi*265*t[:160])*.7
    x[9000:10800] = np.sin(2*np.pi*110*t[:1800])*np.exp(-t[:1800]*20)
    events = detect(x, sr)
    assert len(events)==1 and events[0][1]=="kick"
    assert events[0][0] == pytest.approx(.5, abs=.008)


def test_invalid_silent_and_steady_room_sound():
    sr = 16000
    t = np.arange(sr*4)/sr
    noise = np.random.default_rng(52).normal(0,.006,len(t))
    for sound in ([], [1.], np.full(sr,np.nan), np.zeros(sr), np.ones(sr), noise,
                  np.sin(2*np.pi*60*t), noise+.08*np.sin(2*np.pi*120*t)):
        assert detect(sound, sr) == []
    assert detect(noise, 0) == []
