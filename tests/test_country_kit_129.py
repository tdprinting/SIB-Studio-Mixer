"""Country kit phrasing, recorded articulations and deterministic pickup loops."""
from itertools import pairwise
from unittest.mock import patch

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    compare, country, country_player, drums, engine as E, session, songcraft, variation,
)


STYLES = {"brushes":"country ballad", "porch":"back porch country",
          "highway":"country rock", "train":"country train beat", "radio":"country pop"}


def plan(feel, seed, **kw):
    return E.make_plan(STYLES[feel], seed=seed, bpm=117, length="loop8", palette="acoustic", **kw)


def test_train_bass_drum_and_rock_backbeat_use_their_own_velocity_layers():
    def mic(feel, voice, level):
        return session.kit_file("country", voice, level, {}, country_feel=feel)
    assert mic("train", "kick", 88) == "cleanKick/0.flac"
    assert mic("train", "kick", 95) == "cleanKick/2.flac"
    assert mic("porch", "kick", 95) == "feltKick/0.flac"
    assert mic("highway", "snare", 65) == "shortSnare/0.flac"
    assert mic("highway", "snare", 80) == "clubSnare/0.flac"
    assert mic("highway", "snare", 85) == "clubSnare/2.flac"
    assert mic("radio", "snare", 85) == "clubSnare/2.flac"
    assert mic("radio", "kick", 95) == "cleanKick/2.flac"
    assert mic(None, "kick", 95) == "feltKick/0.flac"


@pytest.mark.parametrize("feel", STYLES)
def test_new_country_kit_has_a_playable_pulse_and_recorded_velocity_variation(feel):
    positions, accents, files = set(), set(), set()
    for seed in range(55, 88):
        p = plan(feel, seed, humanize=.62, swing=.45)
        assert country_player.kit(p) == feel
        ev, _ = E.arrange(p)
        heads = [(round(t), k, round(v/10)) for t,k,v in ev["drums"]
                 if k in ("hat","ride","openhat","pedal") and t < 32]
        positions.add(tuple(t for t,_,_ in heads))
        accents.add(tuple(heads))
        key = "kick"
        kick = [t for t,k,v in ev["drums"] if k == key]
        assert all(t in kick for t,*_ in ev["bass"])
        assert set(range(0,128,16)) <= set(kick)
        sw = drums.swing_hits(ev["drums"],drums.swing_for(p))
        hands = [t for t,k,v in sw if k in ("hat","ride","openhat","pedal")]
        assert all(b-a > 1.5 for a,b in pairwise(hands))
        take = {}
        for t,k,v in sw:
            if k == "snare":
                files.add(session.kit_file("country", k, v, take, country_feel=feel))
        if feel == "train":
            assert [t for t,k,v in sw if k=="pedal" and t<16] == [4,12]
            assert sum(k == "snare" and t<16 for t,k,v in sw) == 16
        else:
            strong = [t for t,k,v in sw if k=="snare" and v>=70]
            assert {round(s) for s in strong} == set(range(4,128,8))
    if feel == "brushes":
        assert len(positions)>=5
    if feel != "train":
        assert len(accents)>=10
    group = "clubSnare" if feel in ("highway", "radio") else "brushSnare"
    assert {f"{group}/{i}.flac" for i in range(4)} <= files


@pytest.mark.parametrize("feel", STYLES)
def test_kit_respects_zero_feel_density_and_stored_patterns(feel):
    p = plan(feel, 631, humanize=0)
    grid = E.arrange(p)[0]["drums"]
    assert all(t == round(t) for t,k,v in grid)
    for q in (dict(p,density="full"), E.set_rhythm(p, "fills", "more"),
              songcraft.change(p, "hook_dynamics", False)):
        with patch.object(country, "_cymbals", side_effect=AssertionError):
            E.arrange(q)
    written = dict(p,edited_parts=["drums"],drum_events=[(0,"kick",91),(5,"hat",45),(9,"snare",78)])
    assert country_player.kit(written)==feel
    assert E.arrange(written)[0]["drums"] == written["drum_events"]
    off = songcraft.change(p,"studio_depth",False)
    assert country_player.kit(off) is None and "drums" in E.performance_changes(p,off)
    assert not country_player.kit(dict(p, reference={"bpm":117}))
    assert not country_player.kit(dict(p, sounds=dict(p["sounds"], drums="kit:lofi")))


