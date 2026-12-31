"""Synthetic vocal edits, muted output and deterministic take scoring."""
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

from sib_studio.core import coach, pitch_edit, vocal_edit
from sib_studio.core.project import Project
from sib_studio.gui import main_window, pitch_editor
from sib_studio.gui.features import FeatureMixin
from sib_studio.gui.state import StudioState


@pytest.fixture
def studio(tmp_path):
    p = Project("Vocals", sr=8000, folder=str(tmp_path))
    p.add_track("Lead")
    state = StudioState()
    state.set_project(p)
    return SimpleNamespace(state=state, _cur=lambda: p.tracks[0], _busy=False,
                           engine=SimpleNamespace(recording=False))


def test_auto_comp_preserves_manual_phrases_outside_scored_audio(studio, monkeypatch):
    p, track = studio.state.project, studio._cur()
    source = p.add_clip_from_array(track, np.full(20000, .1, np.float32), 0, "First")
    p.add_clip_from_array(track, np.full(20000, .4, np.float32), 0, "Second")
    partial = coach.make_phrase_comp(p, source, (4000, 12000))
    manual = coach.make_phrase_comp(p, source, (13000, 19000))
    track.clips.extend([partial, manual])
    before = p.render_track_dry(track)[1].copy()
    monkeypatch.setattr(vocal_edit, "detect_phrases", lambda *a, **kw: [(0, 8000)])
    monkeypatch.setattr(coach, "analyze_take", lambda audio, *a: dict(rated=True, score=float(audio.max())))
    FeatureMixin.auto_comp_track(studio)
    assert track.clips[-1].name == "Comp · Second"
    assert partial in track.clips and manual in track.clips
    np.testing.assert_array_equal(p.render_track_dry(track)[1][8000:], before[8000:])
    FeatureMixin.auto_comp_track(studio)
    assert sum(c.is_comp for c in track.clips) == 3
    studio.state.undo.do_undo()
    studio.state.undo.do_undo()
    np.testing.assert_array_equal(p.render_track_dry(studio._cur())[1], before)


@pytest.mark.parametrize("edit", [FeatureMixin.auto_comp_track, FeatureMixin.auto_phrase_throws])
def test_unavailable_auto_edit_keeps_redo_and_unsaved_state(studio, edit):
    song = studio.state.project
    for _ in range(2):
        song.add_clip_from_array(studio._cur(), np.zeros(3000, np.float32), 0)
    studio.state.push_undo("Adjust level")
    studio._cur().volume_db = -6.5
    studio.state.undo.do_undo()
    song.dirty = False
    edit(studio)
    assert not song.dirty and not studio.state.undo.can_undo()
    assert studio.state.undo.do_redo() == "Adjust level" and studio._cur().volume_db == -6.5


def test_automatic_throws_commit_together_and_skip_duplicates(studio, monkeypatch):
    song = studio.state.project
    song.add_clip_from_array(studio._cur(), np.full(16000, .1, np.float32), 0)
    monkeypatch.setattr(vocal_edit, "detect_phrases", lambda *a, **kw: [(0, 4000), (10000, 14000)])
    FeatureMixin.auto_phrase_throws(studio)
    FeatureMixin.auto_phrase_throws(studio)
    assert len(studio._cur().throws) == 2 and len(studio.state.undo.undo) == 1
    studio.state.undo.do_undo()
    assert studio._cur().throws == []


@pytest.mark.parametrize("delay", [-400, 400])
def test_alignment_never_moves_a_clip_out_of_selection(studio, delay):
    p = studio.state.project
    lead, stack = studio._cur(), p.add_track("Double")
    t = np.arange(p.sr) / p.sr
    voice = np.sin(t * 2 * np.pi * 220) * sum(
        amplitude * np.exp(-((t - start) / width) ** 2)
        for amplitude, start, width in ((.7, .15, .025), (.3, .36, .045), (.8, .52, .015), (.5, .83, .035)))
    p.add_clip_from_array(lead, voice, p.sr)
    clip = p.add_clip_from_array(stack, voice, p.sr + delay)
    plan = vocal_edit.plan_alignment(p, lead, stack, split_first=False)
    assert len(plan.moves) == 1 and plan.moves[0].shift == pytest.approx(-delay, abs=16)
    scoped = vocal_edit.plan_alignment(p, lead, stack, split_first=False, span=(clip.start, clip.end))
    assert not scoped.moves and scoped.protected == 1 and scoped.clips == [clip]


