"""Handwritten lyric continuations, performed timing and personal refrains."""
import json

import pytest

from mobile import notebook
from sib_studio.core import lyrics
from sib_studio.core.beatgen import flow_coach as coach, line_edit, verse_book as book


def _clock(bpm=95, style="trap"):
    return dict(flow=1, style=style, bpm=bpm, form=[["Verse", 16], ["Hook", 8]],
                bars=[[65, 256, 21845, 0, 0]]*24)


def _answer(text, **kwargs):
    return coach.suggest(_clock(), text=text, material="line", bars_per_line=1, **kwargs)


@pytest.mark.parametrize("line,scene", [
    ("I broke up with you on Friday", "breakup"),
    ("I broke a promise", "regret"),
    ("We’re not married anymore", "breakup"),
    ("Missing my daughter after she passed away", "loss"),
    ("I miss my son since he died", "loss"),
    ("I lost my brother to prison", "collect"),
    ("My car died", "motor"),
    ("I never owned a car", "foot"),
    ("I'm not sober yet", "mind"),
    ("You broke my trust", "trust"),
    ("We broke bread on the block", "shared"),
    ("I went broke paying the rent", "rent"),
    ("She broke my heart at the light", "redlight"),
    ("I'm not in love with you anymore", "distance"),
    ("I ain’t in love", "distance"),
    ("I dont want you back", "distance"),
    ("I’m done with love, don’t call me", "distance"),
    ("We’re not married, we don’t need a ring", "vowless"),
    ("I don’t have a car, I walk to work", "foot"),
    ("No car and no gas money", "foot"),
    ("My father left before I knew his face", "estranged"),
    ("Missing my son", "visits"),
    ("I lost my best friend this week", "loss"),
    ("I lost my mama’s photograph", "photo"),
    ("My brother’s doing time", "collect"),
    ("I’m sober now, I poured it down the drain", "sober"),
    ("I won’t go back to my old ways", "fresh"),
    ("I threw that old ring in the river", "ring"),
    ("You left my hoodie in your truck", "fabric"),
    ("I'm building my own lane", "own"),
    ("I’ve never been to prison but I live behind bars", "page"),
    ("I can't pick up when my mama calls", "voicemail"),
    ("I made a beat in my room all night", "studio"),
])
def test_phrases_keep_their_sense_across_a_reply_and_another_bar(line, scene):
    text = "[Verse]\n{2} "+line
    d = _answer(text)
    assert d["lines"][0] == line and d["insert"] == d["lines"][1:]
    assert d["insert"][0] in book._STORIES[scene][2]
    e = _answer(text+"\n"+d["insert"][0])
    assert e["insert"][0] in book._STORIES[scene][2] and e["insert"] != d["insert"]


def test_borrow_a_whole_line_for_a_hook_on_pc_and_phone_without_retaining_bar_tags(monkeypatch):
    monkeypatch.setattr(lyrics, "_DICT", {})
    quote = "I won’t go back"
    text = "[Verse]\n{2} "+quote
    for _ in range(3):
        text += "\n"+_answer(text)["insert"][0]
    text += "\n[Hook]"
    row = len(text.splitlines())-1
    data = _clock()
    result = coach.suggest(data, material="idea", section="Hook", text=text, bars_per_line=1)
    assert result["treatment"] == "From your verse" and result["insert"][0] == quote
    assert result["insert"][1] in book._STORIES["fresh"][3]
    assert result["bar"] == 17 and result["lanes"] == [(0, 16), (16, 16)]
    q = dict(text=text, line=row, concept="", bars=1, bpm=90, start=1, scheme=0, sections={},
             director=dict(row=row, material="idea", map=data))
    mobile = json.loads(notebook.analyze(json.dumps(q)))["director"]
    assert mobile["insert"] == result["insert"] and mobile["placements"] == result["placements"]
    assert coach.suggest(data, material="idea", section="Hook", text=text+"\nFuture lines",
                         bars_per_line=1, line_index=row) == result
    another = _answer(text+"\n"+"\n".join(result["insert"]), section="Hook")
    assert another["insert"][0] in book._STORIES["fresh"][3]
    assert another["insert"][0] not in result["insert"]


