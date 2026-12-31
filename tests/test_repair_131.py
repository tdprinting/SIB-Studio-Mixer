"""Run the modal Repair Review workflow with deterministic worker/UI handoffs."""
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QWidget

from sib_studio.core import project as project_model
from sib_studio.core.project import Clip, Project
from sib_studio.gui import repair_review
from sib_studio.gui.main_window import MainWindow
from sib_studio.gui.state import StudioState
from sib_studio.gui.workers import run_task


class _Job:
    def __init__(self, worker, done, failed, on_interrupted):
        self.worker, self.done, self.failed = worker, done, failed
        self.interrupted = on_interrupted
        self.cancelled = False

    def run(self, before_done=None):
        try:
            result = self.worker(self)
        except InterruptedError:
            self.interrupted()
        except OSError as exc:
            self.failed(str(exc))
        else:
            if before_done:
                before_done()
            self.done(result)


class _Studio(QWidget):
    _busy = _was_playing = False

    def _cur(self):
        return self.track

    def _sel_clips(self):
        return []

    def _audition_preparing(self):
        return False

    def stop_take_audition(self):
        self.engine.take_audition = None
        self._fx_preview.playback_ended()

    def start_take_audition(self, buffers, side):
        self.heard = buffers
        self.engine.take_audition = SimpleNamespace(side=side)


