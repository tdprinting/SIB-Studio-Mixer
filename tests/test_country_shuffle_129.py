"""A long-short eighth-note pair on one clock from the kit through MIDI."""
from collections import Counter
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    compare, country, drums, engine as E, performance, producer, songcraft, variation,
)


def preset(**options):
    spec = next(p for p in E.BEAT_PRESETS if p["name"] == "Country · Closing time")
    return E.make_plan(spec["idea"], seed=4790, bpm=spec["bpm"], humanize=spec["humanize"]/100, **options)


@pytest.mark.parametrize("text", [
    "western swing", "Texas shuffle", "honky tonk", "honky-tonk country instrumental",
    "modern country shuffle", "country with swung eighths", "Nashville eighth-note swing",
])
def test_country_shuffle_direction_and_default_tempo(text):
    p = E.make_plan(text, seed=4790)
    assert p["style"] == "country" and country.enabled(p) == "shuffle"
    assert p["design"]["swing_division"] == 8 and p["swing"] == 1/3
    assert p["length"] == "auto_song" and 96 <= p["bpm"] <= 116
    assert "Country shuffle" in E.describe(p)
    assert p["sounds"]["bass"] == "live:upright" and not p["playing"]["train"]
    assert E.arrange(p) == E.arrange(E.deserialize_plan(E.serializable_plan(p)))


def test_shuffle_respects_meter_choices_other_bands_and_legacy_timing():
    for phrase, feel in [("train beat", "train"), ("country rock", "highway"),
                         ("ballad", "brushes"), ("back porch", "porch")]:
        p = E.make_plan("country shuffle "+phrase, seed=106, bpm=113)
        assert country.enabled(p) == feel and "swing_division" not in p["design"]
    for phrase in ("no swing", "straight eighths", "without swing"):
        p = E.make_plan("honky-tonk song, "+phrase, seed=112)
        assert country.enabled(p) != "shuffle" and p["swing"] == 0
        assert E.make_plan("country, "+phrase, seed=112, swing=.22)["swing"] == .22
    for kw in (dict(density="original"), dict(reference={"root":3, "style":"country"}),
               dict(sounds={"drums":"kit:ref"})):
        p = E.make_plan("country shuffle", seed=112, **kw)
        assert "swing_division" not in p["design"]
    p = preset(length="loop8", swing=.29)
    q = deepcopy(p)
    del q["design"]["swing_division"]
    assert drums.apply_swing(2, drums.swing_for(p)) == pytest.approx(2.58)
    assert drums.apply_swing(2, drums.swing_for(q)) == 2
    assert drums.apply_swing(1, drums.swing_for(q)) == pytest.approx(1.29)
    assert E.performance_changes(p, q) == set(E.PARTS)
    assert E.make_plan("western swing, 4-bar loop", seed=3)["length"] == "loop"


@pytest.mark.parametrize("amount", [0., .16, 1/3, .45])
def test_continuous_swing_keeps_the_downbeat_and_preserves_small_offsets(amount):
    sw = drums.swing_for(preset(length="loop", swing=amount))
    times = [drums.apply_swing(i/100, sw) for i in range(1601)]
    assert min(np.diff(times)) > .0049
    for i in range(0, 16, 4):
        for lag in (-.08, 0, .05):
            assert drums.apply_swing(i+lag, sw) == pytest.approx(i+lag)
            assert drums.apply_swing(i+2+lag, sw) == pytest.approx(i+2+lag+2*amount)
        if amount == 1/3:
            assert [drums.apply_swing(i+j, sw) for j in (0, 1, 2)] == pytest.approx(
                [i, i+4/3, i+8/3])


def test_steady_heel_chord_flicks_and_walks_reach_the_same_midi_ticks(monkeypatch, tmp_path):
    p = preset(length="loop8")
    assert [p["sounds"][k] for k in ("melody", "chords", "counter")] == [
        "live:solo", "live:steelgtr", "live:grand"]
    ev, bars = E.arrange(p)
    sw = drums.swing_for(p)
    swung = drums.swing_hits(ev["drums"], sw)
    feet = [t for t, k, _ in swung if k == "kick"]
    assert set(range(0, 128, 8)) <= set(feet)
    assert all(drums.apply_swing(t, sw) in feet for t, *_ in ev["bass"])
    assert any(t % 4 == 2 for t, *_ in ev["bass"])
    assert any(abs(t-6) < .25 and d <= 1 for t,d,m,v in ev["chords"])
    assert all((t,m) in ev["chords"].fingers for t,d,m,v in ev["chords"])
    tracks = {}
    original = E._track
    def capture(name, msgs, program, **kw):
        tracks[name] = sorted((t, msg[1]) for t, _, msg in msgs if msg[0] & 0xf0 == 0x90)
        return original(name, msgs, program, **kw)
    monkeypatch.setattr(E, "_track", capture)
    E.write_midi(p, tmp_path/"shuffle.mid")
    assert [t for t, key in tracks["drums"] if key == 36] == [int(t*120) for t in feet]
    assert [t for t, key in tracks["drums"] if key == 42 and 0 < t < 480] == [320]
    for part in ("bass", "melody", "chords", "counter"):
        notes, amount, _ = performance.perform(p, part, ev[part])
        assert tracks[part] == sorted((int(drums.apply_swing(t, amount)*120), m) for t,d,m,*_ in notes)
        assert all(0 < d and drums.apply_swing(t, amount)+d <= bars*16+.001 for t,d,*_ in notes)
        if part != "chords":
            assert all(drums.apply_swing(t, amount)+d <= drums.apply_swing(u, amount)+.001
                       for (t,d,*_), (u,*_) in pairwise(notes))


