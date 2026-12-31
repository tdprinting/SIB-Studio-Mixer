"""Space between the players on the second statement and the final return."""
from dataclasses import replace
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    arrangement, country, country_lines, country_trap, drums, engine as E,
    session, songcraft, theory, workstation,
)


def song(feel, **kwargs):
    return workstation.compose(False, style="country", country_feel=feel, root=7, scale="major",
                               idea="Full country instrumental", seed=18109,
                               length="auto_song", **kwargs)[0]


def hook(visit, *, final=False, i=2):
    return arrangement.Bar("Hook", visit, i, 8, final, False, .97, 16, root_pc=7)


def old(p):
    return dict(p, design={k: v for k, v in p["design"].items() if k != "country_performance"})


@pytest.mark.parametrize("feel", country.TEMPOS)
def test_reprise_keeps_the_call_then_changes_the_answer_in_time(feel):
    p = song(feel, sounds={"melody": "live:solo"})
    assert country_lines.enabled(p) and songcraft.active(p)
    sw = drums.swing_for(p)
    line = [(2, 1.18, 67, 81), (4, 4.1, 69, 70), (10, 3.3, 71, 76)]
    chord = {7, 11, 2}

    def play(bar, plan=p, phrase=line):
        return country_lines.reprise(plan, bar, phrase, chord)

    for j in (0, 1, 3, 4, 5, 7):
        assert play(hook(2, i=j, final=True)) == line
    assert play(hook(0)) == line
    middle = play(hook(1))
    final = play(hook(2, final=True))
    close = play(hook(2, final=True, i=6))
    assert [len(middle), len(final)] == [2, 3]
    assert final[0] == line[0] and final[-1] == line[-1] and final != line
    assert close != middle and close[-1][2] % 12 in chord
    for phrase in [middle, final, close]:
        assert all(m % 12 in theory.scale_notes(7, "major") for t, d, m, v in phrase)
        assert all(drums.apply_swing(t, sw)+d <= drums.apply_swing(u, sw)
                   for (t, d, *_), (u, *_) in pairwise(phrase))
        assert all(0 < d <= 16-drums.apply_swing(t, sw) for t, d, *_ in phrase)
    assert play(hook(1), phrase=line[:2])[0][1] > 5
    assert play(replace(hook(1), cut=12)) == line
    for q in (old(p), dict(p, take="Space"), dict(p, custom_sections=True),
              dict(p, edited_parts=["melody"]), dict(p, edited_parts=["counter"]),
              dict(p, design=dict(p["design"], hook_dynamics=0)),
              dict(p, design=dict(p["design"], open_hook=1)), dict(p, sketch=True)):
        assert play(hook(1), q) == line


@pytest.mark.parametrize("feel", country.TEMPOS)
def test_acoustic_only_keeps_the_selected_pulse_and_named_players(feel):
    electric = {"live:twang", "live:clean", "live:pedalsteel", "live:bridgegtr",
                "live:jazzgtr", "live:pickbass", "live:bass", "synth:808"}
    for idea, palette in [("Country instrumental", "acoustic"),
                          ("Acoustic only country with a fiddle melody", "session")]:
        for seed in (62980471, 62980473, 62980476, 62980478):
            p, = workstation.compose(False, style="country", idea=idea, country_feel=feel,
                                     length="loop", palette=palette, seed=seed)
            assert country.enabled(p) == feel
            assert p["sounds"]["bass"] == "live:upright"
            assert not electric.intersection(p["sounds"].values())
            if palette == "session":
                assert p["sounds"]["melody"] == "live:solo"
    choice = {"melody": "live:clean", "bass": "live:bass"}
    q = song(feel, palette="acoustic", sounds=choice)
    assert q["sounds"].items() >= choice.items()


