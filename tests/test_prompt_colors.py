"""Optional production cues must shape the score without taking over controls."""
import json

import pytest

from sib_studio.core.beatgen import arrangement, engine as E, production, rap, session, voices


CASES = [
    ("Snoop Dogg", "funk rap", "funk", "westcoast"),
    ("Eminem", "cinematic rap", "cinematic", "boombap"),
    ("Lil Wayne", "bass-first rap", "bass_first", "trap"),
    ("Lil Dicky", "conversational rap", "conversational", "trap"),
    ("Cardiff Brothers", "hook-led rap", "crossover", "melodic_trap"),
]


def make(text, seed=6260, **options):
    return E.make_plan(text, seed=seed, beat_vocals=False, environment="off", **options)


@pytest.mark.parametrize("name,description,color,style", CASES)
def test_color_is_a_shared_pocket_and_band(name, description, color, style):
    hint = production.COLORS[color]
    p = make(name + " type beat")
    q = make(description + " beat")
    for plan in (p, q):
        assert plan["style"] == style and plan["length"] == "auto_song"
        assert plan["rap"]["lane"] == hint.lane
        assert plan["rap"]["color"] == color
        assert plan["rap"]["flow"] in hint.flows
        assert hint.tempos[0] <= plan["bpm"] <= hint.tempos[1]
        assert plan["ambience"]["scene"] == "off" and not voices.vocal_parts(plan)
    restored = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p))))
    assert E.arrange(p) == E.arrange(restored)
    assert p["sounds"] == restored["sounds"]
    assert p["rap"] == restored["rap"]


def test_five_references_do_not_fall_back_to_the_same_performance():
    plans = [make(name+" type beat", length="auto_song") for name, *_ in CASES]
    scores = [E.arrange(p)[0] for p in plans]
    for i, score in enumerate(scores):
        assert score not in scores[:i]
    assert len({tuple(p["sounds"][k] for k in ("melody","chords","counter")) for p in plans}) == len(CASES)


@pytest.mark.parametrize("name,description,color,style", CASES)
def test_color_never_forces_length_tempo_flow_or_instruments(name, description, color, style):
    p = make(name+" type beat, 4 bar loop with kalimba at 117 bpm",
             flow="push", sounds={"drums":"kit:rnb", "counter":"live:harp"})
    assert p["length"] == "loop" and p["bpm"] == 117
    assert p["rap"]["flow"] == "push"
    assert p["sounds"]["melody"] == "live:kalimba"
    assert p["sounds"]["drums"] == "kit:rnb" and p["sounds"]["counter"] == "live:harp"
    q = make(name+" type beat", style="drill", length="loop8", bpm=97)
    assert q["style"] == "drill" and q["length"] == "loop8" and q["bpm"] == 97
    assert not (q.get("rap") or {}).get("color")
    assert rap.reference_lane("without "+name) is None
    assert rap.reference_lane("not "+description) is None


def test_omissions_and_other_directions():
    assert rap.reference_lane("avoid Snoop Dogg or Eminem") is None
    assert rap.reference_lane("I don't want an Eminem beat") is None
    assert rap.reference_lane("nothing like Lil Wayne") is None
    assert rap.reference_lane("not Eminem, try Snoop Dogg") == "bay"
    assert not production.select("without Drake", 123)
    assert not production.select("avoid Travis Scott", 123)
    assert make("Eminem country song")["style"] == "country"
    assert make("Snoop Dogg with a beat switch")["direction"] == "switch"
    p = make("Lil Wayne, no 808s, no guitars, without a singer")
    assert p["sounds"]["bass"] != "synth:808"
    assert not voices.vocal_parts(p)


def test_recorded_trios_only_use_real_players_and_polyphonic_accompanists():
    for color in production.COLORS.values():
        for trio in color.trios:
            assert len(set(trio)) == 3
            assert trio[1] not in session.SOLOISTS
            assert all(E.S.available("live:"+name) for name in trio)


def test_two_trap_cues_phrase_differently_over_the_same_unchanged_band():
    p = make("bass-first rap", flow="late", bpm=122, humanize=0)
    q = dict(p, rap=dict(p["rap"], color="conversational"))
    keys = [60, 63, 67]

    def play(plan, i, cut=16):
        bar = arrangement.Bar("Verse", 0, i, 16, False, False, .75, cut)
        return rap.accompany(plan, bar, 0, keys)

    # Bass takes the first downbeat alone. Conversational chords strike
    # with it and answer late in the second bar.
    assert min(t for t, *_ in play(p, 0)) > 0
    assert min(t for t, *_ in play(q, 0)) == 0
    assert min(t for t, *_ in play(p, 1)) == 0
    assert min(t for t, *_ in play(q, 1)) > 8
    assert play(q, 1, cut=8) == []
    assert play(p, 3) == play(q, 3) == []
    assert E.arrange(p)[0]["chords"] != E.arrange(q)[0]["chords"]
    p["design"].pop("studio_pocket")
    assert play(p, 0) == play(q, 0)


def test_explicit_chord_pattern_takes_priority():
    p = make("conversational rap", chord_rhythm="pulse")
    assert not p["playing"]["comp"]
    assert p["chord_rhythm"] == "pulse"
