"""The study stores changes, not pitches. The three players share one pocket."""
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    director_bottom as line, director_memory, director_score, reference_music,
    sub_bass,
)


def test_held_bass_not_just_pitch_at_a_kick():
    peak = np.zeros((8, 8, 12))
    low = peak.reshape(-1, 12)
    assert reference_music.low_gestures(low) is None
    peak[:, ::2, 0] = 1
    assert reference_music.low_gestures(low) is None
    peak[:, :, 0] = 1
    assert reference_music.low_gestures(low) == [0, 2, 2]
    peak[:, 4:, 0] = 0
    peak[:, 4:, 7] = 1
    assert reference_music.low_gestures(low) == [3, 2, 2]
    assert reference_music.low_gestures(low[:-1]) is None


@pytest.mark.parametrize("value", [[-1, 0, 1], [1, False, 2], [1, 2], [3, 3, 3], "123"])
def test_invalid_playing_instructions(value):
    source = dict(style="trap", bpm=120, music=dict(pace="pair", low=value))
    assert "low" not in director_memory.guide(source)["music"]
    with pytest.raises(ValueError, match="bass"):
        director_score.check(dict(version=1, mode="pulse", bottom=value))


def _plan():
    return dict(style="trap", writing=1, direction="night", director={"version": 1, "staging": True},
                sounds={"bass": "synth:808"}, rhythm={"sub": True, "bass": "auto", "seed": 60},
                design={"version": 2}, swing=.25, seed=60, root=7, scale="minor", density="balanced")


def _chart(size=8):
    def row(i):
        bar = SimpleNamespace(role="Hook", i=i, size=size, last=i == size-1, visit=0,
                              next_hook=False, final_hook=False, phrase=i//4, root_pc=7, cut=16)
        return bar, {7, 10, 2}, {"bass", "drums"}
    return [row(i) for i in range(size)]


def test_one_window_for_early_pitch_drum_answer_and_last_pass():
    p = _plan()
    line.plan_line(p, {"music": {"low": [1, 1, 1]}})
    chart = _chart()
    assert [i for i, (bar, *_) in enumerate(chart) if sub_bass.pickup_bar(p, bar)] == [1, 5]
    kit = [(16*i+11, "kick", 88) for i in range(8)]
    rows = [[2]*5 + [16] for _ in chart]
    roots = [(16*i, 10., 31, 96, None) for i in range(8)]
    def perform():
        take = list(roots)
        line.perform(p, take, kit, chart, rows)
        return [n for n in take if n[2] != 31]
    assert [n[0] for n in perform()] == [27, 91]
    assert all(n[2] % 12 in (10, 2) and n[1] < 5 for n in perform())
    rows[1][5] = 12
    assert [n[0] for n in perform()] == [91]
    rows[5][1] = 0
    assert not perform()
    rows[:] = [[2]*5+[16] for _ in chart]
    p["edited_parts"] = ["drums"]
    assert not perform()
    p.pop("edited_parts")
    p["design"].pop("sub_pickups")
    assert not perform()


def test_no_movement_and_a_deliberate_override():
    p = _plan()
    p["design"]["sub_pickups"] = 1
    line.plan_line(p, {"music": {"low": [0, 1, 1]}})
    assert not sub_bass.melodic(p)
    p = _plan()
    p["idea"] = "moving 808, short 808"
    line.plan_line(p, {"music": {"low": [0, 2, 1]}})
    assert p["director"]["bottom"] == [2, 0, 1] and sub_bass.melodic(p)
    p = _plan()
    p["idea"] = "simple bass"
    line.plan_line(p, {"music": {"low": [3, 2, 1]}})
    assert "bottom" not in p["director"]
