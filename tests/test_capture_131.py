"""Synthetic capture failure and recovery, with no real device or dialogs."""
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core import capture, project
from sib_studio.gui import features, main_window as ui
from sib_studio.gui.state import StudioState


class Session:
    stop = ui.MainWindow.stop
    save = ui.MainWindow.save
    save_as = ui.MainWindow.save_as
    _save_pending_recording = ui.MainWindow._save_pending_recording
    _finish_before_leaving = ui.MainWindow._finish_before_leaving


@pytest.fixture
def session(tmp_path, monkeypatch):
    win = Session()
    win.state = StudioState()
    song = project.Project("Vocals", sr=16000, folder=str(tmp_path / "session"))
    win.rec_track = song.add_track("Main")
    win._rec_tracks = {"one": win.rec_track, "two": song.add_track("Harmony")}
    song.save()
    win.state.set_project(song)
    win.changes = []
    win.state.track_modified.connect(win.changes.append)
    win._pending_recording = win._live_cancel = win._rehearsal = None
    win._busy = win._saving_recording = False
    win._was_playing = True
    win.play_start = 112
    win._add_recent = lambda *args: None
    win._update_title = win._update_input_meter = win._set_playing = lambda *args: None
    win._audition_preparing = lambda: False
    win._maybe_save = lambda: pytest.fail("An unresolved take must block navigation")
    win.auto = SimpleNamespace(auto_take=SimpleNamespace(isChecked=lambda: False))
    win.timeline = SimpleNamespace(rebuild=lambda: None, lanes=SimpleNamespace(invalidate=lambda: None))
    win.rec_btn = SimpleNamespace(setChecked=lambda value: None)
    win.engine = SimpleNamespace(
        recording=True, playing=True, rec_end=None, take_audition=None, capture_gaps={}, _streams=[],
        person_takes={"one": [(112, np.full(4096, .1, np.float32)), (0, np.full(4100, .2, np.float32))],
                      "two": [(140, np.full(4300, -.5, np.float32))]})

    def finish():
        win.engine.recording = win.engine.playing = False
        return win.engine.person_takes["one"]

    win.engine.stop = finish
    win.errors = []
    monkeypatch.setattr(ui, "QTimer", SimpleNamespace(singleShot=lambda *args: None))
    monkeypatch.setattr(ui.QMessageBox, "critical",
                        lambda *args: win.errors.append(args[2]) or ui.QMessageBox.Cancel)
    monkeypatch.setattr(ui.QMessageBox, "information", lambda *args: None)
    return win


def assert_takes(song):
    assert [track.name for track in song.tracks] == ["Main", "Harmony"]
    assert [[clip.take for clip in t.clips] for t in song.tracks] == [[1, 2], [1]]
    clips = [clip for track in song.tracks for clip in track.clips]
    assert [(c.start, c.length) for c in clips] == [(112, 4096), (0, 4100), (140, 4300)]
    for clip, level in zip(clips, (.1, .2, -.5)):
        np.testing.assert_array_equal(song.pool.get(clip.file_id), np.full((clip.length, 1), level, np.float32))


def test_late_disk_failure_keeps_every_lane_and_blocks_discard_until_retry(session, monkeypatch):
    song = session.state.project
    saved = Path(song.saved_path).read_bytes()
    write = project.save_audio
    calls = []

    def fail_late(*args):
        calls.append(args[0])
        if len(calls) >= 3:
            raise OSError("Disk full")
        return write(*args)

    monkeypatch.setattr(project, "save_audio", fail_late)
    assert not session._finish_before_leaving()
    assert len(session.errors) == 1 and "Cancel keeps the takes in memory" in session.errors[0]
    pending = session._pending_recording
    assert pending and len(pending.lanes) == 2 and not session._was_playing
    assert not any(t.clips for t in song.tracks) and not session.changes
    assert not song.pool.files and not song.pool.cache and not list(Path(song.folder).rglob("*.wav"))
    assert not session.state.undo.can_undo()
    session.engine.person_takes.clear()  # Playback can reset the engine's own capture references.
    song.dirty = True
    song.lyrics["text"] = "Keep this draft"
    ui.MainWindow._do_autosave(session)
    assert not session.save() and not session.save_as()
    ui.MainWindow._start(session, True)
    ignored = []
    ui.MainWindow.closeEvent(session, SimpleNamespace(ignore=lambda: ignored.append(True)))
    assert ignored and session._pending_recording is pending and not session._saving_recording
    assert Path(song.saved_path).read_bytes() == saved
    monkeypatch.setattr(project, "save_audio", write)
    assert session.save() and session._pending_recording is None
    assert_takes(project.Project.open(song.saved_path))
    assert len(song.pool.files) == 3 and len(session.state.undo.undo) == 1
    assert session.changes == [t.id for t in song.tracks]
    assert session.state.undo.do_undo() == "Record"
    assert not any(t.clips for t in song.tracks)
    assert session.state.undo.do_redo() == "Record"
    assert_takes(song)


