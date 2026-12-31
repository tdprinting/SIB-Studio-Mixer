"""Tests for Vocal Check fixes, Ad-lib smart placement, Studio Coach engine, and GUI integration."""
from __future__ import annotations

import os
import sys
import tempfile
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sib_studio.core import adlibs, analysis, presets, studio_coach as SC, vocal_check as V
from sib_studio.core.project import Clip, Project

SR = 24000


def _tone(freq: float, dur: float, amp: float = 0.25) -> np.ndarray:
    t = np.arange(int(SR * dur)) / SR
    sig = amp * (0.7 * np.sin(2 * np.pi * freq * t) + 0.2 * np.sin(2 * np.pi * freq * 2 * t)
                 + 0.1 * np.sin(2 * np.pi * freq * 3 * t))
    return np.stack([sig, sig], axis=1).astype(np.float32)


def _beat_audio(dur: float = 4.0) -> np.ndarray:
    t = np.arange(int(SR * dur)) / SR
    kick = 0.35 * np.sin(2 * np.pi * 60 * t) * (np.mod(t, 0.5) < 0.08)
    chord = 0.08 * (np.sin(2 * np.pi * 220 * t) + np.sin(2 * np.pi * 261.63 * t) + np.sin(2 * np.pi * 329.63 * t))
    hihat = 0.03 * np.sin(2 * np.pi * 6000 * t) * (np.mod(t, 0.25) < 0.02)
    sig = kick + chord + hihat
    return np.stack([sig, sig], axis=1).astype(np.float32)


def _phrased_vocal(dur: float = 4.0) -> np.ndarray:
    """Two distinct vocal phrases separated by a clear 1.0-second silence gap."""
    n = int(SR * dur)
    out = np.zeros((n, 2), np.float32)
    p1 = _tone(220.0, 1.2, 0.28)
    p2 = _tone(246.94, 1.2, 0.28)
    out[int(0.2 * SR):int(0.2 * SR) + len(p1)] = p1
    out[int(2.4 * SR):int(2.4 * SR) + len(p2)] = p2
    return out


def _make_session(folder: str) -> Project:
    p = Project("Coach Test", sr=SR, folder=folder)
    p.bpm = 120.0
    p.key_root = 9
    p.key_scale = "Minor"

    bt = p.add_track("Beat", "beat", "Beat")
    beat = _beat_audio(4.0)
    bt.clips.append(Clip(p.pool.add_array(beat, "beat"), 0, len(beat), 0, name="beat"))

    lead = p.add_track("Lead Vocal", "vocal", "Lead")
    vox = _phrased_vocal(4.0)
    lead.clips.append(Clip(p.pool.add_array(vox, "lead"), 0, len(vox), 0, name="lead"))

    dbl = p.add_track("Double", "vocal", "Double")
    dbl.pan = 0.0  # intentionally centered to trigger coaching
    dbl.volume_db = 0.0
    dbl.fx = []
    dbl.clips.append(Clip(p.pool.add_array(vox * 0.9, "double"), 0, len(vox), 0, name="double"))

    ad = p.add_track("Ad-libs", "vocal", "Ad-lib")
    ad.pan = 0.0  # intentionally centered & loud without delay/HPF
    ad.volume_db = 0.0
    ad.fx = []
    ad.clips.append(Clip(p.pool.add_array(vox * 0.85, "adlib"), 0, len(vox), 0, name="adlib"))

    p.lyrics = {
        "concept": "came up from nothing, loyal to my day ones in the night",
        "text": "[Hook]\nStarted from the bottom now we touch the sky\nDay ones with me we forever ride\n"
                "[Verse 1]\nLate nights in the booth turning pain to gold\nEvery bar heavy with the story told\n"
                "Stacking up the paper while they watch the climb\nNever switching sides we ahead of time",
        "start_bar": 1.0,
        "bars_per_line": 1.0,
        "timings": {},
        "section_bars": {},
        "rhyme_mode": "end",
    }
    return p


