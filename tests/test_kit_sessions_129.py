"""Microphone choice, drum dynamics and song-relative kit playback."""
from copy import deepcopy
from itertools import product
from unittest.mock import patch

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    compare, drums, engine as E, producer, session, songcraft, sounds,
)


CASES = {
    "dryroom": "moody rap beat with guitar",
    "wideclap": "hard trap with a beat switch",
    "softroom": "R&B at 80 bpm with strings",
    "roadhouse": "country rock instrumental",
}


@pytest.mark.parametrize("kit,idea", CASES.items())
def test_saved_kit_selects_the_same_mics_on_both_sides_of_an_edit(kit, idea):
    name = "kit:"+kit
    p = E.make_plan(idea, sounds={"drums": name}, seed=4091, length="loop8", flow="auto")
    assert p["sounds"]["drums"] == name and sounds.available(name)
    assert (name, session.KITS[kit].name) in sounds.catalog("drums")
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[5]["snare"][2] = dict(on=True, div=3, vel=74)
    q = E.apply_drum_grid_bars(p, grid)
    assert q["sounds"]["drums"] == name
    restored = E.deserialize_plan(E.serializable_plan(q))
    assert restored["sounds"]["drums"] == name
    with patch("random.randrange", return_value=12453):
        assert E.reroll(restored, "bass")["sounds"]["drums"] == name
    sr = 12000
    region = compare.passages(p)["Loop B"]
    cut = round(region[0]*sr*15./p["bpm"])
    full = E.render_raw(q, sr, parts=["drums"])[0]["drums"]
    excerpt = E.render_raw(restored, sr, parts=["drums"], region=region)[0]["drums"]
    for voice, x in excerpt.items():
        assert np.isfinite(x).all()
        np.testing.assert_array_equal(x[sr*2:cut], full[voice][cut+sr*2:2*cut])


@pytest.mark.parametrize("kit,voice", list(product(CASES, ("hat", "snare", "kick", "openhat"))))
def test_articulations_reach_both_velocity_layers_and_round_robins(kit, voice):
    data = session.KITS[kit]
    split = data.layers[("kick", "snare", "hat", "openhat").index(voice)]
    takes = {}
    files = [session.kit_file(kit, voice, v, takes)
             for v in (split-1, split-1, split, split, split-1)]
    group = getattr(data, voice)
    assert files == [f"{group}/{i}.flac" for i in (0, 1, 2, 3, 0)]


@pytest.mark.parametrize("idea", ["Drake type beat", "Travis Scott type beat",
                                  "country rock instrumental", "hard trap beat"])
def test_only_automatic_sessions_vary_the_kit_without_changing_the_notes(idea):
    kits = set()
    for seed in range(16):
        def write(**options):
            return E.make_plan(idea, seed=seed, flow="auto", length="loop", **options)
        p = write()
        base = "kit:"+p["style"]
        kit = p["sounds"]["drums"]
        kits.add(kit)
        assert kit[4:] in session.kit_choices(p["style"], songcraft.profile(p))
        assert write(palette="acoustic")["sounds"]["drums"] == base
        assert write(density="original")["sounds"]["drums"] == base
        if kit != base:
            fixed = write(sounds={"drums":base})
            assert fixed["sounds"]["drums"] == base
            assert E.arrange(p) == E.arrange(fixed)
            assert "drums" in E.performance_changes(p,fixed)
    assert len(kits) >= 2
    assert write(reference={"kit":True, "bpm":103})["sounds"]["drums"] == "kit:ref"


def test_auto_producer_respects_explicit_kit_and_preserves_ranking_on_recall():
    opts = dict(idea="hard trap", seed=1874, length="loop8", sounds={"drums":"kit:dryroom"})
    saved = deepcopy(opts)
    picks = producer.shortlist(**opts)
    assert [p["sounds"]["drums"] for p in picks] == ["kit:dryroom"]*3
    assert producer.shortlist(**opts) == picks and opts == saved
    del opts["sounds"]
    assert len({p["sounds"]["drums"] for p in producer.shortlist(**opts)}) >= 2


@pytest.mark.parametrize("idea,kit,room", [("Drake type beat", "rnb", "clubKick"),
                                          ("hazy trap with an 808", "melodic_trap", "deepKick")])
