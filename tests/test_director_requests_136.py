"""Hear what the brief asked for, even without a trained library."""
import json

import pytest

from sib_studio.core.beatgen import director_score, engine, workstation


def _take(style, text, *, length="auto_song", seed=698):
    return workstation.compose(False, director="auto", style=style, idea=text, length=length,
                               seed=seed, beat_vocals=False)[0]


def _strokes(p):
    a, bars = engine.arrange(p)
    j = 0
    for role, width, *_ in engine.sections(p):
        if role in ("Hook", "Loop", "Loop A"):
            break
        j += width
    else:
        raise AssertionError("Missing main pattern")
    kit = [(t-16*j, v, strength) for t, v, strength in a["drums"] if 16*j-.09 <= t < 16*(j+width)-.10]
    assert all(0 < velocity <= 127 and -.09 <= t < width*16 for t, _, velocity in kit)
    hand = {round(t)%16 for t, v, vel in kit if v in ("snare", "clap", "rim", "snap")
            and round(t)%16 in (4,8,12) and abs(round(t)-t) < .13 and vel > 52}
    foot = [round(t) for t, v, vel in kit if v == "kick"]
    reopened = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(p))))
    assert engine.arrange(reopened) == (a, bars)
    return foot, hand, len(foot)/width


@pytest.mark.parametrize("style", ["trap", "boombap", "melodic_trap", "westcoast"])
def test_explicit_time_and_density_are_played_without_memory(style):
    quiet = _take(style, "Full song. Sparse kicks, half time snare.")
    busy = _take(style, "Full song. Busy kicks and snare on beats 2 and 4.")
    q, q_hand, quiet_count = _strokes(quiet)
    b, b_hand, busy_count = _strokes(busy)
    assert q_hand == {8} and b_hand == {4,12}
    assert 0 < quiet_count <= 2. and busy_count >= quiet_count+1.
    assert not any(x%16 in (4,8,12) for x in b)
    assert q != b


@pytest.mark.parametrize("style, half", [("trap", False), ("boombap", True)])
def test_strong_cross_style_study_clock_survives_all_three_takes(style, half):
    grid = [0.]*16
    asked = {8} if half else {4, 12}
    for step in asked:
        grid[step] = .85
    reference = dict(style=style, bpm=102, half=half, grids=dict(snare=grid),
                     shape=dict(version=1, bars=[[7, 7, 7, 7, 0]]*32,
                                sections=[[0, 8, 2, 1], [8, 16, 1, 2], [24, 8, 2, 1]]))
    def takes(text="", rank=True):
        return workstation.compose(rank, director="auto", style=style, idea=text, length="auto_song",
                                   seed=84511, beat_vocals=False, reference=reference)

    choices = takes()
    assert [p["take"] for p in choices] == ["Hook", "Space", "Bounce"]
    for p in choices:
        assert _strokes(p)[1] == asked
    counter = "snare on beats 2 and 4" if half else "snare on beat 3"
    assert _strokes(takes(counter, False)[0])[1] == {4, 8, 12}-asked
    grid[4 if half else 8] = .7
    assert "drum_brief" not in takes(rank=False)[0]["director"]


def test_offbeat_foot_can_sound_between_the_pulses_on_a_loop():
    p = _take("trap", "Loop. Offbeat kicks and clap on the two and the four", length="loop")
    taps, hand, _ = _strokes(p)
    assert hand == {4, 12}
    assert sum(i % 4 != 0 for i in taps) >= .65*len(taps)


def test_removing_and_rerolling_an_explicit_opening():
    p = _take("trap", "Full song. Four-note piano hook. Short kick.", seed=5031)
    assert p["director"]["opening"] == 4
    for part in ("melody", "chords"):
        changed = engine.reroll(p, part)
        assert "opening" not in changed["director"]
        assert p["director"]["opening"] == 4
        _strokes(changed)


def test_omitted_hats_do_not_reappear():
    p = _take("trap", "Full song with sparse kicks, no hats and snare on two and four.")
    assert not any(k in ("hat","openhat") for _, k, _ in engine.arrange(p)[0]["drums"])
    assert _strokes(p)[1] == {4,12}


@pytest.mark.parametrize("value", [None, [], {}, {"half": 1}, {"feet": True}, {"push": 3},
                                   {"feet": 1}, {"swing": 0}, {"feet": 0, "url": ""}])
def test_check_drum_fields(value):
    with pytest.raises(ValueError):
        director_score.check(dict(version=1, mode="lift", drum_brief=value))
