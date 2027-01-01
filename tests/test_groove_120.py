"""A recurring hat figure, swung pickups and full-length editable MIDI loops."""
from collections import Counter
from copy import deepcopy
from io import BytesIO
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import drums, engine as E, phrases, producer


def plain(plan):
    rhythm = plan["rhythm"].copy()
    rhythm.pop("hat_phrase", None)
    return dict(plan, rhythm=rhythm)


def hats(score):
    return [(t, v) for t, v, _ in score["drums"] if v in ("hat", "openhat")]


@pytest.mark.parametrize("idea,style", [
    ("technical rap", "trap"), ("", "melodic_trap"), ("", "boombap"),
    ("", "westcoast"), ("", "rnb"), ("", "lofi"), ("", "detroit"),
])
def test_hi_hat_phrases_vary_onsets_without_moving_the_rest_of_the_band(idea, style):
    openings = set()
    for seed in range(16):
        p = E.make_plan(idea, style=style, seed=seed, length="loop", humanize=0, swing=.45)
        base, _ = E.arrange(plain(p))
        new, _ = E.arrange(p)
        openings.add(tuple(t for t, _ in hats(new) if t < 32))
        assert set(hit for hit in hats(base) if hit[0] % 4 == 0) <= set(hats(new))
        for k in ("melody", "counter", "bass", "chords"):
            assert base[k] == new[k]
        assert [h for h in base["drums"] if h[1] != "hat"] == [h for h in new["drums"] if h[1] != "hat"]
        assert E.pattern_for_editing(p)["drum_events"] == new["drums"]
        sw = drums.swing_for(p)
        ticks = sorted(t for t, v, _ in drums.swing_hits(new["drums"], sw) if v in ("hat", "openhat"))
        assert all(b-a > .45 for a, b in pairwise(ticks))
    assert len(openings) >= 5


def test_hat_catches_the_kick_and_repeats_then_yields_to_the_fill(tmp_path, monkeypatch):
    p = E.make_plan("technical rap", style="trap", seed=0, length="loop", humanize=0, swing=.4)
    p["rhythm"]["hat_phrase"] = [[2, "kick"], [6, "late"]]
    score, _ = E.arrange(p)
    played = drums.swing_hits(score["drums"], drums.swing_for(p))
    for start in (0, 32):
        assert {v for t, v, _ in played if t == start+3.4} >= {"kick", "hat"}
        assert not any(t == start+2 and v == "hat" for t, v, _ in played)
    roll = [t for t, v, _ in played if 22 <= t < 24 and v == "hat"]
    assert roll == pytest.approx([22, 22+2/3, 22+4/3], abs=.0001)
    more, _ = E.arrange(producer._take(p, "Bounce"))
    assert (2, "hat") in hats(more) and (3, "hat") in hats(more)
    off, _ = E.arrange(E.set_rhythm(producer._take(p, "Bounce"), "fills", "off"))
    assert (2, "hat") not in hats(off)
    assert (3, "hat") in hats(off) and (23, "hat") in hats(off)
    sparse, _ = E.arrange(producer._take(p, "Space"))
    assert (2, "hat") not in hats(sparse) and (3, "hat") not in hats(sparse)
    path = tmp_path/"rhythm.sibbeat.json"
    E.save_plan_json(p, path)
    assert E.arrange(E.load_plan_json(path))[0] == score
    monkeypatch.setattr("random.randrange", lambda *args: 564)
    assert E.arrange(E.reroll(p, "bass"))[0]["drums"] == score["drums"]
    assert hats(E.arrange(E.reroll(p, "drums"))[0]) != hats(score)


