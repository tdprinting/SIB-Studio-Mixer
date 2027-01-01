"""Repeatable and interrupt-safe saves from Beat Maker."""
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core import audio_io, delivery
from sib_studio.core.beatgen import engine


def take():
    return engine.make_plan("trap", seed=187, length="loop", beat_vocals=False, environment="off")


@pytest.mark.parametrize("name,expected", [
    (" CON.wav ", "_CON.wav"), ("..\\..\\h?i:<>* /", "_.._h_i____ _"),
    ("   ...", "Beat"), ("lPt¹", "_lPt¹"), ("ABC\ud800", "ABC"),
    ("🎧"*450, "🎧"*16)])
def test_filename_is_portable(name, expected):
    assert audio_io.portable_basename(name, "Beat", 64) == expected


def test_repeat_beat_packs_do_not_overwrite_and_keep_original_sound(tmp_path):
    plan = take()
    plan.update(title="CON", mixer={"solo": ["drums"], "muted": []},
                _fallbacks={"melody": ["sample:missing", plan["sounds"]["melody"]]})
    original = deepcopy(plan)
    sr = 16000
    mix = np.zeros((round(sr * 4 * 240 / plan["bpm"]), 2), np.float32)
    mix[50] = 0.5
    buses = {"drums": mix.copy(), "melody": mix.copy()}

    def save():
        n, destination = delivery.write_beat_stems(tmp_path, plan, {}, mix, sr, processed=(buses, None))
        files = list(Path(destination).iterdir())
        assert n == len(files) == 5
        data = json.loads(next(p for p in files if p.suffix == ".json").read_text(encoding="utf8"))
        assert data["mixer"] == plan["mixer"] and data["sounds"]["melody"] == "sample:missing"
        assert next(p for p in files if p.suffix == ".mid").read_bytes().startswith(b"MThd")
        assert any("sample:missing" in p.read_text(encoding="utf8") for p in files if p.suffix == ".txt")
        assert sum(p.suffix == ".wav" for p in files) == 2
        assert sf.info(next(p for p in files if p.name.startswith("00 -"))).subtype == "PCM_24"
        return Path(destination)

    first = save()
    previous = {p.name: p.read_bytes() for p in first.iterdir()}
    mix[50] = .125
    second = save()
    assert first.name == "_CON - Stems" and second.name == "_CON - Stems (2)"
    assert {p.name: p.read_bytes() for p in first.iterdir()} == previous
    assert len(list(tmp_path.iterdir())) == 2
    assert plan == original and buses["drums"][50, 0] == .5


def test_interrupted_beat_pack_leaves_no_partial_files(monkeypatch, tmp_path):
    def fail(plan, stems, mix, sr, folder, **kwargs):
        Path(folder).mkdir()
        (Path(folder) / "00 - Draft.wav").write_bytes(b"partial")
        raise OSError("No space")

    monkeypatch.setattr(engine, "export_stems_pack", fail)
    with pytest.raises(OSError, match="No space"):
        delivery.write_beat_stems(tmp_path, take(), None, None, 44100)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("action,ext", [("save_wav", ".wav"), ("save_midi", ".mid"),
                                         ("save_plan_file", ".sibbeat.json")])
