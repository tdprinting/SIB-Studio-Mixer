"""Coverage for take finalization and the manifest commit boundary."""
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core import project


def test_failed_save_as_keeps_original_manifest_and_audio(tmp_path, monkeypatch):
    song = project.Project("Original", folder=str(tmp_path / "source"))
    track = song.add_track("Lead")
    clip = song.add_clip_from_array(track, np.zeros((64, 1), np.float32), 0, "Vocal")
    original = song.save()
    song.dirty = True
    destination = tmp_path / "copy" / "New Name.sibproj"

    def denied(*args):
        raise PermissionError("Sharing violation")

    with monkeypatch.context() as patch:
        patch.setattr(project.os, "replace", denied)
        with pytest.raises(PermissionError):
            song.save(destination)

    assert (song.name, song.folder, song.saved_path, song.dirty) == ("Original", str(tmp_path / "source"), original, True)
    assert Path(song.pool.path(clip.file_id)).is_file()
    assert not any(p.is_file() for p in destination.parent.rglob("*"))
    song.save(destination)
    reopened = project.Project.open(destination)
    assert reopened.name == "New Name"
    np.testing.assert_array_equal(reopened.pool.get(clip.file_id), song.pool.get(clip.file_id))


def test_unsaved_song_can_be_recovered_and_normal_save_retires_snapshot(tmp_path):
    song = project.Project("Untitled", folder=str(tmp_path))
    song.add_track("Lead")
    recovered = song.save_recovery()
    assert song.name == "Untitled" and song.saved_path is None and song.dirty
    loaded = project.Project.open(recovered)
    assert loaded.tracks[0].name == "Lead"
    song.save(tmp_path / "Song.sibproj")
    assert not Path(recovered).exists()


def test_leave_project_commits_recording_before_asking_about_changes():
    from sib_studio.gui.main_window import MainWindow

    session = SimpleNamespace(engine=SimpleNamespace(recording=True), _busy=False)
    calls = []
    session.stop = lambda: calls.append("commit take")
    session._maybe_save = lambda: calls.append("ask to save") or False
    assert not MainWindow._finish_before_leaving(session)
    assert calls == ["commit take", "ask to save"]


def test_preview_does_not_keep_a_cached_send_when_the_only_source_is_muted(tmp_path):
    from sib_studio.core.effects import new_instance
    from sib_studio.gui.features import FeatureMixin

    song = project.Project(folder=str(tmp_path))
    track = song.add_track("Lead")
    track.fx = []
    track.sends["reverb"] = 0.0
    song.sends["reverb"]["fx"] = [new_instance("gain", gain_db=0.0)]
    song.add_clip_from_array(track, np.full((64, 2), 0.25, np.float32), 0, "Vocal")
    assert song.render_send("reverb")[1].max() > 0
    track.mute = True
    session = SimpleNamespace(state=SimpleNamespace(project=song), _live_mode=lambda: False,
                              ab_dry=False, ref_mode=False)
    entries = FeatureMixin._engine_tracks(session, render=False)
    reverb = next(t for t in entries if t["id"] == "__send_reverb__")
    assert not reverb["audible"] and not len(reverb["data"])
