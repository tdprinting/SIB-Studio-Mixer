"""Chord changes belong to the saved band. Check the musicians as well as the chart."""
from itertools import groupby

import pytest

from sib_studio.core.beatgen import chord_palette, country, engine as E, performance, producer, theory
from sib_studio.core.beatgen.brain import BeatBrain


@pytest.mark.parametrize("scale", ["major", "minor"])
@pytest.mark.parametrize("band", ["train", "shuffle", "trap", "brushes", "porch", "highway", "radio"])
def test_band_changes_have_a_related_answer_that_cycles_back_to_the_call(band, scale):
    calls, charts = set(), set()
    for seed in range(4310, 4540):
        row = country.hook_changes(scale, seed, band, 8)
        assert len(row) == 8
        assert row[:4] == country.hook_changes(scale, seed, band, 4)
        assert row[:4] != row[4:]
        for phrase in (row[:4], row):
            assert max(len(list(group)) for _, group in groupby(phrase * 2)) <= 2
        assert (1 if scale == "minor" else 6) not in row
        if band == "train":
            assert set(row) <= {0, 3, 6 if scale == "minor" else 4}
        elif band == "trap":
            assert row[0] == row[1] == row[4] and row[2] != row[0]
            assert row[-1] in (0, 6 if scale == "minor" else 4)
        calls.add(tuple(row[:4]))
        charts.add(tuple(row))
    assert len(calls) >= 9 and len(charts) > len(calls)


@pytest.mark.parametrize("idea,band", [
    ("country radio with a singer", "radio"), ("back porch country", "porch"),
    ("country train beat with banjo", "train"), ("country crossover with trap drums", "trap"),
    ("country rock", "highway"), ("country ballad", "brushes"), ("western swing", "shuffle"),
])
def test_a_saved_writer_keeps_the_band_through_rerolls(idea, band, tmp_path):
    p = E.make_plan(idea, seed=2360, root=7, scale="major", progression="country_turn", length="loop8")
    assert p["playing"]["country"] == band and not p["fixed_harmony"]
    assert p["design"]["country_changes"] == "country_turn" and p["design"]["country_harmony"] == 1
    path = tmp_path / "band.sibbeat.json"
    E.save_plan_json(p, path)
    reopened = E.load_plan_json(path)
    assert E.arrange(p) == E.arrange(reopened)
    for part in ("bass", "melody", "drums"):
        q = E._reroll(reopened, part, None, 4311)
        assert q["playing"] == p["playing"] and E.song_chords(q) == E.song_chords(p)
    q = E._reroll(reopened, "chords", None, 4311)
    assert q["playing"] == p["playing"]
    assert q["progression"] == country.hook_changes("major", 4311, band, 8)
    assert q["design"]["country_changes"] == "country_turn"
    assert q["root"] == 7 and q["bpm"] == p["bpm"] and not q["fixed_harmony"]


def test_a_named_chart_user_edit_or_earlier_plan_stays_in_charge():
    p = E.make_plan("country band turnaround; chords: G D Em C", seed=2360,
                    progression="country_turn", length="loop8")
    assert p["fixed_harmony"] and "country_harmony" not in p["design"]
    assert E.song_chords(p) == ("G", "D", "Em", "C") * 2
    user = E.update_chord_bar(p, 1, quality="sus4")
    assert E.song_chords(user)[:4] == ("G", "Dsus4", "Em", "C")
    ref = E.make_plan("Texas shuffle with band turnarounds", seed=2360, style="country",
                      reference={"bpm": 110, "swing": .11})
    assert "country_harmony" not in ref["design"] and ref["swing"] == .11
    for opts in ({"density": "original"}, {"chord_qualities": ["triad"]},
                 {"progression": [0, 3, 4, 0]}, {"sounds": {"drums": "kit:ref"}}):
        q = E.make_plan("country band turnaround", seed=2360, **opts)
        assert "country_harmony" not in q["design"]
    with pytest.raises(ValueError, match="Country"):
        E.make_plan("bright keyboards", style="trap", progression="country_turn")


def test_classic_changes_and_prompt_can_select_the_other_writer():
    opts = dict(seed=2360, length="loop8", scale="major", root=7)
    classic = E.make_plan("Texas shuffle", progression="country_classic", **opts)
    assert classic["design"]["country_changes"] == "country_classic"
    assert "country_harmony" not in classic["design"]
    assert E.song_chords(classic) == ("G", "Em", "C", "D", "G", "G", "Am", "D")
    for text in ("classic changes", "without band turnarounds", "traditional country chord changes"):
        p = E.make_plan("Texas shuffle with "+text, **opts)
        assert E.song_chords(p) == E.song_chords(classic)
    new = E.make_plan("Texas shuffle with a band turnaround", **opts)
    assert new["design"]["country_changes"] == "country_turn"
    assert E.song_chords(new) != E.song_chords(classic)
    earlier = dict(classic, design={k:v for k,v in classic["design"].items() if k != "country_changes"})
    assert E.arrange(earlier) == E.arrange(classic)
    a, b = (E._reroll(p, "chords", None, 4118) for p in (earlier, classic))
    assert E.song_chords(a) == E.song_chords(b)
    assert "country_harmony" not in a["design"]