def test_beat_maker_file_saves_and_disk_failure(tmp_path, monkeypatch, action, ext):
    from sib_studio.gui import beatmaker_panel as ui
    plan = take()
    plan["title"] = "MY:Track?"
    mix = np.zeros((800, 2), np.float32)
    mix[20] = .25
    dest = tmp_path / ("chosen" + ext)
    errors, statuses = [], []

    def pick(_panel, _action, suggestion, _types):
        assert suggestion == "MY_Track_" + ext
        return str(dest), None

    monkeypatch.setattr(ui.QFileDialog, "getSaveFileName", pick)
    panel = SimpleNamespace(plan=plan, mix=mix, state=None, sr=16000, _file_copy=lambda: dict(plan),
                            _err=errors.append, _status=statuses.append)
    save = getattr(ui.BeatMakerPanel, action)
    save(panel)
    assert len(statuses) == 1 and not errors
    good = dest.read_bytes()
    if ext == ".wav":
        assert sf.info(dest).subtype == "PCM_24" and sf.read(dest)[0][20, 0] == .25
    elif ext == ".mid":
        assert good.startswith(b"MThd")
    else:
        assert engine.load_plan_json(dest)["title"] == "MY:Track?"

    def fail(*args):
        raise OSError("Full disk")
    monkeypatch.setattr(delivery.os, "replace", fail)
    save(panel)
    assert errors == ["Full disk"] and len(statuses) == 1
    assert dest.read_bytes() == good and list(tmp_path.iterdir()) == [dest]


@pytest.mark.parametrize("failure", ["silence", "empty", "disk"])
def test_unusable_stems_cannot_replace_the_current_beat(tmp_path, monkeypatch, failure):
    from sib_studio.core import project
    from sib_studio.gui import beatmaker_panel as ui

    p = project.Project("Stay", sr=24000, folder=str(tmp_path))
    old = p.add_track("Old beat", "beat")
    tone = np.full((800, 2), .1, np.float32)
    fid = p.pool.add_array(tone, "Old beat")
    old.clips.append(project.Clip(fid, 0, len(tone)))
    p.bpm = 97.
    paths = {f: f.read_bytes() for f in tmp_path.rglob("*.wav")}
    undo, errors, writes = [], [], []
    state = SimpleNamespace(project=p, push_undo=undo.append)
    panel = SimpleNamespace(plan=take(), state=state, sr=24000, _err=errors.append)
    monkeypatch.setattr(ui.QMessageBox, "question", lambda *args: ui.QMessageBox.Yes)
    original = project.save_audio

    def full_disk(*args):
        writes.append(args[0])
        if len(writes) == 2:
            Path(args[0]).write_bytes(b"partial")
            raise OSError("Disk full")
        original(*args)

    monkeypatch.setattr(project, "save_audio", full_disk)
    items = {"disk": [("Chords", tone), ("Bass", tone)], "empty": [],
             "silence": [("Muted", np.zeros_like(tone))]}[failure]
    ui.BeatMakerPanel._commit(panel, items, True)
    assert errors and not undo and not old.mute and p.tracks == [old] and p.bpm == 97
    assert len(writes) == (2 if failure == "disk" else 0)
    assert list(p.pool.files) == [fid] and list(p.pool.cache) == [fid]
    assert paths == {f: f.read_bytes() for f in tmp_path.rglob("*.wav")}


def test_rendered_stems_follow_solo_and_replacing_a_song_resets_the_grid_in_one_undo(tmp_path, monkeypatch):
    from sib_studio.core.project import Marker, Project, UndoStack
    from sib_studio.gui import beatmaker_panel as ui
    p = Project("Original", sr=24000, folder=str(tmp_path))
    old = p.add_track("Previous", "beat")
    old.mute = old.solo = True
    tone = np.full((800, 2), .1, np.float32)
    p.add_clip_from_array(old, tone, 0)
    singer = p.add_track("Solo vocal")
    singer.solo = True
    p.add_track("Remain quiet")
    p.markers = [Marker(10, "Cue"), Marker(123, "Obsolete", kind="section")]
    p.time_sig, p.beat_offset_s = 3, .54
    undo = UndoStack(p)
    state = SimpleNamespace(project=p, push_undo=undo.push, tracks_changed=SimpleNamespace(emit=lambda: None),
                            modified=lambda: None)
    panel = SimpleNamespace(plan=take(), sr=p.sr, state=state, win=None, add_btn=None,
                            keep_project_beat=SimpleNamespace(isChecked=lambda: False),
                            preview_btn=SimpleNamespace(setChecked=lambda b: None), _status=lambda text: None)
    p.beat_plan = ui.E.serializable_plan(take())
    monkeypatch.setattr(ui.QMessageBox, "question", lambda *args: ui.QMessageBox.Yes)
    monkeypatch.setattr(ui.glass, "flash", lambda *args: None)
    ui.BeatMakerPanel._commit(panel, [("Keys", tone), ("Bass", tone)], True)
    assert {t.name for t in p.audible_tracks()} == {"Keys", "Bass", "Solo vocal"}
    assert p.beat_plan is None
    assert old.mute and not old.solo and p.time_sig == 4 and p.beat_offset_s == 0.
    assert [m.name for m in p.markers] == ["Cue"]
    assert undo.do_undo() == "Add generated beat" and not undo.undo
    assert p.beat_plan is not None
    assert p.time_sig == 3 and p.beat_offset_s == .54 and p.markers[-1].name == "Obsolete"
    assert {t.name for t in p.audible_tracks()} == {"Previous", "Solo vocal"}
    assert undo.do_redo() and {t.name for t in p.audible_tracks()} == {"Keys", "Bass", "Solo vocal"}


