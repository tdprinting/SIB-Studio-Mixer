"""The default on both clients is one played, editable instrumental."""
from __future__ import annotations

from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    compare, engine as E, guitar, motion, producer, registers,
    song_lead, songcraft, theory, voices, workstation as W,
)


def _take(**options):
    settings = dict(style="trap", seed=1209, length="auto_song", mood="dark",
                    root=1, scale="minor", bpm=138)
    settings.update(options)
    return W.compose(False, **settings)[0]


def _first(p, role, part):
    start, row, *_ = compare.passages(p)[role]
    return [n for n in E.arrange(p)[0][part] if start <= n[0] < start+row[1]*16]


@pytest.mark.parametrize("style", song_lead.STYLES)
def test_shared_default_plays_one_in_range_phrase_with_an_answer(style):
    seed = 3100+song_lead.STYLES.index(style)
    scale = list(theory.SCALES)[seed % len(theory.SCALES)]
    p = _take(style=style, seed=seed, root=seed % 12, scale=scale)
    assert song_lead.active(p)
    assert p["design"]["piano_roll"] == 1
    assert p["ambience"]["scene"] == "off"
    assert not voices.vocal_parts(p) and not voices.active(p)
    assert p["design"].get("switch_keys") not in voices.VOCAL_SOUNDS
    assert (p.get("effect") or {}).get("mode") not in (*motion.CHORD_WINDOWS, "reverse", "gate", "octave")
    source = p["melody"]
    assert 2 <= len({n[2] for n in source}) <= len(source) <= 3*p["loop_bars"]
    lo, hi = registers.lead_bounds(p["sounds"]["melody"])
    scale_pcs = theory.scale_notes(p["root"], p["scale"])
    assert all(lo <= key <= hi and key % 12 in scale_pcs for _, _, key, _ in source)
    assert all(a[0]+a[1] <= b[0]+.001 for a, b in pairwise(source))
    cell = [(s, m) for s, d, m, v in source if s < 16]
    assert [s for s, _ in cell] == [s-32 for s, *_ in source if 32 <= s < 48]
    assert E.arrange(p) == E.arrange(E.deserialize_plan(E.serializable_plan(p)))
    assert producer._preview(p, ranking=True) == producer._preview(p)
    assert all(np.isfinite(producer._features(p)))
    region = compare.passages(p)["Hook"]
    roll = E.pattern_for_editing(p)
    first = E.arrangement.excerpt(E.arrange(p)[0], [(region[0], 64)])
    for part in ("chords", "melody", "counter", "bass"):
        assert [n for n in roll[part] if n[0] < 64] == first[part], part


@pytest.mark.parametrize("style", ("drill", "pop", "afro", "rage", "jersey", "latin_trap", "detroit", "phonk"))
def test_recorded_editor_ties_are_not_gated_at_the_bar_line(style):
    p = _take(idea=style+" beat", style=style, seed=2052)
    for part, pitch in (("melody", 60), ("counter", 72), ("bass", 33), ("chords", 48)):
        rows = [(14, 5, pitch, 83), (28, 8, pitch+3, 82)]
        if part == "bass":
            rows = [(*n, None) for n in rows]
        q = E.deserialize_plan(E.serializable_plan(E.apply_note_edits(p, {part: rows})))
        start = compare.passages(q)["Hook"][0]
        heard = [(s-start, *n) for s, *n in E.arrange(q)[0][part] if start <= s < start+32]
        assert [n[:3] for n in heard] == [n[:3] for n in rows], part


def test_off_is_authoritative_despite_a_prompt_instrument_pin_or_last_choice():
    for value in (None, False, 1, "false", "on"):
        p = _take(idea="trap with choir pad, a singer and a sung refrain", beat_vocals=value,
                  sounds={"melody": "live:voxair", "chords": "synth:halo", "counter": "synth:choir"})
        assert not voices.vocal_parts(p) and not p.get("vocal_hook")
        assert not voices.vocal_parts(producer.change_instruments(p, "session"))
    p = _take(idea="trap with choir pad and a sung refrain", beat_vocals=True)
    assert voices.active(p)
    restored = W.change_sounds(p, {"counter": "live:harp"})
    assert not voices.active(restored)
    assert restored["counter"] == [tuple(n) for n in p["vocal_hook"]["notes"]]
    assert voices.active(p)
    manual = E.apply_note_edits(p, {"counter": [(2, 2, 63, 81)]})
    assert W.change_sounds(manual, {"counter": "live:harp"})["counter"] == manual["counter"]


def test_automatic_switch_cannot_reintroduce_a_vowel_pad():
    for seed in (1, 2, 915, 4735):
        p = _take(idea="psychedelic trap, beat switch to Halo Pad for eight bars",
                  direction="switch", seed=seed)
        assert not voices.vocal_parts(p)
        assert p["design"].get("switch_keys") not in voices.VOCAL_SOUNDS
    assert not any("halo pad" in row["idea"].lower() for row in W.PRESETS)


