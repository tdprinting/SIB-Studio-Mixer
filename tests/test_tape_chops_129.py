"""Tempo, articulation and ownership of the chord player's sliced print."""
import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, motion, producer, tape_chops


def take(**options):
    p = E.make_plan("hazy trap beat with chopped chords", bpm=120, seed=231, **options)
    assert p["effect"]["mode"] == "slices"
    return dict(p, effect=dict(p["effect"], phase=0, depth=1., period=3))


@pytest.mark.parametrize("sr", [12000, 44100])
def test_chops_follow_the_source_pitch_and_return_to_silence(sr):
    p = take(length="loop", swing=0.)
    step = sr//8
    src = np.zeros((step*64, 2), np.float32)
    src[:step*3] = (.25*np.sin(np.arange(3*step)*np.pi*2*520/sr))[:, None]
    dry = src.copy()
    out = motion.process(src, sr, p, "chords")
    assert np.array_equal(dry, src) and out.dtype == np.float32
    assert np.array_equal(dry[:6*step], out[:6*step])
    assert not np.any(out[16*step:])
    for first, duration, frequency in ((6, 2., 520), (11, 1.2, 1040)):
        piece = out[first*step:round((first+duration)*step)]
        assert np.max(abs(piece)) > .04
        assert np.max(abs(piece[0])) < 1.e-6
        spectrum = abs(np.fft.rfft(piece.mean(axis=1)))
        assert np.argmax(spectrum)*sr/len(piece) == pytest.approx(frequency, abs=5)
        assert np.std(piece[:, 0]) != pytest.approx(np.std(piece[:, 1]))
        assert np.std(piece.mean(axis=1)) > .65*np.std(piece)


def test_chord_mask_section_drop_and_swung_replies_survive_the_splice():
    p = take(swing=.4, custom_sections=[
        ["Intro", 1, .7, ["chords"]], ["Verse", 2, .7, ["chords"]],
        ["Hook", 2, 1., ["drums"]], ["Bridge", 1, .6, ["chords"]]],
        transitions={"hook_drop_beats": 1.})
    sr, step = 16000, 2000
    dry = np.random.default_rng(6).normal(0, .08, (step*96, 2)).astype("f")
    ev = dict(chords=[(16*i, 8., 60, 100) for i in range(5)])
    wet = motion.process(dry, sr, p, "chords", score=ev) - dry
    assert np.any(wet[:step*16])
    # The gap, a muted hook, then an empty written chord bar containing
    # only an earlier room tail. None should feed the chop effect.
    assert not np.any(wet[44*step:])
    assert not np.any(wet[10*step:round(11.4*step)])
    assert np.any(wet[round(11.4*step):13*step])
    assert not np.any(wet[16*step:32*step])
    assert motion.process(dry, sr, E.set_texture(p, False), "chords") is dry


def test_octave_splice_rejects_aliases_and_tapers_both_directions():
    sr = 24000
    source = np.sin(2*np.pi*8400*np.arange(sr)/sr).astype("f")
    for rate in (2, -2):
        y, env = tape_chops._slice(source, rate, sr//3, sr)
        assert np.std(y[64:-64]) < .003
        assert env[0] == 0. and env[-1] < 1.e-6
        assert env.max() == 1. and np.min(env) >= 0.


def test_only_the_named_instrument_is_chopped_and_the_choice_is_saved(tmp_path):
    q = "psychedelic trap with chopped chords, a singer and a deep 808"
    for p in producer.shortlist(idea=q, seed=908, beat_vocals=True):
        assert p["vocal_hook"]["mode"] == "refrain"
        assert p["effect"]["mode"] == "slices"
        assert E.reroll(p, "melody")["effect"] == p["effect"]
        off = motion.change(p, "off")
        assert E.arrange(p) == E.arrange(off)
        ev, _ = E.arrange(p)
        cache = {part: object() for part in E.PARTS}
        reuse = E.reusable_units(p, off, ev, ev, [], cache)
        assert set(reuse) == set(E.PARTS) - {"chords"}
        a, b = tmp_path/"a.mid", tmp_path/"b.mid"
        E.write_midi(p, a)
        E.write_midi(off, b)
        assert a.read_bytes() == b.read_bytes()
    assert E.voices.request("vocal chops with a chopped pad") == "chop"
    assert E.songcraft.sung_country(E.make_plan("country song with vocal refrain and chopped piano", seed=71))
    for seed in range(24):
        assert E.make_plan("moody rap without tape chops", seed=seed)["effect"]["mode"] != "slices"
