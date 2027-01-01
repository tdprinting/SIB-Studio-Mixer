"""One local lesson from a three-take comparison, on either device."""
from copy import deepcopy
import json

import pytest

from mobile import studio
from sib_studio.core.beatgen import brain, director, director_lessons as lessons
from sib_studio.core.beatgen import director_taste as taste, engine, workstation


@pytest.fixture(scope="module")
def band():
    return workstation.compose(True, director="auto", seed=84721, idea="", style="trap", length="auto_song")


@pytest.fixture
def book(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "TMP", tmp_path)
    return brain.BeatBrain(str(tmp_path/"preferences.json"))


def test_teach_mixed_picks_and_undo_on_either_device(band, book):
    plans = [dict(item, title="PRIVATE TITLE", idea="PRIVATE BRIEF") for item in band]
    start, untouched = deepcopy(book.data), deepcopy(plans)
    req = dict(action="lesson", plans=json.loads(json.dumps([engine.serializable_plan(p) for p in plans])))
    form = lessons.review(plans, book)
    assert {row["key"] for row in form["rows"]} == {"groove", "hook", "space", "players"}
    assert studio.handle(dict(req, op="preview")) == {"form": form}
    picks = dict(groove=0, hook=2, players=1)
    phone = studio.handle(dict(req, op="learn", expected=form, picks=picks))
    after = lessons.teach(plans, book, picks, form, persist=True)
    assert after["undo"] and after["count"] == 1
    assert phone == dict(memory=book.data, form=after, hints=book.leanings("trap"))
    assert book.leanings("trap") and "PRIVATE" not in json.dumps(book.data)
    assert not book.leanings("country")
    assert set(taste.preferences(book, "trap")).isdisjoint({"verse", "lift"})
    assert brain.BeatBrain(book.path).data == book.data
    assert lessons.review(plans, book) == after
    result = studio.handle(dict(req, op="undo", expected=after, memory=phone["memory"]))
    assert lessons.teach(plans, book, {}, after, undo=True, persist=True) == form
    assert start == book.data == brain.BeatBrain(book.path).data == result["memory"]
    assert untouched == plans


def test_different_gear_only_tilts_the_open_audition(band, book):
    # A change in taste must make it all the way to the director's ranking.
    plan = band[0]
    preview = taste.played(plan)
    def score(memory, seed=None):
        s = director.Session("auto", dict(brain=memory, seed=seed))
        return s.match(plan, (1, .4, .4), preview)
    before = score(book)
    lessons.teach(band, book, {"players": 0}, lessons.review(band, book))
    assert score(book) > before
    assert score(book, seed=12345) == before
    assert score(None) == before
    assert lessons.affinity(book, plan, {}) == 0
    assert any(lessons.affinity(book, p, taste.played(p)[0]) < 0 for p in band[1:])
    assert not taste.preferences(book, "trap")


def test_solo_mute_and_silent_fader_are_not_comparisons(band, book):
    for mix in [dict(mixer={"solo": ["drums"]}), dict(mixer={"muted": ["bass", "chords", "melody", "counter"]}),
                dict(gains={"bass": 0., "melody": 0., "counter": 0., "chords": 0.})]:
        plans = [dict(p, **mix) for p in band]
        form = lessons.review(plans, book)
        assert {r["key"] for r in form["rows"]} == {"groove", "players"}
        assert "bass notes" not in str(form) and "lead ·" not in str(form)
        assert "kit ·" in str(form)
    assert not lessons.review([band[0]]*3, book)["rows"]
    assert not lessons.review([dict(p, mixer={"muted": list(engine.PARTS)}) for p in band], book)["rows"]


@pytest.mark.parametrize("picks", [{}, {"mix": 1}, {"hook": -1}, {"hook": 3}, {"groove": True}, {"hook": "1"}])
def test_bad_vote_is_atomic(band, book, picks):
    old = deepcopy(book.data)
    with pytest.raises(ValueError):
        lessons.teach(band, book, picks, lessons.review(band, book))
    assert book.data == old


def test_stale_comparisons_and_failed_writes_are_harmless(band, book, monkeypatch):
    with pytest.raises(ValueError):
        lessons.review(band[:2], book)
    with pytest.raises(ValueError):
        lessons.review([*band[:2], dict(band[2], style="country")], book)
    first = lessons.review(band, book)
    second = lessons.teach(band, book, {"hook": 1}, first)
    saved = deepcopy(book.data)
    with pytest.raises(ValueError, match="changed"):
        lessons.teach(band, book, {"groove": 2}, first)
    with pytest.raises(ValueError, match="changed"):
        lessons.teach(list(reversed(band)), book, {}, second, undo=True)
    def fail():
        raise OSError("disk")
    with monkeypatch.context() as stub:
        stub.setattr(book, "save", fail)
        with pytest.raises(OSError):
            lessons.teach(band, book, {}, second, undo=True, persist=True)
    assert book.data == saved
    book.rate(band[0], True, focus="hook")
    assert not lessons.review(band, book)["undo"]
    with pytest.raises(ValueError):
        lessons.teach(band, book, {}, second, undo=True)
    assert book.data["ratings"] == 2


def test_comparison_counts_are_bounded_and_shared_alternatives_count_once(band, book):
    plans = [band[0], band[2], band[2]]
    for n in range(8):
        lessons.teach(plans, book, {"players": 0}, lessons.review(plans, book))
        for choices in book.style_stats("trap")["taste"]["players"].values():
            assert sorted(choices.values()) == [-n-1, n+1]
    with pytest.raises(ValueError, match="full strength"):
        lessons.teach(plans, book, {"players": 0}, lessons.review(plans, book))
    assert book.data["ratings"] == 8
