"""Batch editing, shared scopes and one-step undo in the two editors."""
from copy import deepcopy
import json

import numpy as np
import pytest

from mobile import studio
from sib_studio.core.beatgen import compare, director_commands as cmd, director_moves as desk, engine, workstation


@pytest.fixture(scope="module")
def song():
    return workstation.compose(False, director="auto", idea="full song, grand piano lead, clean electric guitar answers",
                               style="trap", length="auto_song", seed=143)[0]


@pytest.mark.parametrize("text", [
    "mute hats and lower chords 2 dB in verse 1",
    "Verse 1, mute hats and lower chords by 2 dB",
    "Please mute hats in verse 1, then lower chords 2 dB",
    "mute hats in verse 1; lower chords 2 dB in verse 1",
    "mute hats in verse 1, lower chords 2 dB in verse 1",
])
def test_shared_scope_and_one_undo(song, text):
    original = deepcopy(song)
    after, info = desk.propose(song, text)
    book = after["directions"]
    assert song == original and info["auditions"]
    assert book["moves"][0]["windows"] == book["moves"][1]["windows"]
    assert book["moves"][0]["lane"] == "hat"
    assert book["moves"][1]["amount"] == -2
    assert len(desk.inspect(after)["history"]) == 1
    assert desk.apply(after, "undo") == original


def test_previously_unsupported_pair_is_one_explicit_reviewable_request(song):
    after, info = desk.propose(song, "mute bass and raise piano")
    assert "Mute bass" in info["detail"] and "+2 dB" in info["detail"]
    assert not engine.arrange(after)[0]["bass"]
    assert desk.apply(after, "undo") == song


def test_keep_the_and_in_beats_and_musical_phrases():
    for value in ["place snare on 2 and 4 in bar 9", "lock kick and bass", "call and response"]:
        assert cmd.clauses(value) == [value]


def test_reopen_on_phone_and_undo_one_request_at_a_time(song):
    first = desk.apply(song, "lower bass 1 dB")
    request = "filter chords in the first hook, lower drums 2 dB in verse 1 and lift the last chorus"
    second, info = desk.propose(first, request)
    assert len(info["auditions"]) == 3
    assert studio.edit(first, {"directionEdit":request}) == second
    assert studio.handle(dict(action="inspect", plan=engine.serializable_plan(first),
                              checkDirection=request))["proposal"] == info
    third = desk.apply(second, "raise bass 1 dB")
    fourth = desk.apply(third, "lower chords 1 dB and lower bass 1 dB")
    loaded = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(fourth))))
    assert engine.arrange(loaded) == engine.arrange(fourth)
    assert len(desk.inspect(loaded)["history"]) == 4
    loaded["title"] = "Mine"
    for expected in (third, second, first, song):
        loaded = studio.edit(loaded, {"directionEdit":"undo"})
        assert expected.get("directions") == loaded.get("directions")
        assert loaded["title"] == "Mine"


@pytest.mark.parametrize("words", [
    "lower bass 3 db and undo", "mute hats and turn down unicorn",
    "lower drums 11 dB and lower drums 10 dB",
    "lower drums 2 dB in verse 1 and lower bass and lower chords in the hook",
    "lower drums, lower bass, lower chords, mute hats", "raise bass then ",
    "lower drums and place kick on 1 and 3",
])
def test_no_partial_change(song, words):
    take = deepcopy(song)
    with pytest.raises(ValueError):
        desk.propose(take, words)
    assert take == song


def test_audition_covers_each_phrase_once(song, monkeypatch):
    points = []
    def play(plans, at, sr, **kwargs):
        points.append(at)
        assert len(plans) == 2 and "directions" in plans[1]
        kwargs["progress"]("done", 1.)
        return [np.full((sr, 2), i+1., dtype=np.float32) for i in range(2)]
    monkeypatch.setattr(compare, "render", play)
    progress = []
    request = "lower drums in verse 1, mute hats in verse 1 and raise bass in last hook"
    out = desk.audition(song, request, sr=8000, progress=lambda msg, f: progress.append(f))
    assert 2 <= len(points) <= 3
    assert len(out) == (8000*2+3520)*len(points)+7040*(len(points)-1)
    assert progress == sorted(progress) and progress[-1] == 1.
    with pytest.raises(InterruptedError):
        desk.audition(song, request, cancel=lambda: True)


@pytest.mark.parametrize("bad", [[[]], [0], [[False,2,5]], [[0,1]], [[1,0,1]], [[0,1,256]], [[0,1,3],[0,1,3]]])
def test_restored_undo_boundaries_are_checked(song, bad):
    p = desk.apply(song, "lower bass and lower chords")
    with pytest.raises(ValueError):
        desk.check(dict(p["directions"], batches=bad))
