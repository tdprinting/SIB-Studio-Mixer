"""Instrumental breaks retain the hook, rhythm, performance marks and solo take."""
from copy import deepcopy
from itertools import pairwise
from unittest.mock import patch

import pytest

from sib_studio.core.beatgen import drums, engine as E, guitar, performance, songcraft


ROAD = "country rock instrumental with an electric guitar solo and steel-string guitar"
STEEL = "a country song with banjo and a pedal steel solo"
HAZE = "full hazy melodic trap instrumental with clean guitar and deep 808"


def first(idea, seed=2378, **overrides):
    return E.make_plan(idea, seed=seed, **dict(dict(length="auto_song", flow="auto"), **overrides))


def solo(track):
    return [n for n in track if n[0]//16 in track.solos]


@pytest.mark.parametrize("idea,part", [(ROAD, "melody"), (STEEL, "counter"), (HAZE, "melody")])
def test_new_break_returns_to_its_pickup_then_changes_course(idea, part):
    patterns, contours = set(), set()
    for seed in range(2358, 2382):
        p = first(idea, seed, swing=.44, humanize=.88)
        assert E.solo_part(p) == part
        score, _ = E.arrange(p)
        line = score[part]
        notes = solo(line)
        assert len(line.solos) in (4, 8)
        assert min(line.solos)*240./p["bpm"] == pytest.approx(E.solo_passage(p)[2])
        clock = [tuple(t%16 for t,d,m,v in notes if t//16 == i) for i in sorted(line.solos)]
        assert all(clock) and clock[0][:2] == clock[2][:2]
        assert clock[1] != clock[3]
        assert len(clock) == 4 or clock[:4] != clock[4:]
        assert all(55 <= m <= 79 and 0 < d <= 16-t%16 for t,d,m,v in notes)
        assert all(abs(a[2]-b[2]) <= 7 for a,b in pairwise(notes))
        assert all(drums.apply_swing(a[0], drums.swing_for(p))+a[1] < b[0] for a,b in pairwise(notes))
        played, sw, _ = performance.perform(p, part, line)
        assert all(drums.apply_swing(t, sw)+d <= drums.apply_swing(u, sw)+.001
                   for (t,d,*_), (u,*_) in pairwise(played))
        patterns.add(tuple(clock[:4]))
        contours.add(tuple(m-notes[0][2] for t,d,m,v in notes))
    assert len(patterns) >= 18 and len(contours) >= 20


@pytest.mark.parametrize("idea", (ROAD, STEEL, HAZE))
def test_replacing_only_the_break_survives_recall_and_restores_exactly(idea, tmp_path):
    p = first(idea)
    original = deepcopy(p)
    part = E.solo_part(p)
    before = E.arrange(p)[0]
    with patch("random.randrange", return_value=22455):
        q = E.vary_solo(p)
        again = E.vary_solo(q)
        drummer = E.reroll(q, "drums")
        bass = E.reroll(q, "bass")
    assert p == original and q["design"]["solo_seed"] == 22455
    assert {k for k in p if p[k] != q[k]} == {"design"}
    now = E.arrange(q)[0]
    assert now[part].solos == before[part].solos
    def material(track):
        return [n[:3] for n in solo(track)]
    assert material(now[part]) != material(before[part])
    assert material(now[part]) != material(E.arrange(again)[0][part])
    assert [n for n in now[part] if n[0]//16 not in now[part].solos] == [
        n for n in before[part] if n[0]//16 not in before[part].solos]
    assert now["bass"] == before["bass"] and now["drums"] == before["drums"]
    assert E.song_chords(q) == E.song_chords(p)
    for plan in (drummer, bass, songcraft.change(q, "hook_dynamics", False)):
        assert solo(E.arrange(plan)[0][part]) == solo(now[part])
    saved = tmp_path/"solo.sibbeat.json"
    E.save_plan_json(q, saved)
    reopened = E.load_plan_json(saved)
    assert not E.score_changes(now, E.arrange(reopened)[0])
    restored = E.vary_solo(reopened, restore=True)
    assert not E.score_changes(before, E.arrange(restored)[0])
    assert "solo_seed" not in restored["design"]
    files = []
    for i, plan in enumerate((p, q, reopened, restored)):
        path = tmp_path/f"take{i}.mid"
        E.write_midi(plan, path)
        files.append(path.read_bytes())
    assert files[0] == files[3] != files[2] == files[1]


def test_solo_follows_an_explicit_section_mask_and_late_hook():
    p = first(ROAD, custom_sections=[["Hook", 4, 1., E.PARTS], ["Verse", 4, .7, E.PARTS],
                                     ["Hook", 8, 1., E.PARTS]])
    assert E.solo_passage(p) == ("melody", 2, 12*240./p["bpm"])
    assert E.arrange(p)[0]["melody"].solos == set(range(12, 16))
    for form, expected in (("loop", 0), ("loop8", 4)):
        q = first(STEEL, length=form)
        assert E.solo_passage(q) == ("counter", int(expected > 0), expected*240./q["bpm"])
    masked = dict(p, custom_sections=[["Bridge", 4, .75, ["bass", "chords", "drums"]]])
    assert E.solo_part(masked) is None
    assert not E.arrange(masked)[0]["melody"].solos


def test_legacy_takes_recordings_and_written_guitar_own_their_breaks():
    p = first(ROAD)
    old = deepcopy(p)
    del old["design"]["solo_phrasing"]
    for q in (old, dict(p, density="original"), first(ROAD, density="original"),
              dict(p, sketch={"follow": 1}), dict(p, reference={"bpm": 120}),
              dict(p, instrument_clip={"enabled": True}), guitar.change(p, "solo", "off"),
              dict(p, sounds=dict(p["sounds"], drums="kit:ref")),
              E.apply_note_edits(p, {"melody": [(0, 9., 61, 72)], "counter": []})):
        assert not E.solo_part(q)
        with pytest.raises(ValueError):
            E.vary_solo(q)
    legacy = E.arrange(old)[0]["melody"]
    assert solo(legacy) == solo(E.arrange(dict(p, density="original"))[0]["melody"])
    assert solo(legacy) != solo(E.arrange(p)[0]["melody"])
