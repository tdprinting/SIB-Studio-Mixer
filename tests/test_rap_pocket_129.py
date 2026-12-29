"""Score-level regressions for the generated kick phrases, before rendering."""
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import drums, engine as E, flow, production_mix, variation


def drafts(idea, seed, length="loop8", **options):
    p = E.make_plan(idea, seed=seed, length=length, **options)
    old = dict(p, design=dict(p["design"]))
    old["design"].pop("rap_pocket", None)
    return old, dict(p, design=dict(p["design"], rap_pocket=1))


def feet(score):
    return [t for t, k, _ in score["drums"] if k == "kick"]


def bars(starts):
    return tuple(tuple(t % 16 for t in starts if t // 16 == i) for i in range(8))


@pytest.mark.parametrize("idea,key", [
    ("atmospheric rap beat", "float"), ("hazy trap beat", "late"),
    ("hard trap instrumental", "push"), ("moody melodic rap with loose swing", "swing"),
])
def test_calls_return_and_the_bass_keeps_the_actual_pickups(idea, key):
    old_pairs, new_pairs, phrases = set(), set(), set()
    recall = changed = breaths = 0
    for seed in range(6500, 6524):
        old, p = drafts(idea, seed, flow=key, swing=.45, humanize=1.)
        before, now = (E.arrange(q)[0] for q in (old, p))
        kicks = feet(now)
        a, b = bars(feet(before)), bars(kicks)
        old_pairs.add(a[:2])
        new_pairs.add(b[:2])
        phrases.add(b)
        changed += a != b
        cue = flow.pair(key, seed)[0][1]
        assert b[0][:2] == a[0][:2] == (0, cue)
        assert cue in [t for t, *_ in p["melody"]]
        assert variation.signature(p)["kick"] == [t for t in kicks if t < 32]
        assert all(cell[0] == 0 for i, cell in enumerate(b) if i != 1 or key != "late")
        if key == "late":
            assert b[1] == a[1] and 2 <= b[1][0] <= 6
        if key == "float":
            assert b[1] == (0,)
        recall += cue in b[2]
        breaths += b[4] == (0,)
        assert b[:4] != b[4:]
        swung = [drums.apply_swing(t, drums.swing_for(p)) for t in (*kicks, 128)]
        assert all(y-x >= 1.99 for x, y in pairwise(swung))
        bass = {t for t, *_ in now["bass"]}
        assert bass <= set(kicks)
        for i in (3, 5, 7):
            assert b[i][-1] == a[i][-1] >= 9
            assert i*16 + b[i][-1] in bass
        # A rest shouldn't shift the drummer's humanized backbeat velocities.
        def backbeat(score):
            return [h for h in score["drums"] if h[1] in ("snare", "clap", "rim")]
        assert backbeat(now) == backbeat(before)
    assert changed >= 20 and recall >= 12 and breaths >= 6
    assert len(phrases) >= 21
    if key in ("float", "late", "push"):
        assert new_pairs - old_pairs and len(new_pairs) >= len(old_pairs)


def test_lane_without_a_flow_stops_copying_the_call_four_times():
    old, p = drafts("hard trap", 6500)
    before, now = (bars(feet(E.arrange(q)[0])) for q in (old, p))
    assert len(set(before[::2])) == 1
    assert now[0][:2] == before[0][:2] and len(set(now[::2])) >= 3
    assert all(k[0] == 0 for k in now)


def test_old_scores_and_explicit_choices_bypass_the_new_phrase():
    old, p = drafts("atmospheric rap beat", 6500)
    assert bars(feet(E.arrange(old)[0])) == (
        (0, 5, 12), (0,), (0, 5), (0, 5, 14), (0,), (0, 10), (0, 5), (0, 6, 12))
    assert E.arrange(dict(p, design=dict(p["design"], rap_pocket=0))) == E.arrange(old)
    for q in (production_mix.change(p, False), dict(p, energy=.6), dict(p, take="Bounce"),
              dict(p, take="Space"), dict(p, edited_parts=["bass"]), dict(p, edited_parts=["drums"]),
              dict(p, sounds=dict(p["sounds"], drums="kit:ref")),
              dict(p, instrument_clip={"bars": 4}), dict(p, custom_sections=E.serialize_sections(p)),
              *(dict(p, density=d) for d in ("open", "full", "original")),
              *(E.set_rhythm(p, "fills", mode) for mode in ("more", "off", "less"))):
        earlier = dict(q, design=dict(q["design"], rap_pocket=0))
        assert E.arrange(q) == E.arrange(earlier)


def test_lock_reroll_recall_and_manual_grid_own_the_same_kicks():
    _, p = drafts("hazy trap beat with a sliding 808", 6520, swing=.45)
    now = E.arrange(p)[0]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == now
    assert E.arrange(E._reroll(p, "bass", None, 8123))[0]["drums"] == now["drums"]
    assert E.arrange(E._reroll(p, "melody", None, 8123))[0]["drums"] == now["drums"]
    locked = E.arrange(E.set_rhythm(p, "bass", "lock"))[0]
    assert locked["drums"] == now["drums"]
    assert [t for t, *_ in locked["bass"]] == feet(now)
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    saved = E.arrange(E.apply_drum_grid_bars(p, grid))[0]
    assert feet(saved) == feet(now) and saved["bass"] == now["bass"]
    for c in grid[2]["kick"]:
        c["on"] = False
    manual = E.apply_drum_grid_bars(p, grid)
    heard = E.arrange(manual)[0]
    assert feet(heard) == [t for t in feet(now) if t//16 != 2]
    assert heard["bass"] == [n for n in now["bass"] if n[0]//16 != 2]


def test_hook_edits_leave_the_verse_and_the_arranged_break_alone():
    old, p = drafts("full atmospheric rap instrumental", 6500, "auto_song",
                    transitions={"hook_drop_beats": 1.5})
    base, score = (E.arrange(q)[0] for q in (old, p))
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[1]["kick"][0]["on"] = False
    q = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    edited = E.arrange(q)[0]
    assert 16 not in variation.signature(q)["kick"]
    start = 0
    verses = []
    for role, size, *_ in E.sections(p):
        end = start + size*16
        if role == "Verse":
            verses.append(tuple(t-start for t in feet(score) if start <= t < end))
            assert all(t in verses[-1] for t in range(0, size*16, 16))
        if role != "Hook":
            for part in ("bass", "drums"):
                assert [n for n in edited[part] if start <= n[0] < end] == [
                    n for n in score[part] if start <= n[0] < end]
        if role not in ("Hook", "Verse"):
            assert [t for t in feet(score) if start <= t < end] == [
                t for t in feet(base) if start <= t < end]
        start = end
    assert len(set(verses)) >= 2
