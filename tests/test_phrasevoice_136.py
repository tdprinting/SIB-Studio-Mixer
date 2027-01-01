"""Writer-supplied verse lines, declared facts, scene continuity and delivery."""
import json
from copy import deepcopy

import pytest

from mobile import notebook
from sib_studio.core import lyrics
from sib_studio.core.beatgen import flow_coach as coach, personal_phrase as phrase, verse_book as book


def chart(bpm=92):
    return dict(flow=1, bpm=bpm, style="rap", form=[["Verse", 8]],
                swing=[0.,.17,0.,.17], bars=[[65,4112,21845,257,771] for _ in range(8)])


def answer(text, bpm=92, **options):
    return coach.suggest(chart(bpm), text="[Verse]\n"+text, material="line",
                         bars_per_line=1, bar=1.25, tapped=True, **options)


@pytest.mark.parametrize("source,key", [
    ("I stitched a red thread through my old drum", "stitch"),
    ("Red thread / stitched through my old drum", "stitch"),
    ("I sewed your initials in the sail", "stitch"),
    ("I folded Tucson in a matchbook", "fold"),
    ("I folded Omaha into a napkin", "fold"),
    ("We don’t talk / we tap the pipes", "pipes"),
    ("I left my trumpet in La Paz", "instrument"),
    ("I left my guitar in Boise", "instrument"),
    ("I left my shadow in Des Moines", "shadow"),
    ("I never made it out of Tulsa", "stayed"),
    ("I never made it to Phoenix", "unreached"),
    ("I never set foot in Detroit", "unreached"),
    ("I didnt take that train to Denver", "train"),
    ("I missed the train to Denver", "train"),
    ("I won't take the last train home", "train"),
    ("I train my voice to stay in tune", "practice"),
    ("I never had a red balloon", "absent"),
])
def test_action_and_its_answer_stay_together_at_two_speeds(source, key):
    for bpm, index in ((92,0),(158,2)):
        result = answer(source,bpm)
        a, b = phrase._ACTIONS[key][index:index+2]
        assert result["lines"] == [source,a] and result["insert"] == [a]
        assert result["treatment"] == "Same image" and result["theme"] == "Your idea"
        assert result["placements"][0][0]["step"] == 4 and result["bar"] == 2
        for events, (left, width), n in zip(result["placements"], result["lanes"], result["syllables"]):
            assert len(events) == n and all(left <= e["step"] < left+width for e in events)
        second = answer(source+"\n"+a,bpm)
        assert second["insert"] == [b]
        third = answer(source+"\n"+a+"\n"+b,bpm)
        assert third["blocked"] and not third["insert"]


@pytest.mark.parametrize("line,detail", [
    ("I tied a spoon to my left shoe","left shoe"),
    ("I hid a glass moon in my sleeve","hiding place"),
    ("I carried half a peach to Reno","Reno"),
    ("I heard a copper kettle sing","answers that sound"),
    ("I don't miss the road, I miss the quiet","the quiet"),
    ("I won't play your second fiddle","choose instead"),
    ("I train for miles before the sun","practice"),
    ("I can’t carry all this sky","can’t carry"),
])
def test_question_is_not_a_lyric_and_the_writers_stresses_survive(line,detail):
    d = answer(line)
    assert detail in d["blocked"] and d["choices"] == 0 and d["insert"] == []
    assert d["lines"] == [line,""] and not d["placements"][1]
    assert d["cue"] and d["written"]["placements"] == d["placements"][0]
    assert d["placements"][0][0]["step"] == 4 and d["rhyme"] == ""
    assert answer(line+"\nA later city should have no say",line_index=1) == d


def test_no_unrelated_action_overrides_a_story_or_breaks_a_brief():
    assert answer("I lost my mother in Phoenix")["insert"][0] in book._STORIES["loss"][2]
    assert answer("I caught the train to Denver")["insert"][0] in book._STORIES["train"][2]
    assert answer("I stitched a pocket in the fog",concept="A night shift")["insert"][0] in book._STORIES["work"][2]
    assert answer("I stitched a pocket in the fog",theme="Family")["insert"][0] in book._STORIES["family"][2]
    assert answer("I never stitched your name in my sleeve")["blocked"]
    assert answer("I never made it out of rehab")["blocked"]
    assert not answer("I keep my keys at https://example.com")["lines"][0]
    material = [book._words(s) for lines in phrase._ACTIONS.values() for s in lines]
    assert len(material) == len(set(material))
    assert set(material).isdisjoint(book._STORY_LINES) and set(material).isdisjoint(book._STARTERS)
    assert all(s in phrase._LEADS for s in material)


@pytest.mark.parametrize("source", [
    "I folded Omaha into a napkin", "I heard the copper kettle sing", "I can’t carry all this sky",
])
def test_phone_and_desktop_preserve_prompt_or_answer_without_dictionary(monkeypatch,source):
    monkeypatch.setattr(lyrics,"_DICT",{})
    raw = "{2} "+source
    q = dict(text="[Verse]\n"+raw,line=1,start=1,bars=1,bpm=90,concept="",scheme=0,
             director=dict(row=1,map=chart(120),times={"1":2.5},timed=True,material="line"))
    original = deepcopy(q)
    phone = json.loads(notebook.analyze(json.dumps(q)))["director"]
    desktop = answer(raw,120)
    for field in ("lines","placements","syllables","choices","insert","blocked","cue"):
        assert phone[field] == desktop[field]
    assert phone["personal"]["raw"] == raw and phone["lanes"][0] == [4,32] and q == original
