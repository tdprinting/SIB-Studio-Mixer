"""Auto hat replies share the played kick and backbeat clocks."""
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import arrangement, drums, engine as E, hi_hats


def take(idea="trap beat", **options):
    plan = E.make_plan(idea, seed=89, length="loop8", **options)
    plan["design"]["hat_phrases"] = 1
    return plan


def legacy(plan):
    design = dict(plan["design"])
    design.pop("hat_phrases")
    return dict(plan, design=design)


def bar(i=1, role="Hook"):
    return arrangement.Bar(role, 0, i, 8, False, False, 1., 16)


def test_missing_triplet_head_becomes_a_single_swung_pickup():
    # The hand pattern in seed 231 drops step 6 but keeps both grace notes.
    p = take(swing=.45, bpm=219)
    kit = [(4, "hat", 84), (6.6667, "hat", 37), (7.3333, "hat", 54),
           (8, "hat", 67), (8.01, "snare", 81)]
    assert hi_hats.play(legacy(p), "auto", bar(), kit, []) == kit
    fixed = hi_hats.play(p, "auto", bar(), kit, [])
    assert fixed == [kit[0], (7, "hat", 46), *kit[3:]]
    def gap(events):
        hats = [t for t,k,v in drums.swing_hits(events, drums.swing_for(p)) if k == "hat"]
        return min(b-a for a,b in pairwise(hats))*15000/p["bpm"]
    assert gap(kit) < 24
    assert gap(fixed) > 37
    assert hi_hats.play(p, "auto", bar(), kit, [(6, 8)]) == kit
    split = [kit[0], (6, "rim", 61), *kit[1:]]
    assert hi_hats.play(p, "auto", bar(), split, []) == split


def test_roll_into_snare_yields_to_swung_kick_and_keeps_explicit_thirds():
    p = take(swing=.2, bpm=132, flow="push")
    kit = [(6, "hat", 68), (7, "kick", 112), (8.02, "snare", 105), (12, "hat", 72)]
    def reply(plan, mode, hits):
        events = hi_hats.play(plan, mode, bar(), hits, [(9, 16)])
        return [(t,v) for t,k,v in drums.swing_hits(events, drums.swing_for(plan)) if k == "hat" and t < 8]
    old = reply(legacy(p), "auto", kit)
    assert [t for t,_ in old] == [6, 6.6667, 7.3333]
    assert reply(p, "auto", kit) == [(6, 68), (7.2, 39)]
    for mode in ("triplets", "fast"):
        assert reply(p, mode, kit) == reply(legacy(p), mode, kit)
    roll = reply(p, "auto", [kit[0], *kit[2:]])
    assert [t for t,_ in roll] == [6, 6.6667, 7.3333]
    assert roll[0][1] > roll[1][1] > roll[2][1]


def test_rnb_answers_either_side_of_the_actual_claps():
    p = take("R&B beat", bpm=78)
    kit = [(0, "hat", 88), (2, "hat", 64), (4.02, "clap", 108), (6, "hat", 66),
           (8, "hat", 78), (10, "hat", 61), (12.02, "clap", 108), (14, "hat", 64)]
    def pickup(i):
        hits = hi_hats.play(p, "auto", bar(i), kit, [])
        return [t for t,k,v in hits if k == "hat" and t % 2]
    assert not pickup(0)
    assert pickup(1) in ([7], [15])
    assert pickup(5) in ([3], [11])
    assert hi_hats.play(p, "auto", bar(), kit, [(0, 16)]) == kit


@pytest.mark.parametrize("idea", ["trap beat", "melodic rap", "R&B beat"])
def test_only_automatic_hats_change_and_the_grid_freezes_the_phrase(idea):
    p = take(idea, swing=.2)
    original = E.arrange(legacy(p))[0]
    score = E.arrange(p)[0]
    assert score == E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0]
    assert E.score_changes(original, score) == {"drums"}
    assert [h for h in score["drums"] if h[1] != "hat"] == [
        h for h in original["drums"] if h[1] != "hat"]
    if p["style"] != "rnb":
        def tails(events):
            return [sum(k == "hat" and start-.1 <= t < start+2 for t,k,v in events) for start in (62, 126)]
        assert tails(original["drums"]) == [3, 3]
        short, full = sorted(tails(score["drums"]))
        assert short in (1, 2) and full == 3
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[0]["hat"][3].update(on=True, vel=96, div=3)
    edited = E.apply_drum_grid_bars(p, grid)
    assert E.arrange(edited) == E.arrange(legacy(edited))
    assert [round(t, 4) for t,k,v in E.arrange(edited)[0]["drums"] if k == "hat" and 3 <= t < 4] == [
        3, 3.3333, 3.6667]
    for mode in ("off", "written", "straight", "fast", "triplets"):
        q = hi_hats.change(p, mode)
        assert E.arrange(q) == E.arrange(legacy(q))