def test_automatic_sub_kits_keep_their_inside_mic_on_edits_and_in_the_sequencer(idea, kit, room):
    def write(seed, **kw):
        return E.make_plan(idea, seed=seed, flow="auto", length="loop8", **kw)
    p = next(q for i in range(20) if (q := write(i))["sounds"]["drums"] == "kit:"+kit)
    assert E._drum_options(p)["inside_kick"]
    assert not E._drum_options(write(p["seed"], sounds={"drums":"kit:"+kit}))["inside_kick"]
    assert not E._drum_options(dict(p, palette="acoustic"))["inside_kick"]
    assert session.kit_file(kit, "kick", 114, {}) == room+"/2.flac"
    assert session.kit_file(kit, "kick", 114, {}, inside_kick=True) == "cleanKick/2.flac"
    saved = E.deserialize_plan(E.serializable_plan(p))
    assert E._drum_options(E.reroll(saved, "bass"))["inside_kick"]
    old = deepcopy(p)
    del old["design"]["inside_kick"]
    assert E.performance_changes(old, p) == {"drums"}
    sr = 12000
    dry = E.render_raw(old, sr, parts=["drums"])[0]["drums"]
    wet = E.render_raw(saved, sr, parts=["drums"])[0]["drums"]
    assert not np.array_equal(dry["kick"], wet["kick"])
    for voice in dry.keys()-{"kick"}:
        np.testing.assert_array_equal(dry[voice], wet[voice])
    view = E.pattern_for_editing(saved)
    # A cell plays in isolation. Compare a hit after the preceding kick's
    # 260 ms release has finished, well into the second half of the grid.
    kicks = [t for t, v, _ in view["drum_events"] if v == "kick"]
    start = next(t for a, t in zip(kicks, kicks[1:]) if t >= 64 and (t-a-.45)*15/p["bpm"] > .26)
    clip = E.audition_step(saved, view["drum_grid_bars"], int(start//16), "kick", int(start%16),
                           sr, performed=view["drum_events"])
    offset = int(drums.apply_swing(start, drums.swing_for(saved))*(15/p["bpm"])*sr)
    np.testing.assert_allclose(clip[:sr//12], .65*wet["kick"][offset:offset+sr//12], atol=1.e-6)


@pytest.mark.parametrize("sr", (8000, 24000, 44100))
def test_palms_spread_the_backbeat_but_keep_the_drum_and_ghost_note_in_the_middle(sr):
    events = [(0., "snare", 51), (4., "snare", 112), (8., "clap", 114),
              (12., "kick", 113), (14., "hat", 72)]
    def play():
        return sounds.render_drums("wideclap", events, .125, 2., sr)
    with patch.object(drums,"synth_hit",side_effect=AssertionError):
        a, b = play(), play()
    for k,x in a.items():
        assert np.isfinite(x).all()
        np.testing.assert_array_equal(b[k], x)
        if k in ("kick", "hat"):
            np.testing.assert_array_equal(x[:,0],x[:,1])
    np.testing.assert_array_equal(a["snare"][:sr//2,0], a["snare"][:sr//2,1])
    for k, offset in (("snare",sr//2), ("clap",sr)):
        x = a[k][offset:offset+sr//4]
        early = x[:round(.006*sr)]
        np.testing.assert_array_equal(early[:,0],early[:,1])
        assert np.max(abs(x[:,0]-x[:,1])) > .03
        assert np.mean(x.mean(axis=1)**2) > .9*np.mean(x*x)
        tail = x[round(.13*sr):]
        np.testing.assert_array_equal(tail[:,0],tail[:,1])


@pytest.mark.parametrize("kit,idea", CASES.items())
def test_pad_plays_the_written_roll_and_the_selected_sample_layers(kit, idea):
    p = E.make_plan(idea,sounds={"drums":"kit:"+kit},seed=489,flow="auto",bpm=120,
                    length="loop",swing=.25)
    grid = drums.events_to_grid_bars([(0,"snare",110),(16,"snare",62)])
    assert E.audition_step(p,grid,1,"snare",7,12000) is None
    grid[1]["snare"][7].update(on=True, div=3, vel=110)
    original = deepcopy(grid)
    sr = 12000
    with patch.object(drums, "synth_hit", side_effect=AssertionError):
        x = E.audition_step(p,grid,1,"snare",7,sr)
        raw = E.render_raw(E.apply_drum_grid_bars(p,grid),sr,parts=["drums"])[0]["drums"]["snare"]
    assert original == grid
    start = int((16+7+.25)*.125*sr)
    target = raw[start:start+len(x)]
    assert x.shape == target.shape and x.dtype == np.float32
    assert .05 < abs(x).max() < .851 and not x[-1].any()
    np.testing.assert_allclose(x[:-250],target[:-250]*.65,atol=1.e-6)


def test_pad_uses_the_users_reference_and_maintains_velocity():
    p = E.make_plan("hard trap",reference={"kit":True},seed=1,length="loop")
    grid = drums.events_to_grid_bars([(0,"kick",63), (4,"kick",126)])
    samples = {"kick": np.linspace(0.,.45,400,dtype="f")}
    for step,velocity in ((0,63),(4,126)):
        out = E.audition_step(p,grid,0,"kick",step,24000,samples=samples)
        np.testing.assert_allclose(out[:400,0],samples["kick"]*(velocity/127.)**1.15*.65,atol=1.e-6)
        assert not out[400:].any()


@pytest.mark.parametrize("rate", (12000, 44100, 48000))
def test_pad_retains_absolute_rounding_and_closes_the_open_hat_on_the_next_step(rate):
    p = E.make_plan("hazy melodic trap", seed=172, bpm=137.25, length="loop", swing=.33,
                    sounds={"drums": "kit:wideclap"})
    grid = drums.events_to_grid_bars([(0., "snare", 107), (23., "openhat", 93), (24., "hat", 103)])
    grid[2]["snare"][7].update(on=True, vel=110, div=4)
    ev = drums.apply_grid_bars_to_events(grid, p["style"])[0]
    swing, step = drums.swing_for(p), 15./p["bpm"]
    full = sounds.render_drums("wideclap", ev, step, 64*step, rate, swing, **E._drum_options(p))
    for bar, key in ((1, "openhat"), (2, "snare")):
        y = E.audition_step(p, grid, bar, key, 7, rate)
        onset = int(drums.apply_swing(16*bar+7, swing)*step*rate)
        cut = round(.02*rate)
        np.testing.assert_array_equal(y[:-cut], full[key][onset:onset+len(y)-cut]*.65)
        if key == "openhat":
            end = int(24*step*rate)-onset+round(.005*rate)
            assert abs(y[:end]).max() > .015 and not np.any(y[end:])


def test_hook_preview_uses_the_drummers_actual_microphone_after_the_verse():
    p = E.make_plan("full late night rap instrumental",seed=718,bpm=139.2,flow="float",
                    length="auto_song", sounds={"drums": "kit:dryroom"},
                    custom_sections=[["Verse", 5, .76, E.PARTS], ["Hook", 8, 1., E.PARTS]])
    pattern = E.pattern_for_editing(p)
    prefix = pattern["_drum_prefix"]
    assert prefix[0] == 80 and prefix[1]
    assert "_drum_prefix" not in E.serializable_plan(pattern)
    grid = pattern["drum_grid_bars"]
    for row in grid:
        for cell in row["snare"]:
            cell["on"] = False
    grid[3]["snare"][5] = dict(on=True, vel=114, div=3)
    edited = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    sr = 12000
    y = E.audition_step(p, grid, 3, "snare", 5, sr, performed=pattern["drum_events"], prefix=prefix)
    raw = E.render_raw(edited, sr, parts=["drums"])[0]["drums"]["snare"]
    start = int(drums.apply_swing(80+3*16+5, drums.swing_for(p))*(15./p["bpm"])*sr)
    np.testing.assert_array_equal(y[:-200], raw[start:start+len(y)-200]*.65)


def test_reference_sub_changes_with_the_kit_and_replays_on_the_absolute_clock():
    p = E.make_plan("trap", seed=152, bpm=141.25, reference={"kit":True},
                    length="loop8", sounds={"bass":"synth:808"})
    q = dict(p, sounds=dict(p["sounds"], drums="kit:trap"))
    assert {"drums", "bass"} <= E.performance_changes(p,q)
    assert {"drums", "bass"} <= E.performance_changes(q,p)
    sr = 24000
    samples = {"808": np.sin(2*np.pi*55*np.arange(sr*2)/sr).astype("f"), "808_midi":33}
    area = compare.passages(p)["Loop B"]
    def bass(window=None):
        return E.render_raw(p,sr,parts=["bass"],samples=samples,region=window)[0]["bass"]
    start = round(64*(15./p["bpm"])*sr)
    excerpt = bass(area)[:start]
    assert np.std(excerpt) > .01
    np.testing.assert_array_equal(bass()[start:2*start], excerpt)