def test_vocal_check_runs_and_catches_role_issues(tmp_path):
    p = _make_session(str(tmp_path))
    lead = next(t for t in p.vocal_tracks() if t.role == "Lead")
    adlib = next(t for t in p.vocal_tracks() if t.role == "Ad-lib")

    # Regression: previously crashed with NameError: name 'eq' is not defined
    rep_lead = V.check_vocal(p, lead)
    assert 0 <= rep_lead.score <= 100
    assert rep_lead.tips

    rep_ad = V.check_vocal(p, adlib)
    titles = [t.title for t in rep_ad.tips]
    assert any("dead centre" in t.lower() for t in titles)
    assert any("delay" in t.lower() for t in titles)

    # Applying pan fix moves ad-lib off center
    pan_tip = next(t for t in rep_ad.tips if t.fix and t.fix.get("type") == "pan")
    msg = V.apply_fix(p, adlib, pan_tip.fix)
    assert "Panned" in msg
    assert abs(adlib.pan) >= 0.4


def test_adlib_alternate_pan_and_lead_gap_placement(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "app"))
    p = _make_session(str(tmp_path / "proj"))
    ad_track = p.add_track("CallResponse", "vocal", "Ad-lib")
    ad_track.clips.clear()

    meta = adlibs.save_adlib(_tone(330.0, 0.25, 0.4), SR, "Yeah", category="Hype", style="As recorded", bpm=120.0)

    # Test real L/R alternating stereo pan
    clips = adlibs.insert_into_track(p, ad_track, meta, 0, snap=False, every_bars=1, until=SR * 4, alternate_pan=True)
    assert len(clips) >= 2
    a0 = p.render_clip(clips[0])
    a1 = p.render_clip(clips[1])
    # First clip panned Left (L > R), second clip panned Right (R > L)
    assert np.sqrt(np.mean(a0[:, 0] ** 2)) > np.sqrt(np.mean(a0[:, 1] ** 2)) * 1.5
    assert np.sqrt(np.mean(a1[:, 1] ** 2)) > np.sqrt(np.mean(a1[:, 0] ** 2)) * 1.5

    # Test lead vocal gap detection & placement
    gaps = adlibs.find_lead_gaps(p, min_gap_ms=400.0)
    assert gaps, "Expected at least one silence gap between the two lead vocal phrases"
    g0, g1 = gaps[0]
    assert 1.2 * SR <= g0 <= 1.6 * SR
    assert 2.2 * SR <= g1 <= 2.5 * SR

    ad_track.clips.clear()
    placed = adlibs.insert_in_gaps(p, ad_track, meta, snap=False, alternate_pan=True, min_gap_ms=400.0)
    assert len(placed) >= 1
    assert g0 <= placed[0].start < g1


