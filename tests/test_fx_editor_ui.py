"""Isolated FX browser and rack checks, without loading a song or audio device."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from sib_studio.core import plugins
from sib_studio.core.effects import REGISTRY, new_instance
from sib_studio.core.levels import visible_params
from sib_studio.core.project import Project
from sib_studio.gui import fx_panel as fx
from sib_studio.gui.state import StudioState


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def rack(app, monkeypatch, tmp_path):
    monkeypatch.setattr(fx.LV, "level", lambda: 2)
    monkeypatch.setattr(plugins, "available", lambda: False)
    monkeypatch.setattr(fx.presets, "list_user_presets", lambda: {})
    project = Project(folder=str(tmp_path))
    for name in ("Voice", "Backing"):
        project.add_track(name).fx = [new_instance("gain"), new_instance("compressor")]
    state = StudioState()
    state.set_project(project)
    widget = fx.FXRack(state)
    yield widget
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_find_by_sound_name_and_setting(app):
    browser = fx.EffectBrowser(0)
    def matches(query):
        browser.query.setText(query)
        return [browser.results.item(i).data(Qt.UserRole) for i in range(browser.results.count())]
    assert set(matches("")) == set(REGISTRY) - {"audition_fx", "vst3"}
    assert matches("auto tune")[0] == "sib_tune"
    assert "noise_reduction" in matches("hiss")
    assert "compressor" in matches("threshold")
    QTest.keyClick(browser.query, Qt.Key_Down)
    assert browser.results.currentRow() == 1
    assert browser.detail.text() == REGISTRY[browser.results.currentItem().data(Qt.UserRole)].description
    browser.category.setCurrentIndex(browser.category.findData("Space"))
    assert "delay" in matches("echo")
    assert not matches("zzzzzzzz") and not browser.add.isEnabled()
    browser.deleteLater()


def test_registry_controls_and_defaults(app):
    for d in REGISTRY.values():
        for level in (0, 1, 2):
            params = d.defaults()
            editor = fx.ParamEditor(d, params, level=level)
            assert set(editor.controls) == {p.key for p in visible_params(d, level)}
            if level < 2:
                editor._toggle_all()
            assert set(editor.controls) == {p.key for p in d.params if p.kind != "hidden"}
            for control in editor.controls.values():
                p = control.param
                if p.kind == "choice":
                    value = control.w.currentText()
                elif p.kind == "bool":
                    value = control.w.isChecked()
                else:
                    value = control.spin.value()
                assert value == p.default, (d.id, p.key, value, p.default)
            assert params == d.defaults()
            editor.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_bypass_and_restore_preserve_the_selected_effect(rack):
    rack.list.setCurrentRow(1)
    inst = rack.chain()[1]
    rack.enabled_box.click()
    assert not inst["enabled"] and not rack.apply_btn.isEnabled()
    assert rack.list.item(1).checkState() == Qt.Unchecked
    rack.list.item(1).setCheckState(Qt.Checked)
    assert inst["enabled"] and rack.enabled_box.isChecked()
    rack.refresh()
    assert rack.list.currentRow() == 1
    rack.editor.controls["threshold_db"].spin.setValue(-31)
    assert inst["params"]["threshold_db"] == -31
    rack.reset_btn.click()
    assert inst["params"] == REGISTRY["compressor"].defaults()
    assert not rack.reset_btn.isEnabled()


def test_pending_edit_belongs_to_original_track(rack):
    a, b = rack.state.project.tracks
    changes = []
    rack.state.track_modified.connect(changes.append)
    key, control = next(iter(rack.editor.controls.items()))
    control.spin.setValue(-5)
    rack.state.set_current_track(b.id)
    assert a.fx[0]["params"][key] == -5 and b.fx[0]["params"][key] != -5
    assert changes == [a.id] and not rack._debounce.isActive()
    rack.master_btn.click()
    assert rack.preset.currentText() == "Mastering"
    rack.master_btn.click()
    assert rack.preset.currentText() in fx.presets.STYLES


def test_reset_preserves_hidden_data_and_can_clear_pro_eq(rack):
    for eid, data in (("vst3", dict(plugin_name="Sample", path="file", state="opaque")),
                      ("match_eq", dict(curve=[1., 3.], reference="Sample")),
                      ("sidechain_duck", dict(detector_source="lead")),
                      ("audition_fx", dict(name="Original", raw={"mode": 1}))):
        inst = new_instance(eid, **data)
        assert fx.FXRack._defaults(inst) == inst["params"]
    rack._add("eq")
    rack.commit_pro_eq(rack.list.currentRow(), [], -2.)
    assert rack.reset_btn.isEnabled()
    rack.reset_btn.click()
    assert rack.chain()[rack.list.currentRow()]["params"] == REGISTRY["eq"].defaults()
