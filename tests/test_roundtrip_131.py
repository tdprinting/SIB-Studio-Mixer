"""Tiny, local Windows session and media round trips. No Audition installation required."""
from __future__ import annotations

import copy
from contextlib import nullcontext
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from sib_studio.core import audition, audition_import as importer, templates
from sib_studio.core.audio_io import save_audio
from sib_studio.core.project import Clip, Marker, Project


@pytest.fixture(autouse=True)
def _isolated_projects(monkeypatch, tmp_path):
    monkeypatch.setattr(importer, "default_projects_dir", lambda: str(tmp_path / "companions"))


def _session(tmp_path, slot="a", value=.11, *, mute=False, solo=False):
    p = Project("Session", 16000, folder=str(tmp_path / slot / "source"))
    t = p.add_track("Vocal", style="Raw (no effects)")
    t.pan, t.mute, t.solo = -.34, mute, solo
    p.add_clip_from_array(t, np.full((70, 2), value, np.float32), 10, "One")
    p.add_clip_from_array(t, np.full((80, 2), -value, np.float32), 90, "Two")
    p.markers = [Marker(11, "A & <B>"), Marker(80, "It's a hook")]
    path = audition.export_session(p, str(tmp_path / slot / "export"), "dry")
    return Path(path)


def test_same_named_audition_sessions_reopen_independent_sib_edits(tmp_path):
    a, b = _session(tmp_path), _session(tmp_path, "b", .29)
    first, _ = importer.open_session(a)
    first.tracks[0].name = "Saved in SIB"
    first.save()
    assert importer.session_state(b) == "new"
    second, report = importer.open_session(b)
    assert report and first.saved_path != second.saved_path
    assert second.tracks[0].name == "Vocal"
    np.testing.assert_allclose(second.render_clip(second.tracks[0].clips[0]), .29)
    reopened, report = importer.open_session(a)
    assert report is None and reopened.tracks[0].name == "Saved in SIB"


def test_matching_legacy_companion_is_found_without_stealing_another_session(tmp_path):
    a, b = _session(tmp_path), _session(tmp_path, "b", -.27)
    folder = tmp_path / "companions" / "Session (from Audition)"
    legacy, _ = importer.import_sesx(a, folder=str(folder))
    legacy.tracks[0].name = "My old edit"
    previous = Path(legacy.save())
    assert importer.session_state(b) == "new"
    separate, report = importer.open_session(b)
    assert Path(separate.saved_path) != previous and any(str(previous) in line for line in report)
    reopened, report = importer.open_session(a)
    assert report is None and Path(reopened.saved_path) == previous
    assert reopened.tracks[0].name == "My old edit"
    a.rename(a.with_suffix(".offline"))
    assert importer.session_state(a) == "current"
    assert Path(importer.open_session(a)[0].saved_path) == previous


def _partial_session(tmp_path):
    sesx = _session(tmp_path)
    media = Path(ET.parse(sesx).find(".//file").get("absolutePath"))
    media.rename(media.with_suffix(".offline"))
    saved, report = importer.open_session(sesx)
    assert importer.report_needs_attention(report) and importer.session_state(sesx) == "incomplete"
    saved.tracks[0].name = "SIB edit"
    saved.save()
    return sesx, media, Path(saved.saved_path)


def test_failed_incomplete_retry_preserves_edited_copy(tmp_path):
    sesx, _, proj = _partial_session(tmp_path)
    before = {f: f.read_bytes() for f in tmp_path.rglob("*") if f.is_file()}
    with pytest.raises(ValueError, match="previous SIB copy is unchanged"):
        importer.open_session(sesx, reimport=True)
    assert {f: f.read_bytes() for f in tmp_path.rglob("*") if f.is_file()} == before
    assert importer.session_state(sesx) == "incomplete"
    assert Project.open(proj).tracks[0].name == "SIB edit"