def test_studio_coach_full_audit_and_one_click_fixes(tmp_path):
    p = _make_session(str(tmp_path))
    rep_before = SC.audit_song(p)

    assert set(rep_before.pillars.keys()) == set(SC.PILLARS)
    assert 0 <= rep_before.overall_score <= 100
    assert rep_before.next_priority

    mix_titles = [it.title for it in rep_before.pillars["Mixing"].items]
    assert any("competes" in t.lower() or "centre" in t.lower() for t in mix_titles)

    # Apply Blend Layers + Shared Sends + Section Markers + Loud Master
    msg_blend, ids, special = SC.apply_coach_fix(p, dict(type="blend_layers"))
    assert "Blended" in msg_blend and special == "__send__" and ids

    dbl = next(t for t in p.vocal_tracks() if t.role == "Double")
    ad = next(t for t in p.vocal_tracks() if t.role == "Ad-lib")
    lead = next(t for t in p.vocal_tracks() if t.role == "Lead")
    assert abs(lead.pan) < 0.05
    assert abs(dbl.pan) >= 0.3
    assert abs(ad.pan) >= 0.5
    assert dbl.pan * ad.pan < 0 or abs(dbl.pan - ad.pan) > 0.1
    assert ad.sends["delay"] > -20.0
    assert ad.sends["reverb"] > -20.0

    msg_mk, _, _ = SC.apply_coach_fix(p, dict(type="section_markers"))
    assert "Added" in msg_mk
    assert len(p.markers) >= 2

    msg_m, _, m_sig = SC.apply_coach_fix(p, dict(type="master_preset", mode="loud"))
    assert "Loud Rap" in msg_m and m_sig == "__master__"
    m_inst = next(e for e in p.master_fx if e["id"] == "mastering")
    assert m_inst["enabled"] is True and m_inst["params"]["target_lufs"] == -10.0

    # Setup vocal stack adds any missing stereo pair lanes
    msg_stack, _, _ = SC.apply_coach_fix(p, dict(type="setup_vocal_stack"))
    assert msg_stack
    roles = [t.role for t in p.vocal_tracks()]
    assert roles.count("Double") >= 2
    assert roles.count("Ad-lib") >= 2
    assert "Hook" in roles

    # Re-audit after fixes: Mixing & Production scores should improve
    rep_after = SC.audit_song(p)
    assert rep_after.pillars["Mixing"].score >= rep_before.pillars["Mixing"].score
    assert rep_after.pillars["Production"].score >= rep_before.pillars["Production"].score


def test_studio_coach_ask_coach_uses_live_context(tmp_path):
    p = _make_session(str(tmp_path))
    rep = SC.audit_song(p)

    for query, expect_word in (
        ("how to mix adlibs and doubles", "ad-lib"),
        ("my vocals sound muddy", "hz"),
        ("reverb and delay settings", "120 bpm"),
        ("help with writing flow and hook", "hook"),
        ("mastering loudness lufs", "lufs"),
    ):
        ans = SC.ask_coach(p, query, rep)
        assert ans["title"] and ans["steps"]
        blob = (ans["title"] + " " + ans["answer"] + " " + " ".join(ans["steps"])).lower()
        assert expect_word in blob


def test_studio_coach_empty_song_gives_clear_guidance(tmp_path):
    p = Project("Empty", sr=SR, folder=str(tmp_path))
    rep = SC.audit_song(p)
    assert rep.stage_label.startswith("Prep")
    assert rep.pillars["Production"].score <= 25
    assert rep.pillars["Writing"].score <= 25


def test_studio_coach_gui_integration_offscreen(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path / "settings.ini"))
    monkeypatch.setenv("SIB_SMOKE_TEST", "1")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    try:
        # Studio Coach is registered in Navigator and reachable across all stages
        assert win.tabs.indexOf(win.studio_coach) >= 0
        for stage in ("write", "record", "edit", "mix"):
            win.stagebar.set_stage(stage, user=True, animate=False)
        win._show_tab(win.studio_coach)

        # Populate project and show report directly on the panel
        p = _make_session(str(tmp_path / "gui_proj"))
        win.state.set_project(p)
        rep = SC.audit_song(p)
        win.studio_coach.show_report(rep)
        assert not win.studio_coach.score_card.isHidden()
        assert len(win.studio_coach._cards) > 0

        # Ask the Coach UI updates answer card
        win.studio_coach._ask_topic("how to mix adlibs and doubles")
        assert "Ad-libs" in win.studio_coach.ans_title.text()

        # Quick workflow actions work without errors
        win.blend_layers_workflow()
        win.auto_section_markers()
        win.setup_vocal_stack_workflow()
        win.studio_coach._generate_blueprint()
        assert win.studio_coach._blueprint is not None
        win.studio_coach._apply_blueprint()
        win.studio_coach._refresh_adlib_cues()
        assert win.studio_coach.sb_cues.count() > 0

        # Stereo double stack creates paired L/R doubles
        lead = next(t for t in win.state.project.vocal_tracks() if t.role == "Lead")
        win.state.set_current_track(lead.id)
        before_n = len(win.state.project.tracks)
        win.instant_stereo_stack()
        assert len(win.state.project.tracks) == before_n + 2
    finally:
        if win.state.project is not None:
            win.state.project.dirty = False
        win.close()
        win.deleteLater()
        app.processEvents()


