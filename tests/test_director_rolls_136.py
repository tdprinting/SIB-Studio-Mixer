from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.beatgen import director_memory, director_rolls, director_score, reference_detail


def _high(hits):
    # A 120 BPM test with 16 analysis frames per step.
    high = np.zeros(16*16*16, np.float32)
    for i in range(16):
        for t in (0, 4, 8, 12):
            high[16*16*i+16*t] = 1.1
        if i in hits:
            for k in hits[i]:
                high[16*16*i+round(k*16)] = .82
    return high


def test_resolves_short_notes_that_would_land_in_one_grid_square():
    c = dict(n_bars=16, bpm=120, offset=0., swing=0.)
    p = {i: [6, 6.5, 7, 7.5] if not i%2 else [10, 10+2/3, 10+4/3] for i in range(16)}
    groups = reference_detail.measure(_high(p), 128, c)
    assert sorted(groups) == [[6, 2, 4, 2], [10, 2, 3, 2]]
    assert reference_detail.measure(_high({1: p[0]}), 128, c) is None
    assert reference_detail.measure(np.zeros(1200), 128, c) is None
    assert reference_detail.measure(_high(p), 128, dict(c, n_bars=7)) is None


def test_counted_groups_stay_out_of_cuts_and_fill_bars():
    bar = SimpleNamespace(role="Hook", i=0, last=False, visit=0)
    written = [(0, "kick", 108), (4, "hat", 74), (5, "openhat", 58), (8, "clap", 91)]
    group = [[4, 2, 4, 2]]
    def play(stop=16):
        return director_rolls.place(written, group, bar, (8,), stop, 90, .0, 344)
    row = play()
    assert [t for t, name, _ in row if name == "hat"] == [4, 4.5, 5, 5.5]
    assert not any(name == "openhat" for _, name, _ in row)
    assert (0, "kick", 108) in row and (8, "clap", 91) in row
    assert play() == row
    assert play(5) == written
    bar.i = 1
    assert play() == written
    bar.i = 0
    bar.last = True
    assert play() == written
    bar.last = False
    bar.role = "Verse"
    assert play() == written
    assert director_rolls.place([], group, bar, (8,), 16, 90, 0, 344) == []


@pytest.mark.parametrize("second", [1, 2, 4])
def test_two_fast_runs_share_the_same_breath(second):
    groups = [[10, 2, 8, 1], [2, 2, 8, second]]
    row = [(0, "kick", 96), (2, "hat", 65), (8, "clap", 88), (10, "hat", 63)]
    starts = []
    for j in range(8):
        bar = SimpleNamespace(role="Hook", i=j, last=j == 7, visit=0)
        after = director_rolls.place(row, groups, bar, (8,), 16, 97, 0., 81)
        if j % 2:
            assert row == after
        else:
            starts.append(after[-8][0])
            assert (0, "kick", 96) in after and (8, "clap", 88) in after
    assert sorted(starts) == [2, 2, 10, 10]
    assert starts[0] != starts[1]


def test_very_fast_roll_substitutes_an_easier_pattern():
    b = SimpleNamespace(role="Hook", i=0, last=False, visit=0)
    hits = [(4, "hat", 100)]
    parts = director_rolls.place(hits, [[4, 2, 8, 1]], b, (8,), 16, 180, .34, 29)
    assert len(parts) == 3
    assert parts[-1][0] == 4+4/3
    assert all(0 < v < 94 for _, _, v in parts)


@pytest.mark.parametrize("groups", [[], {}, None, [[]], [[4, 2, 7, 1]], [[4, 2, 3, True]],
                                    [[4, 2, 3, 0]], [[15, 2, 3, 1]], [[0, 2, 4, 1]]*3])
def test_validate_external_group_values(groups):
    assert not reference_detail.valid(groups)
    assert director_memory.guide(dict(style="trap", bpm=105, hat_groups=groups)) == dict(style="trap", bpm=105)
    with pytest.raises(ValueError):
        director_score.check(dict(version=1, mode="pulse", hat_groups=groups))