def test_learning_controls_auto_while_an_explicit_band_turnaround_has_priority(tmp_path):
    brain = BeatBrain(str(tmp_path / "brain.json"))
    brain.data["styles"]["country"] = {"weight": 90}
    brain.data["progressions"]["happy"] = {"0-5-2-3": 20}
    opts = dict(idea="country train beat", brain=brain, bpm=118, mood="happy",
                root=2, scale="major", length="loop8")
    auto = [E.make_plan(**opts, seed=i) for i in range(10)]
    assert any(p["progression"] == [0, 5, 2, 3] for p in auto)
    assert all("country_harmony" not in p["design"] for p in auto)
    turns = producer.shortlist(**opts, seed=513, progression="country_turn")
    assert all(p["progression"] == country.hook_changes("major", p["seed"], "train", 8) for p in turns)
    assert len({tuple(p["progression"][:4]) for p in turns}) == 3


@pytest.mark.parametrize("text,wanted,blocked", [
    ("no sixths or sevenths", None, {"6th", "6/9", "7th", "9th"}),
    ("avoid 6ths, 7ths and ninths", None, {"6th", "6/9", "7th", "9th", "add9"}),
    ("no major sevenths but use sixths", "6th", {"7th", "9th"}),
    ("no added ninths or suspended chords", None, {"add9", "sus2", "sus4"}),
    ("without any sixth chords, use sevenths", "7th", {"6th", "6/9"}),
])
def test_excluded_colors_do_not_return_in_the_shuffle_or_bridge(text, wanted, blocked):
    assert chord_palette.requests(text) == (wanted, blocked)
    p = E.make_plan("Western swing, "+text, seed=2360, length="auto_song", root=7, scale="major")
    assert not blocked.intersection(p["chord_qualities"])
    assert not blocked.intersection(E._reroll(p, "chords", None, 4316)["chord_qualities"])
    if {"6th", "7th"} <= blocked:
        assert not any(c.isdigit() for s in E.song_chords(p) for c in s)