def test_ducked_delay_ducks_during_speech_and_matches_realtime():
    from sib_studio.core import dsp, effects, realtime
    sr = 24000
    # 0.5 s loud tone, 0.5 s loud tone again at the echo time, then 1.0 s silence
    n = sr * 2
    x = np.zeros((n, 2), np.float32)
    t = np.arange(sr) / sr
    sig = 0.4 * np.sin(2 * np.pi * 440 * t)
    x[:sr, 0] = sig
    x[:sr, 1] = sig

    dry_dly = dsp.delay(x, sr, time_ms=250.0, feedback=0.45, mix=1.0, ping_pong=True, wet_only=True, duck=0.0)
    duck_dly = dsp.delay(x, sr, time_ms=250.0, feedback=0.45, mix=1.0, ping_pong=True, wet_only=True, duck=0.9)

    # During active speech (0.3s - 0.9s), ducked delay must be substantially quieter than unducked delay
    s0, s1 = int(0.35 * sr), int(0.95 * sr)
    rms_unducked = float(np.sqrt(np.mean(dry_dly[s0:s1] ** 2)))
    rms_ducked = float(np.sqrt(np.mean(duck_dly[s0:s1] ** 2)))
    assert rms_ducked < rms_unducked * 0.45

    # In the silent tail (1.3s - 1.8s), echoes recover cleanly
    t0, t1 = int(1.3 * sr), int(1.8 * sr)
    assert float(np.sqrt(np.mean(duck_dly[t0:t1] ** 2))) > rms_ducked * 0.2

    # Real-time streaming parity with offline delay when duck > 0
    inst = effects.new_instance("delay", sync=False, time_ms=250.0, feedback=45.0, mix=80.0,
                                ping_pong=True, duck=60.0, wet_only=True)
    off = effects.process_chain(x, sr, [inst], {"bpm": 120.0})
    rack = realtime.LiveRack(sr, [inst], {"bpm": 120.0})
    xin = np.vstack([x, np.zeros((512, 2), np.float32)])
    rt_blocks = [rack.process(xin[i:i + 512]) for i in range(0, len(xin) - 512 + 1, 512)]
    rt = np.vstack(rt_blocks)[:len(x)]
    diff = float(np.sqrt(np.mean((off - rt) ** 2)))
    ref = float(np.sqrt(np.mean(off ** 2))) + 1e-9
    assert diff / ref < 0.03


def test_session_templates_and_song_blueprint(tmp_path):
    from sib_studio.core import templates as TMPL
    for tmpl in TMPL.TEMPLATES:
        p = TMPL.build_project_from_template("Demo", SR, str(tmp_path / tmpl.id), tmpl.id, include_markers=True)
        assert p.beat_tracks() and p.vocal_tracks()
        assert len(p.markers) >= 4
        dly = p.sends["delay"]["fx"][0]
        assert dly["params"]["duck"] > 0

    bp = SC.build_song_blueprint("came up from nothing, loyal to my day ones", "Modern Trap")
    assert "[Hook]" in bp["lyrics_text"] and "[Verse 1]" in bp["lyrics_text"]
    assert bp["adlib_calls"] and bp["section_bars"]

    p2 = _make_session(str(tmp_path / "cues"))
    cues = SC.suggest_adlib_cues(p2, "Modern Trap")
    assert len(cues) >= 2
    assert all(c["echo"] and c["tip"] for c in cues)


