"""Device-free checks for presets, live editing, imports, and export destinations."""
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from sib_studio.core import audition, audition_import, delivery, effects, plugins, presets, project
from sib_studio.core.realtime import LiveRack
from sib_studio.gui import dialogs, fx_panel
from sib_studio.gui.state import StudioState


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def rack(app, monkeypatch, tmp_path):
    monkeypatch.setattr(fx_panel.LV, "level", lambda: 2)
    monkeypatch.setattr(plugins, "available", lambda: False)
    monkeypatch.setattr(presets, "user_preset_dir", lambda: str(tmp_path))
    song = project.Project(folder=str(tmp_path))
    song.add_track("Lead").fx = [effects.new_instance("gain", gain_db=-3.)]
    state = StudioState()
    state.set_project(song)
    widget = fx_panel.FXRack(state)
    yield widget
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_all_factory_chain_overrides_match_the_declared_controls(monkeypatch):
    def check(eid, enabled=True, **params):
        definition = effects.REGISTRY[eid]
        assert not (set(params) - set(definition.defaults()))
        for p in definition.params:
            value = params.get(p.key, p.default)
            if p.kind in ("float", "int"):
                assert p.min <= value <= p.max
            elif p.kind == "choice":
                assert value in p.choices
        return effects.new_instance(eid, enabled=enabled, **params)

    monkeypatch.setattr(presets, "fx", check)
    for style in presets.STYLES:
        chain = presets.style_chain(style)
        assert len({e["uid"] for e in chain}) == len(chain)
    presets.chain_beat()
    presets.chain_master()


def test_gain_drag_reaches_live_audio_before_release_with_one_undo_point(rack):
    engine = LiveRack(48000, rack.chain())
    rack.state.fx_live.connect(lambda _: engine.update(rack.chain()))
    preview = QEventLoop()
    timer = QTimer(preview)
    timer.setSingleShot(True)
    timer.timeout.connect(preview.quit)
    rack.state.fx_live.connect(preview.quit)
    control = rack.editor.controls["gain_db"]
    source = np.full((256, 2), .2, np.float32)
    control.slider.setSliderDown(True)
    for value in (-5., -7., -12.):
        control.slider.setSliderPosition(control._to_slider(value))
    # Wait for the actual preview instead of assuming a busy GUI has
    # delivered its timer after exactly 100 ms.
    timer.start(5000)
    preview.exec()
    assert timer.isActive()
    timer.stop()
    assert control.slider.isSliderDown()
    assert rack.chain()[0]["params"]["gain_db"] == pytest.approx(-12., abs=.1)
    np.testing.assert_allclose(engine.process(source), effects.process_chain(source, 48000, rack.chain()), atol=1e-7)
    # A pause to listen while still holding the slider must not end a
    # gesture or publish a second undo snapshot.
    rack._debounce.timeout.emit()
    control.slider.setSliderPosition(control._to_slider(-20.))
    control.slider.setSliderDown(False)
    assert rack.chain()[0]["params"]["gain_db"] == pytest.approx(-20., abs=.1)
    assert len(rack.state.undo.undo) == 1
    assert rack._pending is None and not rack._debounce.isActive()
    np.testing.assert_allclose(engine.process(source), effects.process_chain(source, 48000, rack.chain()), atol=1e-7)
    control.slider.setSliderDown(True)
    control.slider.setSliderPosition(control._to_slider(-10.))
    control.slider.setSliderDown(False)
    assert len(rack.state.undo.undo) == 2
    rack.state.undo.do_undo()
    assert rack.chain()[0]["params"]["gain_db"] == pytest.approx(-20., abs=.1)


