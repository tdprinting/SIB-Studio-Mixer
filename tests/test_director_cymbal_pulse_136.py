"""Keep the lighter strokes between a reference drummer's accented hits."""
from types import SimpleNamespace
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import (director_hats, director_memory, director_pocket,
                                     director_score, reference_detail)


def observations(pulse, *, bars=16, swing=0., release=.016):
    fps = 200
    top = np.zeros(round(fps*2*bars))
    clock = dict(n_bars=bars, bpm=120, half=True, offset=0., swing=swing)
    for bar in range(bars):
        for step in [8]+list(pulse):
            start = round((bar*2+.125*(step+swing*(step % 2)))*fps)
            n = min(len(top)-start, round(.12*fps))
            tip = np.exp(-np.arange(n)/(fps*release))
            top[start:start+n] += tip * (1. if step == 8 else .20)
    return reference_detail.pulse(top, fps, clock)


@pytest.mark.parametrize("feel,steps,swing", [(2, range(0, 16, 2), 0.), (1, range(1, 16, 2), .24),
                                               (3, range(16), 0.)])
def test_recurring_soft_strokes_and_ring(feel, steps, swing):
    fast = observations(steps, swing=swing)
    assert fast[0] == feel
    if feel == 2:
        long = observations(steps, release=.084)
        assert long[2] > fast[2]
    fields = dict(style="trap", bpm=120, hat_pulse=fast)
    assert director_memory.guide(json.loads(json.dumps(fields)))["hat_pulse"] == fast
    director_score.check(dict(version=1, mode="pulse", hat_pulse=fast))


def test_do_not_conflate_a_roll_or_a_clap_with_a_timekeeper():
    for steps in [(), (6, 7), (4, 5, 6, 7), (2, 6, 13)]:
        assert observations(steps) is None
    assert observations(range(16), bars=4) is None


@pytest.mark.parametrize("value", [[0,1,2], [True,1,1], [1,.5,1], [1,3,2], [1,1,4], [], None])
def test_reject_invalid_player(value):
    d = dict(version=1, mode="pulse", hat_pulse=value)
    with pytest.raises(ValueError):
        director_score.check(d)
    assert "hat_pulse" not in director_memory.guide(dict(style="trap", bpm=120, hat_pulse=value))


def test_player_leaves_open_hats_rolls_backbeat_and_stops_alone():
    b = SimpleNamespace(i=0, visit=1, role="Verse", last=False)
    row = [(0., "openhat", 72), (4., "kick", 100), (6., "hat", 65),
           (6.5, "hat", 44), (7., "hat", 61), (8., "clap", 94)]
    change = lambda seq: director_pocket.carry_pulse(seq, [3, 2, 0], b, 785, (8,), 14)
    assert change(row[:0]) == []
    assert change(row[1:2]) == row[1:2]
    out = change(row)
    assert out[:len(row)] == row
    extra = out[len(row):]
    assert len(extra) and all(1 < x < 14 and x not in (6,7,8) and k == "hat" for x,k,_ in extra)
    assert len({v for _,_,v in extra}) > 1
    b.last = True
    assert change(row) == row


@pytest.mark.parametrize("sr", [8000, 24000, 44100])
def test_longer_metal_decay_changes_only_the_hat_sample(sr):
    x = np.random.default_rng(761).normal(0., .03, sr//3).astype("f")
    before = x.copy()
    def play(steps):
        return director_hats.strike(x, x, sr, "hat", 2, 738, 12., 2, steps)
    fast, ring = play(0), play(2)
    assert np.array_equal(before, x) and np.isfinite(ring).all()
    assert not fast[round(.1*sr):].any()
    assert ring[round(.1*sr):].any() and not ring[round(.19*sr):].any()
    assert np.std(ring[:sr//25]) == pytest.approx(np.std(fast[:sr//25]), rel=.18)