def test_incomplete_recent_offers_saved_edits_or_retry_then_reopens_offline(tmp_path, monkeypatch):
    from sib_studio.gui import features, main_window as ui

    sesx, media, _ = _partial_session(tmp_path)
    recent, menu, opened = {"recent": [str(sesx)]}, {}, []
    store = SimpleNamespace(value=recent.get, setValue=recent.__setitem__)
    monkeypatch.setattr(ui, "settings", lambda: store)
    message = Mock()
    buttons = {"Open SIB copy": object(), "Retry import": object()}
    message.return_value.addButton.side_effect = lambda title, role: buttons[title]
    message.return_value.clickedButton.side_effect = [buttons["Open SIB copy"], buttons["Retry import"]]
    monkeypatch.setattr(features, "QMessageBox", message)
    monkeypatch.setattr(features, "temporary_dialog", lambda box: nullcontext())
    monkeypatch.setattr(features, "run_task", lambda job, done, *_: done(job(Mock())))

    class Window:
        open_project = ui.MainWindow.open_project
        _open_sesx = features.FeatureMixin._open_sesx
        _add_recent = ui.MainWindow._add_recent
        _fill_recent = ui.MainWindow._fill_recent
        _finish_before_leaving = staticmethod(lambda: True)
        stop = staticmethod(lambda: None)
        _error = staticmethod(pytest.fail)
        _busy = False
        state = SimpleNamespace(project=None, set_project=opened.append, status=Mock())
        engine = SimpleNamespace(recording=False)
        recent_menu = SimpleNamespace(clear=menu.clear, addAction=menu.__setitem__)

    Window()._fill_recent()
    action = str(sesx).replace("&", "&&")
    menu[action]()
    message.return_value.setDefaultButton.assert_called_once_with(buttons["Open SIB copy"])
    assert opened[-1].tracks[0].name == "SIB edit" and len(opened[-1].tracks[0].clips) == 1
    media.with_suffix(".offline").rename(media)
    menu[action]()
    assert len(opened[-1].tracks[0].clips) == 2 and importer.session_state(sesx) == "current"
    backup, = (tmp_path / "companions").glob("* (old *)/*.sibproj")
    assert Project.open(backup).tracks[0].name == "SIB edit"
    sesx.rename(sesx.with_suffix(".offline"))
    menu[action]()
    assert recent["recent"] == [str(sesx)] and message.call_count == 2
    assert len(opened) == 3 and opened[-1].saved_path == opened[-2].saved_path


def test_later_sib_save_does_not_hide_adobe_changes_and_backup_keeps_edits(tmp_path):
    sesx = _session(tmp_path)
    old, _ = importer.open_session(sesx)
    tree = ET.parse(sesx)
    tree.find(".//audioTrack/trackParameters/name").text = "Changed in Audition"
    tree.write(sesx, encoding="utf-8")
    old.tracks[0].name = "Changed in SIB"
    old.save()
    assert importer.session_state(sesx) == "changed"
    new, report = importer.open_session(sesx, reimport=True)
    assert report and new.tracks[0].name == "Changed in Audition"
    assert importer.session_state(sesx) == "current"
    backup, = (tmp_path / "companions").glob("* (old *)/*.sibproj")
    assert Project.open(backup).tracks[0].name == "Changed in SIB"


@pytest.mark.parametrize("changed", ["session", "project"])
def test_concurrent_changes_prevent_stale_publication(tmp_path, changed):
    sesx = _session(tmp_path)
    current, _ = importer.open_session(sesx)
    original = Path(current.saved_path).read_bytes()

    def during_load(_):
        if changed == "session":
            with sesx.open("ab") as fh:
                fh.write(b"\n")
        else:
            current.tracks[0].name = "This edit arrived during reimport"
            current.save()

    with pytest.raises(ValueError, match="changed while importing"):
        importer.open_session(sesx, reimport=True, progress=during_load)
    if changed == "session":
        assert Path(current.saved_path).read_bytes() == original
    else:
        assert Project.open(current.saved_path).tracks[0].name == current.tracks[0].name
    assert not list((tmp_path / "companions").glob("* (old *)"))


