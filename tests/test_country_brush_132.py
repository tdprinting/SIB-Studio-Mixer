"""A brush roll, a brushed ballad and a heavy accent use different recordings."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import engine, session, sounds


@pytest.mark.parametrize("feel,level,name,first", [
    ("train", 18, "Edge", 0), ("train", 34, "Edge", 3),
    ("train", 79, "Snare", 3), ("brushes", 46, "Edge", 3),
    ("brushes", 64, "Sweep", 0), ("brushes", 80, "Sweep", 3),
    ("brushes", 92, "Snare", 3), ("porch", 73, "Snare", 0),
    ("highway", 68, "Snare", 0), (None, 26, "Snare", 0),
])
def test_brush_performances_follow_player_and_keep_alternate_strikes(feel, level, name, first):
    counts = {}
    strikes = [session.kit_file("brushroom", "snare", level, counts, country_feel=feel,
                                brush_touch=True) for _ in range(4)]
    assert strikes == [f"room/brushroom{name}/{first+i%3}.flac" for i in range(4)]


def test_older_recordings_and_other_drum_voices_are_unchanged(monkeypatch):
    for voice in ("kick", "hat", "openhat", "rim", "perc"):
        assert session.kit_file("brushroom", voice, 60, {}, country_feel="brushes", brush_touch=True) == (
            session.kit_file("brushroom", voice, 60, {}, country_feel="brushes"))
    old = {v: session.kit_file("brushroom", "snare", v, {}, country_feel="brushes") for v in (34, 75)}
    assert all("brushroomSnare" in v for v in old.values())
    zones = {k: v for k, v in session._zones().items() if k not in ("brushroomEdge", "brushroomSweep")}
    monkeypatch.setattr(session, "_zones", lambda: zones)
    assert session.kit_installed("brushroom")
    for v, expected in old.items():
        assert session.kit_file("brushroom", "snare", v, {}, country_feel="brushes",
                                brush_touch=True) == expected


def test_automatic_brush_player_follows_saved_plan_and_grid_edits():
    p = engine.make_plan("country ballad, brush room kit", style="country", country_feel="brushes",
                         length="loop8", density="balanced", focused=True, seed=613)
    assert p["sounds"]["drums"] == "kit:brushroom"
    assert engine._drum_options(p)["brush_touch"]
    old = deepcopy(p)
    del old["design"]["country_performance"]
    assert not engine._drum_options(old)["brush_touch"]
    edited = engine.deserialize_plan(engine.serializable_plan(p))
    edited["edited_parts"] = ["drums"]
    assert engine._drum_options(edited)["brush_touch"]
    assert engine._drum_options(edited)["country_feel"] == "brushes"


@pytest.mark.parametrize("sr", (24000, 44100))
def test_scrolling_forward_and_auditioning_a_pad_keep_the_drummers_hands(sr):
    pattern = [(bar*16+t, "snare", v) for bar in range(3)
               for t, v in ((0, 35), (5, 72), (7, 27), (10, 78))]
    def play(**options):
        return sounds.render_drums("brushroom", pattern, .125, 6, sr, country_feel="brushes",
                                   brush_touch=True, **options)["snare"]
    full = play()
    second = play(window=(16, 32))
    np.testing.assert_array_equal(second[:2*sr], full[2*sr:4*sr])
    pad = play(pad=(1, "snare", 5))
    first = round(2.625*sr)
    np.testing.assert_array_equal(pad[:sr//4], full[first:first+sr//4])
    assert np.max(abs(pad)) > .01
