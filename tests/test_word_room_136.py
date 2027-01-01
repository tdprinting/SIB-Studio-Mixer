"""Timed entrances use absolute song clocks. Tests read no audio."""
from copy import deepcopy
import json

import pytest

from sib_studio.core.beatgen import director_commands as commands, word_room as room


def _chart():
    rows = [[1, 256, 0, 0, 0] for _ in range(12)]
    rows[4][3:] = [80, 80]
    return dict(flow=1, bpm=120., style="rap", mood="warm", swing=[0.]*4,
                form=[["Hook",4],["Verse",4],["Hook",4]], bars=rows)


def _cues(rate=1):
    return dict(rate=rate, bpm=120., meter=4, offset=0., map=_chart(), rows=[[3, 8.5*rate, 1]])


def _score(*steps):
    return {"melody":[(64+s, 1, 64, 80) for s in steps], "counter":[]}


def _inspect(draft, score=None, **kw):
    default = dict(first=4, count=4, available={(4,"melody"),(4,"counter")})
    default.update(kw)
    return room.detect(_chart(),draft,_score(4,6) if score is None else score,**default)


@pytest.mark.parametrize("rate", [1,16000,24000,44100,48000])
def test_absolute_taps_agree_and_the_actual_parser_only_targets_bar_five(rate):
    inputs = _cues(rate), _score(4,6)
    before = deepcopy(inputs)
    idea = _inspect(*inputs)
    assert inputs == before and idea == _inspect(_cues())
    assert idea["first"] == 4 and "line 4" in idea["detail"] and "whole bar" in idea["detail"]
    assert commands.parse({},_chart()["form"],idea["request"]) == dict(
        action="level", lane="melody", windows=[[4,5]], amount=-2)
    assert "map" not in json.dumps(idea) and "rows" not in idea


def test_same_unlabelled_mask_may_be_a_reply_or_two_distinct_players():
    lead = _score(4,6)
    reply = {"melody":[], "counter":lead["melody"]}
    split = {"melody":lead["melody"][:1], "counter":lead["melody"][1:]}
    assert _inspect(_cues(),reply)["request"] == "Lower counter 2 dB in bar 5"
    assert "request" not in _inspect(_cues(),split)
    assert "request" not in _inspect(_cues(),reply,available={(4,"melody")})


@pytest.mark.parametrize("override", [
    {"offset":.15}, {"offset":-.5}, {"offset":None}, {"meter":3}, {"bpm":119.9}, {"rate":0},
    {"rate":True}, {"rate":1000}, {"rows":[]}, {"map":None}, {"rows":[[1,0.,0]]},
    {"rows":[[1,8.5,1],[2,8.51,1]]}, {"rows":[[1,8.5,1],[3,7,1]]}, {"rows":[[1,8.5,1],[1,9,1]]},
    {"rows":[[3,.5,1]]}, {"rows":[[3,16.5,1]]}, {"rows":[[3,24,1]]}, {"rows":[[3,-1,1]]},
    {"rows":[[3,float("nan"),1]]}, {"rows":[[3,True,1]]}, {"rows":[[3,8.5,9]]},
    {"rows":[[3,8.5]]}, {"rows":[[-1,8.5,1]]}, {"rows":[[3,8.5,1]]*1025},
])
def test_no_guessing_with_partial_passage_time_duplicate_rows_or_non_song_clocks(override):
    assert "request" not in _inspect(dict(_cues(), **override))


def test_mismatched_map_or_visit_is_not_replaced_by_the_preview():
    draft = _cues()
    draft["map"]["bars"][4][3] = 16
    assert "request" not in _inspect(draft)
    draft = _cues()
    draft["map"]["form"][0][0] = "Verse"
    assert "request" not in _inspect(draft)
    assert "request" not in _inspect(_cues(),first=8)
    assert "request" not in _inspect(_cues(),first=3,count=5)
    assert "request" not in _inspect(_cues(),available=set())


@pytest.mark.parametrize("steps", [(4,), (4,4,4), (4,6,12), (2,4,6), (7,9), (4,14)])
def test_no_single_chord_held_attack_or_whole_bar_cut_over_a_gap(steps):
    assert "request" not in _inspect(_cues(),_score(*steps))


def test_another_tap_clips_the_window_and_the_tightest_entrance_wins():
    draft = dict(_cues(), rows=[[3,8,1],[4,8.125,.25]])
    assert "request" not in _inspect(draft,_score(1,2,6))
    draft["rows"] = [[3,8,.25],[4,9,.5]]
    proposal = _inspect(draft,_score(0,2,8,10,12))
    assert "line 5" in proposal["detail"] and "3 melody attacks" in proposal["detail"]
    assert "request" not in _inspect(draft,_score(0,2,5,8,10,12))


def test_swing_affects_the_tap_once_and_across_sample_rates():
    chart = _chart()
    chart["swing"] = [0,.65,0,.65]
    chart["bars"][4][3:] = [160,160]
    for rate in (1,48000):
        draft = dict(_cues(rate), map=chart, rows=[[1,69.65*.125*rate,.25]])
        idea = room.detect(chart, draft, _score(5,7), 4, 4, available={(4,"melody")})
        assert idea["request"] == "Lower melody 2 dB in bar 5"


def test_no_cut_rehearsal_cue_uses_only_the_scored_window():
    cue = _inspect(_cues(),_score(4))
    assert "request" not in cue and "backbeat at 3" in cue["detail"]
    early = _inspect(dict(_cues(),rows=[[3,8.5,.25]]),_score(4))
    assert "backbeat" not in early["detail"] and "kick" not in early["detail"]
    protected = _inspect(_cues(), _score(4,6,12))
    assert "during beat 4" in protected["detail"] and "request" not in protected