def test_ducked_reverb_ducks_during_speech_and_matches_realtime():
    from sib_studio.core import dsp, effects, realtime
    sr = 24000
    n = sr * 2
    x = np.zeros((n, 2), np.float32)
    t = np.arange(sr) / sr
    sig = 0.4 * np.sin(2 * np.pi * 330 * t)
    x[:sr, 0] = sig
    x[:sr, 1] = sig

    dry_rev = dsp.reverb(x, sr, decay_s=1.4, predelay_ms=20.0, mix=1.0, wet_only=True, duck=0.0)
    duck_rev = dsp.reverb(x, sr, decay_s=1.4, predelay_ms=20.0, mix=1.0, wet_only=True, duck=0.9)

    s0, s1 = int(0.25 * sr), int(0.95 * sr)
    rms_unducked = float(np.sqrt(np.mean(dry_rev[s0:s1] ** 2)))
    rms_ducked = float(np.sqrt(np.mean(duck_rev[s0:s1] ** 2)))
    assert rms_ducked < rms_unducked * 0.45

    # Real-time streaming parity with offline reverb when duck > 0
    inst = effects.new_instance("reverb", decay_s=1.2, predelay_ms=25.0, mix=75.0, duck=55.0, wet_only=True)
    off = effects.process_chain(x, sr, [inst], {"bpm": 120.0})
    rack = realtime.LiveRack(sr, [inst], {"bpm": 120.0})
    xin = np.vstack([x, np.zeros((512, 2), np.float32)])
    rt = np.vstack([rack.process(xin[i:i + 512]) for i in range(0, len(xin) - 512 + 1, 512)])[:len(x)]
    diff = float(np.sqrt(np.mean((off - rt) ** 2)))
    ref = float(np.sqrt(np.mean(off ** 2))) + 1e-9
    assert diff / ref < 0.03


def test_auto_comp_picks_best_phrase_from_each_take(tmp_path):
    from sib_studio.core import coach
    p = Project("AutoComp", sr=SR, folder=str(tmp_path))
    p.bpm = 120.0
    lead = p.add_track("Lead", "vocal", "Lead")

    # Take 1: Phrase 1 is clean, Phrase 2 is heavily clipped
    t1 = _phrased_vocal(4.0)
    t1[int(2.4 * SR):int(3.6 * SR)] = np.clip(t1[int(2.4 * SR):int(3.6 * SR)] * 12.0, -1.0, 1.0)

    # Take 2: Phrase 1 is heavily clipped, Phrase 2 is clean
    t2 = _phrased_vocal(4.0)
    t2[int(0.2 * SR):int(1.4 * SR)] = np.clip(t2[int(0.2 * SR):int(1.4 * SR)] * 12.0, -1.0, 1.0)

    lead.clips.append(Clip(p.pool.add_array(t1, "Take 1"), 0, len(t1), 0, name="Take 1", take=1))
    lead.clips.append(Clip(p.pool.add_array(t2, "Take 2"), 0, len(t2), 0, name="Take 2", take=2))

    res = coach.auto_comp_takes(p, lead)
    assert len(res["phrases"]) == 2
    assert res["phrases"][0][2] == "Take 1"
    assert res["phrases"][1][2] == "Take 2"
    # Original source takes are preserved intact underneath
    assert sum(1 for c in lead.clips if not c.is_comp) == 2
    assert sum(1 for c in lead.clips if c.is_comp) == 2


def test_auto_detect_phrase_throws_and_cli_coach(tmp_path, capsys):
    from sib_studio.core import cli, vocal_throws
    p = _make_session(str(tmp_path))
    lead = next(t for t in p.vocal_tracks() if t.role == "Lead")

    added = vocal_throws.auto_detect_throws(p, lead, kind="delay")
    assert len(added) >= 2
    # Running again does not duplicate existing throws
    assert vocal_throws.auto_detect_throws(p, lead, kind="delay") == []

    proj_path = p.save(os.path.join(str(tmp_path), "CoachTest.sibproj"))
    cli.main(["coach", proj_path, "--fix-mix"])
    out = capsys.readouterr().out
    assert "Studio Coach" in out and "Overall:" in out and "Updated overall score:" in out


