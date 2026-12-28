"""Instrument arrangements, acoustic playing and the two recording paths."""
from dataclasses import replace
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, instrument as I, producer, sketching


def thirds():
    """Paired keys with a different balance for the upper and lower note."""
    sr = 22050
    buf = np.zeros(9*sr)
    buf[1000:1300] = .004*np.sin(.1*np.arange(300))
    for bar in range(4):
        note = 65+2*(bar%2)
        for step in [0,6,10,12,14]:
            start=round((.45+bar*2+step*.125)*sr)
            t=np.arange(round(.223*sr))/sr
            def tone(m):
                phase = t*2*np.pi*440*2**((m-69)/12)
                return np.sin(phase)+.47*np.sin(2*phase)
            sound = (tone(note)+(.5 if not bar%2 else 1.8)*tone(note+4))
            buf[start:start+len(t)] += sound*np.exp(-4*t)*np.minimum(1,t*170)
    return I.analyze(buf,sr)


def test_independent_thirds_and_repeated_attack_grid():
    take=thirds()
    s=I.build(take,bars=4,player="live:stage73")
    assert [m for _,_,m,_ in s.melody]==([65]*5+[67]*5)*2
    assert dict(s.doubles)=={t:m+4 for t,d,m,v in s.melody}
    assert [s for s,*_ in s.melody]==[b*16+i for b in range(4) for i in (0,6,10,12,14)]
    root,mode=sketching.key_for(s)
    assert {5,9,7,11} <= set(E.T.scale_notes(root,mode))
    for style in ("country","boombap","rnb","trap"):
        p=E.make_plan(style=style, sketch=s, seed=3)
        assert p["length"]=="auto_song" and p["sounds"]["melody"]=="live:stage73"
        assert "instrument_clip" not in p and "audio" not in json.dumps(E.serializable_plan(p))
        ev,_=E.arrange(dict(p,length="loop",custom_sections=None))
        for t,d,m,v in s.melody:
            assert {key for step,_,key,_ in ev["melody"] if step==t}=={m,m+4}
        assert all({m%12,(m+4)%12} <= {n%12 for n in E.T.chord(root,mode,p["progression"][int(t//16)])}
                   for t,d,m,v in s.melody)


def test_clip_audio_processing_is_reversible_and_legacy_is_dry():
    s=I.build(thirds(),bars=4,keep=True)
    assert s.recording["cleanup"]==1 and not s.player
    previous=dict(s.recording)
    previous.pop("cleanup")
    dry=replace(s,recording=previous)
    off=replace(s,recording=dict(s.recording,cleanup=0))
    a=sketching.guide(s)[0]
    b=sketching.guide(dry)[0]
    assert np.std(a-b)>.001 and np.isfinite(a).all()
    np.testing.assert_array_equal(b,sketching.guide(off)[0])
    assert E.make_plan(style="country",sketch=s,seed=10)["length"]=="auto_song"
    assert s.recording["audio"]==off.recording["audio"]


def test_arranger_respects_explicit_controls_and_melody_edits():
    s=I.build(thirds(),bars=4,player="live:twang")
    options=dict(style="country",seed=7,sketch=s,progression=[3,4,3,4],
                 root=0,scale="major",length="loop",sounds={"melody":"live:grand"})
    p=E.make_plan(**options)
    assert p["sounds"]["melody"]=="live:grand" and p["length"]=="loop"
    assert p["progression"]==[3,4,3,4] and p["fixed_harmony"]
    manual=dict(p,edited_parts=["melody"],melody=[(0,3,73,88)])
    assert E.arrange(manual)[0]["melody"]==manual["melody"]
    choices=producer.shortlist(**options)
    assert all([n[:3] for n in q["melody"]]==[n[:3] for n in p["melody"]] for q in choices)
    assert not E.reroll(p,"melody")["sketch"]["follow"]


@pytest.mark.parametrize("text,mode",[("slow dance","brushes"),("highway","highway"),
                                      ("train beat","train"),("back porch","porch")])
def test_country_phrasing_and_backbeat(text,mode):
    p=E.make_plan(text,style="country",seed=62,bpm=116,length="auto_song",root=0,scale="major")
    assert p["playing"]["country"]==mode
    score,bars=E.arrange(p)
    loaded=E.deserialize_plan(E.serializable_plan(p))
    assert E.arrange(loaded)[0]==score
    assert all(0<=t<t+d<=16*bars+.0001 for t,d,*_ in score["bass"])
    assert all(v<87 for t,voice,v in score["drums"] if voice=="snare")
    assert {0,8} <= {t for t,v,w in E.arrange(dict(p,length="loop"))[0]["drums"] if v=="kick"}
    assert any(t%16 in (12,14) for t,*_ in score["bass"])
    kicks={t for t,voice,_ in score["drums"] if voice=="kick"}
    assert {t for t,*_ in score["bass"]}<=kicks
    assert not any(v in ("htom","ltom") for t,v,w in E.arrange(E.set_rhythm(p,"fills","off"))[0]["drums"])
    assert all(0<d and 1<=vel<=127 for _,d,m,vel in p["melody"])
