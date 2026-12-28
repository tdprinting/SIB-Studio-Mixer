"""Very slow takes can last longer than the pitched violin or horn recording."""
import numpy as np
import pytest

from sib_studio.core.beatgen import guitar, recorded_tone, session


@pytest.mark.parametrize("sr", (12000, 44100, 48000))
def test_matched_cycle_is_smooth_in_stereo_and_never_changes_the_attack(sr):
    t = np.arange(sr*2)/sr
    phase = 2*np.pi*392.7*t
    source = np.stack((np.sin(phase), np.sin(phase+.37)),axis=1).astype("f")
    original = source.copy()
    source.setflags(write=False)
    out = recorded_tone.sustain(source, sr, sr*8+1)
    assert out.shape == (sr*8+1,2) and out.dtype == np.float32
    assert recorded_tone.sustain(source, sr, sr) is source
    np.testing.assert_array_equal(source, original)
    np.testing.assert_array_equal(out[:sr], source[:sr])
    np.testing.assert_array_equal(out[:4*sr], recorded_tone.sustain(source, sr, sr*4))
    # Catch a discontinuity on *any* repetition, including the first return.
    assert np.max(np.abs(np.diff(out,axis=0))) < 1.01*2*np.pi*392.7/sr
    rms = np.std(out[:-1].reshape(80,-1,2), axis=1)
    assert np.ptp(rms) < .012
    assert np.corrcoef(out.T)[0,1] == pytest.approx(np.cos(.37),abs=.001)
    silence = np.zeros_like(source)
    assert recorded_tone.sustain(silence, sr, 4*sr) is silence
    tiny = source[:31]
    assert recorded_tone.sustain(tiny, sr, 4*sr) is tiny


@pytest.mark.parametrize("name,midi,seconds", [("strings", 64, 4.69), ("horn", 66, 3.2),
                                              ("cello", 63, 5.), ("flute", 70, 5.2)])
def test_soft_recordings_can_carry_a_full_bar_to_the_written_release(name, midi, seconds):
    sr = 12000
    gate = int(seconds*sr)
    notes = [(0., midi, 72, seconds, None)]
    def play(aligned):
        return session.play(name,notes,sr,gate+sr,expressive=True,natural=True,align=aligned)
    old = play(False)
    new = play(True)
    assert not old[gate-round(.2*sr):].any()
    assert np.isfinite(new).all() and np.std(new[gate-round(.15*sr):gate]) > .008
    assert not new[gate+int(session.INSTRUMENTS[name][2]*sr):].any()
    np.testing.assert_array_equal(new, play(True))
    np.testing.assert_array_equal(old, play(False))


@pytest.mark.parametrize("name", ("solo", "harmonica"))
def test_long_country_bow_or_breath_still_stops_on_the_next_attack(name):
    sr = 12000
    touch = guitar.Touch(-1,"bow",-.14,.06,.06,4.8,expressive=True)
    notes = [(0., 72, 84, 5.7, touch), (4.45, 76, 81, .30, touch)]
    y = session.play(name,notes,sr,sr*6,expressive=True,natural=True,align=True)
    assert np.std(y[4*sr:round(4.4*sr)]) > .008
    assert not y[5*sr:].any()
