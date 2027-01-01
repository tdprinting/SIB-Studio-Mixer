"""The accompaniment keeps the song clock and the user's own part assignments."""
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, keyboard_fx, motion, sends, workstation


def song(words):
    return workstation.compose(False, director="space", idea="Full rap song. Stage 73 chords. "+words,
                               style="trap", seed=1111, bpm=90, length="auto_song", palette="session")[0]


@pytest.mark.parametrize("words,mode,where", [
    ("Piano room only in the bridge", "piano_room", "bridge"),
    ("Suitcase tremolo only in verses", "suitcase", "verses"),
    ("Worn record only in hooks", "record", "hooks"),
    ("Worn record in the intro and outro", "record", "bookends"),
])
def test_ask_for_keys_effect_does_not_recast_the_lead(words, mode, where):
    plain = song("")
    p = song(words)
    assert p["sounds"] == plain["sounds"]
    assert p["effect"]["mode"] == mode
    assert p["effect"]["placement"] == where
    assert not p["design"].get("section_parts")
    assert E.arrange(p) == E.arrange(motion.change(p, "off"))
    assert E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p))))["effect"] == p["effect"]


@pytest.mark.parametrize("words,mode", [
    ("Smoky jazz piano lead", "piano_room"), ("Soulful electric piano", "suitcase"),
    ("Dark piano riff", "record"), ("No worn record", "off"),
    ("No effects, piano room", "off"), ("Without suitcase tremolo", "off"),
    ("Tape chops over a smoky piano riff", "slices"),
])
def test_music_and_negative_requests(words, mode):
    p = song(words)
    assert motion.effective(p) == mode
    assert motion.effective(sends.change(p, dry=["chords"])) == "off"
    if mode == "piano_room":
        assert motion.effective(sends.change(p, room="off")) == "off"


def test_room_for_the_piano_is_not_a_room_effect():
    assert keyboard_fx.request("Give my piano room to breathe") is None
    assert keyboard_fx.request("Leave piano room for a vocal") is None
    assert keyboard_fx.request("Don't add a piano room") == "off"
    assert song("No piano room")["sounds"] == song("")["sounds"]


@pytest.mark.parametrize("mode", keyboard_fx.MODES)
@pytest.mark.parametrize("sr", [8000, 24000, 44100])
def test_print_follows_playback_clock_over_long_blocks(mode, sr):
    x = np.random.default_rng(217).standard_normal((145432, 2)).astype("f")*.08
    fx = dict(mode=mode, depth=1.18, phase=7, version=1, period=2)
    def play(a, start):
        return keyboard_fx.process(a, sr, mode, fx, 93.5, start)
    y = play(x, 0)
    first, warm = 27000, round(sr*.2)
    short = play(x[first:], first)
    np.testing.assert_allclose(y[first+warm:], short[warm:], atol=3.e-6)
    for n in (0, 1, 7999):
        silent = np.zeros((n, 2), np.float32)
        np.testing.assert_array_equal(play(silent, 22104), silent)


def test_suitcase_has_real_stereo_movement_and_stable_mono():
    sr = 24000
    hz = 220
    tone = np.sin(2*np.pi*hz*np.arange(sr*2)/sr)*.11
    x = np.repeat(tone[:, None], 2, axis=1).astype("f")
    y = keyboard_fx.process(x, sr, "suitcase", dict(phase=1, depth=1.), 90., 0)
    folded = y.mean(axis=1)
    assert .70 < np.std(folded)/np.std(tone) < 1.27
    assert np.std(y[:, 0]-y[:, 1]) > .25*np.std(folded)
    assert np.corrcoef(y.T)[0, 1] > .55
