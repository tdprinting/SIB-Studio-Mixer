from copy import deepcopy
from itertools import pairwise
import json

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import (arrangement, compare, engine as E, motion, producer,
                                     sketching, variation, voices)


def night(seed=318873538):
    return E.make_plan("full space trap song with clean guitar and fingerpicked nylon",
                       style="melodic_trap",seed=seed,length="auto_song",bpm=144)


@pytest.mark.parametrize("style",["trap","melodic_trap","boombap","westcoast","country"])
def test_eight_orders_keep_the_take(style):
    plan=E.make_plan(style=style,bpm=144,length="auto_song",seed=33)
    original=deepcopy(plan)
    orders=set()
    for name in arrangement.STRUCTURES:
        variant=producer.restructure(plan,name)
        assert variant["design"]["structure"]==name
        assert dict(variant,design=plan["design"])==original
        order=[r for r,*_ in E.sections(variant)]
        assert order.count("Verse")==2 and order.count("Bridge")==1 and order.count("Hook")==3
        orders.add(tuple(order))
    assert len(orders)==8
    for invalid in (dict(plan,length="loop"),dict(plan,custom_sections=E.serialize_sections(plan)),
                    dict(plan,reference={"bpm":144})):
        with pytest.raises(ValueError):
            producer.restructure(invalid,"late")
    assert plan==original


