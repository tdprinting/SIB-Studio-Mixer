"""Whole-song studies use anonymous data and a separate, explicit save."""
from copy import deepcopy
import json

import numpy as np
import pytest
from scipy import signal

from mobile import studio
from sib_studio.core.beatgen import brain, director_memory as memory, drums, reference, study_book as book
from sib_studio.gui import study_audio


def feature(bpm=122):
    data = dict(bpm=bpm, root=4, scale="Minor", style="trap", half=True,
                grids={name:[.23]*16 for name in memory.VOICES},
                shape=dict(version=1, bars=[[6,5,4,5,0] for i in range(32)],
                           sections=[[0,4,0,0],[4,8,2,1],[12,8,1,0],[20,8,2,1],[28,4,4,0]]),
                balance=[2.,3.,0.,-4.,-8.,4.], music={"pace":"pair","accents":[1]*32})
    data.update(kit=["snare"], path="hidden-recording.wav", title="hidden-song",
                artist="hidden-creator", notes="hidden-lyrics", audio=[1,2,3])
    data["shape"]["path"]="hidden-take"
    return data


def test_anonymous_round_trip_and_resets_are_independent(tmp_path, monkeypatch):
    store=brain.BeatBrain(str(tmp_path/"scratch.json"))
    store.data["ratings"]=4
    store.data["history"]=[{"what":"hidden-vote"}]
    assert book.change(store,"save",feature(),persist=True)==1
    assert book.change(store,"save",feature(),persist=True)==0
    assert store.data["ratings"]==4 and store.data["examples"]==0
    payload=book.export_text(store)
    assert all(k not in payload for k in ("hidden","audio","kit","title","ratings","history"))
    assert book.import_text(payload.encode())==book.guides(store)
    monkeypatch.setattr(studio,"TMP",tmp_path)
    study=studio.handle(dict(action="study",op="import",value=payload))
    assert study["added"]==1
    same=studio.handle(dict(action="study",op="export",memory=study["memory"]))
    assert same=={"text":payload}
    first=deepcopy(store.data)
    book.change(store,"forget")
    assert not book.guides(store) and store.data["ratings"]==4
    book.change(store,"import",payload)
    book.change(store,"reset")
    assert book.guides(store)==first["guides"] and not store.data["ratings"]
    assert not store.data["history"]


@pytest.mark.parametrize("bad",[b"bad", b"x"*524289, '[]', '{"format":"bad"}',
                               '['*2000+']'*2000, '{"format":"sib-director/1","guides":[]}'])
def test_bad_import_leaves_other_studies_untouched(tmp_path,bad):
    store=brain.BeatBrain(str(tmp_path/"scratch.json"))
    book.change(store,"save",feature())
    old=deepcopy(store.data)
    with pytest.raises(ValueError):
        book.change(store,"import",bad)
    assert store.data==old


def test_capacity_atomicity_and_vote_preservation(tmp_path, monkeypatch):
    store=brain.BeatBrain(str(tmp_path/"scratch.json"))
    book.change(store,"library",[feature(i) for i in range(81,129)])
    old=deepcopy(store.data)
    assert len(book.guides(store))==48
    with pytest.raises(ValueError):
        book.change(store,"save",feature(166))
    assert store.data==old
    def fail():
        raise OSError("simulated write failure")
    monkeypatch.setattr(store,"save",fail)
    with pytest.raises(OSError):
        book.change(store,"reset",persist=True)
    assert store.data==old


