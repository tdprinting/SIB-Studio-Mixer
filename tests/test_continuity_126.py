"""The new section phrasing uses a single score for playback, edit and export."""
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import continuity, engine as E, flow, mixing


def song(key="late", seed=313229717):
    preset = next(p for p in E.BEAT_PRESETS if p.get("flow") == key)
    args = {k: preset[k] for k in ("idea", "flow", "style", "bpm", "chord_rhythm")}
    return E.make_plan(**args, seed=seed, root=3, scale="minor", length="auto_song",
                       sounds={"chords": "live:strings" if key == "late" else "live:stage73"},
                       custom_sections=[["Hook", 4, 1., E.PARTS], ["Verse", 8, .73, E.PARTS],
                                        ["Hook", 4, 1., E.PARTS]])


@pytest.mark.parametrize("key", flow.MODES)
def test_handover_changes_the_hands_preserving_lyrics_tune_and_feet(key, tmp_path):
    p = song(key)
    assert continuity.active(p)
    old = continuity.change(p, False)
    assert "continuity" not in old["design"] and continuity.active(p)
    assert continuity.change(old, True) == p
    a, _ = E.arrange(old)
    b, bars = E.arrange(p)
    assert a["bass"] == b["bass"]
    if not continuity.connected_voice(p):
        assert a["counter"] == b["counter"]
    for voice in ("kick", "snare", "clap", "rim"):
        if key == "push" and voice == "snare":
            continue
        assert [n for n in a["drums"] if n[1] == voice] == [n for n in b["drums"] if n[1] == voice]
    hats = [t for t, v, _ in b["drums"] if v in ("hat", "openhat") and 64 <= t < 128]
    assert any(round(t) % 4 for t in hats)
    assert all(t-s > .27 for s, t in pairwise(hats))
    for part in ("chords", "melody"):
        assert all(0 <= t and 0 < d and t+d <= bars*16+.001 for t,d,*_ in b[part])
        assert all(t % 16+d <= 16.001 for t,d,*_ in b[part])
    assert E.reusable_units(old, p, a, b, [], {"drums": 1}) == {}
    f = tmp_path / "song.sibbeat.json"
    E.save_plan_json(p, f)
    assert E.arrange(E.load_plan_json(f))[0] == b


def test_string_writing_keeps_the_harmony_out_of_the_sub_register():
    p = song()
    ev, _ = E.arrange(p)
    orig, _ = E.arrange(continuity.change(p, False))
    assert len(ev["chords"]) < len(orig["chords"])
    for i in range(16):
        notes = [n for n in ev["chords"] if int(n[0]//16) == i]
        assert len(notes) <= 3
        assert all(55 <= m <= 73 and d >= 2.5 for _,d,m,_ in notes)
        if i < 4:
            pcs = {m % 12 for t,d,m,v in p["chords"] if t//16 == i}
            assert all(m % 12 in pcs for _,_,m,_ in notes)


def test_user_parts_and_silent_sections_are_preserved():
    p = dict(song(), edited_parts=["drums", "chords", "melody", "counter"])
    assert E.arrange(p) == E.arrange(continuity.change(p, False))
    p = dict(song(), custom_sections=[["Hook", 4, 1., E.PARTS], ["Verse", 4, .7, []]])
    assert all(t < 64 for notes in E.arrange(p)[0].values() for t,*_ in notes)
    for value in ("less", "off"):
        q = E.set_rhythm(song(), "fills", value)
        assert E.arrange(q)[0]["drums"] == E.arrange(continuity.change(q, False))[0]["drums"]


def test_editing_only_hook_drums_keeps_the_played_verse():
    p = dict(song(), custom_sections=[["Verse", 8, .73, E.PARTS], ["Hook", 8, 1., E.PARTS]])
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[5]["perc"][1].update(on=True, vel=93, div=2)
    q = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    a, b = E.arrange(p)[0], E.arrange(q)[0]
    assert a["drums"] != b["drums"]
    assert [n for n in a["drums"] if n[0] < 128] == [n for n in b["drums"] if n[0] < 128]
    assert a["bass"] == b["bass"]


def test_driving_verse_retains_a_backbeat_and_the_fast_singer_gets_a_long_line():
    p = song("push", 62884606)
    old = continuity.change(p, False)
    ev = E.arrange(p)[0]
    assert continuity.connected_voice(p)
    assert any(120 <= t < 121 and name == "snare" for t,name,v in ev["drums"])
    assert not any(120 <= t < 128 and name == "kick" for t,name,v in ev["drums"])
    assert any(t < 16 and t+d == 16 for t,d,m,v in ev["counter"])
    assert E.arrange(old)[0]["counter"] != ev["counter"]
    manual = dict(p, edited_parts=["counter"])
    assert not continuity.connected_voice(manual)
    assert E.arrange(manual)[0]["counter"] == E.arrange(dict(old,edited_parts=["counter"]))[0]["counter"]


def test_cut_and_pickup_keep_space_for_the_new_downbeat():
    p = song("float")
    p["transitions"]["hook_drop_beats"] = 1
    ev, _ = E.arrange(p)
    for part in ("chords", "melody", "counter"):
        assert all(t+d <= 188.001 for t,d,*_ in ev[part] if t < 192)
    assert all(t < 188 or t >= 192 for t, *_ in ev["drums"])
    assert any(64 <= t < 96 for t,*_ in ev["melody"])


def test_legacy_reference_and_classic_paths_are_untouched():
    p = song()
    for other in (dict(p, reference={"bpm": 112}), dict(p, sketch={"follow": True}),
                  dict(p, rap=dict(p["rap"], flow="classic")), dict(p, direction="switch")):
        assert not continuity.active(other)
        with pytest.raises(ValueError):
            continuity.change(other, True)


def test_filter_edges_are_dry_but_sweep_body_is_wet():
    dry = np.ones((24000, 2), dtype="float32")
    wet = np.zeros_like(dry)
    mixing._join_sweep(dry, wet, 44100)
    np.testing.assert_allclose(wet[[0, -1]], dry[[0, -1]])
    assert wet[4000:-4000].max() == 0
    assert np.max(abs(np.diff(wet[:, 0]))) < .001