@pytest.mark.parametrize("failure", ["parse", "media", "save", "publish"])
def test_reimport_failure_leaves_sib_copy_and_adobe_files_in_place(tmp_path, monkeypatch, failure):
    sesx = _session(tmp_path)
    old, _ = importer.open_session(sesx)
    old.tracks[0].volume_db = -9
    old.save()

    def fail(*_):
        raise OSError("Simulated write failure")

    if failure == "parse":
        sesx.write_text("<sesx><session>", encoding="utf-8")
    elif failure == "media":
        monkeypatch.setattr(type(old.pool), "import_file", fail)
    elif failure == "save":
        monkeypatch.setattr(Project, "_write_snapshot", staticmethod(fail))
    else:
        rename = os.rename

        def fail_publication(src, dst, *args, **kwargs):
            if Path(src).parent.name.startswith(".sib-audition-"):
                fail()
            return rename(src, dst, *args, **kwargs)

        monkeypatch.setattr(importer.os, "rename", fail_publication)
    before = {f: f.read_bytes() for f in tmp_path.rglob("*") if f.is_file()}
    with pytest.raises((OSError, ValueError, ET.ParseError)):
        importer.open_session(sesx, reimport=True)
    assert all(f.read_bytes() == data for f, data in before.items())
    assert Project.open(old.saved_path).tracks[0].volume_db == -9


@pytest.mark.parametrize("mute,solo", [(False, True), (True, False)])
def test_clip_effects_keep_individual_settings_and_parent_mix(tmp_path, mute, solo):
    sesx = _session(tmp_path, mute=mute, solo=solo)
    tree = ET.parse(sesx)
    track = tree.find(".//audioTrack")
    slot = ET.SubElement(track, "sendSlot", sendOutputID="bus")
    pan = ET.SubElement(slot, "component", id="sendPan", componentID="Audition.StereoPanner")
    ET.SubElement(pan, "parameter", name="Pan", parameterValue=".82")
    master = ET.SubElement(track, "component", id="trackFX", componentID="Audition.Amplify")
    ET.SubElement(master, "parameter", name="Gain", parameterValue="2")
    for clip, gain in zip(track.findall(".//audioClip"), ("-4", "6")):
        fx = ET.SubElement(clip, "component", id="clipFX", componentID="Audition.Amplify")
        ET.SubElement(fx, "parameter", name="Gain", parameterValue=gain)
    tree.write(sesx, encoding="utf-8")
    p, _ = importer.open_session(sesx)
    children = [t for t in p.tracks if t.clips]
    assert [t.fx[0]["params"]["gain_db"] for t in children] == [-4, 6]
    assert all((t.mute, t.solo, t.pan) == (mute, solo, -.34) for t in p.tracks)
    assert sum(len(t.clips) for t in p.audible_tracks()) == (0 if mute else 2)
    children[0].fx[-1]["params"]["gain_db"] = -12
    assert children[1].fx[-1]["params"]["gain_db"] == p.tracks[0].fx[0]["params"]["gain_db"] == 2
    assert [(m.pos, m.name) for m in p.markers] == [(11, "A & <B>"), (80, "It's a hook")]


def test_ambiguous_missing_media_never_chooses_an_arbitrary_take(tmp_path):
    for directory in ("first", "second"):
        (tmp_path / directory).mkdir()
        (tmp_path / directory / "Take.wav").write_bytes(b"test")
    info = {"relativePath": "moved/Take.wav"}
    assert importer._find_media(info, str(tmp_path), {}) is None


def test_overlapping_takes_and_muted_return_import_in_mix_order(tmp_path):
    sesx = _session(tmp_path)
    tree = ET.parse(sesx)
    track = tree.find(".//audioTrack")
    for clip, z in zip(track.findall(".//audioClip"), ("10", "2")):
        clip.attrib.update(zOrder=z, startPoint="0", endPoint="70")
    slot = ET.SubElement(track, "sendSlot", sendOutputID="bus")
    send = ET.SubElement(slot, "component", id="sendComponent", powered="true")
    ET.SubElement(send, "parameter", name="Level", parameterValue=".5")
    bus = ET.SubElement(tree.find(".//tracks"), "busTrack", id="bus")
    mute = ET.SubElement(bus, "component", id="trackMute", componentID="Audition.Mute")
    ET.SubElement(mute, "parameter", name="Mute", parameterValue="1")
    ET.SubElement(bus, "component", id="fx", componentID="Audition.Reverb")
    tree.write(sesx, encoding="utf-8")
    p, _ = importer.open_session(sesx)
    reopened = Project.open(p.saved_path)
    assert reopened.sends["reverb"]["mute"]
    assert reopened.tracks[0].sends["reverb"] == pytest.approx(-6.0206)
    np.testing.assert_allclose(reopened.render_track_dry(reopened.tracks[0])[1], .11)


