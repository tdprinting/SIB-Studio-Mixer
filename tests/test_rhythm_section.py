"""Regression checks for the shared kick, bass, fill and section score."""
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import drums, engine as E, mixing, production, session


@pytest.mark.parametrize("text,key", [
    ("Drake, dark and moody", "night"), ("Drake island", "coast"),
    ("Travis Scott with dreamy guitar", "haze"), ("Travis Scott hard", "switch"),
    ("Joyner Lucas, emotional", "story"), ("Joyner Lucas, fast", "pressure"),
])
def test_profile_steers_song_and_honors_overrides(text, key):
    spec = production.DIRECTIONS[key]
    p = E.make_plan(text, seed=22)
    assert p["direction"] == key and p["style"] == spec.style
    assert spec.tempos[0] <= p["bpm"] <= spec.tempos[1]
    assert p["length"] == "auto_song"
    assert {"Intro","Verse","Hook","Outro"} <= {x[0] for x in E.sections(p)}
    assert p["transitions"]["bridge_tape_stop"] == (key=="switch")
    q = E.make_plan(spec.name + " 4 bar loop with kalimba at 117 bpm", seed=10,
                    sounds={"drums":"kit:rnb"}, transitions={"bridge_tape_stop":False})
    assert q["direction"] == key and q["length"] == "loop" and q["bpm"] == 117
    assert q["sounds"]["drums"] == "kit:rnb" and q["sounds"]["melody"] == "live:kalimba"
    assert not q["transitions"]["bridge_tape_stop"]


@pytest.mark.parametrize("style", drums.STYLES)
def test_lock_onsets_and_room_for_swing(style):
    p = E.make_plan(style=style, length="auto_song", seed=76, swing=.33)
    score,_ = E.arrange(E.set_rhythm(p, "bass", "lock"))
    cursor = 0
    for name, bars, _, parts in E.sections(p):
        end = cursor + bars*16
        if {"bass","drums"} <= parts:
            kicks = [t for t,v,_ in score["drums"] if v=="kick" and cursor<=t<end]
            assert kicks == [t for t,*_ in score["bass"] if cursor<=t<end]
        cursor = end
    assert score["bass"]
    for (t,d,*_), (next_t,*_) in pairwise(score["bass"]):
        assert d > 0
        assert drums.apply_swing(t,.33)+d <= drums.apply_swing(next_t,.33)+.0001
    assert all(0<=t<cursor and 0<v<=127 for t,_,v in score["drums"])


def test_custom_drop_and_fill_modes():
    p = E.make_plan("story verse", seed=11, transitions={"hook_drop_beats":2.5},
                    custom_sections=[["Verse",7,.75,["drums","bass"]],["Hook",8,1.,["drums","bass"]]])
    versions = []
    for setting in ("off","less","auto","more"):
        ev,_ = E.arrange(E.set_rhythm(p,"fills",setting))
        assert not any(102<=t<112 for t,*_ in ev["drums"]+ev["bass"])
        assert all(t+d<=102 for t,d,*_ in ev["bass"] if t<112)
        versions.append(tuple((t,v) for t,v,_ in ev["drums"]))
    assert len(set(versions))==4
    assert not any(v in ("htom","ltom") for t,v in versions[0])


def test_editing_rest_reroll_and_recall(tmp_path):
    p = E.make_plan("after hours, 4 bar loop", seed=17)
    q = E.set_rhythm(E.set_rhythm(p,"fills","more"),"bass","bounce")
    ev,_ = E.arrange(q)
    assert p["rhythm"]["bass"]=="auto" and q["melody"]==p["melody"]
    assert ev["bass"]!=E.arrange(E.set_rhythm(q,"bass","space"))[0]["bass"]
    assert E.pattern_for_editing(q)["bass"]==ev["bass"]
    E.save_plan_json(q,tmp_path/"groove.json")
    r = E.load_plan_json(tmp_path/"groove.json")
    assert E.arrange(r)==E.arrange(q)
    for x,path in [(q,"take.mid"),(r,"saved.mid")]:
        E.write_midi(x,tmp_path/path)
    assert (tmp_path/"take.mid").read_bytes()==(tmp_path/"saved.mid").read_bytes()
    blank = drums.events_to_grid_bars([],4)
    rest = E.apply_drum_grid_bars(q,blank)
    for v in (rest, E.reroll(rest,"bass"), E.reroll(rest,"chords")):
        assert not E.arrange(v)[0]["bass"]
    with pytest.raises(ValueError):
        E.set_rhythm(rest,"fills","auto")
    custom = dict(p,edited_parts=["bass"],bass=[(3,2,33,94,None)])
    assert E.arrange(E.apply_drum_grid_bars(custom,blank))[0]["bass"]==custom["bass"]


@pytest.mark.parametrize("voice", ["live:clean", "synth:bell"])
def test_repeated_edits_do_not_attenuate_cached_melody(voice):
    p = E.make_plan("4 bar loop", seed=20, sounds={"melody":voice}, vocal_pocket=True)
    sr = 16000
    raw = {"melody":np.random.default_rng(7).normal(0,.05,(sr,2)).astype(np.float32)}
    args = (p,raw,{"drums":[]},sr,15/p["bpm"])
    units = E.process_stems(*args,apply_user_gains=False)
    original = units["melody"].copy()
    for _ in range(4):
        units=E.process_stems(*args,apply_user_gains=False,reuse=units)
    np.testing.assert_array_equal(units["melody"],original)


def test_switch_changes_backbeat_and_swell_is_finite():
    p = E.make_plan("beat switch", seed=4, bpm=148)
    ev,_ = E.arrange(p)
    bar=0
    accents=[]
    for name,size,_,_ in E.sections(p):
        if name=="Verse":
            accents.append({round(t%16) for t,v,w in ev["drums"] if
                            bar*16<=t<(bar+2)*16 and v in ("rim","snare","clap") and w>=70})
        bar+=size
    assert 8 in accents[0] and {4,12} <= accents[1] and 8 not in accents[1]
    p["custom_sections"]=[["Intro",1,.5,[]],["Hook",1,1.,["melody"]]]
    sr=22050
    start=round(sr*240/p["bpm"])
    a=np.zeros((start*2,2),np.float32)
    a[start:]=np.random.default_rng(2).normal(0,.08,(start,2))
    with np.errstate(invalid="raise"):
        wet=mixing._section_color(a,sr,p,"melody")
    assert np.isfinite(wet).all() and np.max(np.abs(wet[:start]))>.001


@pytest.mark.parametrize("name", ["kalimba","balafon","trumpet","pizz"])
def test_new_players_and_alternate_hits(name):
    x=session.play(name,[(0,65,94,.35,None),(.5,62,72,.35,None)],22050,22050,expressive=True)
    assert np.isfinite(x).all() and np.max(np.abs(x))>.01
    for genre in ("rnb","lofi","trap"):
        for hit in ("htom","ltom","ride","pedal","cabasa","deadpluck"):
            y=session.hit(genre,hit,104,22050,{},{})
            assert y is not None and np.isfinite(y).all() and np.max(np.abs(y))>.01