def test_older_preset_and_unavailable_effect_remain_editable(rack):
    preset = [{"id": "eq", "params": {"mud_gain": -1.}}, {"id": "future", "params": {"unknown": 77}}]
    presets.save_user_preset("Voice", preset)
    rack._fill_presets()
    rack.preset.setCurrentText("★ Voice")
    rack._load_preset()
    eq, future = rack.chain()
    assert eq["params"]["mud_gain"] == -1.
    assert set(eq["params"]) == set(effects.REGISTRY["eq"].defaults())
    assert future["params"] == {"unknown": 77} and future["uid"] != eq["uid"]
    assert "Unavailable" in rack.list.item(1).text()
    rack.list.setCurrentRow(1)
    rack._remove()
    assert rack.chain() == [eq]


@pytest.mark.parametrize("invalid", [None, [], [{"id": "eq", "params": None}],
                                     [{"id": "gain", "params": {"gain_db": "invalid"}}]])
def test_disappeared_or_unusable_preset_preserves_current_rack(rack, monkeypatch, invalid):
    before = deepcopy(rack.chain())
    rack.preset.addItem("★ Missing")
    rack.preset.setCurrentText("★ Missing")
    monkeypatch.setattr(presets, "list_user_presets", lambda: {"Missing": invalid})
    rack._load_preset()
    assert rack.chain() == before and not rack.state.undo.can_undo()


@pytest.mark.parametrize("effect,key,change,inactive,active", [
    ("delay", "sync", False, "time_ms", "division"),
    ("reverb", "sync_predelay", True, None, "predelay_ms"),
    ("tremolo", "sync", False, "rate_hz", "division"),
    ("harmonizer", "voice2_on", True, "voice2_pan", None),
    ("normalize", "mode", "loudness (LUFS)", "lufs", "peak_db"),
    ("breath_control", "mode", "target", "target_db", "reduce_db"),
    ("notch", "f3_on", True, "f3", None),
    ("pitch_shift", "mode", "full mix / beat", None, "formant"),
])
def test_switching_modes_only_enables_settings_that_can_change_audio(app, effect, key, change, inactive, active):
    definition = effects.REGISTRY[effect]
    editor = fx_panel.ParamEditor(definition, definition.defaults(), level=2)
    controls = editor.controls
    if inactive:
        assert not controls[inactive].isEnabled()
    if active:
        assert controls[active].isEnabled()
    toggle = controls[key].w
    if isinstance(change, str):
        toggle.setCurrentText(change)
    else:
        toggle.setChecked(change)
    if inactive:
        assert controls[inactive].isEnabled()
    if active:
        assert not controls[active].isEnabled()
    editor.deleteLater()


def test_failed_preset_write_and_name_collision_preserve_existing_file(rack):
    path = Path(presets.save_user_preset("Vox/A", rack.chain()))
    previous = path.read_bytes()
    with pytest.raises(FileExistsError):
        presets.save_user_preset("Vox_A", [effects.new_instance("compressor")])
    with pytest.raises(TypeError):
        presets.save_user_preset("Vox/A", [{"id": "vst3", "params": {"state": object()}}])
    assert path.read_bytes() == previous


@pytest.mark.parametrize("bad", ["empty", "error"])
def test_failed_batch_decode_creates_no_audio_or_media_entries(tmp_path, monkeypatch, bad):
    song = project.Project(folder=str(tmp_path))

    def load(path, target_sr):
        if path == "bad.wav":
            if bad == "error":
                raise ValueError("decode error")
            return np.empty((0, 2), np.float32), target_sr
        return np.ones((200, 2), np.float32), target_sr

    monkeypatch.setattr(project, "load_import", load)
    with pytest.raises(ValueError):
        song.pool.import_files(["good.wav", "bad.wav"])
    assert not song.pool.files and not song.pool.cache
    assert not list(tmp_path.rglob("*.wav"))
    ids = song.pool.import_files(["good.wav", "good2.wav"])
    assert [song.pool.files[fid]["name"] for fid in ids] == ["good", "good2"]


