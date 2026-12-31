"""The backing arrangement is shared by the beat editor, playback and MIDI."""
from copy import deepcopy
from itertools import combinations, pairwise
from pathlib import Path

import numpy as np
import pytest

from sib_studio.core.beatgen import drums, engine as E, interplay, mixing, producer, theory, variation


def preset(name, **kwargs):
    spec = next(p for p in E.BEAT_PRESETS if p["name"].endswith(name))
    options = {k: spec[k] for k in ("idea", "mood", "style", "bpm", "chord_rhythm") if k in spec}
    return E.make_plan(**dict(options, **kwargs))


def overlap(a, b):
    return max(0., min(a[0]+a[1], b[0]+b[1])-max(a[0], b[0]))


def hook_totals(plan, score):
    start = 0
    played = covered = adjacent = 0.
    for role, bars, *_ in E.sections(plan):
        end = start+16*bars
        if role == "Hook":
            def group(key):
                return [n for n in score[key] if start <= n[0] < end]
            lead, keys = group("melody"), group("chords")
            voice = [n for n in group("counter") if score["counter"].roles[n[0], n[2]] in ("lead", "reply")]
            covered += sum(overlap(a, b) for a in lead for b in voice)
            played += sum(n[1] for n in lead)
            adjacent += sum(overlap(a, b) for a, b in combinations(keys, 2) if abs(a[2]-b[2]) == 1)
        start = end
    return played, covered, adjacent


@pytest.mark.parametrize("version,name", [("1.19", "Slow Fade"), ("1.18", "Thin Walls")])
def test_previous_mix_is_opt_in_and_singers_keep_their_notes(tmp_path, version, name):
    folder = Path(__file__).resolve().parents[1]/"docs"/"audio"/f"Studio {version}"
    old = E.load_plan_json(folder/f"{name}.sibbeat.json")
    assert not any(interplay.active(old, key) for key in interplay.OPTIONS)
    E.write_midi(old, tmp_path/"old.mid")
    assert (tmp_path/"old.mid").read_bytes() == (folder/f"{name}.mid").read_bytes()
    plan = interplay.switch(old, "all", True)
    assert interplay.switch(plan, "all", False) == old
    before, bars = E.arrange(old)
    after, new_bars = E.arrange(plan)
    assert bars == new_bars
    assert before["counter"] == after["counter"]
    assert before["counter"].roles == after["counter"].roles
    a, x, seconds = hook_totals(old, before)
    b, y, opened = hook_totals(plan, after)
    assert x/a > .60 and y/b < .25 and b > .15*a
    if name == "Slow Fade":
        assert seconds > 100 and opened < .1*seconds
    # An inversion cannot change the chord or displace a chord attack.
    for old_note, new_note in zip(before["chords"], after["chords"], strict=True):
        assert old_note[:2] == new_note[:2] and old_note[2] % 12 == new_note[2] % 12
        assert old_note[3] == new_note[3]
    E.write_midi(plan, tmp_path/"new.mid")
    assert (tmp_path/"old.mid").read_bytes() != (tmp_path/"new.mid").read_bytes()


def test_vowel_can_hold_a_consonance_and_two_singers_share_one_rest():
    voices = [(1, 12, 65, 87), (7, 7, 68, 79), (10, 2, 72, 62)]
    assert list(interplay._rests(voices, 16, .25)) == [(0, .75), (14.25, 16)]
    held = interplay._sustain(voices, [(0, 4, 70, 85)], {0, 5, 8}, [0, 12], 16, 0.)
    assert len(held) == 1 and held[0][0] == 12
    assert all(abs(held[0][2]-m) % 12 in (3, 4, 5, 7, 8, 9)
               for t, d, m, v in voices if t+d > held[0][0])
    stacked = [(0, 5, 62, 85), (6, 4, 64, 84), (6, 3, 71, 52), (13, 2, 60, 94)]
    assert interplay._interval(stacked, 11) == 2
    assert interplay._interval(stacked, 15) == -4


