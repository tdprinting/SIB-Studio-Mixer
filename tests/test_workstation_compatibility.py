"""Exercise the two Beat Maker entry points against the same musical input."""
import json
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from mobile import studio
from sib_studio.core.beatgen import engine as E, instrument, sketching, workstation as W


def plan():
    return E.make_plan("trap", seed=1007, length="loop", beat_vocals=False, environment="off")


def take():
    # Isolate the phrase/tempo choice from browser and operating-system codecs.
    events = tuple((n * .5, .38, 60 + n % 2, 83) for n in range(12))
    support = np.zeros((len(events), 85))
    for i, (_, _, midi, _) in enumerate(events):
        support[i, midi] = .9
    t = np.arange(6*instrument.RATE) / instrument.RATE
    audio = (.15*np.sin(2*np.pi*220*t)).astype(np.float32)
    return instrument.Take(audio, events, support, 120., 0.)


def test_create_scenes_are_always_real_and_session_can_still_disable():
    catalog = W.catalog()
    assert set(catalog["createScenes"]) == set(catalog["ambience"]) - {"off", "auto"}
    assert "rain" in catalog["createScenes"]
    for key in catalog["createScenes"]:
        assert E.ambience.configure(plan(), key)["scene"] == key
    assert catalog["clipPlayers"] == W.CLIP_PLAYERS


def test_change_sounds_detaches_clip_reversibly_and_releases_hook():
    p = E.voices.change(plan(), "refrain")
    p["instrument_clip"] = W.sketch(take(), [], bars=1, keep=True).recording
    original = deepcopy(p)
    changes = {"melody": "live:nylon", "counter": "live:grand"}
    local = W.change_sounds(p, changes)
    phone = studio.edit(p, {"sounds": changes})
    assert phone == local and p == original
    assert not phone["instrument_clip"]["enabled"] and "vocal_hook" not in phone
    again = studio.edit(phone, {"settings": {"clip_enabled": True}})
    assert again["instrument_clip"] == p["instrument_clip"]
    other = studio.edit(p, {"sounds": {"chords": "live:grand"}})
    assert other["instrument_clip"]["enabled"] and other["vocal_hook"] == p["vocal_hook"]
    with pytest.raises(ValueError):
        W.change_sounds(p, {"unknown": "live:grand"})


def test_short_pad_ideas_use_sung_tempo_and_three_hits_control_the_band():
    sung = [(i * .75, .25, 64, 90) for i in range(6)]
    hits = [(i * .5, "kick", 108) for i in range(5)]
    assert W.sketch(sung, hits[:2]).bpm == sketching.tempo(sung)
    assert W.sketch(sung, hits).bpm == sketching.tempo(hits)
    assert W.sketch(sung, hits, 130).bpm == 130


@pytest.mark.parametrize("keep", [True, False])
def test_phone_guide_and_generation_share_desktop_clip_and_separate_drums(tmp_path, monkeypatch, keep):
    monkeypatch.setattr(studio, "TMP", tmp_path)
    source = take()
    hits = [(n * .6, "kick", 108) for n in range(6)]
    monkeypatch.setattr(instrument, "analyze", lambda y, sr: source)
    def detect(y, sr, *, beatbox):
        assert not beatbox and sr == 22050 and len(y) == W.TAKE_SECONDS*sr
        return hits
    monkeypatch.setattr(studio.tapping, "detect", detect)
    starts = W.clip_starts(source)
    index = starts[-1][0]
    assert index > 0
    req = dict(source="sample" if keep else "replay", rate=22050, drumSource="taps", drumRate=22050,
               options=dict(idea="dark trap", seed=401, length="loop", flow="auto"),
               phrase=dict(index=index, bars=1, rhythmBars=2, player="live:grand", clean=False))
    sketch = W.sketch(source, hits, index=index, bars=1, rhythm_bars=2, keep=keep, player="live:grand", clean=False)
    assert sketch.bpm == sketching.tempo(hits)
    def sources():
        source.audio.tofile(tmp_path/"phrase")
        np.zeros(37*22050, np.float32).tofile(tmp_path/"rhythm")
    sources()
    info = studio.handle(dict(req, action="guide"))
    assert info["starts"] == starts
    assert info["start"] == sketch.start and info["bpm"] == sketch.bpm
    assert info["bars"] == 1 and info["rhythmBars"] == 2
    y, rate = sf.read(tmp_path/"output.wav", dtype="float32")
    expected, sr = sketching.guide(sketch)
    assert rate == sr and np.max(np.abs(y)) > 0
    np.testing.assert_allclose(y, expected, atol=1/32768)
    sources()
    phone, = studio.compose(req)
    desktop, = W.compose(False, **req["options"], sketch=sketch, bpm=sketch.bpm,
                         beat_vocals=False, environment="off")
    assert E.serializable_plan(phone) == E.serializable_plan(desktop)
    assert not (tmp_path/"phrase").exists() and not (tmp_path/"rhythm").exists()
    if keep:
        assert phone["instrument_clip"]["enabled"] and not phone["instrument_clip"].get("cleanup")
    else:
        assert "instrument_clip" not in phone and phone["sounds"]["melody"] == "live:grand"


