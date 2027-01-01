"""1.33 music theory voicings, musical cohesion, Post Malone anthem & Nashville country tests."""
from __future__ import annotations

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    arrangement,
    cohesion,
    country_player,
    engine as E,
    production,
    rap,
    session,
    voicings,
    workstation,
)


# ── Instrument-specific chord voicings ───────────────────────────────────────

@pytest.mark.parametrize("sound,expected", [
    ("live:grand", "piano"),
    ("live:piano", "piano"),
    ("live:felt", "piano"),
    ("live:stage73", "epiano"),
    ("synth:rhodes", "epiano"),
    ("live:steelgtr", "guitar"),
    ("live:guitar", "guitar"),
    ("live:nylon", "guitar"),
    ("live:clean", "guitar"),
    ("live:strings", "strings"),
    ("live:cello", "strings"),
    ("synth:pad", "pad"),
    ("live:organ", "pad"),
    ("live:vibes", "plucked"),
    ("live:harp", "plucked"),
    ("live:glass", "plucked"),
])
def test_voicing_family_classification(sound, expected):
    assert voicings.family(sound) == expected


@pytest.mark.parametrize("sound", [
    "live:grand", "live:stage73", "live:steelgtr",
    "live:strings", "synth:pad", "live:vibes",
])
def test_voice_leading_stays_above_mud_zone_and_preserves_pitch_classes(sound):
    fam = voicings.family(sound)
    prof = voicings.PROFILES[fam]
    # I - V - vi - IV in C major with low muddy source voicings
    prog = [
        [36, 40, 43, 47],  # Cmaj7 way too low
        [43, 47, 50, 53],  # G7
        [45, 48, 52, 55],  # Am7
        [41, 45, 48, 52],  # Fmaj7
    ]
    prev = None
    jumps = []
    for raw in prog:
        voiced = voicings.voice_lead_for_instrument(prev, raw, sound, has808=True)
        assert voiced == sorted(voiced)
        # Never sink into low-register mud (even below 808 floor)
        assert min(voiced) >= prof.floor
        assert max(voiced) <= prof.ceiling
        # Preserve every distinct pitch class so beat-aligned melodies stay consonant
        assert {n % 12 for n in voiced} == {n % 12 for n in raw}
        # Orchestral strings keep wide SATB bottom spacing when bass voice is below A3
        if fam == "strings" and len(voiced) >= 2 and voiced[0] < 57:
            assert voiced[1] - voiced[0] >= 7
        if prev is not None:
            common = min(len(prev), len(voiced))
            jumps.append(sum(abs(a - b) for a, b in zip(prev[:common], voiced[:common])) / common)
        prev = voiced
    # Smooth voice leading across chord changes
    assert sum(jumps) / len(jumps) <= 3.5


def test_revoice_chords_preserves_timings_and_velocities():
    raw = [
        (0.0, 14.0, 48, 82), (0.0, 14.0, 52, 80), (0.0, 14.0, 55, 78),
        (16.0, 14.0, 53, 84), (16.0, 14.0, 57, 81), (16.0, 14.0, 60, 79),
    ]
    out = voicings.revoice_chords(raw, [0, 3], 0, "major", ["triad", "triad"], "live:stage73", "rnb", has808=True)
    assert len(out) == len(raw)
    assert [n[0] for n in out] == [n[0] for n in raw]
    assert [n[1] for n in out] == [n[1] for n in raw]
    assert all(n[2] >= voicings.PROFILES["epiano"].floor for n in out)


# ── Musical cohesion engine ──────────────────────────────────────────────────

def test_cohesion_gating_preserves_legacy_plans():
    p = E.make_plan("emotional melodic piano trap", style="melodic_trap", mood="emotional", seed=1331)
    assert p["design"]["musical_cohesion"] == 1
    assert p["design"]["studio_mix"] == 1
    assert cohesion.active(p)

    # Legacy plans without musical_cohesion flag stay untouched
    legacy = dict(p, design={k: v for k, v in p["design"].items() if k != "musical_cohesion"})
    assert not cohesion.active(legacy)
    assert cohesion.verse_comp_mode(legacy, arrangement.Bar("Verse", 0, 0, 8, False, False, 1.0, 16)) is None

    # Special modes opt out cleanly
    for override in (
        {"density": "original"},
        {"direction": "switch"},
        {"reference": {"bpm": 120}},
        {"sketch": {"follow": True}},
        {"songbook": {"id": "test"}},
        {"instrument_clip": {"enabled": True}},
    ):
        assert not cohesion.active(dict(p, **override))