def test_numbered_study_survives_fixed_seed_and_ignores_votes(tmp_path):
    store=brain.BeatBrain(str(tmp_path/"scratch.json"))
    book.change(store,"library",[feature(112),feature(134)])
    req=dict(study=2,options=dict(director="auto",seed=762,idea="late night instrumental"))
    p,=studio.compose(req,store)
    assert p["bpm"]==134 and p["director"]["source"]=="reference"
    assert p["director"].get("form") and not p.get("embedded_kit")
    store.data["styles"]={"trap":{"taste":{"directions":{"space":8}}}}
    same,=studio.compose(req,store)
    assert same["director"]==p["director"]
    for invalid in (0,3,True,-1,"2"):
        with pytest.raises(ValueError):
            book.pin(dict(req["options"]),store,invalid)
    for choice in ({"director":"classic"},{"length":"loop"},{"density":"original"},{"theme_id":"theme"}):
        with pytest.raises(ValueError):
            book.pin({**req["options"],**choice},store,1)


def test_file_stream_matches_full_resampler_and_limits_reads(tmp_path, monkeypatch):
    sf=pytest.importorskip("soundfile")
    src=44100
    mono=np.random.default_rng(13).normal(0,.09,src*13+943).astype(np.float32)
    file=tmp_path/"source.wav"
    sf.write(file,np.column_stack([mono,mono]),src,subtype="FLOAT")
    y,cut=study_audio.file_mono(str(file),22050)
    assert not cut
    np.testing.assert_allclose(y,signal.resample_poly(mono,1,2),atol=1.e-6)
    monkeypatch.setattr(reference,"MAX_SECONDS",8)
    y,cut=study_audio.file_mono(str(file),22050)
    assert cut and len(y)==8*22050
    np.testing.assert_allclose(y,signal.resample_poly(mono,1,2)[:8*22050],atol=1.e-6)


def test_mobile_clip_over_one_minute_and_truncation(tmp_path,monkeypatch):
    monkeypatch.setattr(studio,"TMP",tmp_path)
    size=22050*65
    capture=[]
    def analyse(x,sr,progress=None,*,kit):
        capture.append((len(x),sr,kit))
        return feature(),{}
    monkeypatch.setattr(reference,"analyse",analyse)
    for shortened in (False,True):
        np.full(size,.11,np.float32).tofile(tmp_path/"phrase")
        data,hits=studio.follow_groove(dict(rate=22050,truncated=shortened))
        assert not hits and "kit" not in data and ("shape" in data) is not shortened
        assert capture[-1]==(size,22050,False) and not (tmp_path/"phrase").exists()
    data,_=study_audio.measure(np.zeros(1,"f"),22050,True)
    assert "shape" not in data and data["truncated"]
    (tmp_path/"phrase").write_bytes(b"truncated")
    with pytest.raises(ValueError):
        studio.follow_groove(dict(rate=22050))
    assert not (tmp_path/"phrase").exists()


def test_phone_finds_the_late_return_before_explicit_save(tmp_path,monkeypatch):
    monkeypatch.setattr(studio,"TMP",tmp_path)
    sr=22050
    data=np.zeros(sr*80,np.float32)
    samples={k:drums.synth_hit(k,sr) for k in ("hat","kick","snare")}
    for bar in range(40):
        for s in range(0,16,2):
            quiet=bar<4 or 16<=bar<20 or bar>=36
            if quiet and s:
                continue
            voice="hat" if quiet else "snare" if s==8 else "kick" if s in (0,6,10) else "hat"
            i=round((2*bar+s/8)*sr)
            loud=8<=bar<16 or 24<=bar<32
            gain=.035 if quiet else .71 if loud else .39
            if voice=="hat":
                gain*=.42
            region=data[i:i+len(samples[voice])]
            region+=samples[voice][:len(region)]*gain
    data.tofile(tmp_path/"phrase")
    features,hits=studio.follow_groove(dict(rate=sr))
    assert not hits and not (tmp_path/"phrase").exists()
    assert features["duration"]==80 and features["bpm"]==pytest.approx(120,abs=.1)
    assert len(features["shape"]["bars"])==40
    assert not (tmp_path/"brain.json").exists()
    result=studio.handle(dict(action="study",op="save",value=book.one(features)))
    assert result["added"]==1 and len(result["memory"]["guides"])==1
