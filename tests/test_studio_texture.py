"""An audio comparison must keep the same score, instruments and section boundaries."""
from copy import deepcopy
from itertools import pairwise
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, production, session, texture


@pytest.mark.parametrize("key,spec", production.DIRECTIONS.items())
def test_same_take_switches_sound_only(key,spec,tmp_path):
    plan = E.make_plan(spec.name,seed=21,length="loop")
    snapshot = deepcopy(plan)
    assert texture.active(plan)["route"]==key
    off = E.set_texture(plan,False)
    assert plan==snapshot and not texture.active(off)
    copy = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(off))))
    assert E.arrange(plan)==E.arrange(copy)==E.arrange(off)
    assert not texture.active(copy)
    E.write_midi(plan,tmp_path/"before.mid")
    E.write_midi(copy,tmp_path/"after.mid")
    assert (tmp_path/"before.mid").read_bytes()==(tmp_path/"after.mid").read_bytes()
    score,_ = E.arrange(plan)
    assert not E.reusable_units(plan,off,score,score,[],dict(drums=object()))
    assert E.set_texture(copy,True)["treatment"]==plan["treatment"]


def test_print_and_reuse_without_mutating_dry_stems():
    p=E.make_plan("beat switch, guitar and pizzicato strings, 148 bpm",seed=9,length="loop")
    sr=16000
    raw,ev=E.render_raw(p,sr)
    orig=raw["chords"].copy()
    with np.errstate(invalid="raise"):
        units=E.process_stems(p,raw,ev,sr,15/p["bpm"],apply_user_gains=False)
        new=E.process_stems(p,raw,ev,sr,15/p["bpm"],apply_user_gains=False,reuse=units)
        m=E.master_from_processed(p,new,None,sr,15/p["bpm"])
    np.testing.assert_array_equal(orig,raw["chords"])
    assert all(units[k] is new[k] for k in units)
    assert np.isfinite(m).all() and .05<np.max(abs(m))<1
    assert len(m)==round(64*15*sr/p["bpm"])
    off=E.set_texture(p,False)
    dry,ev2=E.render_raw(off,sr)
    assert ev2==ev
    np.testing.assert_array_equal(orig,dry["chords"])
    assert not np.array_equal(raw["drums"]["kick"],dry["drums"]["kick"])
    assert not np.array_equal(raw["bass"],dry["bass"])
    saved=E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p))))
    np.testing.assert_array_equal(E.render_raw(saved,sr,parts=["bass"])[0]["bass"],raw["bass"])


def test_tails_silence_and_stereo_are_stable():
    p=E.make_plan("slow burn",seed=14,sounds={"chords":"live:pizz"})
    x=np.zeros((48000,2),np.float32)
    assert not np.any(texture.print_part(x,16000,p,"chords"))
    x[150:2400,:]=np.sin(np.arange(2250)*.133)[:,None]
    y=texture.print_part(x,16000,p,"chords")
    assert np.isfinite(y).all() and np.max(abs(y[2500:5000]))>.005
    assert np.max(abs(y[:,0]-y[:,1]))>.005 and not x[2400:].any()
    assert texture.print_part(x,16000,E.set_texture(p,False),"chords") is x
    np.testing.assert_array_equal(y,texture.print_part(x,16000,p,"chords"))


def test_acoustic_kicks_remain_sample_only_and_sources_are_immutable():
    p=E.make_plan("rapid fire",seed=112,palette="acoustic")
    assert p["sounds"]["bass"].startswith("live:")
    sr=22050
    kick=session.hit("drill","kick",110,sr,{}, {})
    orig=kick.copy()
    recorded=texture.hit(kick,"kick",sr,p["treatment"],1,{},True)
    layered=texture.hit(kick,"kick",sr,p["treatment"],1,{},False)
    np.testing.assert_array_equal(kick,orig)
    assert len(recorded)<len(kick) and not np.array_equal(layered,recorded)
    np.testing.assert_allclose(recorded[:300],kick[:300]*np.exp(-np.arange(300)*9/sr),atol=1e-6)


def test_vocal_space_and_manual_override():
    p=E.make_plan("Travis Scott beat switch",seed=56,progression=[0,3,4,0])
    assert p["progression"]==[0,3,4,0]
    ev,_=E.arrange(p)
    offset=0
    for role,n,_,parts in E.sections(p):
        if role=="Verse":
            assert "melody_soft" in parts
            count=sum(offset<=s<offset+16*n for s,*_ in ev["melody"])
            assert 0<count<2*n
        offset+=16*n
    for a,b in pairwise(ev["melody"]):
        assert a[0]+a[1]<=b[0]+.001
    q=dict(p,custom_sections=[["Verse",8,.7,["drums","bass"]]])
    assert not E.arrange(q)[0]["melody"]
    ref=E.make_plan("beat switch",reference={"kit":True,"bpm":131},seed=1)
    assert ref["sounds"]["drums"]=="kit:ref" and not texture.active(ref)
    legacy=dict(p)
    legacy.pop("treatment")
    assert not texture.active(legacy)
    with pytest.raises(ValueError):
        E.set_texture(legacy,True)
