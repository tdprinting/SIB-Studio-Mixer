"""Meter and measured entrance regressions with synthetic bars only."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import arrangement, director_pocket as pocket
from sib_studio.core.beatgen import director_score as ds, director_rhythm as dr, rap, rhythm


def _song(role="Intro", size=8, level=ds.PLAY):
    grid = {key: [0.]*16 for key in ("snare", "clap", "hat", "kick")}
    grid["clap"][4] = grid["clap"][12] = .88
    grid["kick"][0], grid["kick"][7], grid["kick"][10] = 1., .35, .49
    rows = [[level, ds.PLAY, 2, 2, 0, 16] for _ in range(size)]
    d = dict(version=1, pocket=2, mode="pulse", form=[[role, size, 70]],
             parts=rows, groove=grid, half=False)
    p = dict(seed=3, bpm=98, length="auto_song", density="balanced", style="trap",
             swing=.12, idea="", director=d, design=dict(backbeat="written"),
             sounds=dict(drums="kit:trap", bass="synth:808"),
             rap=dict(version=1, lane="bars", intro="staged", low_break=True),
             rhythm=dict(seed=3, fills="auto", bass="auto", cell=[6, 11], sub=True))
    chart = [(arrangement.Bar(role, 0, i, size, False, False, .74, 16, absolute=i),
              (), {"drums", "bass", "chords"}) for i in range(size)]
    out = dict(drums=[], bass=[], melody=[], counter=[], chords=[])
    for i in range(size):
        out["drums"].extend((16*i+t, k, v) for t, k, v in (
            (0, "kick", 110), (2, "hat", 78), (8.01, "snare", 103), (14.5, "clap", 68)))
        out["bass"].append((16*i, 6., 38, 92, None))
    return p, out, chart, rows


@pytest.mark.parametrize("role,size,level", [
    ("Intro", 4, ds.SOFT), ("Bridge", 4, ds.HANDS), ("Outro", 8, ds.NO_HATS),
    ("Outro", 1, ds.PLAY), ("Hook", 4, ds.LIFT)])
def test_backbeat_keeps_time_through_short_sections_and_endings(role, size, level):
    p, out, chart, rows = _song(role, size, level)
    old = deepcopy(out)
    dr.arrange(p, out, chart, rows)
    assert [t for t, k, _ in out["drums"] if k == "snare"] == list(range(4, 16*size, 8))
    assert [n for n in out["drums"] if n[1] == "clap"] == [
        n for n in old["drums"] if n[1] == "clap"]
    if role != "Hook":
        assert [n for n in out["drums"] if n[1] not in dr._HAND] == [
            n for n in old["drums"] if n[1] not in dr._HAND]
        assert out["bass"] == old["bass"]


def test_short_cut_hand_rest_and_user_hand_have_priority():
    p, out, chart, rows = _song("Outro", 4)
    rows[0][-1], rows[1][0] = 11, ds.REST
    out["drums"] = [n for n in out["drums"] if n[1] not in dr._HAND or not 32 <= n[0] < 48]
    old = deepcopy(out)
    ds.kit(p, out, chart, rows)
    assert [t for t, k, _ in out["drums"] if k == "snare"] == [4, 52, 60]
    p["design"]["backbeat"] = "snap"
    out = deepcopy(old)
    dr.arrange(p, out, chart, rows)
    assert out == old
    p["design"]["backbeat"] = "written"
    p["director"].pop("pocket")
    dr.arrange(p, out, chart, rows)
    assert out == old


@pytest.mark.parametrize("role,index,idea", [
    ("Intro", 0, "STAGED INTRO"), ("Intro", 5, "staged intro"),
    ("Verse", 5, "a bass break before the chorus")])
def test_implicit_breaks_yield_to_whole_form_but_explicit_breaks_remain(role, index, idea):
    p, _, chart, rows = _song(role, 16)
    b = chart[index][0]
    kit, low = [(0, "kick", 98), (8, "snare", 88)], [(0, 8., 35, 96, None)]
    assert rap.thin_rhythm(p, b, kit, low) == (kit, low)
    p["idea"] = idea
    assert rap.thin_rhythm(p, b, kit, low)[1] == []
    p["idea"] = ""
    rows[index][:2] = [0, 0]
    assert rap.thin_rhythm(p, b, kit, low)[1] == []
    rows[index][:2] = [2, 2]
    for k in ("form", "pocket"):
        q = deepcopy(p)
        q["director"].pop(k)
        assert rap.thin_rhythm(q, b, kit, low)[1] == []


def test_written_return_keeps_the_verse_downbeat():
    p, _, _, _ = _song("Verse", 16)
    b = arrangement.Bar("Verse", 1, 0, 8, False, False, .8, 16, absolute=8)
    assert rhythm._kicks(p, b, [(0, "kick", 87)], False) == [0, 6]
    p["edited_parts"] = ["bass"]
    assert rhythm._kicks(p, b, [(0, "kick", 87)], False) == []
    p.pop("edited_parts")
    p["director"].pop("pocket")
    assert rhythm._kicks(p, b, [(0, "kick", 87)], False) == []


def test_editor_mask_is_local_to_its_own_section():
    p, _, chart, _ = _song()
    b = chart[0][0]
    masks = p["design"]["player_edits"] = {"Hook/0": [["drums"], []]}
    assert dr.measured_entry(p, b)
    masks["Intro/0"] = [["drums"], []]
    assert not dr.measured_entry(p, b)
    masks.clear()
    p["take"] = "Space"
    assert not dr.measured_entry(p, b)


def test_delayed_hook_answer_holds_first_snare_and_keeps_the_kick_and_pitch():
    p, _, chart, _ = _song("Hook", 4)
    b = chart[0][0]
    source = [(0, 2.16, 31, 94, None), (2, 2.7, 38, 83, None)]
    result = pocket.lower(source, [0, 7, 10], b, 16, 0., False)
    assert [n[0] for n in result] == [0, 7]
    assert [n[2:] for n in result] == [n[2:] for n in source]
    assert 4. < result[0][1] <= 4.5
    for role in ("Verse", "Bridge"):
        bar = _song(role)[2][0][0]
        assert pocket.lower(source, [0, 7, 10], bar, 16, 0., False)[0][1] == 2.16
    slide = [(0, 2.16, 31, 94, 38), source[1]]
    assert pocket.lower(slide, [0, 7, 10], b, 16, 0., False) == slide
