"""Optional instrumental phrases alongside the existing rap and R&B verse fills."""
from collections import Counter
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import drums, engine as E, performance, producer, songcraft, theory


@pytest.mark.parametrize("words,enabled", [
    ("R&B instrumental", True),
    ("R&B instrumentals with electric piano and a sax", True),
    ("full after hours instrumental, a moving round 808", True),
    ("R&B backing instrumental with room for my vocals", False),
    ("after hours beat, leave the verses open", False),
    ("slow R&B instrumental without a verse melody", False),
    ("R&B instrumental, no melodic verses", False),
    ("R&B instrumental, no lead in the verses", False),
    ("slow R&B instrumental, quiet verses", False),
    ("late-night rap instrumental with a guitar", False),
    ("hard trap instrumental", False),
    ("atmospheric rap with a melody throughout", True),
    ("trap song with melodic verses", True),
    ("country instrumental", False),
    ("slow R&B instrumental with a wordless duet", False),
    ("R&B instrumental with no melody", False),
    ("R&B instrumental, 8-bar loop", False),
])
def test_intent(words, enabled):
    p = E.make_plan(words, seed=6511, flow="auto")
    assert songcraft.active(p, "verse_theme") == enabled


@pytest.mark.parametrize("idea", [
    "rap beat with a verse melody", "trap beat with melodic verses", "boom bap with melody throughout",
    "West Coast hip hop with a verse tune", "atmospheric rap with a melody in the verses",
])
def test_explicit_verse_requests_write_a_song_even_with_the_default_flow(idea):
    p = E.make_plan(idea, seed=6511)
    assert songcraft.active(p, "verse_theme")
    score, _ = E.arrange(p)
    offset = 0
    for name, bars, *_ in E.sections(p):
        if name == "Verse":
            assert any(offset <= t < offset+32 for t,*_ in score["melody"])
        offset += bars*16
    assert E.suggested_length(idea+", 8 bar loop") == "loop8"
    assert not songcraft.active(E.make_plan(idea, seed=6511, length="loop"), "verse_theme")


def verse_map(p):
    return [name == "Verse" for name, bars, *_ in E.sections(p) for _ in range(bars)]


