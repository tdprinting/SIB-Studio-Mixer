"""Real engine, phones, saved plans and isolated reference-kit playback."""
import numpy as np
import pytest
import soundfile as sf

from mobile import studio
from sib_studio.core.beatgen import engine as E, portable_kit, reference, workstation as W


def hits(sr):
    t = np.arange(sr//4)/sr
    return {"kick": (.8*np.sin(t*460)*np.exp(-17*t)).astype(np.float32),
            "808": (.65*np.sin(t*345)*np.exp(-5*t)).astype(np.float32), "808_midi": 33}


def song():
    return E.make_plan("hard trap instrumental", seed=3504, bpm=140, length="loop",
                       sounds={"drums": "kit:ref", "bass": "synth:808"}, beat_vocals=False)


def test_wav_samples_stay_explicit_and_survive_the_round_trip(tmp_path):
    raw = song()
    samples = hits(44100)
    raw["kit_source"] = {"samples": samples, "kit_id": reference.kit_id(samples,44100)}
    assert "samples" not in E.serializable_plan(raw)["kit_source"]
    assert "embedded_kit" not in raw
    saved = portable_kit.attach(raw, samples, 44100)
    assert "embedded_kit" not in raw
    E.save_plan_json(saved, tmp_path/"kit.sibbeat.json")
    phone = studio.portable(E.load_plan_json(tmp_path/"kit.sibbeat.json"))
    assert phone["sounds"]["drums"] == "kit:ref"
    assert not studio.data_for(phone)["substitutions"]
    heard = portable_kit.unpack(phone, 24000)
    assert heard["808_midi"] == 33 and len(heard["kick"]) == 6000
    original = portable_kit.unpack(phone, 44100)
    for name in ("kick","808"):
        np.testing.assert_array_equal(original[name], samples[name])
    a, _ = E.render_raw(raw,24000,samples=heard,parts=("drums","bass"))
    b, _ = E.render_raw(phone,24000,samples=hits(8000),parts=("drums","bass"))
    assert a.keys() == b.keys() and a
    for k in a:
        if isinstance(a[k],dict):
            assert a[k].keys() == b[k].keys()
            for pad in a[k]:
                np.testing.assert_array_equal(a[k][pad],b[k][pad])
        else:
            np.testing.assert_array_equal(a[k],b[k])
    assert {"drums","bass"} <= E.performance_changes(raw, saved)
    other = W.change_sounds(phone,{"drums":"kit:nightwire"})
    assert portable_kit.playback(other,24000) is None
    reopened = W.playback_plan(W.change_sounds(other,{"drums":"kit:ref"}), desktop=True)
    assert reopened["embedded_kit"] == saved["embedded_kit"]
    assert E.reroll(reopened,"melody")["embedded_kit"] == saved["embedded_kit"]


def test_wrong_missing_or_oversized_one_shots_are_rejected():
    p = song()
    data = hits(44100)
    q = portable_kit.attach(p,data,44100)
    for update in ({"rate": 0}, {"kit_id":"other"}, {"hits":{"kick":"!"}},
                   {"hits":{"hat":"A"*60000}}, {"808_midi": 150}, {"hits":{"other":"audio"}}):
        with pytest.raises(ValueError):
            E.deserialize_plan(dict(q,embedded_kit={**q["embedded_kit"],**update}))
    with pytest.raises(ValueError):
        portable_kit.attach(q,hits(24000),24000)
    for invalid in (np.array([np.nan]), np.zeros(44100), np.zeros((4,2))):
        with pytest.raises(ValueError):
            portable_kit.attach(p,dict(data,kick=invalid),44100)


@pytest.mark.parametrize("keep",[False,True])
def test_follow_my_groove_uses_the_same_analysis_and_chart(tmp_path,monkeypatch,keep):
    monkeypatch.setattr(studio,"TMP",tmp_path)
    sr = 44100
    steps = [(i,"kick" if i%8==0 else "snare" if i%8==4 else "hat",110) for i in range(0,64,2)]
    buses = E.S.render_drums("sib",steps,.125,8.,sr)
    y = sum(buses.values()).mean(axis=1).astype(np.float32)
    ref, samples = reference.analyse(y,sr)
    assert "kick" in samples
    options = dict(idea="rap instrumental", seed=32, length="loop", beat_vocals=False,
                   environment="off", flow="auto")
    req = dict(source="reference",rate=sr,useRefKit=keep,useRefTempo=True,options=options)
    y.tofile(tmp_path/"phrase")
    guide = studio.handle(dict(req, action="guide"))
    assert guide["bpm"] == ref["bpm"] and bool(guide["kit"]) == keep
    assert not (tmp_path/"phrase").exists()
    assert sf.info(tmp_path/"output.wav").frames > sr
    y.tofile(tmp_path/"phrase")
    p, = studio.compose(req)
    if not keep:
        ref.pop("kit")
    desktop = W.compose(False, **options, reference=ref, use_ref_tempo=True,
                        sounds={"drums":"kit:ref"} if keep else None)[0]
    assert not E.score_changes(E.arrange(desktop)[0], E.arrange(p)[0])
    assert p["sounds"] == desktop["sounds"]
    assert bool(p.get("embedded_kit")) == keep and not (tmp_path/"phrase").exists()
    if keep:
        assert reference.kit_id(portable_kit.unpack(p),sr) == ref["kit_id"]
        studio.handle(dict(action="audition",sound="kit:ref",plan=p))
        assert sf.info(tmp_path/"output.wav").samplerate == 24000
    assert "samples" not in E.serializable_plan(p)["reference"]


def test_credits_travel_with_a_master_on_both_platforms(tmp_path,monkeypatch):
    monkeypatch.setattr(studio,"TMP",tmp_path)
    p = song()
    p["sounds"].update(melody="live:c5grand",chords="live:wurli",drums="kit:flashpop")
    y = np.zeros((500,2),np.float32)
    desktop = tmp_path/"desktop.wav"
    E.voices.save_mix(desktop,y,44100,p)
    studio.write_audio("mobile.wav",y,44100,p,"PCM_24")
    credit = E.credits.for_plan(p)
    for title in ("Wilkinson Audio","Salamander Grand Piano","Greg Sullivan"):
        assert title in credit
    assert "VocalSet" not in credit
    for path in (desktop,tmp_path/"mobile.wav"):
        with sf.SoundFile(path) as wav:
            assert wav.comment == credit
    assert studio.data_for(p)["credits"] == credit