@pytest.fixture
def editor(monkeypatch, studio):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(pitch_editor, "sd", None)
    panel = pitch_editor.PitchEditor(studio.state)
    yield panel
    panel.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert app is QApplication.instance()


def test_pitch_analysis_defaults_to_audible_take_but_respects_explicit_selection(editor, studio):
    p, track = studio.state.project, studio._cur()
    old, new, muted = [p.add_clip_from_array(track, np.full(100, level, np.float32), 200)
                       for level in (.2, .3, .4)]
    muted.muted = True
    studio.state.set_playhead(210)
    assert editor._clip() == (track, new)
    studio.state.sel_start, studio.state.sel_end = 210, 230
    assert editor._clip() == (track, new)
    studio.state.sel_start, studio.state.sel_end = 0, 40
    assert editor._clip() == (None, None)
    studio.state.selected_clips = {old.id}
    assert editor._clip() == (track, old)


def test_pitch_group_slider_keeps_other_individual_note_settings(editor):
    editor.notes = [pitch_edit.Note(0, 3, 0, .1, 60, 61, .25, .4, .9, 20),
                    pitch_edit.Note(4, 6, .15, .3, 62, 62, .75, .1, 1.1, 60)]
    editor._sel_changed()
    editor.drift.setValue(80)
    assert [note.drift_fix for note in editor.notes] == [.8, .8]
    assert [(n.center_amt, n.vibrato, n.transition_ms) for n in editor.notes] == [(.25, .9, 20), (.75, 1.1, 60)]


@pytest.mark.parametrize("interrupt", ["stop", "original", "replace", "undo"])
def test_pitch_render_cannot_start_after_cancel_or_clip_replacement(editor, studio, interrupt, monkeypatch):
    p, track = studio.state.project, studio._cur()
    clip = p.add_clip_from_array(track, np.full(500, .2, np.float32), 0)
    editor.audio = p.pool.get(clip.file_id)
    editor.track_ref = (track, clip, (clip.file_id, clip.src_in, clip.length))
    callbacks, heard = [], []
    monkeypatch.setattr(pitch_editor, "run_task", lambda job, done, failed: callbacks.append(done))
    monkeypatch.setattr(pitch_editor, "_play", lambda audio, sr: heard.append(float(audio[0, 0])))
    editor._preview(True)
    if interrupt == "stop":
        editor._stop_preview()
    elif interrupt == "original":
        editor._preview(False)
    elif interrupt == "replace":
        studio.state.project_replaced.emit()
    else:
        studio.state.push_undo("Change vocal")
        studio.state.undo.do_undo()
    callbacks[0](np.full((500, 1), .9, np.float32))
    assert heard == (pytest.approx([.2]) if interrupt == "original" else [])


@pytest.fixture
def background(studio, monkeypatch):
    track = studio._cur()
    p = studio.state.project
    first = p.add_clip_from_array(track, np.full(200, .25, np.float32), 90)
    second = p.add_clip_from_array(track, np.full(200, .5, np.float32), 90)
    studio.state.selected_clips = {first.id, second.id}
    for name in ("_sel_clips", "_targets", "_process_targets", "_process_bg", "p_stretch"):
        setattr(studio, name, getattr(main_window.MainWindow, name).__get__(studio))
    studio.jobs = []
    studio._error = pytest.fail
    monkeypatch.setattr(main_window, "run_task", lambda job, done, error: studio.jobs.append((job, done)))
    p.dirty = False
    return studio


