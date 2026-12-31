"""Phrased sixteenths, kick independence and close-mic calibration."""
import numpy as np
import pytest

from sib_studio.core.beatgen import (arrangement, drums, engine as E, hi_hats, mixing, production_mix,
                                     session)


def track(style="trap", kit="wideclap", idea="double time hats", flow="late"):
    return E.make_plan(idea, style=style, length="auto_song", seed=730002544, bpm=157, root=9,
                       scale="minor", beat_vocals=False, flow=flow, sounds={"drums": "kit:"+kit})


def old(plan):
    return dict(plan, design={k: v for k, v in plan["design"].items() if k != "stick_motion"})


def test_closed_hat_trim_is_specific_to_the_melodic_kit_and_new_automatic_parts():
    p = E.make_plan(style="melodic_trap", seed=572881454, length="auto_song", density="balanced",
                    focused=True, beat_vocals=False, sounds={"drums": "kit:melodic_trap"})
    assert p["design"]["phrase_dynamics"] == 1
    x = np.random.default_rng(8).normal(0., .012, (12000, 2)).astype(np.float32)
    def compare(q, voice):
        prior = dict(q, design={k: v for k, v in q["design"].items() if k != "phrase_dynamics"})
        return [mixing.drums_bus({voice: x.copy()}, 24000, doc, []) for doc in (q, prior)]
    a, b = compare(p, "hat")
    assert .76 < np.linalg.norm(a)/np.linalg.norm(b) < .94
    for other in ("openhat", "clap", "kick"):
        np.testing.assert_array_equal(*compare(p, other))
    np.testing.assert_array_equal(*compare(dict(p, edited_parts=["drums"]), "hat"))
    other = dict(p, sounds=dict(p["sounds"], drums="kit:trap"))
    np.testing.assert_array_equal(*compare(other, "hat"))


def test_double_time_phrases_keep_their_clock_and_hand_edits():
    p = track()
    before, after = [E.arrange(q)[0] for q in (old(p), p)]
    assert E.score_changes(before, after) == {"drums"}
    assert [h[:2] for h in before["drums"]] == [h[:2] for h in after["drums"]]
    different = [(x, y) for x, y in zip(before["drums"], after["drums"]) if x != y]
    assert len(different) > 30
    assert all(x[1] == "hat" and round(x[0]) % 4 for x, _ in different)
    assert any(x[2] < y[2] for x, y in different)
    assert any(x[2] > y[2] for x, y in different)
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == after
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[0]["hat"][3].update(on=True, vel=100, div=3)
    edited = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    assert E.arrange(edited) == E.arrange(old(edited))
    for mode in ("off", "written", "eighths", "straight", "fast", "triplets"):
        v = hi_hats.change(p, mode)
        assert E.arrange(v) == E.arrange(old(v))


def test_the_stick_rises_into_the_foot_and_relaxes_after_the_snare():
    p = track()
    hats = [(j, "hat", 52) for j in range(16)]
    hits = [(6, "kick", 102), (8.04, "snare", 97)]
    def pattern(i):
        bar = arrangement.Bar("Hook", 0, i, 8, False, False, 1., 16)
        return hi_hats._sixteenth_dynamics(p, bar, hats, hits)
    a, b = pattern(0), pattern(1)
    assert a != b and a == pattern(2)
    assert a[5][2] > a[9][2] and a[5][2] > 52 > a[9][2]
    assert a[::4] == b[::4] == hats[::4]
    assert pattern(4) != a


@pytest.mark.parametrize("sr", [16000, 24000, 44100])
def test_snare_wire_brightness_never_retunes_the_kick(sr):
    # Snare first is common on an excerpt that starts at a pickup.
    p = track("melodic_trap", "dryroom", "melodic trap", "float")
    assert production_mix.kit_presence(p) == "dry"
    time = np.arange(sr//2)/sr
    kick = (.26*np.sin(2*np.pi*76*time)*np.exp(-19*time)).astype("f")
    snare = np.roll(kick, sr//4)
    d = {"snare": snare, "kick": kick}
    hits = [(0, "kick", 112), (2, "snare", 90)]
    first = mixing.drums_bus(d, sr, p, hits)
    second = mixing.drums_bus(dict(reversed(list(d.items()))), sr, p, hits)
    np.testing.assert_allclose(first, second, atol=2.e-6)


def test_only_untreated_cymbals_get_an_additional_mic_on_west_coast():
    p = track("westcoast", "dryroom", "west coast rap", "swing")
    assert not p.get("treatment")
    hits = [(0, "kick", 105), (4, "hat", 72), (8, "clap", 100), (14, "openhat", 62)]
    assert production_mix.kit_attacks(old(p), hits, 24000) == {}
    assert set(production_mix.kit_attacks(p, hits, 24000)) == {"hat", "openhat"}
    fresh = E.arrange(p)[0]
    assert not E.performance_changes(p, old(p)) and fresh == E.arrange(old(p))[0]
    cache = {part: object() for part in E.PARTS}
    reused = E.reusable_units(old(p), p, fresh, fresh, (), cache)
    assert reused == {k: v for k, v in cache.items() if k != "drums"}
    for other in (dict(p, palette="acoustic"), dict(p, reference={"bpm": 105}),
                  dict(p, sounds=dict(p["sounds"], drums="kit:ref")), production_mix.change(p, False)):
        assert not production_mix.balance_hats(other)


@pytest.mark.parametrize("sr", [24000, 44100])
def test_loud_short_peaks_and_buried_closed_hats(sr):
    hits = [(i*4, "hat", 76) for i in range(4)]
    def meter(p):
        step = 15/p["bpm"]
        raw = E.S.render_drums("dryroom", hits, step, 2., sr, drums.swing_for(p), **E._drum_options(p))
        bus = mixing.drums_bus(raw, sr, p, hits)
        return float(np.abs(bus).max())
    tight = track(kit="dryroom")
    bay = track("westcoast", "dryroom", "west coast rap", "swing")
    assert session.installed()
    assert meter(tight) < .9*meter(old(tight))
    assert meter(bay) > 1.6*meter(old(bay))
