"""The acoustic wrist and the lead guitarist use a common, editable chart."""
from dataclasses import replace

import pytest

from mobile import studio
from sib_studio.core.beatgen import (
    arrangement, country_player, drums, engine, guitar, performance, session, song_lead, workstation,
)
from test_groove_120 import midi_tracks


@pytest.fixture(scope="module")
def road():
    plan, = workstation.compose(
        False, style="country", country_feel="highway", bpm=116, seed=1125,
        length="auto_song", idea="An open road country rock instrumental",
        sounds={"melody": "live:twang", "chords": "live:steelgtr"},
    )
    assert country_player.band_performance(plan) == "highway"
    return plan


def test_stroke_crosses_the_three_then_rests_for_a_fill_or_a_lead(road):
    p = dict(road, design=dict(road["design"], motif=0))
    bar = arrangement.Bar("Hook", 0, 0, 8, False, False, .98, 16, root_pc=2)
    strings = {45: 1, 50: 2, 57: 3, 62: 4, 66: 5}
    bass = [(0, 7, 38), (8, 14, 33)]

    def hand(cue=bar, low=bass, front=()):
        return country_player.backbeat(p, cue, strings, (57, 62), low, front, .08)

    first, up, reply = hand()
    assert [s[1] for s in (first, up, reply)] == [0, 6, 12]
    assert not first[-1] and up[-1] and not reply[-1]
    assert up[2] > 8 and up[3] < first[3] and len(up[0]) <= 2
    assert [s[1] for s in hand(low=bass+[(14, 15, 36)])] == [0, 6]
    assert [s[1] for s in hand(front=[(1, 3, 76), (8, 11, 74)])] == [0, 6]
    assert [s[1] for s in hand(replace(bar, role="Verse"))] == [0, 10]
    assert [s[1] for s in hand(replace(bar, i=3))] == [0]
    assert hand(replace(bar, role="Verse", i=3)) == []


def test_small_slides_and_bends_use_the_actual_chord_and_keep_the_gap(road):
    p = dict(road, root=0, scale="major", bpm=104)
    bar = arrangement.Bar("Hook", 0, 0, 8, False, False, .98, 16, root_pc=0)
    chart = [(replace(bar, i=i), {0, 4, 7}, ()) for i in range(8)]
    chart[5] = replace(bar, i=5, root_pc=2), {2, 5, 9}, ()
    melody = [(0, 2, 60, 85), (8, 4, 64, 85), (24, 4, 67, 85),
              (48, 2.5, 69, 80), (52, 4, 67, 82), (88, 4, 65, 84)]

    def line(plan=p):
        notes = guitar.Notes()
        notes.extend(melody)
        country_player.mark_electric(plan, notes, chart)
        assert notes == melody
        return notes

    score = line()
    assert score.landings == {(8, 64): ("bend", -2), (52, 67): ("slide", 2), (88, 65): ("bend", -1)}
    excerpt = arrangement.excerpt({"melody": score}, [(48, 48)])
    assert excerpt["melody"].landings == {(4, 67): ("slide", 2), (40, 65): ("bend", -1)}
    assert not line(dict(p, humanize=0.)).landings
    assert not line(dict(p, edited_parts=["melody"])).landings
    assert not line(dict(p, guitar=dict(p["guitar"], mode="written"))).landings
    assert not line(dict(p, guitar=dict(p["guitar"], bends=False, slides=False))).landings
    chart[5] = replace(bar, i=5, root_pc=2), {2, 9}, ()
    assert (88, 65) not in line().landings


def test_live_sticks_follow_the_band_but_an_explicit_kit_always_wins():
    for feel in ("shuffle", "radio", "highway"):
        assert "livesticks" in session.kit_choices("country", feel, focused=True)
        assert "livesticks" not in session.kit_choices("country", feel, focused=False)
    for feel in ("brushes", "porch", "train", "trap"):
        assert "livesticks" not in session.kit_choices("country", feel, focused=True)

    opts = dict(style="country", country_feel="shuffle", bpm=104, seed=10432)
    automatic = workstation.compose(True, **opts)
    assert {p["sounds"]["drums"] for p in automatic} == {"kit:livesticks", "kit:country"}
    for p in automatic:
        restored = studio.portable(engine.deserialize_plan(engine.serializable_plan(p)))
        assert restored["sounds"]["drums"] == p["sounds"]["drums"]
    pinned = workstation.compose(True, **opts, sounds={"drums": "kit:roadhouse"})
    assert all(p["sounds"]["drums"] == "kit:roadhouse" for p in pinned)
    blocked, = workstation.compose(False, **opts, idea="country shuffle without a live sticks kit")
    assert blocked["sounds"]["drums"] != "kit:livesticks"