def test_audio_engine_per_track_levels():
    from sib_studio.gui.audio_engine import AudioEngine
    eng = AudioEngine()
    tone = _tone(220.0, 0.5, 0.5)
    eng.tracks = [
        {"id": "t1", "on": True, "off": 0, "data": tone, "gl": 1.0, "gr": 0.5, "auto": None, "fallback": None, "rack": None},
        {"id": "t2", "on": False, "off": 0, "data": tone, "gl": 1.0, "gr": 1.0, "auto": None, "fallback": None, "rack": None},
    ]
    levels = eng.track_levels(pos=4096, window=1024)
    assert levels["t1"][0] > 0.35 and levels["t1"][1] < levels["t1"][0] * 0.65
    assert levels["t2"] == (0.0, 0.0)


def test_show_mix_excludes_lead_and_lead_sends(tmp_path):
    p = Project("ShowMix", sr=SR, folder=str(tmp_path))
    p.master_fx = []
    bt = p.add_track("Beat", "beat", "Beat")
    bt.fx = []
    beat = _tone(110.0, 1.0, 0.15)
    bt.clips.append(Clip(p.pool.add_array(beat, "beat"), 0, len(beat), 0, name="beat"))

    lead = p.add_track("Lead Vocal", "vocal", "Lead")
    lead.fx = []
    lead.sends["reverb"] = 0.0
    vox = _tone(440.0, 1.0, 0.35)
    lead.clips.append(Clip(p.pool.add_array(vox, "lead"), 0, len(vox), 0, name="lead"))

    full = p.mixdown(master=False)
    show = p.mixdown(master=False, exclude_roles={"Lead"})
    beat_only = p.mixdown(master=False, tracks=[bt])

    # Full mix is noticeably louder than Show Mix (which has no Lead or Lead reverb)
    assert float(np.sqrt(np.mean(full ** 2))) > float(np.sqrt(np.mean(show ** 2))) * 1.4
    # Show Mix matches Beat-only closely when only Beat + Lead exist
    n = min(len(show), len(beat_only))
    assert np.max(np.abs(show[:n] - beat_only[:n])) < 1e-4


def test_studio_polish_macro_and_mixer_group_trim_and_fx_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path / "settings.ini"))
    monkeypatch.setenv("SIB_SMOKE_TEST", "1")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")

    p = _make_session(str(tmp_path / "polish"))
    p.master_fx = []
    msg, _, special = SC.apply_coach_fix(p, dict(type="studio_polish"))
    assert "Studio Polish:" in msg and special == "__send__"
    assert len(p.markers) >= 2
    assert any(e["id"] == "mastering" and e.get("enabled", True) for e in p.master_fx)
    lead = next(t for t in p.vocal_tracks() if t.role == "Lead")
    assert len(lead.throws) >= 1

    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.main_window import MainWindow
    from sib_studio.gui.dialogs import ExportDialog

    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    try:
        win.state.set_project(p)
        # Test Mixer group trim preserves relative offset between Lead and Ad-libs
        ad = next(t for t in p.vocal_tracks() if t.role == "Ad-lib")
        rel_before = lead.volume_db - ad.volume_db
        win.mixer.nudge_group("vocals", 2.0)
        assert abs((lead.volume_db - ad.volume_db) - rel_before) < 1e-5

        # Test FX Rack Copy & Paste chain onto another track
        win.state.set_current_track(lead.id)
        win.fx.refresh()
        win.fx._copy_chain()
        assert win.fx.b_paste.isEnabled()
        ad.fx = []
        win.state.set_current_track(ad.id)
        win.fx.refresh()
        win.fx._paste_chain()
        assert len(ad.fx) == len(lead.fx) and len(ad.fx) > 0

        # Test ExportDialog delivery presets & Show Mix toggle
        dlg = ExportDialog(p, False, win)
        dlg.delivery_preset.setCurrentIndex(1)  # Streaming -14 LUFS
        assert dlg.lufs.value() == -14.0
        dlg.show_mix.setChecked(True)
        assert dlg.export_button.isEnabled()
        dlg.close()
    finally:
        p.dirty = False
        win.close()
        win.deleteLater()
        app.processEvents()
