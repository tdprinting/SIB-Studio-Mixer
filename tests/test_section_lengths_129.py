"""Fit the take to an artist's bars without losing automatic playback or edits."""
from collections import Counter
from copy import deepcopy
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import arrangement, beat_switch, compare, engine as E, producer, variation


def sizes(plan, role):
    return [bars for name, bars, *_ in E.sections(plan) if name == role]


@pytest.mark.parametrize("words", [
    "rap instrumental", "hip hop beat", "melodic trap instrumental", "trap beat", "rap beat with an 808",
    "an 808 rap beat", "fresh R&B beat", "moody hip-hop instrumentals", "808 beat", "boom bap beat",
])
def test_recordable_beats_have_verses_and_a_returning_hook(words):
    p = E.make_plan(words, seed=6512)
    assert p["length"] == "auto_song" and E.songcraft.active(p)
    assert len(sizes(p, "Verse")) == 2 and len(sizes(p, "Hook")) == 3
    assert E.suggested_length(words+", 4-bar loop") == "loop"
    assert E.suggested_length(words+", eight bar loop") == "loop8"
    assert E.make_plan(words, length="loop8", seed=6512)["length"] == "loop8"
    if p["style"] != "rnb":
        assert E.song_flow.mode(p)
        assert not E.song_flow.mode(E.make_plan(words, flow="classic", seed=6512))


@pytest.mark.parametrize("idea", [
    "hard trap", "Drake rap beat", "psychedelic trap beat switch", "late night R&B",
    "country shuffle", "country trap", "country ballad with a wordless duet", "country instrumental",
])
def test_counted_sections_and_specific_returns_share_the_whole_song_clock(idea, monkeypatch):
    text = (idea+", 2 bar intro, 16 bar verses, 8 bar second verse, four bar first hook, "
            "eight-bar choruses, final twelve-bar hook, 4 bar bridge, 4 bar pre-chorus, eight bar outro")
    p = E.make_plan(text, seed=6553)
    assert p["idea"] == text and p["length"] == "auto_song" and not p.get("custom_sections")
    assert sizes(p, "Intro") == [2] and sizes(p, "Outro") == [8]
    assert sizes(p, "Verse") == [16, 8] and sizes(p, "Hook") == [4, 8, 12]
    assert sizes(p, "Bridge") == [4] and set(sizes(p, "Pre-Hook")) == {4}
    form = E.sections(p)
    score, count = E.arrange(p)
    assert count == sum(r[1] for r in form) == len(E.song_chords(p))
    assert all(0 <= t < count*16 for part in score.values() for t,*_ in part)
    cursor = 0
    for (role, n, _, _), (seconds, label) in zip(form, E.section_markers(p)):
        assert label.startswith(role) and seconds == pytest.approx(cursor*240/p["bpm"])
        cursor += n
    windows = compare.passages(p)
    assert windows["Hook"][0] == producer._preview(p)[0].start
    assert windows["Final hook ending"][0] == (count-12)*16
    recall = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p))))
    assert E.sections(recall) == form and E.arrange(recall) == (score, count)
    monkeypatch.setattr("random.randrange", lambda *a: 1122)
    assert E.sections(E.reroll(p, "drums")) == form
    shorter = producer.set_intro(p, 0)
    assert E.sections(shorter) == form[1:]
    if "structure" in p["design"]:
        for name in arrangement.STRUCTURES:
            q = producer.restructure(p, name)
            assert sizes(q, "Verse") == [16, 8] and sizes(q, "Hook") == [4, 8, 12]


@pytest.mark.parametrize("words", [
    "8 bar verse", "eight-bar verses", "verses for eight bars", "verses: 8 bars", "verses are eight bars",
])
def test_verse_counts_and_explicit_loops_are_distinct(words):
    p = E.make_plan("trap with "+words, seed=2012)
    assert sizes(p, "Verse") == [8, 8]
    for loop, form in (("8-bar loop", "loop8"), ("4 bar loop", "loop")):
        assert E.suggested_length(words+", "+loop) == form
    assert E.suggested_length("trap with an eight-bar verse loop") == "loop8"
    assert E.suggested_length("trap with piano") == "loop"


