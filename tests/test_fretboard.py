"""Musical and physical constraints of the written rhythm guitar part."""
import pytest

from sib_studio.core.beatgen import fretboard as F, theory as T
from sib_studio.core.beatgen.arrangement import Bar


def _plan(style="country", mode="auto", seed=0, bpm=100):
    return dict(style=style, root=0, scale="major", bpm=bpm, humanize=.42,
                guitar=dict(mode=mode, seed=seed))


def _bar(i=0, role="Loop", cut=16):
    return Bar(role, 0, i, 8, False, False, 1., cut)


def _at(notes, step):
    return [m for t, d, m, v in notes if round(t) == step]


@pytest.mark.parametrize("quality", T.CHORD_QUALITIES)
def test_real_shapes_cover_chord_inversions_and_qualities(quality):
    plan = _plan("rnb", "strum")
    previous = None
    for degree in (0, 5, 3, 4, 1, 6, 2):
        keys = T.voice_chord(0, "major", degree, quality=quality)
        inversion = sorted(keys[1:] + [keys[0]+12, 61])  # C sharp is outside the key.
        notes, shape = F.accompany(plan, _bar(), degree, inversion, previous)
        assert len(shape) == 6 and all(-1 <= f <= 15 for f in shape)
        frets = [f for f in shape if f > 0]
        if frets:
            assert max(frets) - min(frets) <= 3
        strings = F.strings(shape)
        assert len(strings) == 6 - shape.count(-1)
        assert {m % 12 for m in strings} == {m % 12 for m in keys}
        assert all(m == F.TUNING[strings[m]] + shape[strings[m]] for _, _, m, _ in notes)
        previous = shape


def test_register_open_strings_and_rests():
    plan = _plan()
    keys = [60, 64, 67]
    _, low = F.accompany(plan, _bar(), 0, keys)
    _, high = F.accompany(plan, _bar(), 0, [m+12 for m in keys])
    assert 0 in low and 0 not in high
    assert min(F.strings(high)) >= min(F.strings(low)) + 7
    assert F.accompany(plan, _bar(), 0, [61, 68], low) == ([], low)
    assert F.accompany(plan, _bar(cut=0), 0, keys, high) == ([], high)
    assert F.strings(None) == {}
    partial, grip = F.accompany(plan, _bar(), 0, [60, 61, 62])
    assert partial and {m % 12 for m in F.strings(grip)} == {0, 2}


def test_g_c_em_progression_keeps_the_open_g_string():
    p = dict(_plan(), root=7)
    shape = None
    grips = []
    for i, (degree, notes) in enumerate(((0, [55, 59, 62]), (3, [55, 60, 64]), (5, [55, 59, 64]))):
        _, shape = F.accompany(p, _bar(i), degree, notes, shape)
        grips.append(shape)
    assert all(F.strings(grip)[55] == 3 for grip in grips)
    assert grips[0] == (3, 2, 0, 0, 0, 3)
    assert grips[-1] == (0, 2, 2, 0, 0, 0)


def test_down_up_strokes_change_width_and_preserve_physical_speed():
    def play(bpm, humanize=.42):
        p = dict(_plan("country", "strum", 1, bpm), humanize=humanize)
        return F.accompany(p, _bar(), 0, [60, 64, 67])[0]
    slow, fast = play(70), play(130)
    down, up = _at(slow, 4), _at(slow, 6)
    assert len(_at(slow, 0)) == len(_at(slow, 8)) == 1
    assert len(down) > len(up) >= 2
    assert down == sorted(down) and up == sorted(up, reverse=True)
    assert up == down[-1:-3:-1]
    def travel_ms(part, bpm):
        times = [t for t, *_ in part if round(t) == 4]
        return (times[-1] - times[0]) * 15000 / bpm
    assert 15 < travel_ms(slow, 70) < 60
    assert travel_ms(slow, 70) == pytest.approx(travel_ms(fast, 130), abs=.01)
    assert play(70, 0) != slow == play(70)


def test_finger_line_moves_independently_over_alternating_bass():
    notes, _ = F.accompany(_plan(mode="pick"), _bar(), 0, [60, 64, 67])
    assert [min(_at(notes, t)) % 12 for t in (0, 4, 8, 12)] == [0, 7, 0, 7]
    assert len(_at(notes, 0)) == 2  # Thumb and finger pinch, not a sweep.
    assert any(round(t) % 2 for t, *_ in notes)
    assert any(t < 4 < t+d and m >= 60 for t, d, m, v in notes)


@pytest.mark.parametrize("style", ["trap", "melodic_trap", "boombap"])
def test_two_bar_motif_leaves_a_hole_for_the_verse(style):
    p = _plan(style)
    def rhythm(i, role):
        notes, _ = F.accompany(p, _bar(i, role), 0, [60, 64, 67])
        return tuple(round(t) for t, *_ in notes)
    call, reply = (rhythm(i, "Loop") for i in range(2))
    assert 1 < len(set(call)) <= 5 and call != reply
    assert call == rhythm(2, "Loop")
    assert not rhythm(3, "Verse") and rhythm(3, "Hook")
    assert len(rhythm(0, "Verse")) < len(rhythm(0, "Hook"))


@pytest.mark.parametrize("style", ["country", "trap", "boombap", "rnb", "pop"])
def test_string_damping_cut_and_swing(style):
    for mode in ("auto", "pick", "strum"):
        p = dict(_plan(style, mode, bpm=184), humanize=1.)
        previous = None
        for i in range(8):
            bar = _bar(i, "Hook", cut=10.25 if i == 7 else 16)
            keys = T.voice_chord(0, "major", i, style=style)
            notes, previous = F.accompany(p, bar, i, keys, previous)
            assert notes and notes == sorted(notes)
            release = {}
            for t, d, m, v in notes:
                assert 0 <= t < t+d <= bar.cut + 1e-6 and 0 < v <= 127
                assert release.get(m, -1) < t
                if round(t) % 2:
                    assert abs(t - round(t)) < .09
                release[m] = t+d
