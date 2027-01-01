"""Short, render-free checks for the new automatic rhythm section."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import (
    arrangement, backbeat, drums, engine as E, hi_hats, session_groove, workstation,
)


def _plan(seed=570618, style="trap", flow="push", swing=.04):
    draft, = workstation.compose(False, seed=seed, style=style, flow=flow,
                                 length="auto_song", beat_vocals=False,
                                 sounds={"bass": "synth:808"}, swing=swing, environment="off")
    return dict(draft, design=dict(draft["design"], session_groove=1))


def _old(p):
    return dict(p, design={k: v for k, v in p["design"].items() if k != "session_groove"})


def _feet(ev):
    return [t for t, k, _ in ev["drums"] if k == "kick"]


def _hands(ev):
    return [(t, k, v) for t, k, v in ev["drums"] if k in ("hat", "shaker", "openhat")]


def _back(ev):
    return [(t, k, v) for t, k, v in ev["drums"] if k in ("snare", "clap", "rim", "snap")]


@pytest.mark.parametrize("style,flow,seed", [
    ("trap", "push", 570618), ("trap", "late", 461061003),
    ("melodic_trap", "float", 777925641), ("melodic_trap", "swing", 570023),
])
def test_saved_take_changes_only_the_automatic_players_and_respects_the_swung_clock(style, flow, seed):
    p = _plan(seed, style, flow, .45)
    saved = deepcopy(p)
    old = _old(p)
    a, b = (E.arrange(q)[0] for q in (old, p))
    assert p == saved and session_groove.active(p) and not session_groove.active(old)
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == b
    assert E.arrange(E.deserialize_plan(E.serializable_plan(old)))[0] == a
    assert E.score_changes(a, b) <= {"drums", "bass"}
    assert _hands(a) != _hands(b) and _back(a) == _back(b)
    assert set(_feet(a)) <= set(_feet(b))
    swing = drums.swing_for(p)
    for (t, d, *_), (u, *_) in pairwise(b["bass"]):
        assert 0 < d <= drums.apply_swing(u, swing) - drums.apply_swing(t, swing) + .0001
    hands = sorted(t for t, *_ in drums.swing_hits(_hands(b), swing))
    assert all((u-t)*15/p["bpm"] >= .03 for t, u in pairwise(hands))
    locked = E.arrange(E.set_rhythm(p, "bass", "lock"))[0]
    assert b["drums"] == locked["drums"]
    assert set(_feet(b)).difference(_feet(a)) <= {t for t, *_ in locked["bass"]}
    assert E.arrange(E.apply_note_edits(p, {"bass": []}))[0]["drums"] == b["drums"]
    for q in (hi_hats.change(p, "off"), hi_hats.change(p, "sixteenths"), hi_hats.change_timing(p, "ahead")):
        before, after = (E.arrange(doc)[0] for doc in (_old(q), q))
        assert _hands(before) == _hands(after)
        assert _feet(after) == _feet(b)
    # song_pocket can move a verse kick into the space of a removed
    # ghost snare. Keep whichever feet the player actually handed us.
    silent = backbeat.change(p, "off")
    off = E.arrange(silent)[0]
    assert not _back(off) and set(_feet(E.arrange(_old(silent))[0])) <= set(_feet(off))


def test_run_up_to_three_and_answer_on_the_next_bar_leave_a_rest_for_the_turn():
    p = _plan()
    # Repeat a pushed three-step double, with one held root and one answered pickup.
    p = dict(p, rhythm=dict(p["rhythm"], seed=69, sub=True))
    kit = [(0, "kick", 114), (3, "kick", 98), (4, "hat", 58), (8, "snare", 104), (12, "hat", 64)]
    chart = [(arrangement.Bar("Hook", 0, i, 8, False, False, 1., 16, root_pc=9),
              {9, 0, 4}, {"drums", "bass"}) for i in range(8)]
    ev = {"drums": [(i*16+t, k, v) for i in range(8) if i != 4 for t,k,v in kit],
          "bass": [(i*16, 9., 33, 98, None) for i in range(8) if i != 4]}
    before = deepcopy(ev)
    session_groove.arrange(p, ev, chart)
    assert [t for t in _feet(ev) if t < 16] == [0, 3, 6]
    assert [t for t in _feet(ev) if t < 48 and t >= 32] == [32, 35, 38]
    assert not any(64 <= t < 80 for t in _feet(ev))
    assert 6 not in {t for t,*_ in ev["bass"]} and (0, 9., 33, 98, None) in ev["bass"]
    assert any(t == 38 and m == 33 for t, d, m, *_ in ev["bass"])
    assert any(k == "shaker" for _, k, _ in ev["drums"])
    for part in ev:
        assert [h for h in ev[part] if h[0] >= 112] == [h for h in before[part] if h[0] >= 112]


def test_older_edits_imports_masks_and_special_modes_bypass_the_performance():
    p = _plan()
    assert not session_groove.active(_old(p))
    for changes in ({"edited_parts": ["drums"]}, {"direction": "switch"}, {"take": "Space"},
                    {"density": "open"}, {"style": "country"}, {"custom_sections": E.serialize_sections(p)},
                    *({k: {"version": 1}} for k in ("reference", "instrument_clip", "kit_source", "songbook",
                                                    "vocal_hook", "vocal_fit", "sketch"))):
        assert not session_groove.active(dict(p, **changes))
    for item in ({"omit_hits": ["perc"]}, {"omit_parts": ["drums"]}, {"section_parts": {"Hook": ["bass"]}}):
        assert not session_groove.active(dict(p, design=dict(p["design"], **item)))
    assert not session_groove.active(E.set_rhythm(p, "fills", "off"))


def test_hook_grid_is_the_last_word_on_a_new_cell_and_the_full_grid_disables_the_player():
    p = _plan()
    grid = deepcopy(E.pattern_for_editing(p)["drum_grid_bars"])
    assert E.apply_drum_grid_bars(p, grid, hooks_only=True) == p
    for voice in ("kick", "hat", "openhat", "perc"):
        for cell in grid[0][voice]:
            cell["on"] = False
    edited = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    score = E.arrange(edited)[0]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(edited)))[0] == score
    start = hooks = 0
    for role, size, *_ in E.sections(p):
        if role == "Hook":
            hooks += 1
            assert not any(start <= t < start+16 and k in ("kick", "hat", "openhat", "shaker", "perc")
                           for t, k, _ in score["drums"])
            assert not any(start <= t < start+16 for t, *_ in score["bass"])
        start += size*16
    assert hooks
    manual = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    assert not session_groove.active(manual)
    assert E.arrange(manual) == E.arrange(_old(manual))
