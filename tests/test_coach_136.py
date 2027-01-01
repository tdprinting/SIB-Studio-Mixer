"""Signal, routing and edit safety checks for the offline Studio Coach."""
import copy
import numpy as np
import pytest

from sib_studio.core import studio_coach as coach, vocal_check as vocal
from sib_studio.core.effects import new_instance
from sib_studio.core.project import Clip, Project

SR = 24000


def _tone(presence=.012, length=2):
    t = np.arange(SR * length) / SR
    return (.15 * np.sin(2 * np.pi * 480 * t) + presence * np.sin(2 * np.pi * 3000 * t)).astype("f")


def _lane(p, role, x, start=0):
    t = p.add_track(role, "beat" if role == "Beat" else "vocal", role)
    t.fx, t.pan, t.volume_db = [], 0., 0.
    p.pool.cache[t.id] = np.column_stack((x, x))
    t.clips.append(Clip(t.id, start, len(x)))
    return t


def test_phrase_gate_ignores_loud_synth_between_words():
    voice, beat = _tone(length=4), _tone(length=4)
    voice[SR:3 * SR] = 0
    beat[SR:3 * SR] = _tone(.7)
    comparison = vocal._compare_phrases(voice, beat, SR)
    assert comparison["overlap_s"] == 2
    assert abs(comparison["presence_gap"]) < .1
    assert abs(comparison["vocal_vs_beat_lu"]) < .1
    assert not vocal._compare_phrases(voice, np.where(voice == 0, beat, 0), SR)
    assert not vocal._compare_phrases(voice, np.zeros_like(beat), SR)


def test_hook_and_beat_masking_use_audible_source_and_require_shared_words(tmp_path):
    p = Project("Mask", sr=SR, folder=str(tmp_path))
    _lane(p, "Beat", _tone()).mute = True
    beat = _lane(p, "Beat", _tone(.04), SR)
    hook = _lane(p, "Hook", _tone(), SR)
    carve = new_instance("beat_carve", depth_db=-2.5)
    carve["enabled"] = False
    beat.fx = [carve]
    before = copy.deepcopy(p.to_dict())
    report = vocal.check_vocal(p, hook)
    assert p.to_dict() == before
    assert report.metrics["presence_gap"] == pytest.approx(-10.46, abs=.15)
    assert [t.fix["track"] for t in report.fixable() if t.fix["type"] == "beat_carve"] == [beat.id]
    assert not any(t.fix["type"] == "volume" for t in report.fixable())
    m = coach._audit_mixing(p, {hook.id: report})
    audit = coach.SongCoachReport(p.name, 80, "", "", {"Mixing": m})
    reply = coach.ask_coach(p, "buried vocal", audit)
    assert "-10.5 dB" in reply["answer"] and not reply["fix"]
    assert coach.ask_coach(p, "make me a beat")["action"] == "beatmaker"

    assert vocal.apply_fix(p, hook, {"type": "beat_carve", "track": beat.id})
    assert len(beat.fx) == 1 and carve["enabled"] and carve["params"]["depth_db"] == -2.5
    carve["enabled"] = False
    _lane(p, "Beat", _tone() * .01, SR)
    assert not any(t.fix["type"] == "beat_carve" for t in vocal.check_vocal(p, hook).fixable())
    hook.solo = True
    assert "vocal_vs_beat_lu" not in vocal.check_vocal(p, hook).metrics


def test_quiet_lead_gets_bounded_fader_move_without_stacking_carve(tmp_path):
    p = Project("Mix", sr=SR, folder=str(tmp_path))
    _lane(p, "Beat", _tone(.04))
    lead = _lane(p, "Lead", _tone())
    lead.volume_db, lead.fx_bypass = -13, True
    lead.send_automation["reverb"] = [[0, -12]]
    fixes = [t.fix for t in vocal.check_vocal(p, lead).fixable()]
    assert {"type": "volume", "db": -10.0} in fixes
    assert not any(f["type"] in ("automatch", "eq", "beat_carve", "send", "noise") for f in fixes)


