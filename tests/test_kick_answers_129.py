"""The opening pickup can move, while the foot and the bass share the take."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import drums, engine as E, flow, production_mix, variation


def opening(style, seed, **options):
    idea = ("after hours instrumental with tape keys and a round 808" if style == "night"
            else "moody melodic rap backing beat with loose swing, piano and a punchy 808")
    return E.make_plan(idea, seed=seed, length="loop8", swing=.45, humanize=1., **options)


def kicks(events):
    return tuple(t for t, k, v in events["drums"] if k == "kick" and t < 32)


@pytest.mark.parametrize("style", ["swing", "night"])
def test_two_bar_kick_phrase_keeps_the_first_accent_and_saves_the_real_opening(style):
    phrases, lows = set(), set()
    for seed in range(6500, 6596):
        p = opening(style, seed)
        assert p["design"]["kick_answers"] == 1
        ev = E.arrange(p)[0]
        feet = kicks(ev)
        phrases.add(feet)
        lows.add(tuple(t for t, *_ in ev["bass"] if t < 32))
        assert list(feet) == variation.signature(p)["kick"]
        assert feet[0] == 0 and 16 in feet and 4 <= len(feet) <= 5
        assert not ({4, 12, 20, 28} & set(feet))
        starts = [drums.apply_swing(t, .45) for t in (*feet, 32)]
        assert min(b-a for a, b in pairwise(starts)) >= 1.95
        if style == "swing":
            assert feet[:2] == flow.pair("swing", seed)[0][:2] and feet[-1] in (27, 29)
        else:
            assert feet[1] == p["rhythm"]["cell"][0]
            assert len([n for n in ev["bass"] if n[0] < 16]) <= 2
        assert all(t in feet for t,*_ in ev["bass"] if t < 32)
        assert all(t+d <= u+.0001 for (t,d,*_), (u,*_) in pairwise(ev["bass"]))
        assert kicks(E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0]) == feet
        assert [t for t,*_ in E.arrange(E.set_rhythm(p, "bass", "lock"))[0]["bass"]
                if t < 32] == list(feet)
    assert {len(phrase) for phrase in phrases} == {4, 5}
    assert len(phrases) >= (23 if style == "swing" else 40)
    assert len(lows) >= (10 if style == "swing" else 25)


@pytest.mark.parametrize("style", ["swing", "night"])
def test_old_takes_and_explicit_drum_controls_preserve_their_choices(style, monkeypatch):
    for seed in (6501, 6506, 6523):
        p = opening(style, seed)
        def earlier(plan):
            old = deepcopy(plan)
            old["design"].pop("kick_answers")
            return old

        for q in (production_mix.change(p, False), dict(p, take="Bounce"), dict(p, take="Space"),
                  dict(p, density="full"), dict(p, density="open"), dict(p, edited_parts=["bass"]),
                  dict(p, edited_parts=["drums"]), E.set_rhythm(p, "fills", "more")):
            assert E.arrange(q) == E.arrange(earlier(q))
        for q in (earlier(p), p):
            played = E.arrange(q)[0]
            pattern = E.pattern_for_editing(q)["drum_grid_bars"]
            committed = E.arrange(E.apply_drum_grid_bars(q, pattern))[0]
            assert committed["bass"] == played["bass"] and kicks(committed) == kicks(played)
            monkeypatch.setattr("random.randrange", lambda *args: 33190)
            assert kicks(E.arrange(E.reroll(q, "bass"))[0]) == kicks(played)
            assert E.reroll(q, "drums")["design"].get("kick_answers") == q["design"].get("kick_answers")
    for options in (dict(reference={"bpm":81}), dict(sounds={"drums":"kit:ref"}), dict(density="original")):
        assert "kick_answers" not in opening(style, 6532, **options)["design"]


def test_floating_bass_selects_one_accent_or_a_pedal_and_keeps_the_long_answer():
    figures = set()
    for seed in range(6500, 6564):
        p = E.make_plan("moody melodic rap with floating half-time and a deep 808",
                        seed=seed, swing=.45, humanize=1., length="loop8")
        assert flow.mode(p) == "float" and p["design"]["float_bass"] == 1
        old = deepcopy(p)
        del old["design"]["float_bass"]
        early, now = (E.arrange(q)[0] for q in (old, p))
        assert [t for t,*_ in early["bass"] if t < 32] == [0,16]
        assert now["drums"] == early["drums"]
        shape = tuple(t for t,*_ in now["bass"] if t < 32)
        assert shape[0] == 0 and shape[-1] == 16 and 2 <= len(shape) <= 3
        assert set(shape) <= set(kicks(now)) and 8 not in shape
        assert any(t == 16 and d > 12 for t,d,*_ in now["bass"])
        assert not any(t+d > u for (t,d,*_),(u,*_) in pairwise(now["bass"]))
        assert all(g is None or 0 < abs(m-g) <= 12 for t,d,m,v,g in now["bass"])
        assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == now
        figures.add(shape)
    assert (0,16) in figures and len(figures) >= 7


def test_floating_bass_releases_the_part_to_user_controls_and_replays_grid_edits():
    p = E.make_plan("moody melodic rap beat with floating half time", seed=6501, length="loop8")
    for seed in (0, 12, 55):
        p = dict(p, rhythm=dict(p["rhythm"], bass_seed=seed))
        a = E.arrange(p)[0]
        same = E.apply_drum_grid_bars(p, E.pattern_for_editing(p)["drum_grid_bars"])
        assert E.arrange(same)[0]["bass"] == a["bass"]
        for q in (E.set_rhythm(p, "bass", "lock"), E.set_rhythm(p, "bass", "space"),
                  E.set_rhythm(p, "bass", "bounce"), E.set_rhythm(p, "fills", "more"),
                  dict(p, density="open"), dict(p, density="full"), dict(p, energy=.6),
                  production_mix.change(p, False), dict(p, edited_parts=["bass"])):
            old = dict(q, design=dict(q["design"], float_bass=0))
            assert E.arrange(q)[0]["bass"] == E.arrange(old)[0]["bass"]


def test_hook_grid_history_hears_the_edited_kick_in_a_rap_flow():
    p = E.make_plan("full moody rap instrumental", seed=6555, length="auto_song", flow="float")
    assert E.can_edit_hooks(p)
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[0]["kick"][3].update(on=True, vel=101)
    grid[1]["kick"][0]["on"] = False
    q = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    opening = [t for t,v,_ in E.pattern_for_editing(q)["drum_events"] if v == "kick" and t < 32]
    assert 3 in opening and 16 not in opening
    assert variation.signature(q)["kick"] == opening


@pytest.mark.parametrize("seed", [6501, 6502])
def test_drill_remembers_the_performed_kick_and_connects_long_requested_slides(seed):
    p = E.make_plan("UK drill with a sliding 808", seed=seed, length="loop", swing=.45)
    score = E.arrange(p)[0]
    assert variation.signature(p)["kick"] == list(kicks(score))
    low = score["bass"]
    assert next(g for t,d,m,v,g in low if t == 11) == next(m for t,d,m,*_ in low if t == 16)


def test_drill_fifth_over_the_next_root_falls_from_its_octave():
    p = E.make_plan("UK drill with a sliding 808", seed=6540, length="loop8", swing=0.)
    low = E.arrange(p)[0]["bass"]
    assert next((m,g) for t,d,m,v,g in low if t == 107) == (50, 38)
    assert next(m for t,d,m,*_ in low if t == 112) == 38
    # A short isolated fall has its own destination well before beat one.
    assert next((m,g) for t,d,m,v,g in low if t == 59) == (38, 31)


def test_requested_slide_resolves_at_a_swung_seam_only_if_the_gap_is_short():
    from sib_studio.core.beatgen.interplay import resolve_slides
    line = [(0, 4., 33, 101, None), (11, 3.3, 40, 96, 35)]
    other = list(line)
    resolve_slides(line, 1, True, requested=True, swing=.45)
    resolve_slides(other, 1, True, requested=True)
    assert line[-1][-1] == 33 and other[-1][-1] == 35
