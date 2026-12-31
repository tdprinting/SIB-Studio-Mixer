"""Performance tests for the singer and the drummer in 1.31 songs."""
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import (arrangement, drums, engine as E, flow, guitar, hi_hats, phrase_development,
                                     refrain, registers, session, singing, songcraft, sounds)


def verse(i, visit=0, end=16):
    return arrangement.Bar("Verse", visit, i, 16, False, True, .8, end)


def recording(key="float"):
    p = E.make_plan("dark melodic trap, female vocal refrain and clean guitar", style="melodic_trap",
                    beat_vocals=True, seed=729, length="auto_song", flow=key, bpm=134,
                    sounds={"drums": "kit:nightwire"})
    return E.voices.change(p, "refrain")


@pytest.mark.parametrize("key", flow.MODES)
def test_singer_reprises_a_cut_then_resolves_in_the_guitar_rests(key):
    p = recording(key)
    assert p["design"]["sung_answers"] == 1
    motif = [(1, 2, 70, 81), (3, 6, 67, 85)]
    chord = {0, 4, 7}
    played = lambda bar, lead=(): singing.arrange(p, bar, motif, chord, lead)
    assert not played(verse(3))
    assert {e[-1] for e in played(verse(7))} == {"cut"}
    # A held rhythm-guitar note should finish before the next vocal line.
    phrase = played(verse(11), [(4, 6.55, 60, 83)])
    assert len(phrase) == 1 and phrase[0][0] >= 11 and phrase[0][-1] == "lead"
    assert not played(verse(11), [(1, 14, 60, 83)])
    assert not played(verse(5, 1))
    pickup = played(verse(15, end=14))
    assert len(pickup) == 2 and pickup[-1][2] % 12 in chord
    assert 1 <= abs(pickup[1][2]-pickup[0][2]) <= 3
    assert sum(pickup[0][:2]) == pickup[1][0] and sum(pickup[1][:2]) < 14
    assert len(played(verse(9, 1))) == 1 and played(verse(9, 1))[0][-1] == "cut"
    for bars in (0, 1):
        for i in range(16):
            notes = played(verse(i, bars))
            assert all(t >= 0 and t+d < 16 and d > 0 for t, d, *_ in notes)
            assert all(sum(a[:2]) <= b[0] for a,b in pairwise(notes))


def test_responses_are_versioned_and_honor_vocal_layer_buttons_and_edits():
    p = recording()
    original = deepcopy(p)
    old = deepcopy(p)
    old["design"].pop("sung_answers")
    bar, notes, chord = verse(11), [(1, 6, 67, 85)], {0, 4, 7}
    for legacy in (old, dict(p, edited_parts=["melody"]), dict(p, vocal_fit={"version": 1})):
        assert singing.arrange(legacy, bar, notes, chord, []) == flow.fragments(legacy, bar, notes, chord)
    for variant in (old, p):
        edited = dict(variant, edited_parts=["counter"])
        assert singing.arrange(edited, bar, notes, chord, []) == [(*n, "lead") for n in notes]
    c = E.arrange(p)[0]["counter"]
    assert {"cut", "lead"}.issubset(set(c.roles.values()))
    for layer in ("cut", "lead"):
        quiet = refrain.toggle(p, layer, False)
        heard = refrain.audible(quiet, c)
        assert 0 < len(heard) < len(c)
        assert all(c.roles[t, m] != layer for t, d, m, v in heard)
    assert p == original


def test_pressure_only_changes_the_recorded_hat_and_invalidates_its_cached_bus():
    p = recording()
    old = deepcopy(p)
    old["design"].pop("hat_pressure")
    assert not hi_hats.pressure(old)
    assert hi_hats.pressure(p)
    assert E.performance_changes(old, p) == {"drums"}
    assert E.arrange(old) == E.arrange(p)
    for manual in (dict(p, reference={"version": 1}), dict(p, density="original"),
                   dict(p, sounds={"drums":"kit:ref"}), dict(p, design=dict(p["design"], hat_style="written")),
                   dict(p, design=dict(p["design"], omit_hits=["openhat"]))):
        assert not hi_hats.pressure(manual)
    assert "hat_pressure" not in E._drum_options(old)["treatment"]
    assert E._drum_options(p)["treatment"]["hat_pressure"]


