"""A double-time change belongs to the chosen song, including its editor and previews."""
from copy import deepcopy
from itertools import pairwise
from unittest.mock import patch

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    beat_switch, chord_palette, compare, drums, engine as E, interplay, production_mix,
    songcraft, theory, variation,
)


PROMPTS = ("psychedelic trap beat switch", "Travis Scott hard")


def modal_song(text, mode, seed):
    i = seed-4310
    return E.make_plan(text, seed=seed, scale=mode, root=i % 12, length="auto_song", flow="auto",
                       swing=(.45, .0, .13)[i % 3], humanize=(0., .26, .54, .94)[i//3 % 4])


def test_modal_singer_writes_a_consonant_opening_before_the_band_reprises_it(monkeypatch):
    p = modal_song("psychedelic trap beat switch with a sung hook", "phrygian", 4316)
    earlier = deepcopy(p)
    del earlier["design"]["modal_turns"]
    source = E.voices.write(earlier)
    assert [n[2] for n in source[:3]] == [67, 69, 66]
    call = p["counter"][:3]
    assert [n[2] for n in call] == [66, 69, 66]
    assert [n[:2] for n in source] == [n[:2] for n in p["counter"]]
    monkeypatch.setattr("random.randrange", lambda *a: 39181)
    for q in (p, E.reroll(p, "bass"), E.deserialize_plan(E.serializable_plan(p))):
        line = E.arrange(q)[0]["counter"]
        for start, _ in regions(q, "Hook"):
            lead = [(round(t-start, 5), d, m) for t,d,m,v in line
                    if start <= t < start+16 and line.roles[t,m] == "lead"]
            assert lead == [n[:3] for n in call]
    assert songcraft.modal_pickups(dict(p, edited_parts=["counter"]), source) == source
    assert songcraft.modal_pickups(dict(p, edited_parts=["chords"]), source) == source
    edited = E.apply_note_edits(p, {"counter": source})
    assert edited["counter"] == source


def test_modal_resolution_keeps_the_approach_and_its_exact_release():
    p = modal_song("psychedelic trap beat switch with a sung hook", "harmonic minor", 4370)
    old = deepcopy(p)
    del old["design"]["modal_turns"]
    def answer(notes):
        return [(t-16,d,m) for t,d,m,v in notes if 16 <= t < 32]
    assert answer(E.voices.write(old)) == [(2., 3.5, 68), (5.5, 5.2, 67)]
    assert answer(p["counter"]) == [(2., 1.5, 68), (3.5, 7.2, 67)]
    short = modal_song("hard trap with a sung hook", "phrygian", 4314)
    lead = E.arrange(short)[0]["counter"]
    assert [m for t,d,m,v in lead if t//16 == 12 and lead.roles[t,m] == "lead"] == [71, 67, 65, 67]


def test_bar_seven_transposes_the_return_inside_the_mode_without_a_tritone():
    p = modal_song("Travis Scott hard trap beat switch", "dorian", 4311)
    earlier = deepcopy(p)
    del earlier["design"]["modal_turns"]
    def answer(q):
        return [m for t,d,m,v in E.arrange(q)[0]["melody"] if t//16 == 38]
    assert answer(earlier) == [70, 64, 70]
    assert answer(p) == [70, 66, 70]
    assert answer(E.deserialize_plan(E.serializable_plan(p))) == answer(p)


def regions(plan, role):
    step = 0
    for name, n, energy, parts in E.sections(plan):
        if name == role:
            yield step, step+16*n
        step += 16*n


def kit(events, start, size=1):
    return [(round(t-start, 3), name, v) for t,name,v in events["drums"] if start<=t<start+16*size]


def back(events, start):
    return {round(t) for t, name, v in kit(events, start) if name in ("snare","clap","rim") and v >= 65}


@pytest.mark.parametrize("idea", PROMPTS)
def test_turn_changes_meter_without_moving_the_tempo_or_erasing_the_original_groove(idea):
    patterns, hats = set(), set()
    for seed in range(770, 796):
        p = E.make_plan(idea, bpm=149, seed=seed, swing=.45, humanize=.85, scale="minor")
        assert beat_switch.supported(p) and songcraft.active(p) and E.studio_depth.active(p)
        assert p["bpm"] == 149 and p["transitions"]["bridge_tape_stop"]
        first, second = regions(p, "Verse")
        before, after = first[0], second[0]
        ev, bars = E.arrange(p)
        for i in range(4):
            assert back(ev,before+i*16) == {8}
            assert back(ev,after+i*16) == {4,12}
        # The orbit version returns to half-time after a four-bar double.
        assert back(ev,after+64) == ({8} if p.get("rap") else {4,12})
        if p.get("rap"):
            assert not any(k=="kick" for t,k,v in kit(ev,before+64,4))
        kicks = tuple(t for t,k,v in kit(ev,after,2) if k=="kick")
        assert kicks[0] == 0 and all(b-a >= 2 for a,b in pairwise(kicks))
        patterns.add(kicks)
        hats.add(tuple(round(t) for t,k,v in kit(ev,after,2) if k in ("hat","openhat")))
        assert all(t-after in kicks for t,*_ in ev["bass"] if after <= t < after+32)
        hook = next(regions(p,"Hook"))[0]
        assert variation.signature(p)["kick"] == [t for t,k,v in kit(ev,hook,2) if k == "kick"]
        assert compare.passages(p)["Beat switch"][0] == after
        assert compare.chart(p,"Beat switch")[0] != compare.chart(p,"Verse")[0]
        assert len(compare.chart(p,"Beat switch")) == 4
    assert len(patterns) >= 14 and len(hats) >= 3


@pytest.mark.parametrize("idea", PROMPTS)
@pytest.mark.parametrize("length", ["loop","loop8","short"])
def test_even_short_requests_get_both_pulses(idea, length):
    p = E.make_plan(idea, length=length, seed=89, humanize=0)
    score, n = E.arrange(p)
    if length == "short":
        first, last = [a for a,b in regions(p,"Hook")]
    else:
        first, last = 0, n*8
    assert back(score,first) == {8} and back(score,last) == {4,12}
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == score


@pytest.mark.parametrize("idea", PROMPTS)
def test_explicit_chords_manual_instruments_and_legacy_switch_takes_are_respected(idea):
    p = E.make_plan(idea, seed=448, progression=[0,3,5,4], scale="minor")
    assert compare.chart(p,"Beat switch") == compare.chart(p,"Verse")
    assert E.can_edit_hooks(p) and len(E.pattern_for_editing(p)["drum_grid_bars"]) == 8
    for q in (dict(p,density="full"), E.set_rhythm(p,"fills","more"),
              production_mix.change(p,False), dict(p,edited_parts=["bass"])):
        with patch.object(beat_switch, "feet", side_effect=AssertionError):
            E.arrange(q)
    q = E.apply_note_edits(p, {"bass":[(1, 8, 36, 104, None)]})
    assert not beat_switch.phrased(q)
    at = list(regions(q,"Verse"))[-1][0]
    assert (at+1, 8., 36, 104, None) in E.arrange(q)[0]["bass"]
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    q = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    assert not beat_switch.phrased(q) and "Beat switch" not in compare.passages(q)
    assert kit(E.arrange(q)[0], at, 2) == kit(E.arrange(q)[0], at+128, 2)
    old = deepcopy(p)
    del old["design"]["switch_phrasing"]
    for q in (old, dict(p, reference={"bpm":147}), dict(p, sketch={"follow":1}),
              dict(p, instrument_clip={"enabled":True}), dict(p, sounds=dict(p["sounds"],drums="kit:ref"))):
        assert not beat_switch.supported(q) and not interplay.supported(q) and not songcraft.supported(q)
    assert not beat_switch.supported(E.make_plan("Travis Scott hard without a beat switch",seed=5))


def test_hear_the_switch_and_final_hook_in_matched_auditions():
    plans = [dict(E.make_plan("psychedelic trap beat switch with sung hook",bpm=146,seed=i),take="Hook")
             for i in (231, 232)]
    for p in plans:
        ev = E.arrange(p)[0]
        lead = ev["melody"]
        words = ev["counter"]
        for a,b in regions(p,"Hook"):
            assert not any(abs(t-s)<.37 for t,*_ in lead if a<=t<b for s,*_ in words if a<=s<b)
        last = list(regions(p,"Hook"))[-1]
        assert compare.passages(p)["Final hook"][0] == last[0]
    for passage in ("Beat switch","Final hook"):
        assert passage in compare.shared(plans)
        pairs = compare.render(plans,passage,12000)
        assert all(a.shape == (round(64*12000*15/146),2) and np.std(a) > .01 for a in pairs)
        assert not np.array_equal(*pairs)


@pytest.mark.parametrize("scale", chord_palette.MODAL_TURNS)
@pytest.mark.parametrize("idea", ["hard trap beat switch", "Travis Scott hard trap beat switch"])
def test_modal_switch_changes_the_played_bass_and_harmony_and_returns_to_the_hook(idea, scale):
    turns = set()
    for seed in (4310, 4322, 4363, 4375):
        p = E.make_plan(idea, seed=seed, scale=scale, root=seed % 12, length="auto_song")
        assert p["design"]["modal_turns"] == 1
        switch = compare.chart(p, "Beat switch")
        assert switch[0] != compare.chart(p, "Verse")[0]
        assert compare.chart(p, "Hook") == compare.chart(p, "Final hook")
        assert all(not any(s in name for s in ("dim", "aug", "sus(b2)", "(b9)")) for name in E.song_chords(p))
        score, _ = E.arrange(p)
        start = compare.passages(p)["Beat switch"][0]
        _, _, degrees, colors = chord_palette.resolve(switch, p["root"], scale)
        for i, (degree, quality) in enumerate(zip(degrees, colors)):
            first = start+i*16
            bass = next(n[2] for n in score["bass"] if first <= n[0] < first+16)
            assert bass % 12 == theory.degree_pitch(p["root"], scale, degree) % 12
            played = {m % 12 for t, d, m, v in score["chords"] if first <= t < first+16}
            expected = theory.voice_chord(p["root"], scale, degree, quality=quality)
            assert played and played <= {k % 12 for k in expected}
        assert tuple(degrees) in chord_palette.MODAL_TURNS[scale]
        turns.add(tuple(degrees))
        if seed == 4363:
            loaded = E.deserialize_plan(E.serializable_plan(p))
            assert E.arrange(loaded)[0] == score
            assert compare.chart(loaded, "Beat switch") == switch
    assert len(turns) >= 2


@pytest.mark.parametrize("scale", chord_palette.MODAL_TURNS)
def test_modal_choices_keep_written_charts_edited_bass_and_preexisting_takes(scale):
    text = "hard trap beat switch"
    p = E.make_plan(text, seed=4363, scale=scale, progression=[0, 4, 1, 6], chord_qualities=["triad"]*4)
    assert p["progression"] == [0, 4, 1, 6]
    assert compare.chart(p, "Beat switch") == compare.chart(p, "Verse")
    generated = E.make_plan(text, seed=4363, scale=scale)
    old = deepcopy(generated)
    del old["design"]["modal_turns"]
    for q in (old, songcraft.change(generated, "hook_dynamics", False),
              E.update_chord_bar(generated, 0, 3, "add9"),
              E.apply_note_edits(generated, {"bass": [(0., 7., 38, 100, None)]})):
        assert compare.chart(q, "Beat switch") == compare.chart(q, "Verse")
    for opts in ({"density": "original"}, {"reference": {"bpm": 151}}, {"sounds": {"drums": "kit:ref"}}):
        assert "modal_turns" not in E.make_plan(text, seed=4363, scale=scale, **opts)["design"]