def test_grid_recall_variation_and_take_rerolls_keep_the_shared_pulse(monkeypatch):
    openings = set()
    for seed in range(4310,4342):
        p = E.make_plan("western swing instrumental", length="loop8", seed=seed, humanize=.96, swing=.45)
        events, _ = E.arrange(p)
        steps = [t for t, voice, _ in events["drums"] if voice == "kick" and t < 32]
        assert steps == variation.signature(p)["kick"]
        openings.add(tuple(steps))
        pat = E.pattern_for_editing(p)
        changed = E.apply_drum_grid_bars(p, pat["drum_grid_bars"])
        after, _ = E.arrange(changed)
        assert Counter(events["drums"]) == Counter(after["drums"])
        assert after["bass"] == events["bass"]
    assert len(openings) >= 4
    p = preset()
    before = deepcopy(p)
    monkeypatch.setattr("random.randrange", lambda *args: 9843)
    for part in E.PARTS:
        q = E.reroll(p, part)
        assert q["playing"] == p["playing"] and q["design"]["swing_division"] == 8
        assert q["swing"] == p["swing"] and q["sounds"] == p["sounds"]
    assert before == p
    for label in ("Hook", "Space", "Bounce"):
        assert producer._features(producer._take(p, label))[0] > -5
    assert songcraft.active(p, "verse_lead")


@pytest.mark.parametrize("seed", [4333, 4337])
def test_piano_answers_once_on_each_key_and_releases_under_the_fiddle(seed):
    p = E.make_plan("western swing instrumental", seed=seed, humanize=.41,
                    swing=0 if seed == 4337 else None, length="auto_song" if seed == 4337 else "loop8")
    assert p["sounds"]["chords"] == "live:grand"
    ev, _ = E.arrange(p)
    keys = [(t, m) for t, d, m, v in ev["chords"]]
    assert len(keys) == len(set(keys))
    def played(part):
        notes, sw, _ = performance.perform(p, part, ev[part])
        return [(drums.apply_swing(t, sw), d, m, v) for t, d, m, v, *_ in notes]
    piano = played("chords")
    assert min(d*15/p["bpm"] for t,d,m,v in piano) >= .045
    if seed == 4337:
        melody = played("melody")
        assert not any(abs(m-k) == 1 and min(a+d,b+w)-max(a,b) > 1.2
                       for a,d,m,v in melody if int(a//16) == 17 for b,w,k,u in piano)


def test_the_rendered_shuffle_matches_the_kit_in_the_arranged_verse():
    p = preset()
    region = compare.passages(p)["Verse"]
    rate = 12000
    part = ["drums"]
    audio, _ = E.render_raw(p, rate, parts=part)
    view, _ = E.render_raw(p, rate, parts=part, region=region)
    first = round(region[0]*15*rate/p["bpm"])
    # Old releases can cross the splice; compare the last two complete bars.
    a, b = round(32*15*rate/p["bpm"]), round(63*15*rate/p["bpm"])
    for key, y in view["drums"].items():
        np.testing.assert_array_equal(y[a:b], audio["drums"][key][first+a:first+b])


def test_long_swung_duet_pickup_leaves_the_root_clear_but_short_turns_stay():
    text = "Texas shuffle, pedal steel and a duet"
    p = E.make_plan(text, seed=4313, swing=.45, humanize=.41, length="auto_song", progression="country_classic")

    def replies(q, bar):
        sung = E.arrange(q)[0]["counter"]
        return [(t % 16, d, m, v) for t,d,m,v in sung if t//16 == bar and sung.roles[t,m] == "reply"]

    line = replies(p, 17)
    assert [m for _,_,m,_ in line] == [61,59,61]
    assert replies(E.deserialize_plan(E.serializable_plan(p)), 17) == line
    straight = replies(dict(p, swing=0), 17)
    assert [m for _,_,m,_ in straight] == [62,59,61]
    assert [(t,d,v) for t,d,_,v in straight] == [(t,d,v) for t,d,_,v in line]
    turn = E.make_plan(text, seed=4312, swing=.45, humanize=0, length="auto_song", progression="country_classic")
    assert [m for _,_,m,_ in replies(turn, 50)] == [67,69,71,69,67]


