"""Returning accompaniments keep the chart, opening cue and the other players."""
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    compare, drums, engine as E, fretboard, guitar, hook_comp, performance, songcraft,
)


def song(idea, seed=6600, **settings):
    return E.make_plan(idea, seed=seed, length="auto_song", flow="auto", **settings)


def passages(plan):
    start = 0
    for role, count, _, parts in E.sections(plan):
        if role == "Hook" and "chords" in parts:
            yield range(start, start+count)
        start += count


def local(track, bar):
    return [(t % 16, d, m, v) for t,d,m,v in track if t//16 == bar]


@pytest.mark.parametrize("idea,seed", [
    ("country instrumental", 6600),
    ("country backing track, 4 bar choruses", 6600),
    ("country instrumental with banjo and train beat", 6600),
    ("country ballad with a duet", 6600),
    ("R&B instrumental with fingerpicked nylon guitar", 6605),
    ("atmospheric rap instrumental", 6600),
    ("hard trap beat", 6600),
    ("psychedelic trap beat switch", 6600),
    ("late night rap with strings", 6603),
])
def test_only_the_answer_changes_and_all_musicians_recall_their_parts(idea, seed, tmp_path):
    p = song(idea, seed)
    original = deepcopy(p)
    assert songcraft.active(p, "hook_comp")
    steady = songcraft.change(p, "hook_comp", False)
    assert songcraft.change(steady, "hook_comp", True) == p
    before, after = (E.arrange(plan)[0] for plan in (steady, p))
    assert E.score_changes(before, after) == {"chords"}
    assert E.song_chords(steady) == E.song_chords(p)
    first, *returns = passages(p)
    changes = hook_comp.answers(p, E.sections(p))
    assert returns and changes and not set(first).intersection(changes)
    assert all(not set(r[:2]).intersection(changes) for r in returns)
    a, b = before["chords"], after["chords"]
    assert [x for x in a if x[0]//16 not in changes] == [x for x in b if x[0]//16 not in changes]
    assert any(local(a, i) != local(b, i) for i in returns[-1])
    for i in changes:
        left, right = local(a, i), local(b, i)
        assert {n[2] for n in left} == {n[2] for n in right}
        assert all(0 <= t < t+d <= 16.0001 and 0 < v <= 127 for t,d,m,v in right)
    path = tmp_path/"Return.sibbeat.json"
    E.save_plan_json(p, path)
    recalled = E.load_plan_json(path)
    assert songcraft.active(recalled, "hook_comp")
    assert not E.score_changes(after, E.arrange(recalled)[0])
    assert original == p


@pytest.mark.parametrize("request_text", [
    "country instrumental, no chords in the first hook",
    "country instrumental, no chords in the second chorus",
    "country instrumental, no chords in the final chorus",
])
def test_the_first_audible_hook_is_the_reference(request_text):
    p = song(request_text)
    first, last = passages(p)
    changed = hook_comp.answers(p, E.sections(p))
    assert set(changed) == {i for i in last if (i-last.start) % 4 >= 2}
    assert not set(changed).intersection(first)
    s = E.arrange(p)[0]
    other = E.arrange(songcraft.change(p, "hook_comp", False))[0]
    assert all(local(s["chords"], i) == local(other["chords"], i) for i in first)


@pytest.mark.parametrize("text", [
    "country instrumental, no hook accompaniment variations",
    "country instrumental, same chorus picking",
    "country instrumental, repeat the chorus backing",
    "country instrumental, without chord rhythm variations",
])
def test_a_plain_return_can_be_changed_and_restored(text):
    p = song(text)
    assert songcraft.available(p, "hook_comp") and "hook_comp" not in p["design"]
    q = songcraft.change(p, "hook_comp", True)
    assert E.score_changes(E.arrange(p)[0], E.arrange(q)[0]) == {"chords"}
    assert songcraft.change(q, "hook_comp", False) == p


def test_explicit_patterns_imports_earlier_songs_and_manually_written_chords_own_the_performance():
    p = song("country instrumental")
    pattern = [["Hook", 8, 1., E.PARTS], ["Hook", 8, 1., E.PARTS]]
    legacy = dict(p, design={k:v for k,v in p["design"].items() if k != "comp_phrasing"})
    for source in (legacy, dict(p, length="loop8"), dict(p, custom_sections=pattern),
                   song("country instrumental", progression="country_classic"),
                   song("country instrumental", progression=[0, 3, 4, 0]),
                   song("country instrumental", chord_rhythm="arp"),
                   song("country instrumental", chord_qualities=["7th"]*4),
                   song("country shuffle instrumental"), song("country radio instrumental"),
                   dict(p, sketch={"follow":True}), dict(p, reference={"bpm":100}),
                   dict(p, instrument_clip={"enabled":True}), guitar.change(p, "mode", "written"),
                   E.apply_note_edits(p, {"chords":p["chords"]})):
        assert not songcraft.active(source, "hook_comp")
        assert not songcraft.available(source, "hook_comp")
    assert E.performance_changes(p, legacy) == {"chords"}
    assert E.arrange(legacy) == E.arrange(dict(legacy, design=dict(legacy["design"], hook_comp=0)))
    for edit in ("melody", "counter"):
        q = E.apply_note_edits(p, {edit:p[edit]})
        assert songcraft.active(q, "hook_comp")
        assert E.score_changes(E.arrange(q)[0], E.arrange(songcraft.change(q, "hook_comp", False))[0]) == {"chords"}


@pytest.mark.parametrize("idea", [
    "country instrumentals with acoustic guitar", "country with banjo and train drums",
    "atmospheric rap instrumental", "R&B instrumental with fingerpicked nylon guitar",
])
def test_fingers_stay_on_the_same_frets_and_never_restrike_a_ringing_string(idea):
    p = song(idea, humanize=.88, swing=.42)
    q = songcraft.change(p, "hook_comp", False)
    a, b = (E.arrange(plan)[0]["chords"] for plan in (q, p))
    def grip(seq, bar):
        return {(m, seq.fingers[t,m]) for t,d,m,v in seq if t//16 == bar}
    assert a.fingers != b.fingers
    for i in hook_comp.answers(p, E.sections(p)):
        assert grip(a,i) == grip(b,i)
        assert all(0 <= m-fretboard.TUNING[string] <= 18 for m,string in grip(b,i))
        if p["style"] == "country":
            def pulse(seq):
                return {(round(t), m) for t,d,m,v in local(seq,i) if round(t) % 4 == 0}
            assert pulse(a) == pulse(b)
    heard, _, _ = performance.perform(p, "chords", b)
    for string in range(6):
        notes = [(t,d) for t,d,m,v,touch in heard if touch.string == string]
        assert all(t+d <= u+.001 for (t,d),(u,_) in pairwise(notes))


def test_a_skipped_nylon_upstroke_cannot_move_the_outro_or_its_damper():
    spec = next(r for r in E.BEAT_PRESETS if r["name"].endswith("Low beams"))
    p = song(spec["idea"], 6605, root=10, scale="minor", bpm=spec["bpm"],
             humanize=spec["humanize"]/100, swing=spec["swing"]/100, style=spec["style"])
    q = songcraft.change(p, "hook_comp", False)
    last = list(passages(p))[-1]
    parts = [E.arrange(plan)[0]["chords"] for plan in (p,q)]
    assert local(parts[0], last[-1]) != local(parts[1], last[-1])
    assert local(parts[0], last.stop) == local(parts[1], last.stop)
    a,b = ([n for n in performance.perform(plan, "chords", notes)[0] if n[0] >= last.stop*16-.3]
           for plan,notes in zip((p,q), parts))
    assert a and a == b


def test_upper_bow_enters_against_a_held_lower_bow_without_moving_the_guide():
    p = song("hard trap beat", 6603)
    old = songcraft.change(p, "hook_comp", False)
    a,b = (E.arrange(q)[0]["chords"] for q in (old,p))
    assert p["sounds"]["chords"] == "live:strings"
    moved = 0
    for i in hook_comp.answers(p, E.sections(p)):
        before, now = local(a,i), local(b,i)
        if before != now:
            assert len(before) == len(now) == 2
            assert before[0] == now[0] and before[1][2:] == now[1][2:]
            assert now[1][1] >= 4 and abs(before[1][0]-now[1][0]) >= 2
            assert sum(now[1][:2]) == pytest.approx(sum(before[1][:2]))
            moved += 1
    assert moved


@pytest.mark.parametrize("text", [
    "country rock instrumental with an electric guitar solo and steel-string guitar",
    "country song with a pedal steel solo and piano chords",
    "hard trap beat with clean guitar solo and piano chords",
])
def test_a_four_bar_guitar_break_inside_the_final_chorus_keeps_its_backing(text):
    p = E.make_plan(text, seed=6603, length="short", flow="auto")
    a, b = (E.arrange(plan)[0] for plan in (p, songcraft.change(p, "hook_comp", False)))
    last = list(passages(p))[-1]
    solo = a[E.solo_part(p)].solos
    assert solo == set(last[-4:]) and solo.intersection(hook_comp.answers(p, E.sections(p)))
    assert E.score_changes(a, b) == {"chords"}
    assert all(local(a["chords"], i) == local(b["chords"], i) for i in solo)
    assert any(local(a["chords"], i) != local(b["chords"], i) for i in last[:4])


@pytest.mark.parametrize("text", ["country instrumental", "psychedelic trap beat switch"])
@pytest.mark.parametrize("enabled", [False, True])
def test_each_reroll_keeps_the_choice_and_plays_the_return_on_the_new_chart(text, enabled):
    p = songcraft.change(song(text), "hook_comp", enabled)
    first = deepcopy(p)
    for k, part in enumerate(E.PARTS):
        q = E._reroll(p, part, None, 456781+k)
        assert songcraft.active(q, "hook_comp") == enabled
        assert q["arrangement_seed"] == p["arrangement_seed"]
        if part != "chords":
            assert E.song_chords(q) == E.song_chords(p)
        other = songcraft.change(q, "hook_comp", not enabled)
        a, b = (E.arrange(v)[0] for v in (q, other))
        assert E.score_changes(a, b) == {"chords"}
        keep = E.reusable_units(q, other, a, b, [], {bus: object() for bus in E.PARTS})
        assert set(keep) == set(E.PARTS)-{"chords"}
        assert E.song_chords(q) == E.song_chords(other)
        if part == "bass":
            notes = E.arrange(p)[0]["chords"]
            assert performance.perform(p, "chords", notes) == performance.perform(q, "chords", a["chords"])
    assert p == first


@pytest.mark.parametrize("idea", ["country instrumental", "hard trap beat", "psychedelic trap beat switch"])
def test_midi_and_the_last_audition_follow_the_same_return(idea, monkeypatch, tmp_path):
    p = song(idea, humanize=.72, swing=.31)
    q = songcraft.change(p, "hook_comp", False)
    takes = E.arrange(p)[0]["chords"]
    original = E._track
    captured = {}
    def track(label, msgs, program, **kwargs):
        captured[label] = msgs
        return original(label, msgs, program, **kwargs)
    monkeypatch.setattr(E, "_track", track)
    E.write_midi(p, tmp_path/"Returns.mid")
    parts = performance.players(p, "chords", takes)
    for j,(_, _, notes, sw, _) in enumerate(parts):
        label, channel = ("switch chords", 5) if j else ("chords", 1)
        played = [(t, msg[1], msg[2]) for t,_,msg in captured[label] if msg[0] == 0x90+channel]
        assert played == [(int(120*drums.apply_swing(t, sw)), m, v) for t,d,m,v,*_ in notes]
    region = compare.passages(p)["Final hook ending"]
    live, events = E.render_raw(p, 12000, parts=["chords"], region=region)
    steady = E.render_raw(q, 12000, parts=["chords"], region=region)[0]
    assert np.max(abs(live["chords"]-steady["chords"])) > .001
    start = region[0]
    assert events["chords"] == [(round(t-start,5),d,m,v) for t,d,m,v in takes if start <= t < start+64]
