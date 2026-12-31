"""Read exported events back from disk, including pitch wheels and release order."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import (
    arrangement, drums, engine as E, guitar, performance, refrain, songcraft, studio_depth,
)
from test_groove_120 import midi_tracks


def events(plan, tmp_path):
    path = tmp_path / "take.mid"
    E.write_midi(plan, path)
    return [msg for _, track in midi_tracks(path) for msg in track]


def wheel(track, channel):
    return [(t, data[0]+128*data[1]) for t, cmd, data in track if cmd == 0xE0 + channel]


def test_swung_key_and_slide_release_before_the_next_attack(tmp_path):
    p = E.make_plan("dark trap with keys and 808", seed=13143, bpm=149, swing=.45,
                    beat_vocals=False, length="loop")
    p = E.apply_note_edits(p, {
        "melody": [(1, 1, 67, 96), (2, 2, 67, 107)],
        "chords": [(1, 1, 60, 98), (2, 1.5, 60, 88), (2, 1, 63, 82)],
        "bass": [(1, 1, 36, 96, 39), (2, 2, 38, 99, None)],
    })
    before = deepcopy(p)
    track = events(p, tmp_path)
    assert p == before
    assert [(t, *data) for t, cmd, data in track if cmd == 0x92] == [(174, 67, 96), (240, 67, 107)]
    assert [(t, data[0]) for t, cmd, data in track if cmd == 0x82] == [(239, 67), (475, 67)]
    # Two keys in a chord still ring independently.
    assert [(t, data[0]) for t, cmd, data in track if cmd == 0x81] == [(239, 60), (355, 63), (415, 60)]
    assert [(t, data[0]) for t, cmd, data in track if cmd == 0x80] == [(239, 36), (475, 38)]
    bends = wheel(track, 0)
    assert any(174 < t < 239 and bend > 8192 for t, bend in bends)
    assert all(bend == 8192 for t, bend in bends if t >= 239)
    # Same glide, with no early choke. The bend before the cutoff must match.
    alone = E.apply_note_edits(p, {"bass": p["bass"][:1]})
    full = wheel(events(alone, tmp_path), 0)
    assert [n for n in full if n[0] < 239] == [n for n in bends if n[0] < 239]
    assert max(bend for _, bend in full) > max(bend for _, bend in bends)
    # A saved performance reopens with the same notes, swing and wheel.
    E.save_plan_json(p, tmp_path / "take.json")
    assert events(E.load_plan_json(tmp_path / "take.json"), tmp_path) == track


@pytest.mark.parametrize("idea", ["country shuffle", "dark trap"])
def test_manual_roll_and_held_notes_close_at_the_arranged_stop(idea, tmp_path):
    p = E.make_plan(idea, seed=9113, bpm=111, swing=.45, beat_vocals=False,
                    length="auto_song", transitions={"hook_drop_beats": 1.5},
                    custom_sections=[["Verse", 4, .83, E.PARTS], ["Hook", 8, 1., E.PARTS]])
    grid = drums.events_to_grid_bars([], p["loop_bars"])
    for bar in grid:
        bar["kick"][0]["on"] = bar["kick"][9]["on"] = True
        bar["hat"][9].update(on=True, div=4)
    p = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    p = E.apply_note_edits(p, {"melody": [(57, 1, 67, 111)], "chords": [(57, 1, 55, 90)]})
    assert studio_depth.active(p)
    assert list(studio_depth.hook_rests(p, E.sections(p))) == [(58, 64, False)]
    track = events(p, tmp_path)
    hits = drums.swing_hits(E.arrange(p)[0]["drums"], drums.swing_for(p))
    assert sorted((t, *data) for t, cmd, data in track if cmd == 0x99) == sorted(
        (int(t*120), E.S.GM_DRUM_NOTE[v], velocity) for t, v, velocity in hits)
    for off, key in [(0x89, 42), (0x82, 67), (0x81, 55)]:
        assert (58*120, off, bytes([key, 0])) in track
    assert not any(58*120 < t < 64*120 for t, _, _ in track)
    assert (64*120, 0x99, bytes([36, 112])) in track


def test_muted_reply_keeps_the_other_singers_and_the_instrumental_score(tmp_path):
    preset = next(p for p in E.BEAT_PRESETS if p["name"].endswith("Thin walls"))
    p = E.make_plan(preset["idea"], style=preset["style"], mood=preset["mood"],
                    root=6, scale="minor", seed=391, bpm=146, progression=[0, 5, 2, 6], length="loop8")
    if songcraft.active(p, "trade_leads"):
        p = songcraft.change(p, "trade_leads", False)
    p = refrain.toggle(p, "reply", False)
    p = dict(p, mixer={"muted": ["bass"], "solo": []})
    track = events(p, tmp_path)
    score = E.arrange(p)[0]
    notes, swing, _ = performance.perform(p, "counter", score["counter"])
    assert any(refrain.layer(n[4]) == "reply" for n in notes)
    audible = sorted((int(120*drums.apply_swing(t, swing)), m, v) for t, _, m, v, actor in notes
                     if refrain.layer(actor) != "reply")
    assert audible and sorted((t, *data) for t, cmd, data in track if cmd == 0x93) == audible
    assert any(cmd == 0x90 for _, cmd, _ in track)


def test_first_verse_rest_only_damps_the_players_asked_to_stop(tmp_path):
    p = E.make_plan("dark trap, no melody or drums in the first verse", seed=13143, bpm=149,
                    length="auto_song", swing=.45, beat_vocals=False, transitions={"hook_drop_beats": 0.})
    grid = drums.events_to_grid_bars([], p["loop_bars"])
    for bar in grid:
        bar["hat"][15].update(on=True, vel=61, div=4)
    p = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    keys = [(16*i+15, 1, 67, 91) for i in range(p["loop_bars"])]
    p = E.apply_note_edits(p, {"melody": keys, "chords": keys})
    start, end, _ = next(arrangement.section_rests(p, E.sections(p), "melody"))
    assert not list(studio_depth.hook_rests(p, E.sections(p)))
    track = events(p, tmp_path)
    assert (start*120, 0x82, bytes([67, 0])) in track
    assert (start*120, 0x89, bytes([42, 0])) in track
    assert not any(start*120 <= t < end*120 and cmd in (0x92, 0x99) for t, cmd, _ in track)
    assert (start*120+49, 0x81, bytes([67, 0])) in track


def test_hook_ghost_roll_keeps_the_anticipated_verse_attack(tmp_path):
    p = E.make_plan("sad instrumental with layered snare and clap, bass and hard drums", seed=13142,
                    style="drill", bpm=145, length="auto_song", swing=.45, humanize=1., flow="auto",
                    beat_vocals=False, transitions={"hook_drop_beats": 1.5})
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[0]["snare"][8]["vel"] = 61
    grid[0]["hat"][9].update(on=True, vel=42, div=4)
    q = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    track = events(q, tmp_path)
    hits = drums.swing_hits(E.arrange(q)[0]["drums"], drums.swing_for(q))
    assert sorted((t, *data) for t, cmd, data in track if cmd == 0x99) == sorted(
        (int(t*120), E.S.GM_DRUM_NOTE[v], velocity) for t, v, velocity in hits)
    assert (23037, 0x99, bytes([42, 70])) in track
    assert (23040, 0x99, bytes([36, 113])) in track
    assert events(E.deserialize_plan(E.serializable_plan(q)), tmp_path) == track


def test_sampled_guitar_uses_the_same_fret_and_bend_curves_in_midi(tmp_path):
    p = E.make_plan("country in G major, electric guitar solo with bends over acoustic guitar strumming and piano",
                    seed=74, bpm=104, progression=[0, 4, 5, 3], length="auto_song", humanize=.43)
    notes, swing, _ = performance.perform(p, "melody", E.arrange(p)[0]["melody"])
    track = events(p, tmp_path)
    assert [(t, *data) for t, cmd, data in track if cmd == 0x92] == [
        (int(120*drums.apply_swing(s, swing)), m, v) for s, _, m, v, _ in notes]
    bends = wheel(track, 2)
    for mode in ("bend", "slide"):
        start, duration, _, _, touch = next(n for n in notes if n[4].mode == mode)
        attack = int(120*drums.apply_swing(start, swing))
        release = attack+int(120*duration)-5
        curve = [(t, value) for t, value in bends if attack <= t < release]
        assert len(curve) > 1 and curve[0][0] == attack
        for tick, value in curve:
            seconds = (tick-attack)*15/(120*p["bpm"])
            assert (value-8192)*12/8191 == pytest.approx(guitar.pitch(touch, seconds), abs=.001)
        assert (release, 8192) in bends
