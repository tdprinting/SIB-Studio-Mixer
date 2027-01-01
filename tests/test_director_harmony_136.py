"""The last chorus is a harmonic answer to the first. Charts and edits own the notes."""
from copy import deepcopy
import json

import pytest

from sib_studio.core.beatgen import (arrangement, chord_palette, director_band, director_score,
                                     engine, producer, session, theory, workstation)


def _guide(pace):
    sections = [[0, 4, 0, 0], [4, 8, 2, 1], [12, 8, 1, 2],
                [20, 4, 3, 3], [24, 8, 2, 1], [32, 4, 4, 0]]
    return dict(style="trap", root=7, scale="minor", bpm=137, half=True,
                shape=dict(version=1, bars=[[6, 5, 6, 7, 0] for _ in range(36)], sections=sections),
                music=dict(pace=pace, accents=[2, 0, 0, 1]*8),
                grids={key: [float(i in hits) for i in range(16)]
                       for key, hits in (("kick", [0, 3, 10]), ("snare", [8]), ("hat", [0, 4, 8, 12]))})


def _song(pace="pair", idea="Four note rising piano hook. Felt piano chords.", **extra):
    if not session.installed():
        pytest.skip("Needs session players")
    opts = dict(idea=idea, style="trap", director="space", seed=607132,
                length="auto_song", palette="session", environment="off")
    if pace:
        opts["reference"] = _guide(pace)
    opts.update(extra)
    return workstation.compose(False, **opts)[0]


@pytest.mark.parametrize("scale", ["major", "minor"])
def test_measured_pedals_always_leave_home_once_but_literal_ones_do_not(scale):
    for seed in range(96):
        prog, _ = director_band.progression("pedal", scale, seed)
        assert 6 <= prog.count(0) <= 7
        fixed, colors = director_band.progression("pedal", scale, seed, literal=True)
        assert fixed == [0]*8 and len(set(colors)) == 1


@pytest.mark.parametrize("pace", ["pair", "pedal", "journey"])
def test_last_answer_is_heard_on_the_same_chart_and_clock_as_the_bass(pace, monkeypatch):
    plan = _song(pace)
    before = deepcopy(engine.serializable_plan(plan))
    first = engine.arrange(plan)
    score, count = first
    assert not engine.voices.active(plan)
    assert (count, plan["bpm"]) == (36, 137)
    assert producer._preview(plan, ranking=True) == producer._preview(plan)
    names = engine.song_chords(plan)
    assert names[4:8] == names[24:28] and names[10:12] != names[30:32]
    if pace == "pair":
        assert plan["progression"] == plan["progression"][:2]*4
    _, pivot, target = plan["director"]["cadence"]
    for i, degree in enumerate((pivot, target), 30):
        src = i-24
        quality = (plan["chord_qualities"][src] if plan["progression"][src] == degree
                   else arrangement._substitution(plan, degree))
        pcs = {m % 12 for m in theory.voice_chord(7, "minor", degree, style="trap", quality=quality)}
        assert theory.chord_symbol(7, "minor", degree, quality, "trap").endswith(" · "+names[i])
        for part in ("chords", "melody", "counter", "bass"):
            notes = [n for n in score[part] if i*16 <= n[0] < (i+1)*16]
            if part == "bass":
                assert notes[0][2] % 12 == theory.degree_pitch(7, "minor", degree) % 12
            else:
                assert all(m % 12 in pcs for t, d, m, v in notes if part == "chords" or d >= 3)
    assert before == engine.serializable_plan(plan)

    def forbid(*args):
        pytest.fail("Loading should never rewrite an answer")

    monkeypatch.setattr(director_band, "cadence", forbid)
    loaded = engine.deserialize_plan(json.loads(json.dumps(before)))
    assert engine.song_chords(loaded) == names
    assert engine.arrange(loaded) == first


def test_user_charts_explicit_vamps_and_colors_are_authoritative():
    chart = _song(idea="Four note piano hook. Chords: Gm Eb Cm Dm")
    assert engine.song_chords(chart)[:4] == ("Gm", "Eb", "Cm", "Dm")
    fixed = _song(progression=[0, 3, 5, 6])
    assert fixed["progression"][:4] == [0, 3, 5, 6]
    one = _song(idea="One chord full dark piano song")
    assert len(set(engine.song_chords(one))) == 1
    two = _song("pedal", "Two chord dark piano song")
    assert two["progression"][:2]*4 == two["progression"] and len(set(two["progression"])) == 2
    color = _song(idea="Add9 piano")
    assert set(color["chord_qualities"]) == {"add9"}
    for p in (chart, fixed, one, two, color, _song(idea="Keep the hook and same chords")):
        assert "cadence" not in p["director"]


