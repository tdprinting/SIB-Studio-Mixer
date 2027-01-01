"""The shared lyric coach should listen to earlier bars by the writer."""
import json

import pytest

from mobile import notebook
from sib_studio.core import lyrics, writing
from sib_studio.core.beatgen import flow_coach as coach, verse_book as book


def _chart(style="rap", bpm=95):
    return dict(flow=1, style=style, bpm=bpm, form=[["Verse", 16], ["Hook", 8]],
                bars=[[65, 256, 21845, 0, 0]]*24)


def _answer(text, style="rap", bpm=95, **kw):
    return coach.suggest(_chart(style, bpm), material="line", text=text, bars_per_line=1, **kw)


@pytest.mark.parametrize("style,opening,image", [
    ("rap", "I keep an old blue ticket in my jeans", "blue ticket"),
    ("rnb", "Your silver locket’s by the bed", "silver locket"),
    ("country", "Dad taught me on his first guitar", "first guitar"),
    ("trap", "I saved up for a cheap mic", "cheap mic"),
    ("melodic trap", "They wrote my name on a red balloon", "red balloon"),
])
def test_two_original_lines_establish_a_scene_over_several_takes(style, opening, image):
    text = "[Verse]\n{2} "+opening+"\nThe only proof I had it all"
    slow = _answer(text, style)
    fast = _answer(text, style, bpm=158)
    assert image in slow["insert"][0] and image in fast["insert"][0]
    assert slow["lines"][0] == fast["lines"][0] == "The only proof I had it all"
    assert fast["syllables"][1] < slow["syllables"][1]
    answers = []
    for _ in range(4):
        d = _answer(text, style)
        assert d["lines"][0] == text.splitlines()[-1]
        answer, = d["insert"]
        answers.append(answer)
        assert book._STORY_LINES[book._words(answer)] == image.split()[-1]
        assert all(d["placements"])
        text += "\n"+answer
    assert len(set(answers)) == 4


def test_only_the_writers_original_can_become_a_hook():
    line = "My yellow bicycle"
    text = "[Verse]\n{1} "+line
    answer, = _answer(text)["insert"]
    assert "yellow bicycle" in answer
    hook = coach.suggest(_chart(), text=text+"\n"+answer+"\n[Hook]", section="Hook", material="idea")
    assert hook["insert"][0] == line and "yellow bicycle" in hook["insert"][1]
    assert hook["insert"][1] != answer
    for known in (answer, book._RETURNS["train", "rain"][1]):
        empty = coach.suggest(_chart(), text="[Verse]\n"+known+"\n[Hook]", section="Hook", material="idea")
        assert empty["blocked"] and not empty["insert"]


@pytest.mark.parametrize("style,earlier,source,word", [
    ("country", "I found the rain inside your coat", "I caught the last train", "rain"),
    ("rnb", "I heard that tone in my head", "You left a message on my phone", "tone"),
    ("rap", "They heard the track down the stairs", "Inside the booth I had your back", "track"),
    ("trap", "I hate the pay but love the view", "The night shift takes my whole day", "pay"),
    ("melodic trap", "We lost some time to summer heat", "The rent went up another dime", "time"),
])
def test_a_callback_uses_a_real_internal_rhyme_and_fits_the_beat(style, earlier, source, word):
    text = "[Verse]\n"+earlier+"\n{1} "+source
    long = _answer(text, style)
    short = _answer(text, style, bpm=158)
    assert short["syllables"][1] < long["syllables"][1]
    for d in (long, short):
        assert d["treatment"] == "Rhyme callback"
        assert d["lines"][0] == source and d["insert"] == d["lines"][1:]
        assert writing.last_word(d["insert"][0]) == word
        assert coach._rhyme(writing.last_word(source), word) == 2
        assert word in d["rhyme"]
        for lane, (start, width) in zip(d["placements"], d["lanes"]):
            assert lane and all(start <= item["step"] < start+width for item in lane)
    next_line = _answer(text+"\n"+long["insert"][0], style)
    assert next_line["insert"] != long["insert"]
    assert next_line["treatment"] != "Rhyme callback"


