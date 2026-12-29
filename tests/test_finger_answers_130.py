"""Right-hand replies on the automatic melodic-trap accompaniment."""
from copy import deepcopy
from itertools import pairwise

from sib_studio.core.beatgen import arrangement, fretboard as F


def _bar(i, role="Hook", visit=0, cut=16):
    return arrangement.Bar(role, visit, i, 8, role == "Hook" and visit == 2, False, .95, cut)


def _plan(seed):
    return dict(style="melodic_trap", root=0, scale="major", bpm=144, humanize=.68,
                rap=dict(version=2, lane="orbit"), guitar=dict(seed=seed, mode="auto", version=3),
                design={"phrase_development": 1})


def _play(plan, bar):
    return F.accompany(plan, bar, 0, [60, 64, 67])[0]


def _shape(notes):
    return tuple((round(t), m) for t, d, m, v in notes)


def test_responses_leave_the_original_question_and_the_thumb_in_place():
    for seed in range(12):
        p = _plan(seed)
        earlier = dict(p, design={})
        for i in range(2):
            assert _play(p, _bar(i)) == _play(earlier, _bar(i))
        for role in ("Intro", "Bridge", "Loop", "Outro"):
            for i in range(8):
                assert _play(p, _bar(i, role)) == _play(earlier, _bar(i, role))
        for role, visit in (("Verse", 0), ("Verse", 1), ("Hook", 0), ("Hook", 2)):
            line = [_play(p, _bar(i, role, visit)) for i in range(8)]
            assert len(set(map(_shape, line))) >= 4
            for i, notes in enumerate(line):
                assert notes == _play(p, _bar(i, role, visit))
                assert notes[0][0] == 0
                assert any(round(t) == 8 for t, *_ in notes)
                for t, d, m, v in notes:
                    assert 0 <= t < t+d <= 16.00001 and 0 < v < 128
                for m in {e[2] for e in notes}:
                    same = [(t, d) for t, d, pitch, _ in notes if pitch == m]
                    assert all(t+d < u for (t, d), (u, _) in pairwise(same))
            if role == "Verse":
                assert max(t for t, *_ in line[-1]) < 9


def test_manual_playing_and_imported_performances_remain_exact():
    plan = _plan(545513859)
    for state in (dict(edited_parts=["chords"]), dict(custom_sections=[["Verse"]]),
                  dict(vocal_fit={"version": 1}), dict(sketch={"version": 1}),
                  dict(reference={"bpm": 93}), dict(instrument_clip=True), dict(take="Space"),
                  dict(guitar={**plan["guitar"], "mode": "pick"})):
        p = dict(deepcopy(plan), **state)
        for i in range(8):
            bar = _bar(i)
            assert _play(p, bar) == _play(dict(p, design={}), bar)


def test_shortened_exit_never_leaks_across_a_break():
    p = _plan(103)
    for cut in (4, 7, 8., 10., 12., 14.):
        bar = _bar(7, cut=cut)
        notes = _play(p, bar)
        assert all(0 <= t < t+d <= cut+.00001 for t,d,*_ in notes)
        if cut < 12:
            assert notes == _play(dict(p, design={}), bar)