def test_newer_clip_edit_wins_while_background_effect_is_rendering(background):
    win = background
    p, track = win.state.project, win._cur()
    first, second = track.clips
    replacement = p.pool.add_array(np.full(200, .85, np.float32), "Newer take")
    original_second = second.file_id
    events = []

    def slow_effect(samples, rate):
        if not events:
            # Simulate a manual edit arriving after the worker read its source.
            win.state.push_undo("Newer edit")
            first.file_id = replacement
            events.append(True)
        return -samples

    win._process_bg("Slow effect", slow_effect)
    job, done = win.jobs[0]
    done(job(None))
    assert (first.file_id, second.file_id) == (replacement, original_second)
    assert [name for name, _ in win.state.undo.undo] == ["Newer edit"]
    assert len(p.pool.files) == 3


@pytest.mark.parametrize("change", ["project", "trim", "rate", "undo", "delete"])
def test_completed_processing_checks_the_entire_batch_before_commit(background, change, tmp_path):
    win = background
    song, track = win.state.project, win._cur()
    first, second = track.clips
    original = first.file_id, second.file_id
    sources = set(tmp_path.rglob("*.wav"))
    win._process_bg("Edit", lambda a, sr: -a)
    job, done = win.jobs[0]
    result = job(None)
    assert not win.state.undo.can_undo() and not song.dirty and len(song.pool.files) == 2
    assert (first.file_id, second.file_id) == original
    if change == "project":
        win.state.set_project(Project(folder=str(tmp_path / "other")))
    elif change == "trim":
        second.length -= 1
    elif change == "rate":
        song.sr = 44100
    elif change == "undo":
        win.state.push_undo("Other edit")
        win.state.undo.do_undo()
    else:
        track.clips.remove(second)
    done(result)
    assert (first.file_id, second.file_id) == original
    assert not win.state.undo.can_undo() and set(tmp_path.rglob("*.wav")) == sources
    assert len(song.pool.files) == len(song.pool.cache) == 2


def test_failed_processing_keeps_sources_and_history_untouched(background, tmp_path):
    win = background
    song = win.state.project
    prior = set(tmp_path.rglob("*.wav"))
    calls = []

    def fail_second(samples, sr):
        samples[:] = 0
        if calls:
            raise RuntimeError("Effect failed")
        calls.append(1)
        return samples

    win._process_bg("Broken effect", fail_second)
    job, _ = win.jobs[0]
    with pytest.raises(RuntimeError, match="Effect failed"):
        job(None)
    assert not song.dirty and not win.state.undo.can_undo()
    assert set(tmp_path.rglob("*.wav")) == prior
    for clip, value in zip(win._cur().clips, [.25, .5]):
        np.testing.assert_allclose(song.pool.get(clip.file_id), value)


def test_background_effect_uses_absolute_position_and_leaves_newer_mix_edit_undoable(background):
    win = background
    song, track = win.state.project, win._cur()
    original = [c.file_id for c in track.clips]
    applied = []
    win._process_bg("Automation", lambda a, sr, start: applied.append((sr, start)) or -a, with_position=True)
    job, done = win.jobs[0]
    result = job(None)
    win.state.push_undo("Set fader")
    track.volume_db = -9.
    done(result)
    assert applied == [(8000, 90), (8000, 90)]
    for c, level in zip(track.clips, [-.25, -.5]):
        np.testing.assert_allclose(song.pool.get(c.file_id), level)
    assert win.state.undo.do_undo() == "Automation" and win._cur().volume_db == -9.
    assert [c.file_id for c in win._cur().clips] == original
    assert win.state.undo.do_undo() == "Set fader"


def test_time_stretch_stages_length_source_offset_and_fade_limits(background, monkeypatch):
    win = background
    first, second = win._cur().clips
    win.state.selected_clips = {first.id}
    first.src_in, first.length, first.fade_in, first.fade_out = 20, 160, 60, 10
    before = first.to_dict()
    monkeypatch.setattr(main_window.QInputDialog, "getDouble", lambda *args: (50.0, True))
    monkeypatch.setattr(main_window.dsp, "time_stretch", lambda audio, sr, factor: audio[::int(factor)].copy())
    win.p_stretch()
    job, done = win.jobs[0]
    result = job(None)
    assert first.to_dict() == before
    done(result)
    assert (first.src_in, first.length, first.fade_in, first.fade_out) == (0, 80, 40, 10)
    assert second.length == 200
    assert win.state.undo.do_undo() == "Time stretch"
    assert win._cur().clips[0].to_dict() == before