@pytest.mark.parametrize("kit,sr", [("nightwire", 24000), ("dryroom", 44100), ("melodic_trap", 32000)])
def test_hat_tail_only_uses_recorded_cymbals_and_pad_still_matches_song(kit, sr):
    p = recording()
    p["sounds"]["drums"] = "kit:"+kit
    old = deepcopy(p)
    old["design"].pop("hat_pressure")
    step = 15./137.25
    swing = drums.swing_for(p)
    hits = [(0, "kick", 105), (2, "hat", 56), (4, "openhat", 77), (8, "snare", 89),
            (12, "hat", 86), (16, "hat", 52), (20, "openhat", 81), (24, "hat", 85),
            (28, "hat", 58), (28.5, "hat", 50), (29, "hat", 43), (29.5, "hat", 48)]
    def play(plan, **kwargs):
        return sounds.render_drums(kit, hits, step, 32*step, sr, swing, **E._drum_options(plan), **kwargs)
    with session.read_banks():
        full, prior = play(p), play(old)
        pad = play(p, pad=(1, "hat", 8))
        clip = play(p, window=(16, 32))
    for voice in ("kick", "snare", "openhat"):
        assert np.array_equal(full[voice], prior[voice])
    t = int(24*step*sr)
    note = slice(t, t+round(sr*.21))
    assert np.array_equal(pad["hat"][:note.stop-t], full["hat"][note])
    offset = round(16*step*sr)
    assert np.array_equal(clip["hat"][t-offset:note.stop-offset], full["hat"][note])
    x, y = (z["hat"][note, 0] for z in (prior, full))
    assert not np.array_equal(x, y)
    ms = round(.025*sr)
    assert np.linalg.norm(y[ms:]) > np.linalg.norm(x[ms:])
    assert np.linalg.norm(y) == pytest.approx(np.linalg.norm(x), rel=.005)
    a = int(28*step*sr)
    assert np.array_equal(full["hat"][a:], prior["hat"][a:])


def test_pedal_releases_follow_time_between_hits_even_at_heavy_swing():
    notes = [(0, "hat", 100), (.5, "hat", 76), (2, "hat", 83), (2.9, "pedal", 72),
             (4, "hat", 56), (8, "hat", 80), (12, "hat", 104)]
    moves = hi_hats.pedal_moves(notes, .1, "swing", 9)
    assert moves == {4:1, 8:3, 12:3}


def test_piano_uses_the_hook_interval_in_verse_rests_before_chord_articulation():
    p = E.make_plan("late night rap beat", seed=2052, length="auto_song", flow="auto",
                    sounds={"chords": "live:fmkeys"}, humanize=.9, swing=.45)
    p["melody"] = [(0, 3, 64, 99), (4, 2, 67, 92)]
    chart = [(verse(i), {0, 4, 7}, ("bass", "chords", "drums")) for i in range(16)]
    chord = [(0, 14.5, 60, 68)]
    def play(plan, lead=None, answer=None):
        keys = {i: chord[:] for i in range(16)}
        phrase_development._piano_echo(plan, chart, keys, lead or {}, answer or {}, .41)
        return {i: notes[1:] for i, notes in keys.items() if len(notes) > 1}
    assert p["design"]["player_replies"] == 1
    phrases = play(p)
    assert len(phrases) == 2 and max(phrases)-min(phrases) >= 7
    assert play(songcraft.change(p, "key_answers", False)) == phrases
    for a, b in zip(phrases.values(), ((64, 67), (67, 64))):
        assert tuple(n[2] for n in a) == b and a[1][0]-a[0][0] == 4
        assert a[0][3] < a[1][3] < 70
        assert drums.apply_swing(a[0][0], .41)+a[0][1] <= drums.apply_swing(a[1][0], .41)
        assert drums.apply_swing(a[1][0], .41)+a[1][1] < 16
    assert not play(p, {i: [(0, 4, 65, 83)] for i in range(3, 14, 3)})
    assert not play(p, answer={i: [(1, 4, 64, 83)] for i in range(16)})
    assert not play(dict(p, idea="late night rap beat without piano fills"))
    assert not play(dict(p, design=dict(p["design"], player_replies=0)))
    for q in (dict(p, edited_parts=["chords"]), dict(p, sketch={"notes": []}),
              dict(p, vocal_fit={"version": 2}), dict(p, reference={"bpm": 88})):
        assert not phrase_development.connect(q)


