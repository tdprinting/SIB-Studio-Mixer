"""Original synthetic fixtures for the optional second Director pocket."""
from copy import deepcopy
import random

import pytest

from sib_studio.core.beatgen import arrangement, director_pocket as pocket
from sib_studio.core.beatgen import director_rhythm as rhythm, director_score as score, drums


def _fixture():
    g = {name: [0.0]*16 for name in ("kick", "snare", "clap", "hat")}
    for t in (0, 3, 6, 10):
        g["kick"][t] = .82
    for t in (2, 10, 11):
        g["hat"][t] = .52
    g["clap"][4] = g["clap"][12] = .92
    p = dict(director=dict(version=1, mode="auto", pocket=2, groove=g, half=False),
             density="balanced", seed=41, style="trap", swing=.16, idea="",
             sounds={"drums": "kit:trap", "bass": "synth:808"},
             rhythm=dict(groove_version=2, fills="auto", bass="auto", sub=True, seed=41),
             design=dict(backbeat="written", hat_style="auto", hat_timing="auto"))
    chart = [(arrangement.Bar("Hook", 0, i, 8, False, False, 1., 16), (), {"drums", "bass", "chords"})
             for i in range(8)]
    rows = [[3, 3, 2, 2, 2, 16] for _ in chart]
    out = dict(drums=[], bass=[], chords=[], melody=[], counter=[])
    for i in range(8):
        out["drums"].extend((16*i+t, k, v) for t, k, v in
                            [(0, "kick", 109), (2, "hat", 72), (5, "kick", 97), (8, "snare", 109),
                             (10, "hat", 74), (12, "hat", 65), (14.5, "clap", 59)])
        out["bass"].append((16*i, 8., 34+i%3, 106, None))
    return p, out, chart, rows


def _lane(out, names):
    return [n for n in out["drums"] if n[1] in names]


def test_old_director_meter_unchanged_and_new_beat_corrects_conflict():
    p, out, chart, rows = _fixture()
    old = deepcopy(out)
    legacy = deepcopy(p)
    legacy["director"].pop("pocket")
    rhythm.arrange(legacy, old, chart, rows)
    assert [t for t, _, _ in _lane(old, {"snare"})] == list(range(8, 128, 16))
    rhythm.arrange(p, out, chart, rows)
    assert [t for t, _, _ in _lane(out, {"snare"})] == list(range(4, 128, 8))
    assert [t for t, _, _ in _lane(out, {"clap"})] == [14.5+16*i for i in range(8)]
    assert _lane(out, {"hat"}) != _lane(old, {"hat"})
    assert [t for t, _, _ in _lane(out, {"kick"}) if t < 16] == [0, 3, 6, 10]
    assert all(0 <= t < 128 and 1 <= v <= 127 for t, k, v in out["drums"])
    assert rhythm.color(p) == rhythm.color(legacy)


def test_late_pickup_changes_the_bar_but_not_the_meter():
    k = [0.]*16
    k[0], k[6], k[14] = .3, .22, .6
    a, b = pocket.feet(k, (8,), 134)
    assert 14 in a and b[0] > 0
    k[14] = 0.
    a, b = pocket.feet(k, (8,), 134)
    assert max(a+b) < 8


def test_unguided_feels_repeat_without_reusing_one_downbeat_pattern():
    p, out, chart, rows = _fixture()
    p["director"].pop("groove")
    p["director"].pop("half")
    old = deepcopy(out)
    first, second = set(), set()
    for seed in range(64):
        p["rhythm"]["seed"] = seed
        a, b = deepcopy(out), deepcopy(out)
        rhythm.arrange(p, a, chart, rows)
        rhythm.arrange(p, b, chart, rows)
        assert a == b and a != old
        first.add(tuple(t for t, _, _ in _lane(a, {"kick"}) if t < 32))
        second.add(tuple(t for t, _, _ in _lane(a, rhythm._TOP) if t < 32))
    assert len(first) >= 7 and len(second) >= 7
    assert min(map(len, first)) <= 4 and max(map(len, first)) >= 7


@pytest.mark.parametrize("changes", [
    {"edited_parts": ["drums"]}, {"density": "original"}, {"density": "open"},
    {"sounds": {"drums": "kit:ref"}}, {"style": "country"}, {"custom_sections": [["Hook", 8]]},
    {"reference": {"kit": ["hat"]}}, {"instrument_clip": {"enabled": True}},
    {"design": {"player_edits": {"Hook/0": [["drums"], []]}}},
    {"design": {"swing_division": 8}}, {"rhythm": {"fills": "off"}}
])
def test_protected_paths(changes):
    p, out, chart, rows = _fixture()
    p.update(changes)
    before = deepcopy(out)
    rhythm.arrange(p, out, chart, rows)
    assert out == before


def test_manual_parts_and_glides_survive_automatic_drumming():
    p, out, chart, rows = _fixture()
    p["design"].update(hat_style="eighths", backbeat="snap")
    out["bass"][0] = (0, 9., 34, 99, 38)
    before = deepcopy(out)
    rhythm.arrange(p, out, chart, rows)
    assert _lane(out, rhythm._HAND+rhythm._TOP) == _lane(before, rhythm._HAND+rhythm._TOP)
    assert out["bass"][0] == before["bass"][0]
    bass_edited = deepcopy(before)
    p["edited_parts"] = ["bass"]
    rhythm.arrange(p, bass_edited, chart, rows)
    assert bass_edited["drums"] == out["drums"] and bass_edited["bass"] == before["bass"]
    p["rhythm"]["bass"] = "lock"
    locked = deepcopy(before)
    rhythm.arrange(p, locked, chart, rows)
    assert locked == before


def test_musical_bounds_for_sparse_dense_and_unusual_guides():
    p, _, chart, _ = _fixture()
    rand = random.Random(1273)
    for j in range(500):
        v = 0. if j == 0 else 1. if j == 1 else rand.random()
        k = [rand.random() if rand.random() < v else 0. for _ in range(16)]
        back = (4, 12) if j%2 else (8,)
        p["swing"] = rand.random()*.45
        swing = drums.swing_for(p)
        for i, hits in enumerate(pocket.feet(k, back, j)):
            assert hits and hits == sorted(set(hits)) and hits[-1] < 16
            assert all(b-a >= 2 for a,b in zip(hits,hits[1:])), (j,hits,k)
            assert not set(back).intersection(hits)
            line = [(0, 7., 36, 91, None), (8, 5., 39, 111, None)]
            low = pocket.lower(line, hits, chart[i][0], 16, swing, bool(j%3))
            assert low[0][2] == 36 and low[-1][2] == 39
            assert all(t+d <= 16 and d > 0 for t,d,*_ in low)
            for a,b in zip(low,low[1:]):
                assert drums.apply_swing(a[0],swing)+a[1] <= drums.apply_swing(b[0],swing)