@pytest.mark.parametrize("feel", country.TEMPOS)
def test_all_sampled_country_kit_selects_the_full_snare_part_and_prints_the_hook(feel):
    from sib_studio.core.beatgen import compare
    p, = workstation.compose(False, style="country", country_feel=feel, idea="Country instrumental",
                             seed=62980473, length="auto_song", flow="auto", palette="acoustic",
                             environment="off", beat_vocals=False)
    assert p["sounds"]["drums"] == "kit:country"
    score, _ = E.arrange(p)
    assert E._drum_options(p)["country_feel"] == feel
    assert any(k == "snare" for t, k, v in score["drums"])
    counts = {}
    for t, k, v in score["drums"]:
        if k == "snare":
            assert session.kit_file("country", k, v, counts, country_feel=feel)
    if feel == "trap":
        assert session.kit_file("country", "snare", 51, {}, country_feel=feel) == "shortSnare/0.flac"
        assert session.kit_file("country", "snare", 96, {}, country_feel=feel) == "clubSnare/2.flac"
    region = compare.passages(p)["Hook"]
    raw, _ = E.render_raw(p, 12000, region=region, parts=["drums"])
    assert raw["drums"] and all(np.isfinite(x).all() for x in raw["drums"].values())
    assert any(float(np.max(np.abs(x))) > .01 for x in raw["drums"].values())


def test_slow_band_sustains_the_fifth_and_protects_a_real_walk():
    p = song("brushes")
    bar = hook(1, i=3)
    kit = [(0, "kick", 90), (4, "snare", 78), (8, "kick", 78), (12, "snare", 75),
           (14, "kick", 44), (15, "snare", 39)]
    low = [(0, 7., 31, 88, None), (8, 5.5, 38, 80, None), (14, 1.4, 31, 65, None)]
    hits, bass = country.turnaround(p, bar, kit, low, 16)
    assert hits == kit[:4] and len(bass) == 2 and bass[1][1] > low[1][1]
    approach = low[:2] + [(14, 1.4, 35, 65, None)]
    assert country.turnaround(p, bar, kit, approach, 16) == (kit[:5], approach)
    for q in (old(p), E.set_rhythm(p, "fills", "more"), E.set_rhythm(p, "fills", "off"),
              dict(p, edited_parts=["bass"]), dict(p, edited_parts=["drums"])):
        assert country.turnaround(q, bar, kit, low, 16) == (kit, low)
    assert country.turnaround(p, bar, kit, low, 14) == (kit, low)
    assert country.turnaround(p, replace(bar, role="Pre-Hook", i=7, next_hook=True),
                              kit, low, 16) == (kit, low)


@pytest.mark.parametrize("feel", ["shuffle", "train"])
def test_walk_can_answer_before_the_full_band_lift(feel):
    p = song(feel)
    bar = hook(1, i=3)
    kit = [(0, "kick", 94), (4, "snare", 80), (8, "kick", 82),
           (12, "snare", 84), (13, "htom", 61), (14, "kick", 62), (14, "ltom", 74)]
    low = [(0, 7., 31, 88, None), (8, 5., 38, 80, None), (14, 1.4, 35, 65, None)]
    hits, bass = country.turnaround(p, bar, kit, low, 16)
    assert bass == low and hits[:4] == kit[:4]
    assert not any(k.endswith("tom") for t, k, v in hits)
    assert {t for t, k, v in hits if k == "kick"} == {0, 8, 14}
    assert any(t > 12 and k == "snare" for t, k, v in hits)
    lift, _ = country.turnaround(p, replace(bar, i=7, role="Verse", next_hook=True), kit, low, 16)
    assert [k for t, k, v in lift if k.endswith("tom")] == ["htom", "ltom"]
    assert lift[-1][2] < kit[-1][2]
    assert country.turnaround(p, replace(bar, visit=0), kit, low, 16) == (kit, low)


def test_country_rap_guitar_sits_out_the_sung_bar_and_returns_on_the_808():
    p = song("trap", sounds={"chords": "live:steelgtr"})
    bar = replace(hook(0), role="Verse")
    def play(q=p, front=(), source=bar):
        return country_trap.fingerstyle(q, source, (55, 59), {55: 3, 59: 4},
                                        [(0, 5., 31), (11.1, 14., 38)], front, drums.swing_for(q))
    strokes = play()
    assert len(strokes) == 3 and strokes[0][0] == strokes[2][0] == (55,)
    assert strokes[1][0] == (59,) and strokes[2][1] == 11
    assert strokes[0][2] < 11 and all(row[2] < 16 for row in strokes)
    assert not play(front=[(3, 7, 62)]) and not play(source=replace(bar, cut=12))
    for q in (old(p), dict(p, guitar=dict(p["guitar"], mode="strum")),
              dict(p, sounds=dict(p["sounds"], bass="live:bass")),
              dict(p, take="Space"), dict(p, humanize=0), dict(p, sketch=True)):
        assert not play(q)
