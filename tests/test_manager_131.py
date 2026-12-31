"""The Project Manager should audition the song the editor would play."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core import audio_io, dsp, projects
from sib_studio.core.project import Project

@pytest.mark.parametrize("damaged", [[], None, {"tracks":None}, {"tracks":[{"clips": None}]},
                                      {"bpm":"oops"}, {"sr":-1}, {"lyrics":{"text":[1]}}])
def test_one_damaged_project_does_not_block_a_folder(tmp_path, damaged):
    healthy = Project("Working", folder=str(tmp_path))
    healthy.save()
    (tmp_path/"Broken.sibproj").write_text(json.dumps(damaged), encoding="utf-8")
    cards = {x["name"]: x for x in map(projects.summarize, projects.find_projects([tmp_path]))}
    assert cards["Broken"]["error"] and "can't read" in projects.status_line(cards["Broken"])
    assert not cards["Working"]["error"] and cards["Working"]["shared_folder"]


def test_save_as_extension_uses_the_actual_overwrite_choice(monkeypatch, tmp_path):
    from sib_studio.gui import main_window as gui

    p = Project("Verse", folder=str(tmp_path))
    p.save()
    other = tmp_path/"Another.sibproj"
    other.write_text("keep my edits", encoding="utf-8")
    window = SimpleNamespace(state=SimpleNamespace(project=p, status=SimpleNamespace(emit=lambda msg:None)),
                             _update_title=lambda:None, _add_recent=lambda path:None)
    chosen = str(tmp_path/"Another")
    monkeypatch.setattr(gui.QFileDialog, "getSaveFileName", lambda *a:(chosen, ""))
    seen = []
    monkeypatch.setattr(gui.QMessageBox, "question", lambda *a: seen.append(a[2]) or gui.QMessageBox.No)
    assert not gui.MainWindow.save_as(window)
    assert seen and str(other) in seen[0] and other.read_text() == "keep my edits"
    chosen = str(tmp_path/"Upper.SIBPROJ")
    assert gui.MainWindow.save_as(window)
    assert p.saved_path == chosen and len(seen) == 1


def test_manager_uses_only_audible_takes_and_preserves_the_end_of_a_cut_preview(tmp_path):
    rate = projects.PREVIEW_SR
    p = Project("Monitor", sr=rate, folder=str(tmp_path))
    p.master_volume_db = -2
    one = p.add_track("Comp")
    other = p.add_track("Muted by solo")
    ref = p.add_track("Reference", "reference")
    one.mute = one.solo = ref.solo = True
    one.volume_db, one.pan = -1., .64
    one.automation = [(0,-3), (95,0), (169,-6)]
    base = p.add_clip_from_array(one, np.full(300,.1,np.float32), 0)
    base.fade_out = 70
    top = p.add_clip_from_array(one, np.full(100,-.33,np.float32), 40)
    top.gain_db = -2
    top.fade_in = 27
    top.fade_out = 31
    p.add_clip_from_array(one, np.ones(300,np.float32), 0).muted = True
    p.add_clip_from_array(ref, np.ones(333,np.float32), 0)
    p.add_clip_from_array(other, np.ones(333,np.float32), 0)
    path = p.save()
    expected = p.render_track_dry(one, 0, 300)[1]
    expected *= p.automation_gain(one.automation, 0, len(expected))[:, None]
    expected *= np.asarray(dsp.pan_gains(one.pan), np.float32)*dsp.db_to_lin(-3)
    preview, sr = projects.rough_mix(path)
    assert sr == rate
    np.testing.assert_allclose(preview, expected, atol=1.e-6)
    excerpt, _ = projects.rough_mix(path, 100/rate)
    np.testing.assert_allclose(excerpt, expected[:100], atol=1.e-6)


@pytest.mark.parametrize("source_rate", [44100, 48000, 22050])
def test_window_seek_uses_exact_output_clock_without_decoding_the_whole_take(tmp_path, monkeypatch, source_rate):
    rate = 22050
    song = .14*np.sin(np.arange(15*source_rate)*.0346).astype(np.float32)
    path = tmp_path/"Source.wav"
    audio_io.save_audio(path, song, source_rate, "float")
    start = 8*rate+76
    expected = audio_io.resample(song, source_rate, rate)[start:start+329]
    calls = []
    read = audio_io.sf.SoundFile.read
    def traced(self, frames=-1, **kwargs):
        calls.append(frames)
        return read(self, frames, **kwargs)
    monkeypatch.setattr(audio_io.sf.SoundFile, "read", traced)
    actual = audio_io.read_window(path, start, 329, rate)
    assert len(calls) == 1 and 0 < calls[0] <= 3*source_rate
    np.testing.assert_allclose(expected, actual, atol=2.e-6)


def test_preview_never_borrows_a_sibling_mix_and_skips_missing_takes(tmp_path):
    p = Project("Take one", folder=str(tmp_path))
    t = p.add_track("Singer")
    t.volume_db = 0
    p.master_volume_db = 0
    p.add_clip_from_array(t, np.full(44100, .13, np.float32), 0)
    y = p.add_clip_from_array(t, np.full(44100, -.13, np.float32), 0)
    path = p.save()
    (tmp_path/p.pool.files[y.file_id]["path"]).unlink()
    (tmp_path/"Exports").mkdir()
    audio_io.save_audio(tmp_path/"Exports"/"latest.wav", np.full(44100,-.2,np.float32),44100)
    clip, rate, label = projects.preview_audio(projects.summarize(path), .25)
    assert label.startswith("export") and len(clip)==int(rate*.25) and clip.mean() < 0
    full, sr, source = projects.preview_audio(projects.summarize(path), None)
    assert source == label and len(full) == sr and full.mean() == pytest.approx(-.2, abs=.001)
    Project("Take two", folder=str(tmp_path)).save()
    card = projects.summarize(path)
    assert card["missing"]
    clip, rate, label = projects.preview_audio(card)
    assert label.startswith("rough") and len(clip) == rate and clip.mean() == pytest.approx(.13, abs=.001)
