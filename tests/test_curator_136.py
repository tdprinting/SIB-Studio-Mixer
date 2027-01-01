"""Offline study matching with synthetic profiles, no settings, audio or device I/O."""
from copy import deepcopy
import json

import pytest

from sib_studio.core.beatgen import director, director_memory as memory, director_taste as taste
from sib_studio.core.beatgen import engine, producer, study_book, workstation


class Library:
    def __init__(self, rows, votes=None, recent=()):
        self.data = {"guides": memory.library(rows)}
        self.votes = votes or {}
        self.recent = list(recent)

    def style_stats(self, style):
        return {"taste": {"performance": self.votes}} if style == "trap" else {}

    def recent_songs(self, style):
        return self.recent


def example(bpm=136, *, half=True, style="trap", pace="pair", figure="skip",
            story="handoff", busy=False, sparse=False, hook_first=False):
    back = (8,) if half else (4, 12)
    kicks = (0, 3, 6, 10, 13, 14) if busy else (0, 4)
    grids = {key: [float(i in row) for i in range(16)] for key,row in (
        ("kick", kicks), ("hat", range(0, 16, 2) if busy else (0, 10)),
        ("snare", back), ("clap", back))}
    verse = [5, 3 if sparse else 7, 3, 3 if sparse else 6, 0]
    hook = [7, 7, 7, 7, 0]
    a, b = (2, 1) if hook_first else (1, 2)
    bars = [hook if r == 2 else verse for r in (a,b,2) for _ in range(8)]
    return dict(style=style, bpm=bpm, half=half, grids=grids, figure=figure,
                music=dict(pace=pace, accents=[0,1,3,0]*8),
                shape=dict(version=1, bars=bars, sections=[[0,8,a,0],[8,8,b,1],[16,8,2,2]]),
                staging=dict(version=1,kind=story,cues=[]))


def selected(store, text, seed=0, *, style="trap", bpm=136):
    return memory.study(dict(idea=text, style=style, bpm=bpm, seed=seed, length="auto_song"), store)


@pytest.mark.parametrize("idea,half", [
    ("half-time drums", True), ("the snare on beat three", True),
    ("snare on 2 & 4", False), ("claps on beats two and four", False),
    ("avoid halftime", False)])
def test_meter_before_tempo_and_style_safety(idea, half):
    wrong = example(136, half=not half)
    fitting = example(148, half=half, style="melodic_trap")
    store = Library([wrong, fitting, example(136, half=half, style="country")])
    assert all(selected(store, idea, i)["bpm"] == 148 for i in range(20))
    assert selected(Library([wrong]), idea) is None
    assert selected(store, idea, style="boombap") is None
    assert selected(store, idea, bpm=76) is None


def test_specific_study_match_outside_nearest_five():
    rows = [example(136+i, pace="journey", figure="sigh") for i in range(6)]
    last = example(149, pace="pedal", figure="turn", story="stair")
    store = Library([*rows,last], {"pace":{"2":8,"0":-8}})
    for seed in range(10):
        guide = selected(store, "one chord, piano turn, two-stage hook", seed)
        assert guide == store.data["guides"][-1]
        assert selected(store, "changing chords", seed)["music"]["pace"] == "journey"


def test_tempo_and_style_still_leave_variety_without_a_request():
    store = Library([example(127+2*i) for i in range(9)])
    before = deepcopy(store.data)
    picks = [selected(store, "Dusk", i)["bpm"] for i in range(90)]
    assert len(set(picks)) >= 8
    assert picks == [selected(store, "Dusk", i)["bpm"] for i in range(90)]
    assert store.data == before


def test_room_and_lift_bias_the_curve_without_a_lock():
    store = Library([example(sparse=True), example(137)])
    target = store.data["guides"][0]
    picks = [selected(store, "sparse verses, a huge chorus", i) for i in range(140)]
    assert 98 < picks.count(target) < len(picks)


