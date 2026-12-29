"""Develop the pre-hook from the upcoming refrain without rewriting other sections."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import (
    compare, drums, engine as E, motif, performance, producer, registers, songcraft, studio_depth,
)


def band(idea, seed=4325, bars=4, **kw):
    return E.make_plan(f"{idea}, {bars}-bar pre-hook", length="auto_song", seed=seed, flow="auto", **kw)


def passages(plan):
    form = E.sections(plan)
    cursor = 0
    drops = studio_depth.breaks(plan, form)
    for j, (role, size, _, players) in enumerate(form):
        if role == "Pre-Hook":
            yield cursor, cursor+size*16, drops[j]
        cursor += size*16


@pytest.mark.parametrize("idea", [
    "atmospheric rap instrumental", "psychedelic trap with a beat switch",
    "hard trap with a piano", "R&B instrumental with an electric bass",
    "country music with a banjo", "country ballad with pedal steel",
    "country shuffle with harmonica", "country trap beat with a fiddle",
    "country backing track for my voice", "country with a guitar solo",
])
def test_the_lift_follows_this_takes_rhythm_and_preserves_the_other_sections(idea, tmp_path):
    p = band(idea, swing=.32, transitions={"hook_drop_beats": 1.5})
    assert songcraft.active(p, "pre_hook_theme")
    before = deepcopy(p)
    old = songcraft.change(p, "pre_hook_theme", False)
    assert "pre_hook_theme" not in old["design"]
    assert songcraft.change(old, "pre_hook_theme", True) == before
    base, n = E.arrange(old)
    score, count = E.arrange(p)
    assert p == before and count == n
    assert score["melody"] != base["melody"]
    assert E.score_changes(score,base) <= {"melody", "chords"}
    spans = list(passages(p))
    for part in ("chords", "melody"):
        def outside(source):
            return [r for r in source[part] if not any(a <= r[0] < b for a,b,_ in spans)]
        assert outside(score) == outside(base)
    sw = drums.swing_for(p)
    low, high = registers.bounds(p["sounds"]["melody"], (55,81))
    for a, b, rest in spans:
        notes = [r for r in score["melody"] if a <= r[0] < b]
        assert notes and rest == 6
        assert all(low <= m <= high and 0 < v < 110 and d > 0 for _,d,m,v in notes)
        assert max(drums.apply_swing(t,sw)+d for t,d,*_ in notes) <= b-rest
        for (t,d,m,_), (u,_,k,_) in pairwise(notes):
            space = drums.apply_swing(u,sw)-drums.apply_swing(t,sw)-d
            assert space >= -.001 and (abs(m-k) <= 7 or space >= 3.5)
        cell = motif._cell(score, b//16, False)
        if cell and not songcraft.active(p, "open_hook"):
            assert any(y[0]-x[0] == cell[3] for x,y in pairwise(notes))
    E.save_plan_json(p, tmp_path/"phrase.sibbeat.json")
    q = E.load_plan_json(tmp_path/"phrase.sibbeat.json")
    assert E.arrange(q) == (score,n)
    E.write_midi(q, tmp_path/"saved.mid")
    E.write_midi(p, tmp_path/"new.mid")
    assert (tmp_path/"saved.mid").read_bytes() == (tmp_path/"new.mid").read_bytes()


@pytest.mark.parametrize("bars", [4, 8, 12, 16])
def test_long_lifts_develop_the_return_and_preserve_each_explicit_break(bars):
    p = band("psychedelic trap with a deep 808 and Prism Pluck", bars=bars,
             transitions={"hook_drop_beats":2.})
    q = producer.restructure(p, "rise")
    score, size = E.arrange(q)
    a, b = list(passages(q))
    assert a[1]-a[0] == b[1]-b[0] == bars*16
    def line(span):
        start,end,gap = span
        return [(t-start, d, m) for t,d,m,v in score["melody"] if start <= t < end]
    assert line(a) and line(b) and line(a) != line(b)
    assert all(t+d <= bars*16-8 for t,d,m in line(b))
    section = "Pre-Hook 2" + (" ending" if bars>4 else "")
    region = compare.passages(q)[section]
    assert region[0] == b[1]-64
    view = compare.excerpt_plan(q,region)
    assert view["_audition"]["drop_steps"] == 8
    assert list(studio_depth.hook_rests(view, E.sections(view))) == [(56,64,True)]
    assert list(compare.chart(q,section)) == list(E.song_chords(q)[b[1]//16-4:b[1]//16])
    if bars >= 8:
        head = [t for t,*_ in line(a) if t<64]
        ending = [t+64-bars*16 for t,*_ in line(a) if t>=(bars-4)*16]
        assert head != ending


def test_the_switch_respects_sparse_masks_and_user_notes():
    p = band("after hours instrumental with harp and strings")
    assert songcraft.active(p,"pre_hook_theme")
    q = songcraft.change(p,"pre_hook_theme",False)
    for k in ("melody", "chords", "counter"):
        assert E.arrange(dict(p, edited_parts=[k])) == E.arrange(dict(q, edited_parts=[k]))
    for option in (dict(density="original"),dict(length="loop"),dict(length="loop8"),
                   dict(reference={"bpm":128}),dict(sketch={"follow": True}),dict(instrument_clip=True),
                   dict(custom_sections=[["Pre-Hook",4,.6,["chords"]],["Hook",4,1.,E.PARTS]]),
                   dict(custom_sections=[["Pre-Hook",4,.6,["chords","melody"]],["Verse",4,.7,E.PARTS]])):
        assert not songcraft.active(dict(p,**option),"pre_hook_theme")
    for text in ("country with a singer", "country beat with no melody in the pre-hook",
                 "psychedelic trap with a sung hook", "atmospheric rap, only drums in the pre-hook"):
        assert not songcraft.available(band(text),"pre_hook_theme")
    assert not songcraft.active(band("country instrumental, plain pre-hook"),"pre_hook_theme")
    for part in ("melody","bass","drums","counter"):
        assert songcraft.active(E.reroll(p,part),"pre_hook_theme")


def test_opening_a_hook_keeps_the_same_backing_and_the_same_pre_hook():
    p = band("country backing track", bars=8)
    q = songcraft.change(p,"open_hook",False)
    scores = [E.arrange(plan)[0] for plan in (p, q)]
    for a, b, _ in passages(p):
        def local(score):
            return [r for r in score["melody"] if a <= r[0] < b]
        assert 0 < len(local(scores[0])) <= 10
        assert local(scores[0]) == local(scores[1])


@pytest.mark.parametrize("bars", [4,8,16])
def test_drumless_rnb_turnaround_leaves_beat_four_to_the_reply(bars):
    p = band("R&B instrumental with a harp", seed=4731, bars=bars, swing=.41, humanize=1.)
    p = dict(p, player_feel="flowing")
    assert songcraft.active(p,"pre_hook_theme")
    before = E.arrange(songcraft.change(p,"pre_hook_theme",False))[0]
    now = E.arrange(p)[0]
    assert E.score_changes(now,before) <= {"chords","melody"}
    start, end, _ = next(passages(p))
    assert not any(start <= t < end for t,*_ in now["drums"])
    def heard(part):
        notes, sw, _ = performance.perform(p,part,now[part])
        return [(drums.apply_swing(t,sw),d) for t,d,*_ in notes if start-.4 <= t < end-.4]
    replies = heard("counter")
    assert len(replies) == 2 and len(heard("melody")) >= bars
    for t, _ in replies:
        attacks = [(u,d) for u,d in heard("melody") if t-13 <= u <= t]
        assert attacks and max(u+d for u,d in attacks) < t-.1
    assert now["melody"] != before["melody"]


@pytest.mark.parametrize("idea,seed,bars", [
    ("atmospheric rap with a sung hook",5550,4),
    ("psychedelic trap with a duet",5553,16),
    ("hard trap with a beat switch and a sung hook",5553,16),
    ("R&B with a singer and a harp",5551,8),
    ("country music with vocals",5554,4),
    ("country ballad with a duet",5559,16),
    ("country shuffle with a singer and pedal steel",5556,4),
    ("hard trap with runs, vocal harmonies and chops",5554,4),
])
def test_play_only_during_the_singers_breath_and_recall_the_vocal_cue(idea, seed, bars, tmp_path):
    p = band(idea,seed=seed,bars=bars,swing=.36,humanize=.72,
             transitions={"hook_drop_beats": 1.})
    assert songcraft.active(p, "vocal_lift") and not songcraft.available(p,"pre_hook_theme")
    q = songcraft.change(p, "vocal_lift", False)
    assert "vocal_lift" not in q["design"] and songcraft.change(q, "vocal_lift", True) == p
    before, n = E.arrange(q)
    score, count = E.arrange(p)
    assert {"melody"} <= E.score_changes(before,score) <= {"chords","melody"}
    assert n == count and score["counter"].roles == before["counter"].roles
    assert performance.perform(p,"counter",score["counter"]) == performance.perform(q,"counter",before["counter"])
    spans = list(passages(p))
    assert spans
    for part in ("melody","chords"):
        def outside(s):
            return [r for r in s[part] if not any(a <= r[0] < b for a,b,_ in spans)]
        assert outside(before) == outside(score)
    for start,end,drop in spans:
        assert drop == 4
        # The fingerpicked verse deliberately leaves the first two bars
        # open. Preserve this rest as well as the singer's closing break.
        def opening(s):
            return any(start <= t < end-32 for t,*_ in s["melody"])
        assert opening(score) == opening(before)
        assert "melody" in E.performance_changes(q, p)
        def heard(part):
            notes, sw, _ = performance.perform(p,part,score[part])
            return [(drums.apply_swing(t,sw),d) for t,d,*_ in notes if end-32-.4 <= t < end-.4]
        singers = heard("counter")
        assert singers
        for t,d in heard("melody"):
            assert t+d <= end-drop+.05
            assert all(min(t+d,u+w)-max(t,u) < .05 for u,w in singers)
        if p["style"]=="country":
            def fills(s):
                return [row for row in s["melody"] if end-32 <= row[0] < end]
            assert fills(score)==fills(before)
    E.save_plan_json(p,tmp_path/"band.sibbeat.json")
    restored=E.load_plan_json(tmp_path/"band.sibbeat.json")
    assert E.arrange(restored)==(score,n)
    E.write_midi(restored,tmp_path/"restored.mid")
    E.write_midi(p,tmp_path/"source.mid")
    assert (tmp_path/"restored.mid").read_bytes()==(tmp_path/"source.mid").read_bytes()


def test_duet_with_a_short_pickup_leaves_space_for_both_singers():
    p = band("psychedelic trap with a duet", 5550, root=0, scale="major", humanize=0., swing=0.)
    _, end, _ = next(passages(p))
    score = E.arrange(p)[0]
    assert motif._cell(score, end//16, True) is None
    assert motif._cell(score, end//16, True, min_distance=1.45)[:4] == (3.5, 65, 67, 2)
    voice = [(t, d) for t,d,*_ in score["counter"] if end-32 <= t < end]
    lead = [(t, d) for t,d,*_ in score["melody"] if end-32 <= t < end]
    assert voice and lead and all(t+d <= u or u+w <= t for t,d in voice for u,w in lead)


def test_pre_hook_answers_stay_off_for_chops_written_lines_and_missing_singers():
    p = band("R&B song with a duet")
    assert songcraft.active(p,"vocal_lift")
    for name in ("melody", "chords", "counter"):
        masked=dict(p, edited_parts=[name])
        assert not songcraft.active(masked,"vocal_lift")
        assert E.arrange(masked) == E.arrange(dict(masked,design=dict(p["design"],vocal_lift=0)))
    for mode in ("off", "chop", "hum", "answer"):
        assert not songcraft.available(E.voices.change(p,mode),"vocal_lift")
    for idea in ("R&B with vocals, plain pre-hook", "country song with no vocals in the pre-hook",
                 "R&B with a duet, no melody in the pre-hook", "hard trap with sung hook, drums only in the pre-hook"):
        assert not songcraft.active(band(idea),"vocal_lift")
    assert not songcraft.active(dict(p,density="original"),"vocal_lift")


@pytest.mark.parametrize("idea,mode,seed,bars", [
    ("atmospheric rap with vocal chops", "chop", 5550, 4),
    ("psychedelic trap with sung answers", "answer", 5550, 4),
    ("late night R&B with humming and piano", "hum", 5551, 8),
    ("hard trap beat switch with sung answers", "answer", 5553, 16),
    ("country trap with vocal chops", "chop", 5554, 4),
    ("country beat, hummed melody", "hum", 5552, 12),
])
def test_pre_hook_fills_use_the_rests_between_vocal_accents(idea, mode, seed, bars, tmp_path):
    p = band(idea, seed=seed, bars=bars, root=0, scale="major", humanize=.74, swing=.37)
    assert p["vocal_hook"]["mode"] == mode and p["design"]["accent_phrasing"] == 1
    assert songcraft.active(p, "pre_hook_theme") and not songcraft.available(p, "vocal_lift")
    q = songcraft.change(p, "pre_hook_theme", False)
    old = deepcopy(p)
    del old["design"]["accent_phrasing"]
    assert not songcraft.available(old, "pre_hook_theme")
    assert E.arrange(old) == E.arrange(q)
    assert "melody" in E.performance_changes(p, q)
    assert "melody" in E.performance_changes(old, p)
    before, score = E.arrange(q)[0], E.arrange(p)[0]
    assert {"melody"} <= E.score_changes(before, score) <= {"melody", "chords"}
    spans = list(passages(p))
    for part in ("melody", "chords"):
        def outside(s):
            return [row for row in s[part] if not any(a <= row[0] < b for a,b,_ in spans)]
        assert outside(score) == outside(before)
    assert performance.perform(p, "counter", score["counter"]) == performance.perform(q, "counter", before["counter"])
    for start, end, drop in spans:
        def played(part):
            notes, sw, _ = performance.perform(p, part, score[part])
            return [(drums.apply_swing(t,sw),d) for t,d,*_ in notes if end-32-.4 <= t < end-.4]
        vocal = played("counter")
        assert vocal
        for t, d in played("melody"):
            assert t+d < end-drop+.1
            assert all(min(t+d,u+w)-max(t,u) < .05 for u,w in vocal)
        if p["style"] == "country":
            def fills(s):
                return [row for row in s["melody"] if end-32 <= row[0] < end]
            assert fills(score) == fills(before)
    for part in ("melody", "chords", "counter"):
        assert not songcraft.active(dict(p, edited_parts=[part]), "pre_hook_theme")
    assert not songcraft.active(band(idea+", plain pre-chorus",seed=seed,bars=bars), "pre_hook_theme")
    restored = E.deserialize_plan(E.serializable_plan(p))
    assert E.arrange(restored)[0] == score
    E.write_midi(p, tmp_path/"before.mid")
    E.write_midi(restored, tmp_path/"after.mid")
    assert (tmp_path/"before.mid").read_bytes() == (tmp_path/"after.mid").read_bytes()
