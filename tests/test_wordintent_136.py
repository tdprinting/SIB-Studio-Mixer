"""Disambiguate a lyric's passing detail against the supplied song concept."""
import json

import pytest

from mobile import notebook
from sib_studio.core import lyrics
from sib_studio.core.beatgen import flow_coach, verse_book


@pytest.mark.parametrize("line,idea,key", [
    ("Peg a playing card beside the chain", "A rusty bicycle", "bicycle"),
    ("Ticket eighty had a coat to claim", "That jacket left at the coat check", "fabric"),
    ("Ticket number one", "A coat at the coat check", "fabric"),
    ("Three flights up, the line curls round the stairs", "A dance party in a tiny place", "party"),
    ("Wrap that box with tape", "A frayed ribbon", "ribbon"),
    ("Road dust caught in the hem", "Those worn boots", "boots"),
    ("A cup left by the door", "Working the night shift", "work"),
    ("The brass echoes in the hallway", "Basketball in the bleachers", "court"),
    ("I folded up the ticket", "My first gig", "show"),
    ("A chain on a rusty bicycle", "", "bicycle"),
])
def test_named_scene_guides_the_reply_and_the_next_one(line, idea, key):
    assert verse_book._story(line, idea, "", ()) == key
    text = "[Verse]\n" + line
    expected, _ = verse_book._material(key, line, idea, ())
    previous = ""
    for _ in range(2):
        result = flow_coach.suggest(None, text=text, concept=idea, material="line")
        answer, = result["insert"]
        assert result["lines"][0] == text.splitlines()[-1]
        assert answer in expected and answer != previous
        text += "\n"+answer
        previous = answer


@pytest.mark.parametrize("line,idea,key", [
    ("I drove my car straight home", "A rusty bicycle", "motor"),
    ("I hit your old tape on the rewind", "A frayed ribbon", "studio"),
    ("The ticket says platform nine", "My first gig", "train"),
    ("Chains and diamonds in the case", "A rusty bicycle", "flex"),
    ("No car and no gas money", "A rusty bicycle", "foot"),
    ("I can't get the door open", "Working the night shift", "door"),
    ("My brother's doing time", "An old watch", "collect"),
    ("I lost my mother", "A faded ticket", "loss"),
    ("I broke a promise", "A rusty bicycle", "regret"),
    ("I went broke paying the rent", "That jacket at the door", "rent"),
    ("The road bends like a ribbon", "A party", "road"),
    ("The chain", "A rusty bicycle", "flex"),
])
def test_specific_wording_negation_and_ties_stay_on_the_current_line(line, idea, key):
    assert verse_book._story(line, idea, "", ()) == key


def test_explicit_theme_and_line_alone_still_work():
    line = "Gold on the chain"
    assert verse_book._story(line, "A rusty bicycle", "Flex", ()) == "flex"
    assert verse_book._story(line, "", "", ()) == "flex"


def test_phone_uses_the_selected_image_and_keeps_the_tap_without_a_dictionary(monkeypatch):
    monkeypatch.setattr(lyrics, "_DICT", {})
    chart = dict(flow=1, bpm=120, style="trap", form=[["Verse", 8]], bars=[[1, 256, 0, 0, 0]]*8)
    text = "[Verse]\nPeg a playing card beside the chain"
    q = dict(text=text, line=1, concept="A rusty bicycle", start=1, bars=1, bpm=120, scheme=0,
             director=dict(map=chart, row=1, material="line", times={"1": 4.5}))
    reply = json.loads(notebook.analyze(json.dumps(q)))["director"]
    assert reply["lines"][0] == text.splitlines()[1]
    assert "rusty bicycle" in reply["insert"][0]
    assert reply["bar"] == 3 and reply["placements"][0][0]["step"] == 4
