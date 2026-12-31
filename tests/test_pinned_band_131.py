"""The prompt and the instrument picker describe a single set of musicians."""
import numpy as np
import pytest

from sib_studio.core.beatgen import engine, pocket_mix, production_mix, session


def _plan(idea, **sounds):
    return engine.make_plan(idea, style="trap", seed=325105661, bpm=138,
                            root=5, scale="minor", flow="late", beat_vocals=False,
                            environment="off", length="auto_song", sounds=sounds)


@pytest.mark.parametrize("part", ("melody", "counter"))
@pytest.mark.parametrize(("name", "key"), [
    ("strings", "strings"), ("jazz guitar", "jazzgtr"), ("nylon guitar", "nylon"),
    ("pizzicato strings", "pizz"), ("cello", "cello"), ("tubular bells", "chimes"),
    ("flute", "flute"),
])
def test_selected_player_does_not_also_take_an_unassigned_seat(name, key, part):
    sound = "live:" + key
    band = _plan("dark " + name + " and low piano chords", **{part: sound})["sounds"]
    assert band[part] == sound
    assert list(band.values()).count(sound) == 1
    assert band["chords"] == "live:grand"


def test_pinning_both_parts_or_asking_for_a_specific_reply_keeps_the_double():
    selected = {"melody": "live:strings", "counter": "live:strings"}
    band = _plan("dark strings and low piano chords", **selected)["sounds"]
    assert all(band[part] == val for part, val in selected.items())
    seats = session.assign_parts(["violin", "piano"], {"counter": "violin", "chords": "piano"},
                                 {"melody": "live:strings"})
    assert seats == ["", "piano", "violin"]


def test_prompt_aliases_and_synth_pickers_do_not_fill_two_slots():
    assert session.assign_parts(["violin"], {}, {"counter": "live:strings"}) == []
    assert session.assign_parts(["synth"], {}, {"chords": "synth:lead"}) == []
    # A silent player does not fulfill a request for a flute.
    assert session.assign_parts(["flute"], {}, {"counter": "live:flute"}, ("counter",)) == ["flute"]
    assert session.assign_parts(["strings", "piano"], {}, {"melody": "live:strings"}) == ["", "piano"]


def test_bell_reply_only_eases_the_high_ring_on_automatic_parts():
    plan = _plan("dark piano and tubular bells", counter="live:chimes")
    old = dict(plan, design={k: v for k, v in plan["design"].items() if k != "player_dynamics"})
    assert production_mix.player_margin(plan, "counter") == 1.6
    assert production_mix.player_margin(old, "counter") is None
    sr = 24000
    t = np.arange(sr) / sr
    two_tones = np.sin(2 * np.pi * t[:, None] * [160, 5500]).astype(np.float32)
    def tone(p):
        y = two_tones.copy()
        pocket_mix._tone(y, sr, p, "counter")
        return y
    ratio = np.std(tone(plan), axis=0) / np.std(tone(old), axis=0)
    assert .45 < ratio[1] < ratio[0] < .85
    for protected in (dict(plan, edited_parts=["counter"]), dict(plan, density="original")):
        assert production_mix.player_margin(protected, "counter") is None
        np.testing.assert_array_equal(tone(protected), two_tones)