@pytest.mark.parametrize("sound", ["live:grand", "live:steelgtr"])
def test_the_band_plays_the_sixth_and_both_sevenths_without_the_lead(sound):
    p = E.make_plan("Texas shuffle", seed=2360, progression="country_turn",
                    root=7, scale="major", length="loop8", sounds={"chords": sound})
    assert E.song_chords(p) == ("G", "C", "C", "G6", "G6", "Em", "Am7", "D7")
    p = dict(p, custom_sections=[["Hook", 8, 1., ["chords", "bass"]]])
    score = E.arrange(p)[0]
    assert not score["melody"] and not score["counter"]
    keys = score["chords"]
    played, _, _ = performance.perform(p, "chords", keys)
    for bar, pc in ((3, 4), (4, 4), (6, 7), (7, 0)):
        assert any(t//16 == bar and m % 12 == pc for t, d, m, v in keys)
        assert any((t+.35)//16 == bar and m % 12 == pc and d > .45 for t,d,m,*_ in played)
        if sound == "live:steelgtr":
            assert any(keys.fingers[t,m] >= 2 for t,d,m,v in keys if t//16 == bar and m % 12 == pc)


def test_piano_doublings_give_way_to_the_extension_in_quiet_sections():
    p = E.make_plan("western swing with piano chords and fiddle", seed=4318, root=8, scale="major",
                    length="auto_song", humanize=0, swing=.45)
    assert E.song_chords(p)[:4] == ("Ab6", "Ab", "Db", "Eb7")
    keys = E.arrange(p)[0]["chords"]
    for b, pitch in ((0, 5), (3, 1)):
        assert any(t//16 == b and m % 12 == pitch for t,d,m,v in keys)
    original = E.arrange(dict(p, design=dict(p["design"], harmony_performance=0)))[0]["chords"]
    assert not any(t < 16 and m % 12 == 5 for t,d,m,v in original)
    assert [t for t,d,m,v in keys] == [t for t,d,m,v in original]


def test_bassist_waits_for_the_suspension_to_resolve_in_the_vocal_answer():
    p = E.make_plan("country pop with a duet", seed=4332, progression="country_turn",
                    root=10, scale="major", length="auto_song", humanize=.74, swing=.05)
    assert E.song_chords(p)[45:47] == ("Bbsus4", "Bb")
    score = E.arrange(p)[0]
    assert [(t%16, m) for t,d,m,*_ in score["bass"] if t//16 == 45] == [(0,34), (8,29), (14,34)]
    assert any(t//16 == 45 and m == 63 and d > 7 for t,d,m,v in score["counter"])
    written = E.apply_note_edits(p, {"bass": [(0, 6., 34, 90, None), (8, 5., 38, 85, None)]})
    assert E.pattern_for_editing(written)["bass"] == written["bass"]


@pytest.mark.parametrize("idea", ["honky tonk shuffle instrumental", "western swing with piano chords and fiddle"])
def test_shuffle_downstrokes_stay_on_the_changes_when_the_hook_moves_up(idea):
    p = E.make_plan(idea, seed=4372, root=2, scale="minor", length="loop8",
                    humanize=.74, swing=.45, progression="country_turn")
    assert E.song_chords(p)[6] == "Am7"
    score = E.arrange(p)[0]
    phrase = [(t%16, m) for t,d,m,v in score["melody"] if t//16 == 6]
    assert phrase == [(0, 72), (4, 69), (6, 67), (10, 69)]
    assert any(t == 96 and d > 6 and m == 33 for t,d,m,*_ in score["bass"])
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == score


def test_swinging_ballad_guitar_releases_the_inner_third_before_the_piano_pickup():
    p = E.make_plan("country ballad with vocals", seed=4499, root=9, scale="major", length="auto_song",
                    humanize=.41, swing=.45, progression="country_turn")
    score = E.arrange(p)[0]
    def note(part, pitch):
        line, swing, _ = performance.perform(p, part, score[part])
        return next((E.D.apply_swing(t, swing), d) for t,d,m,*_ in line if t//16 == 1 and m == pitch)
    start, length = note("chords", 56)
    piano, _ = note("melody", 69)
    assert 19 < start < 20 and length > 2 and piano-.25 < start+length < piano
    assert E.song_chords(p)[1] == "E"
    assert len([n for n in score["chords"] if n[0]//16 == 1 and n[2] == 56]) == 2


def test_duet_holds_the_fourth_then_settles_onto_the_bassists_third_in_the_same_breath():
    p = E.make_plan("country pop with a duet", seed=4485, root=7, scale="minor", length="auto_song",
                    humanize=1., swing=.04, progression="country_turn")
    def reply(q):
        score = E.arrange(q)[0]
        parts = score["counter"]
        return [(t%16,d,m) for t,d,m,v in parts if t//16 == 37 and parts.roles[t,m] == "reply"]
    assert E.song_chords(p)[37] == "Bb"
    assert reply(p) == [(7., 2., 63), (9., 4.5, 62)]
    assert any(t == 37*16+8 and m == 38 for t,d,m,*_ in E.arrange(p)[0]["bass"])
    assert reply(E._reroll(p, "bass", None, 4118)) == reply(p)
    held = [(7.,3.25,63,94,"reply"), (10.25,3.25,62,89,"reply")]
    assert E.songcraft.vocal_approach(dict(p, edited_parts=["counter"]), held, {10,2,5}, 2) == held
    assert E.songcraft.vocal_approach(p, held, {10,3,5}, 2) == held


def test_ballad_singer_follows_the_new_fifth_without_rewriting_the_bass_or_the_run():
    p = E.make_plan("country ballad with vocals", seed=2419, length="auto_song", flow="auto")
    assert E.song_chords(p)[40:44] == ("Em", "F#m", "Bm", "A")
    def line(q):
        score = E.arrange(q)[0]
        return [(round(t%16, 5), d, m) for t, d, m, _ in score["counter"] if t//16 == 42]
    assert line(p) == [(6, 4.5, 66), (10.5, .69, 69), (11.19, 4.5, 66)]
    assert [(t%16, m) for t, d, m, *_ in E.arrange(p)[0]["bass"] if t//16 == 42] == [(0, 35), (8, 30)]
    assert line(E._reroll(p, "bass", None, 3083)) == line(p)
    assert line(E.deserialize_plan(E.serializable_plan(p))) == line(p)
    # Let a connected G descend into F# over the same two-beat pulse.
    held = [(6, 4.5, 67, 74, "lead"), (10.5, 4.5, 66, 83, "lead")]
    assert E.songcraft.vocal_approach(p, held, {11, 2, 6}, 5) == [
        (6, 2.75, 67, 74, "lead"), (8.75, 6.25, 66, 83, "lead")]
    for old in (dict(p, design=dict(p["design"], country_harmony=0)),
                dict(p, edited_parts=["counter"]), dict(p, edited_parts=["chords"])):
        assert E.songcraft.vocal_approach(old, held, {11, 2, 6}, 5) == held
    assert E.songcraft.vocal_approach(p, held, {11, 2, 7}, 5) == held


def test_minor_shuffle_has_diatonic_sevenths_and_no_major_sixth_on_the_tonic():
    prog = [0, 3, 6, 0, 5, 4, 0, 0]
    colors = country.shuffle_colors(prog, ["auto"]*8, (), minor=True)
    assert colors == ["7th", "7th", "auto", "auto", "auto", "7th", "auto", "auto"]
    for degree, color in zip(prog, colors):
        notes = theory.voice_chord(9, "minor", degree, "country", quality=color)
        assert {m % 12 for m in notes} <= set(theory.scale_notes(9, "minor"))