def test_chord_pace_votes_can_reverse_without_overruling_the_brief():
    store = Library([example(pace="pedal"), example(pace="journey")], {"pace":{"0":8, "2":-8}})
    def pedals(text):
        return sum(selected(store,text,i)["music"]["pace"]=="pedal" for i in range(64))
    assert pedals("") > 43
    assert pedals("moving harmony") == 0
    store.votes["pace"] = {"2":8, "0":-8}
    assert pedals("") < 21
    assert pedals("one chord") == 64
    assert 0 < pedals("") < 64


def test_history_is_optional_bounded_and_does_not_vote():
    recent = [{"kick":[0,4,16,20]}, {"kick":[False,"?", float("nan")]}]
    store = Library([example(),example(busy=True)], recent=recent)
    old = deepcopy(store.data)
    assert memory._recent_cost(store.data["guides"][0], recent) > 0
    assert memory._recent_cost(store.data["guides"][1], recent) == 0
    assert selected(store, "busy kicks")["grids"]["kick"][3] > 0
    assert selected(store, "syncopated kicks")["grids"]["kick"][3] > 0
    assert store.data == old and not store.votes


def test_explicit_traits_do_not_compete_with_style_votes():
    keys = ("feet", "top", "pace", "call", "motion", "gate", "verse", "lift", "push", "bass")
    store = Library([example()], {key: {"2": 7} for key in keys})
    text = ("A rising three-note lead, staccato notes. Two chords and driving drums, "
            "save the hats for the hook, sparse verses, a huge chorus.")
    session = director.Session("auto",dict(idea=text,brain=store))
    assert set(memory.available(store, "trap", session.want)) == {"bass", "push"}
    assert "top" not in session.want
    assert set(memory.available(store, "trap", {})) == set(keys)
    assert not memory.available(store, "rnb", {})


def test_full_studies_win_over_a_higher_tempo_match_without_sections():
    partial = example()
    partial["shape"]["sections"] = [[0,24,2,0]]
    full = example(144)
    store = Library([partial,full])
    assert selected(store,"")["bpm"] == 144
    assert selected(Library([partial]),"")["bpm"] == 136
    assert selected(Library([example(),example(140,hook_first=True)]),"hook-first")["bpm"] == 140


def test_the_same_guide_informs_harmony_draft_and_ranking(monkeypatch):
    store = Library([example(),example(140)])
    session = director.Session("auto",dict(idea="two chord piano theme",brain=store,length="auto_song"))
    real = memory.study
    calls = []
    def count(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)
    monkeypatch.setattr(memory, "study", count)
    session.harmony("trap",136,"minor",65,"auto_song",{})
    p, = workstation.compose(False, director="auto",style="trap",idea="two chord piano theme",
                             bpm=136,seed=65,length="auto_song")
    p = session.draft(p)
    assert p["director"]["source"] == "library" and "form" not in p["director"]
    preview = producer._preview(p)
    session.match(p, (1., .5, .6), preview)
    assert len(calls) == 1
    assert p["director"]["groove"] == session._source(p)["grids"]
    assert len(set(p["progression"])) == 2


def test_only_free_alternates_pay_for_repeating_a_grid():
    store = Library([example()])
    p, = workstation.compose(False,director="auto",style="trap",idea="Distant keys",bpm=136,
                             seed=649,length="auto_song",reference=example())
    preview = producer._preview(p)
    for text, pinned, same in (("soft keys",False,False),("a two chord riff",False,True),("soft keys",True,True)):
        session = director.Session("auto",dict(idea=text,brain=store,reference=example() if pinned else None))
        base = session.match(p,(1.,.35,.51),preview)
        again = session.match(p,(1.,.35,.51),preview,[p])
        assert again == base if same else again < base


def test_pinned_study_remains_the_same_at_an_explicit_seed():
    store = Library([example(),example(147, pace="journey")],{"pace":{"0":8, "2":-8}})
    options = dict(idea="short piano phrase", director="auto", seed=844, style="trap")
    study_book.pin(options, store, 2)
    p, = workstation.compose(False,**options)
    assert p["bpm"] == 147 and p["director"]["source"] == "reference"
    store.data["guides"].reverse()
    q, = workstation.compose(False,**options)
    assert p["director"] == q["director"]
    assert engine.arrange(p) == engine.arrange(engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(q)))))