def test_fret_noise_is_a_choice_between_a_short_slide_a_new_stroke_and_a_lift():
    p = E.make_plan("dark trap instrumental", seed=547, style="trap", length="auto_song",
                    sounds={"melody": "live:nylon"}, flow="late", humanize=.7, beat_vocals=False)
    assert p["guitar"]["fret_touch"] == 1
    prior = deepcopy(p)
    prior["guitar"].pop("fret_touch")
    assert "melody" in E.performance_changes(prior, p)

    def pick(plan, dest=65, start=32):
        line = [(start, 4, 60, 90), (start+4, 4, dest, 85), (start+8, 4, dest, 88)]
        return guitar.perform(plan, "melody", line, (0., 1., 0.), .8)[0]

    wide = pick(p)
    assert wide[1][-1].mode == "plain"
    assert pick(prior)[1][-1].mode == "slide"
    assert pick(p, start=40)[1][-1].fretted  # a pickup can still slide
    assert pick(dict(p, guitar=dict(p["guitar"], feature=True)))[1][-1].fretted
    for q in (dict(p, edited_parts=["melody"]), dict(p, custom_sections=E.serialize_sections(p)),
              dict(p, reference={"bpm": 140}), dict(p, density="original")):
        # User edits have their own timing seed. Compare the same edit
        # with and without the new playing style.
        assert pick(q) == pick(dict(q, guitar=prior["guitar"]))
    assert [n[0] for n in wide] == [n[0] for n in pick(prior)]
    silence = wide[2][0] - wide[1][0] - wide[1][1]
    assert silence * 15 / p["bpm"] == pytest.approx(.034)
    for dest in (57, 63):
        move = pick(p, dest)[1][-1]
        assert move.mode == "slide" and move.fretted and 0 < move.speed < pick(prior, dest)[1][-1].speed
        curve = guitar.pitch(move, np.linspace(0, move.speed, 301))
        assert curve[0] == pytest.approx(60-dest) and curve[-1] == pytest.approx(0.)
        assert np.all(np.diff(curve)*(dest-60) >= 0)
        assert pick(dict(p, guitar=dict(p["guitar"], slides=False)), dest)[1][-1].mode != "slide"


def test_tenor_answers_move_as_a_phrase_without_rewriting_solos_or_user_notes():
    p = E.make_plan("warm rap with sax", seed=12, length="auto_song", flow="auto",
                    sounds={"counter": "live:sax"})
    class Line(list):
        solos = {1}
    notes = [(0, 2.5, 82, 76), (3, 3, 84, 81), (16, 2, 84, 97)]
    def play(plan):
        score = {"counter": Line(notes), "melody": []}
        registers.replies(plan, score)
        return score["counter"]
    assert play(p) == [(0, 2.5, 70, 76), (3, 3, 72, 81), notes[2]]
    for q in (dict(p, design=dict(p["design"], player_replies=0)),
              dict(p, edited_parts=["counter"]), dict(p, vocal_fit={"version": 2}),
              dict(p, custom_sections=E.serialize_sections(p))):
        assert play(q) == notes
