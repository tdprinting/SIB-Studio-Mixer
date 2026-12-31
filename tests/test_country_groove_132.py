"""Country turnarounds, automatic bass cues and edits to just one player."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import arrangement, compare, country, engine as E, song_pocket


def _song(idea, seed, bpm):
    plan = E.make_plan(idea, style="country", length="auto_song", bpm=bpm, seed=seed,
                       focused=True, flow="auto", beat_vocals=False, environment="off")
    assert plan["design"]["country_performance"] == 1
    return plan


@pytest.fixture(scope="module")
def road():
    plan = _song("Full country song, electric guitar solo with bends over acoustic guitar "
                 "strumming and piano", 798570597, 104)
    assert country.enabled(plan) == "highway" and country.turns(plan)
    return plan


def _legacy(plan):
    design = dict(plan["design"])
    del design["country_performance"]
    return dict(plan, design=design)


def test_new_country_fill_leaves_the_walk_and_next_attack_in_place(road):
    original = _legacy(road)
    before, bars = E.arrange(original)
    after, count = E.arrange(road)
    assert bars == count
    assert [t for t, k, v in after["drums"] if k == "kick"] == [
        t for t, k, v in before["drums"] if k == "kick"]
    assert [(t, m) for t, d, m, v, g in after["bass"]] == [
        (t, m) for t, d, m, v, g in before["bass"]]
    assert len(after["drums"]) < len(before["drums"])
    assert any(n != old for n, old in zip(after["bass"], before["bass"]))
    for n, old in zip(after["bass"], before["bass"]):
        if n != old:
            assert n[0] % 16 in (12, 14) and n[1] <= old[1] and n[3] <= old[3]
    assert [h for h in after["drums"] if h[0] % 16 < 12] == [
        h for h in before["drums"] if h[0] % 16 < 12]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(original)))[0] == before


def test_only_an_uncut_automatic_walk_makes_room_for_the_bass(road):
    bar = arrangement.Bar("Verse", 0, 7, 8, False, True, .96, 16)
    hits = [(0, "kick", 95), (4, "snare", 84), (8, "kick", 84), (12, "kick", 62),
            (12.017, "snare", 85), (13, "snare", 46), (14, "htom", 70),
            (14, "kick", 75), (15, "ltom", 79)]
    notes = [(0, 7.28, 33, 94, None), (8, 3.64, 40, 80, None),
             (12, 1.82, 38, 72, None), (14, 1.82, 37, 76, None)]

    def play(p, cut=16, low=notes, kit=hits):
        return country.walk_fill(p, bar, kit, low, cut)

    kit, low = play(road)
    assert kit[:3] == hits[:3] and kit[4:6] == hits[4:6]
    assert kit[3][2] < hits[3][2] and kit[7][2] < hits[7][2]
    assert kit[6][1] == "htom" and kit[6][2] < hits[6][2]
    assert all(t < 15 for t, _, _ in kit)
    assert low[:2] == notes[:2] and low[-1][1] < 1.5
    bounced = [(*n[:1], 1.28, *n[2:]) for n in notes]
    assert play(road, low=bounced)[1] == bounced
    brush = dict(road, playing=dict(road["playing"], country="brushes"))
    brush_hits = hits[:5] + [hits[7], (15, "snare", 65)]
    tip = play(brush, kit=brush_hits)[0][-1]
    assert tip[:2] == (15, "snare") and 0 < tip[2] < 65
    assert play(road, cut=14) == (hits, notes)
    assert play(road, low=notes[:-1]) == (hits, notes[:-1])
    assert play(road, kit=hits[:5]) == (hits[:5], notes)
    for mode in ("train", "shuffle", "trap"):
        assert play(dict(road, playing=dict(road["playing"], country=mode))) == (hits, notes)
    for fills in ("off", "less", "more"):
        assert play(E.set_rhythm(road, "fills", fills)) == (hits, notes)
    for part in ("drums", "bass"):
        assert play(dict(road, edited_parts=[part])) == (hits, notes)
    assert play(_legacy(road)) == (hits, notes)


@pytest.mark.parametrize("hook_edit", [False, True])
def test_piano_roll_bass_can_change_and_rest_without_disturbing_the_drummer(road, hook_edit):
    plan = road
    if hook_edit:
        grid = deepcopy(E.pattern_for_editing(plan)["drum_grid_bars"])
        cell = grid[0]["hat"][5]
        cell["on"] = not cell["on"]
        plan = E.apply_drum_grid_bars(plan, grid, hooks_only=True)
        assert plan["rhythm"]["hook_edits"]
    before, _ = E.arrange(plan)
    notes = E.pattern_for_editing(plan)["bass"][:]
    t, d, m, v, g = notes[0]
    notes[0] = (t, d, m, v-1, g)
    edited = E.apply_note_edits(plan, {"bass": notes})
    after, _ = E.arrange(edited)
    assert after["drums"] == before["drums"]
    start, _ = compare.passages(plan)["Hook"]
    assert (start+t, *notes[0][1:]) in after["bass"]
    cleared, _ = E.arrange(E.apply_note_edits(edited, {"bass": []}))
    assert cleared["drums"] == before["drums"] and cleared["bass"] == []


@pytest.mark.parametrize("shuffle", [False, True])
def test_repeated_hat_edits_keep_the_performed_bass_and_only_new_kicks_relock(road, shuffle):
    plan = (_song("Full honky-tonk country shuffle instrumental with fiddle, steel-string "
                  "guitar strumming, piano and upright bass", 62980471, 106) if shuffle else road)
    assert country.enabled(plan) == ("shuffle" if shuffle else "highway")
    pattern = E.pattern_for_editing(plan)
    original = pattern["bass"]
    for step in (5, 7):
        grid = deepcopy(pattern["drum_grid_bars"])
        cell = grid[0]["hat"][step]
        cell["on"] = not cell["on"]
        plan = E.apply_drum_grid_bars(plan, grid, hooks_only=False)
        plan = E.deserialize_plan(E.serializable_plan(plan))
        pattern = E.pattern_for_editing(plan)
        assert pattern["bass"] == original
    grid = deepcopy(pattern["drum_grid_bars"])
    for cell in grid[0]["kick"]:
        cell["on"] = False
    edited = E.apply_drum_grid_bars(plan, grid, hooks_only=False)
    assert edited["bass"] == [n for n in original if n[0] >= 16]
    written = [(5, 2.25, 38, 79, None)]
    independent = E.apply_note_edits(plan, {"bass": written})
    assert E.apply_drum_grid_bars(independent, grid, hooks_only=False)["bass"] == written
    assert song_pocket.drummer(independent) is independent


def test_rhythm_guide_does_not_overwrite_sources_or_migrate_old_beats(road):
    edited = E.apply_note_edits(road, {"bass": []})
    assert song_pocket.drummer(edited) is not edited
    for plan in [_legacy(edited), dict(edited, density="full"),
                 dict(edited, sounds=dict(edited["sounds"], drums="kit:ref")),
                 dict(edited, playing=dict(edited["playing"], country="trap"), style="pop"),
                 *(dict(edited, **{k: True}) for k in ("reference", "sketch", "instrument_clip",
                                                      "kit_source", "vocal_fit", "custom_sections",
                                                      "songbook"))]:
        assert not country.rhythm_section(plan, grid=True)
        assert song_pocket.drummer(plan) is plan
