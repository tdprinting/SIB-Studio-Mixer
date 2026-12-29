"""A final melodic gesture should resolve over the chart and travel with the take."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import drums, engine as E, performance, registers, songcraft, theory


def song(text, seed=6224, **opts):
    return E.make_plan(text, seed=seed, length="auto_song", flow="auto", root=4,
                       scale="minor", swing=.45, **opts)


@pytest.mark.parametrize("text", [
    "atmospheric rap instrumental, harp and 808", "psychedelic trap beat with singing glasses",
    "hard trap beat switch with piano", "R&B beat with vocal chops",
    "country music with fiddle", "country ballad with a singer", "country with pedal steel",
    "country train beat with banjo", "country trap instrumental, 12 bar outro",
])
def test_last_phrase_does_not_rewrite_the_band_or_its_arrangement(text, tmp_path):
    p = song(text, humanize=.84)
    assert songcraft.active(p, "outro_theme")
    copy = deepcopy(p)
    old = songcraft.change(p, "outro_theme", False)
    score, count = E.arrange(p)
    before, size = E.arrange(old)
    assert count == size and p == copy and E.song_chords(p) == E.song_chords(old)
    assert songcraft.change(old, "outro_theme", True) == p
    assert score["melody"] != before["melody"]
    assert E.score_changes(before, score) <= {"melody", "chords"}
    assert getattr(before["chords"], "fingers", {}) == getattr(score["chords"], "fingers", {})
    start = 16*(count-1)
    for k in ("melody", "chords"):
        assert [n for n in score[k] if n[0] < start] == [n for n in before[k] if n[0] < start]
    final = [n for n in score["melody"] if n[0] >= start]
    low, high = registers.bounds(p["sounds"]["melody"], (55, 81))
    assert 2 <= len(final) <= 3
    assert final[-1][2] % 12 == p["root"] and final[-1][1] >= 4
    assert all(low <= m <= high and start <= t <= start+8 and t+d <= start+14 for t,d,m,v in final)
    assert all(0 < abs(x[2]-y[2]) <= 7 for x,y in pairwise(final))
    if p["sounds"]["melody"] == "live:pedalsteel":
        assert final[-1][0]-final[-2][0] >= 4
    if p["sounds"]["melody"] == "live:banjo":
        assert all(t % 2 == 0 for t,*_ in final)
    notes, sw, _ = performance.perform(p, "melody", score["melody"])
    assert all(drums.apply_swing(t, sw)+d <= drums.apply_swing(u, sw)+.001
               for (t,d,*_), (u,*_) in pairwise(notes[-len(final)-1:]))
    E.save_plan_json(p, tmp_path/"take.sibbeat.json")
    restored = E.load_plan_json(tmp_path/"take.sibbeat.json")
    assert E.arrange(restored) == (score, count)
    for filename, plan in (("new", p), ("loaded", restored), ("old", old)):
        E.write_midi(plan, tmp_path/(filename+".mid"))
    assert (tmp_path/"new.mid").read_bytes() == (tmp_path/"loaded.mid").read_bytes()
    assert (tmp_path/"new.mid").read_bytes() != (tmp_path/"old.mid").read_bytes()


@pytest.mark.parametrize("text", ["dark rap instrumental", "R&B beat with electric bass", "country instrumental"])
def test_the_last_chord_can_be_a_different_degree_from_the_key(text):
    for quality in ("triad", "7th", "sus4", "power"):
        p = song(text, progression=[0,3,5,4], chord_qualities=[quality], humanize=0.)
        score, count = E.arrange(p)
        final = [(t,d,m) for t,d,m,v in score["melody"] if t >= 16*(count-1)]
        chord = {m % 12 for m in theory.voice_chord(p["root"], p["scale"], 4, p["style"], quality=quality)}
        assert all(m % 12 in chord for t,d,m in final)
        assert final[-1][-1] % 12 == theory.degree_pitch(p["root"], p["scale"], 4) % 12
        assert E.song_chords(p) == E.song_chords(songcraft.change(p, "outro_theme", False))


@pytest.mark.parametrize("text", ["late night rap instrumental", "country ballad with harmonica"])
def test_a_take_can_hold_leave_space_or_play_a_turn(text):
    rhythms = set()
    for seed in range(6220, 6244):
        p = song(text, seed)
        s, size = E.arrange(p)
        final = tuple(t % 16 for t,*_ in s["melody"] if t >= 16*(size-1))
        if final:
            rhythms.add(final)
        sparse, _ = E.arrange(dict(p, take="Space"))
        assert sum(t >= 16*(size-1) for t,*_ in sparse["melody"]) <= 2
    assert {len(r) for r in rhythms} == {1,2,3}
    assert len(rhythms) >= 7 and any(r[0] for r in rhythms)


def test_old_scores_requested_rests_written_lines_and_sung_endings_keep_their_places():
    p = song("country instrumental with fiddle")
    older = songcraft.change(p, "outro_theme", False)
    raw, size = E.arrange(older)
    assert [t % 16 for t,*_ in raw["melody"] if t >= 16*(size-1)] == [0]
    for part in ("melody", "counter", "chords"):
        edited = E.apply_note_edits(p, {part:[(1,5,60,90),(16,7,65,73)]})
        assert not songcraft.available(edited, "outro_theme")
        assert E.arrange(edited) == E.arrange(dict(edited, design=older["design"]))
    for change in (dict(length="loop"), dict(length="loop8"), dict(density="original"),
                   dict(custom_sections=[["Hook",8,1.,E.PARTS],["Outro",4,.3,["melody","chords"]]]),
                   dict(reference={"bpm": 127}), dict(instrument_clip=True), dict(sketch={"follow":1})):
        assert not songcraft.active(dict(p, **change), "outro_theme")
    for idea in ("R&B song with a wordless duet", "country music, no melody in the outro",
                 "hazy trap, only chords in the outro"):
        q = song(idea)
        assert not songcraft.available(q, "outro_theme")
        assert E.arrange(q) == E.arrange(dict(q, design=dict(q["design"], outro_theme=1)))
    for idea in ("plain outro", "simple ending", "hold the last note", "no ending fill", "one-note ending"):
        q = song("country radio instrumental, "+idea)
        assert songcraft.available(q, "outro_theme") and not songcraft.active(q, "outro_theme")
    for part in ("drums", "bass", "counter", "melody"):
        assert songcraft.active(E.reroll(p, part), "outro_theme")
        assert not songcraft.active(E.reroll(older, part), "outro_theme")
