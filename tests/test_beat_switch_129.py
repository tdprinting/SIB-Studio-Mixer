"""A double-time change belongs to the chosen song, including its editor and previews."""
from copy import deepcopy
from itertools import pairwise
from unittest.mock import patch

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    beat_switch, compare, drums, engine as E, interplay, production_mix, songcraft, variation,
)


PROMPTS = ("psychedelic trap beat switch", "Travis Scott hard")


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
