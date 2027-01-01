"""The written hook, its performance and the old saved take stay in agreement."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import (
    drums, engine, phrases, registers, session_phrasing, song_lead, theory, workstation,
)


def material():
    plan = dict(seed=34, style="trap", length="auto_song", density="balanced", bpm=138, swing=.35,
                design=dict(period=1, song_pocket=1, session_phrasing=1, swing_division=8))
    line = [(16*bar+t, 2., m, 84) for bar in range(8)
            for t, m in ((0, 64), (6, 67), (10, 64))]
    keys = {k: k for k in range(57, 81) if k % 12 in (0, 2, 4, 5, 7, 9, 11)}
    return plan, line, keys, [{0, 4, 7}]*8


def write(*args):
    return session_phrasing.phrase(*args, lean=False, short=False, sustained=False)


def test_source_has_a_repeatable_cell_and_a_shorter_answer():
    plan, line, keys, chords = material()
    before = deepcopy((plan, line, keys, chords))
    shapes = set()
    for seed in range(24):
        p = dict(plan, seed=seed)
        result = write(p, line, keys, chords)
        assert result == write(p, line, keys, chords)
        assert len(result) <= len(line)
        assert [n for n in result if n[0] >= 64] == [n for n in line if n[0] >= 64]
        a, b = [[(t%32, m) for t, _, m, _ in result if t//32 == i] for i in (0, 1)]
        assert a[:1] == b[:1] and a != b
        assert [t for t, _ in a if t < 16] == [t for t, _ in b if t < 16]
        assert 3 <= abs(a[1][1]-a[0][1]) <= 7
        shapes.add(tuple(t for t, _ in a))
        sw = drums.swing_for(p)
        for (t, d, *_), (u, *_) in pairwise(result):
            if t < 64:
                assert 0 < d <= 16-t%16
                assert drums.apply_swing(t, sw)+d <= drums.apply_swing(u, sw)+.001
    assert len(shapes) >= 6
    assert (plan, line, keys, chords) == before


def test_old_takes_written_charts_and_special_players_are_left_alone():
    plan, line, keys, chords = material()
    for change in (dict(design={}), dict(design=dict(plan["design"], session_phrasing=0)),
                   dict(length="loop"), dict(style="country"), dict(density="full"),
                   dict(rap={"color": "anthem"}), dict(direction="switch"),
                   dict(edited_parts=["bass"]), dict(edited_parts=["melody"]),
                   dict(reference={"id": 2}), dict(vocal_hook={"mode": "chop"}),
                   dict(sketch={"follow": True}), dict(instrument_clip={"bars": 8}),
                   dict(vocal_fit={"enabled": True}), dict(custom_sections=[["Hook", 4]]),
                   dict(fixed_harmony=True), dict(songbook={"id": "theme"})):
        assert write(dict(plan, **change), line, keys, chords) == line


@pytest.mark.parametrize("style,seed", [("trap", 17), ("melodic_trap", 3302), ("boombap", 223)])
def test_phrase_is_saved_before_arranging_and_passes_by_step(style, seed):
    p, = workstation.compose(False, style=style, seed=seed, length="auto_song", root=1,
                             scale="minor", mood="dark", bpm=92 if style == "boombap" else 138)
    assert p["design"]["session_phrasing"] == 1
    old = dict(p, design={k: v for k, v in p["design"].items() if k != "session_phrasing"})
    line = p["melody"]
    assert line == song_lead.write(p)
    previous = song_lead.write(old)
    assert [n[:3] for n in line] != [n[:3] for n in previous]
    assert len(line) <= len(previous)
    lo, hi = registers.lead_bounds(p["sounds"]["melody"])
    scale = theory.scale_notes(p["root"], p["scale"])
    harmony = phrases.harmony(p["chords"], p["loop_bars"])
    for j, (t, d, m, v) in enumerate(line):
        assert 0 < d <= 16-t%16 and 0 < v <= 127 and lo <= m <= hi and m%12 in scale
        if m%12 not in harmony[t//16]:
            u, _, n, _ = line[j+1]
            assert t%4 and d < 3.5 and 0 < u-t <= 4
            assert abs(n-m) in (1, 2) and n%12 in harmony[u//16]
    saved = engine.deserialize_plan(engine.serializable_plan(p))
    assert engine.arrange(p) == engine.arrange(saved)