def test_no_layer_competition_during_answers_or_crash_on_muted_clips(tmp_path):
    p = Project("Gaps", sr=SR, folder=str(tmp_path))
    lead = _lane(p, "Lead", _tone())
    layer = _lane(p, "Ad-lib", _tone(), 3 * SR)
    mix = coach._audit_mixing(p, {})
    assert mix.metrics["layers"][layer.name]["rel_lu"] is None
    assert not any("competes" in t.title for t in mix.items)
    lead.clips[0].muted = layer.clips[0].muted = True
    _lane(p, "Beat", _tone(), 31 * SR)
    assert "true_peak_db" in coach._audit_mastering(p).metrics


def test_tone_fix_only_changes_one_band_and_ignores_bypassed_eq(tmp_path):
    p = Project("EQ", sr=SR, folder=str(tmp_path))
    lead = _lane(p, "Lead", _tone())
    old = new_instance("eq", air_gain=8.0)
    old["enabled"] = False
    lead.fx.append(old)
    vocal.apply_fix(p, lead, {"type": "eq", "mud": -2.0})
    assert not old["enabled"] and old["params"]["air_gain"] == 8
    params = next(e["params"] for e in lead.fx if e["enabled"])
    assert params["mud_gain"] == -2
    assert not params["hpf_on"] and params["presence_gain"] == params["air_gain"] == 0
    params["presence_gain"] = -4
    vocal.apply_fix(p, lead, {"type": "eq", "presence": 3.0})
    assert params["presence_gain"] == -1


def test_master_ceiling_preserves_tone_target_and_respects_limiter(tmp_path, monkeypatch):
    p = Project("Ceiling", sr=SR, folder=str(tmp_path))
    _lane(p, "Beat", _tone())
    p.master_fx = [new_instance("mastering", width=.9, target_lufs=-11, high_db=2., ceiling_db=-.2)]
    monkeypatch.setattr(p, "mixdown", lambda *a, **k: np.column_stack((_tone(), _tone())))
    monkeypatch.setattr(coach.analysis, "true_peak_db", lambda *a: -.5)
    original = copy.deepcopy(p.master_fx)
    fixes = [t.fix for t in coach._audit_mastering(p).items if t.fix]
    assert fixes == [{"type": "master_ceiling"}]
    assert coach.apply_coach_fix(p, fixes[0])[2] == "__master__"
    original[0]["params"]["ceiling_db"] = -1.
    assert p.master_fx == original
    p.master_fx = [new_instance("limiter")]
    assert not any(t.fix for t in coach._audit_mastering(p).items)


def test_stale_audit_and_undoable_first_lead_and_batch(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import studio_coach_panel as ui
    from sib_studio.gui.state import StudioState

    app = QApplication.instance() or QApplication([])
    state = StudioState()
    state.set_project(Project("Old", sr=SR, folder=str(tmp_path / "old")))
    panel = ui.StudioCoachPanel(state)
    jobs = []
    monkeypatch.setattr(ui, "run_task", lambda *args: jobs.append(args))
    try:
        panel._ask_topic("mastering")
        panel._generate_blueprint()
        panel.run_audit()
        p = Project("New", sr=SR, folder=str(tmp_path / "new"))
        state.set_project(p)
        jobs[0][1](None)
        assert not panel.report and not panel._ans_fix and not panel._blueprint
        assert panel.audit_btn.isEnabled()
        panel._apply_vibe_chain()
        assert len(p.vocal_tracks()) == 1
        state.undo.do_undo()
        assert not p.vocal_tracks()

        lead = _lane(p, "Lead", _tone())
        fix = dict(type="vocal_fix", track_id=lead.id, inner=dict(type="clip_gain", db=2.))
        issue = coach.CoachItem("Mixing", 1, "Clip", "Raise", fix=fix)
        report = coach.PillarReport("Mixing", 80, "", [issue, issue])
        panel.show_report(coach.SongCoachReport(p.name, 80, "", "", {"Mixing": report}))
        assert panel.fix_all_btn.text() == "Fix all (1)"
        panel._fix_all()
        assert lead.clips[0].gain_db == 2.0
        panel._select_pillar("Mixing")
        assert not panel.fix_all_btn.isEnabled()
        state.undo.do_undo()
        assert p.track(lead.id).clips[0].gain_db == 0.
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()