def test_original_pulse_and_hand_edits_are_preserved():
    p = E.make_plan("technical rap", style="trap", seed=0, length="loop", humanize=0)
    p["rhythm"]["hat_phrase"] = [[2, "kick"], [6, "late"]]
    for q in (dict(p, design=dict(p["design"], version=1)), dict(p, sketch={"bars": 4}),
              dict(p, direction="switch"), dict(p, reference={"bpm": 96}),
              dict(p, rap=dict(p["rap"], phrasing=1))):
        assert E.arrange(q) == E.arrange(plain(q))
    bars = drums.events_to_grid_bars([], 4)
    bars[0]["hat"][2].update(on=True, div=3, vel=98)
    manual = E.apply_drum_grid_bars(p, bars)
    assert E.arrange(manual)[0]["drums"] == manual["drum_events"]
    assert not E.arrange(dict(p, custom_sections=[["Hook", 8, 1., ["chords"]]]))[0]["drums"]


@pytest.mark.parametrize("style", ["trap", "boombap", "rnb", "lofi"])
def test_editing_only_bass_still_shows_the_performed_drums(style):
    p = E.make_plan(style=style, seed=121, length="loop")
    bass = [(2., 4., 40, 75, None)]
    p = dict(p, edited_parts=["bass"], bass=bass, bass_verse=bass)
    pattern = E.pattern_for_editing(p)
    played = E.arrange(p)[0]["drums"]
    assert pattern["drum_events"] == played
    assert pattern["drum_grid_bars"] == drums.events_to_grid_bars(played)
    assert pattern["bass"] == bass
    for q in (p, E.apply_drum_grid_bars(p, pattern["drum_grid_bars"])):
        assert E.arrange(q)[0]["bass"] == bass


@pytest.mark.parametrize("style,idea", [("trap", "technical rap"), ("boombap", "soul rap")])
def test_grid_keeps_other_strokes_and_bass_when_changing_one_cell(style, idea, tmp_path):
    p = E.make_plan(idea, style=style, seed=0, length="loop", humanize=.67, swing=.4, glide=1.)
    p = E.shift_part_octave(p, "bass", -1)
    before = E.arrange(p)[0]
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[0]["perc"][1].update(on=True, div=2, vel=94)
    q = E.apply_drum_grid_bars(p, grid)
    path = tmp_path/"edited.sibbeat.json"
    E.save_plan_json(q, path)
    q = E.load_plan_json(path)
    after = E.arrange(q)[0]
    assert after["bass"] == before["bass"]
    assert [t for t, v, _ in after["drums"] if v == "perc"] == [1, 1.5]
    assert sorted(h for h in after["drums"] if h[1] != "perc") == sorted(before["drums"])
    if style == "trap":
        roll = [h for h in after["drums"] if 22 <= h[0] < 24 and h[1] == "hat"]
        assert len(roll) == 3 and roll[1][0] == pytest.approx(22+2/3, abs=.0001)
        # A velocity edit keeps the drummer's original triplet subdivision.
        grid[1]["hat"][6]["vel"] = 97
        louder = E.arrange(E.apply_drum_grid_bars(q, grid))[0]["drums"]
        changed = [h for h in louder if 22 <= h[0] < 24 and h[1] == "hat"]
        assert [h[0] for h in changed] == [h[0] for h in roll]
        assert max(h[2] for h in changed) == 97
    else:
        assert any(.15 <= t % 2 < .2 for t, v, _ in after["drums"] if v == "hat")


def test_grid_kick_changes_relock_bass_slides_on_the_swung_clock():
    p = E.make_plan("technical rap", style="trap", seed=9, length="loop", swing=.45, glide=1.,
                    sounds={"bass": "synth:808"})
    grid = drums.events_to_grid_bars([], bars=4)
    for t in (0, 3, 6, 11, 14):
        grid[0]["kick"][t]["on"] = True
    q = E.apply_drum_grid_bars(p, grid)
    line = E.arrange(q)[0]["bass"]
    assert [t for t, *_ in line] == [0, 3, 6, 11, 14]
    assert any(g is not None for _, _, _, _, g in line)
    swing = drums.swing_for(q)
    for a, b in pairwise(line):
        assert drums.apply_swing(a[0], swing)+a[1] <= drums.apply_swing(b[0], swing)
    assert line[-1][0]+line[-1][1] <= 16