def test_removing_the_singer_from_an_old_song_is_a_user_action():
    p = E.make_plan("dark trap, a sung refrain", beat_vocals=True, seed=1923, length="loop")
    assert not song_lead.active(p) and voices.active(p)
    restored = E.deserialize_plan(E.serializable_plan(p))
    assert restored["vocal_hook"]["mode"] == p["vocal_hook"]["mode"]
    assert E.arrange(restored) == E.arrange(p)
    assert not voices.active(voices.change(restored, "off"))


@pytest.mark.parametrize("options", [
    dict(density="original"), dict(density="full"), dict(flow="classic"),
    dict(direction="switch"), dict(theme_id="elise"),
])
def test_written_charts_and_original_variants_keep_their_players(options):
    p = _take(**options)
    assert not song_lead.active(p)
    assert not voices.vocal_parts(p)


def test_the_composer_respects_specific_progression_and_requested_effects():
    p = _take(idea="moody trap with tape chops", progression=[0, 4, 3, 2], chord_rhythm="stabs")
    assert p["progression"][:4] == [0, 4, 3, 2]
    assert p["design"]["manual_comp"]
    assert p["effect"]["mode"] == "slices"
    silent = _take(idea="trap instrumental, no effects")
    assert silent["effect"]["mode"] == "off"


def test_legacy_and_current_shortlists_remain_reproducible():
    settings = dict(idea="dark hypnotic trap", seed=6685, length="loop8")
    takes = W.compose(True, **settings)
    assert takes == W.compose(True, **settings)
    assert len({p["seed"] for p in takes}) == 3
    assert {p["take"] for p in takes} == {"Hook", "Space", "Bounce"}
    assert all(song_lead.active(p) and not voices.vocal_parts(p) for p in takes)
    assert len({tuple(n[:3] for n in p["melody"]) for p in takes}) == 3
    assert all(p["session_seed"] == settings["seed"] for p in takes)


@pytest.mark.parametrize("part", ("drums", "chords", "bass", "melody", "counter"))
def test_reroll_does_not_modify_the_source_or_replace_the_lead(part):
    p = _take()
    original = deepcopy(p)
    q = E._reroll(p, part, None, 93352)
    assert p == original and song_lead.active(q)
    assert not voices.vocal_parts(q)
    if part == "melody":
        assert q["melody"] == song_lead.write(q) != p["melody"]
    elif part != "chords":
        assert q["melody"] == p["melody"]
    assert E.arrange(q) == E.arrange(E.deserialize_plan(E.serializable_plan(q)))


def test_manual_chord_pattern_still_has_working_voicing_control():
    p = W.compose(False, idea="late night R&B beat", seed=2052, sounds={"chords": "live:stage73"},
                  flow="auto", length="auto_song", chord_rhythm="stabs")[0]
    assert E.interplay.active(p, "voicing")
    q = E.interplay.switch(p, "voicing", False)
    assert E.score_changes(E.arrange(p)[0], E.arrange(q)[0]) == {"chords"}


def test_counter_sings_a_short_instrumental_theme_in_the_bridge_only():
    p = _take(idea="felt piano over quiet strings", style="melodic_trap", seed=221737114, bpm=134)
    assert songcraft.available(p, "bridge_theme")
    on = songcraft.change(p, "bridge_theme", True)
    off = songcraft.change(p, "bridge_theme", False)
    assert _first(on, "Bridge", "counter") != _first(off, "Bridge", "counter")
    assert _first(on, "Hook", "melody") == _first(off, "Hook", "melody")
    assert E.arrange(on)[0]["drums"] == E.arrange(off)[0]["drums"]


def test_open_hook_keeps_a_cadence_after_the_artist_space():
    p = _take(idea="late night trap with felt piano, leave room for a rapper", seed=221737114)
    assert songcraft.active(p, "open_hook")
    start = compare.passages(p)["Hook"][0]
    lead = [s-start for s, *_ in E.arrange(p)[0]["melody"] if start <= s < start+64]
    assert lead and min(lead) < 16 and any(t >= 48 for t in lead)
    assert not any(16 <= t < 22 for t in lead)


# These takes still contain an exposed leap before the Space landing.
@pytest.mark.parametrize("seed, direction", [(27, -1), (15, 1)])
def test_space_closes_a_leap_on_the_last_chord_without_an_extra_attack(seed, direction, tmp_path):
    draft = _take(seed=seed)
    p = producer._take(draft, "Space")
    original = deepcopy(p)
    assert original["design"].pop("phrase_dynamics") == 1
    a, b = E.arrange(original)[0], E.arrange(p)[0]
    assert a["drums"] == b["drums"] and a["bass"] == b["bass"]
    assert [row[:2] for row in a["melody"]] == [row[:2] for row in b["melody"]]
    changed, = [i for i, pair in enumerate(zip(a["melody"], b["melody"])) if pair[0] != pair[1]]
    t, _, m, velocity = b["melody"][changed]
    last = compare.passages(p)["Final hook ending"][0]+48
    assert last <= t < last+16 and m % 12 == p["root"]
    prior = b["melody"][changed-1][2]
    assert 0 < direction*(m-prior) <= 5
    assert abs(m-prior) < abs(a["melody"][changed][2]-prior)
    assert velocity < a["melody"][changed][3]
    for i, song in enumerate((original, p)):
        path = tmp_path / f"landing-{i}.sibbeat.json"
        E.save_plan_json(song, path)
        assert E.arrange(E.load_plan_json(path)) == E.arrange(song)


