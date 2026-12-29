"""A generated country singer can hold the last word through a cancelled turn."""
from dataclasses import replace

import pytest

from sib_studio.core.beatgen import arrangement, country_phrasing, engine as E, phrases, singing


def closing_bar(idea="country ballad with sung verses and a sung refrain", humanize=.42):
    p = E.make_plan(idea, seed=2321, length="auto_song", humanize=humanize)
    p["design"]["country_phrasing"] = 1
    bar = arrangement.Bar("Hook", 2, 7, 8, True, False, 1., 16)
    source = arrangement._split(p["counter"], p["loop_bars"])[-1]
    chord = phrases.harmony(p["chords"], p["loop_bars"])[-1]
    vocal = singing.arrange(p, bar, source, chord, [])
    return p, bar, source, chord, vocal


@pytest.mark.parametrize("idea,humanize", [
    ("country ballad with sung verses and a sung refrain", .42),
    ("honky tonk country shuffle with vocals", .42),
    ("rural country song with harmonica and vocals", 0.),
    ("country rock song with vocals and electric guitar solo", .42),
    ("country pop with sung verses and guitar solo", .42),
    ("country trap song with a sung refrain", .42),
])
def test_one_breath_keeps_the_run_the_harmony_and_the_swung_release(idea, humanize):
    p, bar, source, chord, vocal = closing_bar(idea, humanize)
    original = list(vocal)
    held = country_phrasing.cadence(p, bar, source, chord, vocal)
    assert vocal == original
    assert [n for n in held if n[-1] != "lead"] == [n for n in vocal if n[-1] != "lead"]
    assert country_phrasing.cadence(p, bar, source, chord, held) == held

    def performance(notes):
        score = singing.Score()
        score.place(notes, 0, bar.cut)
        assert len(score.roles) == len(score)
        return [n for n in singing.perform(p, score)[0] if n[4] == "lead"]

    before, after = performance(vocal), performance(held)
    assert before[-1][2] == before[-2][2] == after[-1][2]
    assert after[:-1] == before[:-2]
    assert sum(after[-1][:2]) == pytest.approx(sum(before[-1][:2]), abs=.00002)
    assert len(list(singing._phrases(before, 15/p["bpm"]))) == 2
    assert len(list(singing._phrases(after, 15/p["bpm"]))) == 1


def test_keep_separate_attacks_breaths_accents_and_nonchord_notes():
    p, bar, source, chord, vocal = closing_bar()
    a, b = [n for n in vocal if n[-1] == "lead"][-2:]
    t, d, m, v, role = b
    assert a[2] == m and a[0] == source[-1][0] and t == a[0]+a[1]
    for notes in ([a, (t+.2, d-.2, m, v, role)], [a, (t, d, m, a[3]+1, role)],
                  [a, (t, d, m+2, v, role)], [a, (t, d, m, v, "reply")]):
        assert country_phrasing.cadence(p, bar, source, chord, notes) == notes
    separate = [a[:4], b[:4]]
    assert country_phrasing.cadence(p, bar, separate, chord, vocal) == vocal
    assert country_phrasing.cadence(p, bar, source, chord-{m % 12}, vocal) == vocal
    assert country_phrasing.cadence(p, replace(bar, cut=12), source, chord, vocal) == vocal
    assert country_phrasing.cadence(p, bar, source, chord, vocal, feature=True) == vocal


def test_old_scores_other_singers_and_piano_roll_edits_keep_their_notes():
    p, bar, source, chord, vocal = closing_bar()
    old = dict(p, design={k:v for k,v in p["design"].items() if k != "country_phrasing"})
    for q in (old, dict(p, fixed_harmony=True), dict(p, density="original"),
              dict(p, vocal_hook=dict(p["vocal_hook"], vary=False)),
              dict(p, vocal_hook=dict(p["vocal_hook"], mode="duet")),
              dict(p, edited_parts=["chords"]), dict(p, edited_parts=["melody"])):
        assert country_phrasing.cadence(q, bar, source, chord, vocal) == vocal
    for other in (replace(bar, role="Verse"), replace(bar, final_hook=False), replace(bar, size=16)):
        assert country_phrasing.cadence(p, other, source, chord, vocal) == vocal
    manual = [(0., 2., 66, 86), (2., 4., 66, 80)]
    edited = E.apply_note_edits(p, {"counter": manual})
    assert E.pattern_for_editing(edited)["counter"] == manual
    assert country_phrasing.cadence(edited, bar, source, chord, vocal) == vocal
