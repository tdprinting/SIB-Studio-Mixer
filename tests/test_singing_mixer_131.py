"""Desktop singer mutes are local to the current take. No audio devices required."""
from types import SimpleNamespace

import pytest

from sib_studio.core.beatgen import engine as E


@pytest.fixture
def panel(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path / "studio.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import beatmaker_panel as ui
    from sib_studio.gui.state import StudioState

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(ui, "sd", None)
    view = ui.BeatMakerPanel(StudioState())
    view.plan = E.make_plan("piano and drums", length="loop", beat_vocals=True, seed=12)
    view._sync_mixer(view.plan)
    try:
        yield view
    finally:
        view.close()
        view.deleteLater()
        app.processEvents()


@pytest.mark.parametrize("style,seed", [(None, ""), ("trap", ""), ("trap", "0"), (None, "7")])
def test_only_a_fixed_blank_brief_keeps_the_singer_for_retry(panel, monkeypatch, style, seed):
    from sib_studio.gui import beatmaker_panel as ui

    rendered = []
    monkeypatch.setattr(panel, "_render_session", lambda *args: ())
    monkeypatch.setattr(panel, "_show", lambda result: rendered.append(result[1]))
    monkeypatch.setattr(panel.brain, "remember_song", lambda *args: None)
    monkeypatch.setattr(ui, "run_task", lambda fn, done, *_: done(fn(SimpleNamespace(report=lambda *args: None))))
    panel.auto_pick.setChecked(False)
    panel.idea.clear()
    panel.style.setCurrentIndex(panel.style.findData(style) if style else 0)
    panel.seed_box.setText(seed)
    panel.include_voice.setChecked(True)
    panel.include_atmosphere.setChecked(True)
    panel._generate()
    assert E.voices.active(rendered[0])
    assert not panel.include_atmosphere.isChecked()
    assert panel.include_voice.isChecked() == bool(seed)
    if seed:
        assert panel._options()["beat_vocals"]
        panel.seed_box.setText("122")
        assert not panel.include_voice.isChecked()
    assert E.voices.active(rendered[0])


def test_seeded_country_band_change_clears_only_a_previous_singer(panel):
    panel.idea.clear()
    panel.style.setCurrentIndex(panel.style.findData("country"))
    panel.seed_box.setText("10432")
    panel.include_voice.setChecked(True)
    panel.country_feel.setCurrentIndex(panel.country_feel.findData("highway"))
    assert panel._options()["beat_vocals"]
    panel._voice_after_generation(panel._voice_brief())
    assert panel._options()["beat_vocals"]  # deliberate retry
    panel.country_feel.setCurrentIndex(panel.country_feel.findData("brushes"))
    assert not panel.include_voice.isChecked()
    assert not panel._options()["beat_vocals"]
    assert E.voices.active(panel.plan)


def test_singer_mute_does_not_silence_the_next_generation_or_comparison(panel, monkeypatch):
    from sib_studio.gui import beat_comparison, beatmaker_panel as ui

    jobs, previews = [], []
    monkeypatch.setattr(ui, "run_task", lambda job, *args: jobs.append(job))
    monkeypatch.setattr(panel, "_render_session", lambda plan, task, mutes: mutes)
    panel.idea.setText("piano and drums")
    panel.seed_box.setText("12")
    panel.auto_pick.setChecked(False)
    panel.part_rows["bass"][2].click()
    panel.beat_vocals.trigger()
    assert panel._muted_parts() == {"bass", "counter"}
    for enabled in (False, True):
        panel.include_voice.setChecked(enabled)
        panel._generate()
        _, plan, mutes, _, _ = jobs.pop()(SimpleNamespace(report=lambda *args: None))
        panel._busy(False)
        assert E.voices.active(plan) == enabled
        assert mutes == E.mix_mutes(plan) == {"bass"}
        assert panel._muted_parts() == {"bass", "counter"}

    def preview(owner, options, mutes, samples):
        previews.append((options["beat_vocals"], mutes))
        return SimpleNamespace(exec=lambda: False, deleteLater=lambda: None)

    monkeypatch.setattr(beat_comparison, "BeatComparison", preview)
    panel.win = SimpleNamespace(engine=SimpleNamespace(recording=False, playing=False, take_audition=None),
                                _busy=False, _audition_preparing=lambda: False)
    panel.auto_pick.setChecked(True)
    panel.compare_takes()
    assert previews == [(True, {"bass"})]
    assert panel._muted_parts() == {"bass", "counter"}
    panel.beat_vocals.trigger()
    assert panel._muted_parts() == {"bass"}


def test_manual_and_saved_mutes_survive_even_on_a_singing_part(panel):
    panel.plan["sounds"]["chords"] = "synth:choir"
    panel.plan["mixer"] = dict(muted=["chords", "fx"], solo=[])
    panel._sync_mixer(panel.plan)
    panel.beat_vocals.trigger()
    assert panel._muted_parts() == {"chords", "counter", "fx"}
    assert set(panel._mixer(creating=True)["muted"]) == {"chords", "fx"}
    # Unmuting and muting Counter manually replaces the earlier switch action.
    counter = panel.part_rows["counter"][2]
    counter.click()
    counter.click()
    assert set(panel._mixer(creating=True)["muted"]) == {"chords", "counter", "fx"}
    panel.part_solos["drums"].click()
    assert panel._mixer(creating=True)["solo"] == ["drums"]


def test_uncached_take_switch_preserves_opt_in_but_opening_a_file_resets_it(panel, monkeypatch):
    from sib_studio.gui import beatmaker_panel as ui

    jobs = []
    monkeypatch.setattr(ui, "run_task", lambda job, *args: jobs.append(job))
    other = E.serializable_plan(panel.plan)
    panel.takes, panel.take_index, panel.mix = [panel.plan, other], 0, []
    panel.include_voice.setChecked(True)
    panel.select_take(1)
    assert len(jobs) == 1 and panel.include_voice.isChecked()
    panel._busy(False)
    panel.load_plan_dict(other)
    assert len(jobs) == 2 and not panel.include_voice.isChecked()


def test_new_template_and_open_project_reset_only_the_next_singer(panel, monkeypatch, tmp_path):
    from sib_studio.core import templates
    from sib_studio.core.beatgen import workstation
    from sib_studio.core.project import Project
    from sib_studio.gui import beatmaker_panel as ui

    sung = E.serializable_plan(panel.plan)
    panel.idea.setText("instrumental piano")
    panel.seed_box.setText("3")
    panel.include_voice.setChecked(True)
    song = templates.build_project_from_template("Template", 44100, str(tmp_path / "template"))
    panel.state.set_project(song)
    assert not panel.include_voice.isChecked()
    assert not E.voices.vocal_parts(workstation.compose(False, **panel._options())[0])
    assert E.serializable_plan(panel.plan) == sung

    panel.include_voice.setChecked(True)
    panel.state.project_replaced.emit()  # restore a version of the same song
    assert panel.include_voice.isChecked()
    path = str(tmp_path / "Existing.sibproj")
    Project("Existing", 44100, folder=str(tmp_path)).save(path)
    panel.state.set_project(Project.open(path))
    assert not panel.include_voice.isChecked()

    jobs = []
    monkeypatch.setattr(ui, "run_task", lambda job, *args: jobs.append(job))
    monkeypatch.setattr(panel, "_render_session", lambda plan, *args, **kwargs: E.voices.active(plan))
    panel.load_plan_dict(sung)
    _, restored, rendered_singer, _, _ = jobs.pop()(SimpleNamespace())
    assert rendered_singer and restored["vocal_hook"] == sung["vocal_hook"]
    assert not panel._options()["beat_vocals"]
