"""Apply one Beat Studio editor while another has unfinished changes."""
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path / "options.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import beatmaker_panel as ui
    from sib_studio.gui.state import StudioState

    app = QApplication.instance() or QApplication([])
    jobs = []
    monkeypatch.setattr(ui, "sd", None)
    monkeypatch.setattr(ui, "run_task", lambda job, done, fail, *a: jobs.append((job, done, fail)))
    view = ui.BeatMakerPanel(StudioState())
    view.sr = 12000
    view.plan = ui.E.make_plan("dark trap", seed=381, bpm=143, length="auto_song",
                               swing=.35, beat_vocals=False)
    # Exercise the same transforms, score comparisons and completion callbacks
    # as the worker. Only audio synthesis and device access are stubbed.
    view.mix = np.zeros((512, 2), "f")
    view._unit_proc_stems = {"melody": view.mix}
    view.stems = {}
    monkeypatch.setattr(view, "_render_session", lambda *a, **k: ({}, view._unit_proc_stems, None, view.mix))
    view._sync_ui_from_plan(reset_seek=True)

    def finish(*, error=False):
        job, done, fail = jobs.pop()
        if error:
            fail("Test render failed")
        else:
            done(job(SimpleNamespace(report=lambda *a: None)))

    try:
        yield view, ui, finish
    finally:
        view.close()
        view.deleteLater()
        app.processEvents()


def change_note(roll, pitch):
    roll.canvas.notes_by_part["melody"][0][2] = pitch
    roll.canvas.notes_edited.emit("melody")
    return roll.canvas.export_tuples("melody")


def test_piano_apply_keeps_whole_song_grid_and_arrangement_drafts(studio):
    view, ui, finish = studio
    grid = view.sequencer
    assert grid.hooks_only.isChecked()
    grid.hooks_only.setChecked(False)
    step = grid.buttons["hat"][7]
    step._set_div(3)
    step._set_vel(112)
    _, _, bars, checks = view._sec_widgets[0]
    size = 8 if bars.currentData() != 8 else 4
    bars.setCurrentIndex(bars.findData(size))
    checks["drums"].toggle()
    drums = checks["drums"].isChecked()
    sweep = view.intro_sweep_chk.isChecked()
    view.intro_sweep_chk.toggle()
    original_form = ui.E.sections(view.plan)
    notes = change_note(view.pianoroll, 77)
    view.pianoroll.apply_btn.click()
    finish()
    assert view.plan["melody"] == notes
    assert "drums" not in view.plan["edited_parts"]
    assert ui.E.sections(view.plan) == original_form
    assert grid.current_grid_bars()[0]["hat"][7] == dict(on=True, vel=112, div=3)
    assert not grid.hooks_only.isChecked() and grid.apply_btn.text() == "Apply pattern"
    assert view._sec_widgets[0][2].currentData() == size
    assert view._sec_widgets[0][3]["drums"].isChecked() == drums
    assert view.intro_sweep_chk.isChecked() != sweep
    grid.apply_btn.click()
    finish()
    assert "drums" in view.plan["edited_parts"]
    assert grid.current_grid_bars() == ui.E.pattern_for_editing(view.plan)["drum_grid_bars"]
    view._apply_arrangement_edits()
    finish()
    section = ui.E.sections(view.plan)[0]
    assert section[1] == size and ("drums" in section[3]) == drums
    assert view.plan["transitions"]["intro_sweep"] != sweep


def test_pattern_and_chord_apply_keep_an_unsubmitted_melody(studio):
    view, ui, finish = studio
    roll = view.pianoroll
    roll.hbar.setValue(12)
    notes = change_note(roll, 77)
    view.sequencer.buttons["hat"][7]._set_div(3)
    view.sequencer.apply_btn.click()
    finish()
    assert "melody" not in view.plan.get("edited_parts", ())
    assert roll.canvas.export_tuples("melody") == notes
    assert roll.canvas.view_bar0 == 3 and roll.apply_btn.isEnabled()
    assert view.plan["rhythm"]["hook_edits"]
    view._step_chord(5, 1)
    finish()
    assert roll.canvas.export_tuples("melody") == notes
    assert roll.canvas.plan["progression"] == view.plan["progression"]
    assert roll.canvas.plan["chords"] == ui.E.pattern_for_editing(view.plan)["chords"]
    roll.apply_btn.click()
    finish()
    assert not roll.apply_btn.isEnabled()
    saved = ui.E.deserialize_plan(ui.E.serializable_plan(view.plan))
    assert saved["melody"] == notes
    assert saved["progression"] == view.plan["progression"]
    change_note(roll, 70)
    view.sequencer.hooks_only.setChecked(False)
    view.plan = saved
    view._sync_ui_from_plan(reset_seek=True)
    assert roll.canvas.export_tuples("melody") == notes and not roll.apply_btn.isEnabled()
    assert roll.hbar.value() == 0 and roll.canvas.view_bar0 == 0
    assert view.sequencer.hooks_only.isChecked()