def test_vocal_project_completion_is_atomic_and_does_not_confuse_the_solo_group(tmp_path, monkeypatch):
    from sib_studio.core import project, vocal_session as vs, vocal_timing as timing
    x = np.linspace(-.5, .5, 500, dtype=np.float32)[:, None]
    plan = take()
    plan["title"] = "CON"
    guide = SimpleNamespace(take=SimpleNamespace(audio=x, name="Demo"))
    backing = vs.Backing(SimpleNamespace(plan=plan), np.repeat(x, 2, axis=1), 24000, -16, .5)
    timed = timing.Timing((timing.Piece(0, 500, 0, 0, 0),), (0.,), 0.)
    audition = vs.Monitor(x, timed, .85, .9)
    active = project.Project("Working", sr=24000, folder=str(tmp_path/"Working"))
    old = active.add_track("Old beat", "beat")
    previous = active.add_track("Original")
    previous.solo = True
    count, write = [], project.save_audio
    def interrupt(*args):
        count.append(args[0])
        if len(count) == 2:
            raise OSError("Interrupted")
        write(*args)
    with monkeypatch.context() as m:
        m.setattr(project, "save_audio", interrupt)
        with pytest.raises(OSError, match="Interrupted"):
            vs.stage(guide, backing, audition, active.folder)
    assert not list(tmp_path.rglob("*.wav")) and not old.mute and previous.solo
    staged = vs.stage(guide, backing, audition, active.folder)
    vs.install(active, staged, mute_source=previous.id)
    assert all(t.solo for t in staged.tracks) and active.audible_tracks() == staged.tracks
    assert old.mute and previous.mute and not previous.solo
    with monkeypatch.context() as m:
        def fail(*_):
            raise OSError("Interrupted")
        m.setattr(engine, "save_plan_json", fail)
        with pytest.raises(OSError, match="Interrupted"):
            vs.save_new(guide, backing, audition, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["Working"]
    for name in ("_CON", "_CON 2"):
        path = Path(vs.save_new(guide, backing, audition, tmp_path))
        assert path.stem == path.parent.name == name
        assert path.with_suffix(".sibbeat.json").is_file()
        restored = project.Project.open(str(path))
        assert np.array_equal(restored.pool.get(restored.tracks[1].clips[0].file_id), x)


def test_beat_exports_cannot_replace_project_media_or_use_wrong_format(tmp_path):
    from sib_studio.core import project

    p = project.Project(folder=str(tmp_path))
    fid = p.pool.add_array(np.ones((12, 2), "f"), "Lead")
    with pytest.raises(ValueError, match="project audio"):
        delivery.check_destination(p, p.pool.path(fid), ".wav")
    with pytest.raises(ValueError, match="filename"):
        delivery.check_destination(p, tmp_path / "Take.sibproj", ".mid", ".midi")
    delivery.check_destination(p, tmp_path / "Export.WAV", ".wav")