def test_import_fallbacks_survive_export_without_overriding_changes(tmp_path):
    p = plan()
    p["sounds"].update(melody="synth:external", drums="kit:ref")
    before = deepcopy(p)
    local = W.playback_plan(p, desktop=True)
    assert before == p
    assert studio.portable(p)["sounds"] == local["sounds"]
    assert local["sounds"]["drums"] == "kit:sib"
    assert W.playback_plan(p, desktop=True, reference=True)["sounds"]["drums"] == "kit:ref"
    restored = W.exchange_plan(local)
    assert restored == p
    assert "_fallbacks" not in E.serializable_plan(local)
    changed = W.change_sounds(local, {"melody": "live:grand"})
    assert W.exchange_plan(changed)["sounds"] == dict(p["sounds"], melody="live:grand")
    files = [tmp_path/x for x in ("Example.sibbeat.json", "Example.mid", "Stem notes.txt")]
    W.stem_metadata(local, restored, files)
    assert json.loads(files[0].read_text("utf8"))["sounds"] == p["sounds"]
    E.write_midi(p, tmp_path/"original.mid")
    assert (tmp_path/"original.mid").read_bytes() == files[1].read_bytes()
    assert "synth:external" in files[2].read_text("utf8")


def test_parked_counter_survives_turning_vocals_on_and_off():
    p = plan()
    p["sounds"]["counter"] = "synth:external"
    with_voice = E.voices.change(p, "refrain")
    local = W.playback_plan(with_voice, desktop=True)
    assert E.voices.active(local)
    assert local["vocal_hook"]["sound"] != "synth:external"
    assert studio.portable(with_voice)["vocal_hook"] == local["vocal_hook"]
    assert W.exchange_plan(local) == with_voice
    restored = W.exchange_plan(E.voices.change(local, "off"))
    assert restored["sounds"]["counter"] == "synth:external"
    from_instrument = E.voices.change(W.playback_plan(p, desktop=True), "refrain")
    assert W.exchange_plan(from_instrument)["vocal_hook"]["sound"] == "synth:external"
    changed = W.change_sounds(local, {"counter": "live:grand"})
    assert W.exchange_plan(changed)["sounds"]["counter"] == "live:grand"


def test_windows_remembers_single_generation_but_not_reopened_file(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path/"test.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import beatmaker_panel as ui
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    panel = ui.BeatMakerPanel(StudioState())
    remembered = []
    monkeypatch.setattr(panel.brain, "remember_song", remembered.append)
    monkeypatch.setattr(ui, "run_task", lambda fn, done, *args: done(fn(SimpleNamespace(report=lambda *a: None))))
    monkeypatch.setattr(panel, "_render_session", lambda *args, **kwargs: ({}, {}, None, np.zeros((8, 2))))
    monkeypatch.setattr(panel, "_sync_ui_from_plan", lambda **kwargs: None)
    try:
        panel.auto_pick.setChecked(False)
        panel.idea.setText("four bar trap loop")
        panel.seed_box.setText("3021")
        panel.generate()
        assert remembered == [panel.plan]
        panel.load_plan_dict(E.serializable_plan(panel.plan))
        assert len(remembered) == 1
        assert [panel.environment_combo.itemData(i) for i in range(panel.environment_combo.count())] == list(W.SCENES)
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()
