"""Musical and signal regressions for Auto Producer and recording enhancements."""
from __future__ import annotations

from copy import deepcopy
import os

import numpy as np
import pytest
from scipy import signal

from sib_studio.core import analysis, automatch, capture, dsp, effects, presets
from sib_studio.core.beatgen import drums, engine, producer, sounds, theory
from sib_studio.core.project import Project


def test_prompt_and_instrument_fallbacks(monkeypatch):
    monkeypatch.setattr(sounds.session, "installed", lambda: False)
    monkeypatch.setattr(sounds, "have_soundfont", lambda: False)
    # A missing plugin is not a failed instrument if the cross-platform
    # recording is installed. Exercise the actual last-resort synth here.
    monkeypatch.setattr(sounds.gm_bank, "installed", lambda: False)
    monkeypatch.setattr(sounds.portable_synths, "can_play", lambda _: False)
    monkeypatch.setattr(sounds, "_vst_path", lambda _: None)
    assert engine.parse_idea("808s in F♯ minor 142 bpm")["bpm"] == 142
    assert engine.parse_idea("90s boom bap 94.5 BPM")["bpm"] == 94.5
    assert engine.parse_idea("dreamy afrobeats in B♭")["style"] == "afro"
    assert engine.parse_idea("afrobeats in B♭")["root"] == 10
    assert engine.parse_idea("dark trap in F#")["root"] == 6
    assert engine.parse_idea("90s boom bap")["bpm"] is None
    assert engine.make_plan("afrobeats", seed=8)["sounds"]["bass"] == "synth:round"
    assert engine.make_plan("boom bap", seed=4)["sounds"]["bass"] == "synth:finger"
    assert engine.make_plan("lo-fi guitar", seed=5)["sounds"]["melody"] == "synth:nylon"
    assert engine.make_plan("rnb", seed=55, scale="Major")["scale"] == "major"
    with pytest.raises(ValueError):
        engine.make_plan(bpm=1)


