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


def test_save_as_recovers_a_played_missing_take_but_never_borrows_another_song(tmp_path, monkeypatch):
    song = project.Project("Session", sr=48000, folder=str(tmp_path / "Source"))
    track = song.add_track("Harmonies")
    take = np.linspace(-1.12, 1.03, 384, dtype=np.float32).reshape(-1, 2)
    clip = song.add_clip_from_array(track, take, 80, "Double")
    original = song.save()
    src = Path(song.pool.path(clip.file_id))
    src.unlink()  # Only the played buffer remains.
    dest = tmp_path / "Another" / "Audio" / src.name
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b"a different take")
    with pytest.raises(FileExistsError, match="missing"):
        song.save(dest.parent.parent / "Session.sibproj")
    assert song.saved_path == original
    assert dest.read_bytes() == b"a different take"
    export = tmp_path / "Rescued" / "Session.sibproj"
    with monkeypatch.context() as patch:
        def disk_full(*args):
            raise OSError("disk full")
        patch.setattr(project, "save_audio", disk_full)
        with pytest.raises(OSError, match="disk full"):
            song.save(export)
    assert song.saved_path == original
    assert not list(export.parent.rglob("*.wav")) and not export.exists()
    song.save(export)
    recovered = project.Project.open(export)
    assert recovered.sr == 48000 and not src.exists()
    np.testing.assert_array_equal(recovered.pool.get(clip.file_id), take)
    # Without audio in memory we can still preserve the edit and missing path.
    cold = project.Project.open(original)
    cold.save(tmp_path / "Offline" / "Session.sibproj")
    assert not Path(cold.pool.path(clip.file_id)).exists()
    assert cold.pool.files[clip.file_id]["path"] == song.pool.files[clip.file_id]["path"]


@pytest.mark.parametrize("batch", [False, True])
def test_import_does_not_publish_wrong_rate_audio_after_background_decode(tmp_path, monkeypatch, batch):
    song = project.Project(sr=44100, folder=str(tmp_path))
    def change_rate(path, target_sr):
        song.sr = 48000
        return np.zeros((882, 2), np.float32), target_sr
    monkeypatch.setattr(project, "load_import", change_rate)
    with pytest.raises(ValueError, match="sample rate changed"):
        if batch:
            song.pool.import_files(["Drums.wav", "Hats.wav"])
        else:
            song.pool.import_file("Beat.wav")
    assert not song.pool.files and not song.pool.cache
    assert not list(tmp_path.rglob("*.wav"))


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
