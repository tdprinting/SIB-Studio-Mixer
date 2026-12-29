"""The strike and breath should survive mono playback and a phone's bandwidth."""
import numpy as np
import pytest

from sib_studio.core.beatgen import engine, guitar, sounds, synth_palette


def spectrum(audio, sr, start, end):
    mono = audio[round(sr*start):round(sr*end)].mean(axis=1)
    bins = abs(np.fft.rfft(mono*np.hanning(len(mono)), n=sr))
    return bins/np.linalg.norm(bins)


def test_named_voices_and_general_midi_programs(tmp_path):
    assert engine.parse_idea("smoky synth lead and bronze bells")["roles"] == ["vapor", "alloy"]
    omitted = engine.parse_idea("trap, no vapor lead or alloy bell")
    assert {"synth:vapor", "synth:alloy"} <= set(omitted["excluded_sounds"])
    p = engine.make_plan("psychedelic trap with Vapor Lead, Alloy Bell and cello",
                         seed=94, length="loop")
    assert p["sounds"]["melody"] == "synth:vapor" and p["sounds"]["chords"] == "synth:alloy"
    path = tmp_path/"voices.mid"
    engine.write_midi(p, path)
    midi = path.read_bytes()
    assert bytes((0xc1, 14)) in midi and bytes((0xc2, 83)) in midi


@pytest.mark.parametrize("name", ["alloy", "vapor"])
def test_attack_is_repeatable_across_rates_gates_and_takes(name):
    # F3 puts every oscillator inside the narrowest playback bandwidth.
    short = sounds.synth_note_stereo(name, 53, .058, 105, 8000, seed=1)
    long = sounds.synth_note_stereo(name, 53, .40, 105, 48000, seed=1)
    np.testing.assert_allclose(short[:464], long[:464*6:6], atol=1.e-6)
    other = sounds.synth_note_stereo(name, 53, .058, 105, 8000, seed=2)
    assert np.std(other[:464]-short[:464]) > .002
    assert np.max(abs(short[:120])) > .2
    assert not short[0].any() and not short[-1].any()
    np.testing.assert_array_equal(short, sounds.synth_note_stereo(name, 53, .058, 105, 8000, seed=1))


@pytest.mark.parametrize("name", ["alloy", "vapor"])
@pytest.mark.parametrize("sr", [8000, 24000, 48000])
def test_velocity_changes_the_spectrum_and_the_body_stays_centered(name, sr):
    x = sounds.synth_note_stereo(name, 69, .6, 118, sr)
    soft = sounds.synth_note_stereo(name, 69, .6, 51, sr)
    attack = spectrum(x, sr, 0., .0625)
    held = spectrum(x, sr, .25, .50)
    quiet = spectrum(soft, sr, 0., .0625)
    assert np.linalg.norm(attack[1500:]) > 1.25*np.linalg.norm(quiet[1500:])
    assert attack.argmax() == held.argmax() == 440 and np.linalg.norm(attack[:120]) < .002
    assert np.std(x.mean(axis=1)) > .95*np.std(x)
    assert np.std(x[:, 0]-x[:, 1]) > .012
    if name == "alloy":
        # The non-harmonic rim dies before the tuned fourth harmonic.
        assert np.linalg.norm(attack[1130:1260]) > .22
        assert np.linalg.norm(held[1130:1260]) < .08 < np.linalg.norm(held[1700:1820])
        assert np.std(x[sr//2:]) < .25*np.std(x[:sr//10])
    else:
        # Air between harmonics, then the third takes over from the octave.
        assert np.linalg.norm(attack[1510:1660]) > .02
        assert np.linalg.norm(held[1260:1380]) > 1.4*np.linalg.norm(attack[1260:1380])
        assert np.linalg.norm(held[820:940]) < .5*np.linalg.norm(attack[820:940])
        assert np.std(x[sr//2:round(.60*sr)]) > .55*np.std(x[:sr//10])


@pytest.mark.parametrize("name", ["alloy", "vapor"])
def test_high_notes_do_not_fold_down_at_8k(name):
    x = sounds.synth_note_stereo(name, 93, .25, 127, 8000)
    held = spectrum(x, 8000, .082, .24)
    assert held.argmax() == 1760
    assert np.linalg.norm(held[:1100]) < .001
    assert np.linalg.norm(held[3640:]) < .001
    assert not sounds.synth_note_stereo(name, 106, .06, 127, 8000).any()


def test_vapor_honors_a_written_slide_and_returns_to_pitch():
    slide = guitar.Touch(-1, "portamento", start=-5, speed=.10)
    note = synth_palette.note("vapor", 69, .32, .85, 12000, touch=slide)
    assert 330 < spectrum(note, 12000, .008, .038).argmax() < 370
    assert spectrum(note, 12000, .13, .30).argmax() == 440
