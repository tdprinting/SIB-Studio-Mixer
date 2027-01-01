"""Synthetic phrase-level foot and sub tests. No sample bank or study files."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from sib_studio.core.beatgen import (arrangement, director_rhythm as rhythm, director_score as score,
                                     director_turn as turn, drums, workstation)


def _song():
    g = {k: [0.]*16 for k in ("kick", "snare", "clap", "hat")}
    g["kick"][0], g["kick"][10], g["kick"][11] = .86, .69, .014
    g["snare"][4] = g["snare"][12] = .94
    g["hat"][2] = g["hat"][6] = .33
    return dict(seed=830, length="auto_song", style="boombap", density="balanced", bpm=93,
                swing=.22, sounds={"drums": "kit:boombap"}, design={},
                rhythm=dict(fills="auto", bass="auto", seed=830, groove_version=2, sub=True),
                director=dict(version=1, mode="pulse", pocket=2, source="library",
                              phrase_touch=1, half=False, groove=g))


_KIT = [(0, "kick", 112), (2, "hat", 69), (4, "clap", 83), (8, "hat", 51),
        (11, "kick", 94), (12, "clap", 98), (14, "htom", 69)]
_LOW = [(0, 10.8, 36, 98, None), (11, 3.62, 36, 89, None)]


def _close(p, level=score.PLAY, low=score.PLAY, stop=16):
    chart = [(arrangement.Bar("Hook", 0, i, 4, False, False, 1., stop), (), {"drums", "bass"})
             for i in range(4)]
    rows = [[level, low, 2, 2, 2, stop] for _ in chart]
    out = dict(drums=[(48+t, k, v) for t, k, v in _KIT], bass=[(48+t, *n) for t, *n in _LOW])
    rhythm.arrange(p, out, chart, rows)
    return out


def test_phrase_end_shares_the_existing_attack_and_preserves_other_hits():
    plan = _song()
    frozen = deepcopy(plan)
    new = _close(plan)
    assert new == _close(plan) and frozen == plan
    assert new["drums"] == [(48+(10 if t == 11 else t), k, v) for t, k, v in _KIT]
    assert new["bass"] == [(48, 9.84, 36, 98, None), (58, 3.62, 36, 89, None)]
    base = deepcopy(plan)
    del base["director"]["phrase_touch"]
    assert _close(base)["drums"] == [(48+t, k, v) for t, k, v in _KIT]
    assert _close(base)["bass"] == [(48+t, *n) for t, *n in _LOW]


def test_protected_inputs_match_unmarked_plan():
    p = _song()
    changes = [
        dict(sketch={"follow": True}), dict(reference={"bpm": 93}), dict(songbook={"id": 1}),
        dict(direction="switch"), dict(style="country"), dict(take="Space"), dict(density="open"),
        dict(edited_parts=["drums"]), dict(edited_parts=["bass"]), dict(instrument_clip=True),
        dict(vocal_fit=True), dict(vocal_hook=True), dict(custom_sections=[["Verse", 4]]),
        dict(idea="No kick changes"), dict(idea="keep my bass rhythm"),
        dict(idea="no extra pickups"), dict(idea="without fills"),
        dict(design={"omit_hits": ["kick"]}), dict(design={"slide_request": 2}),
        dict(design={"backbeat": "rim"}), dict(design={"swing_division": 8}),
        dict(rhythm=dict(p["rhythm"], hook_edits=[{"kick": [11]}])),
        dict(rhythm=dict(p["rhythm"], bass="lock")), dict(rhythm=dict(p["rhythm"], fills="off")),
        dict(director=dict(p["director"], mode="classic")), dict(director=dict(p["director"], pocket=1)),
        dict(director=dict(p["director"], drum_brief={"push": 1})),
        dict(director=dict(p["director"], preserve=True)), dict(director=dict(p["director"], source=None))]
    for change in changes:
        q = dict(p, **change)
        old = deepcopy(q)
        old["director"].pop("phrase_touch")
        assert _close(q) == _close(old), change
    old = deepcopy(p)
    old["director"].pop("phrase_touch")
    for controls in (dict(level=score.SOFT), dict(level=score.NO_HATS), dict(low=0),
                     dict(low=score.SOFT), dict(stop=14)):
        assert _close(p, **controls) == _close(old, **controls)


def test_cannot_advance_a_slide_an_unpaired_bass_or_an_existing_fill():
    grid = _song()["director"]["groove"]["kick"]
    def play(kit=_KIT, low=_LOW, i=3, role="Verse"):
        return turn.settle(kit, low, grid, (4, 12), .1, SimpleNamespace(i=i, role=role))
    assert play(i=2) == play(role="Bridge") == (_KIT, _LOW)
    for low in ([], _LOW[:1], [*_LOW[:1], (11, 3., 31, 99, 38)],
                [*_LOW[:1], (10.5, 2., 37, 98, None)], [*_LOW[:1], (11, 3., 37, 41, None)]):
        assert play(low=low) == (_KIT, low)
    for extra in ((10, "rim", 59), (10, "ltom", 81), (9, "kick", 71)):
        kit = _KIT+[extra]
        assert play(kit=kit) == (kit, _LOW)
    grid[11] = .54
    assert play() == (_KIT, _LOW)
    grid[11], grid[10], grid[7] = .01, 0., .71
    changed = [*_LOW[:1], (11, 2., 40, 87, None)]
    assert play(low=changed) == (_KIT, changed)
    kit, low = play()
    assert (7, "kick", 94) in kit and low[1][0] == 7
    assert low[0][1]+.15 < drums.apply_swing(7, .1)


def test_marker_is_written_only_for_new_studied_songs():
    p = _song()
    source = dict(style=p["style"], bpm=p["bpm"], grids=p["director"]["groove"], half=False,
                  shape=dict(version=1, bars=[[7, 7, 6, 7, 0] for _ in range(16)],
                             sections=[[0, 8, 1, 0], [8, 8, 2, 0]]))
    opts = dict(idea="Full instrumental rap song", seed=4472, director="pulse", style="boombap",
                length="auto_song", beat_vocals=False, environment="off")
    marked = workstation.compose(False, reference=source, **opts)[0]["director"]
    assert marked.get("phrase_touch") == 1
    score.check(marked)
    unmarked = workstation.compose(False, **opts)[0]["director"]
    assert "phrase_touch" not in unmarked
    for bad in (True, 0, 2, "1"):
        with pytest.raises(ValueError, match="phrase ending"):
            score.check(dict(marked, phrase_touch=bad))
