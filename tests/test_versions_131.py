"""Version isolation and undo on synthetic projects with no device access."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from sib_studio.core import versions
from sib_studio.core.project import Project
from sib_studio.gui import features
from sib_studio.gui.main_window import MainWindow
from sib_studio.gui.state import StudioState


@pytest.fixture
def song(tmp_path):
    project = Project("First", sr=48000, folder=str(tmp_path))
    project.add_track("Lead")
    project.save(tmp_path / "First.sibproj")
    return project


@pytest.fixture
def studio(song):
    state = StudioState()
    state.set_project(song)
    noop = lambda: None
    panel = SimpleNamespace(rebuild=noop, refresh=noop, sync=noop)
    window = SimpleNamespace(state=state, _busy=False, _update_undo=noop, _typing=lambda: False,
                             timeline=panel, mixer=panel, fx=panel, breaths=panel, auto=panel,
                             engine=SimpleNamespace(recording=False, playing=False, take_audition=None, loop=None))
    window._after_undo = lambda label: MainWindow._after_undo(window, label)
    return window


def test_same_second_and_label_keep_both_versions(song, monkeypatch):
    monkeypatch.setattr(versions.time, "strftime", lambda *args: "20261230-123456")
    first = versions.save_version(song, "Mix")
    song.add_track("Harmony")
    second = versions.save_version(song, "Mix")
    assert first != second and len(versions.list_versions(song)) == 2
    versions.restore(song, first)
    assert len(song.tracks) == 1
    versions.restore(song, second)
    assert len(song.tracks) == 2


def test_same_folder_and_display_title_cannot_cross_restore(song, tmp_path):
    first = versions.save_version(song, "First mix")
    song.save(tmp_path / "Second.sibproj")
    song.name = "First"
    song.add_track("Extra")
    second = versions.save_version(song, "Second mix")
    assert [v["path"] for v in versions.list_versions(song)] == [second]
    original = Project.open(tmp_path / "First.sibproj")
    assert [v["path"] for v in versions.list_versions(original)] == [first]
    with pytest.raises(ValueError, match="belong"):
        versions.restore(song, first)
    assert len(song.tracks) == 2
    song.name = "Current display name"
    versions.restore(song, second)
    assert song.name == "Current display name" and song.saved_path == tmp_path / "Second.sibproj"


def test_legacy_snapshot_remains_visible_only_in_its_song(song, tmp_path):
    old = tmp_path / "Versions" / "20251220-095600_Verse.json"
    song._write_snapshot(old, {"name": "Verse", "state": song.to_dict()})
    song.add_track("Extra")
    assert versions.list_versions(song)[0]["path"] == str(old)
    versions.restore(song, old)
    assert len(song.tracks) == 1
    song.save(tmp_path / "Other.sibproj")
    assert not versions.list_versions(song)
    with pytest.raises(ValueError):
        versions.restore(song, old)


def test_restore_undo_redo_refresh_writing_and_preserve_save_as(studio, song, tmp_path):
    seen = []
    studio.state.project_replaced.connect(lambda: seen.append(song.lyrics["text"]))
    song.lyrics.update(text="Earlier", timings={"0": 8000})
    song.checklist["demo"] = True
    snapshot = versions.save_version(song, "Before take")
    song.lyrics.update(text="New verse", timings={"0": 17000})
    song.checklist["demo"] = False
    song.add_track("Take")
    assert MainWindow.restore_version(studio, snapshot)
    assert song.lyrics["text"] == "Earlier" and song.checklist["demo"] and len(song.tracks) == 1
    backup, = [v for v in versions.list_versions(song) if v["auto"]]
    assert json.loads(Path(backup["path"]).read_text(encoding="utf8"))["state"]["lyrics"]["text"] == "New verse"
    song.save(tmp_path / "Renamed.sibproj")
    MainWindow.undo(studio)
    assert song.lyrics["timings"] == {"0": 17000} and not song.checklist["demo"] and len(song.tracks) == 2
    MainWindow.redo(studio)
    assert song.lyrics["timings"] == {"0": 8000} and song.checklist["demo"] and len(song.tracks) == 1
    assert song.name == "Renamed" and song.saved_path == tmp_path / "Renamed.sibproj"
    assert seen == ["Earlier", "New verse", "Earlier"]
    studio.state.push_undo("Change level")
    song.tracks[0].volume_db = -8.5
    song.lyrics["text"] = "Still writing"
    song.checklist["demo"] = False
    MainWindow.undo(studio)
    MainWindow.redo(studio)
    assert song.lyrics["text"] == "Still writing" and not song.checklist["demo"] and len(seen) == 3


@pytest.mark.parametrize("problem", ["rate", "missing", "malformed", "backup"])
def test_bad_restore_keeps_unmodified_song_and_redo_history(studio, song, monkeypatch, problem):
    snapshot = Path(versions.save_version(song, "Earlier"))
    data = json.loads(snapshot.read_text(encoding="utf8"))
    state = data["state"]
    if problem == "rate":
        state["sr"] = 44100
    if problem == "missing":
        state["files"]["missing"] = {"path": "Audio/take.wav"}
        state["tracks"][0]["clips"] = [dict(file_id="missing", start=0, length=100)]
    if problem == "malformed":
        state["markers"] = [{"invalid": 1}]
    if problem == "backup":
        def fail(*args, **kwargs):
            raise OSError("Disk full")
        monkeypatch.setattr(versions, "save_version", fail)
    song._write_snapshot(snapshot, data)
    studio.state.push_undo("Add lane")
    song.add_track("Extra")
    studio.state.undo.do_undo()
    song.lyrics["text"] = "Do not overwrite"
    song.dirty = False
    prior = song.tracks[0]
    warnings = []
    monkeypatch.setattr(features.QMessageBox, "warning", lambda *args: warnings.append(args))
    assert not MainWindow.restore_version(studio, snapshot)
    assert warnings and song.lyrics["text"] == "Do not overwrite"
    assert song.tracks[0] is prior and not song.dirty and song.sr == 48000
    assert studio.state.undo.can_redo() and not studio.state.undo.can_undo()
    assert len(versions.list_versions(song)) == 1