def test_local_and_counted_directions_are_independent_of_switch_duration_and_player():
    p = E.make_plan("psychedelic trap, beat switch for 8 bars to Felt piano, 16 bar verses, "
                    "no kick in the twelve-bar second verse, no melody in the 4-bar first hook, "
                    "12-bar final chorus, one and a half beats of silence before the last chorus", seed=2333)
    assert sizes(p, "Verse") == [16, 12] and sizes(p, "Hook")[::2] == [4, 12]
    assert beat_switch.span(p) == 8
    sid, a, b = beat_switch.key_window(p)
    assert sid == "live:felt" and b-a == 128
    assert p["transitions"]["final_hook_drop_beats"] == 1.5
    heard = E.arrange(p)[0]
    assert not any(a <= t < a+192 and k == "kick" for t,k,v in heard["drums"])
    assert any(a <= t < a+192 for t,*_ in heard["bass"])
    assert "melody" not in next(pts for r,_,_,pts in E.sections(p) if r == "Hook")
    assert "melody" in [pts for r,_,_,pts in E.sections(p) if r == "Hook"][-1]
    assert any(t >= compare.passages(p)["Final hook ending"][0] for t,*_ in heard["melody"])


@pytest.mark.parametrize("words,first", [
    ("R&B instrumental, verse first", "Verse"), ("country song, hook first", "Hook"),
    ("Travis Scott beat switch, chorus-first", "Hook"), ("hazy trap, verse-first", "Verse"),
])
def test_first_statement_and_counts_stay_on_the_shortlist(words, first):
    for p in producer.shortlist(idea=words+", no intro, 12 bar verses, 4 bar hooks", seed=2302):
        assert E.sections(p)[0][0] == first
        assert sizes(p, "Verse") == [12, 12] and set(sizes(p, "Hook")) == {4}
        assert producer._preview(p)[1] == 64
        assert variation.signature(p)


@pytest.mark.parametrize("words", [
    "country shuffle", "atmospheric rap", "slow R&B with a 4-bar sung chorus",
    "psychedelic trap beat switch", "country instrumental with fiddle and acoustic guitar",
])
def test_edit_the_real_four_bar_hook_without_copying_verse_drums(words):
    p = E.make_plan(words+", 4 bar hooks, 12 bar verses", seed=2411)
    before = deepcopy(p)
    pattern = E.pattern_for_editing(p)
    assert E.can_edit_hooks(p) and p["loop_bars"] == 8
    grid = pattern["drum_grid_bars"]
    assert len(grid) == 4 and E.apply_drum_grid_bars(p, grid) == p
    source = E.arrange(p)[0]
    start = compare.passages(p)["Hook"][0]
    assert pattern["drum_events"] == arrangement.excerpt(source, [(start, 64)])["drums"]
    original = deepcopy(grid)
    grid[1]["perc"][3].update(on=True, vel=93, div=2)
    q = E.apply_drum_grid_bars(p, grid)
    assert p == before and not q.get("edited_parts")
    assert E.pattern_for_editing(q)["drum_grid_bars"] == grid
    after = E.arrange(q)[0]
    cursor = 0
    added = []
    for role, n, *_ in E.sections(p):
        if role == "Hook":
            added += [(cursor+19, "perc", 63), (cursor+19.5, "perc", 93)]
        cursor += 16*n
    assert Counter(after["drums"]) == Counter(source["drums"]) + Counter(added)
    assert after == dict(source, drums=after["drums"])
    assert E.apply_drum_grid_bars(q, original) == p


def test_length_edits_preserve_hidden_grid_cells_and_the_departing_drummer():
    p = E.make_plan("atmospheric rap with 8-bar hooks and no snare in the last hook", seed=2411)
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[6]["perc"][7].update(on=True, vel=88)
    q = E.apply_drum_grid_bars(p, grid)
    def resize(take, count):
        return producer.fit_lengths(take, [(r, count if r == "Hook" else n, e, pts)
                                           for r,n,e,pts in E.sections(take)])
    short = resize(q, 4)
    assert E.sections(short) != E.sections(q)
    assert short["design"]["section_parts"] == q["design"]["section_parts"]
    shown = E.pattern_for_editing(short)["drum_grid_bars"]
    assert len(shown) == 4
    shown[0]["perc"][3].update(on=True, vel=79)
    extended = resize(E.apply_drum_grid_bars(short, shown), 8)
    grid[0]["perc"][3].update(on=True, vel=79)
    assert E.pattern_for_editing(extended)["drum_grid_bars"] == grid
    assert E.sections(extended) == E.sections(p)
    assert E.arrange(extended) == E.arrange(E.apply_drum_grid_bars(q, grid))


