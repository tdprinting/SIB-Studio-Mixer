"""The same drummer and bassist should be recognizable through the song."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import (
    arrangement, compare, drums, engine as E, hi_hats, interplay, producer, song_pocket, studio_depth,
    sub_bass, workstation,
)


def take(seed=461061003, style="trap", flow="late", bpm=152, name="Bounce", **kwargs):
    p = E.make_plan(style=style, length="auto_song", seed=seed, flow=flow, bpm=bpm,
                    swing=.31, beat_vocals=False, environment="off", **kwargs)
    if name:
        p = producer._take(p, name)
    return dict(p, design=dict(p["design"], song_pocket=1))


def legacy(plan):
    return dict(plan, design={k: v for k, v in plan["design"].items() if k != "song_pocket"})


def kicks(events):
    return [t for t, k, v in events["drums"] if k == "kick"]


def groups(p, events):
    start = 0
    for name, size, _, parts in E.sections(p):
        if name in ("Hook", "Verse") and {"drums", "bass"} <= parts:
            yield name, start, size
        start += size * 16


def section(notes, start, size):
    return [n for n in notes if start <= n[0] < start + size * 16]


def cells(onsets, start, size):
    return [tuple(t % 16 for t in onsets if start+16*i <= t < start+16*(i+1)) for i in range(size)]


@pytest.mark.parametrize("args", [
    (), (872043258, "melodic_trap", "float", 134), (8392, "drill", None, 142, None),
    (525976249, "westcoast", "swing", 97, "Hook"), (460415734, "boombap", "push", 89, "Space"),
    (191422028, "rnb", None, 84, "Hook"),
])
def test_repeated_feet_follow_harmony_and_keep_backbeats_stops_and_saved_takes(args):
    p = take(*args)
    saved = deepcopy(p)
    old = legacy(p)
    before, count = E.arrange(old)
    current, bars = E.arrange(p)
    assert bars == count and p == saved
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p))) == (current, bars)
    assert E.arrange(E.deserialize_plan(E.serializable_plan(old))) == (before, count)
    assert E.arrange(dict(p, design=dict(p["design"], song_pocket=0))) == (before, count)
    assert [n for n in current["drums"] if n[1] in ("clap", "snare", "rim", "snap")] == [
        n for n in before["drums"] if n[1] in ("clap", "snare", "rim", "snap")]
    sw = drums.swing_for(p)
    low = current["bass"]
    assert all(drums.apply_swing(a[0], sw)+a[1] <= drums.apply_swing(b[0], sw)+.0001
               for a, b in pairwise(low))
    assert all(d > 0 and (g is None or 0 < abs(g-m) <= 12) for _, d, m, _, g in low)
    played = kicks(current)
    matches = total = 0
    for name, start, size in groups(p, current):
        phrase = cells(played, start, size)
        matches += sum(a == b for a, b in zip(phrase, phrase[2:]))
        total += max(0, size-2)
        assert {t for t, *_ in section(low, start, size)} <= set(played)
        end = start + 16*(size-1)
        for part in ("bass", "drums"):
            assert section(current[part], end, 1) == section(before[part], end, 1)
    assert total and matches >= .5*total
    for pause, end, _ in studio_depth.hook_rests(p, E.sections(p)):
        assert not any(pause <= t < end for t in played)
        assert all(t >= end or drums.apply_swing(t, sw)+d <= pause+.001 for t, d, *_ in low)


def test_sixteenths_retain_every_strike_and_accents_leave_room_for_a_verse():
    p = hi_hats.change(take(193749252, bpm=157), "sixteenths")
    before, after = (E.arrange(q)[0] for q in (legacy(p), p))
    def hats(ev):
        return [(t, k, v) for t, k, v in ev["drums"] if k in ("hat", "openhat")]
    assert [n[:2] for n in hats(before)] == [n[:2] for n in hats(after)]
    assert sum(v for _, _, v in hats(after)) < .82*sum(v for _, _, v in hats(before))
    on = [v for t, _, v in hats(after) if round(t) % 4 == 0]
    weak = [v for t, _, v in hats(after) if round(t) % 2]
    assert sum(on)/len(on) > 1.5*sum(weak)/len(weak)
    off = E.arrange(hi_hats.change(p, "off"))[0]
    assert not hats(off)
    assert kicks(off) == kicks(after)


def test_turns_and_follow_kick_have_distinct_jobs():
    p = take()
    free = E.arrange(p)[0]
    locked = E.arrange(E.set_rhythm(p, "bass", "lock"))[0]
    assert kicks(free) == kicks(locked)
    assert len(locked["bass"]) > len(free["bass"])
    for name, start, size in groups(p, locked):
        assert [n[0] for n in section(locked["bass"], start, size)] == [
            t for t in kicks(locked) if start <= t < start+size*16]
    off = E.arrange(interplay.switch(p, "turns", False))[0]
    assert kicks(free) != kicks(off)
    for name, start, size in groups(p, free):
        assert cells(kicks(free), start, 2) == cells(kicks(off), start, 2)


def test_hook_grid_edits_are_last_and_full_grid_bypasses_the_pocket():
    p = take()
    pattern = E.pattern_for_editing(p)
    grid = deepcopy(pattern["drum_grid_bars"])
    for cell in grid[2]["kick"]:
        cell["on"] = False
    edited = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    score, _ = E.arrange(edited)
    for name, start, size in groups(p, score):
        if name == "Hook" and size >= 3:
            assert not any(start+32 <= t < start+48 for t in kicks(score))
            assert not section(score["bass"], start+32, 1)
    whole = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    assert not song_pocket.active(whole)
    assert E.arrange(whole)[0]["drums"] == E.arrange(legacy(whole))[0]["drums"]
    assert compare.passages(p)["Hook"][0] == compare.passages(edited)["Hook"][0]


def test_skip_opening_rest_and_replay_the_rhythm_on_the_new_chord():
    p = take()
    chart = []
    out = {"drums": [], "bass": []}
    for i in range(8):
        root = 36 if i < 4 else 32
        bar = arrangement.Bar("Verse", 0, i, 8, False, True, .8, 16, root_pc=root % 12)
        chart.append((bar, {root % 12}, {"drums", "bass"}))
        if i in (0, 4):
            continue
        for t in ([0, 7] if i == 2 else [0, 11]):
            out["drums"].append((16*i+t, "kick", 90))
            out["bass"].append((16*i+t, 3., root, 88, None))
    song_pocket.arrange(p, out, chart)
    assert cells(kicks(out), 0, 8)[::2] == [(), (0, 7), (), (0, 7)]
    assert cells([t for t, *_ in out["bass"]], 0, 8)[::2] == [(), (0, 7), (), (0, 7)]
    assert [m for _, _, m, _, _ in section(out["bass"], 6*16, 1)] == [32, 32]


def test_fourth_bar_remembers_a_short_late_slide_without_promoting_it_to_beat_one():
    p = take(seed=327010775, name="Hook", flow="float", bpm=136)
    p = interplay.switch(p, "turns", True)
    p["rhythm"] = dict(p["rhythm"], sub=True)
    chart = []
    source = {"drums": [], "bass": []}
    for i in range(8):
        bar = arrangement.Bar("Hook", 0, i, 8, False, False, 1., 16, root_pc=8)
        chart.append((bar, {8, 11, 3}, {"drums", "bass"}))
        source["drums"].extend([(16*i, "kick", 111), (16*i+8, "snare", 106)])
        d = 7.73 if i in (3, 5) else 15.
        source["bass"].append((16*i, d, 32, 105, None))
        if i in (3, 5):
            source["drums"].append((16*i+12, "kick", 85))
            source["bass"].append((16*i+12, 3.76, 44, 92, 36))

    def play(plan):
        out = deepcopy(source)
        song_pocket.arrange(plan, out, chart)
        return out

    current = play(p)
    assert section(current["bass"], 48, 1) == section(source["bass"], 48, 1)
    assert 60 in kicks(current)
    assert section(current["bass"], 80, 1) == [(80, 15., 32, 105, None)]
    for quiet in (interplay.switch(p, "turns", False), E.set_rhythm(p, "fills", "off")):
        ev = play(quiet)
        assert 60 not in kicks(ev)
        assert section(ev["bass"], 48, 1) == [(48, 15., 32, 105, None)]
    long = play(E.set_rhythm(p, "bass", "space"))
    assert kicks(long) == kicks(current)
    assert len(section(long["bass"], 48, 1)) == 1
    locked = play(E.set_rhythm(p, "bass", "lock"))
    assert kicks(locked) == [t for t, *_ in locked["bass"]] == kicks(current)


def test_requested_drill_slide_follows_the_last_kick_after_a_skipped_middle_attack():
    p = take(956015884, "drill", None, 144, "Hook")
    p["design"] = dict(p["design"], slide_request=1)
    p["rhythm"] = dict(p["rhythm"], sub=True)
    chart = [(arrangement.Bar("Hook", 0, i, 4, False, False, 1., 16, root_pc=3),
              {3, 6, 10}, {"drums", "bass"}) for i in range(4)]
    out = {"drums": [(s, "kick", 108) for s in (0, 3, 6, 10, 13)],
           "bass": [(0, 2.5, 39, 101, None), (6, 2.2, 39, 83, None),
                    (10, 2.9, 46, 82, 39), (13, 1.7, 46, 88, None)]}
    song_pocket.arrange(p, out, chart)
    assert kicks(out) == [0, 6, 13]
    assert [n[0] for n in out["bass"]] == [0, 13]
    assert out["bass"][0][2:] == (39, 101, None)
    assert out["bass"][1][2:] == (46, 82, 39)
    assert drums.apply_swing(13, drums.swing_for(p)) + out["bass"][1][1] < 16


def test_continuous_sixteenths_do_not_erase_the_verse_players_half_bar_stop():
    p = hi_hats.change(take(884125158, bpm=157), "sixteenths")
    chart = [(arrangement.Bar("Verse", 0, i, 8, False, False, .8, 16, root_pc=9),
              {9, 0, 4}, {"drums", "bass"}) for i in range(4)]
    out = {"drums": [(18, "kick", 90), (24, "clap", 80), (48, "kick", 92)] +
                    [(48+s, "hat", 80) for s in range(14)],
           "bass": [(18, 6., 33, 87, None), (48, 5.7, 33, 90, None)]}
    song_pocket.arrange(p, out, chart)
    assert kicks(out) == [18, 48]
    assert section(out["bass"], 48, 1) == [(48, 5.7, 33, 90, None)]
    assert [t for t, k, _ in out["drums"] if k == "hat"] == list(range(48, 62))


def test_melodic_808_control_hears_a_repeated_root_before_a_longer_rest():
    p = take(214359072, "trap", "swing", 138, "Hook", root=5, scale="minor", sounds={"bass": "synth:808"})
    chart = []
    for i in range(4):
        root, chord = (5, {0, 5, 7, 8}) if not i else (10, {1, 5, 8, 10})
        chart.append((arrangement.Bar("Hook", 0, i, 4, False, False, 1., 16, root_pc=root),
                      chord, {"drums", "bass", "chords"}))
    source = {"drums": [(s, "kick", 98) for s in (0, 7, 16)],
              "bass": [(0, 5.2, 29, 98, None), (7, 4., 29, 77, None), (16, 9., 34, 93, None)]}

    def play(plan, notes=source):
        out = deepcopy(notes)
        song_pocket.arrange(plan, out, chart)
        return out

    off = sub_bass.change(p, pickups=False)
    on = sub_bass.change(p, pickups=True)
    before, after = play(off), play(on)
    assert before["drums"] == after["drums"]
    assert before["bass"][1] == (7, 4., 29, 77, None)
    assert after["bass"][1] == (7, 4., 32, 77, None)
    assert before["bass"][::2] == after["bass"][::2]
    assert play(E.set_rhythm(on, "bass", "lock")) == play(E.set_rhythm(off, "bass", "lock"))
    sliding = deepcopy(source)
    sliding["bass"][1] = (7, 4., 29, 77, 34)
    assert play(on, sliding) == play(off, sliding)


def test_melodic_808_changes_only_weak_pitches_in_the_performed_score():
    p = take(619898921, "melodic_trap", "float", 132, "Hook", root=3, scale="minor",
             sounds={"bass": "synth:808"})
    off = sub_bass.change(p, pickups=False)
    on = sub_bass.change(p, pickups=True)
    a, b = (E.arrange(q)[0] for q in (off, on))
    assert E.score_changes(a, b) == {"bass"}
    assert len(a["bass"]) == len(b["bass"])
    playing = set(kicks(b))
    for old, note in zip(a["bass"], b["bass"]):
        if old != note:
            assert note[:2] == old[:2] and note[3:] == old[3:]
            assert note[4] is None and note[0] % 16 >= 5 and note[0] in playing
    assert producer._preview(on, ranking=True) == producer._preview(on)
    assert E.arrange(E.deserialize_plan(E.serializable_plan(on)))[0] == b


@pytest.mark.parametrize("settings", [
    dict(seed=214359072, style="trap", flow="swing", bpm=138),
    dict(seed=539928168, style="rnb", flow=None, bpm=79, direction="night"),
    dict(seed=13152, style="country", flow=None, bpm=142, idea="Country trap, with fiddle and 808s"),
])
def test_hook_returns_recall_the_opening_while_turnarounds_remain_local(settings, monkeypatch):
    p = take(name="Hook", **settings)
    assert song_pocket.active(p)
    cross = p["style"] == "country"
    current, _ = E.arrange(p)
    with monkeypatch.context() as m:
        m.setattr(song_pocket, "arrange", lambda *args: None)
        original, _ = E.arrange(p)
    anchors = []
    for name, start, size in groups(p, current):
        if name == "Verse":
            if cross:
                for part in ("drums", "bass"):
                    assert section(current[part], start, size) == section(original[part], start, size)
            continue
        if size >= 8:
            length = 4 if cross else 3
            feet = tuple(t-start for t in kicks(current) if start <= t < start+length*16)
            bass = tuple(t-start for t, *_ in section(current["bass"], start, length))
            hats = tuple(round(t-start) for t, k, _ in section(current["drums"], start, length)
                         if k in ("hat", "openhat"))
            anchors.append((feet, bass) if cross else (feet, bass, hats))
        end = start + 16*(size-1)
        for part in ("drums", "bass"):
            assert section(current[part], end, 1) == section(original[part], end, 1)
    assert len(anchors) >= 2 and all(a == anchors[0] for a in anchors)
    if cross:
        # The responding guitar player's third and fourth bars are separate.
        feet = anchors[0][0]
        assert [t for t in feet if t < 32] != [t-32 for t in feet if t >= 32]
        assert [h for h in current["drums"] if h[1] != "kick"] == [
            h for h in original["drums"] if h[1] != "kick"]


@pytest.mark.parametrize("settings", [
    {},
    dict(seed=191422028, style="rnb", flow=None, bpm=84, name="Hook", direction="night"),
])
def test_piano_roll_changes_the_bass_and_keeps_the_drummer_even_under_hook_edits(settings):
    p = take(**settings)
    grid = deepcopy(E.pattern_for_editing(p)["drum_grid_bars"])
    hat = grid[0]["hat"][5]
    hat["on"] = not hat["on"]
    p = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    initial, _ = E.arrange(p)
    notes = E.pattern_for_editing(p)["bass"][:]
    t, d, m, v, g = notes[0]
    notes[0] = (t, d, m+1, v, g)
    edited = E.apply_note_edits(p, {"bass": notes})
    current, _ = E.arrange(edited)
    assert current["drums"] == initial["drums"]
    start, _ = compare.passages(p)["Hook"]
    assert [(s-start, *rest) for s, *rest in section(current["bass"], start, 1)] == section(notes, 0, 1)
    assert E.arrange(E.deserialize_plan(E.serializable_plan(edited)))[0] == current
    cleared, _ = E.arrange(E.apply_note_edits(edited, {"bass": []}))
    assert cleared["drums"] == initial["drums"]
    assert cleared["bass"] == []


def test_whole_pattern_hat_change_retains_the_original_bass_phrase():
    p = take()
    pattern = E.pattern_for_editing(p)
    grid = deepcopy(pattern["drum_grid_bars"])
    cell = grid[0]["hat"][3]
    cell["on"] = not cell["on"]
    edited = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    assert E.pattern_for_editing(edited)["bass"] == pattern["bass"]


@pytest.mark.parametrize("args", [
    (606358883, "melodic_trap", "float", 134, "Hook"),
    (956015884, "drill", None, 144, "Hook"),
])
def test_adding_counter_to_one_verse_retains_the_band_on_every_visit(args):
    p = take(*args)
    original = deepcopy(p)
    form = E.serialize_sections(p)
    changed = deepcopy(form)
    i = next(i for i, row in enumerate(form) if row[0] == "Verse")
    assert "counter" not in form[i][3]
    changed[i][3] = sorted([*changed[i][3], "counter"])
    q = workstation.arrange(p, changed)
    assert p == original and song_pocket.active(q)
    assert E.serialize_sections(q) == changed
    before, bars = E.arrange(p)
    current, count = E.arrange(q)
    assert count == bars
    for part in ("drums", "bass", "melody"):
        assert current[part] == before[part]
    start = 16*sum(n for _, n, _, _ in form[:i])
    assert not section(before["counter"], start, form[i][1])
    assert section(current["counter"], start, form[i][1])
    for part in before:
        outside = lambda notes: [n for n in notes if not start <= n[0] < start+16*form[i][1]]
        assert outside(before[part]) == outside(current[part])
    saved = E.deserialize_plan(E.serializable_plan(q))
    assert E.serialize_sections(saved) == changed
    assert E.arrange(saved) == (current, count)
    assert workstation.arrange(saved, form) == E.deserialize_plan(E.serializable_plan(original))


def test_muting_one_player_in_a_hook_leaves_every_other_performance_untouched():
    p = take(606358883, "melodic_trap", "float", 134, "Hook")
    form = E.serialize_sections(p)
    i = next(i for i, row in enumerate(form) if row[0] == "Hook" and {"drums", "bass"} <= set(row[3]))
    start = 16*sum(n for _, n, _, _ in form[:i])
    end = start + 16*form[i][1]
    before, bars = E.arrange(p)
    for part in ("drums", "bass"):
        changed = deepcopy(form)
        changed[i][3].remove(part)
        edited = workstation.arrange(p, changed)
        after, count = E.arrange(edited)
        assert count == bars and E.serialize_sections(edited) == changed
        assert E.score_changes(before, after) == {part}
        assert after[part] == [n for n in before[part] if not start <= n[0] < end]


def test_written_parts_and_other_sources_remain_unchanged():
    p = take()
    for settings in (dict(edited_parts=["drums"]),
                     dict(style="country"), dict(style="pop"), dict(density="original"),
                     dict(custom_sections=E.serialize_sections(p)), dict(direction="switch"),
                     *({k: {"version": 1}}
                       for k in ("sketch", "reference", "songbook", "vocal_fit", "instrument_clip", "kit_source"))):
        assert not song_pocket.active(dict(p, **settings))
