"""Automatic after-hours forms, intro requests and editable openings."""
from copy import deepcopy
from statistics import mean

import pytest

from sib_studio.core.beatgen import arrangement, compare, engine as E, producer


@pytest.mark.parametrize("cue,bars", [
    ("no intro", 0), ("without an intro", 0), ("skip the introduction", 0),
    ("quick intro", 1), ("one-bar intro", 1), ("brief intro", 2), ("2 bar intro", 2),
    ("four-bar intro", 4), ("4 bar intro", 4), ("8-bar intro", 8),
    ("eight bar intro", 8), ("long intro", 8),
])
def test_intro_counts_cannot_turn_an_automatic_song_into_a_loop(cue, bars):
    p = E.make_plan(f"psychedelic trap beat, {cue}", seed=2363)
    assert p["length"] == "auto_song" and p["design"]["intro_length"] == bars
    assert producer.can_set_intro(p)
    sections = E.sections(p)
    if bars:
        assert sections[0][:2] == ("Intro", bars)
        assert E.section_markers(p)[1][0] == pytest.approx(bars*240/p["bpm"])
    else:
        assert sections[0][0] == "Hook" and E.section_markers(p)[0] == (0, "Hook 1")
    assert E.suggested_length(f"trap {cue}, 4 bar loop") == "loop"
    assert E.suggested_length(f"{cue}, eight-bar loop") == "loop8"
    assert E.suggested_length(f"{cue}, verse first") == "verse_first"


@pytest.mark.parametrize("idea", [
    "after hours with clean guitar", "dark late night R&B with a wordless duet",
    "modern country radio instrumental", "country ballad with vocals",
    "atmospheric rap beat", "psychedelic trap beat switch", "hazy trap staged intro",
])
def test_changing_only_the_opening_preserves_the_cue_times_and_edits(idea, monkeypatch):
    p = E.make_plan(idea, seed=2363, flow="auto", length="auto_song")
    before = deepcopy(p)
    assert producer.can_set_intro(p)
    for bars in (0, 1, 2, 4, 8):
        q = producer.set_intro(p, bars)
        assert dict(q, design=p["design"]) == p
        assert E.sections(q)[bool(bars):] == E.sections(p)[1:]
        assert E.song_chords(q)[bars:] == E.song_chords(p)[E.sections(p)[0][1]:]
        events, count = E.arrange(q)
        assert count == len(E.song_chords(q))
        assert all(0 <= t < count*16 for row in events.values() for t,*_ in row)
        cursor, _ = compare.passages(q)["Hook"]
        assert cursor >= bars*16 and any(cursor <= t < cursor+64 for t,k,_ in events["drums"])
        if E.solo_part(q):
            player, section, when = E.solo_passage(q)
            assert E.section_markers(q)[section][0] == pytest.approx(when)
            assert round(when*q["bpm"]/240) in events[player].solos
        recalled = E.deserialize_plan(E.serializable_plan(q))
        assert E.sections(recalled) == E.sections(q)
        assert not E.score_changes(E.arrange(recalled)[0], events)
        assert producer.set_intro(q, None) == p
    monkeypatch.setattr("random.randrange", lambda *args: 4267)
    assert E.sections(E.reroll(q, "drums")) == E.sections(q)
    assert p == before


def test_night_form_keeps_both_verses_and_exposes_all_eight_orders():
    plans = [E.make_plan("after hours instrumental", seed=seed) for seed in range(2358, 2454)]
    assert {p["design"]["structure"] for p in plans} == set(arrangement.STRUCTURES)
    first = [next(t for t, name in E.section_markers(p) if name == "Hook 1") for p in plans]
    assert mean(first) < 26 and min(first) > 0 and max(first) < 54
    for order in arrangement.STRUCTURES:
        p = producer.restructure(plans[0], order)
        form = E.sections(p)
        assert len([s for s in form if s[0] == "Verse"]) == 2
        assert len([s for s in form if s[0] == "Hook"]) == 3
        assert [n for r,n,_,parts in form if r == "Bridge" and not {"drums","bass"} & parts] == [4]
    old = deepcopy(plans[5])
    old["design"].pop("structure")
    assert [s[:2] for s in E.sections(old)][:4] == [
        ("Intro", 8), ("Verse", 8), ("Pre-Hook", 4), ("Hook", 8)]
    assert E.sections(E.deserialize_plan(E.serializable_plan(old))) == E.sections(old)
    for opts in ({"reference": {"bpm": 78}}, {"density": "original"}, {"sounds": {"drums":"kit:ref"}}):
        assert "structure" not in E.make_plan("after hours instrumental", seed=2363, **opts)["design"]


