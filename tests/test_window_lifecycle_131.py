"""Exercise Windows panel lifetime and delayed audio jobs without hardware."""
import os
from pathlib import Path
import threading
from unittest.mock import Mock
import weakref

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
from PySide6.QtCore import QEvent, QEventLoop, QThreadPool, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from shiboken6 import isValid

from sib_studio.core import project, projects
from sib_studio.gui import dialogs, glass, library_panels as library, workers
from sib_studio.gui.state import StudioState


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path / "ui.ini"))
    application = QApplication.instance() or QApplication([])
    yield application
    application.sendPostedEvents(None, QEvent.DeferredDelete)


def test_project_name_is_portable_and_never_replaces_an_existing_song(app, tmp_path, monkeypatch):
    errors = []
    monkeypatch.setattr(dialogs.QMessageBox, "warning", lambda *a: errors.append(a[2]))
    with dialogs.temporary_dialog(dialogs.NewProjectDialog(str(tmp_path))) as d:
        d.name.setText("../One Night: 3am?")
        safe = d.project_name()
        assert safe and not any(x in safe for x in "/\\:?") and len(safe) <= 90
        assert safe + ".sibproj" in d.filename_hint.text() and not d.filename_hint.isHidden()
        folder = tmp_path / safe
        folder.mkdir()
        target = folder / (safe + ".sibproj")
        target.write_bytes(b"original")
        d.accept()
        assert not d.result() and target.read_bytes() == b"original" and "already exists" in errors.pop()
        d.dir.setText(" ")
        d.accept()
        assert not d.result() and "folder" in errors.pop()
        d.dir.setText(str(tmp_path))
        d.name.setText("Clean")
        d.accept()
        assert d.result() == d.DialogCode.Accepted and d.filename_hint.isHidden()
    song = project.Project("../../Bad:Song", folder=str(tmp_path))
    with dialogs.temporary_dialog(dialogs.ExportDialog(song, False)) as export:
        output = Path(export.path.text())
        assert output.parent == tmp_path / "Exports" and ":" not in output.name
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    assert not isValid(d) and not isValid(export)


def test_polish_only_creates_one_ripple_when_motion_is_enabled(app, monkeypatch):
    b = QPushButton("Listen")
    events = []
    original = glass.ButtonRipple._trigger_ripple

    def observe(self, position):
        events.append(position)
        original(self, position)

    monkeypatch.setattr(glass.ButtonRipple, "_trigger_ripple", observe)
    monkeypatch.setattr(glass, "_reduced", True)
    try:
        glass.polish_buttons(b)
        glass.polish_buttons(b)
        QTest.mouseClick(b, Qt.LeftButton)
        assert not b.findChildren(glass.ButtonRipple)
        glass.set_reduced_motion(False)
        QTest.mouseClick(b, Qt.LeftButton)
        assert len(events) == len(b.findChildren(glass.ButtonRipple)) == 1
        glass.polish_buttons(b)
        QTest.mouseClick(b, Qt.LeftButton)
        assert len(events) == 2 and len(b.findChildren(glass.ButtonRipple)) == 1
    finally:
        b.deleteLater()


@pytest.fixture
def queued(app, monkeypatch):
    jobs = []
    monkeypatch.setattr(library, "run_task", lambda job, done, fail: jobs.append((job, done, fail)))
    monkeypatch.setattr(library, "sd", Mock())
    yield jobs
    if library._Preview.active:
        library._Preview.active.stop()


def test_library_delayed_results_do_not_play_after_stop_switch_or_new_preview(queued, monkeypatch):
    monkeypatch.setattr(library.beats, "list_beats", lambda *a: [
        dict(name="South", id=1), dict(name="North", id=2)])
    state = StudioState()
    panel = library.BeatPanel(state)
    try:
        a = np.array([-1.2, .2], dtype=np.float32)
        panel._preview()
        panel._player.stop()
        queued.pop()[1](a)
        panel._preview()
        panel.list.setCurrentRow(1)
        queued.pop()[1](a)
        panel._preview()
        state.project_replaced.emit()
        queued.pop()[1](a)
        panel._preview()
        panel._preview()
        queued.pop(0)[1](a)
        library.sd.play.assert_not_called()
        queued.pop()[1](a)
        library.sd.play.assert_called_once()
        assert library.sd.play.call_args.args[0][0] == -1 and a[0] < -1
        other = library._Preview()
        token = other.begin()
        library.sd.stop.assert_called_once()
        panel._player.stop()
        assert other.current(token)
    finally:
        panel.deleteLater()


