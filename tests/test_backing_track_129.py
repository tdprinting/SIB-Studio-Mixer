"""A melodic guide can step aside for an artist without rewriting the band."""
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core import analysis
from sib_studio.core.beatgen import drums, engine as E, mixing, producer, songcraft, voices


@pytest.mark.parametrize("idea", [
    "late night rap beat with space for my vocals",
    "hard trap with an open hook",
    "psychedelic trap backing track with a beat switch",
    "R&B backing instrumental at 82 bpm with Tape Keys",
    "country ballad for a singer with pedal steel",
    "country train beat with room to sing",
    "leave the chorus open, country rock",
])
def test_guide_can_return_without_changing_the_other_sections_or_the_groove(idea, tmp_path):
    plan = E.make_plan(idea, seed=8193, humanize=.8, swing=.3)
    assert plan["length"] == "auto_song"
    assert songcraft.active(plan, "open_hook") and not voices.used(plan)
    before = deepcopy(plan)
    guide = songcraft.change(plan, "open_hook", False)
    opened, count = E.arrange(plan)
    full, _ = E.arrange(guide)
    assert plan == before and E.sections(plan) == E.sections(guide)
    assert E.song_chords(plan) == E.song_chords(guide)
    assert songcraft.change(guide, "open_hook", True) == plan
    assert E.score_changes(full, opened) <= {"melody", "counter"}
    cursor, held, guide_held = 0, 0, 0
    for role, n, *_ in E.sections(plan):
        for part in ("melody", "counter"):
            def line(score):
                return [row for row in score[part] if cursor <= row[0] < cursor+n*16]
            if role != "Hook":
                assert line(full) == line(opened)
            else:
                if part == "melody":
                    assert line(full)[0][::2] == line(opened)[0][::2]
                held += sum(d for t,d,*_ in line(opened))
                guide_held += sum(d for t,d,*_ in line(full))
        cursor += 16*n
    assert count*16 == cursor and 0 < held < .65*guide_held
    E.save_plan_json(plan, tmp_path/"backing.sibbeat.json")
    restored = E.load_plan_json(tmp_path/"backing.sibbeat.json")
    assert not E.score_changes(E.arrange(restored)[0], opened)
    assert not E.score_changes(E.arrange(songcraft.change(restored, "open_hook", False))[0], full)
    E.write_midi(plan, tmp_path/"backing.mid")
    E.write_midi(guide, tmp_path/"guide.mid")
    E.write_midi(restored, tmp_path/"again.mid")
    assert (tmp_path/"backing.mid").read_bytes() == (tmp_path/"again.mid").read_bytes()
    assert (tmp_path/"backing.mid").read_bytes() != (tmp_path/"guide.mid").read_bytes()
    assert songcraft.active(E.reroll(plan, "drums"), "open_hook")