def test_rnb_shortlist_starts_with_the_call_or_the_verse_and_keeps_the_live_break():
    p = E.make_plan("R&B instrumental", seed=4310)
    before = deepcopy(p)
    assert "structure" not in p["design"]
    for name in ("Hook", "Space", "Bounce"):
        take = producer._take(p, name)
        assert E.sections(take)[1][0] == ("Verse" if name == "Space" else "Hook")
        assert E.sections(take)[0][1] <= 4
        assert take["sounds"]["bass"] == "live:bass"
        assert E.sections(E.deserialize_plan(E.serializable_plan(take))) == E.sections(take)
        for order in arrangement.STRUCTURES:
            q = producer.restructure(take, order)
            form = E.sections(q)
            assert sum(r == "Verse" for r,*_ in form) == 2
            assert sum(r == "Hook" for r,*_ in form) == 3
            assert [n for r,n,_,parts in form if r == "Bridge" and "bass" in parts] == [4]
            assert q["sounds"] == p["sounds"] and q["progression"] == p["progression"]
    assert p == before
    for q in (dict(p, length="loop8"), dict(p, custom_sections=E.serialize_sections(p)),
              dict(p, edited_parts=["bass"]), dict(p, density="original"), dict(p, reference={"bpm":76})):
        assert "structure" not in producer._take(q, "Hook")["design"]
    longer = E.make_plan("R&B instrumental with an eight-bar intro", seed=4310)
    assert E.sections(producer._take(longer, "Hook"))[0][:2] == ("Intro", 8)


def test_slow_rnb_opens_earlier_only_on_new_automatic_songs(monkeypatch):
    plans = [E.make_plan("R&B instrumental", seed=i) for i in range(2358, 2406)]
    first = [next(t for t, name in E.section_markers(p) if name == "Hook 1") for p in plans]
    assert max(first) <= 48 and mean(first) < 33
    assert {E.sections(p)[1][0] for p in plans} == {"Verse", "Hook"}
    for p in plans:
        form = E.sections(p)
        assert sum(r == "Verse" for r,*_ in form) == 2
        assert sum(r == "Hook" for r,*_ in form) == 3
        assert [n for r,n,_,parts in form if r == "Bridge" and "bass" in parts] == [4]
    p = plans[2365-2358]
    assert [s[:2] for s in E.sections(p)][:2] == [("Intro", 8), ("Hook", 8)]
    old = dict(p, design=dict(p["design"], form="rise"))
    assert next(t for t, name in E.section_markers(old) if name == "Hook 1") == pytest.approx(240*20/66)
    monkeypatch.setattr("random.randrange", lambda *a: 4311)
    for q in (p, old):
        assert E.sections(E.deserialize_plan(E.serializable_plan(q))) == E.sections(q)
        assert E.sections(E.reroll(q, "drums")) == E.sections(q)
    for opts in (dict(density="original"), dict(reference={"bpm": 66}), dict(length="loop8"),
                 dict(length="verse_first"), dict(custom_sections=E.serialize_sections(old))):
        assert E.make_plan("R&B instrumental", seed=2365, **opts)["design"]["form"] == "rise"
    q = E.make_plan("R&B instrumental, no intro", seed=2365)
    assert E.sections(q) == E.sections(p)[1:]
    q = E.make_plan("R&B instrumental", seed=2364)
    assert E.sections(producer.set_intro(q, 8))[0][:2] == ("Intro", 8)


def test_custom_sections_loops_sketches_and_references_own_their_openings():
    p = E.make_plan("after hours with no intro", seed=2363)
    q = dict(p, custom_sections=[["Intro", 3, .5, ["chords"]], ["Verse", 4, .75, E.PARTS]])
    assert E.sections(q)[0][:2] == ("Intro", 3)
    for take in (q, dict(p, reference={"bpm":72}), dict(p, sketch={"follow":1}),
                 dict(p, length="loop"), dict(p, length="song"), dict(p, length="verse_first")):
        assert not producer.can_set_intro(take)
        with pytest.raises(ValueError):
            producer.set_intro(take, 4)
    with pytest.raises(ValueError):
        producer.set_intro(p, 3)
    assert E.sections(dict(p,length="song"))[0][:2] == ("Intro", 4)