def _linked(tmp_path):
    p = Project("Working", sr=16000, folder=str(tmp_path / "work" / "song"))
    t = p.add_track("Vocal", style="Raw (no effects)")
    local = p.add_clip_from_array(t, np.full(20, .12, np.float32), 0)
    a, b = tmp_path / "sources" / "Take.wav", tmp_path / "work" / "Take.wav"
    a.parent.mkdir()
    for path, level in ((a, .35), (b, -.44)):
        save_audio(str(path), np.full((20, 2), level, np.float32), p.sr, "float")
        ref = str(path) if path == a else os.path.join("..", path.name)
        fid = str(level)
        p.pool.files[fid] = dict(path=ref, channels=2, name="Take")
        t.clips.append(Clip(fid, 20 * len(t.clips), 20))
    target = tmp_path / "copies" / "new" / "Copy.sibproj"
    audio = target.parent / "Audio"
    audio.mkdir(parents=True)
    (audio / "Take.wav").write_bytes(b"existing recording")
    return Project.open(p.save()), target, local.file_id


def test_save_as_collects_same_named_linked_media_inside_audio(tmp_path):
    p, target, fid = _linked(tmp_path)
    old = Path(p.saved_path)
    old_files = copy.deepcopy(p.pool.files)
    before = p.render_track_dry(p.tracks[0])[1]
    p.save(str(target))
    reopened = Project.open(target)
    assert Project.open(old).pool.files == old_files
    assert reopened.pool.files == p.pool.files and p.pool.files[fid] == old_files[fid]
    assert not (target.parent.parent / "Take.wav").exists()
    assert (target.parent / "Audio" / "Take.wav").read_bytes() == b"existing recording"
    paths = [Path(reopened.pool.path(key)).resolve() for key in p.pool.files]
    assert len(set(paths)) == 3 and all(path.parent == target.parent / "Audio" for path in paths)
    np.testing.assert_array_equal(reopened.render_track_dry(reopened.tracks[0])[1], before)


def test_failed_save_as_keeps_links_and_other_files_untouched(tmp_path, monkeypatch):
    p, target, _ = _linked(tmp_path)
    before = p.saved_path, p.folder, p.name, copy.deepcopy(p.pool.files)
    contents = {f: f.read_bytes() for f in tmp_path.rglob("*") if f.is_file()}

    def fail(*_):
        raise OSError("Simulated snapshot failure")

    monkeypatch.setattr(Project, "_write_snapshot", staticmethod(fail))
    with pytest.raises(OSError, match="snapshot"):
        p.save(str(target))
    assert (p.saved_path, p.folder, p.name, p.pool.files) == before
    assert {f: f.read_bytes() for f in tmp_path.rglob("*") if f.is_file()} == contents


def test_missing_link_keeps_original_reference_or_recovers_played_audio(tmp_path):
    p, target, _ = _linked(tmp_path)
    old = p.saved_path
    cold = Project.open(old)
    fid = p.tracks[0].clips[1].file_id
    original = Path(p.pool.path(fid))
    audio = p.pool.get(fid)
    original.rename(original.with_suffix(".offline"))
    with pytest.raises(FileNotFoundError, match="linked recording"):
        cold.save(str(target))
    assert cold.saved_path == old and Path(cold.pool.path(fid)) == original and not target.exists()
    p.save(str(target))
    np.testing.assert_array_equal(Project.open(target).pool.get(fid), audio)


@pytest.mark.parametrize("template", templates.TEMPLATES, ids=lambda t: t.id)
def test_template_reference_and_automation_roundtrip(tmp_path, template):
    p = templates.build_project_from_template(template.id, 16000, str(tmp_path), template.id)
    t = p.tracks[1]
    t.automation = [[0, -6.1], [60, -3.2]]
    t.send_automation = {"reverb": [[0, -8.5], [50, -1.7]]}
    t.fx[0]["automation"] = {"wet": [[0, .22], [75, .77]]}
    ref = p.add_track("Reference", "reference")
    clip = p.add_clip_from_array(ref, np.linspace(-.2, .4, 80, dtype=np.float32), 19, take=3)
    clip.src_in, clip.length = 5, 61
    reopened = Project.open(p.save())
    assert json.loads(json.dumps(p.to_dict())) == json.loads(json.dumps(reopened.to_dict()))
    np.testing.assert_array_equal(reopened.render_clip(reopened.tracks[-1].clips[0]), p.render_clip(clip))
