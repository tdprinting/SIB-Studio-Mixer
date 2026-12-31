"""Two distinct singers share one editable Counter track."""
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import engine as E, voices, refrain, singing, vocal_phrasing


def take(seed=391, bpm=146, sections=None):
    preset = next(p for p in E.BEAT_PRESETS if p["name"] == "Trap · Thin walls")
    return E.make_plan(preset["idea"], style=preset["style"], mood=preset["mood"],
                       root=6, scale="minor", seed=seed, bpm=bpm, progression=[0,5,2,6],
                       length="auto_song" if sections else "loop8", custom_sections=sections)


def test_duet_prompts_and_reversible_switch():
    for text in ("a vocal duet", "two female singers", "call-and-response vocals", "call & response"):
        assert voices.request(text) == "duet"
    for text in ("no duet", "without a vocal duet", "no singing, two singers"):
        assert voices.request(text) is None
    p = take()
    assert p["vocal_hook"]["mode"] == "duet"
    assert voices.change(voices.change(p, "off"), "duet") == p
    assert all(vocal_phrasing.supports(p, key) for key in ("syllables", "vary"))


@pytest.mark.parametrize("bpm", [62, 85, 146, 182])
def test_call_answer_and_final_overlap(bpm):
    hook = ["Hook", 8, 1., ["counter", "chords", "drums", "bass"]]
    plan = take(bpm=bpm, sections=[hook]*3)
    copy = deepcopy(plan)
    counter = E.arrange(plan)[0]["counter"]
    bars = [[] for _ in range(24)]
    for t, d, m, v in counter:
        assert 0 < d <= 16.0001-t%16 and 0 < v < 128
        bars[int(t//16)].append((round(t%16, 5), d, m, counter.roles[t,m]))
    def solo(i, role):
        return [n for n in bars[i] if n[-1] == role]
    assert solo(0,"lead") == solo(8,"lead") == solo(16,"lead")
    assert not solo(0,"reply") and not solo(1,"lead")
    assert solo(1,"reply")[0][0] < solo(9,"reply")[0][0]
    assert solo(16,"reply")[0][0] < sum(solo(16,"lead")[-1][:2])
    assert len(solo(11,"reply")) < len(solo(3,"reply")) < len(solo(19,"reply"))
    assert {n[-1] for n in bars[5]} == {"cut"}
    assert solo(21,"reply") and not solo(21,"cut")
    assert plan == copy


@pytest.mark.parametrize("rate, seed", [(16000, 321), (44100, 337), (48000, 391)])
def test_split_and_muted_duet_reconstructs(tmp_path, rate, seed):
    p = take(seed)
    score, bars = E.arrange(p)
    notes = singing.perform(p, score["counter"])[0]
    step = 15/p["bpm"]
    args = (notes, step, bars*16*step, rate)
    raw = singing.render(p, *args)
    stems = {k: singing.render(p, *args, only=k) for k in refrain.available(p)}
    assert set(stems) == {"lead", "reply", "harmony", "cut"}
    assert all(.01 < np.max(abs(audio)) < 1 for audio in stems.values())
    np.testing.assert_allclose(sum(stems.values()), raw, atol=2e-7)
    muted = refrain.toggle(p, "reply", False)
    E.save_plan_json(muted, tmp_path/"muted.json")
    q = E.load_plan_json(tmp_path/"muted.json")
    np.testing.assert_allclose(singing.render(q, *args), raw-stems["reply"], atol=2e-7)
    E.write_midi(p, tmp_path/"full.mid")
    E.write_midi(q, tmp_path/"muted.mid")
    assert (tmp_path/"full.mid").stat().st_size > (tmp_path/"muted.mid").stat().st_size


def test_response_timing_varies_even_with_same_harmony_and_tempo():
    p = take()
    rhythms = set()
    for seed in range(64):
        notes = singing.write(dict(p, seed=seed))
        assert all(0 < d and t%16+d < 16.0001 for t,d,*_ in notes)
        rhythms.add(tuple(round(t, 3) for t,*_ in notes if int(t//16)%2))
    assert len(rhythms) >= 48


def test_export_and_manual_edits(tmp_path):
    p = take()
    paths = E.export_vocal_layers(p, 16000, tmp_path, "demo")
    assert len(paths) == 4 and any("Answer singer" in str(f) for f in paths)
    assert len({sf.info(f).frames for f in paths}) == 1
    changed = dict(p, counter=[(1,3,65,76)], edited_parts=["counter"])
    assert refrain.available(changed) == ("lead",)
    assert E.arrange(changed)[0]["counter"] == changed["counter"]
    assert not E.export_vocal_layers(changed,16000,tmp_path,"ignored")


def test_reuse_previous_songs_without_a_reply(tmp_path):
    folder = Path(__file__).resolve().parents[1]/"docs/audio/Studio 1.17"
    plan = E.load_plan_json(folder/"Tinted Glass.sibbeat.json")
    assert refrain.available(plan) == ("lead", "harmony", "cut")
    E.write_midi(plan, tmp_path/"old.mid")
    assert (tmp_path/"old.mid").read_bytes() == (folder/"Tinted Glass.mid").read_bytes()


def test_control_changes_the_reply_alone(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    monkeypatch.setenv("APPDATA",str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI",str(tmp_path/"duet.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.beatmaker_panel import BeatMakerPanel
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    panel = BeatMakerPanel(StudioState())
    try:
        panel.plan = take()
        panel._sync_voice_layers(panel.plan)
        action = panel.voice_layers["reply"]
        assert action.isVisible() and action.isChecked()
        changes = []
        monkeypatch.setattr(panel, "_run_partial_update",
                            lambda text, part, fn, parts:changes.append((fn(panel.plan), parts)))
        action.trigger()
        updated, parts = changes[-1]
        assert parts == ["counter"]
        assert updated["vocal_hook"]["muted"] == ["reply"]
        panel._sync_voice_layers(voices.change(updated, "refrain"))
        assert not action.isVisible()
    finally:
        panel.close()
        panel.deleteLater()