@pytest.mark.parametrize("earlier", [
    "<b>my story</b>", "see https://example.org", "[Verse]", "A"*260,
    book._STORIES["fresh"][2][0], book._SCENES["Grind"][0][0][0],
    "I would never say that I was ready to give up the road",
])
def test_no_echo_of_unsafe_generated_or_partial_material(earlier):
    d = coach.suggest(_clock(), text="[Verse]\n"+earlier+"\n[Hook]", material="idea",
                      section="Hook", bars_per_line=1)
    assert d["blocked"] and not d["insert"]


def test_command_in_the_idea_field_is_a_brief_but_the_same_lyric_is_never_rewritten():
    request = "Write a verse about missing my son"
    d = coach.suggest(_clock(), material="idea", concept=request)
    assert d["treatment"] == "About your idea"
    assert set(d["insert"]) <= set(book._STORIES["visits"][2])
    assert _answer(request)["lines"][0] == request
    text = "[Verse]\n"+"\n".join(d["insert"])
    e = coach.suggest(_clock(), material="idea", concept=request, text=text)
    assert not set(d["insert"]) & set(e["insert"])


@pytest.mark.parametrize("word", ["I’m", "We’re", "You've", "They’ll", "He's"])
def test_contracted_pickups_leave_the_accent_to_the_following_word(word):
    assert not coach._sounds(word.replace("’", "'")+" waiting")[0][2]
    assert coach._sounds("I'M waiting")[0][2]
    assert coach._sounds("don't wait")[0][2]


@pytest.mark.parametrize("negative", ["dont", "didnt", "isnt", "wouldnt", "couldnt", "can't", "shouldn’t"])
def test_negative_shorthand_disables_the_opt_in_word_cut(negative):
    raw = f"I am waiting, but they {negative} see it"
    assert line_edit._tighten(raw) == raw
    assert all(x["label"] != "Tighter wording" for x in line_edit.preview(raw)["choices"])


def test_performed_rhyme_answers_the_alternating_line_and_tracks_the_actual_vowel_beat():
    d = _answer("They let me out at night\nShe broke my heart at the light", scheme="Two lines up (ABAB)")
    assert "night" in d["rhyme"] and "light" not in d["rhyme"]
    assert "right" in d["rhyme"] and "bar 2" in d["rhyme"]
    waiting = [{"part": 1, "stress": True, "beat": "3&"}, {"part": 2, "stress": False, "beat": "4"}]
    assert coach._last_stress(waiting)["beat"] == "3&"
    assert coach._last_stress([waiting[0], dict(waiting[1], part=1)])["beat"] == "4"


def test_the_verse_can_supply_a_matching_rhyme_and_the_grid_supplies_the_count():
    line = "She broke my heart at the light"
    text = "[Verse]\n"+line+"\n"+_answer(line)["insert"][0]+"\n[Hook]"
    d = coach.suggest(_clock(), material="idea", section="Hook", text=text, bars_per_line=1)
    assert "light" in d["rhyme"] and "bring back" in d["rhyme"] and "right" in d["rhyme"]
    assert "bar 18" in d["rhyme"]


def test_clipped_and_full_calls_keep_the_same_subject_without_bending_the_writers_tap():
    line = "I don't own a car, I walk to work"
    for style in ("trap", "rap", "rnb", "country"):
        def reply(span):
            return coach.suggest(_clock(157, style), text=line, material="line", tapped=True,
                                 bar=.375, bars_per_line=span)
        short, long = reply(1), reply(2)
        assert short["syllables"][1] < long["syllables"][1]
        for d in (short, long):
            assert d["lines"][0] == line and d["insert"][0] in book._STORIES["foot"][2]
            assert d["placements"][0][0]["step"] == 6
            for lane, (start, length) in zip(d["placements"], d["lanes"]):
                assert lane and all(start <= e["step"] < start+length for e in lane)
                assert all(a["time"] < b["time"] for a, b in zip(lane, lane[1:]))
