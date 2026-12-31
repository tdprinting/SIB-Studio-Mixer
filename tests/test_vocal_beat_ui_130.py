"""Desktop vocal workflow with real SIB files and an in-memory output device."""
import os
import sys
from types import SimpleNamespace

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QWidget, QMessageBox

from sib_studio.core.beatgen import engine as E
from sib_studio.core.project import Project
from sib_studio.gui import vocal_beat as ui
from sib_studio.gui.state import StudioState


def _song(path):
    p = Project("Singer", sr=12000, folder=str(path))
    p.bpm = 120.
    p.add_track("Guide", "beat")
    for phrase in ("First", "Second"):
        lead = p.add_track(phrase)
        t = np.arange(4200)/p.sr
        for i, hz in enumerate((220, 261.625, 329.628, 220, 329.628, 261.625)):
            pcm = .31*np.sin(2*np.pi*t*hz)*np.minimum(1,t*80)*np.minimum(1,(.35-t)*80)
            p.add_clip_from_array(lead, pcm.astype("f"), 880+i*6000, "Word", take=i+1)
    p.save()
    return p


@pytest.fixture
def booth(tmp_path,monkeypatch):
    app = QApplication.instance() or QApplication([])
    p = _song(tmp_path/"Local")
    state = StudioState()
    state.set_project(p)
    lead = p.tracks[-1]
    state.set_current_track(lead.id)
    state.selected_clips = {lead.clips[-1].id}
    panel = QWidget()
    panel.state = state
    panel.preview_btn = SimpleNamespace(setChecked=lambda value: None)
    panel._status = state.status.emit
    calls = []
    def preview_output(rate,callback):
        assert rate == p.sr
        calls.append(callback)
        return SimpleNamespace(start=lambda: None,stop=lambda: None,close=lambda: None)
    panel.win = SimpleNamespace(engine=SimpleNamespace(preview_output=preview_output))

    def immediate(job,done,error,progress):
        # Exercise closures on the test thread, without wall-clock timeouts.
        task = SimpleNamespace(report=progress,cancelled=False)
        done(job(task))
        return task
    monkeypatch.setattr(ui,"run_task",immediate)
    monkeypatch.setitem(sys.modules,"sounddevice",SimpleNamespace(CallbackStop=StopIteration))
    dlg = ui.VocalBeatDialog(panel)
    yield dlg,calls
    dlg.reject()
    dlg.deleteLater()
    panel.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)


def test_selected_clip_project_grid_and_manual_tempo(booth):
    dlg,_=booth
    tr=dlg.project.tracks[-1]
    assert dlg.takes.currentData()==f"clip:{tr.id}:{tr.clips[-1].id}"
    dlg.panel.state.selected_clips.clear()
    dlg.current.click()
    assert dlg.takes.currentData()=="track:"+tr.id
    dlg.analyze.click()
    assert dlg.make.isEnabled() and dlg.guide and dlg._options().project_grid
    dlg.half.click()
    assert dlg._options().bpm==60. and not dlg._options().project_grid
    dlg.double.click()
    assert dlg._options().bpm==120.
    dlg.length.setCurrentIndex(1)
    assert dlg._options().full_song
    dlg.takes.setCurrentIndex(1)
    assert not dlg.guide and not dlg.make.isEnabled() and not dlg.save.isEnabled()


def test_recall_and_generation_failure_keep_the_previous_mix_selected(booth, monkeypatch):
    dlg,_=booth
    dlg.analyze.click()
    dlg.make.click()
    original=dlg.backing.song
    dlg.make.click()
    second=dlg.backing.song
    assert second is not original and dlg.versions.currentIndex()==1
    dlg.listen.setCurrentIndex(dlg.listen.findData("beat"))
    heard=dlg.preview
    with monkeypatch.context() as m:
        def fail(job,done,error,progress):
            error("Simulated playback failure")
        m.setattr(ui,"run_task",fail)
        dlg.versions.setCurrentIndex(0)
        dlg._recall(0)
        assert dlg.backing.song is second and dlg.versions.currentIndex()==1
        dlg.make.click()
        assert dlg.listen.currentData()=="beat" and dlg.preview is heard
        assert len(dlg._songs)==2 and dlg.save.isEnabled()
    dlg._recall(0)
    assert dlg.backing.song is original and dlg.versions.currentIndex()==0


def test_another_project_to_new_beat_preview_edit_and_undo(booth, tmp_path, monkeypatch):
    dlg,calls=booth
    external=_song(tmp_path/"External")
    path=tmp_path/"External"/"Singer.sibproj"
    before={p:p.read_bytes() for p in path.parent.rglob("*") if p.is_file()}
    dlg.set_source(str(path))
    dlg.analyze.click()
    dlg.style.setCurrentIndex(dlg.style.findData("trap"))
    dlg.make.click()
    assert dlg.preview and dlg.save.isEnabled()
    assert not dlg.compare_timing.isEnabled()
    assert dlg.guide.take.track_id==external.tracks[1].id
    assert dlg.backing.song.plan["style"]=="trap" and not E.voices.active(dlg.backing.song.plan)
    first=dlg.preview.audio.copy()
    dlg.play.click()
    assert calls and dlg._player is not None
    samples=np.empty((1024,2),np.float32)
    calls[-1](samples,1024,None,None)
    assert np.isfinite(samples).all()
    dlg._seek(1.)
    dlg.feel.setCurrentIndex(1)
    dlg.nudge.setValue(32)
    assert dlg._player and not np.array_equal(first,dlg.preview.audio)
    player = dlg._player
    adjusted = dlg.preview.audio.copy()
    assert dlg.compare_timing.isEnabled()
    dlg.compare_timing.click()
    assert dlg._player is player and dlg.listen.currentData() == "original"
    np.testing.assert_array_equal(dlg.preview.audio,first)
    dlg.compare_timing.click()
    assert dlg._player is player and dlg.listen.currentData() == "mix"
    np.testing.assert_array_equal(dlg.preview.audio,adjusted)
    dlg.listen.setCurrentIndex(dlg.listen.findData("beat"))
    assert not dlg.compare_timing.isEnabled()
    assert not np.array_equal(dlg.preview.audio,first)
    dlg.play.click()
    assert dlg._player is None
    original_tracks=len(dlg.project.tracks)
    monkeypatch.setattr(QMessageBox,"question",lambda *args: QMessageBox.Cancel)
    dlg.add.click()
    assert len(dlg.project.tracks)==original_tracks
    monkeypatch.setattr(QMessageBox,"question",lambda *args: QMessageBox.Yes)
    dlg.add.click()
    assert len(dlg.project.tracks)==original_tracks+2
    assert dlg.project.tracks[2].mute and not dlg.project.tracks[3].mute
    assert dlg.panel.state.undo.do_undo()=="Build around a vocal"
    assert len(dlg.project.tracks)==original_tracks
    assert before=={p:p.read_bytes() for p in path.parent.rglob("*") if p.is_file()}
