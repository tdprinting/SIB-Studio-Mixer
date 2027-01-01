"""Personal lyric endings stay personal. A new line can keep the same image."""
import json

import pytest

from mobile import notebook
from sib_studio.core import lyrics, writing
from sib_studio.core.beatgen import flow_coach, verse_book as book


@pytest.mark.parametrize("fallback", [False, True])
def test_original_slot_and_variant_are_known_in_both_dictionaries(monkeypatch, fallback):
    if fallback:
        monkeypatch.setattr(lyrics, "_DICT", {})
    existing = set(book._STARTERS)
    existing.update(book._words(s) for _, _, verse, hook in book._STORIES.values() for s in verse+hook)
    for key, variants in book._ALTERNATE_LINES.items():
        _, _, base, hook = book._STORIES[key]
        for i, alternate in variants.items():
            end, alt_end = (writing.last_word(s) for s in (base[i], alternate))
            assert end != alt_end and 7 <= lyrics.line_syllables(alternate) <= 12
            assert book._words(alternate) not in existing
            existing.add(book._words(alternate))
            assert book._STORY_LINES[book._words(alternate)] == key
            personal = "i wrote a line ending in " + end
            def material(*rows):
                return book._material(key, "", "", rows)
            assert material(personal) == (base[:i]+(alternate,)+base[i+1:],hook)
            assert material(personal, book._words(base[i])) == (base, hook)
            assert material(personal, "i also sang "+alt_end) == (base, hook)
            assert material(personal, *(["a later lyric"]*8)) == (base, hook)
            assert material(book._words(alternate), *(["a later lyric"]*8))[0][i] == alternate
            # The writer should never be offered a generated line as their own title.
            v = flow_coach.suggest(None, text=f"[Verse]\n{alternate}\n[Hook]", section="Hook", material="idea")
            assert v["blocked"] and not v["insert"]


@pytest.mark.parametrize("first,idea,scene,steps", [
    ("Three flights up, we're dancing wall to wall", "Dance party in a tiny place", "party", 2),
    ("Six feet of cable on a hardwood floor", "A studio above a quiet neighbor", "studio", 1),
    ("Clipped a playing card against the wheel", "A rusty bicycle with a bent playing card", "bicycle", 1),
])
def test_four_line_verse_survives_a_real_reply_and_tap(monkeypatch, first, idea, scene, steps):
    monkeypatch.setattr(lyrics, "_DICT", {})
    chart = dict(flow=1, style="trap", bpm=100, form=[["Verse", 12]], bars=[[65,256,21845,0,0]]*12)
    text, endings = "[Verse]\n"+first, {writing.last_word(first)}
    for j in range(1,4):
        q = dict(text=text, concept=idea, line=j, start=1, bars=steps, scheme=0, bpm=100,
                 director=dict(row=j, material="line", map=chart,times={str(j):.6+2.4*(j-1)*steps}))
        phone = json.loads(notebook.analyze(json.dumps(q)))["director"]
        desktop = flow_coach.suggest(chart, text=text, material="line", concept=idea, line_index=j,
                                     bar=.25+(j-1)*steps, bars_per_line=steps, tapped=True)
        assert desktop["lines"][0] == text.splitlines()[-1]
        assert phone["insert"] == desktop["insert"] and phone["placements"] == desktop["placements"]
        assert phone["placements"][0][0]["step"] == 4
        reply, = phone["insert"]
        assert book._STORY_LINES[book._words(reply)] == scene and writing.last_word(reply) not in endings
        endings.add(writing.last_word(reply))
        text += "\n"+reply
    assert any(s in text for s in book._ALTERNATE_LINES[scene].values())


def test_future_or_previous_verse_cannot_steer_a_current_ending():
    opening = book._STORIES["studio"][2][0]
    words = "[Verse]\nA witness on the floor\n[Verse]\n"+opening+"\nMy shoes touch the floor"
    d = flow_coach.suggest(None, text=words, line_index=3, material="line", bars_per_line=1)
    assert d["insert"] == [book._STORIES["studio"][2][1]]