def test_handwritten_and_fixed_forms_do_not_pick_up_automatic_counts():
    words = "atmospheric rap with 4-bar hooks and 12-bar verses"
    p = E.make_plan(words, seed=5565)
    custom = [["Hook", 8, .6, ["chords"]], ["Verse", 2, .8, ["melody", "bass"]]]
    manual = dict(p, custom_sections=custom)
    assert E.serialize_sections(manual) == custom[:1] + [["Verse", 2, .8, ["bass", "melody"]]]
    assert producer.fit_lengths(manual, custom) is None
    fixed = E.make_plan(words, seed=5565, length="verse_first")
    assert sizes(fixed, "Verse") == [16, 16] and sizes(fixed, "Hook") == [8, 8, 8]
    for kw in ({"reference": {"bpm": 124}}, {"sounds": {"drums":"kit:ref"}}, {"density":"original"}):
        assert "section_lengths" not in E.make_plan(words, seed=5565, **kw)["design"]


@pytest.mark.parametrize("instrument,cue,part,count", [
    ("country ballad", "eight bar pedal steel solo", "live:pedalsteel", 8),
    ("country shuffle", "acoustic guitar solo for twelve bars", "live:guitar", 12),
    ("atmospheric rap", "4-bar clean guitar solo", "live:clean", 4),
    ("hard trap beat switch", "electric guitar solo:8 bars", "live:clean", 8),
])
def test_a_counted_guitar_break_occupies_the_bridge(instrument,cue,part,count):
    text = f"{instrument}, {cue}, final chorus:12 bars"
    p = E.make_plan(text, seed=2361)
    assert p["length"] == "auto_song" and sizes(p,"Bridge") == [count] and sizes(p,"Hook")[-1] == 12
    player, _, seconds = E.solo_passage(p)
    start = round(seconds*p["bpm"]/240)
    score = E.arrange(p)[0]
    assert p["sounds"][player] == part and score[player].solos == set(range(start,start+count))
    assert E.suggested_length(text+", four bar loop") == "loop"
    assert E.suggested_length(text+", 8 bar loop") == "loop8"
    assert E.suggested_length("8-bar guitar solo loop") == "loop8"


def test_counted_stops_and_named_players_are_scoped_to_the_correct_visit():
    p = E.make_plan("country instrumental, intro:2 bars, first eight-bar drumless verse, "
                    "12-bar verses, 4 bar acoustic guitar and fiddle only bridge, "
                    "8-bar drums and bass only second hook, four bar piano outro",seed=3111)
    assert sizes(p,"Intro") == [2] and sizes(p,"Verse") == [8,12] and sizes(p,"Outro") == [4]
    form = E.sections(p)
    assert ["drums" in parts for role,_,_,parts in form if role == "Verse"] == [False, True]
    assert [parts for role,_,_,parts in form if role == "Hook"][1] == {"bass","drums"}
    assert [parts for role,_,_,parts in form if role == "Bridge"] == [{"chords","melody"}]
    assert form[-1][3] == {"chords"} and not p["design"].get("omit_parts")
    assert E.arrange(p)[1] == sum(n for _, n, *_ in form)
    q = E.make_plan("R&B, four bar sung first hook, second 12-bar bassless verse", seed=5302)
    assert q["vocal_hook"]["mode"] == "refrain"
    assert sizes(q,"Hook")[0] == 4 and sizes(q,"Verse")[1] == 12
    assert ["bass" in players for role,_,_,players in E.sections(q) if role == "Verse"] == [True,False]


def test_a_second_requested_lift_gets_a_real_visit_in_every_order():
    p = E.make_plan("atmospheric rap, first pre-chorus:4 bars, 8-bar second pre-hook, "
                    "no kick in pre-hook two, 12-bar verses", seed=2411)
    for order in arrangement.STRUCTURES:
        q = producer.restructure(p,order)
        assert sizes(q,"Pre-Hook") == [4,8]
        assert "Pre-Hook 2" in dict(E.section_markers(q)).values()
        form = E.sections(q)
        assert all(form[i+1][0] == "Hook" for i,row in enumerate(form) if row[0] == "Pre-Hook")
        assert form[1][0] != "Pre-Hook"
        second = next(t for t,name in E.section_markers(q) if name == "Pre-Hook 2")
        a = round(second*q["bpm"]/15)
        assert not any(a<=t<a+128 and k=="kick" for t,k,v in E.arrange(q)[0]["drums"])


