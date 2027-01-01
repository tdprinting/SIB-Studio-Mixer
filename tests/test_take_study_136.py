"""Anonymous learning from editable scores. No renders, saved library or recordings."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from sib_studio.core.beatgen import (director_memory, engine, study_book, take_study,
                                     workstation)


def _plan():
    return dict(bpm=103.75, style="trap", length="auto_song", root=2, scale="minor", swing=.16,
                sounds={"bass": "synth:808"}, title="PRIVATE", idea="PRIVATE", filename="PRIVATE",
                custom_sections=[["Verse", 4, .8, list(engine.PARTS)],
                                 ["Hook", 4, 1., list(engine.PARTS)]])


@pytest.fixture
def score(monkeypatch):
    p = _plan()
    p["director"] = {"source": "library", "half": False, "balance": [-19]*5+[5],
                     "kit_profile": {"kick": [-11, -6]}, "hat_groups": [[6, 2, 8, 2]],
                     "figure": "echo", "staging": {"version": 1, "kind": "distant", "cues": []}}
    p["instrument_clip"] = {"locator": "PRIVATE"}
    p["reference"] = {"path": "PRIVATE"}
    events = {k: [] for k in engine.PARTS}
    for i in range(8):
        b = 16*i
        if i != 2:
            events["drums"].extend([(b, "kick", 120), (b+8, "rim", 111), (b+12, "snap", 28)])
            events["drums"].extend((b+s, "hat", 70) for s in (2, 6, 10, 14))
            if i % 2:
                events["drums"].extend((b+6+s, "hat", 54) for s in (2/3, 4/3))
        if i >= 4:
            events["bass"].append((b, 14, 38, 100, None))
        events["chords"].append((b, 15.5, 62+7*(i%2), 80))
    monkeypatch.setattr(engine, "arrange", lambda plan: (events, 8))
    return p, events


def test_uses_performance_and_only_exports_anonymous_supported_features(score):
    p, events = score
    frozen = deepcopy(score)
    g = take_study.read(p)
    assert g == director_memory.guide(g) == take_study.read(p)
    assert score == frozen
    assert (g["bpm"], g["root"], g["style"], g["swing"]) == (103.75, 2, "trap", .16)
    assert g["half"] and g["has808"]
    assert g["grids"]["snare"][8] == round(111/127, 3)
    assert g["grids"]["clap"][12] == round(28/127, 3)
    assert g["hat_pulse"][0] == 2
    assert g["hat_groups"] == [[6, 2, 3, 2]]
    assert g["music"]["pace"] == "pair" and len(g["music"]["accents"]) == 32
    assert g["music"]["low"] == [0, 2, 2]
    assert g["shape"]["bars"][2][:3] == [0, 0, 0] and g["shape"]["bars"][2][-1] == 2
    assert all(r[0] == 0 for r in g["shape"]["bars"][:4])
    assert all(r[0] >= 3 for r in g["shape"]["bars"][4:])
    assert g["staging"]["cues"] == [[0, 4, "keys"], [4, 4, "keys"]]
    assert not set(g).intersection(("kit_profile", "balance", "figure", "source", "director", "notes"))
    manager = SimpleNamespace(data={"guides": [g]})
    text = study_book.export_text(manager)
    assert "PRIVATE" not in text and study_book.import_text(text) == [g]


def test_muted_solo_zero_faders_and_monitor_override(score):
    p, events = score
    p.update(mixer={"muted": ["drums"]}, gains={"bass": 0.})
    g = take_study.read(p)
    assert not set(g).intersection(("grids", "half", "hat_groups", "hat_pulse"))
    assert not g["has808"] and "low" not in g["music"]
    assert all(r[:3] == [0, 0, 0] for r in g["shape"]["bars"])
    assert "grids" in take_study.read(p, mutes=[])
    p["mixer"] = {"solo": ["drums"]}
    h = take_study.read(p)
    assert not set(h).intersection(("music", "root", "scale"))
    assert all(r[0] == 0 for r in h["shape"]["bars"])
    with pytest.raises(ValueError, match="Unmute"):
        take_study.read(p, mutes=engine.PARTS)
    events["drums"] = [(0, "kick", 0)]
    with pytest.raises(ValueError, match="Unmute"):
        take_study.read(p)


def test_cross_bar_hold_and_silent_edited_notes(score):
    p, events = score
    events["bass"] = [(0, 32, 41, 78, None), (32, 8, 43, 0, None), (64, 8, 41, 94, None)]
    events["drums"].append((10, "snare", 0))
    g = take_study.read(p)
    assert [bool(b[0]) for b in g["shape"]["bars"]] == [True, True, False, False, True, False, False, False]
    assert not g["grids"]["snare"][10]
    assert g["music"]["low"] == [0, 2, 2]


@pytest.mark.parametrize("roles", [
    [("Loop", 16)], [("Hook", 4), ("Verse", 3)], [("Hook", 12)],
    [("Verse", 4), ("My Secret Track", 4), ("Hook", 4)], [("Verse", 129), ("Hook", 4)],
    [("Verse", 100), ("Hook", 100), ("Outro", 60)], [("Verse", 2), ("Hook", 2)]*33,
])
def test_invalid_form_fails_before_arranging(monkeypatch, roles):
    p = _plan()
    p["custom_sections"] = [[name, n, 1., []] for name, n in roles]
    monkeypatch.setattr(engine, "arrange", lambda p: pytest.fail("should reject first"))
    with pytest.raises(ValueError, match="song|section|Verse"):
        take_study.read(p)


def test_reject_excerpt_or_incomplete_plan():
    for p in (None, {}, dict(_plan(), _audition={"role": "Hook"}), dict(_plan(), bpm=float("nan"))):
        with pytest.raises(ValueError, match="editable"):
            take_study.read(p)


def test_real_edited_performance_pins_the_same_sections_and_tempo():
    p = workstation.compose(False, idea="Full instrumental trap beat", style="trap", bpm=146,
                            length="auto_song", director="auto", seed=4710,
                            beat_vocals=False, environment="off")[0]
    original = take_study.read(p)
    q = dict(p, edited_parts=["drums", "bass", "chords"])
    q["drum_events"] = q["drum_events_verse"] = [
        (16*i+s, voice, vel) for i in range(q["loop_bars"])
        for s, voice, vel in [(2, "kick", 111), (4, "clap", 107), (12, "clap", 94)]]
    q["bass"] = q["bass_verse"] = [(16*i, 14., 36, 105, None) for i in range(q["loop_bars"])]
    q["chords"] = [(16*i, 13., 62, 84) for i in range(q["loop_bars"])]
    before = deepcopy(q)
    g = take_study.read(q)
    assert q == before
    assert g["grids"] != original["grids"] and not g["half"]
    assert not any(g["grids"]["hat"]) and "hat_pulse" not in g
    assert g["grids"]["kick"][2] > .7 and g["grids"]["kick"][0] == 0.
    assert g["music"]["low"] == [0, 2, 2] and g["music"]["pace"] == "pedal"
    manager = SimpleNamespace(data={"guides": [json.loads(json.dumps(g))]})
    opts = dict(idea="Full original instrumental beat", style="trap", seed=9071, director="auto")
    study_book.pin(opts, manager, 1)
    new = workstation.compose(False, **opts)[0]
    roles = [("Bridge" if r == "Pre-Hook" else r, n) for r, n, *_ in engine.sections(p)]
    assert [(r, n) for r, n, *_ in engine.sections(new)] == roles
    assert new["bpm"] == q["bpm"] and new["director"]["half"] is False
