"""Coverage for performance controls, recorded transitions, and prior saved takes."""
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, singing, vocal_phrasing as phrase


def take(seed=231, bpm=88):
    preset = next(p for p in E.BEAT_PRESETS if p["name"] == "R&B · Tinted glass")
    return E.make_plan(preset["idea"], style="rnb", mood="mysterious", bpm=bpm, seed=seed,
                       length="auto_song", root=11, scale="minor", progression=[0,5,3,4],
                       custom_sections=[["Hook", 8, 1., ["counter", "chords", "drums", "bass"]]]*3)


def lead_bars(p):
    score = E.arrange(p)[0]["counter"]
    bars = [[] for _ in range(24)]
    for t,d,m,v in score:
        if score.roles[t,m] == "lead":
            bars[int(t//16)].append((round(t%16,4),d,m,v))
    return bars


@pytest.mark.parametrize("bpm", [62, 88, 144, 182])
def test_hook_comes_back_with_same_opening_and_distinct_cadences(bpm):
    p = take(bpm=bpm)
    backup = deepcopy(p)
    assert p["vocal_hook"]["vary"] and p["vocal_hook"]["syllables"]
    bars = lead_bars(p)
    assert bars[0] == bars[8] == bars[16]
    assert len(bars[11]) < len(bars[3]) < len(bars[19])
    assert bars[3][-1][2] == bars[11][-1][2] == bars[19][-1][2]
    for bar in bars:
        assert all(0 < d and s+d <= 16.0001 and 0 < v <= 127 for s,d,m,v in bar)
        for a,b in zip(bar,bar[1:]):
            assert a[0]+a[1] <= b[0]+1e-4
    bypass = lead_bars(phrase.switch(p,"vary",False))
    assert bypass[3] == bypass[11] == bypass[19]
    assert p == backup


def test_syllables_preserve_length_timing_score_and_sources(tmp_path):
    p = dict(take(), custom_sections=None, length="loop8")
    q = phrase.switch(p,"syllables",False)
    E.write_midi(p,tmp_path/"p.mid")
    E.write_midi(q,tmp_path/"q.mid")
    assert (tmp_path/"p.mid").read_bytes() == (tmp_path/"q.mid").read_bytes()
    raw = lambda plan: E.render_raw(plan,16000,parts=["counter"])[0]["counter"]
    a,b = raw(p),raw(q)
    assert a.shape == b.shape and np.std(a-b)>.002 and np.isfinite(a).all()
    E.save_plan_json(p,tmp_path/"demo.json")
    np.testing.assert_array_equal(a,raw(E.load_plan_json(tmp_path/"demo.json")))


@pytest.mark.parametrize("rate", [16000,44100,48000])
def test_joined_attacks_and_tails_are_bounded(rate):
    for pitch in range(59,75,2):
        line=[(0,4,pitch,91,"lead")]
        y=singing._vowel(line,.14,rate,"open",True)
        data=phrase.articulate(y.copy(),line,.14,rate,2,"refrain")
        assert len(data)==len(y)
        assert abs(data[0])+abs(data[-1])<1e-6
        assert np.std(y-data)>.01 and np.max(abs(data))<1
        np.testing.assert_array_equal(data,phrase.articulate(y.copy(),line,.14,rate,2,"refrain"))


def test_manual_edits_are_final_and_vocal_chops_are_exempt():
    p=take()
    changed=dict(p,edited_parts=["counter"],counter=[(2.,2.,68,82)])
    assert all(not phrase.supports(changed,k) for k in phrase.OPTIONS)
    with pytest.raises(ValueError):
        phrase.switch(changed,"vary",True)
    bars=lead_bars(changed)
    assert bars[0] == bars[8] == bars[16] == [(2.,2.,68,82)]
    chopped=E.voices.change(p,"chop")
    assert all(not phrase.supports(chopped,k) for k in phrase.OPTIONS)


def test_last_train_is_unchanged_until_opted_in(tmp_path):
    d=Path(__file__).resolve().parents[1]/"docs/audio/Studio 1.16"
    p=E.load_plan_json(d/"Last Train.sibbeat.json")
    assert not any(p["vocal_hook"].get(k) for k in phrase.OPTIONS)
    E.write_midi(p, tmp_path/"legacy.mid")
    assert (tmp_path/"legacy.mid").read_bytes()==(d/"Last Train.mid").read_bytes()
    assert phrase.switch(phrase.switch(p,"syllables",True),"syllables",False) == p


def test_ui_preserves_existing_mutes(monkeypatch,tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    monkeypatch.setenv("APPDATA",str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI",str(tmp_path/"phrasing.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.beatmaker_panel import BeatMakerPanel
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    panel = BeatMakerPanel(StudioState())
    try:
        panel.plan=E.refrain.toggle(take(),"harmony",False)
        panel._sync_voice_layers(panel.plan)
        changes=[]
        monkeypatch.setattr(panel,"_run_partial_update",lambda text,part,fn,parts:changes.append((fn(panel.plan),parts)))
        action=panel.voice_options["vary"]
        assert action.isVisible() and action.isChecked()
        action.trigger()
        p,parts=changes[-1]
        assert p["vocal_hook"]["muted"] == ["harmony"] and not p["vocal_hook"].get("vary")
        assert parts == ["counter"]
        panel._sync_voice_layers(E.voices.change(p,"off"))
        assert not panel.phrasing_divider.isVisible()
    finally:
        panel.close()
        panel.deleteLater()
