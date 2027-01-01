"""A returning rhythm without retaining the pitches or the source audio."""
from copy import deepcopy
import json

import numpy as np
import pytest

from mobile import studio
from sib_studio.core.beatgen import (brain, director_moves, director_score, engine,
                                     reference_music, reference_recall as recall,
                                     study_book, take_study, workstation)


def guide():
    return dict(style="trap", bpm=120, root=7, scale="minor", intro=[4, 3, 2, 2],
                shape=dict(version=1, bars=[[0, 1, 1, 2, 2]]*4+[[6, 5, 5, 6, 0]]*20,
                           sections=[[0, 4, 0, 0], [4, 8, 2, 1], [12, 8, 1, 0], [20, 4, 3, 0]]),
                staging=dict(version=1, kind="handoff", cues=[[0, 4, "keys"], [4, 4, "stabs"]]),
                recall=[4, 6, 8, 12, 16, 20])


def take(extra=""):
    return workstation.compose(False, idea="Full rap beat with jazz piano. "+extra, director="pulse",
                               palette="session", length="auto_song", reference=guide(), seed=54387,
                               sounds=dict(melody="live:grand", chords="live:stage73"))[0]


def test_recognize_a_two_bar_return_under_broadband_hits():
    sr = 22050
    # The same timbre and same pitches are also heard out of order in other
    # passages. Only a return in time should count. Do not save the tune.
    rng = np.random.default_rng(1901)
    x = np.zeros(48*sr, np.float32)
    t = np.arange(round(.20*sr))/sr
    harmony = [392, 466, 587, 392, 698, 587, 523, 466]
    for b in range(0, 24, 2):
        for j, step in enumerate((0, 4, 10, 14, 16, 21, 24, 30)):
            pitch = harmony[j] if b in (0, 4, 12, 20) else harmony[7-j]
            at = round(sr*(2*b+step*.125))
            x[at:at+len(t)] += np.sin(t*pitch*2*np.pi)*np.exp(-8*t)
        if b >= 4:
            for a in (0., .5, 1.5, 2., 3.5):
                at = round(sr*(2*b+a))
                x[at:at+len(t)] += rng.normal(0, .47, len(t))*np.exp(-38*t)
    found = []
    reference_music.analyse(x, dict(bpm=120, offset=0.), guide()["shape"], 0., returns=found)
    assert found == [4, 12, 20]
    shape = guide()["shape"]
    assert not recall.matches(np.ones((24, 16, 4)), shape)
    assert not recall.matches(np.zeros((24, 16, 4)), shape)
    shape["bars"][0][1] = 4
    assert not recall.matches(rng.random((24, 16, 4)), shape)


def test_restudy_measures_the_actual_parts():
    rows = [dict(melody=[], chords=[], counter=[]) for _ in range(24)]
    for j in (0, 4, 12, 20):
        for b in (j, j+1):
            rows[b]["chords"] = [(0, 4, 79, 4., True), (6, 7, 85, 2., True), (12, 11, 71, 2., True)]
    assert recall.from_score(rows, guide()["shape"]) == [4, 12, 20]
    for b in (4, 5):
        rows[b]["chords"] = []
    assert recall.from_score(rows, guide()["shape"]) == [12, 20]


@pytest.mark.parametrize("bad", [[4, 4], [4, 5], [4, 3], [False], [23], [2.], [0], [], "4,12", None, {}])
def test_malformed_returns_rejected(bad):
    assert not recall.valid(bad, 24)
    assert "recall" not in study_book.one(dict(guide(), recall=bad))
    with pytest.raises(ValueError):
        director_score.check(dict(take()["director"], recall=bad))


def test_audible_study_updates_in_place_and_plays_on_both_platforms(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "TMP", tmp_path)
    new = guide()
    before = deepcopy(new)
    before.pop("recall")
    b = brain.BeatBrain(str(tmp_path/"user.json"))
    assert study_book.change(b, "save", before) == 1
    fresh = brain.BeatBrain(str(tmp_path/"other.json"))
    study_book.change(fresh, "save", new)
    payload = study_book.export_text(fresh)
    assert study_book.change(b, "import", payload) == 1 and study_book.change(b, "import", payload) == 0
    assert len(study_book.guides(b)) == 1
    g = study_book.guides(b)[0]
    assert g["recall"] == new["recall"] and "Returning opening phrase" in study_book.preview(g)
    opts = dict(idea="Full rap beat with jazz piano. Grand piano lead and Stage 73 chords.",
                director="pulse", palette="session", seed=54387)
    phone, = studio.compose(dict(options=opts, study=1, studyExpected=g), b)
    study_book.pin(opts, b, 1)
    desktop, = workstation.compose(False, **opts)
    assert desktop["director"]["recall"] == phone["director"]["recall"] == [4, 8, 12, 16, 20]
    assert engine.arrange(desktop) == engine.arrange(phone)


def test_original_pulse_and_all_other_bars_are_preserved():
    p = take()
    straight = deepcopy(p)
    places = straight["director"].pop("recall")
    original = engine.arrange(straight)[0]
    played = engine.arrange(p)[0]
    assert played == engine.arrange(engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(p)))))[0]
    assert original != played
    for k in engine.PARTS:
        if k in ("drums", "bass", "counter", "melody"):
            assert played[k] == original[k]
        else:
            def other(notes):
                return [n for n in notes if not any(x*16 <= n[0] < (x+2)*16 for x in places)]
            assert other(played[k]) == other(original[k])
    assert not any(64 <= n[0] < 192 for n in engine.arrange(
        director_moves.apply(p, "Mute chords in first hook"))[0]["chords"])
    assert not engine.voices.active(p)
    assert "recall" not in take("No repeats.")["director"]
    assert "recall" not in take("Keep the melody.")["director"]
    assert "recall" not in take("Don't bring back the intro.")["director"]
    assert "return_cuts" not in p["director"]
    with pytest.raises(ValueError):
        director_score.check(dict(p["director"], return_cuts=[[20, 2]]))
    assert "shape" in take_study.read(p)


@pytest.mark.parametrize("offset,band", [(0, "grand piano lead, Stage 73 chords"),
                                          (1, "Vibraphone lead"), (7, "Picked clean guitar lead")])
def test_bring_back_the_intro_in_a_new_song_without_a_study(offset, band):
    plan, = workstation.compose(False, idea=f"Full rap beat, {band}. Bring back the intro.",
                                director="auto", palette="session", length="auto_song", seed=54387+offset)
    straight = deepcopy(plan)
    slots = straight["director"].pop("recall")
    before, n = engine.arrange(straight)
    after, size = engine.arrange(plan)
    assert n == size and slots and before != after
    assert before["drums"] == after["drums"] and before["bass"] == after["bass"]
    assert all(a+4 <= b for a, b in zip(slots, slots[1:]))
    assert all(0 < pos < n-1 for pos in slots)
