"""Distinct takes in one portable library each keep their own study number."""
from types import SimpleNamespace

import pytest

from mobile import studio
from sib_studio.core.beatgen import engine, study_book as book


@pytest.mark.parametrize("octaves", [(60, 72), (72, 60)])
def test_two_registers_round_trip_without_collapsing(monkeypatch, octaves):
    plan = dict(style="trap", bpm=90., root=0, scale="minor", length="auto_song",
                sounds={"melody": "synth:bell"})
    form = [("Verse", 4, .8, set(engine.PARTS)), ("Hook", 4, 1., set(engine.PARTS))]
    lines = {k: [] for k in engine.PARTS}
    monkeypatch.setattr(engine, "sections", lambda p: form)
    monkeypatch.setattr(engine, "arrange", lambda p: (lines, 8))
    pc = SimpleNamespace(data={})
    for pitch in octaves:
        lines["melody"] = [(4*i, 1.5, pitch+i%4, 84) for i in range(32)]
        assert book.change(pc, "take", plan) == 1
    rows = book.guides(pc)
    low, high = sorted(rows, key=lambda row: bool(row.get("upper_touch")))
    assert high == dict(low, upper_touch=True)
    payload = book.export_text(pc)
    result = studio.handle(dict(action="study", op="import", value=payload))
    assert result["added"] == 2 and result["memory"]["guides"] == rows
    copy = studio.handle(dict(action="study", op="export", memory=result["memory"]))["text"]
    assert book.import_text(copy) == rows
    for existing in rows:
        target = SimpleNamespace(data={"guides": [existing]})
        assert book.change(target, "import", copy) == 1
        assert book.change(target, "import", copy) == 0
        assert book.guides(target) == [existing, next(row for row in rows if row != existing)]
        options = {"director": "auto"}
        book.pin(options, target, 1, expected=existing)
        assert options["reference"] == existing
    revised = [dict(row, bass_touch=[1, 2]) for row in rows]
    incoming = book.export_text(SimpleNamespace(data={"guides": revised[::-1]}))
    assert book.change(pc, "import", incoming) == 2
    assert book.guides(pc) == revised
    assert book.change(pc, "import", copy) == 0


def test_full_library_single_upgrade_and_distinct_pair():
    shape = dict(version=1, bars=[[5, 3, 4, 6, 0]]*8, sections=[[0, 4, 1, 0], [4, 4, 2, 0]])
    rows = [dict(style="trap", bpm=90.+i, shape=shape) for i in range(48)]
    enriched = dict(rows[0], upper_touch=True)
    target = SimpleNamespace(data={"guides": rows})
    pair = book.export_text(SimpleNamespace(data={"guides": [enriched, rows[0]]}))
    with pytest.raises(ValueError, match="48"):
        book.change(target, "import", pair)
    assert book.guides(target) == rows
    single = book.export_text(SimpleNamespace(data={"guides": [enriched]}))
    assert book.change(target, "import", single) == 1
    assert book.change(target, "import", single) == 0
    assert book.guides(target) == [enriched, *rows[1:]]


@pytest.mark.parametrize("reverse", (False, True))
def test_overlapping_compatible_cards_use_free_slots_before_expanding(reverse):
    shape = dict(version=1, bars=[[5, 3, 4, 6, 0]]*8, sections=[[0, 4, 1, 0], [4, 4, 2, 0]])
    base = dict(style="trap", bpm=98., shape=shape)
    a = dict(base, upper_touch=True)
    b = dict(base, bass_touch=[2, 1])
    target = SimpleNamespace(data={"guides": [a, b]})
    shared = dict(b, upper_touch=True)
    only_a = dict(a, entry="ring")
    incoming = [shared, only_a]
    if reverse:
        incoming.reverse()
    payload = book.export_text(SimpleNamespace(data={"guides": incoming}))
    assert book.change(target, "import", payload) == 2
    assert book.guides(target) == [only_a, shared]
    assert book.change(target, "import", payload) == 0
