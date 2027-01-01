"""Offline lyric continuity, from a first bar through a hook and back."""
import json

import pytest

from mobile import notebook
from sib_studio.core import lyrics, writing
from sib_studio.core.beatgen import flow_coach as coach, verse_book as book


def _song(bpm=92):
    return dict(flow=1, style="trap", bpm=bpm, form=[["Verse", 8], ["Hook", 8], ["Verse", 8]],
                bars=[[65, 256, 21845, 0, 0]]*24)


def _reply(words, **kw):
    return coach.suggest(_song(), text=words, material="line", bars_per_line=1, **kw)


def test_spellings_tags_and_prior_lines_survive_a_connected_personal_verse():
    source = "my dad’s red truck"
    text = "[Verse]\n{1} "+source
    answers = []
    for _ in range(4):
        take = _reply(text)
        answer, = take["insert"]
        assert take["lines"] == [answers[-1] if answers else source, answer]
        assert take["written"]["line_index"] == 1+len(answers)
        assert all(take["placements"]) and take["choices"] == 5
        answers.append(answer)
        text += "\n"+answer
    assert tuple(answers) == book._STORIES["motor"][2][:4]
    assert len(set(answers)) == 4
    assert "dash" in answers[0] and "pavement" in answers[2]
    hook = coach.suggest(_song(), text=text+"\n[Hook]", concept=source, material="idea", section="Hook")
    assert hook["insert"] == [source, book._STORIES["motor"][3][0]]
    assert hook["bar"] == 9
    next_hook = _reply(text+"\n[Hook]\n"+"\n".join(hook["insert"]), section="Hook")
    assert next_hook["insert"] == [book._STORIES["motor"][3][1]]


def test_using_the_same_idea_continues_accepted_bars_without_a_separate_history():
    concept = "Recording alone after midnight"
    args = dict(material="idea", concept=concept, bpm=92)
    first = coach.suggest(None, **args)
    draft = "\n".join(first["insert"])
    again = coach.suggest(None, text=draft, **args)
    assert first["lines"][0] == concept
    assert first["lines"][1:] + again["lines"] == list(book._STORIES["studio"][2][:3])
    assert again["treatment"] == "Next two lines"
    assert not set(first["insert"]) & set(again["insert"])
    assert coach.suggest(None, text="", **args) == first
    assert coach.suggest(None, text=draft+"\n[Hook]\nNever tell the answer", line_index=1, **args) == again


@pytest.mark.parametrize("idea,story", [
    ("Two jobs and the rent is still late", "rent"),
    ("My wife and I on our wedding day", "wedding"),
    ("Fighting my demons", "mind"),
    ("I lost my mother last summer", "loss"),
    ("I lost my dad's truck", "motor"),
    ("I don't trust anybody after what they did", "trust"),
    ("Broke but my daughter still thinks I'm rich", "wallet"),
    ("Lost my job", "jobloss"),
    ("Arizona", "desert"),
    ("A long distance love", "longdistance"),
])
def test_replies_use_the_specific_image_and_leave_the_line_alone(idea, story):
    d = _reply(idea)
    assert d["lines"][0] == idea
    assert d["insert"][0] in book._STORIES[story][2]
    assert "syllables" not in d["insert"][0]
    personal = coach.suggest(None, concept=idea, material="idea", bpm=92)
    assert personal["lines"][0] == idea


def test_faster_bars_get_shorter_answers_but_the_same_motif():
    def line(bpm, bars):
        return coach.suggest(_song(bpm), material="idea", concept="my dad's red truck", bars_per_line=bars)
    slow, tight, wide = line(90, 1), line(158, 1), line(158, 2)
    assert all("dash" in x["insert"][1] for x in (slow, tight, wide))
    assert tight["syllables"][1] < min(slow["syllables"][1], wide["syllables"][1])
    for d in (slow, tight, wide):
        for row, (start, width), n in zip(d["placements"], d["lanes"], d["syllables"]):
            assert len(row) == n and all(start <= x["step"] < start+width for x in row)
            assert all(a["time"] < b["time"] for a, b in zip(row, row[1:]))
    if slow["placements"][0][-1]["beat"] != slow["placements"][1][-1]["beat"]:
        assert "same count" not in slow["rhyme"]


def test_each_original_starter_has_a_new_pair_and_a_matching_refrain():
    seen = set()
    rhymes = 0
    for theme in book.THEMES:
        extensions = book._FOLLOW[theme]
        assert len(extensions) == 5
        for i, pair in enumerate(extensions):
            opening, refrain = book._SCENES[theme][i]
            used = {book._words(s) for s in opening}
            assert book._continue(theme, i, used) == pair
            assert not set(pair).intersection(opening+refrain)
            assert all(7 <= lyrics.line_syllables(s) <= 12 for s in pair)
            assert all(book._STARTERS[book._words(s)] == (theme, i, False) for s in pair)
            assert not seen.intersection(pair)
            seen.update(pair)
            rhymes += coach._rhyme(*map(writing.last_word, pair)) > 0
    assert rhymes >= 70


@pytest.mark.parametrize("theme,style,take", [
    ("Family", "rap", 0), ("Love", "rnb", 0), ("Road", "country", 2), ("Money", "melodic_trap", 3)
])
def test_second_pair_and_hook_follow_a_chosen_starter(theme, style, take):
    params = dict(theme=theme, style=style)
    lead = coach.suggest(None, **params, take=take)
    verse = "[Verse]\n"+"\n".join(lead["insert"])
    extension = coach.suggest(None, text=verse, **params)
    assert extension["lines"] == list(book._FOLLOW[theme][book._order(style)[take]])
    assert _reply(verse)["insert"] == extension["lines"][:1]
    verse += "\n"+"\n".join(extension["insert"])
    hook = coach.suggest(None, text=verse+"\n[Hook]", section="Hook", style=style)
    assert hook["theme"] == theme
    assert tuple(hook["insert"]) == book.pairs(theme, style, "Hook")[take]


def test_short_and_long_material_are_distinct_and_singable():
    all_lines = []
    for _, _, verse, hook in book._STORIES.values():
        assert len(verse) == 8 and len(hook) == 4
        for j, line in enumerate(verse+hook):
            assert 3 <= lyrics.line_syllables(line) <= (12 if j < 4 else 8)
            assert line[0].isupper() and line[-1].isalpha() and "\n" not in line
            all_lines.append(book._words(line))
    assert len(all_lines) == len(set(all_lines))
    assert not set(all_lines).intersection(book._STARTERS)
    assert set(book._STORY_TOPICS) == set(book.THEMES)


def test_phone_and_core_share_context_and_preserve_the_tapped_line_without_dictionary(monkeypatch):
    monkeypatch.setattr(lyrics, "_DICT", {})
    text = "[Verse]\nI lost my job\n"+book._STORIES["jobloss"][2][0]
    data = _song()
    q = dict(text=text, line=2, concept="", bars=1, bpm=90, start=1, scheme=0, sections={},
             director=dict(row=2, material="line", map=data, times={"2": .5}))
    mobile = json.loads(notebook.analyze(json.dumps(q)))["director"]
    direct = coach.suggest(data, material="line", text=text, line_index=2, bars_per_line=1,
                           bar=coach.tap_bar(data, .5), tapped=True)
    assert mobile["insert"] == direct["insert"] == [book._STORIES["jobloss"][2][1]]
    assert mobile["placements"] == direct["placements"]
    assert mobile["placements"][0][0]["step"] == round(.5*92/15)
    assert "tap" in mobile["note"]
