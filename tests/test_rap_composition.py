"""Listen for a returning phrase, an answer, and real holes in the backing."""
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import arrangement, phrases, rap, session, theory


LANES = {"bay": "westcoast", "bars": "trap", "orbit": "melodic_trap", "soul": "boombap"}


@pytest.mark.parametrize("lane", LANES)
def test_motif_and_reply_follow_actual_voicing(lane):
    style = LANES[lane]
    rng = theory.new_rng(45)
    chords = theory.chord_track(2, "minor", [0, 5, 0, 4], 8, rng, style=style,
                                qualities=["sus2", "9th", "sus2", "power"])
    harmony = phrases.harmony(chords, 8)
    original = phrases.write(2, "minor", chords, 8, rng, style, .5, "dark", True)
    openings = set()
    for seed in range(32):
        spec = dict(lane=lane, version=1, seed=seed)
        trio = rap.band(spec)
        assert set(trio) == {"melody", "chords", "counter"}
        assert len(set(trio.values())) == 3
        assert all(v in {"live:" + name for name in session.INSTRUMENTS} for v in trio.values())
        line = rap.hook(spec, original, chords, 8)
        assert rap.hook(spec, original, chords, 8) == line
        for t, d, m, v in line:
            assert m % 12 in theory.scale_notes(2, "minor")
            if t % 4 == 0 or d > 1:
                assert m % 12 in harmony[t // 16]
            assert 0 < v <= 127 and 0 < d <= 16 - t % 16
            if t // 16 % 2:
                assert t % 16 + d <= 12
        assert all(a[0] + a[1] <= b[0] for a, b in pairwise(line))
        opening = tuple(t for t, *_ in line if t < 16)
        assert tuple(t - 32 for t, *_ in line if 32 <= t < 48) == opening
        assert tuple(t - 64 for t, *_ in line if 64 <= t < 80) == opening
        openings.add(opening)
        if lane == "bars":
            assert line[0][2] == line[1][2] != line[2][2]
        if lane == "soul":
            assert line[1][3] < line[2][3] and line[1][1] < 1
    assert len(openings) >= 8


@pytest.mark.parametrize("lane", LANES)
def test_verse_subtraction_and_return(lane):
    plan = dict(rap=dict(lane=lane, seed=81, version=1), sounds={"chords": "live:piano"},
                humanize=.23, bpm=96, root=0, scale="minor")
    keys = [48, 60, 63, 67, 70]

    def comp(role, i, visit=0, cut=16):
        bar = arrangement.Bar(role, visit, i, 8, False, False, .75, cut)
        return rap.accompany(plan, bar, 0, keys)

    def section(role, visit=0):
        return [(16 * i + t, d, k) for i in range(8) for t, d, k, v in comp(role, i, visit)]

    verse = section("Verse")
    hook = section("Hook")
    assert len(verse) < len(hook)
    assert verse != section("Verse", 1)
    assert {k for _, _, k in hook} == set(keys[1:])
    assert all(t + d <= 10 for t, d, *_ in comp("Hook", 0, cut=10))
    if lane == "orbit":
        assert max(d for t, d, k in hook) > 12
        assert {t for t, *_ in comp("Verse", 0, 1)} == {0, 6, 10}
    if lane == "soul":
        assert max(d for t, d, k in hook) < 3
    if lane in ("bars", "soul"):
        assert comp("Verse", 7) == []
