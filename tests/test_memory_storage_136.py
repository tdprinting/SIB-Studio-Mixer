"""One private library across reloads, failed writes and stale app windows."""
from copy import deepcopy
import json

import pytest

from sib_studio.core.beatgen import brain, study_book, variation


def study(tempo):
    return dict(style="trap", bpm=tempo, shape=dict(
        version=1, bars=[[6, 5, 5, 6, 0]]*24, sections=[[0, 8, 2, 1], [8, 16, 1, 0]]))


def test_a_late_history_save_cannot_replace_a_study_import(tmp_path, monkeypatch):
    path = tmp_path/"brain.json"
    old, active = brain.BeatBrain(path), brain.BeatBrain(path)
    assert study_book.change(active, "library", [study(i) for i in range(90, 111)], persist=True) == 21
    recorded = path.read_bytes()
    monkeypatch.setattr(variation, "signature", lambda _: dict(onsets=[0, 3], contour=[0, 1]))
    old.remember_song(dict(style="trap"))
    assert path.read_bytes() == recorded
    stale = brain.BeatBrain(path)
    before = deepcopy(stale.data)
    study_book.change(active, "save", study(142), persist=True)
    with pytest.raises(OSError, match="changed"):
        study_book.change(stale, "forget", persist=True)
    assert stale.data == before
    assert len(study_book.guides(brain.BeatBrain(path))) == 22
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("raw", [b'{"version":1,"guides":[', b'{"version":2}', b'[]'])
def test_corrupt_or_newer_data_survives_a_save(tmp_path, raw):
    path = tmp_path/"brain.json"
    path.write_bytes(raw)
    old = brain.BeatBrain(path)
    with pytest.raises(OSError, match="unchanged"):
        old.save()
    assert path.read_bytes() == raw


def test_missed_and_concurrent_writes_preserve_older_memory(tmp_path, monkeypatch):
    path = tmp_path/"brain.json"
    path.write_text('{"version":1,"ratings":9,"history":[]}', encoding="utf8")
    active = brain.BeatBrain(path)
    assert active.data["ratings"] == 9
    study_book.change(active, "save", study(100), persist=True)
    old = deepcopy(active.data)
    with brain._publishing(path):
        with pytest.raises(OSError):
            active.forget()
    assert active.data == old
    def fail(*args):
        raise OSError("full")
    monkeypatch.setattr(brain.os, "replace", fail)
    with pytest.raises(OSError, match="full"):
        active.learn_reference(dict(style="trap", grids=dict(kick=[.21]*16)))
    assert active.data == old == json.loads(path.read_bytes())
    assert list(tmp_path.iterdir()) == [path]


def test_worker_reload_never_uses_a_stale_file(monkeypatch):
    monkeypatch.setattr(brain, "brain_path", lambda: pytest.fail("worker touched desktop settings"))
    local = brain.BeatBrain(persist=False)
    assert study_book.change(local, "save", study(92), persist=True) == 1
    assert len(study_book.guides(local)) == 1
    assert not study_book.guides(brain.BeatBrain(persist=False))
