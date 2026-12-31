from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import engine as E, refrain, singing, voices


def take(seed=119, length="loop8"):
    preset = next(s for s in E.BEAT_PRESETS if s["name"] == "Trap · Last train")
    return E.make_plan(preset["idea"], style="melodic_trap", bpm=140, root=3,
                       scale="minor", seed=seed, length=length, humanize=.27)


def test_new_refrain_and_negation():
    assert voices.request("a sung refrain") == "refrain"
    assert voices.request("without a sung refrain") is None
    p = take()
    assert p["vocal_hook"]["mode"] == "refrain"
    q = voices.change(p, "off")
    assert q["counter"] == p["vocal_hook"]["notes"]
    assert not refrain.available(q)


def test_same_held_vowel_supplies_repeated_cuts():
    sr = 16000
    t = np.arange(sr//2)/sr
    y = (.16*np.sin(2*np.pi*440*t)).astype(np.float32)
    source = []
    refrain._capture(source, [(0, 5, 69, 96, "lead")], y, .1, sr)
    assert refrain.slice_lead(source,(0,1,69,95,"cut"),.1,sr) is None
    a = refrain.slice_lead(source,(28,1,69,95,"cut"),.1,sr)
    b = refrain.slice_lead(source,(29,1,69,95,"cut"),.1,sr)
    np.testing.assert_array_equal(a, b)
    assert len(a)==1600 and abs(a[0])+abs(a[-1]) < .0001
    assert np.argmax(abs(np.fft.rfft(a))) == 44
    assert refrain.slice_lead(source,(30,1,78,95,"cut"),.1,sr) is None


@pytest.mark.parametrize("bpm", [72, 140, 176])
def test_clean_layers_add_up_and_match_saved_plan(tmp_path, bpm):
    p = dict(take(), bpm=bpm)
    original = deepcopy(p)
    score, bars = E.arrange(p)
    roles = score["counter"].roles
    assert {"lead","cut"} <= set(roles.values())
    assert {"low","high"}.intersection(roles.values())
    assert all(0 < d and t+d <= bars*16 for t,d,_,_ in score["counter"])
    sr = 16000
    take_notes = singing.perform(p,score["counter"])[0]
    args = (take_notes, 15/bpm, 16*bars*15/bpm, sr)
    y = singing.render(p,*args)
    layers = {k: singing.render(p,*args,only=k) for k in refrain.available(p)}
    assert all(np.std(v)>.001 and np.isfinite(v).all() for v in layers.values())
    np.testing.assert_allclose(y, sum(layers.values()), atol=2e-7)
    muted = refrain.toggle(p, "lead", False)
    assert refrain.toggle(muted, "lead", True) == p
    E.save_plan_json(muted, tmp_path/"muted.json")
    restored = E.load_plan_json(tmp_path/"muted.json")
    after = E.render_raw(restored, sr, parts=["counter"])[0]["counter"]
    np.testing.assert_allclose(after, layers["harmony"] + layers["cut"], atol=2e-7)
    assert p == original
    E.write_midi(p,tmp_path/"all.mid")
    E.write_midi(restored,tmp_path/"muted.mid")
    assert (tmp_path/"all.mid").stat().st_size > (tmp_path/"muted.mid").stat().st_size


def test_aligned_vocal_files_exclude_muted_parts(tmp_path):
    p = refrain.toggle(take(), "harmony", False)
    files = E.export_vocal_layers(p,16000,tmp_path,"song")
    assert {Path(f).stem for f in files} == {"song - Vocal chops","song - Lead singer"}
    for f in files:
        with sf.SoundFile(f) as track:
            assert track.frames == round(8*16*15/140*16000)
            assert track.comment == voices.CREDIT and track.subtype == "PCM_24"


def test_drum_pulse_and_manual_edits_remain_intact():
    p = take(length="auto_song")
    score, _ = E.arrange(p)
    raw = voices.change(p, "ensemble")
    before = E.arrange(raw)[0]
    keep = lambda s:[n for n in s["drums"] if n[1] in ("kick","clap","snare")]
    assert keep(score) == keep(before)
    assert score["bass"] == before["bass"]
    manual = dict(p, edited_parts=["drums","melody","counter"])
    copy = deepcopy(score)
    refrain.leave_space(manual,copy)
    assert copy == score
    assert refrain.available(manual) == ("lead",)


def test_legacy_vocal_plan_still_replays(tmp_path):
    base = Path(__file__).resolve().parents[1]/"docs/audio/Studio 1.15"
    p = E.load_plan_json(base/"No Reply.sibbeat.json")
    assert refrain.available(p) == ("lead", "harmony", "cut") and singing.modern(p)
    E.write_midi(p,tmp_path/"old.mid")
    assert (tmp_path/"old.mid").read_bytes() == (base/"No Reply.mid").read_bytes()


def test_panel_layer_switch_uses_counter_only(tmp_path,monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    monkeypatch.setenv("APPDATA",str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI",str(tmp_path/"vocal.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.beatmaker_panel import BeatMakerPanel
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    panel = BeatMakerPanel(StudioState())
    try:
        panel.plan = take()
        panel._sync_voice_layers(panel.plan)
        updates = []
        monkeypatch.setattr(panel,"_run_partial_update",lambda label,part,fn,parts:updates.append((fn(panel.plan),parts)))
        panel.voice_layers["lead"].trigger()
        changed, dirty = updates[-1]
        assert dirty == ["counter"] and changed["vocal_hook"]["muted"] == ["lead"]
        panel._sync_voice_layers(changed)
        assert not panel.voice_layers["lead"].isChecked()
        panel._sync_voice_layers(voices.change(panel.plan,"off"))
        assert all(not v.isVisible() for v in panel.voice_layers.values())
    finally:
        panel.close()
        panel.deleteLater()
