"""A brief may ask for an exact call and still leave room for the verse."""
from copy import deepcopy
import json

import pytest

from sib_studio.core.beatgen import (
    director, director_memory, director_reply as reply, drums, engine, producer, sub_bass, workstation,
)


def _make(idea, seed=88011, figure="turn", *, role="bare"):
    guide = dict(bpm=106, style="melodic_trap", root=5, scale="minor", figure=figure,
                 shape=dict(version=1, bars=[[6, 5, 4, 6, 0] for _ in range(32)],
                            sections=[[0, 4, 0, 0], [4, 8, 1, 0], [12, 8, 2, 1], [20, 4, 1, 0], [24, 8, 2, 1]]),
                 staging=dict(version=1, kind="handoff", cues=[[4, 4, role], [20, 4, role]]))
    return workstation.compose(False, idea=idea, reference=guide, seed=seed, director="pulse")[0]


@pytest.mark.parametrize("n", range(2, 7))
def test_open_vocal_verse_keeps_requested_number_of_notes_in_hook(n):
    p = _make(f"Full song. {n} note piano hook, leave room for rap.")
    assert p["director"]["opening"] == n and p["design"]["open_hook"]
    score, _ = producer._preview(p, ranking=True)
    assert len([step for step, *_ in score["melody"] if step < 32]) == n
    played = engine.arrange(p)[0]
    assert not any(4*16 <= t < 6*16 for k in ("counter", "melody") for t, *_ in played[k])


@pytest.mark.parametrize("figure", tuple(reply._FIGURES))
def test_bare_verse_quotes_the_call_without_taking_the_whole_verse(figure):
    p = _make("Four note rising piano riff", figure=figure)
    assert p["director"]["response"]["figure"] == figure
    q = deepcopy(p)
    del q["director"]["response"]
    heard, prior = (engine.arrange(plan)[0] for plan in (p, q))
    assert heard["bass"] == prior["bass"] and heard["drums"] == prior["drums"]
    changes = [note for k in ("counter", "melody") for note in heard[k]
               if 64 <= note[0] < 128 and note not in prior[k]]
    assert 1 <= len(changes) <= 8
    sw = drums.swing_for(p)
    for t, length, note, strength in changes:
        assert int(t//16) in (5, 7)
        assert drums.apply_swing(t % 16, sw)+length <= 16.01
        assert length > 0 and 0 < strength <= 127 and 0 < note <= 127
    data = json.loads(json.dumps(engine.serializable_plan(p)))
    assert engine.arrange(engine.deserialize_plan(data))[0] == heard
    data["director"]["response"]["interval"] = 0
    with pytest.raises(ValueError, match="response"):
        engine.deserialize_plan(data)


def test_role_words_destination_and_edits_are_respected():
    p = _make("Three note piano hook, quick runs", figure="bell")
    assert p["director"]["response"]["figure"] == "turn"
    assert "response" not in _make("Three note piano hook, no melodic fills")["director"]
    for key in ("melody", "counter"):
        q = deepcopy(p)
        q["edited_parts"] = [key]
        played = engine.arrange(q)
        del q["director"]["response"]
        assert engine.arrange(q) == played
    assert director.brief("clipped answers")["figure"] == "chop"
    assert director.brief("long answers")["figure"] == "sigh"
    assert director.brief("syncopated replies")["figure"] == "skip"
    assert director.brief("echoing replies")["figure"] == "echo"


def test_a_study_carries_only_a_known_ornament():
    shape = dict(version=1, bars=[[1, 2, 3, 4, 0]]*8, sections=[[0, 8, 1, 0]])
    g = dict(bpm=98., style="boombap", figure="turn", shape=shape)
    assert director_memory.guide(g)["figure"] == "turn"
    for bad in ["private details", {}, ["turn"], False]:
        assert "figure" not in director_memory.guide(dict(g, figure=bad))


def test_bass_settings_do_not_leak_past_a_comma():
    assert sub_bass.pickup_request("Keep the drums moving, deep 808") is None
    assert sub_bass.pickup_request("Punchy drums, deep, moving 808") is True
    assert sub_bass.pickup_request("Give me a moving bass") is True
    assert sub_bass.glide_amount("Guitar sliding, deep bass") is None
    assert sub_bass.glide_amount("Deep, sliding 808") == .85
    assert sub_bass.request("Drums sound dirty, deep 808") == sub_bass.request("deep 808")
