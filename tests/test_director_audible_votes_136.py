"""Honor muted and soloed mixer lanes consistently when learning a vote."""
from copy import deepcopy
import json

import pytest

from mobile import studio
from sib_studio.core.beatgen import brain, director_taste, engine, workstation


@pytest.fixture(scope="module")
def song():
    return workstation.compose(False, idea="Full dark piano trap song", style="trap",
                               director="auto", seed=518503, length="auto_song")[0]


@pytest.mark.parametrize("focus,mix", [
    ("groove", dict(solo=["melody"])), ("hook", dict(muted=["chords", "melody"])),
    ("space", dict(solo=["drums", "bass"])), ("song", dict(muted=list(engine.PARTS))),
])
def test_no_hidden_vote_and_no_partial_write(song, focus, mix, tmp_path, monkeypatch):
    p = dict(song, mixer=mix)
    memory = brain.BeatBrain(str(tmp_path/"example.json"))
    before = deepcopy(memory.data)
    monkeypatch.setattr(studio, "TMP", tmp_path)
    with pytest.raises(ValueError):
        memory.rate(p, True, focus=focus)
    assert memory.data == before
    req = dict(action="rate", plan=json.loads(json.dumps(engine.serializable_plan(p))),
               liked=False, focus=focus, memory=deepcopy(before))
    with pytest.raises(ValueError):
        studio.handle(req)
    assert req["memory"] == before and not list(tmp_path.glob("*.json"))


def test_active_sublanes_only_and_worker_parity(song, tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "TMP", tmp_path)
    for which, mix, faders, expected in (
        ("groove", dict(solo=["bass"]), {}, {"bass"}),
        ("hook", {}, {"melody": 0.}, {"pace"}),
        ("groove", {}, {"bass": 0.}, {"top", "push", "feet"}),
    ):
        p = dict(song, mixer=mix, gains=dict(song["gains"], **faders))
        before = deepcopy(p)
        book = brain.BeatBrain(str(tmp_path/(which+str(len(faders))+".json")))
        result = book.rate(p, True, focus=which)
        phone = studio.handle(dict(action="rate", focus=which, liked=True,
                                  plan=json.loads(json.dumps(engine.serializable_plan(p)))))
        assert set(director_taste.preferences(book, "trap")) == expected
        assert phone["memory"]["styles"] == book.data["styles"]
        assert phone["hints"] == result and p == before


@pytest.mark.parametrize("mode", ["auto", "classic"])
def test_whole_vote_retains_only_audible_instruments_and_rhythms(mode, tmp_path):
    plan = workstation.compose(False, idea="Full dark piano trap song", style="trap",
                               director=mode, seed=518503, length="auto_song")[0]
    book = brain.BeatBrain(str(tmp_path/"vote.json"))
    book.rate(dict(plan, mixer={"solo": ["drums", "bass"]}), True)
    assert set(book.data["sounds"]) == {"drums", "bass"}
    assert not book.data["progressions"] and not book.data["melody_steps"]
    assert not book.data["melody_rhythms"]
    if mode == "auto":
        assert set(director_taste.preferences(book, "trap")) <= set(director_taste._FAMILIES["groove"])
    prior = deepcopy(book.grids("trap"))
    book.rate(dict(plan, mixer={"solo": ["melody"]}), True)
    assert book.grids("trap") == prior
    assert set(book.data["sounds"]) == {"drums", "bass", "melody"}
