"""Regression tests for real note handoffs, manual takes and independent rerolls."""
from copy import deepcopy
from itertools import pairwise
import random

import pytest

from sib_studio.core.beatgen import (
    arrangement, drums, engine as E, performance, refrain, singing, songcraft,
)


def test_delayed_backing_singer_never_doubles_a_vowel():
    p = E.make_plan("hard trap beat with a sung hook", seed=92111, length="auto_song", flow="auto")
    bar = arrangement.Bar("Bridge", 0, 6, 8, False, False, .52, 16)
    phrase = [(0, 7., 75, 84, "lead"), (1.386, 5.334, 70, 54, "low"),
              (7, 3.8, 70, 88, "lead"), (7., 3.648, 65, 56, "low")]
    for q in (p, songcraft.change(p, "hook_dynamics", False), songcraft.change(p, "studio_depth", False)):
        assert refrain.color(q, bar, list(phrase), {10, 2, 5}) == phrase
    # A completely free passing note may still be harmonized.
    response = [phrase[0], *phrase[2:]]
    assert len(refrain.color(p, bar, response, {10, 2, 5})) == 4
    events = E.arrange(p)[0]["counter"]
    for role in ("low", "high", "lead"):
        notes = [n for n in singing.perform(p, events)[0] if n[-1] == role]
        assert all(a[0]+a[1] <= b[0]+.0001 for a,b in pairwise(notes))


def test_swung_chops_and_passing_vowels_keep_their_onset_and_space():
    p = E.make_plan("psychedelic trap with vocal chops", seed=21, bpm=154,
                    length="loop", swing=.44, humanize=.85)
    score = singing.Score()
    score.place([(1., .8, 62, 77, "cut"), (2., .85, 62, 81, "cut"),
                 (5., 1., 68, 86, "lead"), (6., 6., 66, 82, "lead")], 0, 16)
    notes, sw, _ = performance.perform(p, "counter", score)
    assert sw == 0 and notes[0][0] == pytest.approx(1.44)
    assert all(d*15/p["bpm"] >= .047 for t,d,*_ in notes)
    assert all(a[0]+a[1] <= b[0]+.0001 for a,b in pairwise(notes))
    assert notes[0][0]+notes[0][1] < 2
    edited = dict(p, edited_parts=["counter"])
    legacy = songcraft.change(edited, "studio_depth", False)
    assert singing.perform(edited, score) == singing.perform(legacy, score)


def test_bowed_hook_after_a_mute_keeps_its_first_note_and_a_clean_break():
    p = E.make_plan("hazy trap beat with prism pluck and strings", seed=92127, bpm=164, flow="late",
                    swing=.44, humanize=.94, transitions={"hook_drop_beats": 1.5}, custom_sections=[
                        ["Verse", 2, .7, ["chords"]], ["Hook", 8, 1., E.PARTS],
                        ["Bridge", 2, .7, ["bass"]], ["Hook", 8, 1., E.PARTS]])
    assert p["sounds"]["chords"] == "live:strings"
    notes = [(16., 10., 59, 85), (32., 15.75, 60, 76), (192., 15.75, 60, 76)]
    played, sw, _ = performance.perform(p, "chords", notes)
    assert sw == 0 and sum(played[0][:2]) <= 26
    assert played[1][0] >= 32 and played[2][0] >= 192
    assert min(n[1] for n in played[1:]) > 14
    assert "chords" in E.performance_changes(p, dict(p, transitions={"hook_drop_beats": 0}))


@pytest.mark.parametrize("sid", ("live:harp", "live:vibes", "synth:prism", "synth:tapekeys"))
def test_sustained_lead_releases_before_a_swung_semitone(sid):
    p = E.make_plan("atmospheric rap beat", flow="float", seed=441, swing=.44, bpm=144,
                    humanize=.77, length="loop", sounds={"melody":sid})
    notes = [(1, 2.35, 60, 88), (2., 4., 61, 75), (5., 3., 61, 81)]
    take, swing, _ = performance.perform(p, "melody", notes)
    played = [(drums.apply_swing(t, swing), d) for t,d,*_ in take]
    assert all(t+d < u for (t,d),(u,_) in pairwise(played))
    assert performance.perform(dict(p, edited_parts=["melody"]), "melody", notes)[0] == notes


@pytest.mark.parametrize("idea", ("country instrumental with fiddle and acoustic guitar",
                                  "psychedelic trap with a sung hook", "late night rap beat"))
