"""Original synthetic fixtures. No local audio or saved plans required."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import (arrangement, director_kit, director_rhythm as rhythm,
                                     director_score as cues, drums)


def _fixture():
    g = {k: [0.]*16 for k in ("snare", "kick", "clap", "hat")}
    for s in (0, 3, 6, 11):
        g["kick"][s] = .78
    for s in (0, 2, 4, 5, 6, 10, 14):
        g["hat"][s] = .45
    g["clap"][8], g["snare"][12] = .85, .08
    plan = dict(director=dict(version=1, half=True, groove=g),
                density="balanced", seed=45, style="melodic_trap", swing=.16, idea="",
                sounds={"drums": "kit:melodic_trap", "bass": "synth:808"},
                rhythm=dict(groove_version=2, fills="auto", bass="auto", sub=True, seed=105),
                design=dict(backbeat="written", hat_style="auto", hat_timing="auto"))
    chart = [(arrangement.Bar("Hook",0,i,8,False,False,1.,16), (), {"drums", "bass","chords"})
             for i in range(8)]
    rows = [[3,3,2,2,2,16] for _ in chart]
    data = dict(drums=[], bass=[], chords=[], melody=[], counter=[])
    for i in range(8):
        start = 16*i
        data["drums"].extend((start+s,name,v) for s,name,v in
            ((0,"kick",111),(2,"hat",53),(4,"hat",75),(5,"kick",92),
             (6,"hat",58),(8,"clap",110),(10,"hat",82),(10.5,"hat",61),(12,"hat",67)))
        data["bass"].append((start, 8., 34+i%3, 106, None))
    return plan, data, chart, rows


def _voice(data, voice):
    return [(t,v) for t,k,v in data["drums"] if k == voice]


def test_measured_answer_changes_foot_and_sub_in_the_same_bar():
    p, data, chart, rows = _fixture()
    old = deepcopy(data)
    rhythm.arrange(p,data,chart,rows)
    kicks = {t for t,v in _voice(data,"kick")}
    assert {0,3,6,11} <= kicks
    assert {t for t in kicks if t < 16} != {t-16 for t in kicks if 16 <= t < 32}
    assert any(t%16 for t, *_ in data["bass"])
    assert all(t in kicks for t, *_ in data["bass"])
    assert all(t+span <= 16*(int(t//16)+1) for t,span,*_ in data["bass"])
    for n, nxt in zip(data["bass"],data["bass"][1:]):
        assert drums.apply_swing(n[0], drums.swing_for(p))+n[1] <= drums.apply_swing(nxt[0], drums.swing_for(p))
    assert _voice(data,"hat") != _voice(old,"hat")
    assert set(_voice(old,"clap")) <= set(_voice(data,"clap"))
    assert all(0 <= t < 128 and 0 < v <= 127 for t,k,v in data["drums"])
    repeat = deepcopy(old)
    rhythm.arrange(p,repeat,chart,rows)
    assert repeat == data
    p["director"]["groove"]["kick"] = [.6 if i in (0, 4, 10) else .01 for i in range(16)]
    alternate = deepcopy(old)
    rhythm.arrange(p,alternate,chart,rows)
    assert _voice(alternate,"kick") != _voice(data,"kick")


@pytest.mark.parametrize("change", [
    {"director": None}, {"director": {"version": 2}}, {"style": "country"},
    {"style": "rnb"}, {"density": "original"}, {"density": "open"},
    {"reference": {"kit": ["snare"]}}, {"sounds": {"drums": "kit:ref"}},
    {"custom_sections": [["Verse",8]]}, {"sketch": {"follow": True}},
    {"instrument_clip": {"enabled": True}}, {"vocal_hook": {"version": 1}}
])
def test_unrelated_and_imported_players_are_unchanged(change):
    p,data,chart,rows = _fixture()
    p.update(change)
    original = deepcopy(data)
    rhythm.arrange(p,data,chart,rows)
    assert data == original
    assert rhythm.color(p) is None


def test_manual_articulations_and_grid_do_not_change_neighbors_or_timbre():
    p,data,chart,rows = _fixture()
    old = deepcopy(data)
    original_color = rhythm.color(p)
    p["edited_parts"] = ["drums"]
    rhythm.arrange(p,data,chart,rows)
    assert data == old and rhythm.color(p) == original_color
    p["edited_parts"] = ["bass"]
    p["design"].update(hat_style="straight",backbeat="clap")
    rhythm.arrange(p,data,chart,rows)
    assert data["bass"] == old["bass"]
    for name in ("hat","clap"):
        assert _voice(data,name) == _voice(old,name)
    automatic = deepcopy(old)
    rhythm.arrange(dict(p,edited_parts=[]),automatic,chart,rows)
    assert automatic["drums"] == data["drums"]
    data = deepcopy(old)
    p["edited_parts"] = []
    p["rhythm"]["fills"] = "off"
    rhythm.arrange(p,data,chart,rows)
    assert data == old
    p["rhythm"].update(fills="auto",bass="lock")
    rhythm.arrange(p,data,chart,rows)
    assert data == old
    p["design"] = {"player_edits": {"Hook/0":[["drums","bass"], []]}}
    p["rhythm"]["bass"]="auto"
    rhythm.arrange(p,data,chart,rows)
    assert data == old


def test_gates_and_glide_resolution_are_respected():
    p,data,chart,rows = _fixture()
    data["bass"][1] = (16, 12., 35, 102, 36)
    rows[2][0] = cues.REST
    rows[3][0] = cues.NO_HATS
    rows[4][-1] = 11
    rows[5][0] = cues.HANDS
    cues.kit(p,data,chart,rows)
    cues.players(p,data,chart,rows)
    assert (16,12.,35,108,36) in data["bass"]
    assert not any(32 <= t < 48 or 75 <= t < 80 for t,k,v in data["drums"])
    assert all(k not in ("hat","openhat","shaker") for t,k,v in data["drums"] if 48<=t<64)
    assert all(k=="clap" for t,k,v in data["drums"] if 80<=t<96)
    assert all(t+span <= 75 for t,span,*_ in data["bass"] if 64<=t<80)


@pytest.mark.parametrize("sr", [16000, 24000, 44100])
def test_kit_layers_are_local_and_repeatable(sr):
    p, *_ = _fixture()
    tone = rhythm.color(p)
    for v in ("kick","hat","clap","snare"):
        raw = drums.synth_hit(v,sr)
        before = raw.copy()
        cache = {}
        x = director_kit.strike(raw,v,sr,2,cache,tone)
        assert np.array_equal(raw,before) and x is director_kit.strike(raw,v,sr,2,cache,tone)
        assert np.isfinite(x).all() and x.dtype == np.float32 and len(x) == len(before)
        assert not np.array_equal(before,x)
        assert np.array_equal(x, director_kit.strike(before,v,sr,2,{},tone))
    assert director_kit.strike(raw,"rim",sr,2,{},tone) is raw
    manual = rhythm.color(dict(p,design={"backbeat":"rim","hat_style":"eighths"}))
    for name in ("clap","snare","hat"):
        assert director_kit.strike(raw,name,sr,0,{},manual) is raw
