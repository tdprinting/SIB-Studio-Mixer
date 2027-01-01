"""Musician feedback reaches the reversible score editor. No audio or devices."""
from copy import deepcopy
import json

import pytest

from mobile import studio
from sib_studio.core.beatgen import director_commands as cmd, director_moves as desk, engine, workstation


FORM = [("Intro", 4), ("Verse", 8), ("Pre-Hook", 4), ("Hook", 4), ("Verse", 8), ("Hook", 4)]
PLAN = dict(sounds=dict(melody="live:grand", counter="live:guitar", chords="live:strings"))
VERSES, LAST, ALL = [[4, 12], [20, 28]], [[28, 32]], [[0, 32]]


@pytest.mark.parametrize("words,action,lane,amount,windows", [
    ("the verses are too busy", "space", "all", 0, VERSES),
    ("both verses feel cluttered", "space", "all", 0, VERSES),
    ("the second verse sounds too crowded", "space", "all", 0, [[20, 28]]),
    ("make more room for my vocals", "space", "all", 0, VERSES),
    ("give my vocals room to breathe", "space", "all", 0, VERSES),
    ("leave room in the 2nd verse for me to rap", "space", "all", 0, [[20, 28]]),
    ("my vocals need more room in the last chorus", "space", "all", 0, LAST),
    ("bigger last hook", "lift", "all", 0, LAST),
    ("the final chorus doesn’t hit hard enough", "lift", "all", 0, LAST),
    ("make the 1st hook hit harder", "lift", "all", 0, [[16, 20]]),
    ("I want the last hook to be bigger", "lift", "all", 0, LAST),
    ("bring my melody forward", "level", "melody", 2, ALL),
    ("bring the lead in the last hook forward by 2.5 dB", "level", "melody", 2.5, LAST),
    ("make my melody stand out in verse one", "level", "melody", 2, [[4, 12]]),
    ("the piano is buried in the mix", "level", "melody", 2, ALL),
    ("I can’t hear the lead in the pre-chorus", "level", "melody", 2, [[12, 16]]),
    ("the hats aren’t loud enough in bars 4–8", "level", "hat", 2, [[3, 8]]),
    ("my bass feels too loud", "level", "bass", -2, ALL),
    ("pull the guitar back a bit in the mix", "level", "counter", -2, ALL),
    ("less busy drums", "thin", "drums", 0, ALL),
    ("the drums in the second verse are a little too busy", "thin", "drums", 0, [[20, 28]]),
    ("I want the hi-hats to be less busy", "thin", "hat", 0, ALL),
    ("make the drums not as busy only in the first verse", "thin", "drums", 0, [[4, 12]]),
    ("the drum pattern sounds too dense in verse 2 only", "thin", "drums", 0, [[20, 28]]),
    ("before the last hook, add a fill", "fill", "drums", 0, [[27, 28]]),
    ("before verse two, give me a one-beat break", "stop", "all", 4, [[19, 20]]),
    ("no bass in verse 1", "mute", "bass", 0, [[4, 12]]),
])
def test_feedback_is_an_existing_action(words, action, lane, amount, windows):
    assert cmd.parse(PLAN, FORM, words) == dict(action=action, lane=lane, amount=amount, windows=windows)


@pytest.mark.parametrize("words", [
    "do not mute the drums", "don't make the last hook bigger", "the hats aren't too busy",
    "less busy drums except in the first verse", "the drums are not too busy",
    "the lead isn’t buried", "I don't need space for my vocals", "no more drums",
    "before the last hook, mute the bass", "mute bass before verse 2", "before the intro, add a fill",
    "mute everything in the hook", "pull the drums out", "bring the drums back",
    "bring my melody forward by 7 dB", "bring the melody forward and mute everything",
    "mute hats in both verses 2", "mute the bass in both bridges", "less busy drums in verse 3",
    "make the last hook bigger and less busy", "mute bass for the last 2 hooks",
])
def test_unsupported_negated_and_ambiguous_intents_fail_closed(words):
    with pytest.raises(ValueError):
        cmd.parse(PLAN, FORM, words)


