"""The opening and the rap verse can quote the hook on the chord instrument."""
from collections import Counter
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import drums, engine as E, key_answers, performance, songcraft, workstation


def song(idea="late night R&B beat", player="live:stage73", **kwargs):
    opts = dict(seed=2052, sounds={"chords": player}, flow="auto", length="auto_song",
                humanize=.9, swing=.45)
    return E.make_plan(idea, **{**opts, **kwargs})


def local(rows, i):
    return [n for n in rows if n[0]//16 == i]


@pytest.mark.parametrize("idea,player", [
    ("late night R&B beat", "live:stage73"),
    ("R&B instrumental", "live:piano"),
    ("psychedelic melodic trap beat", "live:cello"),
    ("atmospheric trap beat", "synth:halo"),
    ("late night rap beat", "live:fmkeys"),
    ("hard trap beat switch", "synth:tapekeys"),
])
def test_chord_echo_keeps_the_phrase_and_respects_the_other_players(idea, player, tmp_path):
    p = song(idea, player)
    source = deepcopy(p)
    assert songcraft.active(p, "key_answers")
    plain = workstation.apply_settings(p, {"key_answers": False})
    assert "key_answers" not in plain["design"]
    assert workstation.apply_settings(plain, {"key_answers": True}) == p
    a, b = [E.arrange(q)[0] for q in (plain, p)]
    assert E.score_changes(a, b) == {"chords"}
    assert E.song_chords(p) == E.song_chords(plain)
    cached = {k: object() for k in E.PARTS}
    reuse = E.reusable_units(plain, p, a, b, [], cached)
    assert "chords" not in reuse and all(k in reuse for k in ("drums", "bass"))
    bars = [role for role, count, *_ in E.sections(p) for _ in range(count)]
    sw = drums.swing_for(p)
    for i, role in enumerate(bars):
        before, after = local(a["chords"], i), local(b["chords"], i)
        if before == after:
            continue
        assert role in ("Intro", "Verse")
        assert {n[2] for n in before} == {n[2] for n in after}
        assert min(n[0] for n in after) < 16*i+2
        for t, d, m, v in after:
            if t % 16 < .5 or (t, d, m, v) in before:
                continue
            assert not any(abs(t-u) < .5 for k in ("melody", "counter") for u, *_ in local(b[k], i))
            assert drums.apply_swing(t, sw) + d <= 16*(i+1) + .0001
    assert p == source
    path = tmp_path/"Answers.sibbeat.json"
    E.save_plan_json(p, path)
    restored = E.load_plan_json(path)
    assert E.arrange(restored)[0] == b
    for name, q in (("posted", restored), ("original", p)):
        E.write_midi(q, tmp_path/name)
    assert (tmp_path/"posted").read_bytes() == (tmp_path/"original").read_bytes()


@pytest.mark.parametrize("player", ["live:strings", "synth:drift", "synth:halo", "live:cello"])
def test_bows_and_pads_enter_once_and_have_time_to_bloom(player):
    p = song("late night R&B beat", player, humanize=0)
    a, b = [E.arrange(q)[0]["chords"] for q in (songcraft.change(p, "key_answers", False), p)]
    assert a != b
    assert Counter((t//16, m) for t, _, m, _ in a) == Counter((t//16, m) for t, _, m, _ in b)
    assert all(d >= 4.29 for t,d,m,v in b if t % 16 >= 2 and (t,d,m,v) not in a)


def test_busy_rnb_verse_keeps_the_ninth_landing_and_spares_the_vocal_onset():
    bar = E.arrangement.Bar("Verse", 0, 1, 8, False, False, .7, 16)
    keys = [(0, 14., 48, 76), (0, 9.5, 55, 78), (0, 9.5, 62, 80), (0, 9.5, 64, 82)]
    answer = [(10, 5., 55, 69), (10, 5., 60, 69), (10, 5., 64, 69)]
    assert key_answers._block(keys+answer, bar, [(10, 15, 67)], 0, 0) == keys + [answer[1]]


@pytest.mark.parametrize("amount", [0., 1.])
def test_swing_and_repeated_fingers_keep_clean_releases(amount):
    p = song("late night rap beat", "live:fmkeys", humanize=amount)
    notes = E.arrange(p)[0]["chords"]
    played, sw, _ = performance.perform(p, "chords", notes)
    for m in {n[2] for n in played}:
        intervals = [(drums.apply_swing(t, sw), d) for t, d, key, *_ in played if key == m]
        assert all(t+d <= u+.0001 for (t,d), (u,_) in pairwise(intervals))


@pytest.mark.parametrize("wording", ["steady chords", "hold the verse chords", "without piano fills",
                                     "sustained chords", "no keyboard answers", "skip chord variations"])
def test_keep_explicit_wording(wording):
    p = song("late night R&B beat, "+wording)
    assert not songcraft.active(p, "key_answers")


def test_manual_and_other_players_are_ineligible_and_legacy_songs_keep_the_score():
    p = song()
    off = songcraft.change(p, "key_answers", False)
    old = dict(off, design={k:v for k,v in off["design"].items() if k != "comp_phrasing"})
    for q in (old, dict(p, edited_parts=["chords"]), dict(p, reference={"bpm": 84}),
              dict(p, custom_sections=E.serialize_sections(p)), song(length="loop"), song(length="loop8"),
              song(chord_rhythm="sustain"), song(chord_rhythm="broken"), song(progression=[0, 5, 3, 4]),
              song("country instrumental"), song(player="live:nylon"), song(density="original")):
        assert not songcraft.active(q, "key_answers")
        assert not any(f["key"] == "key_answers" for group in workstation.settings(q).values() for f in group)
    manual = E.apply_note_edits(p, {"chords": [(0, 8, 60, 84), (8, 5, 64, 80)]})
    assert E.arrange(manual) == E.arrange(E.apply_note_edits(off, {"chords": manual["chords"]}))
    assert E.arrange(off) == E.arrange(E.deserialize_plan(E.serializable_plan(off)))
