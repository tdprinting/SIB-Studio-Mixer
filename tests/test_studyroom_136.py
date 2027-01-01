"""A numbered study identifies measurements even if two descriptions match."""
import json
from copy import deepcopy

import pytest

from mobile import studio
from sib_studio.core.beatgen import brain, study_book as book


def source(variant=0):
    data = dict(style="trap", bpm=120, half=True, root=4, scale="minor",
                uncertain_key=True, music={"pace": "pair"},
                grids={"kick": [.9, 0, 0, .4, 0, 0, .7, 0, 0, 0, .5, 0, 0, 0, 0, 0],
                       "hat": [.4, 0]*8},
                hat_groups=[[2, 2, 3, 4], [12, 2, 6, 2]],
                shape=dict(version=1, bars=[[5, 4, 3, 2, 0] for _ in range(32)],
                           sections=[[0, 4, 0, 0], [4, 8, 2, 1], [12, 8, 1, 0],
                                     [20, 8, 2, 1], [28, 4, 4, 0]]),
                title="private title", audio="private audio", path="private filename")
    data["shape"]["bars"][-1][2] = variant
    return data


def store(tmp_path):
    record = brain.BeatBrain(str(tmp_path/"memory.json"))
    record.data.update(ratings=8, history=[{"style": "trap"}], recent_songs={"trap": [{}]})
    book.change(record, "library", [source(i) for i in range(3)])
    return record


def test_study_preview_describes_the_measurement_only():
    original = source()
    row = deepcopy(original)
    text = book.preview(row)
    assert row == original
    assert text.startswith("32 bars (~1:04) · Intro 4 → Hook 8 → Verse 8")
    assert all(word in text for word in ("Half-time", "kick", "Busy hats", "Triplets",
                                         "6-hit rolls", "Two chords", "E minor (uncertain)"))
    assert "private" not in text and len(text) <= 190
    assert text == book.preview(book.one(row))


def test_preview_never_invents_rolls_or_keys():
    row = dict(style="trap", bpm=40, shape=dict(version=1,
               bars=[[1, 2, 3, 4, 0]]*256, sections=[[4*i, 4, 1, 1] for i in range(64)]))
    text = book.preview(row)
    assert "256 bars (~25:36)" in text and "Groove only" in text and len(text) < 100
    assert not any(k in text for k in ("key", "chord", "hats", "kick", "roll"))
    row.update(grids={"hat": [.7]*16}, uncertain_key=True)
    text = book.preview(row)
    assert "Key uncertain" in text and "roll" not in text and "Triplets" not in text
    row.update(hat_groups=[[0, 1, 2, 2], [12, 1, 2, 2]])
    assert book.preview(row).count("Doubles") == 1
    row.update(hat_groups=[[0, 1, 99, 2]])
    assert "Doubles" not in book.preview(row)


def test_forget_only_the_selected_study_and_preserve_history(tmp_path):
    record = store(tmp_path)
    before = deepcopy(record.data)
    a, b, c = book.guides(record)
    assert a != b != c and book.preview(a) == book.preview(b) == book.preview(c)
    book.change(record, "remove", dict(number=2, expected=b), persist=True)
    assert record.data == {**before, "guides": [a, c]}
    assert book.guides(brain.BeatBrain(record.path)) == [a, c]
    book.change(record, "remove", dict(number=1, expected=a), persist=True)
    assert book.guides(record) == [c]
    book.change(record, "remove", dict(number=1, expected=c), persist=True)
    assert "guides" not in record.data and record.data["ratings"] == 8
    book.change(record, "library", [b])
    book.change(record, "reset")
    assert book.guides(record) == [b] and not record.data["ratings"]


def test_deleted_number_cannot_target_the_next_study(tmp_path, monkeypatch):
    record = store(tmp_path)
    a, b, c = book.guides(record)
    book.change(record, "remove", dict(number=1, expected=a))
    snapshot = deepcopy(record.data)
    options = dict(director="auto", seed=15)
    with pytest.raises(ValueError, match="changed"):
        book.pin(options, record, 2, expected=b)
    assert options == dict(director="auto", seed=15)
    for selection in (None, 1, {}, {"number": 2}, {"number": 2, "expected": b},
                      *[dict(number=n, expected=b) for n in (True, False, "1", 1., 0, -1, 3)]):
        with pytest.raises(ValueError):
            book.change(record, "remove", selection)
        assert record.data == snapshot

    def fail():
        raise OSError("read only")
    monkeypatch.setattr(record, "save", fail)
    with pytest.raises(OSError):
        book.change(record, "remove", dict(number=1, expected=b), persist=True)
    assert record.data == snapshot
    book.pin(options, record, 2)
    assert options["reference"] == c


def test_phone_study_preview_reset_removal_and_pinning(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "TMP", tmp_path)
    record = store(tmp_path)
    a, b, c = book.guides(record)
    payload = book.export_text(record)

    def action(op, memory=None, value=None):
        raw = json.dumps(dict(action="study", op=op, memory=memory, value=value))
        return json.loads(studio.run(raw))

    result = action("import", value=payload)
    assert result["studyCards"] == [book.preview(g) for g in (a, b, c)]
    memory = result["memory"]
    memory["ratings"] = 4
    assert action("preview", memory) == dict(studyCards=result["studyCards"])
    assert action("export", memory) == dict(text=payload)
    changed = action("remove", memory, dict(number=2, expected=b))
    assert changed["memory"]["guides"] == [a, c]
    assert changed["memory"]["ratings"] == 4 and len(changed["studyCards"]) == 2
    with pytest.raises(ValueError, match="changed"):
        action("remove", changed["memory"], dict(number=2, expected=b))
    reset = action("reset", changed["memory"])
    assert reset["studyCards"] == changed["studyCards"] and not reset["memory"]["ratings"]
    assert action("forget", reset["memory"])["studyCards"] == []
    received = []
    monkeypatch.setattr(studio.workstation, "compose", lambda takes, **opts: received.append(opts) or [])
    record.load_data(changed["memory"])
    req = dict(options=dict(director="auto", seed=42), study=2, studyExpected=b)
    with pytest.raises(ValueError, match="changed"):
        studio.compose(req, record)
    assert not received
    studio.compose({**req, "studyExpected": c}, record)
    assert received[0]["reference"] == c and received[0]["brain"] is None
    assert received[0]["seed"] == 42
