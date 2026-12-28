"""Timing, articulation and balance checks for the current Night orbit player."""
from itertools import pairwise
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, guitar, performance, producer, rap, theory


def night(seed=318873538, **options):
    idea = next(s["idea"] for s in E.BEAT_PRESETS if s["name"].endswith("Night orbit"))
    return E.make_plan(idea, seed=seed, style="melodic_trap", root=1, mood="mysterious",
                       length="auto_song", humanize=.33, bpm=144, **options)


def test_vocal_pulse_and_second_verse_return():
    p = night()
    ev,bars = E.arrange(p)
    assert rap.steady(p) and p["scale"]=="minor" and not p["rap"]["low_break"]
    assert p["sounds"]["chords"]=="live:nylon"
    start = 0
    for role,size,energy,parts in E.sections(p):
        for i in range(size):
            t = start+16*i
            if role in ("Hook","Verse","Bridge"):
                kit = [(s-t,v) for s,v,_ in ev["drums"] if t<=s<t+16]
                assert (0,"kick") in kit and (0,"hat") in kit
                assert [round(s) for s,v in kit if v in ("snare","clap")]==[8]
                assert {0,4,8,12} <= {s for s,v in kit if v in ("hat","openhat")}
                if role!="Bridge":
                    assert t in {s for s,*_ in ev["bass"]}
                assert t in {s for s,*_ in ev["chords"]}
            if role=="Intro" and i<4:
                assert not any(t<=s<t+16 for s,*_ in ev["drums"]+ev["melody"])
            if role=="Intro" and i<2:
                assert [round(s-t) for s,*_ in ev["chords"] if t<=s<t+16][:7]==list(range(0,14,2))
        start+=size*16
    assert start==bars*16
    kicks = {s for s,v,_ in ev["drums"] if v=="kick"}
    assert {s for s,*_ in ev["bass"]} <= kicks
    assert {s for s,*_ in E.arrange(E.set_rhythm(p,"bass","lock"))[0]["bass"]} == {
        s for s in kicks if s//16 not in ev["melody"].solos}
    assert E.arrange(E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p))))) == (ev,bars)


def test_manual_masks_and_explicit_switch():
    assert not rap.steady(E.make_plan("Travis Scott beat switch", seed=33))
    p = night(scale="harmonic minor",progression=[0,3,0,4])
    assert p["progression"]==[0,3,0,4] and p["scale"]=="harmonic minor"
    p = dict(p, custom_sections=[["Hook",1,.95,["melody","chords"]]],edited_parts=["melody","chords"],
             chords=[(3,4,57,95)],melody=[(12,1.5,76,74)])
    ev,_ = E.arrange(p)
    assert ev["chords"]==p["chords"] and ev["melody"]==p["melody"]
    assert not ev["bass"] and not ev["drums"] and not ev["counter"]


def test_repeatable_guitar_and_limited_gestures():
    p = night()
    score = E.arrange(p)[0]
    line = score["melody"]
    take,_,_ = performance.perform(p,"melody",line)
    gestures = [n for n in take if n[4].speed]
    assert 1 <= len(gestures) <= len(line.solos)
    assert all(round(s)//16 in line.solos for s,_,_,_,touch in gestures)
    assert all(n[4].balanced for n in take)
    assert all(a[0]+a[1] <= b[0] for a,b in pairwise(take))
    assert take == performance.perform(p,"melody",line)[0]
    assert not any(n[4].balanced for n in performance.perform(
        dict(p,guitar=dict(p["guitar"],version=1)),"melody",line)[0])


@pytest.mark.parametrize("sr",[16000,44100,48000])
def test_take_calibration_is_bounded_and_nondestructive(sr):
    f = 440*2**(17/1200)
    x = .08*np.sin(np.arange(sr)*2*np.pi*f/sr)
    x[:round(sr*.024)] = 0.
    wave = np.repeat(x.astype("float32")[:,None],2,axis=1)
    wave.setflags(write=False)
    trim,gain,cents = guitar._calibrate(wave,69,sr)
    assert .016*sr < trim < .022*sr and -18<cents<-11
    assert gain == pytest.approx(1.58, abs=1e-6)
    y = guitar._warp(wave[trim:],guitar.Touch(-1),sr//2,sr,cents)
    assert np.isfinite(y).all()
    assert abs(np.argmax(abs(np.fft.rfft(y[:,0],n=sr)))-440)<=1
    assert guitar._calibrate(wave[:10],69,sr)==(0,1.,0.)


def test_brief_names_and_ensemble_selection():
    assert E.parse_idea("Steel-string guitar and Stage 73")["bpm"] is None
    assert E.parse_idea("Stage 73 at 81 BPM")["bpm"] == 81
    assert E.parse_idea("dreadnought, stage 73 and banjo")["roles"] == ["steelgtr","stage73","banjo"]
    assert E.parse_idea("pedal steel")["roles"] == ["pedalsteel"]
    clear = dict(melody=[(0,7,70,90)],chords=[(0,8,54,83)],drums=[(64,"kick",117)],bass=[(64,5,30,99,None)])
    clash = dict(clear,chords=[(0,8,69,83)])
    assert producer._ensemble_fit(clear)>producer._ensemble_fit(clash)
    assert producer._ensemble_fit(clear)>producer._ensemble_fit(dict(clear,drums=[]))


def test_many_motifs_in_one_key_and_tempo():
    shapes=set()
    pairs=set()
    for seed in range(24):
        p=night(seed,scale="minor")
        pitches=theory.scale_notes(p["root"],p["scale"])
        assert all(m%12 in pitches for _,_,m,_ in p["melody"])
        assert all(m%12 in {k%12 for u,_,k,_ in p["chords"] if u//16==s//16}
                   for s,_,m,_ in p["melody"] if s%4==0)
        shapes.add(tuple(t for t,*_ in p["melody"] if t<16))
        pairs.add((tuple(p["progression"]),tuple((s,m) for s,_,m,_ in p["melody"])))
    assert len(shapes)>=5 and len(pairs)>=14


def test_beat_maker_presets_reach_recorded_players(monkeypatch,tmp_path):
    monkeypatch.setenv("APPDATA",str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI",str(tmp_path/"pulse.ini"))
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.beatmaker_panel import BeatMakerPanel
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    panel = BeatMakerPanel(StudioState())
    try:
        assert {"twin","dusk"} <= panel.effect_actions.keys()
        for name,lead,comp in (
            ("Night orbit","clean","nylon"), ("After midnight","flute","stage73"),
            ("Rain check","harp","stage73"), ("Back roads","banjo","steelgtr")):
            preset = next(s for s in E.BEAT_PRESETS if s["name"].endswith(name))
            combo = panel.preset_picker
            index = combo.findText(preset["name"])
            assert index>0
            combo.activated.emit(index)
            p = E.make_plan(**panel._options(), seed=318873538)
            assert p["length"]=="auto_song"
            assert p["bpm"]==preset["bpm"]
            assert p["sounds"]["melody"]=="live:"+lead
            assert p["sounds"]["chords"]=="live:"+comp
            if name=="After midnight":
                hits=E.arrange(p)[0]["drums"]
                assert {round(t%16) for t,v,_ in hits if v=="snare"}=={8}
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()
