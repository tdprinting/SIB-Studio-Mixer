"""Short cuts and extra verses share the band's chart, kit and transition clock."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import arrangement, beat_switch, compare, engine as E, producer, prompt, variation


def counts(p, role="Verse"):
    return [bars for r,bars,*_ in E.sections(p) if r == role]


@pytest.mark.parametrize("words,expected", [
    ("one verse", [8]), ("single 8-bar verse", [8]), ("1 verse 8 bars", [8]),
    ("two verses of eight bars each", [8,8]), ("three 16-bar verses", [16,16,16]),
    ("3x12 bar verses", [12]*3), ("3 x 12 bar verses", [12]*3),
    ("three verses, eight bars each", [8]*3), ("3 verses, 12 bars per verse", [12]*3),
    ("three verses, 4 bars for each verse", [4]*3),
    ("verse 1: 8 bars, verse 2: 12 bars, verse 3: 4 bars", [8,12,4]),
    ("8-bar verses, third verse for twelve bars", [8,8,12]),
    ("8-bar verses, 16 bars in the third verse", [8,8,16]),
    ("8-bar verses, 16-bar instrumental third verse", [8,8,16]),
    ("three 8 bar verses, last verse: 12 bars", [8,8,12]),
    ("8 bar verses, 4-bar 3rd verse", [8,8,4]),
    ("8 bar first and third verses, 12 bar second verse", [8,12,8]),
    ("verses 1 and 3: 12 bars, verse 2: 4 bars", [12,4,12]),
    ("three verses, first two verses are 4 bars each", [4,4,8]),
    ("three verses, last two verses are 12 bars each", [8,12,12]),
])
def test_bar_count_and_number_of_verses_are_independent(words, expected):
    idea = "late-night R&B instrumental, "+words
    p = E.make_plan(idea, bpm=76, seed=4411)
    assert p["length"] == "auto_song" and p["idea"] == idea
    assert counts(p) == expected
    assert E.suggested_length(idea+", four bar loop") == "loop"
    assert E.suggested_length(idea+", eight bar loop") == "loop8"
    assert E.suggested_length("three verses, 8 bars each") == "auto_song"


@pytest.mark.parametrize("text", ["no melody in verse one", "without the third verse", "no third verse",
                                  "a 3-bar verse", "verse 3 bars", "one chord per verse"])
def test_a_visit_or_negative_is_not_a_new_count(text):
    assert prompt.verse_count(text) is None


@pytest.mark.parametrize("title", [
    "Travis Scott type beat", "Drake rap instrumental", "atmospheric rap", "hazy melodic trap",
    "country song with a singer", "country instrumental with pedal steel solo",
    "country shuffle", "country trap", "R&B instrumental", "psychedelic trap beat switch",
])
def test_third_verse_exists_in_every_order_with_local_kit_and_last_hook(title):
    idea = (title+", third verse: 8 bars, only kicks and claps in verse 3, "
            "final chorus:12 bars, one beat pause before the final chorus")
    p = E.make_plan(idea, seed=4325)
    assert p["design"]["verse_count"] == 3
    snapshot = deepcopy(p)
    for q in ([producer.restructure(p, name) for name in arrangement.STRUCTURES]
              if p["design"].get("structure") else [p]):
        form = E.sections(q)
        assert len(counts(q)) == 3 and counts(q)[-1] == 8
        assert counts(q, "Hook")[-1] == 12
        assert all(a[0] != b[0] or a[0] != "Verse" for a,b in pairwise(form))
        assert all(b[0] == "Hook" for a,b in pairwise(form) if a[0] == "Pre-Hook")
        start = compare.passages(q)["Verse 3"][0]
        assert compare.passages(q)["Verse 3 ending"][0] == start+64
        assert "Verse 3" in dict(E.section_markers(q)).values()
        score, size = E.arrange(q)
        assert size == len(E.song_chords(q)) == sum(s[1] for s in form)
        assert {k for t,k,_ in score["drums"] if start <= t < start+128} == {"kick","clap"}
        assert not any(start <= t < start+128 for part in E.PARTS if part != "drums" for t,*_ in score[part])
        assert list(compare.chart(q, "Verse 3")) == ["N.C."]*4
        assert E.sections(producer.set_verses(producer.set_verses(q, 1), 3)) == form
    assert p == snapshot


def test_a_one_verse_cut_can_recover_the_second_verse_switch_and_all_stored_edits():
    p = E.make_plan("psychedelic trap, beat switch for eight bars to Felt piano, three 12-bar verses, "
                    "no kicks in verse 2, no bass in the last verse, four bar hooks", seed=4365)
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[2]["perc"][2].update(on=True, vel=81)
    p = E.apply_drum_grid_bars(p, grid)
    assert beat_switch.span(p) == 8
    sid, start, end = beat_switch.key_window(p)
    assert sid == "live:felt" and end-start == 128
    third = compare.passages(p)["Verse 3"][0]
    assert end <= third and E.pattern_for_editing(p)["drum_grid_bars"] == grid
    take, bars = E.arrange(p)
    assert any(start <= t < start+192 for t,*_ in take["bass"])
    assert not any(start <= t < start+192 and k == "kick" for t,k,v in take["drums"])
    assert not any(third <= t < third+192 for t,*_ in take["bass"])
    q = producer.set_verses(p, 1)
    assert counts(q) == [12] and len(counts(q, "Hook")) == 2
    assert not beat_switch.key_window(q) and "Beat switch" not in compare.passages(q)
    assert compare.passages(q)["Verse"][0] < compare.passages(q).get("Final hook", (bars*16,))[0]
    restored = producer.set_verses(E.deserialize_plan(E.serializable_plan(q)), 3)
    assert E.arrange(restored) == (take, bars)
    assert E.pattern_for_editing(restored)["drum_grid_bars"] == grid
    assert E.song_chords(restored) == E.song_chords(p)


def test_reduced_band_switch_and_verse_mask_follow_their_own_visits():
    p = E.make_plan("R&B instrumental, no melody in the first and second verses, three verses", seed=2215)
    q = E.make_plan("R&B instrumental, no melody in verse 1 and verse 2, three verses", seed=2215)
    assert E.songcraft.active(q, "verse_theme")
    assert not E.songcraft.available(producer.set_verses(q, 2), "verse_theme")
    third = compare.passages(q)["Verse 3"][0]
    assert any(third <= t < third+64 for t,*_ in E.arrange(q)[0]["melody"])
    assert p["design"]["section_parts"] == q["design"]["section_parts"]
    assert E.sections(p) == E.sections(q) and E.arrange(p) == E.arrange(q)
    p = E.make_plan("dark trap beat switch for eight bars in the second verse, three 16 bar verses", seed=4404)
    assert beat_switch.span(p) == 8 and counts(p) == [16]*3
    for default in (None, 4, 8, "verse"):
        q = beat_switch.change(p, default)
        bar = arrangement.Bar("Verse", 2, 0, 16, False, True, .76, 16)
        assert not beat_switch.double_time(q, bar)


@pytest.mark.parametrize("cue, visits", [
    ("the first and third verses", [1,3]), ("verses 1 & 3", [1,3]),
    ("verses one and three", [1,3]), ("the first two verses", [1,2]),
    ("verses 1, 2 and 3", [1,2,3]), ("the first and last verses", [1,-1]),
    ("the last two verses", [-2,-1]),
])
def test_shared_drum_rest_is_local_to_the_named_verses(cue, visits):
    p = E.make_plan("country instrumental, no kick in "+cue+", three 8-bar verses", seed=4221)
    assert p["design"]["section_parts"] == [
        dict(role="Verse", visit=i, omit=[], omit_hits=["kick"]) for i in visits]
    assert not p["design"].get("omit_hits")
    for size in (1, 2, 3):
        take = producer.set_verses(p, size)
        score = E.arrange(take)[0]
        kicks = [t for t, name, _ in score["drums"] if name == "kick"]
        cur = index = 0
        for role,bars,_,_ in E.sections(take):
            if role == "Verse":
                index += 1
                heard = any(cur <= t < cur+bars*16 for t in kicks)
                assert heard == (index not in visits and index-size-1 not in visits)
                assert any(cur <= t < cur+bars*16 for t,*_ in score["bass"])
            cur += bars*16


@pytest.mark.parametrize("count", ["one verse", "two verses", "three verses"])
def test_numbered_lifts_and_last_pair_of_choruses_follow_the_selected_form(count):
    p = E.make_plan("atmospheric rap, "+count+", no intro, hook first, third pre-hook: 8 bars, "
                    "last two hooks: 12 bars, only bass on the third chorus", seed=3111)
    assert E.sections(p)[0][0] == "Hook"
    for order in arrangement.STRUCTURES:
        q = producer.restructure(p, order)
        form = E.sections(q)
        assert counts(q, "Pre-Hook") == [4,4,8]
        assert counts(q, "Hook")[-2:] == [12,12]
        assert form[0][0] in ("Hook","Verse")
        assert all(a[0] != b[0] and (a[0] != "Pre-Hook" or b[0] == "Hook") for a,b in pairwise(form))
        assert [parts for r,_,_,parts in form if r == "Hook"][2] == {"bass"}
        score, bars = E.arrange(q)
        assert bars == sum(row[1] for row in form)
        assert E.sections(E.deserialize_plan(E.serializable_plan(q))) == form


@pytest.mark.parametrize("direction", ["story", "pressure", "coast", "haze", "night", "switch"])
@pytest.mark.parametrize("first", ["hook", "verse"])
def test_counted_third_chorus_and_bridge_exist_even_in_shorter_forms(direction, first):
    p = E.make_plan("instrumental, "+first+" first, no intro, 12 bar third hook, "
                    "8 bar bridge, no bass on the second and third hooks", direction=direction, seed=4419)
    assert E.sections(p)[0][0] == first.title()
    assert counts(p, "Bridge") == [8] and counts(p, "Hook")[2] == 12
    assert ["bass" in parts for r,_,_,parts in E.sections(p) if r == "Hook"][:3] == [True,False,False]
    score, bars = E.arrange(p)
    assert bars == len(E.song_chords(p)) and score["bass"]


def test_one_and_three_verse_requests_are_kept_on_the_shortlist():
    for n in (1, 3):
        text = "R&B instrumental, verse first, no intro, " + ("one 8-bar verse" if n==1 else "three 8-bar verses")
        takes = producer.shortlist(idea=text, seed=4381)
        assert len(takes) == 3
        for p in takes:
            assert counts(p) == [8]*n and E.sections(p)[0][0] == "Verse"
            assert variation.signature(p)
        assert ("Verse 3" in compare.shared(takes)) == (n==3)


def test_auditions_follow_the_actual_visits_and_never_cross_into_the_next_section():
    p = E.make_plan("country instrumental, 4-bar intro, three 16-bar verses, second verse: 8 bars, "
                    "4-bar pre-chorus, 8 bar outro", seed=4379)
    regions = compare.passages(p)
    assert {"Intro", "Verse", "Verse · bars 5–8", "Verse ending", "Verse 2", "Verse 2 ending",
            "Verse 3", "Verse 3 · bars 5–8", "Verse 3 ending", "Outro", "Outro ending",
            "Pre-Hook"} <= set(compare.shared([p, p]))
    assert "Verse 2 · bars 5–8" not in regions
    for title, region in regions.items():
        audition = compare.excerpt_plan(p, region)["_audition"]
        pos = region[0]//16
        assert compare.chart(p, title) == E.song_chords(p)[pos:pos+4]
        assert audition["local"]+4 <= E.sections(p)[audition["section"]][1]
    assert regions["Verse ending"][0] == regions["Verse"][0]+192
    assert regions["Verse 2 ending"][0] == regions["Verse 2"][0]+64
    assert regions["Verse 3 · bars 5–8"][0] == regions["Verse 3"][0]+64
    q = producer.set_verses(producer.set_intro(p, 1), 1)
    assert not {"Intro", "Verse 2", "Verse 3"} & set(compare.shared([p, q]))


def test_numbered_hook_and_lift_auditions_include_their_actual_pauses_and_player_masks():
    p = E.make_plan("atmospheric rap, three verses, hook first, 8 bar intro, "
                    "8 bar pre-hooks, 8 bar third pre-hook, no bass in pre-hook 2, "
                    "only bass in hook 2, one beat pause before the final hook", seed=4331)
    regions = compare.passages(p)
    offered = compare.shared([p,p])
    starts = [regions[key][0] for key in offered]
    assert len(starts) == len(set(starts))
    assert {"Intro ending", "Pre-Hook 2", "Pre-Hook 2 ending", "Pre-Hook 3 ending", "Hook 2"} <= set(offered)
    assert regions["Hook 2"][1][3] == {"bass"}
    assert "bass" not in regions["Pre-Hook 2"][1][3]
    assert regions["Pre-Hook 2 ending"][0] == regions["Pre-Hook 2"][0]+64
    assert regions["Pre-Hook 3 ending"][0]+64 == regions["Final hook"][0]
    assert compare.excerpt_plan(p, regions["Pre-Hook 3 ending"])["_audition"]["drop_steps"] == 4
    assert not compare.excerpt_plan(p, regions["Pre-Hook 3"])["_audition"]["next_hook"]
    for key in offered:
        clock = compare.excerpt_plan(p, regions[key])["_audition"]
        assert regions[key][1][0] == E.sections(p)[clock["section"]][0]
        assert compare.chart(p, key) == E.song_chords(p)[regions[key][0]//16:regions[key][0]//16+4]


def test_comparison_removes_duplicate_passages_only_when_every_take_has_the_same_visits():
    plan = E.make_plan("psychedelic trap instrumental", seed=3411)
    def take(a,b):
        return dict(plan,custom_sections=[["Hook",8,1.,a],["Verse",8,.7,E.PARTS],["Hook",8,1.,b]])
    a = take(E.PARTS, ["bass"])
    b = take(["drums"], E.PARTS)
    assert "Opening hook" not in compare.shared([a,a])
    assert "Final hook" not in compare.shared([b,b])
    assert {"Hook", "Opening hook", "Opening hook ending", "Final hook", "Final hook ending"} <= set(
        compare.shared([a,b]))
    assert compare.passages(a)["Hook"][0] == 0 and compare.passages(b)["Hook"][0] == 256
    assert compare.passages(a)["Final hook"][0] == compare.passages(b)["Final hook"][0] == 256
    assert compare.passages(a)["Opening hook"][0] == compare.passages(b)["Opening hook"][0] == 0


def test_automatic_edits_leave_fixed_forms_references_and_the_original_performance_alone():
    p = E.make_plan("country beat", seed=4166)
    for n in (1,3):
        q = producer.set_verses(p,n)
        assert len(counts(q)) == n
        assert producer.set_verses(q,2) == p
    for fixed in (dict(p, custom_sections=E.serialize_sections(p)), dict(p, reference={"bpm":87}),
                  dict(p, length="song"),dict(p, length="loop8"),dict(p, sketch={"follow":True})):
        with pytest.raises(ValueError):
            producer.set_verses(fixed,3)
    for invalid in (0,4,16):
        with pytest.raises(ValueError):
            producer.set_verses(p,invalid)