def test_open_shuffle_keeps_a_swung_pickup_and_passes_the_downbeat_to_the_bass():
    takes = workstation.compose(True, style="country", country_feel="shuffle", bpm=104, seed=10432)
    space = next(p for p in takes if p.get("take") == "Space")
    before = dict(space, design={k: v for k, v in space["design"].items() if k != "country_groove"})
    old, _ = engine.arrange(before)
    score, _ = engine.arrange(space)
    start = round(next(t for t, label in engine.section_markers(space) if label == "Verse 1")
                  * space["bpm"] / 15)
    hats = {round(t) for t, voice, _ in score["drums"] if voice == "hat"}
    assert {start+6+16*i for i in range(4)} <= hats
    assert drums.apply_swing(6, drums.swing_for(space)) == pytest.approx(6+2/3)
    assert score["bass"] == old["bass"] and score["melody"] == old["melody"]
    assert not engine.score_changes(score, engine.arrange(studio.portable(space))[0])

    def strings(s):
        return [(m, s.fingers[t, m]) for t, _, m, _ in s if start <= t < start+32]

    assert strings(score["chords"]) == strings(old["chords"])
    assert [round(t-start) for t, *_ in score["chords"] if start <= t < start+32] == [4, 4, 20, 22]


def test_single_fiddle_answer_must_have_time_to_speak(road):
    p = dict(road, sounds=dict(road["sounds"], counter="live:solo"))
    bar = arrangement.Bar("Hook", 1, 3, 8, False, False, .98, 16, root_pc=2)

    def response(time, plan=p):
        return song_lead.reply(plan, bar, [(time, 2.2, 78, 73)], {2, 6, 9},
                               {"melody", "counter", "bass"}, False, [(4, 4., 74, 85)])

    assert not response(13)
    t, length, pitch, _ = response(10)[0]
    assert t == 10 and pitch == 78 and length*15/p["bpm"] >= .449
    assert response(13, dict(p, humanize=0.))[0][1] == 2.2
    assert response(13, dict(p, design=dict(p["design"], manual_answer=1)))[0][1] == 2.2
    assert response(13, dict(p, sounds=dict(p["sounds"], counter="live:grand")))[0][1] == 2.2


def test_new_country_playing_survives_the_phone_the_cache_and_midi(road, tmp_path):
    old = dict(road, design={k: v for k, v in road["design"].items() if k != "country_groove"})
    before, _ = engine.arrange(old)
    score, count = engine.arrange(road)
    assert not before["melody"].landings
    assert score["melody"].landings and score["melody"] == before["melody"]
    assert engine.score_changes(before, score) == {"chords", "melody"}
    assert all(before[k] == score[k] for k in ("drums", "bass", "counter"))
    assert not engine.voices.active(road)
    copy = studio.portable(engine.deserialize_plan(engine.serializable_plan(road)))
    restored, bars = engine.arrange(copy)
    assert count == bars and not engine.score_changes(score, restored)
    played = performance.perform(copy, "melody", restored["melody"])[0]
    assert played == performance.perform(road, "melody", score["melody"])[0]
    bends = [(t, touch) for t, _, _, _, touch in played if touch.speed]
    assert {touch.mode for _, touch in bends} >= {"bend", "slide"}
    path = tmp_path/"rock.mid"
    engine.write_midi(road, path)
    wheel = {(t, data[0]+128*data[1]) for _, events in midi_tracks(path)
             for t, cmd, data in events if cmd == 0xE2}
    for t, touch in bends:
        assert (int(t*120), round(8192+touch.start*8191/12)) in wheel