def test_backing_intent_has_no_effect_on_explicit_singers_solos_or_edited_parts():
    instrumental = E.make_plan("country instrumental", seed=39)
    assert songcraft.available(instrumental,"open_hook") and not songcraft.active(instrumental,"open_hook")
    sung = E.make_plan("country backing track with a sung refrain", seed=43)
    assert voices.active(sung) and not songcraft.available(sung, "open_hook")
    p = E.make_plan("country backing track with an electric guitar solo", seed=62, length="loop8")
    full = E.arrange(songcraft.change(p, "open_hook", False))[0]
    take = E.arrange(p)[0]
    assert any(getattr(take[k],"solos",()) for k in ("melody","counter"))
    for part in ("melody", "counter"):
        solos = getattr(take[part], "solos", ())
        assert [n for n in take[part] if n[0]//16 in solos] == [n for n in full[part] if n[0]//16 in solos]
    p = E.make_plan("late night rap with an open hook", seed=90, length="loop8")
    for q in (dict(p, reference={"bpm":118}),dict(p, sketch={"follow":1}),
              dict(p, instrument_clip={"enabled":True}),dict(p, density="original")):
        assert not songcraft.active(q,"open_hook")
    for part in ("melody","counter"):
        q = E.apply_note_edits(p,{part:[(1,19,66,90),(27,3,72,100)]})
        assert E.pattern_for_editing(q)[part] == q[part]
        assert E.arrange(q)[0][part] == E.arrange(songcraft.change(q, "open_hook",False))[0][part]
    solo = dict(p, custom_sections=[["Hook", 8, 1., ["melody"]]])
    assert E.arrange(solo) == E.arrange(songcraft.change(solo, "open_hook", False))


@pytest.mark.parametrize("humanize", [0., 1.])
def test_late_answer_survives_swing_and_plays_the_notes_in_the_editor(humanize):
    p = E.make_plan("late night rap beat for my vocals", seed=8193, length="auto_song",
                    swing=.45, humanize=humanize)
    p = dict(p, custom_sections=[["Hook", 8, 1., E.PARTS]])
    score, _ = E.arrange(p)
    pattern = E.pattern_for_editing(p)
    for part in ("melody", "counter"):
        assert score[part] == pattern[part]
        played, swing, _ = E.performance.perform(p, part, score[part])
        assert all(d >= .045*p["bpm"]/15 for t,d,*_ in played)
        assert all(drums.apply_swing(a,swing)+d <= drums.apply_swing(b,swing)+.001
                   for (a,d,*_), (b,*_) in pairwise(played))
    assert all(any(16*i+6 <= t < 16*(i+1) for part in ("melody","counter")
                   for t,*_ in score[part]) for i in (3,7))
    guide = songcraft.change(p,"open_hook",False)
    assert producer._features(p)[1] < producer._features(guide)[1]


def test_timing_for_the_moved_answer_protects_the_new_chord_position():
    phrase = [(32,3.,65,90),(35,4.,69,85)]
    low = [(32,6.,41,90),(43,5.,48,82)]
    late = songcraft._pickup(phrase, low, {5,9,0}, 32, .45, 16)
    assert [(t,m) for t,d,m,v in late] == [(41,65),(43,69)]
    assert all(drums.apply_swing(t,.45)+d < end for (t,d,*_),end in zip(late,(43,48)))
    assert songcraft._pickup(phrase, low+[(42,6.,68,80)], {5,9,0}, 32, .45, 16) == []
    late = songcraft._pickup(phrase, low+[(42,6.,68,80)], {5,9,0}, 32, .45, 16, flexible=True)
    assert [(t,m) for t,d,m,v in late] == [(38,65),(40,69)]
    assert late[-1][0]+late[-1][1] < 42
    assert not songcraft._pickup(phrase, low+[(32,16.,68,80)], {5,9,0}, 32, .45, 16, flexible=True)


@pytest.mark.parametrize("idea,seed,bar", [
    ("late night R&B for my own voice", 8198, 7),
    ("R&B backing instrumental at 82 BPM", 8246, 19),
    ("R&B backing instrumental at 82 BPM", 8247, 7),
])
def test_a_sustained_key_can_move_the_last_response_to_an_open_eighth(idea,seed,bar):
    p = E.make_plan(idea, seed=seed, flow="auto", length="auto_song")
    assert songcraft.active(p,"open_hook")
    guide = E.arrange(songcraft.change(p, "open_hook", False))[0]
    score = E.arrange(p)[0]
    def line(notes):
        return [n for n in notes if n[0]//16 == bar]
    assert line(guide["chords"]) == line(score["chords"])
    lead = line(guide["melody"])
    answer = line(score["melody"])
    assert len(lead) == len(answer) == 1 and answer[0][2] == lead[0][2]
    t,d,m,_ = answer[0]
    assert 8 <= t%16 <= 14 and t%2 == 0
    for u,w,k,_ in line(score["chords"]):
        if abs(m-k) in (1,13):
            a = drums.apply_swing(u, drums.swing_for(p))
            assert a+w <= t or t+d <= a


@pytest.mark.parametrize("title", ["Side streets", "Tin roof"])
def test_backing_entrances_keep_the_pickup_and_a_bar_for_the_singer(title):
    from sib_studio.core.beatgen import variation
    spec = next(p for p in E.BEAT_PRESETS if p["name"].endswith(title))
    options = {k: spec[k] for k in ("style", "idea", "mood", "bpm", "flow", "chord_rhythm") if k in spec}
    calls, answers = set(), set()
    for seed in range(6500,6548):
        p = E.make_plan(**options, seed=seed, length="loop8", humanize=.75, swing=.45)
        assert p["design"]["backing_windows"] == 1
        ex = E.arrange(p)[0]
        guide = E.arrange(songcraft.change(p, "open_hook", False))[0]
        assert E.score_changes(guide, ex) <= {"melody", "counter"}
        assert guide["melody"][0][::2] == ex["melody"][0][::2]
        heard = sorted((t,m) for part in ("melody","counter") for t,d,m,v in ex[part] if t<64)
        memory = variation.signature(p)
        assert memory == variation.signature(p, played=ex)
        assert memory["onsets"] == [round(t) for t,m in heard]
        assert memory["contour"] == [m-heard[0][1] for t,m in heard]
        assert p["idea"] not in str(memory)
        calls.add(tuple(t for t,m in heard if t<16))
        answers.add(tuple(t for t,m in heard if t<32))
        stops = [drums.apply_swing(t,drums.swing_for(p))+d for t,d,m,v in ex["melody"] if t<16]
        assert max(stops) <= 10.01
        assert min([t for t,m in heard if t>=16] or [64])-max(stops) >= 15.49
    assert len(calls) >= 13 and len(answers) >= 21


def test_comparison_rates_only_the_phrases_the_backing_player_kept(monkeypatch):
    from sib_studio.core.beatgen import variation
    heard = []
    real_preview = producer._preview
    def preview(p):
        heard.append((p["seed"], p["take"]))
        return real_preview(p)
    monkeypatch.setattr(producer,"_preview",preview)
    choices = producer.shortlist(idea="country radio backing beat", seed=114, length="loop8")
    assert len(heard) == len(set(heard)) == 12+11+10
    songs = [variation.signature(p) for p in choices]
    assert len({tuple(s["onsets"]) for s in songs}) == 3
    assert all(variation.familiarity(s, [s]) > variation.familiarity(s, [other])
               for s in songs for other in songs if other != s)


def test_older_open_hooks_keep_the_first_half_and_late_reply():
    p = E.make_plan("country pop backing track", seed=6502, length="loop8")
    p["design"].pop("backing_windows")
    assert songcraft._overdub_windows(p, E.arrangement.Bar("Loop A", 0, 0, 4, False, False, 1., 16), 0) == (8,9)
    assert songcraft._overdub_windows(p, E.arrangement.Bar("Loop B", 0, 0, 4, False, False, 1., 16), 4) == (6,9)
    assert E.arrange(p) == E.arrange(E.deserialize_plan(E.serializable_plan(p)))


@pytest.mark.parametrize("length", ["loop", "auto_song"])
def test_tracking_mix_before_mastering_is_a_single_headroom_trim_on_the_performance(length, monkeypatch):
    sr = 12000
    p = E.make_plan("psychedelic trap beat for my vocals", seed=519, bpm=146.3, length=length,
                    part_gains={"melody":.77, "fx":1.14}, environment="rain",
                    transitions={"hook_drop_beats":.5})
    if length == "auto_song":
        p["custom_sections"] = [["Verse", 2, .7, E.PARTS], ["Hook", 4, 1., E.PARTS]]
    p["mixer"] = {"muted":["counter"], "solo":[]}
    sps = 15/p["bpm"]
    units = E.render_units(p, sr)
    n = len(units["bass"])
    fx = mixing.transition_track(p,E.sections(p),sps,n,sr)
    original = {k:a.copy() for k,a in units.items()}
    original_fx = fx.copy()
    summed = sum(a * p["gains"][k] for k,a in units.items() if k != "counter") + fx*1.14
    pre = mixing.finish_length(mixing.apply_section_sweeps(summed,sr,p,E.sections(p),sps),
                               sr,p,E.sections(p),sps)
    monkeypatch.setattr(mixing, "master", lambda *a,**k: pytest.fail("Tracking needs the pre-master."))
    print_mix = E.recording_mix(p,units,fx,sr)
    trim = min(1.,10**((-6.01-analysis.true_peak_db(pre,sr))/20))
    np.testing.assert_allclose(print_mix,pre*trim,atol=1.e-6)
    assert analysis.true_peak_db(print_mix,sr) <= -6
    if length == "auto_song":
        assert not print_mix[round(30*sps*sr):round(32*sps*sr)].any()
    for rate in (8000,16000):
        take = E.recording_mix(p,units,fx,sr,output_sr=rate)
        assert analysis.true_peak_db(take,rate) <= -6
        if length == "loop":
            assert len(take) == round(64*sps*rate)
    for k in original:
        np.testing.assert_array_equal(original[k],units[k])
    np.testing.assert_array_equal(fx,original_fx)
    quiet = dict(p,gains=dict(p["gains"],melody=.005))
    solo = E.recording_mix(quiet, units, fx, sr, mutes=set(units)-{"melody"}|{"fx"})
    ref = mixing.apply_section_sweeps(units["melody"]*.005,sr,quiet,E.sections(p),sps)
    np.testing.assert_array_equal(solo,mixing.finish_length(ref,sr,quiet,E.sections(p),sps))