@pytest.mark.parametrize("style", list(drums.STYLES))
def test_all_styles_keep_meter_harmony_and_bass(style):
    plans = producer.shortlist(style=style, bpm=120, root=8, scale="Minor", seed=78)
    assert [p["take"] for p in plans] == ["Hook", "Space", "Bounce"]
    assert len({tuple(p["melody"]) for p in plans}) == 3
    for p in plans:
        assert (p["root"], p["bpm"], p["style"], p["scale"]) == (8,120,style,"minor")
        pcs = theory.scale_notes(8, "minor")
        for part in ("bass", "bass_verse", "chords", "melody", "counter"):
            assert p[part] and all(n[2] % 12 in pcs for n in p[part])
        for s, d, m, v, slide in p["bass"]:
            assert slide is None or slide % 12 in pcs
            assert any(s == st and voice == "kick" for st,voice,_ in p["drum_events"])
            if s % 16 == 0:
                assert 29 <= m <= 40
        for s, d, m, _ in p["melody"]:
            if s % 4 == 0:
                assert m % 12 in {k % 12 for t, _, k, _ in p["chords"] if t // 16 == s // 16}
    new = producer.expand(plans[1], "song")
    assert new["drum_events"] == plans[1]["drum_events"]
    assert new["melody"] == plans[1]["melody"]
    assert engine.arrange(new)[1] == 64


def test_bass_reroll_follows_custom_grid():
    p = engine.make_plan("trap", seed=100)
    bars = deepcopy(p["drum_grid_bars"])
    for bar in bars:
        for i, cell in enumerate(bar["kick"]):
            cell["on"] = i in (0, 5, 13)
    changed = engine.reroll(engine.apply_drum_grid_bars(p,bars), "bass")
    assert {n[0]%16 for n in changed["bass"]} == {0, 5, 13}


def test_loop_exact_frames_headroom_and_recall():
    p = engine.make_plan("808 piano trap 154 bpm in Db minor", seed=88,
                         sounds=dict(drums="kit:sib", chords="synth:epiano", bass="synth:808",
                                     melody="synth:piano", counter="synth:nylon"))
    sr = 22050
    stems, mix = engine.render(p, sr)
    assert len(mix) == round(4 * 240 / 154 * sr)
    assert -15 < analysis.integrated_lufs(mix, sr) < -8.
    assert analysis.true_peak_db(mix, sr) <= -1.399
    assert np.isfinite(mix).all()
    assert abs(mix[0] - mix[-1]).max() < .01
    stored = engine.deserialize_plan(engine.serializable_plan(p))
    again, parts = engine.mixdown(stored, stems, engine.arrange(stored)[0], sr, 15/p["bpm"], return_stems=True)
    assert all(a.shape == mix.shape for a in parts.values())
    assert abs(sum(parts.values())).max() <= .791
    assert np.allclose(mix, again, atol=1e-5)


def test_waveshaper_chunk_edges_match_continuous():
    x = np.random.default_rng(1).normal(size=(270000,2)).astype(np.float32)
    actual = dsp._oversampled(np.tanh, x, 4)
    expected = signal.resample_poly(np.tanh(signal.resample_poly(x,4,1,axis=0)),1,4,axis=0)
    np.testing.assert_allclose(actual,expected,atol=2e-6)


def _voice(sr):
    t = np.arange(2*sr) / sr
    return ((np.sin(2*np.pi*180*t) + .24*np.sin(2*np.pi*540*t)) * .15 *
            (.5+.5*np.sin(2*np.pi*3*t))**2).astype(np.float32)


def test_recording_fit_uses_unmuted_stems_and_stored_key(tmp_path):
    sr = 22050
    p = Project(sr=sr,folder=str(tmp_path))
    x = _voice(sr)
    for i, gain in enumerate((1., .4, .3)):
        b = p.add_track(f"beat {i}", "beat")
        p.add_clip_from_array(b,x * gain,0,b.name)
        b.mute = i == 0
    off, total = automatch.beat_mix(p)
    assert off == 0
    np.testing.assert_allclose(total[:,0], x*.7, atol=1e-5)
    p.bpm, p.key_root, p.key_scale = 152., 8, "Dorian"
    automatch.lock_beat(p,"Beat Maker")
    lead = p.add_track("sung", role="Lead")
    double = p.add_track("layer", role="Double")
    for target in (lead,double):
        capture.add_takes(p, target, [(0, x)])
    before = deepcopy(double.to_dict())
    raw_before = p.render_track_dry(lead)[1].copy()
    rep = automatch.auto_match(p,style=automatch.AUTO_STUDIO,vocal_track_ids=[lead.id])
    assert p.bpm == 152 and p.key_root == 8 and p.key_scale == "Dorian"
    assert double.to_dict() == before
    assert rep["vocals"][0]["processed_lufs"] > -65.
    np.testing.assert_array_equal(p.render_track_dry(lead)[1], raw_before)
    assert p.analysis["grid_source"] == "Beat Maker"
    assert np.isfinite(p.render_track(lead)[1]).all()


@pytest.mark.parametrize("name", list(presets.STUDIO_RACKS))
def test_racks_render_stereo_and_recall(name):
    sr = 22050
    chain = presets.style_chain(name)
    for fx in chain:
        assert fx["id"] in effects.REGISTRY
        assert set(fx["params"]) <= set(effects.REGISTRY[fx["id"]].defaults())
    y = effects.process_chain(_voice(sr),sr,chain,dict(bpm=124.,key_root=0,key_scale="Minor",a4=440.))
    assert np.isfinite(y).all() and y.shape[1] == 2 and .001 < np.max(np.abs(y)) < .81


def test_auto_enhance_undo_and_stale_job(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import panels
    from sib_studio.gui.state import StudioState
    from types import SimpleNamespace
    app = QApplication.instance() or QApplication([])
    p = Project(sr=22050, folder=str(tmp_path))
    lead = p.add_track("Lead")
    capture.add_takes(p, lead, [(0,_voice(p.sr))])
    st = StudioState()
    st.set_project(p)
    tasks = []
    monkeypatch.setattr(panels, "run_task", lambda job,done,*_: tasks.append((job,done)))
    win = panels.AutoMatchPanel(st)
    before = deepcopy(lead.to_dict())
    win.match(studio=True,recorded=[lead.id])
    job, done = tasks.pop()
    result = job(SimpleNamespace(report=lambda *_: None))
    assert before == lead.to_dict()
    done(result)
    assert lead.to_dict() != before
    assert st.undo.do_undo() == "Enhance recorded vocals"
    assert p.track(lead.id).to_dict() == before
    win.match(studio=True,recorded=[lead.id])
    _, done = tasks.pop()
    p.track(lead.id).volume_db = -8.
    done(result)
    assert p.track(lead.id).volume_db == -8.
    win.close()
    from PySide6.QtCore import QEvent
    win.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
