"""Role shortcuts on timeline and FX panel share the same undoable change."""
import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")

import pytest
from PySide6.QtWidgets import QApplication
from sib_studio.gui.state import StudioState
from sib_studio.gui.timeline import TrackHeader
from sib_studio.gui.fx_panel import FXRack
from sib_studio.core import plugins, vocal_layers as layers
from sib_studio.core.effects import new_instance
from sib_studio.core.project import Project


@pytest.mark.parametrize("role",("Lead","Melody","Ad-lib","Double","Harmony","Hook"))
def test_enhance_compare_and_remove(tmp_path,monkeypatch,role):
    app=QApplication.instance() or QApplication([])
    monkeypatch.setattr(plugins,"available",lambda:False)
    p=Project(folder=str(tmp_path))
    t=p.add_track("Voice")
    manual=new_instance("gain")
    t.fx=[manual]
    state=StudioState()
    state.set_project(p)
    header=TrackHeader(state,t)
    rack=FXRack(state)
    header.role.setCurrentText(role)
    btn=header.kind
    btn._populate()
    options=layers.options_for_role(role)
    actions=btn.menu().actions()
    assert [a.text() for a in actions[1:]]==[o.title for o in options]
    actions[1].trigger()
    assert layers.current_layer(t.fx)==(options[0].id,65)
    assert rack.list.count()==len(t.fx)
    other=rack.vocal_button
    other._populate()
    other._compare()
    assert manual in t.fx and manual["enabled"]
    assert all(not x["enabled"] for x in t.fx if x.get("vocal_layer"))
    other._compare()
    assert all(x["enabled"] for x in t.fx)
    btn._populate()
    btn._apply(options[-1].id,35)
    assert layers.current_layer(t.fx)==(options[-1].id,35)
    other._populate()
    other._apply(None)
    assert t.fx==[manual] and rack.list.count()==1
    header.deleteLater()
    rack.deleteLater()
    app.processEvents()
