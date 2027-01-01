"""The shared offline writer keeps the event, the voice and the order of the bars."""
import json

import pytest

from mobile import notebook
from sib_studio.core import lyrics
from sib_studio.core.beatgen import flow_coach as coach, verse_book as book


def _chart(style, tempo):
    return dict(flow=1, style=style, bpm=tempo, form=[["Verse", 12], ["Hook", 8]],
                bars=[[65, 256, 21845, 0, 0]]*20)


@pytest.mark.parametrize("source,scene", [
    ("I buried my father on a Sunday", "loss"),
    ("I lost my little brother", "loss"),
    ("I gave up on music when my brother passed", "loss"),
    ("I miss my dad since he passed", "loss"),
    ("Losing my best friend to the streets", "loss"),
    ("My grandpa passing away", "loss"),
    ("Since my little sister’s passing", "loss"),
    ("The death of my older sister", "loss"),
    ("My little sister died in the car", "loss"),
    ("I lost my little brother to prison", "collect"),
    ("My ex-wife left me for my best friend", "breakup"),
    ("I gave up on love after my ex left me", "breakup"),
    ("My husband left me at the house", "breakup"),
    ("I didn’t get a chance to say goodbye to my dad", "unsaid"),
    ("I signed the divorce papers at the door", "papers"),
    ("I lived out of my old truck", "backseat"),
])
def test_specific_event_beats_a_stray_setting_and_survives_the_next_line(source, scene):
    assert book.topic(source) == book._STORIES[scene][0]
    draft = "[Verse]\n{2} " + source
    answers = []
    for _ in range(2):
        d = coach.suggest(_chart("rap", 91), text=draft, material="line", bars_per_line=1)
        assert d["lines"][0] == (answers[-1] if answers else source)
        answer, = d["insert"]
        assert answer in book._STORIES[scene][2] and answer not in answers
        answers.append(answer)
        draft += "\n" + answer


@pytest.mark.parametrize("source,exclude", [
    ("I lost my little brother’s coat", "loss"),
    ("I lost my best friend's truck", "loss"),
    ("Dad passed on his first guitar", "loss"),
    ("We passed on the house by the road", "loss"),
    ("My mom died laughing", "loss"),
    ("I lost my son in the crowd", "loss"),
    ("I almost lost my mother", "loss"),
    ("I never slept in my truck", "backseat"),
    ("I don’t live in my car", "backseat"),
    ("My car died on the highway", "loss"),
    ("I lost my little brother to jail", "loss"),
])
def test_avoid_inventing_an_event_from_a_possession_negation_or_idiom(source, exclude):
    assert book._story(source, "", "", ()) != exclude


@pytest.mark.parametrize("fallback", [True, False])
@pytest.mark.parametrize("brief,scene", [
    ("Write four bars about sleeping in my car", "backseat"),
    ("Give me a verse about losing my mom in the spring", "loss"),
    ("Write a rap verse about never getting to say goodbye", "unsaid"),
    ("Write a country verse about signing the divorce papers", "papers"),
])
def test_four_bars_in_order_at_two_speeds_and_a_hook(brief, scene, fallback, monkeypatch):
    if fallback:
        monkeypatch.setattr(lyrics, "_DICT", {})
    _, _, verse, hook = book._STORIES[scene]
    for style, tempo, start in (("country", 84, 0), ("trap", 158, 4)):
        base = _chart(style, tempo)
        draft = "[Verse]"
        for at in (start, start+2):
            d = coach.suggest(base, text=draft, concept=brief, bars_per_line=1, material="idea")
            assert d["insert"] == list(verse[at:at+2])
            assert all(len(lane) == n and all(left <= e["step"] < left+width for e in lane)
                       for lane, n, (left, width) in zip(d["placements"], d["syllables"], d["lanes"]))
            draft += "\n" + "\n".join(d["insert"])
        chorus = coach.suggest(base, text=draft+"\n[Hook]", concept=brief, bars_per_line=1,
                               material="idea", section="Hook")
        assert chorus["bar"] == 13 and tuple(chorus["insert"]) in (hook[:2], hook[2:])


def test_breath_keeps_the_link_word_with_its_clause():
    d = coach.suggest(None, concept="I miss my dad since he passed", material="idea")
    assert d["insert"] == ["I miss my dad", "since he passed"]


def test_a_rhyme_does_not_send_the_punch_line_out_first_or_skip_the_other_full_pair():
    chart = _chart("rap", 92)
    draft = "We signed the divorce papers on the line"
    # "Line" repeats the first setup and "mine" would jump to the payoff.
    # Both halves of the other couplet are available.
    pair = book._STORIES["papers"][2][2:4]
    for answer in pair:
        d = coach.suggest(chart, text=draft, material="line", bars_per_line=1)
        assert d["insert"] == [answer]
        draft += "\n" + answer
    # The last word 'fall' lands on 'call' in the second full couplet.
    # Give it its actual partner, then use the other full pair.
    draft = "I lost my mama in the fall"
    full = book._STORIES["loss"][2][:4]
    for answer in full[2:]+full[:2]:
        d = coach.suggest(chart, text=draft, material="line", bars_per_line=1)
        assert d["insert"] == [answer]
        draft += "\n" + answer


def test_notebook_preserves_tap_and_words_without_a_dictionary(monkeypatch):
    monkeypatch.setattr(lyrics, "_DICT", {})
    chart = _chart("trap", 150)
    raw = "{2} I couldn’t say goodbye to my dad"
    text = "[Verse]\n"+raw+"\nA future line about our wedding"
    q = dict(text=text, line=1, concept="", bars=1, bpm=90, start=1, scheme=0, sections={},
             director=dict(row=1, material="line", map=chart, times={"1": 3.6}))
    phone = json.loads(notebook.analyze(json.dumps(q)))["director"]
    desktop = coach.suggest(chart, text=text, line_index=1, bar=coach.tap_bar(chart, 3.6),
                            material="line", bars_per_line=1, tapped=True)
    assert phone["personal"]["raw"] == raw and phone["lines"][0] == raw[4:]
    assert phone["insert"] == desktop["insert"] == [book._STORIES["unsaid"][2][4]]
    assert phone["placements"] == desktop["placements"]
    assert phone["bar"] == 3 and phone["placements"][0][0]["step"] == 4
