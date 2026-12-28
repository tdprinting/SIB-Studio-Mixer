"""Right-hand patterns, playable string timing and saved-take compatibility."""
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import fretboard as F, theory as T
from sib_studio.core.beatgen.arrangement import Bar


def plan(seed=0, *, roll=False, version=3, bpm=100):
    return dict(style="melodic_trap" if roll else "country", root=0, scale="major",
                bpm=bpm, humanize=.42, rap=dict(version=2, lane="orbit") if roll else None,
                guitar=dict(seed=seed, mode="pick" if roll else "strum", version=version))


def play(p, i=0, role="Loop", *, cut=16, visit=0):
    bar = Bar(role, visit, i, 8, role=="Hook" and visit==2, False, 1., cut)
    return F.accompany(p, bar, 0, [60, 64, 67])[0]


@pytest.mark.parametrize("roll", [False, True])
def test_recurring_two_bar_patterns_and_four_bar_dynamics(roll):
    choices = set()
    for seed in range(12):
        p = plan(seed, roll=roll)
        phrase = [play(p, i) for i in range(4)]
        assert phrase == [play(p, i) for i in range(4)]
        contour = [tuple((round(t), m) for t, _, m, _ in line) for line in phrase]
        assert contour[:2] == contour[2:] and contour[0] != contour[1]
        assert all(line[0][0] == 0 for line in phrase)
        assert phrase[2][0][3] > phrase[3][0][3]
        choices.add(tuple(contour[:2]))
    assert len(choices) >= 6


def test_fingers_ring_over_the_thumb_and_make_room_in_the_verse():
    p = plan(318873538, roll=True, bpm=144)
    for i in range(2):
        intro = play(p, i, "Intro")
        assert [round(t) for t, *_ in intro][:7] == list(range(0, 14, 2))
        assert len({m for t,d,m,v in intro if t < 8 < t+d}) >= 2
    assert len(play(p, 3, "Verse")) < len(play(p, 1, "Verse"))
    assert len(play(p, 4, "Verse")) < len(play(p, 0, "Verse"))
    pinch = [(t,m) for t,d,m,v in play(p, 2, "Hook", visit=2) if round(t)==8]
    assert len(pinch) == 2 and pinch[1][1]-pinch[0][1] >= 7
    assert 0 < pinch[1][0]-pinch[0][0] < .08
    assert [round(t) for t,*_ in play(p, role="Bridge")] == [0, 4, 8, 12]


def test_downstroke_accelerates_and_bass_rings_under_the_brush():
    def stroke_ms(bpm):
        line = play(plan(0, bpm=bpm))
        down = [n for n in line if round(n[0]) == 4]
        up = [n for n in line if round(n[0]) == 6]
        assert len(down) == 4 and len(up) == 2
        assert [n[2] for n in up] == [n[2] for n in down[-1:-3:-1]]
        assert min(n[3] for n in down) > max(n[3] for n in up)
        assert line[0][1] > up[-1][0] and down[0][0]+down[0][1] > 8.
        # The alternate bass on beat three reuses the next string.
        alternate = next(n for n in line if round(n[0]) == 8)
        assert down[1][2] == alternate[2]
        assert up[-1][0] < down[1][0]+down[1][1] < alternate[0]
        travel = [(b[0]-a[0])*15000/bpm for a,b in pairwise(down)]
        assert 20 < sum(travel) < 45 and travel[0] > travel[1] > travel[2]
        return travel
    assert stroke_ms(72) == pytest.approx(stroke_ms(140), abs=.01)


@pytest.mark.parametrize("roll", [True, False])
@pytest.mark.parametrize("mode", ["auto", "pick", "strum"])
def test_new_player_respects_the_grip_string_damping_and_cut(roll, mode):
    p = dict(plan(4, roll=roll, bpm=184), humanize=1.)
    p["guitar"]["mode"] = mode
    previous = None
    for i, cut in enumerate((16, 16, 16, 10.25, 6.18, 2, .24, 0)):
        keys = T.voice_chord(0, "major", i, style=p["style"])
        bar = Bar("Hook", 2, i, 8, True, False, 1., cut)
        line, shape = F.accompany(p, bar, i, keys, previous)
        if not cut:
            assert not line and shape == previous
            continue
        assert line and line == sorted(line)
        ends = {}
        for t,d,m,v in line:
            string = F.strings(shape)[m]
            assert 0 <= t < t+d <= cut+1e-6 and 0 < v <= 127
            assert ends.get(string, -1) < t
            assert abs(t-round(t)) <= (.09 if round(t)%2 else .46) + 1e-6
            ends[string] = t+d
        previous = shape


def test_explicit_strokes_and_train_pattern():
    p = plan(3, roll=True)
    p["guitar"]["mode"] = "strum"
    assert sum(round(t)==0 for t,*_ in play(p)) >= 3
    q = plan(1)
    q["guitar"]["mode"] = "pick"
    assert any(round(t)%2 for t,*_ in play(q))
    assert play(dict(plan(), playing={"train":True})) == play(dict(plan(version=2), playing={"train":True}))


def test_previous_recorded_scores_keep_exact_timings_and_velocities():
    # Snapshots from the 1.13 player with the same C major voicing.
    assert play(plan(74, version=1))[:4] == [
        (0., 3.70686, 48, 85), (4.00787, 4.70173, 52, 86),
        (4.07957, 3.84313, 55, 76), (4.15126, 4.55834, 60, 75)]
    assert play(plan(74, version=2))[:4] == [
        (0., 7.65546, 48, 84), (4.0027, 5.81756, 52, 75),
        (4.08671, 3.84481, 55, 64), (4.17071, 1.81048, 60, 65)]
    assert play(plan(74, roll=True, version=2), role="Intro") == [
        (0., 7.85692, 48, 88), (2.0027, 5.71891, 55, 70),
        (4.00787, 7.42834, 64, 84), (6.00999, 5.51522, 60, 62),
        (8.01152, 7.53146, 48, 79), (10.02135, 3.91939, 55, 70),
        (12.01955, 3.78218, 60, 80), (14.02074, 1.87208, 55, 62)]
