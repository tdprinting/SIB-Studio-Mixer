"""Musical variety, real attacks, recall and offline renderer checks for 1.7."""
from io import BytesIO
import json
from zipfile import ZipFile

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core import dsp, render_dsp
from sib_studio.core.beatgen import (drums, engine as E, mixing, performance,
                                      producer, session, variation)
from sib_studio.core.beatgen.brain import BeatBrain


@pytest.mark.parametrize("genre,tempo", [("trap",142), ("rnb",86), ("boombap",92)])
def test_same_brief_evolves(genre, tempo):
    plans = [producer.shortlist(idea="full song with piano", seed=i, style=genre, bpm=tempo,
                                root=2, scale="minor", length="auto_song")[0] for i in range(12)]
    assert all(p["sounds"]["melody"] == "live:grand" and p["bpm"] == tempo for p in plans)
    assert len({tuple((s,m) for s,d,m,v in p["melody"] if s<32) for p in plans}) == len(plans)
    assert len({tuple(round(s) for s,*_ in p["melody"] if s<16) for p in plans}) >= 5
    assert len({tuple(p["progression"]) for p in plans}) >= 5
    assert len({tuple((name,n) for name,n,*_ in E.sections(p)) for p in plans}) >= 3
    assert len({p["chord_rhythm"] for p in plans}) >= 2


def test_history_is_style_local_and_does_not_change_the_rating(tmp_path):
    path = str(tmp_path / "brain.json")
    brain = BeatBrain(path)
    args = dict(idea="soulful R&B with piano in D minor 86 BPM", brain=brain, seed=11)
    p = producer.shortlist(**args)[0]
    summary = brain.summary()
    assert not brain.recent_songs("rnb")
    brain.remember_song(p)
    assert variation.signature(p) != variation.signature(producer.shortlist(**args)[0])
    for i in range(15):
        brain.remember_song(E.make_plan(style="rnb", seed=90+i))
    assert BeatBrain(path).summary() == summary
    assert len(BeatBrain(path).recent_songs("rnb")) == 8
    assert not brain.recent_songs("trap")
    assert "soulful" not in json.dumps(brain.recent_songs("rnb"))


def test_feel_is_repeatable_preserves_edits_and_kick_alignment(tmp_path):
    p = E.make_plan("R&B with guitar and piano", seed=47, length="auto_song")
    score, _ = E.arrange(p)
    q = dict(p, player_feel="driving")
    r = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(q))))
    for part in ("melody", "chords", "bass"):
        raw = score[part]
        a, swing, use = performance.perform(q, part, raw)
        assert swing == 0 and use
        assert a == performance.perform(r, part, E.arrange(r)[0][part])[0]
        assert len(a) == len(raw) and a != raw
        assert all(t>=0 and d>0 and 0<v<=127 for t,d,k,v,*_ in a)
        assert sorted(n[2] for n in a) == sorted(n[2] for n in raw)
        assert performance.perform(dict(q, edited_parts=[part]), part, raw) == (raw,p["swing"],False)
        assert performance.perform(dict(q, humanize=0), part, raw)[0] is raw
        if part == "bass":
            assert [n[0] for n in a] == sorted(drums.apply_swing(n[0],p["swing"]) for n in raw)
    assert E.arrange(q) == E.arrange(p)
    for name, obj in [("q",q), ("r",r), ("off",dict(q, player_feel="straight"))]:
        E.write_midi(obj, tmp_path / name)
    assert (tmp_path/"q").read_bytes() == (tmp_path/"r").read_bytes() != (tmp_path/"off").read_bytes()
    legacy = dict(p)
    legacy.pop("design")
    assert performance.perform(legacy, "melody", score["melody"])[0] is score["melody"]


