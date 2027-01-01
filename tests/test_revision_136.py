"""The text, cursor and tapped line stay with the writer. Only the answer is insertable."""
import json

import pytest

from mobile import notebook
from sib_studio.core import lyrics, writing
from sib_studio.core.beatgen import flow_coach as coach, personal_phrase


def chart(tempo=92):
    return dict(flow=1, style="trap", bpm=tempo, form=[["Verse", 16], ["Hook", 8]],
                bars=[[65, 256, 21845, 0, 0]]*24)


def ask(*lines, bars=1, tempo=92, **kw):
    return coach.suggest(chart(tempo), text="[Verse]\n"+"\n".join(lines),
                         bars_per_line=bars, material="line", **kw)


BASE = ("I hid a brass key under the back step", "A paper tag where the number should be",
        "All that metal just to set me free")


@pytest.mark.parametrize("lines,tag,echo", [
    (BASE, "A paper tag, a brass key", "Just to set me free"),
    (("Rust on the gate by the batting cage", "Four tries left on a plastic token",
      "One last swing and I walk away"), "A plastic token, the batting cage", "I walk away"),
    (("I tied my laces on the loading dock", "The crowd is just a low buzz through the bricks",
      "Two hands up, I beat the clock"), "A low buzz, the loading dock", "I beat the clock"),
])
def test_real_phrases_lead_to_a_rhyming_tag_then_an_answer(lines, tag, echo):
    result = ask(*lines, "A later line should not count", line_index=3)
    assert result["lines"] == [lines[-1], tag] and result["insert"] == [tag]
    assert result["treatment"] == "From your verse"
    assert all(len(events) == n for events, n in zip(result["placements"], result["syllables"]))
    assert coach._rhyme(writing.last_word(lines[-1]), writing.last_word(tag)) >= 1
    answer = ask(*lines, tag)
    assert answer["insert"] == [echo] and echo.lower() in lines[-1].lower()
    assert ask(*lines, tag, echo)["insert"][0] not in (*lines, tag, echo)


def test_two_images_can_rhyme_with_each_other_but_an_explicit_scheme_wins():
    lines = ("Your last postcard had a tiny blue whale", "You drew a crooked sail out in the mist",
             "I'm holding on to every word you hum")
    assert ask(*lines)["insert"] == ["A tiny blue whale, a crooked sail"]
    assert ask(*lines, scheme="Two lines up (ABAB)")["treatment"] != "From your verse"
    result = ask(BASE[0], "A paper tag where there used to be three", "I turned around",
                 scheme="Two lines up (ABAB)")
    assert result["insert"] == ["A paper tag, a brass key"]


@pytest.mark.parametrize("gap", [
    "", "[Hook]", "[Verse 2]", "a"*400, "I never had a brass key", "I sold the key", "If you return",
    "https://example.com", "x <tag>", "Write a verse about a key", "The edges fade", "My fingers tap",
])
def test_no_borrowing_through_stanzas_negations_unsafe_or_generated_text(gap):
    assert ask(BASE[0], gap, *BASE[1:])["treatment"] != "From your verse"


def test_keep_clear_scenes_concepts_and_the_meter():
    for extra in (dict(theme="Family"), dict(concept="A night shift"), dict(section="Hook"),
                  dict(tempo=198, bars=.5)):
        assert ask(*BASE, **extra)["treatment"] != "From your verse"
    assert ask(*BASE[:2], "I won't let them set me free")["treatment"] != "From your verse"
    assert ask(*BASE[:2], "Phone ringing, now I'm free")["treatment"] != "From your verse"
    assert ask(*BASE, tempo=168, bars=2)["insert"] == ["A paper tag, a brass key"]
    assert not personal_phrase._tag_pair(["A paper tag and a brass key"], BASE[-1], "free", 8, False)


def test_notebook_and_desktop_keep_bar_prefix_and_original_words_with_a_tap(monkeypatch):
    monkeypatch.setattr(lyrics, "_DICT", {})
    rows = ["{1} "+v for v in BASE]
    q = dict(text="[Verse]\n"+"\n".join(rows), line=3, concept="", start=1, bars=1, bpm=120, scheme=0,
             director=dict(map=chart(120), row=3, material="line", times={"3": 4.5}))
    mobile = json.loads(notebook.analyze(json.dumps(q)))["director"]
    desktop = ask(*rows, tempo=120, tapped=True, bar=2.25)
    assert mobile["personal"]["raw"] == rows[-1]
    assert mobile["insert"] == desktop["insert"] == ["A paper tag, a brass key"]
    assert mobile["placements"] == desktop["placements"]
    assert mobile["bar"] == 3 and mobile["placements"][0][0]["step"] == 4