def test_both_is_not_an_arbitrary_number_and_instruments_must_be_unique():
    with pytest.raises(ValueError):
        cmd.parse(PLAN, FORM+[("Hook", 8)], "mute bass in both hooks")
    with pytest.raises(ValueError, match="Which piano"):
        cmd.parse(dict(sounds=dict(PLAN["sounds"], chords="live:felt")), FORM, "bring the piano forward")


@pytest.mark.parametrize("words, expected", [
    ("the verses are too busy and the last hook needs more energy",
     [("space", "all", VERSES), ("lift", "all", LAST)]),
    ("less busy drums in verse two, bigger last hook",
     [("thin", "drums", [[20, 28]]), ("lift", "all", LAST)]),
    ("in verse two, the drums are too busy. In the last hook, bring my melody forward.",
     [("thin", "drums", [[20, 28]]), ("level", "melody", LAST)]),
    ("the kick is too loud but the lead is too quiet in verse 1",
     [("level", "kick", [[4, 12]]), ("level", "melody", [[4, 12]])]),
    ("lock kick and bass, place the clap on 2 and 4 in bar 12 and make the drums less busy",
     [("lock", "rhythm", [[11, 12]]), ("hit", "clap", [[11, 12]]), ("thin", "drums", [[11, 12]])]),
])
def test_clause_and_scope_boundaries(words, expected):
    moves = [cmd.parse(PLAN, FORM, part) for part in cmd.clauses(cmd._normalize(words))]
    assert [(m["action"], m["lane"], m["windows"]) for m in moves] == expected


@pytest.fixture(scope="module")
def take():
    return workstation.compose(False, director="auto", idea="full song, grand piano lead, clean electric guitar answers",
                               style="trap", length="auto_song", seed=143)[0]


def test_feedback_is_grouped_reversible_and_reopens_in_the_phone_editor(take):
    original = deepcopy(take)
    words = "the verses are too busy, bring my melody forward in the first hook and bigger last hook"
    result, info = desk.propose(take, words)
    edits = result["directions"]["moves"]
    assert [m["action"] for m in edits] == ["space", "level", "lift"]
    assert len(info["auditions"]) == 3
    assert result == studio.edit(take, dict(directionEdit=words))
    restored = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(result))))
    assert desk.undo(restored).get("directions") is None
    assert studio.edit(result, dict(directionEdit="undo")) == original == take


def test_repeated_feedback_does_not_double_a_ride(take):
    words = "the verses are too busy, make room for my vocals"
    assert desk.propose(take, words) == desk.propose(take, "leave room in the verses")
    pair = "less busy drums in verse 1, simplify the drums in verse 1 and lift the final chorus"
    result = desk.apply(take, pair)
    assert len(result["directions"]["moves"]) == 2
    assert desk.undo(result) == take
    words += " and lift the verses"
    with pytest.raises(ValueError, match="conflict"):
        desk.propose(take, words)


def test_opposite_rides_in_separate_phrases_are_valid(take):
    result = desk.apply(take, "the melody is too loud in the first hook and bring the lead forward in the last hook")
    assert [m["amount"] for m in result["directions"]["moves"]] == [-2, 2]
    assert desk.undo(result) == take


def test_thin_only_the_requested_drums(take):
    result = desk.apply(take, "less busy drums in verse 1")
    before, _ = engine.arrange(take)
    after, _ = engine.arrange(result)
    assert 0 < len(after["drums"]) < len(before["drums"])
    assert all(before[k] == after[k] for k in cmd.LANES[1:])
    first, last = result["directions"]["moves"][0]["windows"][0]
    assert all(first <= desk.drums._slot(*n[:2])[0] < last
               for n in set(before["drums"]) - set(after["drums"]))


@pytest.mark.parametrize("words", [
    "make more room for my vocals and bigger last hook",
    "bring my melody forward and lower the lead",
    "the kick is too loud and mute the kick",
    "the verses are too busy and don't mute the lead",
    "less busy drums and bring my melody forward by 12 dB",
    "the verses are too busy and lower the bass and bigger last hook",
])
def test_no_partial_or_contradictory_batch(take, words):
    original = deepcopy(take)
    with pytest.raises(ValueError):
        desk.propose(take, words)
    assert original == take
