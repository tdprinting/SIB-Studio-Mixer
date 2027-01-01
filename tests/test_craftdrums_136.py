"""Rhythm exchanges for new Director performances. All grids here are synthetic."""
from copy import deepcopy
import random

import pytest

from sib_studio.core.beatgen import arrangement, director_pocket as pocket, director_rhythm, drums
from sib_studio.core.beatgen import director_score as score


def _setup(style="trap", role="Hook", swing=0.):
    half = style == "trap"
    g = {key: [0.]*16 for key in ("kick", "snare", "clap", "hat")}
    for s, v in ((0, .44), (2, .33), (6, .82), (12, .28), (14, .37)):
        g["kick"][s] = v
    for s in ((8,) if half else (4, 12)):
        g["clap"][s] = .73
    d = dict(version=1, pocket=2, mode="pulse", groove=g, half=half)
    p = dict(seed=15, bpm=104, length="auto_song", density="balanced", style=style, swing=swing, idea="",
             director=d, design=dict(backbeat="written"), rhythm=dict(seed=15, fills="auto", bass="auto",
             sub=half, groove_version=2), sounds=dict(drums="kit:trap", bass="synth:808"))
    chart = [(arrangement.Bar(role, 0, i, 8, False, False, .9, 16, absolute=i), (0, 4, 7),
              {"drums", "bass", "chords"}) for i in range(8)]
    rows = [[2, 2, 2, 2, 0, 16] for b in chart]
    out = {k: [] for k in score.LANES}
    for i in range(len(chart)):
        out["drums"].extend((i*16+t, k, v) for t, k, v in (
            (0, "kick", 108), (2, "hat", 80), (8, "snare", 105), (10, "hat", 64), (13, "kick", 87)))
        out["bass"].append((i*16, 12., 36, 98, None))
    return p, out, chart, rows


def _lane(out, family):
    return [n for n in out["drums"] if n[1] in family]


def test_drummer_can_play_under_the_bass_and_answer_it():
    p, out, chart, rows = _setup()
    before = deepcopy(out)
    director_rhythm.arrange(p, out, chart, rows)
    foot = [t for t, _, _ in _lane(out, ("kick",))]
    assert foot[:3] == [0, 2, 6]
    assert 7.5 < out["bass"][0][1] < 8
    assert any(t not in foot for t, *_ in out["bass"])
    assert all(m == 36 for _, _, m, *_ in out["bass"])
    assert [t for t in foot if t >= 112] == [112, 125]
    assert out["bass"][-1] == before["bass"][-1]
    assert _lane(out, director_rhythm._HAND) == _lane(before, director_rhythm._HAND)


def test_pickup_can_follow_the_chord_attack():
    p, out, chart, rows = _setup(style="boombap", swing=.26)
    k = p["director"]["groove"]["kick"]
    k[6], k[7], k[8] = 0., .8, .64
    out["bass"][1] = (18, 8., 35, 90, None)
    director_rhythm.arrange(p, out, chart, rows)
    assert [t for t, _, _ in _lane(out, ("kick",)) if 16 <= t < 32] == [18, 24]
    assert (16, 35) in [(t, m) for t, _, m, *_ in out["bass"]]
    for left, right in zip(out["bass"], out["bass"][1:]):
        assert drums.apply_swing(left[0], drums.swing_for(p))+left[1] <= right[0]


def test_two_neighboring_peak_pairs_alternate_without_machine_gun_hits():
    p, out, chart, rows = _setup(role="Verse")
    k = [0.]*16
    for s in (0, 4, 5, 10, 11, 12):
        k[s] = .6 if s == 0 else .35
    p["director"]["groove"]["kick"] = k
    director_rhythm.arrange(p, out, chart, rows)
    foot = [t for t, _, _ in _lane(out, ("kick",))]
    assert 5 in foot and 16+4 in foot
    assert all(b-a >= 2 for a, b in zip(foot, foot[1:]))


