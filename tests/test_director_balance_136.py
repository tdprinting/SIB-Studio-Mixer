"""Per-genre fader learning is explicit, bounded and independent of the score votes."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import (brain, director_balance as balance, director_moves,
                                     director_score, study_book, workstation)


def take(seed=None, **options):
    args = dict(idea="full song, dark piano over a deep 808", style="trap", director="auto")
    if seed is not None:
        args["seed"] = seed
    return workstation.compose(False, **dict(args, **options))[0]


def test_learn_then_apply_forget_and_reopen(tmp_path):
    path = str(tmp_path/"mem.json")
    memory = brain.BeatBrain(path)
    p = take(808)
    p["gains"].update(drums=.7, bass=1.25, fx=.03)
    snapshot = deepcopy(p)
    result = memory.rate(p, True, focus="mix")
    assert "bass" in result and "drums" in result and "fx" not in result
    assert p == snapshot and memory.data["ratings"] == 0
    assert not memory.data["history"]
    learned = balance.preferences(brain.BeatBrain(path), "trap")
    assert learned == {"drums": -30, "bass": 19}
    assert not balance.preferences(memory, "rnb")
    clean = take(704, brain=memory)
    assert "initial_mix" not in clean["director"]
    free = take(brain=memory)
    assert free["director"]["initial_mix"] == learned
    assert free["gains"]["drums"] == .71 and free["gains"]["bass"] == 1.24
    assert not balance.manual(free["gains"], free)
    explicit = take(brain=memory, part_gains={"drums": 1.})
    assert explicit["gains"]["drums"] == 1. and explicit["gains"]["bass"] == 1.24
    assert "initial_mix" not in take(brain=memory, style="rnb")["director"]
    assert take(brain=memory, director="classic")["gains"]["drums"] == 1.
    study_book.change(memory, "reset")
    assert balance.preferences(memory, "trap") == learned
    memory.rate(p, False, focus="mix")
    assert not balance.preferences(brain.BeatBrain(path), "trap")
    assert p == snapshot and memory.data["ratings"] == 0


def test_a_global_level_counts_but_monitoring_and_local_moves_do_not(tmp_path):
    book = brain.BeatBrain(str(tmp_path/"level.json"))
    p = take(713)
    q = director_moves.apply(p, "lower bass 2 dB in bars 1-8")
    with pytest.raises(ValueError, match="fader"):
        book.rate(q, True, focus="mix")
    q = director_moves.apply(q, "boost drums 2 dB")
    q["gains"]["bass"] = .15
    q["mixer"] = dict(muted=["bass"])
    book.rate(q, True, focus="mix")
    assert balance.preferences(book,"trap") == {"drums": 20}
    q["mixer"] = dict(solo=["drums"])
    with pytest.raises(ValueError, match="two instruments"):
        book.rate(q, True, focus="mix")
    assert balance.preferences(book, "trap") == {"drums": 20}


def test_failed_save_and_bad_data(tmp_path, monkeypatch):
    book = brain.BeatBrain(str(tmp_path/"level.json"))
    p = take(487)
    p["gains"]["melody"] = 1.35
    def fail():
        raise OSError("disk")
    monkeypatch.setattr(book, "save", fail)
    with pytest.raises(OSError):
        book.rate(p, True, focus="mix")
    assert not book.data["mix_preferences"]
    for bad in ([], "yes", {"bass": 31}, {"drums": False}, {"hat": 2}):
        with pytest.raises(ValueError):
            director_score.check(dict(p["director"], initial_mix=bad))
    assert not balance.clean({"bass": 400, "drums": "loud", "fx": 1})
