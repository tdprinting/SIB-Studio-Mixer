"""Check the rendered phrase, optional breakdown and reversible filter together."""
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    director, director_breaks, director_commands, director_moves, director_reply,
    director_score, engine, producer, workstation,
)


def song(brief, *, seed=8193):
    straight = [[6, 6, 5, 6, 0] for _ in range(16)]
    straight[8:10] = [[6, 0, 0, 5, 0] for _ in range(2)]
    guide = dict(style="trap", bpm=126, root=5, scale="minor",
                 staging=dict(version=1, kind="pulse", cues=[[8, 2, "floor"]]),
                 shape=dict(version=1, bars=straight,
                            sections=[[0, 4, 1, 0], [4, 8, 2, 1], [12, 4, 3, 0]]))
    return workstation.compose(False, director="auto", seed=seed, style="trap", length="auto_song",
                               idea="Full trap, grand piano lead, Stage 73 chords, deep 808. "+brief,
                               reference=guide)[0]


@pytest.mark.parametrize("count", (2, 3, 4, 5, 6))
def test_one_bar_lands_and_quotes_its_first_figure(count):
    p = song(f"{count}-note falling one-bar piano riff", seed=684+count)
    d = p["director"]
    assert d["riff"] == 1 and d["theme"][2] == d["opening"] == count
    a = [(t, m) for t, _, m, *_ in p["melody"] if t < 16]
    b = [t-16 for t, *_ in p["melody"] if 16 <= t < 32]
    assert len(a) == count and a[-1][1] < a[0][1] and [t for t, m in a] == b
    assert all(abs(m[2]-k[2]) <= 7 for m, k in zip(p["melody"], p["melody"][1:]))
    assert engine.arrange(p) == engine.arrange(engine.deserialize_plan(json.loads(json.dumps(
        engine.serializable_plan(p)))))
    assert producer._preview(p, ranking=True) == producer._preview(p)


def test_wide_answer_stays_in_hand_after_moving_to_another_player():
    word = director_reply._pitch("skip", 71, [71, 83, 73, 71], {7, 11, 2}, list(range(59, 90)))
    assert len(word) == 4 and word[0] == word[-1]
    assert max(abs(a-b) for a,b in zip(word, word[1:])) <= 7


def test_only_in_hook_is_an_entrance_but_only_hats_is_a_solo():
    assert director.entrances("only hats in the chorus") == "only hats in the chorus"
    assert director.entrances("bass only in the hook and bridge") == "bass only in the hook and bridge"
    for lane in ("hats", "bass"):
        p = song(f"{lane} only in the chorus")
        ev, size = engine.arrange(p)
        assert not p["design"].get("section_parts")
        assert ev["melody"] and ev["chords"] and ev["bass"]
        line = ev["bass"] if lane == "bass" else [n for n in ev["drums"] if n[1] in ("hat", "openhat")]
        assert line and all(64-.08 <= n[0] < 192 for n in line)


def test_unaccompanied_sub_keeps_a_musical_player_in_the_break():
    p = song("One-bar riff with a filtered bridge")
    assert [8, 10] in p["director"]["breaks"] and [12, 16] in p["director"]["breaks"]
    v, _ = engine.arrange(p)
    assert not [n for n in v["drums"] if 8*16 <= n[0] < 10*16-.08]
    assert any(8*16 <= t < 10*16 for k in ("chords", "melody") for t, *_ in v[k])
    assert "breaks" not in song("No filters")["director"]


def test_edit_filter_is_non_destructive_and_reopens():
    p = song("three-note hook")
    sr = 8000
    width = 240.*sr/p["bpm"]
    t = np.arange(round(width*16), dtype="float64")/sr
    a = np.column_stack([np.sin(2*np.pi*2530*t),np.cos(2*np.pi*2530*t)]).astype(np.float32)
    raw = a.copy()
    before = director_moves.ride(p, sr, "chords", a, consume=False)
    after, report = director_moves.propose(p, "filter chords in bars 5–6")
    heard = director_moves.ride(after, sr, "chords", a, consume=False)
    assert report["first"] == 4
    assert np.array_equal(a, raw)
    lo, hi = round(width*4), round(width*6)
    assert np.array_equal(before[:lo], heard[:lo]) and np.array_equal(before[hi:], heard[hi:])
    assert np.std(heard[lo+sr//2:hi-sr]) < .22*np.std(before[lo+sr//2:hi-sr])
    assert np.array_equal(heard[lo], before[lo]) and np.array_equal(heard[hi-1], before[hi-1])
    assert engine.arrange(after) == engine.arrange(p)
    undo = director_moves.undo(after)
    assert np.array_equal(before, director_moves.ride(undo, sr, "chords", a, consume=False))
    clear = director_moves.apply(after, "remove the filter on chords in bars 5-6")
    assert np.array_equal(before, director_moves.ride(clear, sr, "chords", a, consume=False))
    with pytest.raises(ValueError, match="Nothing"):
        director_moves.apply(after, "filter chords in bars 5-6")
    with pytest.raises(ValueError, match="whole part"):
        director_commands.parse(p, engine.sections(p), "filter hats in bar 7")


def test_bound_windows_and_riff_flag():
    assert not director_breaks.valid([[1, 4], [2, 6]], 8)
    for bad in ([[1, 7]], [[0, 1, 1]], [[True, 3]], [[0, 0]], "0-3"):
        assert not director_breaks.valid(bad, 4)
    p = song("A one bar riff")
    for change in (dict(riff=True), dict(breaks=[[0, 72]]), dict(signature="piano")):
        with pytest.raises(ValueError):
            director_score.check(dict(p["director"], **change))