def test_recorded_articulations_and_bank_integrity():
    index = session._players()
    with ZipFile(session.PLAYERS) as bank:
        rows = json.loads(bank.read("index.json"))
        sources = json.loads(bank.read("sources.json"))
        assert len(rows["strings_short"]) >= 20
        for group, members in rows.items():
            credit = sources["recordings"][group]
            assert credit["source"] in sources["revisions"]
            assert len(credit["takes"]) == len(members)
            for root, layer, path in members:
                assert path in index[group][root][layer]
                x, sr = sf.read(BytesIO(bank.read(path)), dtype="float32")
                assert sr == 44100 and .01 < np.max(abs(x)) < .95
    assert "strings_short" not in session._zones()
    assert session._articulation("strings",69,80,.19,index) == "strings_short"
    assert session._articulation("strings",69,66,.90,index) == "strings_soft"
    assert session._articulation("sax",70,80,1.,index) == "sax_long"
    assert session._articulation("flute",69,88,.22,index) == "flute_short"
    assert session._articulation("flute",69,88,.22,session._zones()) == "flute"
    assert len(index["grand"]) > len(session._zones()["grand"])
    for name,key in (("strings",69), ("grand",64), ("flute",69)):
        notes = [(t,key,80,.19,None) for t in (0., .5)]
        a = session.play(name, notes, 22050, 22050, expressive=True)
        assert not np.allclose(a[:3000],a[11025:14025])
        np.testing.assert_array_equal(a, session.play(name, notes, 22050, 22050, expressive=True))


@pytest.mark.parametrize("channels", [1,2])
def test_offline_precision(channels, monkeypatch):
    x = np.random.default_rng(10).normal(0,.48,(10317,channels)).astype(np.float32)
    x[1350:9900] = 0
    assert not render_dsp.active.get()
    for f in (lambda a: dsp.lowpass(a,44100,332.,4),
              lambda a: dsp.saturation(a,44100,mode="tube"),
              lambda a: dsp.saturation(a,44100,mode="tape"),
              lambda a: dsp.soft_clipper(a,44100)):
        ref = f(x)
        with render_dsp.rendering():
            np.testing.assert_allclose(f(x),ref,atol=1.5e-6,rtol=0.)
    assert not render_dsp.active.get()
    monkeypatch.setattr(render_dsp, "library", lambda: None)
    with render_dsp.rendering():
        np.testing.assert_array_equal(f(x), ref)


def test_partial_remix_and_export_keep_balance(tmp_path):
    sr = 22050
    p = E.make_plan("R&B with piano", length="loop", bpm=110, seed=95)
    sps = 15 / p["bpm"]
    raw, ev = E.render_raw(p, sr)
    unit = E.process_stems(p, raw, ev, sr, sps, apply_user_gains=False)
    q = dict(p, sounds=dict(p["sounds"], melody="live:harp"), gains=dict(p["gains"], bass=.72))
    fresh, events = E.render_raw(q, sr, parts=["melody"])
    keep = E.reusable_units(p,q,ev,events,["melody"],unit)
    assert set(keep) == set(unit) - {"melody"}
    raw.update(fresh)
    partial = E.process_stems(q,raw,events,sr,sps,apply_user_gains=False,reuse=keep)
    assert all(partial[k] is unit[k] for k in keep)
    shifted = dict(events, drums=events["drums"]+[(.2,"kick",90)])
    assert not E.reusable_units(p,q,ev,shifted,["drums"],unit)
    mute = ["counter"]
    fx = mixing.transition_track(q,E.sections(q),sps,len(partial["drums"]),sr)
    quick = E.master_from_processed(q,partial,fx,sr,sps,mutes=mute)
    full, stems = E.mixdown(q,raw,events,sr,sps,return_stems=True,mutes=mute)
    np.testing.assert_allclose(quick,full,atol=2e-6)
    saved = E.aligned_stems(q,partial,fx,sr,mute)
    assert saved.keys() == stems.keys() and "counter" not in saved
    for k in saved:
        np.testing.assert_allclose(saved[k],stems[k],atol=1e-6)
    E.export_stems_pack(q,raw,quick,sr,str(tmp_path),mutes=mute,processed=(partial,fx))
    assert len(list(tmp_path.glob("*.wav"))) == len(stems)+1