@pytest.mark.parametrize("keep", ["open_hook", "no_development", "edited_lead", "edited_chords", "fade"])
def test_manual_hooks_and_written_parts_keep_their_ending(keep):
    p = producer._take(_take(seed=15), "Space")
    if keep == "open_hook":
        p["design"]["open_hook"] = 1
    elif keep == "no_development":
        p["design"].pop("hook_dynamics")
    elif keep == "fade":
        p = E.expression.change(p, arc="fade")
    else:
        p["edited_parts"] = ["chords" if keep == "edited_chords" else "melody"]
    expected = E.arrange(p)
    p["design"].pop("phrase_dynamics")
    assert E.arrange(p) == expected


def test_guitar_articulation_is_performed_without_new_attacks():
    p = _take(idea="minimal atmospheric melodic trap beat", seed=122603037, bpm=132,
              style="melodic_trap", sounds={"melody": "live:clean"})
    phrase = [(0, 4.45, 64, 83), (8, 3.5, 60, 78), (18, 3.5, 65, 77)]
    variants = []
    for label in ("Space", "Hook", "Bounce"):
        notes, _, _ = guitar.perform(dict(p, take=label), "melody", phrase, (0., 1., 0.), .6)
        assert [n[2] for n in notes] == [n[2] for n in phrase]
        variants.append(notes[0][-1])
    assert variants[0].release > variants[1].release > variants[2].release
    assert variants[0].contact < variants[1].contact < variants[2].contact
    legacy = dict(p, design={k:v for k,v in p["design"].items() if k != "song_pocket"})
    assert not guitar.perform(legacy, "melody", phrase, (0., 1., 0.), .6)[0][0][-1].contact


def test_lead_matches_a_player_accent_and_leaves_the_other_beats_free():
    plan = {"seed": 975, "rhythm": {"cell": [7, 12], "seed": 23}}
    examples = set()
    for seed in range(20):
        h, t = song_lead._accent(dict(plan, seed=seed), [0, 8], [0, 4], False)
        examples.add(tuple(h))
        assert h[0] == 0 and len(h) == len(t) == 2
        assert h[1] >= 2 and t[1]-t[0] >= 2
    assert (0, 7) in examples and (0, 8) in examples


def test_an_upbeat_borrows_the_answer_instead_of_adding_more_notes():
    plan = {"seed": 1, "sounds": {"melody": "live:felt"}, "design": {}}
    theme = [(0, 4, 65, 84), (7, 4, 62, 80), (20, 5, 60, 76), (26, 3, 62, 72)]
    before = theme + [(32+t, d, m, v) for t, d, m, v in theme]
    after = before.copy()
    song_lead._pickup(plan, after, [{0, 2, 5}]*4)
    assert [m for _, _, m, _ in after] == [m for _, _, m, _ in before]
    assert after[3][0] == 30 and after[3][-1] < before[3][-1]
    assert after[4:] == before[4:]
    assert all(a[0]+a[1] <= b[0] for a, b in pairwise(after))
    for setting in ({"density": "open"}, {"design": {"lean": 1}}, {"sounds": {"melody": "live:cello"}}):
        line = before.copy()
        song_lead._pickup(dict(plan, **setting), line, [{0, 2, 5}]*4)
        assert line == before


def test_color_change_is_shared_by_the_written_lead_and_held_tonic():
    material = [0, 0, 0, 5, 0, 0, 0, 4]
    selected = set()
    for seed in range(24):
        types = song_lead.colors(material, ["triad"]*8, "melodic_trap", "dark", seed)
        assert types[:3] == types[4:7]
        if types[0] in ("sus2", "sus4"):
            assert types[1] == types[2] == "triad"
            selected.add(types[0])
        if types[1] in ("7th", "add9") and types[0] == "triad":
            assert types[2] == "triad"
            selected.add(types[1])
    assert selected == {"sus2", "sus4", "7th", "add9"}
    explicit = _take(idea="dark trap piano", progression=material, chord_qualities=["triad"]*8)
    assert explicit["chord_qualities"] == ["triad"]*8


def test_late_open_hook_still_states_the_interval_before_making_room():
    p = _take(idea="dark trap, leave room for a rapper", seed=15549)
    assert p["design"]["open_hook"]
    p["melody"] = [(16*i+t, 3., m, 80) for i in range(p["loop_bars"])
                   for t, m in [(4, 68), (10, 64)]]
    start = compare.passages(p)["Hook"][0]
    lead = [n for n in E.arrange(p)[0]["melody"] if start <= n[0] < start+16]
    assert [n[0]-start for n in lead] == [4, 10]
    assert lead[1][0]+lead[1][1] <= start+12.01
