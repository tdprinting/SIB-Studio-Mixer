"""A hook can change its answer without writing over the original motif."""
from copy import deepcopy
import json

import pytest

from mobile import studio
from sib_studio.core.beatgen import (
    director_commands, director_moves as desk, director_score, director_variation as line,
    engine as E, workstation as W,
)


def beat(seed=143, title="full song, grand piano lead, clean electric guitar answers"):
    return W.compose(False, director="auto", idea=title, style="trap", length="auto_song", seed=seed)[0]


@pytest.mark.parametrize(("request_text", "op"), [
    ("Make the final chorus less repetitive", "turn"),
    ("Vary melody in the last hook", "turn"),
    ("Let the reply answer in the last hook", "trade"),
    ("Call and response in the last hook", "trade"),
])
def test_clock_and_source_survive_an_edited_answer(request_text, op):
    p = beat()
    original = deepcopy(p)
    source, n = E.arrange(p)
    nxt, tip = desk.propose(p, request_text)
    assert tip["detail"] and tip["part"]
    assert p == original
    assert studio.edit(p, {"directionEdit": request_text}) == nxt
    saved = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(nxt))))
    after, size = E.arrange(saved)
    m = saved["directions"]["moves"][0]
    a, b = m["windows"][0]
    assert m["action"] == op
    assert a <= tip["first"] < b
    assert size == n and after != source
    for lane in ("bass", "chords", "drums"):
        assert source[lane] == after[lane]
    def line_clock(events):
        return sorted((t, d) for k in ("melody", "counter") for t, d, _, _ in events[k])
    assert line_clock(source) == line_clock(after)
    for lane in ("melody", "counter"):
        assert all(a*16 <= t < b*16 for t, *_ in set(after[lane]) ^ set(source[lane]))
    if op == "trade":
        assert len(after["counter"]) > len(source["counter"])
    else:
        assert after["counter"] == source["counter"]
    assert E.arrange(desk.undo(nxt)) == (source, n)
    assert E.pattern_for_editing(nxt)["melody"] == E.pattern_for_editing(p)["melody"]


def test_automatic_review_only_changes_a_repeated_ending():
    p = beat(title="Full dark trap song with a piano hook and a nylon guitar reply", seed=918)
    old = deepcopy(p)
    window = old["director"].pop("reprise")
    a, b = window
    original, _ = E.arrange(old)
    changed, _ = E.arrange(p)
    assert line.repeated(original["melody"], E.sections(old)) == [a, b]
    delta = [(left, right) for left, right in zip(original["melody"], changed["melody"]) if left != right]
    assert len(delta) == 1
    before, after = delta[0]
    assert (a+2)*16 <= after[0] < b*16 and before[:2] == after[:2] and before[3] == after[3]
    assert 1 <= abs(before[2]-after[2]) <= 7
    assert E.arrange(E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p)))))[0] == changed


def test_keep_the_lead_overrides_new_requests_and_does_not_retime_source_audio():
    p = beat(title="Full trap song, keep the hook, grand piano lead")
    assert "reprise" not in p["director"]
    for key in ("sketch", "reference", "vocal_hook", "instrument_clip", "songbook"):
        assert not line.allowed(dict(p, **{key: True}), "melody")
    for k in ("melody", "chords"):
        edited = dict(p, edited_parts=[k])
        assert not line.allowed(edited, "melody")
    assert not line.allowed(dict(p, edited_parts=["counter"]), "melody", trade=True)
    assert not line.allowed(dict(p, sounds=dict(p["sounds"], counter=p["sounds"]["melody"])), "melody", True)


def test_invalid_moves_and_handwritten_onsets_cannot_be_rewritten():
    p = beat()
    move = director_commands.parse(p, E.sections(p), "End lower in bar 1")
    assert move["amount"] == -1
    for bad in (dict(lane="bass"), dict(amount=True), dict(amount=-2), dict(action="trade")):
        with pytest.raises(ValueError):
            desk.check(dict(version=1, form=[["Hook", 4]], moves=[{**move, **bad}]))
    with pytest.raises(ValueError):
        director_score.check(dict(version=1, mode="space", reprise=[-1, 3]))


@pytest.mark.parametrize("name", ["chimes", "church bells", "chime"])
def test_chimes_are_the_recorded_player(name):
    p = beat(title=f"Full atmospheric trap. {name} lead, sustained warm Stage 73 chords, soft glass replies.")
    assert p["sounds"]["melody"] == "live:chimes"