@pytest.mark.parametrize("style",["trap","melodic_trap","boombap","westcoast"])
def test_same_accent_on_kick_and_hook(style):
    for seed in range(12):
        p=E.make_plan("full song with piano",style=style,bpm=144,length="auto_song",seed=seed)
        ev=E.arrange(dict(p,length="loop"))[0]
        kicks=[t for t,v,_ in ev["drums"] if v=="kick" and t<32]
        assert kicks==variation.signature(dict(p,length="loop"))["kick"]
        # The full cut remembers the performed hook, including any
        # pickups or rests the drummer added to the source pattern.
        start=compare.passages(p)["Hook"][0]
        song=E.arrange(p)[0]
        assert variation.signature(p)["kick"]==[
            t-start for t,v,_ in song["drums"] if v=="kick" and start<=t<start+32]
        cells=[[s%16 for s,*_ in p["melody"] if s//16==b] for b in range(8)]
        assert cells[0]==cells[2]==cells[6]
        assert kicks[1] in cells[0] and cells[1]!=cells[3]
        assert all(a[0]+a[1]<=b[0] for a,b in pairwise(p["melody"]))
        assert all(s%16+d<=12 for s,d,m,v in p["melody"] if s//16%2)


@pytest.mark.parametrize("sr",[8000,24000,44100,48000])
def test_cabinet_no_wraparound_and_stable_rate(sr):
    ir=motion._cabinet_ir(sr)
    assert len(ir)==pytest.approx(.065*sr,abs=1) and not ir.flags.writeable
    x=np.zeros((sr,2),np.float32)
    x[sr//2]=.8
    y=motion._cabinet(x,sr,{"depth":1})
    assert np.max(abs(y[:sr//2]))<1e-6 and np.max(abs(y))>.01
    assert np.max(abs(y[:,0]-y[:,1]))>.002
    assert motion._cabinet(x,sr,{"depth":0}) is x


def test_sketch_combines_voice_and_hits_roundtrip(tmp_path):
    notes=[(.16+s/8,.36,m,92) for s,m in zip((0,4,8,12),(60,63,67,60))]
    taps=[(.35+s/8,"kick",110) for s in (0,6,10,16,19,26,30)]
    assert sketching.tempo(notes)==120
    sketch=sketching.snap(120,notes,taps)
    assert sketching.key_for(sketch)==(0,"minor")
    preview,sr=sketching.guide(sketch)
    assert len(preview)==4*sr and np.max(abs(preview))>.05
    for q in producer.shortlist(idea="space trap",seed=301,sketch=sketch,length="loop"):
        assert q["root"]==0 and q["scale"]=="minor" and q["bpm"]==120
        ev,bars=E.arrange(q)
        assert set(q["edited_parts"])=={"drums","melody"}
        assert ev["melody"][:4]==list(sketch.melody)
        assert [m for s,d,m,v in ev["melody"]]==[60,63,67,60]*bars
        kicks=[s for s,v,_ in ev["drums"] if v=="kick"]
        assert kicks==[s for s,*_ in ev["bass"]]
        assert kicks[:7]==[0,6,10,16,19,26,30]
        assert any(v in ("snare","clap") for s,v,_ in ev["drums"])
        assert E.arrange(E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(q)))))==(ev,bars)
        assert set(q["sketch"])=={"version","melody_bars","drum_bars"}
        song=producer.expand(q,"auto_song")
        score=E.arrange(song)[0]
        start=0
        for name,n,*_ in E.sections(song):
            if name=="Hook":
                assert [(s-start,d,m,v) for s,d,m,v in score["melody"] if start<=s<start+16]==list(sketch.melody)
            start+=n*16


def test_explicit_tempo_key_and_beatbox_lane_preservation():
    sketch=sketching.snap(95, [(0,1,65,75)], [(0,"kick",95),(.32,"hat",63),(1.265,"snare",107)])
    q=E.make_plan("full song with fingerpicked guitar",sketch=sketch,root=3,scale="major",
                  progression=[0,3,4,0],seed=3)
    assert q["bpm"]==95 and q["root"]==3 and q["scale"]=="major" and q["progression"]==[0,3,4,0]
    assert [e for e in q["drum_events"] if e[0]<16]==list(sketch.hits)
    assert q["melody"][0][2]==65
    with pytest.raises(ValueError):
        sketching.snap(120)


def test_three_vocal_parts_and_credits(tmp_path):
    p=night()
    parts=set()
    for mode in ("chop","hum","answer"):
        q=voices.change(p,mode)
        assert voices.active(q)
        assert voices.change(q,"off")==p
        parts.add(tuple(q["counter"]))
        assert E.arrange(q)[0]["counter"]
        assert E.arrange(dict(q,custom_sections=[["Verse",2,.8,["drums"]]]))[0]["counter"]==[]
        assert all(60<=m<=72 for _,_,m,v in q["counter"])
    assert len(parts)==3
    with pytest.raises(ValueError):
        voices.change(dict(q,edited_parts=["counter"]),"chop")
    wav=tmp_path/"sample.wav"
    voices.save_mix(wav,np.zeros((1234,2),np.float32),44100,q)
    with sf.SoundFile(wav) as saved:
        assert saved.comment==E.credits.for_plan(q) and saved.subtype=="PCM_24"
        assert voices.CREDIT in saved.comment


def test_singer_follows_palette_and_harmony_without_overwriting_the_instrument():
    p = night()
    sung = voices.change(p, "answer")
    changed = producer.change_instruments(sung, "acoustic")
    assert voices.active(changed) and changed["counter"] == sung["counter"]
    restored = producer.change_instruments(changed, "restore")
    assert voices.change(restored, "off") == p
    rerolled = E.reroll(sung, "chords")
    reply = voices.change(rerolled, "off")
    E._fit_lines(reply, refit=False)
    assert reply["counter"] == rerolled["vocal_hook"]["notes"]
    assert voices.change(sung, "off") == p
    assert voices.request("girls singing") == voices.request("vocal melody") == "answer"
    assert voices.request("without girls singing") is None


def test_vocal_approach_glides_from_previous_pitch_then_settles():
    sr = 12000
    wave = np.arange(sr, dtype=np.float32)[:,None]
    for prev, direction in ((64, -1), (70, 1)):
        events = [(0, prev, 84, .46, None), (.5, 67, 88, .6, None)]
        y = voices.inflect(wave, sr//2, sr, events, 1)[:,0]
        assert y[0] == 0 and (y[1]-1)*direction > .04
        np.testing.assert_allclose(np.diff(y[2000:]), 1., atol=.001)
        np.testing.assert_array_equal(wave[:,0], np.arange(sr))


def test_structure_and_sketch_buttons(monkeypatch,tmp_path):
    monkeypatch.setenv("APPDATA",str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI",str(tmp_path/"structure.ini"))
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.beatmaker_panel import BeatMakerPanel
    from sib_studio.gui.beat_sketch import BeatSketchDialog
    from sib_studio.gui.state import StudioState
    app=QApplication.instance() or QApplication([])
    panel=BeatMakerPanel(StudioState())
    try:
        changes=[]
        panel.plan=night()
        panel._sync_structure(panel.plan)
        assert panel.expand_btn.text()=="Structure" and "cab" in panel.effect_actions
        monkeypatch.setattr(panel,"_run_partial_update",lambda label,part,fn,parts:changes.append(fn(panel.plan)))
        target=next(k for k,v in panel.structure_actions.items() if not v.isChecked())
        panel.structure_actions[target].trigger()
        assert changes[-1]["design"]["structure"]==target
        panel.vocal_hook_actions["answer"].trigger()
        assert voices.active(changes[-1])
        sketch=sketching.snap(96,played=[(.1,"kick",109)])
        def accept(dialog):
            dialog.sketch=sketch
            return 1
        monkeypatch.setattr(BeatSketchDialog,"exec",accept)
        monkeypatch.setattr(panel,"_generate",changes.append)
        panel.sketch_btn.click()
        assert changes[-1]==sketch and panel.bpm.value()==96
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()