def test_piano_roll_holds_across_bars_and_survives_chord_rewrites(idea, monkeypatch, tmp_path):
    plan = E.make_plan(idea, seed=13418, length="auto_song", flow="auto",
                       custom_sections=[["Intro", 2, .4, E.PARTS], ["Verse", 4, .8, E.PARTS],
                                        ["Hook", 8, 1., E.PARTS]], transitions={"hook_drop_beats": 1})
    shifted = E.T.set_octaves(plan, {"melody":1, "chords":1})
    original = deepcopy(shifted)
    edited = {"melody":[(14, 5., 82, 81), (60, 4., 80, 63)], "bass":[(14, 7., 37, 91, None)],
              "counter":[(14, 4., 58, 72)]}
    p = E.apply_note_edits(shifted, edited)
    assert shifted == original and p["octaves"] == {"chords":1}
    assert set(edited) <= E.performance_changes(shifted, p)
    monkeypatch.setattr(random, "randrange", lambda *args: 47776)
    change = E.reroll(p, "chords")
    E.save_plan_json(change, tmp_path/"song.sibbeat.json")
    for take in (p, change, E.load_plan_json(tmp_path/"song.sibbeat.json"), E.update_chord_bar(p, 1, 4)):
        events, _ = E.arrange(take)
        for part, notes in edited.items():
            assert events[part][0] == notes[0]
            assert all(n[0] < 92 or n[0] >= 96 for n in events[part])
            assert [n for n in events[part] if n[0] >= 96] == [(96+t,*a) for t,*a in notes]
    # Applying the same edit in a pre-1.29 song recalls its earlier one-bar gates.
    legacy = dict(p, design={k:v for k,v in p["design"].items() if k!="piano_roll"})
    assert E.arrange(legacy)[0]["bass"][0][1] == 2


def test_train_drum_reroll_retries_a_duplicate_and_keeps_the_bass_choice(monkeypatch):
    p = E.make_plan("country train beat with banjo and harmonica", seed=92118,
                    length="auto_song", flow="auto")
    p = dict(p, rhythm=dict(p["rhythm"], bass_seed=80818))
    before = deepcopy(p)
    monkeypatch.setattr(random, "randrange", lambda *args: p["seed"])
    q = E.reroll(p, "drums")
    assert q["seed"] != p["seed"] and q["rhythm"]["bass_seed"] == 80818
    assert q["sounds"] == p["sounds"] and E.sections(p) == E.sections(q)
    assert p == before
    assert ([n[:2] for n in E.arrange(q)[0]["drums"]] !=
            [n[:2] for n in E.arrange(p)[0]["drums"]])


def test_hook_grid_and_sung_performance_survive_a_new_bass_take(monkeypatch):
    p = E.make_plan("psychedelic trap song with a sung hook", seed=4352, flow="late")
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[6]["perc"][3].update(on=True, vel=105, div=2)
    p = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    monkeypatch.setattr(random, "randrange", lambda *args: 18817)
    q = E.reroll(p, "bass")
    assert q["rhythm"]["hook_edits"] == p["rhythm"]["hook_edits"]
    a, b = E.arrange(p)[0], E.arrange(q)[0]
    assert set(E.score_changes(a, b)) == {"bass"}
    assert singing.perform(p, a["counter"]) == singing.perform(q, b["counter"])


@pytest.mark.parametrize("sound", ["live:harp", "live:grand", "live:clean", "live:pedalsteel",
                                   "live:solo", "live:harmonica"])
@pytest.mark.parametrize("part", ["melody", "counter"])
def test_an_earlier_fill_cannot_change_touch_after_two_bars_of_rests(sound, part):
    p = E.make_plan("country instrumental", seed=4761, humanize=.72, swing=.38,
                    length="loop8", sounds={part:sound})
    assert p["design"]["bar_expression"] == 1
    first = [(1., 2.8, 64, 82), (5., 1.6, 66, 80)]
    fill = [(9., 1.6, 65, 84), (11., 1.6, 67, 86), (14., 1.7, 70, 81)]
    phrase = [(64., 4.93, 69, 83), (69., 2.6, 65, 78), (74., 5., 71, 81),
              (80., 4., 70, 87), (86., 8., 66, 90)]

    def hear(plan, notes):
        played = performance.perform(plan, part, notes+phrase)[0]
        assert len(played) == len(notes)+len(phrase)
        return played[-len(phrase):]

    assert hear(p,first) == hear(p,first+fill)
    assert hear(p,first) == hear(E.deserialize_plan(E.serializable_plan(p)),first)
    legacy = dict(p,design={k:v for k,v in p["design"].items() if k!="bar_expression"})
    assert hear(legacy,first) != hear(legacy,first+fill)
    assert E.performance_changes(legacy,p) == {"melody","counter"}
    for plan in (legacy, p):
        assert hear(dict(plan,edited_parts=[part]),first) == phrase


def test_mallet_pickups_keep_the_same_damper_decision_many_bars_later():
    p = E.make_plan("R&B instrumental with a harp, 4-bar pre-hook, build into the hook",
                    seed=4761, root=7, scale="dorian", swing=.1, humanize=.5, length="auto_song",
                    flow="auto", density="full", transitions={"hook_drop_beats":1.})
    q = songcraft.change(p, "pre_hook_theme", False)
    before, after = [E.arrange(plan)[0] for plan in (q,p)]
    assert before["melody"] != after["melody"]
    for key in ("melody", "chords"):
        def line(score):
            return [n for n in performance.ringing_line(p,key,score[key]) if n[0]>=48*16]
        assert line(before) == line(after) and line(after)
