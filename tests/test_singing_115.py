from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import engine as E, singing, voices, performance, producer


def plan(seed=1013, bpm=78, length="auto_song"):
    preset = next(p for p in E.BEAT_PRESETS if "No reply" in p["name"])
    return E.make_plan(idea=preset["idea"], style=preset["style"], mood="dark", bpm=bpm,
                       root=6, scale="minor", seed=seed, length=length, direction="night")


@pytest.mark.parametrize("text,mode", [
    ("singer doing fast runs", "runs"), ("girl singing with harmonies", "harmony"),
    ("natural runs, harmonies and vocal chops", "ensemble"),
    ("vocal runs and chops", "ensemble"), ("chopped vocals", "chop"),
    ("no background vocals or vocal runs", None), ("guitar runs and piano chops", None),
])
def test_requests(text, mode):
    assert voices.request(text) == mode


def test_bank_contains_four_recorded_singers():
    data = singing._index()
    assert data["license"] == "CC-BY-4.0"
    assert data["url"].endswith("1442513/files/VocalSet1-2.zip")
    assert {v["wav"].split("_")[0] for v in data["recordings"].values()} == {"f2","f3","f5","f8"}
    for name, rec in data["recordings"].items():
        wave, rate, pitch = singing._recording(name)
        assert rate == 44100 and wave.ndim == 1
        assert .03 < np.std(wave) < .2 and np.max(abs(wave)) < 1
        assert len(rec["sha256"]) == 64
        if name not in ("breath","inhale"):
            assert 57 < min(pitch) <= max(pitch) < 77


def test_no_reply_flags_replay_and_separate_lines(tmp_path):
    p = plan()
    assert p["vocal_hook"]["mode"] == "ensemble" and singing.modern(p)
    before = deepcopy(p)
    score = E.arrange(p)[0]["counter"]
    assert {"lead","cut"} < set(score.roles.values())
    by_time = {}
    for t,d,m,v in score:
        assert 0 < d <= 16 and 0 < v <= 127
        by_time.setdefault(t, []).append((score.roles[t,m],m))
    for same in by_time.values():
        if len(same)>1:
            lead = next(m for role,m in same if role == "lead")
            assert all(abs(m-lead) in (3,4,5,7,8,9) for role,m in same if role!="lead")
    E.save_plan_json(p,tmp_path/"take.json")
    q = E.load_plan_json(tmp_path/"take.json")
    other = E.arrange(q)[0]["counter"]
    assert score == other and score.roles == other.roles
    for label,r in (("one",p),("two",q)):
        E.write_midi(r, tmp_path/(label+".mid"))
    assert (tmp_path/"one.mid").read_bytes() == (tmp_path/"two.mid").read_bytes()
    assert before == p
    assert producer.change_instruments(q,"acoustic")["vocal_hook"]["mode"]=="ensemble"


@pytest.mark.parametrize("mode", ["runs","harmony","ensemble","hum","answer","chop"])
def test_audio_preview_mode_and_replay(mode):
    orig = plan(length="loop")
    p = voices.change(orig,mode)
    score = E.arrange(p)[0]["counter"]
    roles = set(score.roles.values())
    if mode in ("runs","answer","hum"):
        assert roles == {"lead"}
    if mode=="chop":
        assert roles == {"cut"}
    if mode in ("harmony","ensemble"):
        assert roles.intersection({"high","low"})
    assert ("cut" in roles) == (mode in ("ensemble","chop"))
    first = E.render_raw(p,16000,parts=["counter"])[0]["counter"]
    second = E.render_raw(p,16000,parts=["counter"])[0]["counter"]
    np.testing.assert_array_equal(first,second)
    assert first.shape == (int((64*15/p['bpm']+2.5)*16000),2)
    assert np.isfinite(first).all() and .003 < np.std(first) < .25
    assert voices.change(p,"off")==voices.change(orig,"off")


def test_connected_run_across_a_single_breath_and_short_release():
    notes = [(0,1.5,69,90,"lead"),(1.5,.77,68,86,"lead"),(2.27,3,66,84,"lead")]
    assert list(singing._phrases(notes, .19)) == [notes]
    rendered = singing._vowel(notes, .19, 44100, "round")
    assert abs(rendered[0])+abs(rendered[-1]) < 1e-6
    for t in (1.5,2.27):
        i=round(t*.19*44100)
        assert np.std(rendered[i-441:i+441]) > .01
    assert len(list(singing._phrases([(*n[:4],"cut") for n in notes],.19))) == 3


def test_manual_roll_replaces_automatic_decorations_and_custom_rests():
    p = plan()
    p.update(edited_parts=["counter"], counter=[(1.,3.,70,92),(5.,2.,63,85)],
             custom_sections=[["Hook",1,1.,["counter"]],["Bridge",4,.5,["chords"]]])
    score = E.arrange(p)[0]["counter"]
    assert score == p["counter"] and set(score.roles.values()) == {"lead"}
    with pytest.raises(ValueError):
        voices.change(p,"off")
    assert np.all(E.render_raw(p,16000,parts=["counter"])[0]["counter"][50000:] == 0)


def test_rhythm_and_pitch_choices_vary_with_seed_and_tempo():
    signatures=set()
    for i in range(24):
        p = plan(i, 68+i*4)
        assert voices.active(p)
        signatures.add(tuple((round(t),m) for t,d,m,v in p["counter"]))
        for t,d,m,v in p["counter"]:
            assert 0 < d and t % 16+d <= 16.00001 and 56 <= m <= 78
        take = performance.perform(p,"counter",E.arrange(p)[0]["counter"])[0]
        assert all(t>=0 and d>0 for t,d,*_ in take)
    assert len(signatures) >= 17


def test_prior_blue_hour_uses_the_original_player(tmp_path):
    path = Path(__file__).resolve().parents[1]/"docs/audio/Studio 1.14/Blue Hour.sibbeat.json"
    p = E.load_plan_json(path)
    assert voices.active(p) and not singing.modern(p)
    E.write_midi(p,tmp_path/"prior.mid")
    assert (tmp_path/"prior.mid").read_bytes() == path.with_name("Blue Hour.mid").read_bytes()