def test_grid_keeps_early_downbeats_and_unlisted_fills_until_cleared():
    p = E.make_plan(style="rnb", seed=34, length="loop")
    written = [(0, "kick", 117), (2, "hat", 84), (14, "htom", 87), (15, "ltom", 100),
               (15.98907, "hat", 90), (16, "kick", 112), (18.12, "hat", 72), (26, "pedal", 63)]
    grid = drums.events_to_grid_bars(written)
    assert grid[1]["hat"][0]["on"]
    p = dict(p, drum_events=written, drum_events_verse=written, edited_parts=["drums"], drum_grid_bars=grid)
    updated = E.apply_drum_grid_bars(p, grid)
    assert E.arrange(updated)[0]["drums"] == written
    for slot in grid[0]["hat"]:
        slot["on"] = False
    after = E.arrange(E.apply_drum_grid_bars(p, grid))[0]["drums"]
    assert not any(v in ("htom", "ltom") for _, v, _ in after)
    assert (26, "pedal", 63) in after
    blank = E.apply_drum_grid_bars(updated, drums.events_to_grid_bars([]))
    assert not E.arrange(blank)[0]["drums"]


def test_changing_a_subdivision_replaces_only_that_cell():
    played = [(0, "kick", 110), (.5, "kick", 69), (2.1, "hat", 88), (2.66, "shaker", 62),
              (6, "hat", 75), (6.6667, "hat", 43), (7.3333, "hat", 67), (8.053, "snare", 97)]
    bars = drums.events_to_grid_bars(played, 1)
    assert drums.apply_grid_bars_to_events(bars, performed=played)[0] == played
    bars[0]["hat"][6].update(div=3, vel=105)
    after, _ = drums.apply_grid_bars_to_events(bars, performed=played)
    assert after[:4] == played[:4] and after[-2:] == played[-2:]
    assert [t for t, _, _ in after[4:7]] == [6, 6.3333, 6.6667]
    assert max(w for _, _, w in after[4:7]) == 105


def _groove(name, form="auto_song", seed=321):
    spec = next(s for s in E.BEAT_PRESETS if s["name"].endswith(name))
    return E.make_plan(spec["idea"], style=spec["style"], seed=seed, length=form,
                       bpm=spec["bpm"], humanize=.67, swing=.4, glide=1.)


@pytest.mark.parametrize("name", ["Night shift", "Slow fade", "Cross town", "UK Drill", "Detroit 192"])
def test_long_loop_grid_keeps_the_lift_in_bars_five_to_eight(name, tmp_path):
    p = E.shift_part_octave(_groove(name, "loop8"), "bass", -1)
    score, _ = E.arrange(p)
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    assert len(grid) == 8
    grid[5]["perc"][1].update(on=True, div=3, vel=92)
    written = E.apply_drum_grid_bars(p, grid)
    E.save_plan_json(written, tmp_path/"lift.json")
    q = E.load_plan_json(tmp_path/"lift.json")
    assert E.pattern_for_editing(q)["drum_grid_bars"] == grid
    after, _ = E.arrange(q)
    for k in E.PARTS:
        if k != "drums":
            assert after[k] == score[k]
    assert not (Counter(score["drums"])-Counter(after["drums"]))
    additions = sorted((Counter(after["drums"])-Counter(score["drums"])).elements())
    assert [(t, v) for t, v, _ in additions] == [(81., "perc"), (81.3333, "perc"), (81.6667, "perc")]
    assert not E.can_edit_hooks(q)
    # An explicitly supplied short pattern still tiles over the full loop.
    repeated = E.apply_drum_grid_bars(p, grid[:4])
    assert repeated["kick_by_bar"][:4] == repeated["kick_by_bar"][4:]