@pytest.mark.parametrize("feel", STYLES)
def test_kit_in_the_last_four_bars_uses_the_same_recordings_as_full_render(feel):
    p = plan(feel, 804, humanize=.9)
    sr = 12000
    region = compare.passages(p)["Loop B"]
    start = round(region[0]*15*sr/p["bpm"])
    def record(area=None):
        return E.render_raw(p,sr,parts=["drums"],region=area)[0]["drums"]
    full, clip = record(), record(region)
    assert {"kick","snare"} <= clip.keys()
    for k, y in clip.items():
        # Ignore the previous bar's decay, particularly the ride cymbal.
        np.testing.assert_allclose(y[2*sr:start],full[k][start+2*sr:2*start],atol=1.e-6)


@pytest.mark.parametrize("length", ("loop", "loop8", "auto_song"))
def test_editing_a_snare_keeps_the_pedal_and_toms_until_the_bar_is_cleared(length):
    p = E.make_plan("country train beat with harmonica, banjo and upright bass",
                    seed=4372, length=length, bpm=118, humanize=.55)
    pat = E.pattern_for_editing(p)
    extra = [hit for hit in pat["drum_events"] if hit[1] in drums.EXTRA_VOICES]
    assert any(v == "pedal" for _,v,_ in extra)
    grid = pat["drum_grid_bars"]
    grid[0]["snare"][2]["vel"] = 83
    edited = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    assert [hit for hit in edited["drum_events"] if hit[1] in drums.EXTRA_VOICES] == extra
    grid = E.pattern_for_editing(edited)["drum_grid_bars"]
    grid[1] = drums.events_to_grid_bars([], bars=1)[0]
    cleared = E.apply_drum_grid_bars(edited, grid, hooks_only=False)
    assert [hit for hit in cleared["drum_events"] if hit[1] in drums.EXTRA_VOICES] == [
        hit for hit in extra if not 16 <= hit[0] < 32]
    assert not any(16 <= t < 32 for t, *_ in cleared["drum_events"])


@pytest.mark.parametrize("feel", STYLES)
def test_country_kick_call_returns_and_history_hears_the_played_answer(feel):
    phrases = set()
    for seed in range(48):
        p = plan(feel, seed)
        assert country.turns(p)
        score, _ = E.arrange(p)
        kicks = [t for t,v,w in score["drums"] if v == "kick"]
        assert variation.signature(p)["kick"] == [t for t in kicks if t < 32]
        assert {t for t,*_ in score["bass"]} <= set(kicks)
        assert set(range(0, 128, 8)) <= set(kicks)
        assert all(b-a >= 2 for a,b in pairwise(kicks))
        first = [t for t in kicks if t < 16][:2]
        if feel == "radio":
            assert first in ([0, 3], [0, 6])
        else:
            assert first == ([0, 4] if feel == "train" else [0, 8])
        phrases.add(tuple(t for t in kicks if t < 32))
        if seed < 4:
            for q in (dict(p, density="original"), dict(p,density="full"), dict(p,edited_parts=["drums"]),
                      dict(p,edited_parts=["bass"]), E.set_rhythm(p, "fills", "off"),
                      E.set_rhythm(p, "fills", "more"), songcraft.change(p, "hook_dynamics", False)):
                assert not country.turns(q)
                old = dict(q,design={k:v for k,v in q["design"].items() if k != "country_turns"})
                assert E.arrange(q) == E.arrange(old)
    assert len(phrases) >= (5 if feel == "brushes" else 8)


def test_the_history_keeps_a_programmed_kick_and_forgets_the_replaced_ones():
    p = E.make_plan("country train beat", length="auto_song", seed=612)
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    for k, cell in enumerate(grid[0]["kick"]):
        cell["on"] = k in (0, 7, 10)
    q = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    remembered = variation.signature(q)["kick"]
    assert [t for t in remembered if t<16] == [0, 7, 10]
    loaded = E.deserialize_plan(E.serializable_plan(q))
    # The grid shows the first full-band chorus. The song can introduce the
    # hook before the second player enters, with its own bar-two answer.
    start = E.arrangement.hook_start(E.sections(loaded), 2, False)
    assert remembered == [t-start for t,k,_ in E.arrange(loaded)[0]["drums"]
                          if k=="kick" and start <= t < start + 32]
    grid[1] = drums.events_to_grid_bars([], bars=1)[0]
    manual = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    assert variation.signature(manual)["kick"] == [0, 7, 10]