@pytest.mark.parametrize("style", interplay.STYLES)
def test_kick_and_bass_turns_keep_the_pulse_and_swung_stops(style):
    p = E.make_plan(style=style, length="auto_song", seed=31, bpm=135,
                    root=5, scale="minor", glide=1, swing=.45,
                    sounds={"bass": "synth:808"}, transitions={"hook_drop_beats": 1.5})
    off = interplay.switch(p, "turns", False)
    base, _ = E.arrange(off)
    new, _ = E.arrange(p)
    lock, _ = E.arrange(E.set_rhythm(p, "bass", "lock"))
    assert new["drums"] == lock["drums"]
    # Boom bap brings the delayed hat toward the foot on a shared
    # offbeat. A changed kick may move that hat, never rewrite its hit.
    kicks = [{t for t, k, v in s["drums"] if k == "kick"} for s in (base, new)]
    old_hands, new_hands = ([n for n in s["drums"] if n[1] != "kick"] for s in (base, new))
    for before, after in zip(old_hands, new_hands, strict=True):
        if before == after:
            continue
        assert style == "boombap" and p["design"]["boom_pocket"] == 1
        t, k, v = after
        assert k in ("hat", "openhat") and (k, v) == before[1:]
        step = round(t)
        assert step % 4 == 2 and step == round(before[0])
        assert step in kicks[0] ^ kicks[1]
        assert (t < before[0]) == (step in kicks[1])
        assert step <= min(t, before[0]) and max(t, before[0]) <= step + .3
    assert new["bass"] != base["bass"]
    swing = drums.swing_for(p)
    pcs = theory.scale_notes(p["root"], p["scale"])
    for t, d, m, v, g in new["bass"]:
        assert 0 < d and drums.apply_swing(t, swing)+d <= (t//16+1)*16 + .001
        assert m % 12 in pcs and 1 <= v <= 127
        assert g is None or (0 < abs(g-m) <= 12 and g % 12 in pcs)
    for a, b in pairwise(new["bass"]):
        assert drums.apply_swing(a[0], swing)+a[1] <= drums.apply_swing(b[0], swing)+.0001
    start = 0
    sections = E.sections(p)
    for j, (role, count, _, parts) in enumerate(sections):
        end = start + 16*count
        if {"bass", "drums"} <= parts:
            kicks = {t for t, v, _ in new["drums"] if v == "kick" and start <= t < end}
            assert {t for t, *_ in new["bass"] if start <= t < end} <= kicks
            assert {t for t, *_ in lock["bass"] if start <= t < end} == kicks
        if role == "Hook":
            assert [n for n in base["drums"] if start <= n[0] < start+32] == [
                n for n in new["drums"] if start <= n[0] < start+32]
        if role in ("Verse", "Pre-Hook", "Bridge") and sections[j+1][0] == "Hook":
            assert all(t+d <= end-6 for t, d, *_ in new["bass"] if start <= t < end)
        start = end


def test_pickup_resolves_to_the_actual_next_chord_and_respects_glide():
    p = E.make_plan(style="melodic_trap", seed=15, glide=1, root=5, scale="minor",
                    length="loop", sounds={"bass": "synth:808"})
    source = [(0, 15, 29, 95, None)]
    for dest in (0, 3, 5, 6):
        notes = interplay.bass_turn(p, source, 12, 0, dest, 16)
        assert notes[0][1] < 12
        assert notes[1][4] % 12 == theory.degree_pitch(5, "minor", dest) % 12
    for octave in (0, 12):
        descending = [(0, 14, 36+octave, 91, None)]
        slide = interplay.bass_turn(p, descending, 12, 4, 0, 16)[-1]
        assert slide[4] == 29+octave and slide[2] == 36+octave
        step = interplay.bass_turn(dict(p, glide=0), descending, 12, 4, 0, 16)[-1]
        assert step[2] == 31+octave and step[4] is None
    assert interplay.bass_turn(dict(p, glide=0), source, 12, 0, 3, 16)[1][4] is None
    assert interplay.bass_turn(E.set_rhythm(p, "bass", "space"), source, 12, 0, 4, 16) == source


@pytest.mark.parametrize("style,seed", [("rnb", 0), ("drill", 5), ("lofi", 18), ("trap", 9)])
def test_eight_distinct_bars_keep_bass_in_key_through_octave_changes(style, seed):
    progression = [0, 5, 3, 4, 6, 3, 5, 2]
    p = E.make_plan(style=style, seed=seed, length="loop8", root=seed % 12, scale="minor",
                    progression=progression, glide=1, swing=.45, sounds={"bass": "synth:808"})
    for octave in (-1, 0, 1):
        q = E.shift_part_octave(p, "bass", octave)
        low = E.arrange(q)[0]["bass"]
        for (t, _, m, _, slide), next_note in pairwise(low+[low[0]]):
            assert 24 <= m <= 108
            if t % 16 == 0:
                root = theory.degree_pitch(p["root"], p["scale"], progression[int(t//16)])
                assert m == theory.in_register(29+(root-29) % 12+octave*12)
            if slide is not None:
                assert 0 < abs(m-slide) <= 12
                if t % 32 >= 25 and next_note[0] % 32 == 0:
                    assert slide == next_note[2]
    # The passing octave on the way to the pickup is a separate gesture.
    if style == "lofi":
        assert (26, 38, 50) in [(t, m, g) for t, _, m, _, g in E.arrange(p)[0]["bass"]]


def test_instrumental_answers_use_the_real_gaps_and_survive_the_editor(tmp_path):
    p = preset("Night shift", seed=467, length="loop8", swing=.23)
    snapshot = deepcopy(p)
    ev, _ = E.arrange(p)
    assert p == snapshot
    assert len(ev["counter"]) >= 2
    assert all(not overlap(a, b) for a in ev["melody"] for b in ev["counter"])
    pattern = E.pattern_for_editing(p)
    for key in ("counter", "bass", "chords"):
        assert pattern[key] == ev[key]
    E.save_plan_json(p, tmp_path/"song.sibbeat.json")
    restored = E.load_plan_json(tmp_path/"song.sibbeat.json")
    assert E.arrange(restored)[0] == ev
    for name, plan in (("before", p), ("after", restored)):
        E.write_midi(plan, tmp_path/f"{name}.mid")
    assert (tmp_path/"before.mid").read_bytes() == (tmp_path/"after.mid").read_bytes()
    masked = dict(p, custom_sections=[["Hook", 8, 1., ["melody", "drums"]]])
    empty = E.arrange(masked)[0]
    assert not any(empty[k] for k in ("counter", "chords", "bass"))
    assert not interplay.available(masked, "replies")


@pytest.mark.parametrize("name", ["Cross town", "Night shift"])
def test_auto_producer_auditions_the_lift_in_an_eight_bar_loop(name):
    p = preset(name, length="loop8", seed=147)
    score = E.arrange(p)[0]
    preview, audit = producer._preview(p)
    assert not audit and preview == score
    assert any(t >= 64 for t, *_ in preview["counter"])
    if E.voices.active(p):
        assert preview["counter"].roles == score["counter"].roles


def test_only_solo_section_cannot_offer_an_inaudible_response():
    p = preset("Night orbit", seed=14, length="loop8")
    assert E.guitar.soloist(p) and not interplay.available(p, "replies")
    assert interplay.active(producer.expand(p, "auto_song"), "replies")
    assert interplay.active(E.guitar.change(p, "solo", "off"), "replies")


def test_protected_sources_manual_edits_and_rerolls():
    p = preset("Cross town", seed=74, length="loop8")
    for extra in ({"reference": {"bpm": 123}}, {"sketch": {"bars": 4}}, {"direction": "switch"}):
        other = dict(p, **extra)
        assert not interplay.supported(other)
        with pytest.raises(ValueError):
            interplay.switch(other, "all", True)
    for part, option in (("chords", "voicing"), ("melody", "replies"), ("counter", "replies"),
                         ("bass", "turns"), ("drums", "turns")):
        manual = dict(p, edited_parts=[part])
        assert not interplay.active(manual, option)
        assert E.arrange(manual) == E.arrange(dict(manual, interplay={**p["interplay"], option: False}))
        with pytest.raises(ValueError):
            interplay.switch(manual, option, True)
    off = interplay.switch(p, "turns", False)
    assert E.reroll(off, "bass")["interplay"] == off["interplay"]
    assert "interplay" not in E.reroll(interplay.switch(p, "all", False), "drums")
    assert not interplay.active(dict(p, chord_rhythm="broken"), "voicing")
    assert not interplay.available(dict(p, take="Space"), "turns")
    assert not interplay.available(dict(p, energy=.6), "turns")
    assert not interplay.supported(E.make_plan("double-time trap", style="trap", seed=18))


def test_editing_harmony_preserves_manual_bass_and_drum_rests():
    p = preset("Cross town", seed=69, length="loop")
    line = [(2., 4., 40, 75, None)]
    edited = dict(p, edited_parts=["bass"], bass=line, bass_verse=line)
    changed = E.update_chord_bar(edited, 0, degree=3)
    assert changed["bass"] == changed["bass_verse"] == E.arrange(changed)[0]["bass"] == line
    grid = deepcopy(p["drum_grid_bars"])
    for step in grid[1]["kick"]:
        step["on"] = False
    manual = E.apply_drum_grid_bars(p, grid)
    changed = E.update_chord_bar(manual, 1, degree=5)
    assert E.arrange(changed)[0]["drums"] == E.arrange(manual)[0]["drums"]
    assert not any(16 <= n[0] < 32 for n in E.arrange(changed)[0]["bass"])


def test_preserve_guitar_solo_and_its_metadata():
    p = E.make_plan("Full song with electric guitar solo, Stage 73 and vocal duet",
                    style="melodic_trap", seed=5, length="auto_song")
    assert E.guitar.soloist(p) == "melody"
    old = E.arrange(interplay.switch(p, "replies", False))[0]["melody"]
    new = E.arrange(p)[0]["melody"]
    assert new.solos == old.solos and new.solos
    assert [n for n in new if n[0]//16 in new.solos] == [n for n in old if n[0]//16 in old.solos]
    assert new != old


def test_counter_reroll_changes_its_phrasing_but_drum_reroll_keeps_its_seed(monkeypatch):
    import random
    p = preset("Night shift", seed=467, length="loop8")
    monkeypatch.setattr(random, "randrange", lambda *args: 9473)
    new = E.reroll(p, "counter")
    assert E.arrange(new)[0]["counter"] != E.arrange(p)[0]["counter"]
    assert new["design"]["reply_seed"] == 9473 and "reply_seed" not in p["design"]
    assert E.reroll(new, "drums")["design"] == new["design"]
    restored = interplay.switch(interplay.switch(new, "all", False), "all", True)
    assert E.arrange(restored) == E.arrange(new)


def test_reroll_keeps_a_four_bar_source_after_expanding_and_keeps_the_sung_take(monkeypatch):
    import random
    p = preset("Cross town", seed=15, length="loop")
    monkeypatch.setattr(random, "randrange", lambda *args: 4437)
    old, ev = E.render_raw(p, 12000, parts=["counter"])
    for part in ("drums", "bass"):
        rerolled = E.reroll(p, part)
        restored = E.deserialize_plan(E.serializable_plan(rerolled))
        new, after = E.render_raw(restored, 12000, parts=["counter"])
        assert after["counter"] == ev["counter"]
        np.testing.assert_array_equal(new["counter"], old["counter"])
        assert E.reroll(restored, "counter")["counter"] != p["counter"]
    assert E.reroll(p, "melody")["counter"] == p["counter"]
    song = producer.expand(p, "auto_song")
    for part in E.PARTS:
        changed = E.reroll(song, part)
        assert changed["loop_bars"] == 4 and len(changed["kick_by_bar"]) == 4
        assert all(t < 64 for k in E.PARTS[1:] for t, *_ in changed[k])
        assert E.sections(changed) == E.sections(song)


def test_written_counter_harmony_survives_the_lead_and_can_be_silenced():
    p = preset("Night shift", seed=147, length="loop")
    line = [(0., 4., 72, 85), (4., 1., 69, 73), (8., 3., 67, 75)]
    manual = dict(p, edited_parts=["counter"], counter=line)
    for q in (manual, interplay.switch(manual, "all", False), E.reroll(manual, "melody"),
              E.update_chord_bar(manual, 0, degree=2)):
        assert E.arrange(q)[0]["counter"] == line
        assert E.pattern_for_editing(q)["counter"] == line
    assert not E.arrange(dict(manual, custom_sections=[["Hook", 4, 1., ["melody"]]]))[0]["counter"]
    old = dict(manual, design=dict(manual["design"], version=1))
    assert E.arrange(old)[0]["counter"] != line


@pytest.mark.parametrize("mode", ("answer", "chop"))
def test_vocal_accents_leave_the_instrumental_riff_recognizable(mode):
    p = E.voices.change(preset("Night shift", seed=14, length="loop"), mode)
    after, _ = E.arrange(p)
    before, _ = E.arrange(interplay.switch(p, "replies", False))
    original = {(t, k): d for t, d, k, _ in before["melody"]}
    assert before["counter"] == after["counter"]
    assert len(after["melody"]) >= .6*len(original)
    assert all(0 < d <= original[t, k] for t, d, k, _ in after["melody"])
    assert [(t, k) for t, _, k, _ in before["melody"] if t%16 == 0] == [
        (t, k) for t, _, k, _ in after["melody"] if t%16 == 0]
    assert after["melody"] != before["melody"]


def test_reply_register_and_fast_wind_attacks():
    prior = [(12, 3., 65, 81)]
    rising = [(0, 2., 77, 80), (3, 3., 81, 77)]
    assert interplay._connect(prior, rising) == [(0, 2., 65, 80), (3, 3., 69, 77)]
    assert interplay._connect([(0, 1., 65, 80)], rising) == rising
    p = preset("Night shift", length="loop", seed=14, bpm=192)
    written = E.arrange(p)[0]["counter"]
    assert written and min(d*15/p["bpm"] for t, d, *_ in written) > .1


def test_quiet_replies_come_forward_without_bypassing_the_fader_or_boosting_verses():
    p = preset("Night shift", seed=467, length="loop")
    sr, sps = 16000, 15/p["bpm"]
    raw, ev = E.render_raw(p, sr, parts=["counter"])
    audio = E.process_stems(p, raw, ev, sr, sps, apply_user_gains=False)["counter"]
    off = interplay.switch(p, "replies", False)
    dry = E.process_stems(off, raw, ev, sr, sps)["counter"]
    assert np.std(audio) > 1.3*np.std(dry) > 0 and np.max(np.abs(audio)) < .5
    for gain in (0., .33, 1.25):
        q = dict(p, gains=dict(p["gains"], counter=gain))
        adjusted = E.process_stems(q, raw, ev, sr, sps)["counter"]
        np.testing.assert_allclose(adjusted, audio*gain, atol=1.e-7)
    cache = {"counter": audio, "bass": object()}
    assert set(E.reusable_units(p, off, ev, ev, [], cache)) == {"bass"}
    length = round(16*sr*sps)
    quiet = np.full((2*length, 2), .008, np.float32)
    sections = [("Hook", 1, 1., set(E.PARTS)), ("Verse", 1, .8, set(E.PARTS))]
    mixing.lift_replies(quiet, sr, p, "counter", [(4, 4, 62, 68), (24, 3, 63, 72)], sections)
    assert .008 < quiet[length//2, 0] <= .008*2.21
    np.testing.assert_array_equal(quiet[length:], np.full_like(quiet[length:], .008))


@pytest.mark.parametrize("style", ["rnb", "pluggnb", "drill"])
def test_short_calls_have_shape_and_retain_their_opening_across_chords(style):
    shapes = set()
    flat = 0
    for seed in range(24):
        p = E.make_plan(style=style, seed=seed, length="loop8")
        line = p["melody"]
        shapes.add(tuple((s, m) for s, d, m, v in line if s < 32))
        flat += len({m for s, d, m, v in line if s < 32}) <= 2
        assert all(0 < d <= 16-s%16+.001 for s, d, *_ in line)
        assert all(a[0]+a[1] <= b[0]+.001 for a, b in pairwise(line))
        for s, d, m, v in line:
            if s % 4 == 0:
                assert m % 12 in {k % 12 for t, _, k, _ in p["chords"] if t//16 == s//16}
    assert flat <= 4 and len(shapes) >= 20


@pytest.mark.parametrize("name", ["Tinted glass", "Last train", "Window seat", "Side street", "No reply"])
def test_sung_calls_vary_keep_time_and_change_on_reroll(name, monkeypatch):
    import random
    timings, shapes = set(), set()
    for seed in range(16):
        p = preset(name, length="loop8", root=2, scale="minor", seed=seed)
        monkeypatch.setattr(random, "randrange", lambda *args: 123+456*seed)
        new = E.reroll(p, "counter")
        assert [n[:3] for n in new["counter"]] != [n[:3] for n in p["counter"]]
        assert new["melody"] == p["melody"]
        for take in (p, new):
            line = take["counter"]
            assert all(0 < d <= 16-t%16+.0001 and 56 <= m <= 78 for t, d, m, _ in line)
            assert all(a[0]+a[1] <= b[0]+.0001 for a, b in pairwise(line))
            assert all(n[2]%12 in theory.scale_notes(2, "minor") for n in line)
        head = [(t, m) for t, _, m, _ in E.arrange(p)[0]["counter"] if t < 32]
        timings.add(tuple(t for t, m in head))
        shapes.add(tuple(m-head[0][1] for t, m in head))
        if name == "Side street":
            assert head[0][1] == head[1][1] != head[2][1]
    assert len(timings) >= 9
    assert len(shapes) >= 5


def test_sung_answers_choose_two_entries_the_riff_will_not_mask():
    entries = set()
    for seed in range(24):
        p = preset("Window seat", length="loop8", seed=seed)
        voice = E.arrange(p)[0]["counter"]
        for bar in (1, 5):
            heard = [(t, m) for t, _, m, _ in voice if t//16 == bar]
            assert len(heard) == 2
            assert heard == [(t, m) for t, _, m, _ in p["counter"] if t//16 == bar]
            assert all(abs(t-s) >= .6 for t, _ in heard for s, *_ in p["melody"])
            entries.add(tuple(t % 16 for t, _ in heard))
    assert len(entries) >= 4


def test_suspended_drill_riff_develops_over_a_repeated_chord():
    p = preset("UK Drill", length="loop8", seed=4, root=3, scale="minor", progression="drill_tension")
    hook = E.arrange(p)[0]["melody"]
    assert len({m for t, d, m, v in hook if t < 32}) >= 3
    assert [t for t, *_ in hook if t < 16] == [t-32 for t, *_ in hook if 32 <= t < 48]
    for t, _, m, _ in hook:
        if t % 4 == 0:
            assert m % 12 in E.phrases.harmony(p["chords"], 8)[int(t//16)]


def test_fast_rap_keeps_the_double_attack_and_develops_the_answer():
    p = preset("Rapid fire", seed=1, length="auto_song", root=10,
               scale="phrygian", progression=[5, 5, 5, 1], bpm=146)
    line = p["melody"]
    assert line[0][2] == line[1][2] != line[2][2]
    head = [m for t, _, m, _ in line if t < 32]
    assert len(set(head)) >= 3
    assert max(abs(a-b) for a,b in pairwise(head)) <= 7
    assert [s for s, *_ in line if s < 16] == [s-32 for s, *_ in line if 32 <= s < 48]


def test_a_repeated_hook_answers_the_previous_bar_in_its_register():
    assert E.phrases.shape_answer([60, 58], (70, 70), {0, 5, 10}) == (65, 70)
    assert E.phrases.shape_answer([61, 57], (68, 66), {2, 4, 6, 8}) == (62, 66)
    assert E.phrases.shape_answer([68, 64], (67, 69), {0, 4, 7, 9}) == (67, 69)


@pytest.mark.parametrize("name", ["Cross town", "Night shift", "Night orbit", "Slow fade"])
def test_octave_moves_the_performance_including_replies_and_singer_roles(name, tmp_path):
    p = preset(name, length="auto_song", seed=25)
    original, bars = E.arrange(p)
    for part in ("melody", "counter", "chords", "bass"):
        q = E.shift_part_octave(p, part, 1)
        E.save_plan_json(q, tmp_path/"up.json")
        up, length = E.arrange(E.load_plan_json(tmp_path/"up.json"))
        assert length == bars and all(up[k] == original[k] for k in E.PARTS if k != part)
        assert up[part] == [(t, d, m+12, v, *(g+12 if g is not None else None for g in extra))
                            for t, d, m, v, *extra in original[part]]
        for key in ("roles", "fingers"):
            assert getattr(up[part], key, {}) == {
                (t, m+12): value for (t, m), value in getattr(original[part], key, {}).items()}
        assert E.shift_part_octave(q, part, -1) == p
        assert E.arrange(E.update_chord_bar(q, 0, degree=4))[1] == bars


@pytest.mark.parametrize("name", ["Cross town", "Night shift", "UK Drill", "Slow fade"])
def test_dropping_the_bass_preserves_its_slides_and_works_without_drums(name, monkeypatch):
    import random
    monkeypatch.setattr(random, "randrange", lambda *args: 3393)
    p = preset(name, seed=25, length="loop8", glide=1., root=7, scale="minor")
    original = E.arrange(p)[0]
    q = E.shift_part_octave(p, "bass", -1)
    assert E.shift_part_octave(q, "bass", 1) == p
    expected = []
    for t, d, m, v, g in original["bass"]:
        key = theory.in_register(m-12)
        glide = theory.in_register(g-12) if g is not None else None
        expected.append((t, d, key, v, glide if glide != key else None))
    assert E.arrange(q)[0] == dict(original, bass=expected)
    assert E.pattern_for_editing(q)["bass"] == expected
    for change in (lambda a: dict(a, custom_sections=[["Bridge", 4, .5, ["bass", "chords"]]]),
                   lambda a: E.reroll(a, "drums"), lambda a: E.reroll(a, "bass"),
                   lambda a: E.update_chord_bar(a, 2, degree=4),
                   lambda a: E.apply_drum_grid_bars(a, p["drum_grid_bars"])):
        before = change(p)
        after = change(q)
        assert E.arrange(E.shift_part_octave(before, "bass", -1)) == E.arrange(after)
        assert E.shift_part_octave(after, "bass", 1) == before
        if "drums" in after.get("edited_parts", ()):
            assert E.pattern_for_editing(after)["bass"] == E.arrange(after)[0]["bass"]


def test_revoicing_preserves_pedals_arpeggios_resolutions_and_strum_direction():
    chords = [(0, 14, 36, 76), (0, 9, 48, 78), (0, 9, 52, 80), (0, 9, 59, 82),
              (0, 9, 62, 84), (10, 5, 48, 80), (10, 5, 52, 80), (10, 5, 59, 80), (10, 5, 60, 80)]
    voiced, _ = interplay._voice(chords, [(0, 8, 60, 96)], None)
    assert voiced[0] == chords[0]
    assert voiced[4][2]-voiced[-1][2] == 2
    assert all(abs(60-m) > 1 for t, d, m, v in voiced if t == 0)
    assert not any(overlap(a,b) for a,b in combinations(voiced, 2) if a[2] == b[2])
    picked = [(0, 8, 46, 74), (0, 3, 58, 84), (2, 3, 60, 72), (4, 3, 65, 72), (6, 3, 60, 72)]
    assert interplay._voice(picked, [(0, 10, 61, 88)], None)[0] == picked
    p = preset("Late Night Lo-Fi", length="loop", seed=6, root=10, scale="dorian",
               progression="lofi_jazz", humanize=.45, sounds={"chords": "live:guitar"})
    assert interplay.active(p, "voicing") and not E.guitar.accompany(p)
    after = E.arrange(p)[0]["chords"]
    before = E.arrange(interplay.switch(p, "voicing", False))[0]["chords"]
    assert after != before
    for i in range(4):
        a, b = [[m for t, _, m, _ in score if t//16 == i] for score in (before, after)]
        assert b == sorted(b)
        assert sorted(m%12 for m in a) == sorted(m%12 for m in b)
    assert not interplay.available(preset("Night orbit", seed=3), "voicing")


def test_held_root_and_restruck_keys_do_not_double():
    for style, seed in (("melodic_trap", 2), ("rnb", 9), ("trap", 2)):
        p = E.make_plan(style=style, seed=seed, length="loop8", root=seed%12,
                        scale=list(theory.SCALES)[seed%5], humanize=0)
        for enabled in (True, False):
            line = E.arrange(interplay.switch(p, "all", enabled))[0]["chords"]
            assert not any(overlap(a,b) > .001 for a, b in combinations(line,2) if a[2] == b[2])
    chords = theory.chord_track(11, "minor", [0, 5, 3, 4], 8, theory.new_rng(0), rhythm="broken",
                                style="rnb", has808=True)
    assert not any(overlap(a,b) for a, b in combinations(chords,2) if a[2] == b[2])


def test_recasting_keys_keeps_the_original_backbeat_and_bass():
    p = preset("Cross town", seed=25, length="loop8")
    q = dict(p, sounds=dict(p["sounds"], chords="live:grand", bass="live:bass"))
    before, after = (E.arrange(t)[0] for t in (p, q))
    assert before["drums"] == after["drums"] and before["bass"] == after["bass"]
    assert before["counter"] == after["counter"]


def test_auto_producer_scores_the_singer_and_actual_accompaniment():
    p = preset("Cross town", length="auto_song", seed=417)
    score, verse = producer._preview(p)
    assert verse == 128
    voice = score["counter"]
    singing = sum(d for t, d, m, _ in voice if t < verse and voice.roles[t, m] in ("lead", "reply"))
    answer = sum(d for t, d, *_ in score["melody"] if t < verse)
    assert producer._features(p)[1] == pytest.approx((singing+.6*answer)/verse)
    clear = dict(melody=[], counter=[(0, 6, 68, 80)], chords=[(0, 7, 56, 80)], bass=[], drums=[])
    assert producer._ensemble_fit(clear) > producer._ensemble_fit(dict(clear, chords=[(0, 7, 67, 80)]))
    signature = variation.signature(p)
    assert signature["onsets"] == [round(t) for t, *_ in p["counter"] if t < 32]
    assert signature["onsets"] != [round(t) for t, *_ in p["melody"] if t < 32]


def test_duet_handoff_is_not_a_leap_or_a_repeated_note_by_one_singer():
    line = [(0, 3, 72, 80), (4, 3, 70, 80), (16, 4, 60, 83), (21, 4, 60, 80), (32, 4, 60, 85)]
    roles = {(t, m): "reply" if t//16 == 1 else "lead" for t, _, m, _ in line}
    assert producer._melodic_intervals(line, {}) == ([2, 10, 0, 0], 1)
    assert producer._melodic_intervals(line, roles) == ([2, 0], 0)


def test_producer_ranks_the_played_variations_and_leaves_a_vocal_gap(monkeypatch):
    measured = {}
    original = producer._features

    def measure(plan):
        measured[plan["seed"], plan["take"]] = E.arrange(plan)[0]
        return original(plan)

    monkeypatch.setattr(producer, "_features", measure)
    song = preset("Cross town", seed=0)
    plans = producer.shortlist(idea=song["idea"], style=song["style"], seed=311, length="loop8", beat_vocals=True)
    for p in plans:
        assert measured[p["seed"],p["take"]] == E.arrange(p)[0]
    space = plans[1]
    score = E.arrange(space)[0]
    assert not any(32 <= n[0] < 48 for part in ("melody", "counter") for n in score[part])
    assert all(any(32 <= n[0] < 48 for n in score[k]) for k in ("chords", "bass", "drums"))
    assert any(48 <= n[0] < 64 for n in score["counter"])
    assert E.arrange(dict(space, edited_parts=["counter"]))[0]["counter"] == space["counter"]


@pytest.mark.parametrize("name", ("Night shift", "UK Drill", "Piano Pain", "After hours"))
def test_space_leaves_a_real_half_bar_after_the_instrumental_call(name, monkeypatch):
    import random
    draft = preset(name, seed=321, bpm=142, length="loop", swing=.4)
    original = deepcopy(draft)
    space = producer._take(draft, "Space")
    assert original == draft
    assert [n for n in space["melody"] if n[0] < 16] == [n for n in draft["melody"] if n[0] < 16]
    monkeypatch.setattr(random, "randrange", lambda *args: 12391)
    for p in (space, E.deserialize_plan(E.serializable_plan(space)), E.reroll(space, "melody"),
              producer.expand(space, "auto_song")):
        ev, _ = producer._preview(p)
        landing, = [n for n in ev["melody"] if 16 <= n[0] < 32]
        assert landing[2] % 12 in {m % 12 for t, _, m, _ in p["chords"] if 16 <= t < 32}
        assert drums.apply_swing(landing[0], drums.swing_for(p)) + landing[1] <= 24
        assert not any(t < 32 and t+d > 24 for part in ("melody", "counter") for t, d, *_ in ev[part])
        assert any(32 <= t < 48 for t, *_ in ev["melody"])
        assert any(48 <= t < 64 for t, *_ in ev["counter"])
        assert all(any(16 <= t < 32 for t, *_ in ev[k]) for k in ("drums", "chords", "bass"))


@pytest.mark.parametrize("name", ("Window seat", "Side street", "Cross town"))
def test_space_gives_the_singer_a_whole_bar_and_brings_back_the_final_hook(name):
    draft = preset(name, seed=123, length="short")
    p = producer._take(draft, "Space")
    score, _ = E.arrange(p)
    first, last = 4*16, 24*16
    for k in ("melody", "counter"):
        assert not any(first+32 <= t < first+48 for t, *_ in score[k])
    assert any(last+32 <= t < last+48 for t, *_ in score["counter"])
    assert all(any(first+32 <= t < first+48 for t, *_ in score[k]) for k in ("chords", "bass", "drums"))
    restored = dict(p, custom_sections=E.serialize_sections(p))
    assert any(first+32 <= t < first+48 for t, *_ in E.arrange(restored)[0]["counter"])
    if name != "Cross town":
        earlier = dict(p, design=dict(p["design"], version=1))
        assert not any(last+32 <= t < last+48 for t, *_ in E.arrange(earlier)[0]["counter"])


def test_space_respects_solo_edits_and_the_end_of_a_two_hook_song():
    draft = preset("After hours", seed=0, length="auto_song", bpm=84)
    # New After hours songs choose a three-hook order. A saved two-hook
    # arrangement predates that field and must retain its full last reply.
    assert sum(s[0] == "Hook" for s in E.sections(draft)) == 3
    draft["design"].pop("structure")
    space = producer._take(draft, "Space")
    assert not interplay.space_take(dict(space, edited_parts=["melody"]))
    assert not interplay.space_take(dict(space, edited_parts=["counter"]))
    assert not interplay.space_take(dict(space, sketch={"bars": 4}))
    solo = producer._take(preset("Night orbit", seed=14, length="loop8"), "Space")
    assert not interplay.space_take(solo)
    # The first complete exchange in this arrangement is the last hook.
    hooks = [parts for role, _, _, parts in E.sections(space) if role == "Hook"]
    assert len(hooks) == 2 and "counter" not in hooks[0] and "counter" in hooks[1]
    ev, _ = producer._preview(space)
    assert any(16 <= t < 32 for t, *_ in ev["counter"])


def test_three_recorded_takes_keep_their_grooves_and_export_the_same_midi(tmp_path):
    folder = Path(__file__).resolve().parents[1]/"docs"/"audio"/"Studio 1.20"/"Takes"
    plans = [E.load_plan_json(folder/f"{name}.sibbeat.json") for name in ("Hook", "Space", "Bounce")]
    assert [p["take"] for p in plans] == ["Hook", "Space", "Bounce"]
    assert all(p["sounds"] == plans[0]["sounds"] for p in plans)
    kicks, gates, calls = [], [], set()
    for p in plans:
        assert (p["root"], p["scale"], p["bpm"]) == (2, "minor", 94)
        ev, bars = E.arrange(p)
        assert bars == 4
        calls.add(tuple((t, m) for t, _, m, _ in ev["melody"] if t < 32))
        kicks.append(sum(v == "kick" and t % 4 != 0 for t, v, _ in ev["drums"]))
        gates.append(np.mean([d for _, d, *_ in ev["bass"]]))
        path = tmp_path / (p["take"]+".mid")
        E.write_midi(p, path)
        assert path.read_bytes() == (folder/path.name).read_bytes()
    assert len(calls) == 3
    assert kicks[1] < kicks[0] < kicks[2]
    assert gates[2] < gates[0] < gates[1]


def test_auto_producer_checks_second_half_groove_and_clashes(monkeypatch):
    p = preset("Night shift", seed=12, length="loop8")
    base = producer._preview(p)[0]
    conflict = [(t, d, m+1, v) for t, d, m, v in base["counter"] if t >= 64 and d > .9]
    assert conflict
    clear = dict(base, chords=[])
    clash = dict(clear, chords=conflict)
    assert producer._clashes(clear, 128) < producer._clashes(clash, 128)
    assert producer._clashes(clear, 64) == producer._clashes(clash, 64)
    original = producer._features(p)
    empty = dict(base, drums=[n for n in base["drums"] if n[0] < 64])
    monkeypatch.setattr(producer, "_preview", lambda _: (empty, False))
    assert original[2] > producer._features(p)[2]


def test_ranking_uses_the_fourth_bar_of_the_real_hook_without_an_early_drop():
    p = preset("Slow fade", length="auto_song", seed=104)
    score, _ = E.arrange(p)
    preview, audit = producer._preview(p)
    assert audit
    t = 0
    for name, bars, *_ in E.sections(p):
        if name == "Hook":
            assert bars == 8
            break
        t += 16*bars
    for part in E.PARTS:
        assert [(round(s-t, 5), *note) for s, *note in score[part] if t <= s < t+64] == [
            n for n in preview[part] if n[0] < 64]


def test_producer_and_roll_use_the_first_hook_with_a_real_instrumental_answer():
    p = preset("Night shift", length="auto_song", seed=734293677)
    score, _ = E.arrange(p)
    preview, verse = producer._preview(p)
    assert verse == 128
    pattern = E.pattern_for_editing(p)
    start = 0
    for role, size, _, parts in E.sections(p):
        if role == "Hook" and "counter" in parts:
            break
        start += 16*size
    played = [(round(s-start, 5), *args) for s, *args in score["counter"] if start <= s < start+128]
    assert pattern["counter"] == played and played
    assert [n for n in preview["counter"] if n[0] < verse] == played
    assert any(t < 64 for t, *_ in played) and any(t >= 64 for t, *_ in played)
    assert any(t == verse and k == "kick" for t, k, _ in preview["drums"])
    off = dict(preview, chords=[])
    rub = dict(preview, chords=[(t, d, m+1, v) for t, d, m, v in played if t >= 64])
    assert producer._ensemble_fit(off, verse) > producer._ensemble_fit(rub, verse)
    assert producer._clashes(off, 64) == producer._clashes(rub, 64)
    no_downbeat = dict(off, drums=[n for n in off["drums"] if n[:2] != (verse, "kick")])
    assert producer._ensemble_fit(off, verse) > producer._ensemble_fit(no_downbeat, verse)


def test_partial_audio_and_score_restore_without_touching_the_vocals():
    p = preset("Cross town", seed=58, length="loop", root=1, scale="minor")
    off = interplay.switch(p, "all", False)
    old, before = E.render_raw(off, 16000)
    new, after = E.render_raw(p, 16000)
    np.testing.assert_array_equal(old["counter"], new["counter"])
    changed = [k for k in E.PARTS if before[k] != after[k]]
    assert "melody" in changed and "counter" not in changed
    fresh = E.render_raw(p, 16000, parts=changed)[0]
    merged = {**old, **fresh}
    for key in E.PARTS:
        if key == "drums":
            for voice in new[key]:
                np.testing.assert_array_equal(merged[key][voice], new[key][voice])
        else:
            np.testing.assert_array_equal(merged[key], new[key])
    assert np.std(new["melody"]-old["melody"]) > 1.e-4


def test_backing_menu_switches_only_the_requested_setting(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path/"studio.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.beatmaker_panel import BeatMakerPanel
    from sib_studio.gui.beat_stage import BeatStage
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    panel = BeatMakerPanel(StudioState())
    stage = BeatStage(panel)
    try:
        assert [b.text() for b in panel.take_buttons] == ["Hook", "Space", "Bounce"]
        for i, take in enumerate(panel.take_buttons):
            option = stage.options.itemAt(i).widget()
            assert option.text() == take.text()
            assert take.toolTip() and take.toolTip() == option.toolTip()
        spec = next(p for p in E.BEAT_PRESETS if p["name"].endswith("Cross town"))
        panel.apply_preset(spec)
        # Presets describe a vocal arrangement, but the artist opts in.
        assert not panel._options()["beat_vocals"]
        assert not E.voices.used(E.make_plan(**panel._options(), seed=33))
        panel.include_voice.setChecked(True)
        panel.plan = E.make_plan(**panel._options(), seed=33)
        panel._sync_band(panel.plan)
        assert panel.plan["vocal_hook"]["mode"] == "duet"
        assert panel.band_menu.menuAction().isVisible()
        assert all(a.isChecked() and a.isEnabled() for a in panel.band_actions.values())
        assert panel.band_off.isEnabled() and not panel.band_on.isEnabled()
        def update(label, key, transform, parts):
            assert parts == []
            panel.plan = transform(panel.plan)
            panel._sync_band(panel.plan)
        monkeypatch.setattr(panel, "_run_partial_update", update)
        panel.band_actions["turns"].trigger()
        assert not interplay.active(panel.plan, "turns") and interplay.active(panel.plan, "voicing")
        panel.band_off.trigger()
        assert "interplay" not in panel.plan
        panel.band_on.trigger()
        assert all(interplay.active(panel.plan, key) for key in interplay.OPTIONS)
        panel._sync_band(dict(panel.plan, edited_parts=["drums"]))
        assert not panel.band_actions["turns"].isEnabled()
        panel._sync_band(dict(panel.plan, reference={"bpm": 94}))
        assert not panel.band_menu.menuAction().isVisible()
    finally:
        stage.close()
        stage.deleteLater()
        panel.close()
        panel.deleteLater()


def test_audition_of_scrolled_piano_roll_plays_the_visible_answer(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import beat_pianoroll as roll
    app = QApplication.instance() or QApplication([])
    p = preset("Night shift", seed=14, length="loop8")
    pattern = E.pattern_for_editing(p)
    assert pattern["counter"] and min(t for t, *_ in pattern["counter"]) >= 64
    received = []
    monkeypatch.setattr(roll, "sd", object())
    monkeypatch.setattr(roll, "_preview_audio", lambda data, sr: received.append(data))
    widget = roll.BeatPianoRollWidget(lambda updates: None)
    try:
        widget.load_plan(pattern)
        widget._switch_part("counter")
        widget.hbar.setValue(widget.hbar.maximum())
        widget.audition_loop()
        assert len(received) == 1 and abs(received[0]).max() > .1
        assert widget.canvas.export_tuples("counter") == pattern["counter"]
    finally:
        widget.close()
        widget.deleteLater()