@pytest.mark.parametrize("stereo", [True, False])
def test_overwrite_prompt_includes_existing_show_mix(app, tmp_path, monkeypatch, stereo):
    song = project.Project(folder=str(tmp_path))
    path = tmp_path / "Song.wav"
    show = Path(delivery.show_mix_path(path))
    for target in (path, show):
        target.write_bytes(b"previous")
    dialog = dialogs.ExportDialog(song, False)
    dialog.path.setText(str(path))
    dialog.show_mix.setChecked(True)
    dialog.mixdown.setChecked(stereo)
    questions = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args: questions.append(args[2]) or QMessageBox.No)
    dialog._confirm()
    assert len(questions) == 1 and str(show) in questions[0]
    assert (str(path) in questions[0]) == stereo
    assert dialog.result() == QDialog.Rejected
    dialog.deleteLater()


def test_export_protects_project_source_audio_even_after_undo(app, tmp_path, monkeypatch):
    song = project.Project(folder=str(tmp_path))
    history = project.UndoStack(song)
    history.push("Record")
    clip = song.add_clip_from_array(song.add_track("Original"), np.ones(90, np.float32), 0)
    history.do_undo()
    dialog = dialogs.ExportDialog(song, False)
    dialog.path.setText(song.pool.path(clip.file_id))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: pytest.fail("Source replacement was offered"))
    dialog._confirm()
    assert len(warnings) == 1 and "source audio" in warnings[0] and dialog.result() == QDialog.Rejected
    dialog.deleteLater()


@pytest.mark.parametrize("mode", ["dry", "processed", "both"])
def test_audition_session_roundtrip_preserves_the_audible_mix(tmp_path, mode):
    song = project.Project("VOX", sr=16000, folder=str(tmp_path / "project"))
    track = song.add_track("Lead", style="Raw (no effects)")
    track.pan, track.volume_db, track.solo = -.4, -8., True
    song.master_volume_db = -3.
    # The chosen take starts earlier but sits on top of the first one.
    song.add_clip_from_array(track, np.full(400, -.12, np.float32), 100, "Original")
    top = song.add_clip_from_array(track, np.full(400, 1.15, np.float32), 40, "Top")
    top.fade_out = 40
    song.add_clip_from_array(track, np.full(300, .11, np.float32), 200, "Rejected").muted = True
    other = song.add_track("Backing", style="Raw (no effects)")
    song.add_clip_from_array(other, np.full(300, .4, np.float32), 0)
    if mode != "dry":
        track.fx = [effects.new_instance("gain", gain_db=1.25)]
        track.sends["reverb"] = -6.
        song.sends["reverb"]["fx"] = [effects.new_instance("gain", gain_db=-2.)]
        track.automation = [[0, 0.], [240, -1.]]
    path = audition.export_session(song, str(tmp_path / "session"), mode)
    restored, _ = audition_import.import_sesx(path, folder=str(tmp_path / "restored"))
    expected = song.mixdown(0, 700, master=False)
    np.testing.assert_allclose(restored.mixdown(0, 700, master=False), expected, atol=2e-6)
    if mode != "processed":
        dry = next(t for t in restored.tracks if t.name == ("Lead" if mode == "dry" else "Lead [dry]"))
        assert dry.pan == track.pan and dry.solo == (mode == "dry")
        assert [(c.name, c.muted) for c in dry.clips] == [(c.name, c.muted) for c in track.clips]
    if mode != "dry":
        assert any(t.name == "Reverb bus [SIB FX]" for t in restored.tracks)


def test_second_audition_export_preserves_the_first_session_and_its_media(tmp_path):
    song = project.Project("CON", sr=16000, folder=str(tmp_path / "project"))
    track = song.add_track("Lead", style="Raw (no effects)")
    clip = song.add_clip_from_array(track, np.full(80, .25, np.float32), 0)
    folder = tmp_path / "exports"
    first = Path(audition.export_session(song, str(folder), "processed"))
    assert first.name == "_CON.sesx"
    before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    clip.gain_db = 3.
    second = Path(audition.export_session(song, str(folder), "processed"))
    assert second.name == "_CON (2).sesx"
    assert all(p.read_bytes() == data for p, data in before.items())
