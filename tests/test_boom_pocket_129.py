"""Timing of generated boom-bap eighths against the actual kick performance."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import boom_pocket, drums, engine as E


def take(idea="hip hop beat"):
    p = E.make_plan(idea, seed=89, bpm=85, swing=.28, humanize=.2, length="loop8")
    p["design"]["boom_pocket"] = 1
    return p


@pytest.mark.parametrize("idea", ["hip hop beat", "old school hip hop"])
def test_soul_eighths_stay_looser_away_from_the_kick(idea):
    p = take(idea)
    old = deepcopy(p)
    old["design"].pop("boom_pocket")
    original = E.arrange(old)[0]["drums"]
    assert boom_pocket.hands(old, original) == original
    changed = boom_pocket.hands(p, original)
    assert changed == boom_pocket.hands(E.deserialize_plan(E.serializable_plan(p)), original)
    assert boom_pocket.hands(p, changed) == changed
    assert drums.events_to_grid_bars(original, 8) == drums.events_to_grid_bars(changed, 8)
    sw = drums.swing_for(p)
    kicks = {t for t,k,v in original if k == "kick"}
    shared = solo = 0
    for before, after in zip(original, changed, strict=True):
        t, k, v = before
        step = round(t)
        if k in ("hat", "openhat") and step % 4 == 2 and t-step > .12:
            assert after[1:] == (k, v)
            played = drums.apply_swing(after[0], sw)
            if step in kicks:
                shared += 1
                assert (drums.apply_swing(t, sw)-step)*15000/85 == pytest.approx(25.18, abs=.01)
                assert (played-step)*15000/85 == pytest.approx(4.8)
            else:
                solo += 1
                assert played == pytest.approx(t, abs=.00001)
            continue
        assert before == after
    assert shared and solo


def test_strong_swing_keeps_the_odd_sixteenth_and_an_open_hat_on_its_own():
    p = dict(take(), swing=.45, humanize=1., bpm=70)
    hits = [(2, "kick", 117), (2.2115, "openhat", 67), (3, "hat", 43), (4.11, "snare", 96),
            (6.2115, "openhat", 71), (10, "kick", 108), (10.05, "hat", 65), (14, "hat", 80)]
    fixed = boom_pocket.hands(p, hits)
    assert fixed[:1]+fixed[2:4]+fixed[5:] == hits[:1]+hits[2:4]+hits[5:]
    heard = drums.swing_hits(fixed, drums.swing_for(p))
    assert (heard[1][0]-heard[0][0])*15000/70 == pytest.approx(8., abs=.002)
    assert heard[2][0] == 3.45
    assert (heard[4][0]-6)*15000/70 == pytest.approx(30., abs=.002)
    for swing in (0., .04):
        quiet = [(2, "kick", 117), (2+.47*swing, "hat", 63)]
        assert boom_pocket.hands(dict(p, swing=swing), quiet) == quiet


@pytest.mark.parametrize("hum,swing,old_gap", [(.39,.28,39.16), (1.,.4,82.65), (1.,.45,91.51)])
def test_story_combines_the_source_and_genre_timing_only_once(hum, swing, old_gap):
    p = E.make_plan(style="boombap", direction="story", seed=129, length="loop",
                    beat_vocals=False, bpm=88, humanize=hum, swing=swing)
    assert not p.get("rap") and p["design"]["boom_pocket"] == 1
    original = deepcopy(p)
    del original["design"]["boom_pocket"]
    before, after = (E.arrange(q)[0] for q in (original, p))
    assert E.score_changes(before, after) == {"drums"}
    assert after == E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0]
    assert E.pattern_for_editing(p)["drum_events"] == after["drums"]
    sw = drums.swing_for(p)
    kicks = {t for t,k,v in before["drums"] if k == "kick"}
    assert 26 in kicks
    solo = set()
    for old, new in zip(before["drums"], after["drums"], strict=True):
        t, k, v = old
        step = round(t)
        if k not in ("hat", "openhat") or step % 4 != 2 or t <= step:
            assert old == new
            continue
        assert new[1:] == old[1:]
        assert drums.apply_swing(new[0], sw) == new[0]
        assert 0 < new[0]-step <= min(t-step, .095)
        ms = (new[0]-step)*15000/88
        if step == 26:
            assert (drums.apply_swing(t, sw)-step)*15000/88 == pytest.approx(old_gap, abs=.01)
            assert ms == pytest.approx(4+4*hum, abs=.002)
        if step not in kicks:
            solo.add(round(ms, 3))
    assert len(solo) > 4 and 10 < max(solo) <= 18


def test_story_straight_grid_and_unrelated_subdivisions_stay_put():
    p = E.make_plan(style="boombap", direction="story", seed=129, length="loop",
                    beat_vocals=False, bpm=88, humanize=.39, swing=0.)
    old = deepcopy(p)
    del old["design"]["boom_pocket"]
    assert E.arrange(p) == E.arrange(old)
    hits = [(2, "kick", 117), (2, "hat", 74), (2.6667, "hat", 45), (3.3333, "hat", 59),
            (6.09, "hat", 76), (7, "hat", 43), (8.04, "snare", 104), (10, "openhat", 69)]
    assert boom_pocket.hands(dict(p, swing=.28), hits) == hits


def test_drawn_grid_reference_and_other_drummer_settings_are_untouched():
    p = take()
    hits = [(2, "kick", 101), (2.1316, "hat", 62)]
    assert boom_pocket.hands(p, hits) != hits
    for q in (dict(p, density="original"), dict(p, edited_parts=["drums"]),
              dict(p, reference={"bpm": 85}), dict(p, sketch={"bars": 4}),
              dict(p, instrument_clip={"bars": 1}), dict(p, sounds={"drums": "kit:ref"}),
              dict(p, kit_source={"bpm": 85}), dict(p, style="trap"),
              dict(p, design=dict(p["design"], hat_timing="behind")),
              dict(p, design=dict(p["design"], swing_division=8)),
              dict(p, rhythm=dict(p["rhythm"], groove_version=1))):
        assert boom_pocket.hands(q, hits) == hits
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[0]["hat"][2].update(on=True, div=3, vel=103)
    edited = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    assert not boom_pocket.supported(edited)
    events = E.arrange(edited)[0]["drums"]
    assert [round(t, 4) for t,k,v in events if k == "hat" and 2 <= t < 3] == [2, 2.3333, 2.6667]