def test_moving_one_loop_kick_keeps_the_other_seven_bass_bars():
    p = _groove("Cross town", "loop8")
    before = E.arrange(p)[0]
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    for step, cell in enumerate(grid[6]["kick"]):
        cell.update(on=step in (0, 3, 4, 13), div=1)
    changed = E.apply_drum_grid_bars(p, grid)
    after = E.arrange(changed)[0]
    assert [n[0] for n in after["bass"] if n[0]//16 == 6] == [96, 99, 100, 109]
    for k in ("drums", "bass"):
        assert Counter(n for n in after[k] if n[0]//16 != 6) == Counter(n for n in before[k] if n[0]//16 != 6)
    grid[6] = drums.events_to_grid_bars([], 1)[0]
    cleared = E.arrange(E.apply_drum_grid_bars(changed, grid))[0]
    assert not any(n[0]//16 == 6 for n in cleared["drums"]+cleared["bass"])


def _hooks(plan, bar):
    cursor = 0
    for name, size, _, parts in E.sections(plan):
        if name == "Hook" and "drums" in parts:
            for b in range(bar, size, plan["loop_bars"]):
                yield (cursor+b)*16
        cursor += size


@pytest.mark.parametrize("name", ["Night shift", "Cross town", "Slow fade", "UK Drill"])
def test_song_grid_edits_only_the_requested_hook_steps(name, tmp_path):
    p = _groove(name)
    initial = deepcopy(p)
    before = E.arrange(p)[0]
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    assert E.can_edit_hooks(p) and len(grid) == 8
    assert E.apply_drum_grid_bars(p, grid) == p
    original = deepcopy(grid)
    grid[5]["perc"][1].update(on=True, vel=93, div=2)
    edited = E.apply_drum_grid_bars(p, grid)
    assert p == initial
    path = tmp_path/"hooks.sibbeat.json"
    E.save_plan_json(edited, path)
    q = E.load_plan_json(path)
    after = E.arrange(q)[0]
    assert E.pattern_for_editing(q)["drum_grid_bars"] == grid
    targets = list(_hooks(p, 5))
    assert len(targets) >= 2
    added = [(t+delay, "perc", v) for t in targets for delay, v in [(1, 63), (1.5, 93)]]
    assert Counter(after["drums"]) == Counter(before["drums"]) + Counter(added)
    assert after == dict(before, drums=after["drums"])
    grid[1]["perc"][9].update(on=True, vel=110, div=1)
    more = E.apply_drum_grid_bars(q, grid)
    assert Counter(E.arrange(more)[0]["drums"]) == Counter(after["drums"]) + Counter(
        (t+9, "perc", 110) for t in _hooks(p, 1))
    restored = E.apply_drum_grid_bars(more, original)
    assert "hook_edits" not in restored["rhythm"] and E.arrange(restored)[0] == before
    full = E.apply_drum_grid_bars(q, grid, hooks_only=False)
    assert "drums" in full["edited_parts"] and "hook_edits" not in full["rhythm"]
    assert not E.can_edit_hooks(full)
    with pytest.raises(ValueError):
        E.apply_drum_grid_bars(full, grid, hooks_only=True)


def test_hook_dynamics_follow_each_existing_hit_and_leave_rests_intact():
    p = _groove("Night shift")
    score = E.arrange(p)[0]
    pattern = E.pattern_for_editing(p)
    for row in pattern["drum_grid_bars"]:
        for voice in ("kick", "hat"):
            for cell in row[voice]:
                if cell["on"]:
                    cell["vel"] = 58
    q = E.apply_drum_grid_bars(p, pattern["drum_grid_bars"])
    after = E.arrange(q)[0]
    assert score["drums"] != after["drums"]
    assert [h[:2] for h in score["drums"]] == [h[:2] for h in after["drums"]]
    assert after == dict(score, drums=after["drums"])
    assert E.arrange(E.deserialize_plan(E.serializable_plan(q)))[0] == after
    assert "hook_edits" in E.reroll(q, "melody")["rhythm"]
    assert "hook_edits" not in E.reroll(q, "drums")["rhythm"]
    hidden = dict(q, custom_sections=[["Hook", 8, 1., ["chords", "bass", "melody", "counter"]]])
    assert not E.can_edit_hooks(hidden) and not E.arrange(hidden)[0]["drums"]


def test_sequencer_shows_both_halves_then_switches_back_to_four_bars(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.beatmaker_panel import DrumStepSequencer
    app = QApplication.instance() or QApplication([])
    applied = []
    seq = DrumStepSequencer(applied.append)
    try:
        p = _groove("Night shift")
        pattern = E.pattern_for_editing(p)
        seq.load_events(pattern["drum_events"], pattern["drum_grid_bars"], hooks_only=E.can_edit_hooks(p))
        assert seq.hooks_only.isChecked() and seq.apply_btn.text() == "Apply to hooks"
        assert len(seq.current_grid_bars()) == 8 and not seq.bar_btns[7].isHidden()
        seq.bar_btns[7].click()
        assert seq.cur_bar == 7
        seq.buttons["perc"][1]._set_div(3)
        seq.bar_btns[3].click()
        assert seq.cur_bar == 3 and not seq.buttons["perc"][1].isChecked()
        seq.apply_btn.click()
        assert applied[0][7]["perc"][1]["div"] == 3
        assert applied[0][:7] == pattern["drum_grid_bars"][:7]
        seq.hooks_only.click()
        assert seq.apply_btn.text() == "Apply pattern"
        seq.bar_btns[6].click()
        seq.copy_btn.click()
        assert all(row == seq.grid_bars[0] for row in seq.current_grid_bars())
        seq.load_events([], drums.events_to_grid_bars([]))
        assert seq.hooks_only.isHidden() and not seq.hooks_only.isChecked()
        assert seq.bar_btns[4].isHidden() and seq.cur_bar < 4
        assert seq.bar_btns[seq.cur_bar].isChecked() and len(seq.current_grid_bars()) == 4
        assert not any(seq.current_grid()["kick"])
    finally:
        seq.close()
        app.processEvents()


@pytest.mark.parametrize("name", ["Night shift", "Cross town", "UK Drill", "Smooth R&B"])
def test_hook_kick_edits_keep_verses_and_other_bass_bars_intact(name):
    p = _groove(name)
    before = E.arrange(p)[0]
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    for step, c in enumerate(grid[5]["kick"]):
        c.update(on=step in (0, 3, 4, 11, 14), div=1, vel=105)
    q = E.apply_drum_grid_bars(p, grid)
    after = E.arrange(q)[0]
    targets = list(_hooks(p, 5))
    for part in ("bass", "drums"):
        def rest_of_song(score):
            return [n for n in score[part] if n[0]//16*16 not in targets]
        assert rest_of_song(after) == rest_of_song(before)
    for start in targets:
        kicks = {t for t, v, _ in after["drums"] if start <= t < start+16 and v == "kick"}
        assert {t for t, *_ in after["bass"] if start <= t < start+16} == kicks
        assert kicks == {start+i for i in (0, 3, 4, 11, 14)}
    sw = drums.swing_for(q)
    for a, b in pairwise(after["bass"]):
        assert drums.apply_swing(a[0], sw)+a[1] <= drums.apply_swing(b[0], sw)+.0001
    grid[5] = drums.events_to_grid_bars([], bars=1)[0]
    blank = E.apply_drum_grid_bars(q, grid)
    ev = E.arrange(blank)[0]
    for t in targets:
        assert not any(t <= n[0] < t+16 for n in ev["drums"]+ev["bass"])
    assert E.arrange(E.deserialize_plan(E.serializable_plan(blank)))[0] == ev
    written = [(80., 3., 40, 87, None)]
    custom = dict(blank, edited_parts=["bass"], bass=written, bass_verse=written)
    manual = E.arrange(custom)[0]["bass"]
    assert all((t, 3., 40, 87, None) in manual for t in targets)


def test_chord_strip_changes_only_the_requested_written_bar(tmp_path):
    p = E.make_plan(style="boombap", seed=21, length="loop8", progression=[0, 3, 4, 0])
    chords = [(0., 3., 64, 72), (17., 1., 69, 86), (38., 5., 61, 92),
              (80., 3., 58, 81), (96., 2., 55, 101)]
    p = dict(p, edited_parts=["chords"], chords=chords)
    q = E.update_chord_bar(p, 1, degree=5, quality="9th")
    assert p["progression"] == [0, 3, 4, 0] and p["chords"] == chords
    assert q["progression"] == [0, 5, 4, 0, 0, 3, 4, 0]
    assert q["chord_qualities"][1] == "9th" and q["chord_qualities"][5] == p["chord_qualities"][1]
    assert [n for n in q["chords"] if not 16 <= n[0] < 32] == chords[:1] + chords[2:]
    assert any(16 <= n[0] < 32 for n in q["chords"]) and chords[1] not in q["chords"]
    q["custom_sections"] = [["Verse", 8, .8, E.PARTS]]
    path = tmp_path/"written.sibbeat.json"
    E.save_plan_json(q, path)
    restored = E.load_plan_json(path)
    assert E.arrange(restored)[0]["chords"] == q["chords"]
    assert E.pattern_for_editing(restored)["chords"] == q["chords"]


def test_swung_pickup_releases_before_its_target_even_with_humanize_off():
    source = [(5, .85, 65, 61), (6, 2, 67, 87)]
    assert phrases.swing_releases(source, 0) == source
    assert phrases.swing_releases(source, .45) == [(5, .5, 65, 61), (6, 2, 67, 87)]
    assert source[0][1] == .85
    for style in ("boombap", "melodic_trap", "rnb"):
        p = E.make_plan(style=style, seed=2, length="loop8", swing=.45, humanize=0)
        for a, b in pairwise(p["melody"]):
            assert drums.apply_swing(a[0], .45)+a[1] <= drums.apply_swing(b[0], .45)+.0001
        manual = dict(p, melody=source, edited_parts=["melody"])
        assert E.arrange(manual)[0]["melody"] == source


def midi_tracks(path, *, expected=6):
    """Decode the emitted SMF message types, including the delta before each end marker."""
    def number(stream):
        value = 0
        while True:
            byte = stream.read(1)[0]
            value = (value << 7) + (byte & 127)
            if byte < 128:
                return value

    with path.open("rb") as file:
        assert file.read(14) == b"MThd\x00\x00\x00\x06\x00\x01" + expected.to_bytes(2, "big") + b"\x01\xe0"
        while file.read(4) == b"MTrk":
            stream = BytesIO(file.read(int.from_bytes(file.read(4), "big")))
            tick = 0
            events = []
            while True:
                tick += number(stream)
                kind = stream.read(1)[0]
                if kind == 255:
                    meta = stream.read(1)[0]
                    stream.read(number(stream))
                    if meta == 47:
                        assert not stream.read(1)
                        break
                else:
                    data = stream.read(1 if kind >> 4 == 12 else 2)
                    events.append((tick, kind, data))
            yield tick, events


@pytest.mark.parametrize("length,bars", [("loop", 4), ("loop8", 8)])
def test_midi_keeps_the_whole_loop_on_every_track(length, bars, tmp_path):
    p = E.make_plan("technical rap", seed=0, length=length, style="trap", swing=.4)
    p["rhythm"]["hat_phrase"] = [[2, "kick"], [6, "late"]]
    # An empty part and a roll ending right at the seam are both full bars.
    p = dict(p, edited_parts=["counter"], counter=[])
    path = tmp_path/"loop.mid"
    E.write_midi(p, path)
    tracks = list(midi_tracks(path))
    assert [end for end, _ in tracks] == [bars*4*480]*6
    assert not any(cmd == 0x93 for _, cmd, _ in tracks[4][1])
    hits = drums.swing_hits(E.arrange(p)[0]["drums"], drums.swing_for(p))
    expected = sorted((int(t*120), E.S.GM_DRUM_NOTE.get(v, 38), vel) for t, v, vel in hits)
    assert sorted((t, *msg) for t, cmd, msg in tracks[-1][1] if cmd == 0x99) == expected
    legacy = dict(p, design=dict(p["design"], version=1))
    E.write_midi(legacy, path)
    assert list(midi_tracks(path))[4][0] == 0