@pytest.mark.parametrize("words", [
    "slow R&B with clean guitar, Stage 73 and electric bass",
    "moody R&B with a guitar solo",
    "atmospheric rap with a deep 808",
    "psychedelic trap with flute and strings",
    "hard trap beat switch",
])
def test_only_adds_notes_between_fills_and_leaves_the_hook_and_solo_intact(words, tmp_path):
    p = E.make_plan(words, seed=6511, flow="auto", length="auto_song", swing=.41, humanize=.71)
    original = deepcopy(p)
    q = songcraft.change(p, "verse_theme", True)
    rest = songcraft.change(q, "verse_theme", False)
    assert rest == p == original
    a, n = E.arrange(q)
    b, size = E.arrange(p)
    assert n == size and E.sections(q) == E.sections(p)
    assert E.song_chords(q) == E.song_chords(p)
    assert not E.score_changes(a, b) - {"melody", "chords"}
    assert Counter(b["melody"]) <= Counter(a["melody"])
    extra = list((Counter(a["melody"])-Counter(b["melody"])).elements())
    verse = verse_map(p)
    occupied = {t//16 for k in ("melody", "counter") for t,*_ in b[k]}
    assert extra and all(verse[int(t//16)] and t//16 not in occupied for t,*_ in extra)
    scale = theory.scale_notes(q["root"], q["scale"])
    assert all(m%12 in scale and 0 < d <= 16-t%16 for t, d, m, v in extra)
    assert getattr(a["melody"], "solos", ()) == getattr(b["melody"], "solos", ())
    assert not {t//16 for t,*_ in extra}.intersection(getattr(b["melody"], "solos", ()))
    played, swing, _ = performance.perform(q, "melody", a["melody"])
    assert all(drums.apply_swing(t, swing)+d <= drums.apply_swing(u, swing)+.001
               for (t, d, *_), (u, *_) in pairwise(played))
    E.save_plan_json(q, tmp_path/"song.sibbeat.json")
    r = E.load_plan_json(tmp_path/"song.sibbeat.json")
    assert E.arrange(r) == (a, n)
    for label, plan in (("original", p), ("enabled", q), ("recall", r)):
        E.write_midi(plan, tmp_path/(label+".mid"))
    assert (tmp_path/"original.mid").read_bytes() != (tmp_path/"enabled.mid").read_bytes()
    assert (tmp_path/"recall.mid").read_bytes() == (tmp_path/"enabled.mid").read_bytes()
    assert E.arrange(theory.set_octaves(r, {"melody":1}))[0]["melody"] == [
        (t, d, m+12, v) for t, d, m, v in a["melody"]]
    assert E.arrange(songcraft.change(r, "verse_theme", False)) == (b, n)


def test_a_second_verse_answers_the_first_and_space_reduces_the_line():
    beginnings, answers = set(), set()
    for seed in range(6510, 6526):
        p = E.make_plan("slow R&B instrumental at 76 bpm", seed=seed, flow="auto")
        assert songcraft.active(p, "verse_theme")
        score, n = E.arrange(p)
        offset = 0
        for name, bars, *_ in E.sections(p):
            if name == "Verse":
                figure = [(t-offset,d,m,v) for t,d,m,v in score["melody"] if offset <= t < offset+32]
                assert len(figure) >= 3
                beginnings.add(tuple(t for t,d,m,v in figure if t < 16))
                answers.add(tuple(t for t,d,m,v in figure if t >= 16))
            offset += 16*bars
        sparse = producer._take(p,"Space")
        flags = verse_map(sparse)
        space = [d for t,d,m,v in E.arrange(sparse)[0]["melody"] if flags[int(t//16)]]
        amount = [d for t,d,m,v in score["melody"] if verse_map(p)[int(t//16)]]
        assert 0 < sum(space) < sum(amount)
    assert len(beginnings) >= 7 and len(answers) >= 6


def test_user_owned_notes_and_section_masks_take_precedence():
    p = E.make_plan("after hours R&B instrumental", seed=6511, length="verse_first")
    assert songcraft.active(p, "verse_theme")
    assert all("melody_soft" in parts for role, _, _, parts in E.sections(p) if role == "Verse")
    original = songcraft.change(p, "verse_theme", False)
    for opts in (dict(density="original"), dict(sketch={"follow": True}), dict(edited_parts=["melody"]),
                 dict(reference={"bpm":76}), dict(instrument_clip={"enabled":True})):
        assert not songcraft.active(dict(p, **opts), "verse_theme")
    form = [["Verse", 4, .74, ["chords", "bass", "drums"]],
            ["Verse", 4, .74, ["chords", "melody_soft"]], ["Hook", 8, 1., E.PARTS]]
    q = dict(p, custom_sections=form)
    assert songcraft.active(q, "verse_theme")
    assert all(t >= 64 for t,*_ in E.arrange(q)[0]["melody"])
    assert not songcraft.available(dict(p, custom_sections=form[::2]), "verse_theme")
    edited = E.apply_note_edits(p, {"melody":[(3., 4., 71, 70), (12., 2., 67, 85)]})
    assert not songcraft.active(edited, "verse_theme")
    assert E.arrange(edited) == E.arrange(dict(edited, design=original["design"]))
    before = E.arrange(p)[0]
    rerolled = E.reroll(p, "bass")
    assert E.arrange(rerolled)[0]["melody"] == before["melody"]
    for part in ("melody", "counter", "drums"):
        assert songcraft.active(E.reroll(p, part), "verse_theme")


@pytest.mark.parametrize("idea,seed", [
    ("R&B instrumental", 6542), ("after hours instrumental", 6535),
    ("slow R&B with a melody in the verses, 808 and strings", 6554),
    ("psychedelic trap beat", 6510), ("psychedelic trap beat", 6557),
    ("Travis Scott beat switch", 6521),
])
def test_new_phrases_connect_to_the_intro_and_existing_fills(idea, seed):
    i = seed-6510
    p = E.make_plan(idea, length="auto_song", seed=seed, root=i%12, flow="auto",
                    scale=("major", "minor", "phrygian", "dorian", "harmonic minor")[(i//3)%5])
    if i%4 == 1:
        p = dict(p, swing=.45, humanize=(0., .91)[i//4%2])
    added = E.arrange(songcraft.change(p, "verse_theme", True))[0]["melody"]
    original = E.arrange(songcraft.change(p, "verse_theme", False))[0]["melody"]
    assert len(added) > len(original)
    for a, b in pairwise(added):
        if a in original and b in original:
            continue
        gap = b[0]-a[0]-a[1]
        assert gap >= 3.5 or abs(b[2]-a[2]) <= 7
        assert gap >= 1.3 or a[2] != b[2]
