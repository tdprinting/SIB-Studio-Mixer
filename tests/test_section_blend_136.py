"""The overlap of the recorded string sections belongs to new, held chords."""
import numpy as np
import pytest

from sib_studio.core.beatgen import engine, recorded_tone as tone, session, section_blend


def test_only_the_new_unedited_backing_receives_a_second_section():
    p = engine.make_plan("dark strings under a piano", style="melodic_trap", seed=203,
                         focused=True, flow="auto", length="auto_song",
                         sounds={"chords": "live:strings", "melody": "live:grand"})
    old = dict(p, design={k: v for k, v in p["design"].items() if k != "session_touch"})
    new = dict(old, design=dict(old["design"], session_touch=1))
    assert tone.alignment(old, "chords") == tone.SECTION_BOW
    assert tone.alignment(new, "chords") == tone.SECTION_BLEND
    assert tone.alignment(dict(new, edited_parts=["chords"]), "chords") == 0
    assert tone.alignment(dict(new, humanize=0), "chords") != tone.SECTION_BLEND
    assert tone.alignment(new, "melody", "live:strings") != tone.SECTION_BLEND
    assert "chords" in engine.performance_changes(old, new)


def test_short_bows_and_unavailable_layers_do_not_request_a_second_recording():
    def unexpected(*args):
        raise AssertionError("unexpected sample read")
    for pitch, keys in ((54, {53: {0: ["cello"]}}), (61, {60: {0: ["cello"]}}),
                        (56, {43: {0: ["cello"]}}), (56, {}), (56, {57: {1: ["loud"]}})):
        phrase = np.ones((128, 2), np.float32)
        section_blend.support(phrase, 24000, pitch, 72, {"cello": keys}, {}, unexpected)
        assert np.all(phrase == 1.)


@pytest.mark.parametrize("sr", [16000, 24000, 44100])
def test_section_keeps_stereo_pitch_and_the_original_gate(sr):
    assert session.installed()
    def play(mode, note=56, gate=1.45):
        return session.play("strings", [(0., note, 78, gate, None)], sr, 2*sr,
                            expressive=True, natural=True, align=mode)

    old, new = (play(m) for m in (tone.SECTION_BOW, tone.SECTION_BLEND))
    assert np.isfinite(new).all() and new.dtype == np.float32
    assert np.std(new[:, 0]-new[:, 1]) > .25*np.std(new)
    assert np.std(new.mean(axis=1)) > .55*np.std(new)
    assert .78 < np.std(new)/np.std(old) < 1.28
    assert np.any(new[round(1.46*sr):]) and not new[round(1.72*sr):].any()
    def spectrum(x):
        return np.abs(np.fft.rfft(x[sr//4:sr//4+sr].mean(axis=1)*np.hanning(sr)))
    before, after = spectrum(old), spectrum(new)
    root = 440*2**((56-69)/12)
    assert abs(np.argmax(after[190:225])+190-root) < 3
    assert max(after[202:214]) > 5*max(before[202:214])
    np.testing.assert_array_equal(old, play(tone.SECTION_BOW))
    for key, gate in ((56, .21), (54, 1.), (61, .9)):
        np.testing.assert_array_equal(play(tone.SECTION_BOW, key, gate),
                                      play(tone.SECTION_BLEND, key, gate))
