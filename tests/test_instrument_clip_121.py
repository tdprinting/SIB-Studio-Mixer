"""Regression fixtures synthesize isolated plucks. No private recordings needed."""
import json
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import producer
from sib_studio.core.beatgen import instrument as I, engine as E, sketching as sk


def pluck(keys,starts,drone=0,sr=24000):
    x = np.zeros(round((starts[-1]+.6)*sr))
    for t,m in zip(starts,keys):
        a=round(t*sr)
        sine = lambda n: np.sin(2*np.pi*440*2**((n-69)/12)*u)
        u=np.arange(min(int(.5*sr),len(x)-a))/sr
        tone = sine(m)+.57*sine(m+12)+.27*sine(m+19)
        if drone:
            tone += 1.12*sine(59)+.45*sine(71)
        x[a:a+len(u)] += tone*np.minimum(1,u/.004)*np.exp(-6*u)
    return x/np.max(abs(x))


PITCHES = [57,60,64,64,60,59,57,60]


@pytest.fixture
def take():
    return I.analyze(pluck(PITCHES, .25+np.arange(8)*.5), 24000)


def test_moves_past_an_open_string_and_hears_repeated_picks():
    slots = [0,6,16,20,22,26,30,32]
    pitches = [67]*4 + [66]*4
    y = pluck(pitches, .17+np.array(slots)*.125, drone=True)
    take = I.analyze(y, 24000)
    phrase = I.build(take, index=0, bars=4)
    assert [r[2] for r in phrase.melody] == pitches
    assert [r[0] for r in phrase.melody] == slots
    assert abs(phrase.source_bpm-120) < 1
    assert sk.key_for(phrase) == (11, "minor")


def test_bpm_changes_playback_not_the_transcription(take):
    a = I.build(take)
    b = I.build(take, bpm=94, keep=True)
    assert a.melody == b.melody
    assert [n[2] for n in b.melody] == PITCHES
    assert [n[0] for n in b.melody] == list(range(0,32,4))
    assert sk.key_for(a) == (9,"minor")
    assert a.bpm == 120 and a.phrase_bars == 2 and b.bpm == 94
    assert not a.recording and b.recording
    for phrase in (a,b):
        preview, sr = sk.guide(phrase, 12000)
        assert len(preview) == round(480*sr/phrase.bpm)
        assert np.isfinite(preview).all() and np.std(preview)>.01


def test_clip_boundaries_and_drums(take):
    s = I.build(take,index=4,bars=1,played=[(.1,"kick",100),(.6,"snare",90)],keep=True)
    assert [n[2] for n in s.melody] == PITCHES[4:]
    assert 2.1 < s.start < 2.3
    assert s.hits == ((0,"kick",100),(4,"snare",90))
    assert len(I._unpack(s.recording)) == 4
    assert s.recording["slices"][-1][2] < I.RATE*2.2
    with pytest.raises(ValueError):
        I.build(take, index=99)
    with pytest.raises(ValueError):
        I.build(take, bars=3)


def test_save_reopen_producer_and_melody_reroll(take, tmp_path):
    s = I.build(take,keep=True,bpm=112)
    choices = producer.shortlist(style="trap", length="loop", sketch=s, seed=44)
    assert len(choices)==3
    for plan in choices:
        assert plan["melody"][:8] == list(s.melody)
        assert plan["instrument_clip"] == s.recording
        assert plan["bpm"] == 112
    p = choices[0]
    path = tmp_path/"test.sibbeat.json"
    E.save_plan_json(p,path)
    restored = E.load_plan_json(path)
    def play(plan):
        return E.render_raw(plan,sr=16000,parts=["melody"])[0]["melody"]
    original = play(p)
    assert np.std(original)>.01
    np.testing.assert_array_equal(original,play(restored))
    assert E.reroll(p,"drums")["instrument_clip"] == s.recording
    assert not E.reroll(p,"melody").get("instrument_clip")
    E.write_midi(restored,tmp_path/"test.mid")
    assert (tmp_path/"test.mid").read_bytes().startswith(b"MThd")
    dry = E.make_plan(sketch=I.build(take),style="trap",seed=44)
    assert "instrument_clip" not in dry
    assert "audio" not in json.dumps(E.serializable_plan(dry))


def test_start_of_section_reuses_first_pick_and_manual_octave(take):
    s = I.build(take,keep=True)
    notes = [(0,3.9,57,99),(16,3.9,57,99),(32,3.9,69,99)]
    out = I.render(s.recording,notes,.125,6,12000,sections=[("Intro",1),("Hook",1),("Outro",1)])
    np.testing.assert_array_equal(out[:6000],out[24000:30000])
    def hz(part):
        return np.argmax(abs(np.fft.rfft(part[:,0],n=12000)))
    assert abs(hz(out[:4800])-220)<=1 and abs(hz(out[48000:52800])-440)<=1
    with pytest.raises(ValueError):
        I._unpack(dict(s.recording,slices=[[0,-10,25,57,90]]))


def test_stereo_limit_and_cancel(tmp_path, monkeypatch):
    f = tmp_path/"test.wav"
    sf.write(f,np.full((24000,2),[.25,.75]),12000)
    monkeypatch.setattr(I,"MAX_SECONDS",1)
    y,rate,truncated = I.read(f)
    assert truncated and rate==12000 and y.shape==(12000,)
    np.testing.assert_allclose(y,.5)
    with pytest.raises(InterruptedError):
        I.read(f,SimpleNamespace(cancelled=True))


@pytest.mark.parametrize("x",[np.zeros(60),np.zeros(24000),np.random.default_rng(1).normal(size=44100)])
def test_reject_unusable_material(x):
    with pytest.raises(ValueError):
        I.analyze(x,24000)