def test_manual_parts_masks_and_slides_keep_priority():
    p, out, chart, rows = _setup()
    before = deepcopy(out)
    p["design"].update(backbeat="snap", hat_style="quarter")
    p["rhythm"]["bass"] = "lock"
    director_rhythm.arrange(p, out, chart, rows)
    assert out == before
    p["rhythm"]["bass"] = "auto"
    p["edited_parts"] = ["bass"]
    director_rhythm.arrange(p, out, chart, rows)
    assert out["bass"] == before["bass"]
    assert _lane(out, director_rhythm._TOP) == _lane(before, director_rhythm._TOP)
    p.pop("edited_parts")
    out = deepcopy(before)
    out["bass"][0] = (0, 7., 36, 102, 42)
    director_rhythm.arrange(p, out, chart, rows)
    assert out["bass"][0] == (0, 7., 36, 102, 42)
    p["design"]["player_edits"] = {"Hook/0": [["drums"], []]}
    out = deepcopy(before)
    director_rhythm.arrange(p, out, chart, rows)
    assert out == before


def test_sparse_hat_phrase_has_distinct_pressure_and_leaves_silence():
    p, out, chart, rows = _setup(role="Verse")
    rows[5][0] = score.NO_HATS
    rows[6][0] = score.REST
    score.kit(p, out, chart, rows)
    hats = _lane(out, director_rhythm._TOP)
    assert len({v for t, key, v in hats if t < 64}) >= 3
    assert not [t for t, key, v in hats if 5*16 <= t < 7*16]
    assert not [t for t, key, v in out["drums"] if 6*16 <= t < 7*16]
    assert all(b[0]-a[0] > .3 for a, b in zip(hats, hats[1:]))


def test_short_lead_in_does_not_force_a_hole_under_a_held_sub():
    k = [0.]*16
    k[0], k[2], k[12] = .23, .43, .37
    assert pocket.response(k, (8,)) is None
    assert pocket.response([0.]*16, (8,)) is None


@pytest.mark.parametrize("marker,manual,span", [(True, False, .72), (False, False, 1.), (True, True, 1.)])
def test_pickup_release_respects_swung_bridge_stop(marker, manual, span):
    p, out, chart, rows = _setup(style="boombap", role="Bridge", swing=.28)
    if not marker:
        p["director"].pop("pocket")
    if manual:
        p["edited_parts"] = ["bass"]
    rows[0][-1] = 12
    out["bass"] = [(11, 1., 41, 87, 38)]
    score.players(p, out, chart, rows)
    assert out["bass"][0][1] == pytest.approx(span)
    assert out["bass"][0][-1] == (None if marker and not manual else 38)


def test_random_responses_keep_the_downbeat_and_never_cross_or_stack():
    rng = random.Random(117)
    p, out, chart, rows = _setup()
    exercised = set()
    for j in range(700):
        k = [rng.random()*.1 for s in range(16)]
        k[0] = .52
        back = (8,) if j%2 else (4, 12)
        if j%3:
            k[rng.choice([5, 6, 7])] = .87
            k[2], k[8] = .31, .59
        else:
            for s in (4, 5, 10, 11):
                k[s] = .28
        pattern = pocket.response(k, back)
        if not pattern:
            continue
        exercised.add(pattern[0])
        p["swing"] = rng.uniform(0., .45)
        sw = drums.swing_for(p)
        b = chart[j%3][0]
        feet = pocket.feet(k, back, j)[b.i%2]
        stop = 14+j%3
        feet = pocket.answer([s for s in feet if s < stop], k, pattern, back, b, stop)
        assert feet == sorted(set(feet)) and feet and feet[-1] < stop and not set(feet).intersection(back)
        assert all(y-x >= 2 for x, y in zip(feet, feet[1:]))
        source = [(0, 7., 34, 97, None), (9, 4., 34 if j%5 else 37, 83, None)]
        line = pocket.lower(source, feet if not feet[0] else [0, *feet], b, stop, sw, bool(j%2))
        result = pocket.release(line, feet, pattern, b, stop, sw, bool(j%2))
        assert result[0][0] == 0 and {n[2] for n in result} == {n[2] for n in source}
        for i, (t, span, pitch, v, slide) in enumerate(result):
            end = result[i+1][0] if i+1 < len(result) else stop
            assert 0 < span and t+span <= end
            assert drums.apply_swing(t, sw)+span <= drums.apply_swing(end, sw)
    assert exercised == {"cross", "pairs", "push"}