def test_retry_preserves_short_punch_and_reentrant_close_cannot_duplicate_audio(session, monkeypatch):
    song = session.state.project
    session._rec_tracks = {}
    session.engine.rec_end = 252
    session.engine.person_takes["one"] = [(112, np.arange(140, dtype=np.float32) / 200)]
    session.engine.capture_gaps = {"one": [(2, 4)]}
    session.auto.auto_take.isChecked = lambda: True
    write = song.pool.add_arrays

    def fail_once(items):
        monkeypatch.setattr(song.pool, "add_arrays", write)
        raise OSError("Network drive unavailable")

    def retry(*args):
        assert not session._finish_before_leaving()
        return ui.QMessageBox.Retry

    monkeypatch.setattr(song.pool, "add_arrays", fail_once)
    monkeypatch.setattr(ui.QMessageBox, "critical", retry)
    session.stop()
    assert session._pending_recording is None and len(song.pool.files) == 1
    clip, = song.tracks[0].clips
    assert (clip.start, clip.length, clip.take, clip.fade_in, clip.fade_out) == (112, 140, 1, 35, 35)
    assert session.state.undo.do_undo() == "Punch in" and not song.tracks[0].clips


def test_rescue_new_project_when_original_drive_is_unavailable(session, tmp_path, monkeypatch):
    song = session.state.project
    saved = Path(song.saved_path).read_bytes()

    def disconnected(items):
        raise OSError("Drive unavailable")

    monkeypatch.setattr(song.pool, "add_arrays", disconnected)
    actions = iter((ui.QMessageBox.Save,))
    monkeypatch.setattr(ui.QMessageBox, "critical", lambda *args: next(actions))
    monkeypatch.setattr(ui.QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
    session.stop()
    assert not session._pending_recording and not session.state.undo.can_undo()
    assert not song.pool.files and not any(t.clips for t in song.tracks)
    assert Path(song.saved_path).read_bytes() == saved
    rescued, = tmp_path.glob("SIB Recovered Vocals */Recovered Vocals.sibproj")
    assert len(list(rescued.parent.rglob("*.wav"))) == 3
    copy = project.Project.open(rescued)
    assert copy.sr == song.sr and not copy.master_fx and not any(track.fx for track in copy.tracks)
    assert_takes(copy)


def test_failed_separate_rescue_retains_buffers_and_r_retries_only(session, tmp_path, monkeypatch):
    write = project.save_audio
    def fail_write(*args):
        raise OSError("Disk full")

    monkeypatch.setattr(project, "save_audio", fail_write)
    actions = iter((ui.QMessageBox.Save, ui.QMessageBox.Cancel))
    monkeypatch.setattr(ui.QMessageBox, "critical", lambda *args: next(actions))
    monkeypatch.setattr(ui.QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
    session.stop()
    assert session._pending_recording and not list(tmp_path.rglob("*.wav"))
    monkeypatch.setattr(project, "save_audio", write)
    ui.MainWindow._start(session, True)
    assert_takes(session.state.project)
    assert not session._pending_recording and not session.engine.recording


def test_retry_requires_original_song_rate_and_lane(session, tmp_path):
    song = session.state.project
    pending = capture.PendingRecording(song, [(session.rec_track, session.engine.person_takes["one"])])
    other = project.Project(folder=str(tmp_path / "other"))
    with pytest.raises(ValueError):
        pending.publish(other, None)
    song.sr = 48000
    with pytest.raises(ValueError):
        pending.publish(song, None)
    song.sr = 16000
    song.tracks.pop(0)
    with pytest.raises(ValueError):
        pending.publish(song, None)
    assert not song.pool.files and not other.pool.files


def test_async_audition_import_does_not_replace_a_new_recording(session, monkeypatch):
    source = session.state.project
    session.engine.playing = session.engine.recording = False
    session.stop = lambda: None
    done = []
    monkeypatch.setattr(features.audition_import, "session_state", lambda path: "current")
    monkeypatch.setattr(features, "run_task", lambda job, ready, *args: done.append(ready))
    session._error = pytest.fail
    features.FeatureMixin._open_sesx(session, "Other.sesx")
    session._capture_generation = 1
    done[0]((None, None))
    assert session.state.project is source
