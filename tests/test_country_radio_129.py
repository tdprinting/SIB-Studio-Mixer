"""Modern country strumming, electric bass and a two-bar studio groove."""
from collections import Counter
from copy import deepcopy
from itertools import pairwise
from unittest.mock import patch

import pytest

from sib_studio.core.beatgen import country, drums, engine as E, guitar, songcraft, variation


def song(text="modern country radio instrumental", seed=2364, **kw):
    return E.make_plan(text, seed=seed, **kw)


def test_two_lanes_and_county_line_are_different_choices_in_the_preset_menu():
    table = {preset["name"]: preset for preset in E.BEAT_PRESETS}
    assert len(table) == len(E.BEAT_PRESETS)
    assert table["Country · County line"]["bpm"] == 97
    preset = table["Country · Two lanes"]
    p = song(preset["idea"], bpm=preset["bpm"])
    assert country.enabled(p) == "radio" and p["bpm"] == 101
    assert [p["sounds"][k] for k in ("melody", "chords", "counter", "bass")] == [
        "live:clean", "live:steelgtr", "live:pedalsteel", "live:bass"]


@pytest.mark.parametrize("seed", [2358, 2360, 2401, 2419])
def test_country_guitar_break_can_answer_a_duet_and_restore_the_original_singers(seed):
    p = song("country pop with a duet", seed=seed, flow="auto")
    score = E.arrange(p)[0]
    assert E.solo_part(p) == "melody"
    solos = score["melody"].solos
    assert solos and any(t//16 in solos for t,*_ in score["counter"])
    for t, d, m, _ in score["melody"]:
        if t//16 not in solos:
            continue
        for a, b, k, *_ in score["bass"]:
            if min(t+d, a+b)-max(t, a) >= 1.25:
                assert (m-k) % 12 != 1
    with patch("random.randrange", return_value=12778):
        q = E.vary_solo(p)
    after = E.arrange(q)[0]
    assert after["bass"] == score["bass"] and after["drums"] == score["drums"]
    assert p["vocal_hook"] == q["vocal_hook"]
    assert [n for n in after["counter"] if n[0]//16 not in solos] == [
        n for n in score["counter"] if n[0]//16 not in solos]
    assert not E.score_changes(E.arrange(E.vary_solo(q, restore=True))[0], score)


@pytest.mark.parametrize("idea", (
    "country pop", "pop country", "country-pop instrumental", "modern Nashville song",
    "radio country backing beat", "contemporary country music", "country radio instrumental",
))
def test_requested_country_band_uses_an_electric_bass_and_keeps_the_acoustic_rhythm_guitar(idea):
    p = song(idea)
    assert p["style"] == "country" and country.enabled(p) == "radio"
    assert 92 <= p["bpm"] <= 108 and p["swing"] == .04
    assert p["sounds"]["bass"] == "live:bass"
    assert p["sounds"]["chords"] in ("live:steelgtr", "live:guitar")
    assert p["sounds"]["drums"] in ("kit:roadhouse", "kit:country")
    assert not p["playing"]["train"] and guitar.accompany(p)
    assert p["length"] == "auto_song" and E.can_edit_hooks(p)
    assert songcraft.active(p,"verse_lead") == ("instrumental" in idea or "music" in idea or "song" in idea)
    assert songcraft.active(p,"open_hook") == ("backing" in idea)


@pytest.mark.parametrize("idea, feel", [
    ("modern country rock", "highway"), ("country-pop ballad", "brushes"),
    ("modern country train beat", "train"), ("modern country with a back porch feel", "porch"),
    ("contemporary country with brushes", "brushes"), ("modern country-rock instrumental", "highway"),
])
def test_named_feel_takes_precedence_over_a_broader_genre(idea, feel):
    assert country.enabled(song(idea)) == feel


def test_radio_directions_do_not_overwrite_named_pinned_or_imported_players():
    p = song("country pop in D major, 116 bpm with fiddle, guitar, harmonica and upright bass", swing=.2)
    assert (p["root"], p["scale"], p["bpm"], p["swing"]) == (2, "major", 116., .2)
    assert p["sounds"]["bass"] == "live:upright" and not p["playing"]["train"]
    assert [p["sounds"][part] for part in ("melody", "chords", "counter")] == [
        "live:solo", "live:guitar", "live:harmonica"]
    pinned = {"bass":"live:upright", "drums":"kit:country", "chords":"live:grand"}
    assert song(sounds=pinned)["sounds"].items() >= pinned.items()
    assert song("country pop instrumental, deep 808")["sounds"]["bass"] == "synth:808"
    for spec in (dict(palette="acoustic"), dict(idea="acoustic only country radio instrumental")):
        q = E.make_plan(**dict(dict(idea="modern country radio instrumental", seed=2372), **spec))
        assert q["sounds"]["bass"] == "live:upright"
        assert set(q["sounds"].values()).isdisjoint({"live:clean","live:twang","live:pedalsteel"})
    for q in (song(density="original"), song(sounds={"drums":"kit:ref"}),
              song(reference={"root":7,"style":"country"}), song("country instrumental")):
        assert country.enabled(q) != "radio"
    no_guitar = song("country pop without guitars or piano")
    assert set(no_guitar["sounds"].values()).isdisjoint({*guitar.SOUNDS, "live:pedalsteel", "live:grand", "live:piano"})


def test_alternating_verse_and_hook_texture_does_not_move_a_strum_on_a_drum_reroll():
    form = [[role, 8, 1. if role == "Hook" else .74, E.PARTS] for role in ("Verse","Hook","Verse","Hook")]
    p = song(custom_sections=form, humanize=.85, swing=.45)
    original = deepcopy(p)
    s = E.arrange(p)[0]
    def hands(k, left, right):
        return [(t,k,v) for t,d,v in s["drums"] if k == d and left <= t < right]
    assert len(hands("perc", 384,512)) > len(hands("perc",128,256)) > len(hands("perc",0,128)) == 0
    assert all(any(u == t and name == "snare" for u,name,_ in s["drums"])
               for t,k,_ in s["drums"] if k == "perc")
    assert any(t % 16 == 3 for t,_,_ in hands("kick",128,256)+hands("kick",384,512))
    assert len([n for n in s["chords"] if 128 <= n[0] < 256]) > 1.45*len([n for n in s["chords"] if n[0] < 128])
    assert len([n for n in s["bass"] if n[0] < 16]) == 1
    assert all(s["chords"].fingers[t, pitch] in range(6) for t,d,pitch,v in s["chords"])
    with patch("random.randrange", return_value=5278):
        q = E.reroll(p,"drums")
        r = E.reroll(p,"bass")
    assert p == original and q["playing"] == r["playing"] == p["playing"]
    assert p["sounds"] == q["sounds"] == r["sounds"]
    assert E.arrange(q)[0]["drums"] != s["drums"]
    assert E.arrange(q)[0]["chords"] == s["chords"]
    assert E.score_changes(s, E.arrange(r)[0]) == {"bass"}
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == s
    assert E.arrange(guitar.change(p,"mode","pick"))[0]["chords"] != s["chords"]
    assert not any(k == "perc" for _, k, _ in E.arrange(dict(p, take="Space"))[0]["drums"])


def test_radio_clocks_survive_extreme_swing_and_manual_grid_commit():
    openings = set()
    for seed in range(2340,2372):
        p = song(seed=seed,length="loop8",humanize=1.,swing=.45)
        ev, _ = E.arrange(p)
        kicks = [t for t,k,v in ev["drums"] if k=="kick"]
        openings.add(tuple(t for t in kicks if t < 32))
        assert variation.signature(p)["kick"] == [t for t in kicks if t<32]
        assert len(kicks) == len(set(kicks)) and all(t in kicks for t,*_ in ev["bass"])
        assert set(range(0,128,8)) <= set(kicks)
        assert all(abs(b[2]-a[2]) <= 12 and a[0]+a[1] <= b[0] for a,b in pairwise(ev["bass"]))
        assert all(0 < d and t%16+d <= 16.001 for t,d,*_ in ev["chords"])
        swung = drums.swing_hits(ev["drums"],drums.swing_for(p))
        feet = [t for t,k,_ in swung if k=="kick"]
        assert all(b-a >= 1.99 for a,b in pairwise(feet))
        pat = E.pattern_for_editing(p)
        written = E.apply_drum_grid_bars(p,pat["drum_grid_bars"])
        played = E.arrange(written)[0]
        assert Counter(played["drums"]) == Counter(ev["drums"])
        assert played["bass"] == ev["bass"]
    assert len(openings) >= 14


def test_electric_player_alternates_muted_roots_with_moves_into_the_fifth():
    motions = set()
    for seed in range(2340, 2360):
        p = song(seed=seed, length="loop8")
        score = E.arrange(p)[0]
        for i in range(8):
            notes = [(t%16, m) for t, d, m, *_ in score["bass"] if t//16 == i]
            if [t for t, m in notes[:3]] != [0, 6, 8]:
                continue
            a, b, c = [m for t, m in notes[:3]]
            if (c-a) % 12 == 7:
                if a == b:
                    motions.add("pedal")
                elif min(a,c) < b < max(a,c):
                    motions.add("rise" if c > a else "fall")
                    assert abs(b-c) <= 4
    assert motions == {"pedal", "rise", "fall"}