def test_unify_melody_enforces_period_structure_non_overlap_and_beat_agreement():
    chords = []
    # 8-bar progression in A major: I - I - IV - V - I - I - IV - I
    roots = (57, 57, 62, 64, 57, 57, 62, 57)
    for b, r in enumerate(roots):
        for off in (0, 4, 7):
            chords.append((b * 16.0, 14.0, r + off, 78))
    # Deliberately jagged, overlapping, off-chord input melody
    messy = [
        (0.0, 6.0, 69, 85), (4.0, 4.0, 83, 82), (8.0, 5.0, 61, 80),
        (16.0, 6.0, 73, 84), (24.0, 5.0, 69, 80),
        (32.0, 4.0, 74, 83), (36.0, 4.0, 88, 81),
        (48.0, 4.0, 76, 82), (56.0, 4.0, 69, 80),
        (64.0, 4.0, 73, 84), (72.0, 4.0, 76, 82),
        (80.0, 4.0, 69, 83), (88.0, 4.0, 73, 80),
        (96.0, 4.0, 74, 82), (104.0, 4.0, 78, 80),
        (112.0, 4.0, 71, 81), (120.0, 4.0, 76, 80),
    ]
    out = cohesion.unify_melody(messy, chords, 8, 9, "major", None, "pop", seed=42, anthem=True)
    assert out
    chord_pcs = [{m % 12 for t, _, m, _ in chords if int(t // 16) == b} for b in range(8)]
    for i, (t, d, m, v) in enumerate(out):
        b = int(t // 16)
        assert 0 <= b < 8
        assert t + d <= (b + 1) * 16.0 + 1e-6
        if i + 1 < len(out):
            assert t + d <= out[i + 1][0] + 1e-6
        local = t - b * 16
        if abs(local - round(local)) < 0.01 and round(local) % 4 == 0:
            assert m % 12 in chord_pcs[b]
    # Bar 7 lands on tonic or mediant (A=9 or C#=1)
    bar7 = [n for n in out if int(n[0] // 16) == 7]
    assert bar7 and bar7[-1][2] % 12 in (9, 1)


def test_separate_registers_resolves_overlap_and_counter_clashes():
    chords = [(0.0, 8.0, 69, 75), (0.0, 8.0, 73, 75), (0.0, 8.0, 76, 75)]
    mel = [(0.0, 4.0, 72, 85), (4.0, 4.0, 74, 85)]
    counter = [(0.0, 4.0, 72, 70), (4.0, 4.0, 75, 70)]  # unison and minor-2nd clash
    m2, c2, ct2 = cohesion.separate_registers(mel, chords, counter)
    assert max(n[2] for n in c2) < max(n[2] for n in m2)
    for (mt, md, mm, _), (ct, cd, cm, _) in zip(m2, ct2):
        assert abs(mm - cm) not in (0, 1, 13)


def test_verse_comp_mode_stabilizes_verse_groove():
    p = E.make_plan("Post Malone type beat", seed=1332)
    modes = [cohesion.verse_comp_mode(p, arrangement.Bar("Verse", 0, i, 8, False, False, 1.0, 16))
             for i in range(4)]
    assert modes[0] == modes[1] == modes[2]
    assert modes[3] != modes[0]
    assert cohesion.verse_comp_mode(p, arrangement.Bar("Hook", 0, 0, 8, False, False, 1.0, 16)) is None


# ── Post Malone inspiration ("anthem" color & Country crossover) ─────────────

@pytest.mark.parametrize("prompt", [
    "Post Malone type beat",
    "Posty type beat",
    "guitar trap beat",
    "melodic guitar trap instrumental",
    "pop trap beat",
])
def test_post_malone_prompts_route_to_anthem_color(prompt):
    assert production.color_hint(production.reference_text(prompt)) == "anthem"
    p = E.make_plan(prompt, seed=1333)
    assert (p.get("rap") or {}).get("color") == "anthem"
    assert 118 <= p["bpm"] <= 146
    assert p["design"]["musical_cohesion"] == 1
    assert p["sounds"]["chords"].startswith("live:")
    assert p["sounds"]["melody"].startswith("live:")
    assert len({p["sounds"]["melody"], p["sounds"]["chords"], p["sounds"]["counter"]}) == 3


def test_post_malone_negation_and_explicit_overrides():
    assert production.color_hint(production.reference_text("trap beat without Post Malone")) is None
    assert production.color_hint(production.reference_text("melodic beat, avoid Posty style")) is None
    p = E.make_plan("Post Malone type beat", bpm=128, root=9, scale="major", length="loop8", seed=1334)
    assert p["bpm"] == 128
    assert p["root"] == 9 and p["scale"] == "major"
    assert p["length"] == "loop8"


def test_post_malone_country_crossover_routing():
    cp = E.make_plan("Post Malone country pop", seed=1335)
    assert cp["style"] == "country"
    assert cp["playing"]["country"] == "radio"
    assert cp["design"]["nashville_strum"] == 1

    ct = E.make_plan("Post Malone country rap", seed=1336)
    assert ct["style"] == "country"
    assert ct["playing"]["country"] == "trap"


def test_anthem_color_is_valid_and_distinct_from_existing_colors():
    assert "anthem" in production.COLORS
    spec = production.COLORS["anthem"]
    for name, other in production.COLORS.items():
        if name != "anthem":
            assert spec.trios != other.trios
    valid_voices = set(session.ROLE.values())
    for trio in spec.trios:
        assert len(trio) == 3 and len(set(trio)) == 3
        assert trio[1] not in session.SOLOISTS
        for voice in trio:
            assert voice in valid_voices


def test_anthem_progression_produces_coherent_4_and_8_bar_charts():
    for scale in ("major", "minor"):
        p4 = rap.anthem_progression(scale, seed=7, bars=4)
        p8 = rap.anthem_progression(scale, seed=7, bars=8)
        assert len(p4) == 4 and len(set(p4)) >= 3
        assert len(p8) == 8 and p8[:4] == p4


# ── Country deep-dive & Neon Moon two-step benchmark ─────────────────────────

@pytest.mark.parametrize("prompt", [
    "90s country neon moon two-step instrumental",
    "classic 90s country slow two-step with weeping pedal steel",
])
def test_90s_country_two_step_uses_nashville_strumming_and_sticks_groove(prompt):
    p = E.make_plan(prompt, seed=1992, length="auto_song", beat_vocals=False, environment="off")
    assert p["style"] == "country"
    assert p["playing"]["country"] == "porch"
    assert 96 <= p["bpm"] <= 106
    assert p["design"]["nashville_strum"] == 1
    assert p["design"]["studio_mix"] == 1
    # Verify Nashville rolling strum pattern directly via country_player.backbeat
    bar_hook = arrangement.Bar("Hook", 0, 0, 8, False, False, 1.0, 16, guides=(1, 4), root_pc=9)
    strings = {45: 1, 52: 2, 57: 3, 61: 4, 64: 5}
    grip = (45, 52, 57, 61, 64)
    low = [(0.0, 7.0, 33), (8.0, 15.0, 40)]
    strummed = country_player.backbeat(p, bar_hook, strings, grip, low, [], 0.06)
    slots = sorted({round(s[1]) for s in strummed})
    assert {0, 4, 6, 8, 10, 12, 14}.issubset(set(slots))


def test_country_ballad_stays_on_brushes():
    p = E.make_plan("slow country ballad with acoustic guitar", seed=1337)
    assert p["style"] == "country"
    assert p["playing"]["country"] == "brushes"


def test_highway_country_backbeat_preserved():
    p = E.make_plan("country highway road band", seed=1338)
    assert p["playing"]["country"] == "highway"
    assert p["design"].get("nashville_strum") != 1
    bar_hook = arrangement.Bar("Hook", 0, 0, 8, False, False, 1.0, 16, guides=(1, 4), root_pc=9)
    strings = {45: 1, 52: 2, 57: 3, 61: 4, 64: 5}
    grip = (45, 52, 57, 61, 64)
    low = [(0.0, 7.0, 33), (8.0, 15.0, 40)]
    strummed = country_player.backbeat(p, bar_hook, strings, grip, low, [], 0.0)
    assert len(strummed) >= 2
    assert 6 in {round(s[1]) for s in strummed} or 4 in {round(s[1]) for s in strummed}


# ── New 1.33 Presets, Ideas, Serialization & Audio Renders ───────────────────

NEW_PRESET_NAMES = (
    "Trap · Neon highway",
    "Pop · Golden hour",
    "Country · Neon pickup",
    "Country · Neon two-step",
)


def test_new_presets_registered_before_final_five_and_ideas_present():
    names = [p["name"] for p in E.BEAT_PRESETS]
    for name in NEW_PRESET_NAMES:
        assert name in names
        assert names.index(name) < len(names) - 5
    # Ideas list includes Post Malone and 90s Country two-step inspiration
    joined = " ".join(workstation.IDEAS).lower()
    assert "post malone" in joined
    assert "two-step" in joined or "90s country" in joined


@pytest.mark.parametrize("name", NEW_PRESET_NAMES)
def test_new_presets_roundtrip_and_render_balanced_stereo(name):
    preset = next(p for p in E.BEAT_PRESETS if p["name"] == name)
    p = E.make_plan(
        preset["idea"],
        style=preset["style"],
        mood=preset["mood"],
        bpm=preset["bpm"],
        swing=preset.get("swing", 0.0),
        humanize=preset.get("humanize", 0.2),
        seed=1339,
        length="loop8",
        beat_vocals=False,
        environment="off",
    )
    recalled = E.deserialize_plan(E.serializable_plan(p))
    assert E.arrange(p) == E.arrange(recalled)
    stems, mix = E.render(p, sr=16000)
    assert mix.ndim == 2 and mix.shape[1] == 2 and len(mix) > 16000
    assert np.isfinite(mix).all()
    rms = float(np.sqrt(np.mean(mix ** 2)))
    peak = float(np.max(np.abs(mix)))
    assert 0.04 < rms < 0.65
    assert 0.20 < peak <= 1.01
    # Every core stem contributes real audio
    for key in ("drums", "bass", "chords", "melody"):
        val = stems[key]
        arr = sum(val.values()) if isinstance(val, dict) else val
        assert float(np.sqrt(np.mean(arr ** 2))) > 1e-4


# ── 1.33.1 Studio Realism: E9 Pedal Steel, Telecaster Double-Stops, Anthemic Comping ──

def test_90s_neon_moon_casts_dream_band_and_plays_e9_steel_and_tele_double_stops():
    from sib_studio.core.beatgen import pedal_steel, performance

    for kw in (
        dict(idea="90s country neon moon slow two-step", seed=1992, length="auto_song"),
        dict(idea=next(p["idea"] for p in E.BEAT_PRESETS if p["name"] == "Country · Neon two-step"),
             style="country", mood="emotional", bpm=102, seed=1992, length="auto_song"),
    ):
        p = workstation.compose(False, **kw)[0]
        assert p["design"].get("nashville_90s") == 1
        assert p["sounds"]["melody"] == "live:pedalsteel"
        assert p["sounds"]["chords"] == "live:steelgtr"
        assert p["sounds"]["counter"] == "live:twang"
        assert p["sounds"]["bass"] == "live:pickbass"
        assert p["sounds"]["drums"] == "kit:livesticks"

        ev, _ = E.arrange(p)
        # Active Brent Mason Telecaster double-stops across Intro, Verse & Hooks
        assert len(ev["counter"]) >= 60
        # Continuous double-tracked strumming acoustic guitar
        assert len(ev["chords"]) >= 400
        # Driving 90s walking P-bass (root + bounce + 5th + diatonic walk-ins)
        assert len(ev["bass"]) >= 180

        # E9 two-string chordal pedal steel keeps 1-to-1 length with score & populates Touch.partner
        take, swing, expanded = performance.perform(p, "melody", ev["melody"][:6])
        assert expanded and not swing
        assert len(take) == len(ev["melody"][:6])
        assert any(row[4].partner > 0 for row in take)

        # Preview slicing (first > 0) stays bit-identical to full render on E9 steel
        sr = 16000
        touch = take[0][4]
        events = [(i * 1.2, 73, 88, 0.85, touch) for i in range(3)]
        bank = session._players()
        full = pedal_steel.play(events, sr, 4 * sr, bank, session._stroke, session._wave, first=0)
        start = round(1.2 * sr)
        slc = pedal_steel.play([(t - 1.2, *r) for t, *r in events], sr, round(1.19 * sr),
                               bank, session._stroke, session._wave, first=1)
        np.testing.assert_array_equal(slc, full[start:start + len(slc)])


def test_post_malone_anthem_keeps_stereo_guitar_chords_and_active_counter():
    p = workstation.compose(False, idea="Post Malone type beat", seed=4444, length="auto_song")[0]
    assert (p.get("rap") or {}).get("color") == "anthem"
    assert p["sounds"]["chords"] in ("live:steelgtr", "live:nylon", "live:clean")
    ev, _ = E.arrange(p)
    # Rhythmic fingerpicked / strummed guitar accompaniment (never 1 block hit per bar!)
    assert len(ev["chords"]) >= 180
    # Active counter-melody answers in Hook 1 & Hook 2 (never 2 stray notes!)
    assert len(ev["counter"]) >= 16
    # Melody stays strictly non-overlapping & in-range
    mel = p["melody"]
    assert len(mel) >= 12
    assert all(a[0] + a[1] <= b[0] + 0.01 for a, b in zip(mel, mel[1:]))


@pytest.mark.parametrize("idea,style,bpm,crhythm", [
    ("emotional melodic piano trap, rainy night", "melodic_trap", 144, "broken"),
    ("upbeat sunlit pop instrumental with piano and acoustic guitar", "pop", 114, "auto"),
])
def test_modern_pop_and_melodic_trap_use_rhythmic_comping_and_active_counter(idea, style, bpm, crhythm):
    p = workstation.compose(False, idea=idea, style=style, bpm=bpm, chord_rhythm=crhythm,
                            seed=3030, length="auto_song")[0]
    ev, _ = E.arrange(p)
    assert len(ev["chords"]) >= 180
    assert len(ev["counter"]) >= 12


# ── Post-Generation Studio Finisher Pipeline Tests ───────────────────────────

def test_studio_finisher_auto_profile_routing_and_legacy_gating():
    from sib_studio.core.beatgen import finisher

    p_country = E.make_plan("90s country neon moon slow two-step", seed=1992)
    p_anthem = E.make_plan("Post Malone type beat", seed=4444)
    p_trap = E.make_plan("dark trap beat", style="trap", seed=1001)
    p_boom = E.make_plan("90s boom bap beat", style="boombap", seed=1002)

    assert finisher.active(p_country)
    assert finisher.resolve_profile(p_country, "auto").key == "nashville_warm"
    assert finisher.resolve_profile(p_anthem, "auto").key == "radio_gloss"
    assert finisher.resolve_profile(p_trap, "auto").key == "modern_punch"
    assert finisher.resolve_profile(p_boom, "auto").key == "analog_tape"

    # Legacy plans without studio_finisher flag stay untouched
    legacy = dict(p_trap, design={k: v for k, v in p_trap["design"].items() if k != "studio_finisher"})
    assert not finisher.active(legacy)

    # Explicit bypass turns finisher off cleanly
    bypassed = finisher.change(p_country, profile="off")
    assert not finisher.active(bypassed)


def test_studio_finisher_workstation_settings_and_render_parity(tmp_path):
    from sib_studio.core import analysis
    from sib_studio.core.beatgen import finisher

    p = workstation.compose(False, idea="Post Malone type beat", seed=4444, length="loop")[0]
    fields = {f["key"]: f for group in workstation.settings(p).values() for f in group}
    assert {"finisher_profile", "finisher_bloom", "finisher_unmask"} <= set(fields)
    assert fields["finisher_profile"]["value"] == "auto"

    # Parking works when bypassed
    off = workstation.apply_settings(p, {"finisher_profile": "off"})
    off_keys = {f["key"] for group in workstation.settings(off).values() for f in group}
    assert "finisher_bloom" not in off_keys and "finisher_unmask" not in off_keys

    # Standalone finish_plan & render_mix match master_from_processed cleanly
    sr = 16000
    finished, report = finisher.finish_plan(p, sr=sr, profile="radio_gloss")
    assert finished.ndim == 2 and finished.shape[1] == 2 and np.isfinite(finished).all()
    assert analysis.true_peak_db(finished, sr) <= -1.35
    assert "Radio Gloss" in report.summary()
    assert "Studio Finisher" in finisher.inspect_mix(finisher.change(p, profile="radio_gloss"), finished, sr)

    # Parity between render_mix and master_from_processed with Finisher active
    p_rg = finisher.change(p, profile="radio_gloss")
    mix_stream = E.render_mix(p_rg, sr=sr)
    units = E.render_units(p_rg, sr=sr)
    sps = 15.0 / p_rg["bpm"]
    n = max(len(a) for a in units.values())
    fx = E.mixing.transition_track(p_rg, E.sections(p_rg), sps, n, sr) if hasattr(E, "mixing") else None
    from sib_studio.core.beatgen import mixing as M
    fx = M.transition_track(p_rg, E.sections(p_rg), sps, n, sr)
    mix_cached = E.master_from_processed(p_rg, units, fx, sr, sps)
    np.testing.assert_allclose(mix_stream, mix_cached, atol=2e-6)

    # Standalone WAV mastering tool works on raw WAV files
    import soundfile as sf
    raw_wav = tmp_path / "draft.wav"
    sf.write(str(raw_wav), finished * 0.5, sr, subtype="PCM_16")
    out_wav, wav_report = finisher.finish_wav(raw_wav, profile="vocal_ready")
    assert out_wav.exists()
    assert wav_report.profile == "vocal_ready"
    assert wav_report.after.true_peak_db <= -1.35


def test_visual_studio_finisher_desktop_widget_and_mobile_ab_endpoints(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from sib_studio.core.beatgen import finisher, mixing as M
    from sib_studio.gui.finisher_panel import StudioFinisherPanel
    import mobile.studio as mobile_studio

    monkeypatch.setattr(mobile_studio, "TMP", tmp_path)

    app = QApplication.instance() or QApplication([])
    p = workstation.compose(False, idea="90s country neon moon slow two-step", seed=1992, length="loop")[0]
    sr = 16000
    units = E.render_units(p, sr=sr)
    sps = 15.0 / p["bpm"]
    n = max(len(a) for a in units.values())
    fx = M.transition_track(p, E.sections(p), sps, n, sr)
    finished = E.master_from_processed(p, units, fx, sr, sps)
    raw = finisher.ab_bypass_mix(p, units, fx, sr, sps)
    assert raw.shape == finished.shape and np.isfinite(raw).all()
    assert not np.allclose(raw, finished)

    # Desktop StudioFinisherPanel telemetry, paint, profile cards & A/B signals
    panel = StudioFinisherPanel()
    panel.resize(420, 380)
    panel.toggle_btn.setChecked(True)
    data = finisher.metrics_dict(p, finished, sr)
    assert data["active"] and data["resolved"] == "nashville_warm"
    assert len(data["bands"]) == 5
    panel.update_state(data, ab_raw=False)
    assert "Nashville Warm" in panel.toggle_btn.text()
    assert panel.profile_cards["auto"].isChecked()
    # Render custom QPainter spectrum offscreen cleanly
    pix = panel.spectrum.grab()
    assert pix.width() > 0 and pix.height() > 0

    picked = []
    ab_states = []
    panel.profile_selected.connect(picked.append)
    panel.ab_toggled.connect(ab_states.append)
    panel.profile_cards["radio_gloss"].click()
    panel.ab_btn.click()
    assert picked == ["radio_gloss"]
    assert ab_states == [True]

    # Mobile worker returns finisher telemetry on render & supports finisher_ab
    res = mobile_studio.handle({
        "action": "render",
        "plan": E.serializable_plan(p),
        "part": "full",
        "sr": 16000,
    })
    assert "finisher" in res and len(res["finisher"]["bands"]) == 5
    assert res["finisher"]["resolved"] == "nashville_warm"

    ab_res = mobile_studio.handle({
        "action": "finisher_ab",
        "plan": E.serializable_plan(p),
        "part": "full",
        "sr": 16000,
    })
    assert ab_res["sr"] == 16000
    assert ab_res["finisher"]["active"] is False
    assert len(ab_res["finisher"]["bands"]) == 5



