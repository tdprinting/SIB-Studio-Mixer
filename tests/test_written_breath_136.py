"""Writer-marked pauses on the shared desktop and phone lyric grid."""
from copy import deepcopy
import json

import pytest

from mobile import notebook
from sib_studio.core import lyrics
from sib_studio.core.beatgen import flow_coach as coach, line_edit, section_coach


def _chart(bpm=116):
    return dict(flow=1, style="rap", mood="", bpm=bpm, form=[["Verse", 4]],
                swing=[0., .15, 0., .15], bars=[[65,4112,21845,257,771] for _ in range(4)])


def _line(raw, chart):
    return coach.suggest(chart, text=raw, material="line", bars_per_line=1, tapped=True)


def _breaks(events):
    return [(a, b) for a, b in zip(events, events[1:]) if a.get("breath_mark")]


def test_authored_break_controls_my_line_practice_and_check_section():
    raw = "I count the rain / then name the drops"
    chart = _chart()
    original = deepcopy(chart)
    result = _line(raw, chart)
    events = result["placements"][0]
    (a, b), = _breaks(events)
    assert (a["word"], b["word"]) == ("rain", "then")
    assert events[0]["step"] == 0 and events[-1]["step"] < 16
    assert b["time"] - a["time"] >= .31 and b["step"] - a["step"] >= 2
    assert any(e["stress"] and e["accent"] == "backbeat" for e in events)
    assert result["lines"][0] == raw and result["insert"] == result["lines"][1:]
    assert result["written"]["placements"] == events
    cue = f'Try a breath after “rain”. Start “then” on {b["beat"]}.'
    assert cue in result["fit"]
    practice = line_edit.preview(raw, chart=chart, tapped=True)
    assert cue in practice["cue"] and practice["raw"] == raw
    assert "Mark a breath" not in {c["label"] for c in practice["choices"]}
    sheet = lyrics.parse(raw, timings={"0":0})
    check = section_coach.review(sheet, 0, chart=chart)["lines"][0]
    assert check["status"] == "Breathe" and check["cue"] == cue
    args = dict(text=raw, line=0, concept="", start=1, bars=1, bpm=90, scheme=0,
                director=dict(row=0, map=chart, material="line", times={"0":0}, timed=True))
    phone = json.loads(notebook.analyze(json.dumps(args)))["director"]
    assert phone["placements"] == result["placements"] and phone["fit"] == result["fit"]
    assert cue in phone["personal"]["cue"] and chart == original


def test_swing_can_close_the_gap_without_moving_the_tap_or_crossing_the_bar():
    sounds = coach._sounds("Wait / look")
    def place(swing):
        return coach._place(sounds, 4, 1, [[0]*5], 3, 134, [0,swing,0,swing], fixed=True)
    straight, late = place(0), place(.45)
    assert straight[0]["step"] == late[0]["step"] == 1
    assert max(straight[-1]["step"], late[-1]["step"]) < 5
    assert coach._marked_breath(straight, 3)[0]
    assert not coach._marked_breath(late, 3)[0]
    assert "tight" in coach._marked_breath(late, 3)[1]


def test_no_space_preserves_words_and_does_not_retime_fixed_cues():
    raw = "The last bus left on time / but I kept my seat and watched it go"
    chart = _chart()
    result = _line(raw, chart)
    assert result["lines"][0] == raw and "tight" in result["fit"]
    assert "time" in result["fit"] and "but" in result["fit"]
    fixed = line_edit.preview(raw, chart=chart, fixed=True, tapped=True)
    assert "tight" in fixed["cue"]
    assert not any(c["label"] == "Spread over two bars" for c in fixed["choices"])
    loose = line_edit.preview(raw, chart=chart)
    stretch = next(c for c in loose["choices"] if c["label"] == "Spread over two bars")
    assert stretch["text"] == "{2} "+raw and "breath" in stretch["cue"]
    check = section_coach.review(lyrics.parse(raw), 0, chart=chart)["lines"][0]
    assert check["status"] == "Tighten" and "break after “time”" in check["cue"]


@pytest.mark.parametrize("raw", [
    "No map / no road / no going home",
    "We don’t talk / we tap the pipes",
    "I keep the torn ticket / you keep the keys",
])
def test_repeats_negatives_and_multisyllable_boundaries_stay_intact(raw):
    result = _line(raw, _chart())
    events = result["placements"][0]
    assert result["lines"][0] == raw and len(_breaks(events)) == raw.count(" / ")
    for a, b in _breaks(events):
        assert a["part"] == len(coach._sounds(a["word"]))
        assert b["part"] == 1 and b["time"]-a["time"] >= .31


@pytest.mark.parametrize("raw", [
    "old and/or new", "open 24 / 7 at the shop", "side A/B again", "one /two", "/ leading", "trailing /",
])
def test_only_a_standalone_slash_between_words_is_a_breath(raw):
    assert not any(pause & coach._BREATH for *_, pause in coach._sounds(raw))


def test_accepting_a_suggested_slash_retains_an_already_valid_count():
    raw = "{2} We are still here, and we will keep singing!"
    chart = _chart(94)
    chart.update(bars=[[65,4112,21845,0,0] for _ in range(4)], swing=[0.]*4)
    result = line_edit.preview(raw, chart=chart)
    mark = next(c for c in result["choices"] if c["label"] == "Mark a breath")
    def events(text):
        return coach.suggest(chart, text=text, material="line", bars_per_line=1)["placements"][0]
    before, after = events(raw), events(mark["text"])
    assert [e["step"] for e in before] == [e["step"] for e in after]
    assert _breaks(after) and not _breaks(before)