def test_alternating_target_and_optional_earlier_word_use_the_performed_slot():
    words = "[Verse]\nI drew a plane on an envelope\nI caught the last train\nMy heels are soaked"
    d = _answer(words, scheme="Two lines up (ABAB)")
    assert "plane" in d["rhyme"] and "train" in d["rhyme"] and "soaked" not in d["rhyme"]
    assert "plane" not in d["insert"][0]  # a cue, no substitution into an unrelated sentence
    when = coach._count(coach._last_stress(d["placements"][1]), d["bar"]-1)
    assert when in d["rhyme"]
    callback = _answer(words.replace("plane", "rain"), scheme="Two lines up (ABAB)")
    assert callback["insert"][0].endswith("rain") and "train" in callback["rhyme"]
    fresh = "[Verse]\nI caught the last train"
    again = "[Verse]\nI drew a plane on an envelope\nI came home late\n[Hook]\nOn my way\n"+fresh
    for scheme in ("Two lines up (ABAB)", "Section rhyme"):
        assert _answer(again, scheme=scheme)["rhyme"] == _answer(fresh, scheme=scheme)["rhyme"]


@pytest.mark.parametrize("earlier", [
    "I don’t see rain tonight", "I never saw rain in July", "I saw Rain in July",
    "I miss the rain", "See https://rain.example/tonight", "Write a verse about rain in July",
    "I kept <b>rain</b> in a jar", "I found rain in July\n[Hook]\nStay\n[Verse]",
    "I saw the rain at dusk\n"+("An ordinary day\n"*8),
])
def test_do_not_borrow_out_of_context(earlier):
    text = "[Verse]\n"+earlier+"\nI caught the last train"
    result = _answer(text)
    assert result["treatment"] != "Rhyme callback"
    assert "“rain”" not in result["rhyme"]
    future = _answer(text+"\nI found rain in July", line_index=len(text.splitlines())-1)
    assert future == result


@pytest.mark.parametrize("line", [
    "I wouldn’t buy a red balloon", "I never had a red balloon",
    "Someone stole the red balloon", "I lost my brother holding a red balloon",
    "A red balloon at our wedding", "A red balloon and the rent is due",
])
def test_do_not_detach_the_image_from_a_negative_or_override_a_specific_event(line):
    d = _answer(line)
    assert d["lines"][0] == line and "red balloon" not in d["insert"][0]


def test_phone_without_a_dictionary_retains_the_writers_tap_and_callback(monkeypatch):
    monkeypatch.setattr(lyrics, "_DICT", {})
    text = "[Verse]\nI found the rain inside your coat\n{1} I caught the last train"
    chart = _chart("country")
    q = dict(text=text, line=2, concept="", bars=1, bpm=90, start=1, scheme=0, sections={},
             director=dict(row=2, material="line", map=chart, times={"2": .5}))
    mobile = json.loads(notebook.analyze(json.dumps(q)))["director"]
    direct = _answer(text, "country", bar=coach.tap_bar(chart, .5), tapped=True)
    assert direct["insert"] == mobile["insert"] == [book._RETURNS["train", "rain"][0]]
    assert direct["placements"] == mobile["placements"]
    assert mobile["placements"][0][0]["step"] == round(.5*95/15)


@pytest.mark.parametrize("fallback", [False, True])
def test_written_scenes_and_rhyme_callbacks_are_short_and_identifiable(monkeypatch, fallback):
    if fallback:
        monkeypatch.setattr(lyrics, "_DICT", {})
    generated = []
    for key, (_, modifiers, verse, hook) in book._OBJECTS.items():
        for word in modifiers.split():
            for j, line in enumerate(verse+hook):
                if key in line:
                    generated.append((key, book._describe(key, word, line), 12 if j < 4 else 8))
    for (scene, word), pair in book._RETURNS.items():
        for j, line in enumerate(pair):
            assert writing.last_word(line) == word
            generated.append((scene, line, 12 if not j else 8))
    seen = set(book._STARTERS)
    seen.update(book._words(s) for _, _, v, h in book._STORIES.values() for s in v+h)
    for key, line, limit in generated:
        norm = book._words(line)
        assert 3 <= lyrics.line_syllables(line) <= limit
        assert norm not in seen and book._STORY_LINES[norm] == key
        seen.add(norm)