@pytest.fixture
def studio(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(repair_review, "run_task", _Job)
    monkeypatch.setattr(repair_review, "QTimer", SimpleNamespace(singleShot=lambda *_: None))
    host = _Studio()
    host.state = StudioState()
    host.engine = SimpleNamespace(playing=False, recording=False, take_audition=None)
    p = Project("Review", sr=48000, folder=str(tmp_path))
    host.track = p.add_track("Lead")
    x = np.zeros((4200, 2), np.float32)
    x[1500, 0] = .95
    x[3000, 1] = .99
    host.clip = p.add_clip_from_array(host.track, x, 800, "Take")
    host.clip.src_in, host.clip.length = 500, 3400
    host.track.clips.append(Clip(host.clip.file_id, 5000, 4200))
    host.state.set_project(p)
    host.state.sel_start, host.state.sel_end = 1400, 2300
    host.messages = []
    host.state.status.connect(host.messages.append)
    yield host
    host.deleteLater()
    app.processEvents()


def _review(studio, monkeypatch, during, mode="declick"):
    def run_dialog(dialog):
        dialog.scan()
        dialog._job.run()
        assert dialog.candidates.topLevelItemCount() == 1
        assert not dialog.apply.isEnabled()
        dialog._check_all(True)
        during(dialog)
        return dialog.result()

    monkeypatch.setattr(repair_review.RepairReviewDialog, "exec", run_dialog)
    MainWindow._review_repairs(studio, mode)


def test_repair_preview_disk_retry_undo_redo_and_reopen(studio, monkeypatch, tmp_path):
    p = studio.state.project
    old = studio.clip.file_id
    original = p.pool.get(old).copy()

    def during(dialog):
        dialog._listen(1)
        dialog._listen(2)
        assert studio.engine.take_audition.side == 2
        dry, wet, diff = studio.heard
        np.testing.assert_allclose(dry - wet, diff, atol=1e-7)
        assert len(dry) == studio.clip.length and np.max(diff) > .8

        def fail(*args):
            raise OSError("No space")

        with monkeypatch.context() as patch:
            patch.setattr(project_model, "save_audio", fail)
            dialog._apply()
            assert studio.engine.take_audition is None
            dialog._job.run()
            assert dialog.apply.isEnabled() and "No space" in dialog.status.text()
            assert not studio.state.undo.can_undo()
            assert len(list(tmp_path.rglob("*.wav"))) == 1
        dialog._apply()
        dialog._job.run()
        assert set(p.pool.files) == {old}

    _review(studio, monkeypatch, during)
    new = studio.clip.file_id
    assert new != old and studio.track.clips[1].file_id == old
    np.testing.assert_array_equal(p.pool.get(old), original)
    np.testing.assert_array_equal(p.pool.get(new)[:, 1], original[:, 1])
    assert p.pool.get(new)[1500, 0] == 0
    assert studio.state.undo.do_undo() == "Repair clip audio"
    assert p.tracks[0].clips[0].file_id == old and not studio.state.undo.can_undo()
    assert studio.state.undo.do_redo() == "Repair clip audio"
    assert p.tracks[0].clips[0].file_id == new
    reopened = Project.open(p.save())
    np.testing.assert_array_equal(reopened.pool.get(new), p.pool.get(new))


@pytest.mark.parametrize("action", [
    "cancel_during_write", "cancel_before_delivery", "project", "folder", "rate",
    "trim", "replaced_clip", "shutdown", "reject",
])
def test_unused_repair_never_enters_pool_or_undo(studio, monkeypatch, tmp_path, action):
    p = studio.state.project
    old = studio.clip.file_id
    original_files = set(tmp_path.rglob("*.wav"))
    undo = studio.state.undo
    undo.push("Prior mix")
    undo.do_undo()
    studio.track = p.tracks[0]
    studio.clip = studio.track.clips[0]

    def during(dialog):
        dialog._apply()
        cancel = dialog.buttons.button(QDialogButtonBox.Cancel)
        assert cancel.isEnabled()
        if action == "cancel_during_write":
            save = project_model.save_audio

            def cancel_write(*args):
                cancel.click()
                save(*args)

            monkeypatch.setattr(project_model, "save_audio", cancel_write)
        dialog._job.run(cancel.click if action == "cancel_before_delivery" else None)
        assert set(p.pool.files) == {old}
        if action.startswith("cancel"):
            assert not dialog.result() and dialog.file_update is None
            return
        assert len(list(tmp_path.rglob("*.wav"))) == 2
        if action == "project":
            studio.state.set_project(Project("Other", folder=str(tmp_path / "other")))
        elif action == "folder":
            p.folder = str(tmp_path / "elsewhere")
        elif action == "rate":
            p.sr = 44100
        elif action == "trim":
            studio.clip.src_in += 1
        elif action == "replaced_clip":
            studio.track.clips[0] = Clip.from_dict(studio.clip.to_dict())
        elif action == "shutdown":
            studio._session_closed = True
        elif action == "reject":
            dialog.reject()

    _review(studio, monkeypatch, during)
    assert set(tmp_path.rglob("*.wav")) == original_files
    assert set(p.pool.files) == set(p.pool.cache) == {old}
    assert studio.clip.file_id == old
    assert not undo.can_undo() and undo.can_redo()


def test_unchanged_plateau_can_trim_gain_without_copying_audio(studio, monkeypatch, tmp_path):
    p = studio.state.project
    fid = studio.clip.file_id
    x = np.zeros((4200, 1), np.float32)
    x[1500:1510] = .95  # Zero slope on both shoulders leaves this plateau unchanged.
    studio.clip.file_id = p.pool.add_array(x, "Flat")
    flat = studio.clip.file_id

    def during(dialog):
        dialog._apply()
        dialog._job.run()
        assert "No changes" in dialog.status.text()
        assert not studio.state.undo.can_undo()
        dialog.trim.setChecked(True)
        dialog._apply()
        dialog._job.run()

    _review(studio, monkeypatch, during, "declip")
    assert set(p.pool.files) == {fid, flat} and len(list(tmp_path.rglob("*.wav"))) == 2
    assert studio.clip.file_id == flat and studio.clip.gain_db < 0
    assert studio.state.undo.do_undo() == "Repair clip audio"
    assert p.tracks[0].clips[0].gain_db == 0
    assert studio.state.undo.do_redo() == "Repair clip audio"
    assert p.tracks[0].clips[0].gain_db == studio.clip.gain_db


def test_late_scan_cannot_replace_other_source(studio, monkeypatch):
    studio.state.sel_end = 9000

    def switch(dialog):
        dialog.scan()
        dialog._job.run(lambda: dialog.source_pick.setCurrentIndex(1))
        assert not dialog.apply.isEnabled()
        assert not dialog.candidates.topLevelItemCount()
        dialog.scan()
        dialog._job.run(dialog.reject)
        assert not dialog.candidates.topLevelItemCount()
        return dialog.result()

    monkeypatch.setattr(repair_review.RepairReviewDialog, "exec", switch)
    MainWindow._review_repairs(studio)
    assert not studio.state.undo.can_undo()


@pytest.mark.parametrize("reject", [True, False])
def test_replaced_output_is_never_adopted_or_removed(studio, monkeypatch, tmp_path, reject):
    p = studio.state.project
    old = studio.clip.file_id
    replacement = b"another recording"

    def during(dialog):
        dialog._apply()
        dialog._job.run()
        draft = dialog.file_update
        target = Path(draft.pool.path(draft.file_id))
        other = tmp_path / "unrelated.wav"
        other.write_bytes(replacement)
        other.replace(target)
        if reject:
            dialog.reject()

    _review(studio, monkeypatch, during)
    assert set(p.pool.files) == {old} and studio.clip.file_id == old
    assert not studio.state.undo.can_undo()
    assert replacement in [path.read_bytes() for path in tmp_path.rglob("*.wav")]


def test_changed_source_invalidates_audition_and_apply(studio, monkeypatch):
    def during(dialog):
        path = Path(studio.state.project.pool.path(studio.clip.file_id))
        path.write_bytes(b"changed outside the session")
        dialog._listen(1)
        assert studio.engine.take_audition is None
        assert not dialog.apply.isEnabled()
        assert "source changed" in dialog.status.text()
        dialog.reject()

    _review(studio, monkeypatch, during)
    assert not studio.state.undo.can_undo()


def test_real_qt_worker_accepts_one_repair(studio, monkeypatch):
    monkeypatch.setattr(repair_review, "run_task", run_task)
    monkeypatch.setattr(repair_review, "QTimer", QTimer)
    old = studio.clip.file_id
    watchdog, select = QTimer(), QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(lambda: studio._fx_preview.reject())

    def check_ready():
        dialog = studio._fx_preview
        if dialog._job is None and dialog.candidates.topLevelItemCount():
            select.stop()
            dialog.check_all.click()
            dialog.apply.click()

    select.timeout.connect(check_ready)
    select.start(10)
    watchdog.start(10000)
    try:
        MainWindow._review_repairs(studio)
    finally:
        select.stop()
        watchdog.stop()
    assert studio.clip.file_id != old and len(studio.state.undo.undo) == 1
    assert studio.state.project.pool.get(studio.clip.file_id)[1500, 0] == 0
