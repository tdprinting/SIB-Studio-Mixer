"""The sequencer compares a played hook to the same performance after an edit."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import drums, engine as E, expression, producer


def song(style, seed):
    p = E.make_plan(style=style, seed=seed, bpm=93 if style == "boombap" else 143,
                    length="auto_song", flow="auto", humanize=.5, swing=.35,
                    beat_vocals=style == "melodic_trap")
    return expression.change(p, emotion="defiant", arc="build")


def commit(p, grid):
    return E.apply_drum_grid_bars(p, grid, hooks_only=True)


@pytest.mark.parametrize("style,seed", [("drill", 381), ("boombap", 780919868),
                                        ("melodic_trap", 590863167)])
def test_only_the_edited_stroke_changes_and_saved_hook_keeps_its_dynamics(style, seed, tmp_path):
    plan = song(style, seed)
    before = E.pattern_for_editing(plan)
    original = before["drum_grid_bars"]
    grid = deepcopy(original)
    step = next(i for i, hit in enumerate(grid[0]["hat"]) if hit["on"] and hit["div"] == 1)
    grid[0]["hat"][step]["vel"] = 50 if grid[0]["hat"][step]["vel"] > 70 else 95
    first = commit(plan, grid)
    assert first["rhythm"]["hook_edits"][0] == {"hat": {str(step): grid[0]["hat"][step]["vel"]}}
    assert not any(first["rhythm"]["hook_edits"][1:])
    assert E.pattern_for_editing(first)["drum_grid_bars"] == grid

    grid[1]["kick"][0]["on"] = not grid[1]["kick"][0]["on"]
    edited = commit(first, grid)
    rows = edited["rhythm"]["hook_edits"]
    assert rows[0] == first["rhythm"]["hook_edits"][0]
    assert set(rows[1]) == {"kick"} and not any(rows[2:])
    file = tmp_path / "hook.sibbeat.json"
    E.save_plan_json(edited, file)
    loaded = E.load_plan_json(file)
    shown = E.pattern_for_editing(loaded)
    same = commit(loaded, shown["drum_grid_bars"])
    assert same["rhythm"] == loaded["rhythm"]
    assert E.arrange(same) == E.arrange(edited)
    # Pad auditions use the original kit plus the pending grid.
    prefix = shown["_drum_prefix"]
    _, pending = E._hook_grid(loaded, shown["drum_grid_bars"], shown["drum_events"], prefix)
    assert E.serializable_plan({"hits": pending})["hits"] == loaded["rhythm"]["hook_edits"]
    assert prefix[1].play(pending) == E.arrange(loaded)[0]["drums"]
    restored = commit(loaded, original)
    assert restored["rhythm"] == plan["rhythm"]
    assert E.arrange(restored) == E.arrange(plan)


def test_earlier_hook_preserves_its_written_row_when_reopened():
    p = song("drill", 381)
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[0]["kick"][0]["on"] = False
    old = commit(p, grid)
    old["rhythm"].pop("hook_touch")
    score = E.arrange(old)[0]
    # Older hook edits kept the whole edited row at the drummer's written
    # strength. The rest of the kit still uses the song's dynamic arc.
    plain = E.arrange(expression.change(old, emotion="plain", arc="steady"))[0]
    source = E.pattern_for_editing(old)
    start = source["_drum_prefix"][0]

    def row(s):
        return [h for h in s["drums"] if drums._slot(h[0], h[1])[:2] == (start//16, "kick")]

    assert row(score) and row(score) == row(plain)
    assert score["drums"] != plain["drums"]
    same = commit(old, source["drum_grid_bars"])
    assert same["rhythm"] == old["rhythm"]
    assert E.arrange(same)[0] == score


def test_kick_volume_keeps_other_strokes_and_bass_performance_intact():
    plan = song("drill", 381)
    source = E.pattern_for_editing(plan)
    grid = source["drum_grid_bars"]
    grid[0]["kick"][0]["vel"] = 81
    original = E.arrange(plan)[0]
    edited = E.arrange(commit(plan, grid))[0]
    assert original["bass"] and original["bass"] == edited["bass"]
    assert [h[:2] for h in original["drums"]] == [h[:2] for h in edited["drums"]]
    changes = [b for a, b in zip(original["drums"], edited["drums"]) if a != b]
    assert changes and all(voice == "kick" and velocity == 81 for _, voice, velocity in changes)


@pytest.mark.parametrize("voice", ["hat", "kick"])
def test_hand_accents_do_not_move_a_live_guitar_reply(voice):
    plan = producer.shortlist(
        idea="west coast rap. Loose bouncy syncopation, tight funky electric guitar, thick bass, "
             "a little keys and snappy drums.",
        style="westcoast", length="auto_song", bpm=97, root=7, scale="minor",
        beat_vocals=False, environment="off", seed=4916)[0]
    plan = expression.change(plan, emotion="defiant", arc="build")
    grid = E.pattern_for_editing(plan)["drum_grid_bars"]
    cell = next(c for c in grid[0][voice] if c["on"] and c["div"] == 1)
    cell["vel"] = 81 if cell["vel"] != 81 else 82
    before = E.arrange(plan)[0]
    changed = commit(plan, grid)
    after = E.arrange(changed)[0]
    assert before["drums"] != after["drums"]
    for part in ("melody", "chords", "counter", "bass"):
        assert before[part] == after[part]


def test_pushed_downbeats_belong_to_the_new_bar_in_pad_and_playback():
    hits = [(15.88, "kick", 85), (15.975, "hat", 70), (16.25, "rim", 77), (31.98, "hat", 68)]
    score = {"drums": hits}
    extract = E.arrangement.excerpt
    kit = E.arrangement.HookKit(hits, [], (), None)
    first = extract(score, [(0, 16)])["drums"]
    second = extract(score, [(16, 16)])["drums"]
    assert first == [hits[0]]
    assert second == kit.phrase(16, 1) == [(0., "hat", 70), (.25, "rim", 77)]
    assert extract(score, [(0, 16), (16, 16)])["drums"] == hits[:3]
    assert drums.events_to_grid_bars(second, 1)[0]["hat"][0]["vel"] == 70
    assert extract(score, [(15, 1.2)])["drums"] == [(.88, "kick", 85), (.975, "hat", 70)]
