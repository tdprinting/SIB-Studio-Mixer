"""Written, deterministic handoffs for new automatic Director keys only."""
from __future__ import annotations

from copy import deepcopy

import pytest

from sib_studio.core.beatgen import (
    arrangement, director_band, director_score, drums, engine, player_turn, session, workstation,
)


def example():
    band = dict(performance=1, kind="roll", touch=1, register=56, turn=1,
                cells=[[0, 2, 4, 8, 10, 12], [0, 2, 4, 6, 10, 14]])
    leader = [(0, 5.1, 71, 81), (6, 3.1, 67, 74), (10, 4.2, 71, 84),
              (20, 6.5, 76, 79), (32, 5.1, 71, 80), (38, 3.7, 67, 72),
              (58, 3.5, 76, 72)]
    plan = dict(seed=18, style="boombap", swing=.2, bpm=92, length="auto_song", density="balanced",
                melody=leader, counter=[(56, 4.5, 71, 66)], loop_bars=4,
                director=dict(version=1, band=band, mode="pulse", theme=["push", "rise", 4]),
                design=dict(song_pocket=1, manual_answer=1, open_hook=1, session_touch=1),
                sounds=dict(melody="live:clean", chords="live:grand", counter="live:clean"))
    out = dict(melody=list(leader), bass=[(16*j, 9, 28, 108, None) for j in range(4)],
               counter=[], chords=[(16*j, 8., 59, 74) for j in range(4)], drums=[])
    chart = []
    for i in range(4):
        guide = (6,) if i == 3 else ()
        bar = arrangement.Bar("Hook", 0, i, 4, False, False, .9, 16, guide, 4, True, i)
        chart.append((bar, {4, 7, 11, *guide}, set(out)))
    rows = [[2, 2, 2, 2, 2, 16] for _ in chart]
    return plan, out, chart, rows


def test_hands_make_space_for_picking_and_restore_a_requested_reply():
    plan, out, chart, rows = example()
    before = deepcopy(plan)
    director_score.players(plan, out, chart, rows)
    assert before == plan
    assert [(t, p) for t, _, p, _ in out["melody"]] == [(t, p) for t, _, p, _ in plan["melody"]]
    assert out["melody"][0][1] > plan["melody"][0][1]
    assert len(out["counter"]) == 1
    t, d, p, _ = out["counter"][0]
    assert p == plan["counter"][0][2] and 48 <= t < t+d < 58
    voices = director_band._by_bar(out["chords"], 4)
    assert voices[2][0][0] == 34  # give beat one to the bass and pick
    assert max(n[2] for n in voices[0])-min(n[2] for n in voices[0]) >= 9
    assert any(n[2] % 12 == 6 for n in voices[-1])
    for i, line in enumerate(voices):
        for t, d, m, v in line:
            assert m%12 in chart[i][1] and 0 < v < 128 and 0 < d <= 16-t%16
            assert not any(abs(m-p) in (0, 1, 13) and min(t+d, u+g) > max(t, u)
                           for u, g, p, _ in out["counter"]+out["melody"])
        assert all(x[2] != y[2] for x, y in zip(line, line[1:]))


def test_missing_marker_and_manual_chords_do_not_enter_the_new_player(monkeypatch):
    def forbidden(*args):
        pytest.fail("New handoff applied outside a new automatic part")

    monkeypatch.setattr(player_turn, "play", forbidden)
    plan, out, chart, rows = example()
    del plan["director"]["band"]["performance"]
    director_band.play(plan, out, chart, rows)
    assert out["counter"] == []
    assert out["melody"] == plan["melody"]
    for key, value in (("edited_parts", ["chords"]), ("custom_sections", [1]), ("vocal_hook", {"id": 1})):
        plan, out, chart, rows = example()
        original = deepcopy(out)
        plan[key] = value
        director_band.play(plan, out, chart, rows)
        assert out == original
    plan, out, chart, rows = example()
    plan["design"]["manual_comp"] = 1
    director_band.play(plan, out, chart, rows)


def test_edits_rerolls_and_muted_replies_win():
    for changed in ("melody", "counter", "reply_seed", "muted"):
        plan, out, chart, rows = example()
        if changed == "reply_seed":
            plan["design"]["reply_seed"] = 23
        elif changed == "muted":
            rows[-1][4] = 0
        else:
            plan["edited_parts"] = [changed]
        director_score.players(plan, out, chart, rows)
        assert out["counter"] == []
        if changed == "melody":
            assert out["melody"] == plan["melody"]


def test_gate_obeys_the_swing_clock_cut_and_late_octave_bass():
    plan, out, chart, rows = example()
    plan["design"]["swing_division"] = 8
    plan["swing"] = .32
    rows[1][-1] = 7
    out["bass"].append((11, 3, 52, 90, None))
    director_score.players(plan, out, chart, rows)
    assert out["chords"][0][2] < 58 and out["chords"][0][1] < 11
    for t, d, _, _ in out["chords"]:
        end = 16*(t//16)+rows[t//16][-1]
        assert 0 < d and drums.apply_swing(t, drums.swing_for(plan))+d < end


def test_picked_note_leaves_room_for_the_actual_reply_and_short_themes_keep_their_gates():
    plan, out, chart, rows = example()
    out["counter"] = [(27., 4., 71, 77)]
    director_score.players(plan, out, chart, rows)
    at = drums.apply_swing(27, drums.swing_for(plan))
    assert 6.5 <= out["melody"][3][1] <= at-20-.349
    before = [(t, min(d, 3.2), p, v) for t, d, p, v in plan["melody"]]
    plan["melody"] = list(before)
    out["melody"] = list(before)
    director_score.players(plan, out, chart, rows)
    assert out["melody"] == before


@pytest.mark.parametrize("kind", list(director_band._FIGURES))
def test_rhythmic_cells_and_guide_preservation_across_roles(kind):
    for role in ("Intro", "Hook", "Verse", "Bridge"):
        bar = arrangement.Bar(role, 0, 1, 4, False, False, .9, 16, (10,), 0, True, 1)
        band = dict(register=58, touch=1, kind=kind, turn=-1, cells=director_band._FIGURES[kind])
        notes, _ = player_turn._line(band, bar, {0, 3, 7, 10}, [(0, 6, 36)], [(2, 6, 67)],
                                     [], None, 12, True, .23)
        assert any(m%12 == 10 for t, d, m, v in notes)
        assert all(0 < d and drums.apply_swing(t, .23)+d < 28 for t, d, m, v in notes)
        assert all(a[0] <= b[0] for a, b in zip(notes, notes[1:]))


@pytest.mark.skipif(not session.installed(), reason="Session bank required")
def test_new_automatic_song_is_stable_through_a_plan_round_trip():
    p, = workstation.compose(False, style="boombap", seed=878260, bpm=91, length="auto_song",
                             root=4, scale="minor", director="pulse",
                             idea="A full beat with a four note rising hook, picked clean guitar lead, "
                                  "grand piano chords and a deep bass")
    assert p["director"]["band"]["performance"] == 1
    saved = engine.serializable_plan(p)
    first = engine.arrange(p)
    assert saved == engine.serializable_plan(p)
    assert first == engine.arrange(engine.deserialize_plan(saved))