def test_expanding_and_closing_the_roll_share_edits_and_retry(studio, monkeypatch):
    view, ui, finish = studio
    roll = view.pianoroll
    notes = change_note(roll, 77)
    height = roll.canvas.minimumHeight()

    def edit(dialog):
        assert dialog.editor is roll
        assert dialog.editor.canvas.export_tuples() == notes
        change_note(dialog.editor, 76)
        dialog.editor.apply_btn.click()

    monkeypatch.setattr(ui.BeatPianoRollDialog, "exec", edit)
    monkeypatch.setattr(ui.QMessageBox, "warning", lambda *a: None)
    view.open_pianoroll_dialog()
    assert view.roll_scroll.widget() is roll and roll.canvas.minimumHeight() == height
    finish(error=True)
    assert roll.apply_btn.isEnabled() and roll.canvas.export_tuples()[0][2] == 76
    roll.apply_btn.click()
    finish()
    assert view.plan["melody"][0][2] == 76
    change_note(roll, 79)
    change_note(roll, 76)
    assert not roll.apply_btn.isEnabled() and not roll._dirty_parts


def test_confirmed_harmony_and_octave_changes_use_the_written_notes(studio, monkeypatch):
    view, ui, finish = studio
    roll = view.pianoroll
    change_note(roll, 72)
    chord = roll.canvas.notes_by_part["chords"][0]
    chord[3] = 51
    roll.canvas.notes_edited.emit("chords")
    bar_one = [n for n in roll.canvas.export_tuples("chords") if n[0] < 16]
    assert bar_one
    before = view.plan["progression"][5]
    monkeypatch.setattr(ui.QMessageBox, "question", lambda *a: ui.QMessageBox.No)
    view._step_chord(5, 1)
    view.shift_octave("melody", -1)
    view.reroll("melody")
    assert not view._busy_now and roll._dirty_parts == {"chords", "melody"}
    monkeypatch.setattr(ui.QMessageBox, "question", lambda *a: ui.QMessageBox.Yes)
    view._step_chord(5, 1)
    finish()
    assert view.plan["progression"][5] == (before + 1) % 7
    assert [n for n in view.plan["chords"] if n[0] < 16] == bar_one
    assert roll._dirty_parts == {"melody"} and "melody" not in view.plan["edited_parts"]
    view.shift_octave("melody", -1)
    finish()
    assert view.plan["melody"][0][2] == 60
    assert roll.canvas.export_tuples("melody")[0][2] == 60
    assert not roll._dirty_parts


def test_next_draft_in_expanded_editor_survives_previous_render(studio, monkeypatch):
    view, ui, finish = studio
    roll = view.pianoroll
    original_pitch = roll.canvas.export_tuples()[0][2]
    assert original_pitch != 77
    played = []
    roll.canvas.preview = lambda *args: played.append(args)

    def edit(dialog):
        change_note(dialog.editor, 77)
        dialog.editor.apply_btn.click()
        pending = change_note(dialog.editor, original_pitch)
        dialog.editor.apply_btn.click()
        assert dialog.editor.has_pending("melody")
        finish()
        assert view.plan["melody"][0][2] == 77
        dialog.editor.audition_loop()
        assert played[-1][2] == pending

    monkeypatch.setattr(ui.BeatPianoRollDialog, "exec", edit)
    view.open_pianoroll_dialog()
    assert roll.has_pending("melody") and roll.apply_btn.isEnabled()
    roll.apply_btn.click()
    finish()
    assert view.plan["melody"][0][2] == original_pitch and not roll._dirty_parts


def test_undoing_a_beat_insert_leaves_the_editors_intact(studio, tmp_path):
    from sib_studio.core.project import Project

    view, _, finish = studio
    project = Project(sr=view.sr, folder=str(tmp_path / "draft-song"))
    view.state.set_project(project)
    initial = project.bpm, project.key_root, project.key_scale
    notes = change_note(view.pianoroll, 77)
    view.pianoroll.apply_btn.click()
    finish()
    view.sequencer.buttons["hat"][7]._set_div(3)
    draft = view.sequencer.current_grid_bars()
    audio = np.full((512, 2), .1, "f")
    view._commit([("Bass", audio), ("Melody", -audio)], True)
    assert len(project.beat_tracks()) == 2 and project.markers
    saved = project.beat_plan
    assert saved and not view.project_beat_btn.isHidden()
    view.state.undo.do_undo()
    assert project.beat_plan is None
    assert not project.tracks and not project.markers
    assert (project.bpm, project.key_root, project.key_scale) == initial
    assert view.plan["melody"] == notes and view.sequencer.current_grid_bars() == draft
    view.state.undo.do_redo()
    assert len(project.beat_tracks()) == 2 and project.markers
    assert project.bpm == view.plan["bpm"] and project.beat_plan == saved