def test_legacy_charts_and_fresh_user_edits_keep_every_visit():
    p = _song()
    legacy = deepcopy(p)
    legacy["director"].pop("cadence")
    names = engine.song_chords(legacy)
    assert names[4:12] == names[24:32]
    assert engine.arrange(legacy)[0]["drums"] == engine.arrange(p)[0]["drums"]
    for key in ("melody", "counter", "bass", "chords"):
        edit = dict(p, edited_parts=[key])
        assert engine.song_chords(edit) == engine.song_chords(dict(legacy, edited_parts=[key]))
    q = engine.update_chord_bar(p, 6, degree=5, quality="7th")
    assert "cadence" not in q["director"] and "cadence" in p["director"]
    assert engine.song_chords(q)[30] == "Ebmaj7"
    assert "cadence" not in engine._reroll(p, "chords", None, 81239)["director"]


def test_thirds_replace_a_doubling_but_never_a_suspension_or_the_only_root():
    plan = dict(director=dict(version=1, cadence=[1, 4, 0]), sounds={"chords": "live:felt"})
    bar = arrangement.Bar("Verse", 0, 0, 8, False, False, .8, 16, root_pc=0, absolute=0)
    notes = [(0, 7, 60, 73), (4, 6, 67, 66)]

    def play(pcs, line=(), p=plan):
        voices = dict(melody=[list(line)], counter=[[]], bass=[[]], chords=[list(notes)])
        director_band.thirds(p, voices, [(bar, pcs, set(voices))], set(), 0)
        return voices["chords"][0]

    assert play({0, 3, 7}) == [notes[0], (4, 6, 63, 66)]
    assert play({0, 4, 7}) == [notes[0], (4, 6, 64, 66)]
    assert play({0, 2, 7}) == notes
    assert play({0, 3, 7}, [(2, 8, 64, 84)]) == notes
    assert play({0, 3, 7}, p=dict(plan, director={})) == notes


def test_saved_answer_version_and_degree_bounds():
    for bad in (True, "1", [], [0, 3, 0], [1, 2, 3, 4], [True, 3, 0], [1, 2.5, 0], [1, 0, 7]):
        with pytest.raises(ValueError):
            director_score.check(dict(version=1, mode="lift", cadence=bad))


def test_plain_notation_keeps_chords_and_player_roles_and_rejects_prose():
    text = "A four note glass lead. Felt piano chords Gm Eb Cm Dm and an 808."
    rest, chart = chord_palette.split(text)
    assert chart == ("Gm", "Eb", "Cm", "Dm") and "Felt piano chords" in rest
    assert chord_palette.split("progression F#m | D | E | A with keys")[1] == ("F#m", "D", "E", "A")
    assert chord_palette.split("chords Am F G C a clean guitar")[1] == ("Am", "F", "G", "C")
    for words in ("chords and a bridge", "bass and chords in G minor", "chords a clean guitar can play",
                  "chords A minor", "chords C and D", "a progression for piano", "chords A soft touch"):
        assert chord_palette.split(words) == (words, ())
    with pytest.raises(ValueError):
        chord_palette.split("chords Gm | Eb | Cm")


def test_plain_chart_with_a_measured_guide_still_assigns_its_player():
    text = "A four note glass lead. Felt piano chords Gm Eb Cm Dm and an 808."
    chart = ("Gm", "Eb", "Cm", "Dm")
    plan = _song(idea=text)
    assert "cadence" not in plan["director"]
    assert plan["sounds"]["chords"] == "live:felt"
    assert engine.song_chords(plan)[:4] == chart


def test_the_top_of_the_grip_and_tied_notes_survive_inner_voice_motion():
    plan = dict(director=dict(version=1, cadence=[1, 4, 0]), sounds={"chords": "live:grand"})
    chord = {10, 1, 5, 0}
    chart = [(arrangement.Bar("Verse", 0, i, 2, False, False, .8, 16,
                              guides=(0,), root_pc=10, absolute=i), chord, set()) for i in range(2)]
    # The lower F can move to Db. Moving the upper one would leave an
    # eleven-semitone drop after the high C and crowd the added ninth.
    keys = [[(0, 8, 72, 63)], [(18, 10, 53, 75), (18, 7, 60, 68), (28, 3, 65, 79)]]
    voices = dict(chords=keys, bass=[[], [(16, 7, 34, 99, None)]], melody=[[], []], counter=[[], []])
    director_band.thirds(plan, voices, chart, set(), 0.)
    assert keys[1] == [(18, 10, 49, 75), (18, 7, 60, 68), (28, 3, 65, 79)]
    keys[1] = [(16, 16.7, 53, 73), (18, 9, 60, 66)]
    director_band.thirds(plan, voices, chart, set(), 0.)
    assert keys[1][0] == (16, 16.7, 53, 73)