def test_short_hook_pads_share_the_same_round_robin_and_hidden_notes_after_recall():
    p = E.make_plan("psychedelic trap with deep 808, 4-bar hooks and 12-bar verses", seed=2411)
    p = E.shift_part_octave(E.sub_bass.change(p, lower=True), "bass", 1)
    view = E.pattern_for_editing(p)
    lower = E.sub_bass.place(p,p["bass"])
    hidden = [n for n in E.T.transpose_bass(lower,1) if n[0]>=64]
    assert hidden and [n for n in view["bass"] if n[0]>=64] == hidden
    for part in ("melody","chords","counter"):
        assert [n for n in view[part] if n[0]>=64] == [n for n in p[part] if n[0]>=64]
    grid = deepcopy(view["drum_grid_bars"])
    grid[0]["perc"][4].update(on=True, vel=85)
    grid[2]["perc"][6].update(on=True, vel=91, div=3)
    prefix = view["_drum_prefix"]
    sr = 12000
    pad = E.audition_step(p,grid,2,"perc",6,sr,performed=view["drum_events"],prefix=prefix)
    q = E.apply_drum_grid_bars(p,grid)
    recall = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(q))))
    assert E.pattern_for_editing(recall)["drum_grid_bars"] == grid
    whole = E.render_raw(recall,sr,parts=["drums"])[0]["drums"]["perc"]
    first = int(E.D.apply_swing(prefix[0]+38,E.D.swing_for(p))*(15/p["bpm"])*sr)
    np.testing.assert_array_equal(pad[:-200], whole[first:first+len(pad)-200]*.65)
    manual = E.apply_drum_grid_bars(p,grid,hooks_only=False)
    assert E.pattern_for_editing(manual)["bass"] == E.T.transpose_bass(
        E.sub_bass.place(manual,manual["bass"]), 1)
    edited = E.apply_note_edits(q,{"bass":view["bass"]})
    assert E.pattern_for_editing(edited)["bass"] == view["bass"]


def test_a_short_full_band_visit_takes_priority_over_a_long_breakdown():
    p = E.make_plan("country instrumental, 4-bar hooks, only guitar in the 8-bar last hook",seed=4561)
    passage = compare.passages(p)["Hook"]
    assert "drums" in passage[1][3] and E.can_edit_hooks(p)
    assert len(E.pattern_for_editing(p)["drum_grid_bars"]) == 4
    preview, size = producer._preview(p)
    assert preview.start == passage[0] and size == 64
    assert "Final hook ending" in compare.passages(p)


@pytest.mark.parametrize("idea,allowed", [
    ("atmospheric rap, drums only", {"drums"}),
    ("psychedelic trap, only bass", {"bass"}),
    ("country shuffle, bass only", {"bass"}),
    ("late night R&B, only drums and an 808", {"drums", "bass"}),
])
def test_counted_endings_and_breaks_survive_a_reduced_band(idea, allowed):
    p = E.make_plan(idea+", 2-bar intro, 8-bar bridge, four bar pre-hook, 8-bar outro", seed=2773)
    assert sizes(p, "Intro") == [2] and sizes(p, "Outro") == [8]
    assert sizes(p, "Bridge") == [8] and set(sizes(p, "Pre-Hook")) == {4}
    score, n = E.arrange(p)
    assert {part for part in score if score[part]} == allowed
    cursor = 0
    for role, size, _, parts in E.sections(p):
        assert parts and parts <= allowed
        if role in ("Intro", "Outro", "Bridge", "Pre-Hook"):
            for bar in range(cursor, cursor+size):
                assert any(int(t//16) == bar for part in parts for t,*_ in score[part])
        cursor += size
    assert cursor == n and len(E.song_chords(p)) == n
    assert "Outro" not in {s[0] for s in E.sections(E.make_plan(idea, seed=2773, length="auto_song"))}
