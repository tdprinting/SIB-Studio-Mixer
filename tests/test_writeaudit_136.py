"""Personal Director takes on both writers. All lyrics here are original test lines."""
import json

import pytest

from mobile import notebook
from sib_studio.core import lyrics
from sib_studio.core.beatgen import flow_coach as coach, personal_phrase, verse_book


def _chart(bpm=88):
    return dict(flow=1, bpm=bpm, style="melodic_trap", form=[["Verse", 8], ["Hook", 8]],
                bars=[[65, 256, 21845, 0, 0]]*16)


def _hook(verse, concept="", bpm=88, **kw):
    return coach.suggest(_chart(bpm), text="[Verse]\n"+verse+"\n[Hook]", concept=concept,
                         material="idea", section="Hook", bars_per_line=1, **kw)


@pytest.mark.parametrize("a,b,lines", [
    ("I grease the axle on the Ferris wheel", "I can still hear the midway squeal",
     ["The Ferris wheel", "The midway squeal"]),
    ("I kept the receipt from the laundromat", "That ink kept fading in my jeans",
     ["I kept the receipt", "That ink kept fading"]),
    ("We shared a milkshake in the parking lot", "You spun the straw and changed your mind",
     ["We shared a milkshake", "You spun the straw"]),
    ("I can’t sell the canoe", "It still leans against the shed",
     ["I can’t sell the canoe", "It still leans"]),
])
def test_two_original_bars_become_a_shorter_hook_with_both_images(a, b, lines):
    text = "{2} "+a+"\n{1} "+b
    for bpm in (88, 142):
        d = _hook(text, bpm=bpm)
        assert d["insert"] == lines and d["treatment"] == "From your verse"
        assert "write toward" not in d["rhyme"]
        assert all(len(lane) == n for lane, n in zip(d["placements"], d["syllables"]))
        assert all(16*i <= e["step"] < 16*(i+1) for i, lane in enumerate(d["placements"]) for e in lane)
        assert max(d["syllables"])*bpm/240 <= 4.5


def test_a_request_can_choose_the_detail_from_an_earlier_pair_without_crossing_stanzas():
    a = "We shared a milkshake in the parking lot"
    b = "You spun the straw and changed your mind"
    more = "I grease the axle on the Ferris wheel\nI can still hear the midway squeal"
    target = ["We shared a milkshake", "You spun the straw"]
    d = _hook(a+"\n"+b+"\n\n"+more, "Write a short hook about the milkshake")
    assert d["insert"] == target
    for gap in ("\n\n", "\n[Verse]\n", "\n[Hook]\nListen\n[Verse]\n", "\n"+"a"*300+"\n"):
        assert _hook(a+gap+b)["insert"] != target
    assert _hook(a+"\n"+b, theme="Love")["insert"] != target
    assert not personal_phrase._cuts("I left <b>something</b> in the yard", 10)
    assert not personal_phrase._cuts("I went to https://example.com", 10)
    assert not personal_phrase._cuts("Write a verse about the laundromat", 10)
    assert not personal_phrase._cuts(verse_book._STORIES["family"][2][0], 10)
    assert not personal_phrase._cuts(personal_phrase._CALLS["place"][0], 10)


def test_a_rhyming_tag_is_offered_below_the_original_and_held_to_the_cursor():
    raw = "I can still hear the midway squeal"
    text = "[Verse]\nI grease the axle on the Ferris wheel\n{1} "+raw
    d = coach.suggest(_chart(), material="line", text=text, line_index=2)
    assert d["lines"][0] == raw and d["insert"] == ["The Ferris wheel, the midway squeal"]
    assert coach.suggest(_chart(), material="line", text=text+"\nA later line", line_index=2) == d


@pytest.mark.parametrize("brief,detail", [
    ("Write me 4 bars about my grandpa’s compass", "My grandpa’s compass"),
    ("Can you please write me a short R&B hook about my aunt's wind chimes?", "My aunt's wind chimes"),
    ("Give me a 16-bar rap verse about the dent in our mailbox", "The dent in our mailbox"),
    ("Write a hook about the paper cranes", "The paper cranes"),
    ("Draft a verse about a cobalt umbrella", "A cobalt umbrella"),
    ("Write a verse about the laundromat", "The laundromat"),
])
def test_unfamiliar_subjects_survive_a_command_and_two_more_bars(brief, detail):
    def suggest(text="", **kw):
        return coach.suggest(_chart(), text=text, concept=brief, material="idea", bars_per_line=1, **kw)
    first = suggest()
    assert first["insert"][1] == detail and first["treatment"] == "About your idea"
    assert suggest(take=1)["insert"][0] != first["insert"][0]
    draft = "\n".join(first["insert"])
    second = suggest(draft)
    assert second["treatment"] == "Same image" and not set(second["insert"]) & set(first["insert"])
    for line in second["insert"]:
        result = coach.suggest(_chart(), text=draft, concept=brief, material="line", bars_per_line=1)
        assert result["insert"] == [line]
        draft += "\n"+line
    literal = coach.suggest(_chart(), text=brief, material="line", bars_per_line=2)
    assert literal["lines"][0] == brief


@pytest.mark.parametrize("phrase", ["I never had a dad", "I grew up without a mother", "not having a dad"])
def test_an_absent_parent_does_not_become_a_family_photo(phrase):
    d = coach.suggest(_chart(), concept="Write a verse about "+phrase, material="idea")
    assert set(d["insert"]) <= set(verse_book._STORIES["estranged"][2])


def test_mobile_fallback_uses_the_shared_hook_and_preserves_timing(monkeypatch):
    monkeypatch.setattr(lyrics, "_DICT", {})
    text = "[Verse]\n{1} We shared a milkshake in the parking lot\nYou spun the straw and changed your mind\n[Hook]"
    data = _chart(142)
    q = dict(text=text, line=3, concept="", bars=1, bpm=90, start=1, scheme=0, sections={},
             director=dict(row=3, material="idea", map=data))
    mobile = json.loads(notebook.analyze(json.dumps(q)))["director"]
    desktop = coach.suggest(data, text=text, material="idea", section="Hook", bars_per_line=1)
    assert desktop["insert"] == mobile["insert"] == ["We shared a milkshake", "You spun the straw"]
    assert desktop["placements"] == mobile["placements"] and mobile["bar"] == 9