@pytest.mark.parametrize("dismiss", ["close", "destroy", "empty"])
def test_project_filter_coalesces_requests_and_discards_stale_waveforms(
        app, tmp_path, monkeypatch, queued, dismiss):
    monkeypatch.setattr(project, "default_projects_dir", lambda: str(tmp_path))
    paths = [project.Project(name, folder=str(tmp_path/name)).save() for name in ("Blue", "Orange")]
    monkeypatch.setattr(projects, "find_projects", lambda *a: paths)
    panel = library.ProjectManager(StudioState())

    def fire():
        panel._load_delay.stop()
        panel._load_wave()

    try:
        assert panel._load_delay.isActive() and not queued and not panel.play_btn.isEnabled()
        fire()
        before = panel.cur
        panel.search.setText(before["name"][:3])
        assert not panel._load_delay.isActive() and len(queued) == 1
        panel.search.clear()
        panel.list.setCurrentRow(1 - panel.list.currentRow())
        fire()
        assert len(queued) == 1 and panel.cur is not before
        data = (np.ones((8, 2), np.float32), 24000, "master", [1, 2])
        queued.pop()[1](data)
        assert len(queued) == 1 and not panel.play_btn.isEnabled()
        if dismiss == "close":
            panel.accept()
        elif dismiss == "destroy":
            panel.deleteLater()
            app.sendPostedEvents(None, QEvent.DeferredDelete)
        else:
            panel.search.setText("no results")
        queued.pop()[1](data)
        assert panel._preview_audio is None and not queued
        if dismiss == "empty":
            panel.search.clear()
            fire()
            queued.pop()[1](data)
            assert panel.play_btn.isEnabled() and "master" in panel.prev_lbl.text()
            panel._preview()
            panel.accept()
            library.sd.stop.assert_called_once()
            assert panel._preview_audio is None
    finally:
        if isValid(panel):
            panel.deleteLater()


@pytest.mark.parametrize("result", ["ok", "error", "cancel"])
def test_worker_releases_callbacks_on_ui_thread_after_every_exit(app, result):
    thread = threading.get_ident()
    received = []
    destroyed = []
    loop = QEventLoop()
    timer = QTimer(loop)
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)

    def job(task):
        if result == "error":
            raise ValueError("test error")
        if result == "cancel":
            raise InterruptedError()
        return result

    def note(value):
        received.append((threading.get_ident(), value))
        loop.quit()

    task = workers.run_task(job, note, lambda tb: note("error" if "test error" in tb else tb),
                            on_interrupted=lambda: note("cancel"))
    task.signals.destroyed.connect(lambda: destroyed.append(threading.get_ident()))
    timer.start(10000)
    loop.exec()
    # No additional event loop turn should be needed to release the task.
    assert task not in workers._KEEP
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    assert received == [(thread, result)]
    assert destroyed == [thread] and not isValid(task.signals)


def test_worker_stays_alive_while_its_callback_pumps_ui_events(app, monkeypatch):
    # Queue all the worker's events before entering the UI loop. A separate
    # cleanup event would run inside a dialog opened by the callback.
    pool = QThreadPool()
    factory = Mock()
    factory.globalInstance.return_value = pool
    monkeypatch.setattr(workers, "QThreadPool", factory)
    seen = []
    released = []

    def done(value):
        app.processEvents()
        seen.append((value, task in workers._KEEP, isValid(task.signals)))

    def schedule():
        audio = np.zeros((8, 2), np.float32)
        ref = weakref.ref(audio, lambda _: released.append(threading.get_ident()))

        def run(_, source, *, reference):
            return "ready" if source is reference is audio else "wrong recording"

        return workers.run_task(run, done, None, None, audio, reference=audio), ref

    task, audio = schedule()
    assert pool.waitForDone(10000)
    assert audio() is not None
    # A panel may still cancel after run() returns, before delivery.
    task.cancelled = True
    app.processEvents()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    assert seen == [("ready", True, True)]
    assert task not in workers._KEEP and not isValid(task.signals)
    assert audio() is None and released == [threading.get_ident()]
    handle = weakref.ref(task)
    del task
    assert handle() is None
