"""The slow R&B rhythm section shares one kick figure, even in a quiet verse."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import (
    after_hours, arrangement, compare, drums, engine as E, production_mix, variation,
)


def take(seed, **kwargs):
    return E.make_plan("after hours instrumental with Tape Keys, guitar and deep 808",
                       seed=seed, bpm=80, root=5, length="loop8", swing=.45, **kwargs)


@pytest.mark.parametrize("mode,level", [("Hook", .4), ("Space", 1.), ("Bounce", .8), (None, 1.)])
def test_downbeats_and_soft_rims_survive_the_full_range_of_humanization(mode, level):
    openings = set()
    for seed in range(12):
        p = dict(take(seed, humanize=1., energy=level), take=mode)
        assert after_hours.active(p)
        p["custom_sections"] = [["Hook", 8, 1., E.PARTS], ["Verse", 8, .76, E.PARTS]]
        score = E.arrange(p)[0]
        kick = [s for s, k, _ in score["drums"] if k == "kick"]
        opening = [s for s in kick if s < 32]
        assert opening == variation.signature(p)["kick"]
        openings.add(tuple(opening))
        assert all(t in kick for t, *_ in score["bass"])
        hats = []
        for i in range(16):
            bar = [(t % 16, k, v) for t,k,v in score["drums"] if t//16 == i]
            assert [round(t) for t,k,v in bar if k in ("clap", "rim", "snare")
                    and abs(t % 8 - 4) < .16] == [4, 12]
            ticks = [t for t,k,v in bar if k in ("hat", "shaker", "openhat", "pedal")]
            assert all(t < 15.94 for t in ticks)
            assert all(b-a > .25 for a,b in pairwise(ticks))
            hats.append(len(ticks))
        assert hats[8:10] == [0, 0]
        if mode != "Space":
            assert min(hats[10:12]) > 0
        if mode == "Space" or level < .8:
            assert len(opening) <= 4
    assert len(openings) >= 4


def test_opening_kick_edits_are_audible_and_the_other_sections_keep_their_feel():
    p = dict(take(4321), length="auto_song", custom_sections=[
        ["Hook", 8, 1., E.PARTS], ["Verse", 8, .7, E.PARTS], ["Hook", 8, 1., E.PARTS]])
    old = E.arrange(p)[0]
    grid = deepcopy(E.pattern_for_editing(p)["drum_grid_bars"])
    for i, cell in enumerate(grid[1]["kick"]):
        cell["on"] = i in (0, 6, 11)
    q = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    played = E.arrange(q)[0]
    assert variation.signature(q)["kick"] == [t for t,k,_ in played["drums"] if k == "kick" and t < 32]
    for bar in (1, 17):
        assert [s % 16 for s,k,v in played["drums"] if k == "kick" and s//16 == bar] == [0, 6, 11]
        assert [t % 16 for t,*_ in played["bass"] if t//16 == bar] == [0, 6, 11]
    for name in ("drums", "bass"):
        assert [n for n in played[name] if 128 <= n[0] < 256] == [n for n in old[name] if 128 <= n[0] < 256]


def test_generated_cadence_and_manual_chart_are_independent():
    for scale in ("major", "minor"):
        dim = 6 if scale == "major" else 1
        for seed in range(22):
            p = take(seed, scale=scale)
            chart = p["progression"]
            assert len(chart) == 8 and chart[:2] == chart[4:6]
            assert chart[2:4] != chart[6:]
            assert dim not in (chart[3], chart[-1])
            assert not any(a == b == dim for a, b in pairwise(chart))
        fixed = [0, dim, dim, dim]
        q = take(19, scale=scale, progression=fixed)
        assert q["fixed_harmony"] and q["progression"] == fixed
    loop = E.make_plan("after hours four bar loop", seed=7)
    assert len(loop["progression"]) == loop["loop_bars"] == 4


@pytest.mark.parametrize("humanize", [0., .84, 1.])
def test_swung_bass_pickup_speaks_before_the_arranged_stop(humanize):
    from sib_studio.core.beatgen import performance
    p = E.make_plan("soulful R&B at 86 bpm with guitar and piano", length="auto_song",
                    seed=92115, flow="auto", swing=.44, humanize=humanize)
    p["transitions"] = dict(p["transitions"], hook_drop_beats=1.5)
    p["custom_sections"] = [["Verse", 8, .73, ["drums", "bass"]], ["Hook", 8, 1., E.PARTS]]
    ev = E.arrange(p)[0]
    assert p["sounds"]["bass"] == "live:bass"
    played, swing, _ = performance.perform(p, "bass", ev["bass"])
    t, d, *_ = next(n for n in played if 121 <= n[0] < 122)
    assert drums.apply_swing(t, swing) == pytest.approx(121.44)
    assert d*15/p["bpm"] >= .045
    assert 121.44+d < 122
    assert any(t == 121 and name == "kick" for t, name, _ in ev["drums"])


@pytest.mark.parametrize("idea", ["soulful R&B", "slow jam", "R&B backing beat with electric bass"])
def test_slow_rnb_keeps_its_own_bassist_and_form_when_using_the_new_pocket(idea):
    for i in range(5):
        p = E.make_plan(idea, seed=518+i, length="auto_song", bpm=83, scale="major")
        assert p.get("direction") is None and p["sounds"]["bass"] == "live:bass"
        assert after_hours.active(p) and E.songcraft.active(p) and E.studio_depth.active(p)
        assert len(p["progression"]) == 8 and p["progression"][:2] == p["progression"][4:6]
        events, _ = E.arrange(p)
        offset = 0
        for role, length, _, parts in E.sections(p):
            if role == "Hook":
                break
            offset += 16*length
        if "backing beat" in idea:
            # The first hook can omit the reply. Rate a backing track by
            # the actual four-bar comparison with both players.
            assert E.songcraft.active(p, "open_hook")
            offset = compare.passages(p)["Hook"][0]
        assert variation.signature(p)["kick"] == [
            t-offset for t, k, _ in events["drums"] if k == "kick" and offset <= t < offset+32]
        legacy = deepcopy(p)
        del legacy["design"]["night_pocket"]
        assert not after_hours.active(legacy) and not E.songcraft.active(legacy)
    for q in (E.make_plan(idea, seed=1, bpm=115), E.make_plan(idea, seed=1, reference={"bpm":83})):
        assert "night_pocket" not in q["design"]


def test_grid_exact_rnb_keeps_the_written_gate_clear_of_a_swung_rest():
    from sib_studio.core.beatgen import performance, studio_depth
    p = E.make_plan("R&B with guitar and piano", seed=47, length="auto_song", swing=.45, humanize=0)
    score, _ = E.arrange(p)
    for part in ("chords", "melody", "counter"):
        raw = score[part]
        played, swing, expressive = performance.perform(p, part, raw)
        assert played is raw and not expressive
        for stop, start, _ in studio_depth.hook_rests(p, E.sections(p)):
            assert all(drums.apply_swing(t, swing)+d <= stop+.0001 for t,d,*_ in played if t < start)


def test_original_plans_sequencer_and_explicit_bass_modes_keep_their_ownership():
    p = take(340)
    old = deepcopy(p)
    old["design"].pop("night_pocket")
    assert not after_hours.active(old)
    assert E.arrange(p) != E.arrange(old)
    assert E.arrange(production_mix.change(p, False)) == E.arrange(production_mix.change(old, False))
    for override in (dict(reference={"bpm":80}), dict(density="full"), dict(density="original"),
                     dict(sketch={"bars":4}), dict(instrument_clip={"enabled":True}),
                     dict(edited_parts=["drums"]), dict(edited_parts=["bass"]),
                     dict(sounds=dict(p["sounds"], drums="kit:ref")), dict(rhythm=dict(p["rhythm"], fills="more"))):
        assert not after_hours.active(dict(p, **override))
    for mode in ("lock", "space", "bounce"):
        q = E.set_rhythm(p, "bass", mode)
        bar = arrangement.Bar("Hook", 0, 1, 8, False, False, 1., 16)
        assert after_hours.release(q, bar, 10, 6, .9, 15) == (.9, 15)
    manual = drums.events_to_grid_bars([(0., "kick", 96), (15.98, "hat", 47)], bars=8)
    q = E.apply_drum_grid_bars(p, manual)
    assert E.arrange(q)[0]["drums"] == q["drum_events"]


def test_anticipated_hat_is_not_left_in_a_drop_or_the_wrong_section():
    p = take(917)
    p["custom_sections"] = [["Verse", 1, .8, ["drums"]], ["Hook", 2, 1., ["drums"]]]
    p["drum_events"] = [(0, "kick", 115), (15.97, "hat", 92), (16, "kick", 111)]
    score = E.arrange(p)[0]
    assert [(t,k) for t,k,_ in score["drums"] if k == "hat"] == [(32, "hat")]
    # An explicit performance can still place a note just before the line.
    written = dict(p, edited_parts=["drums"])
    assert (31.97, "hat", 92) in E.arrange(written)[0]["drums"]
