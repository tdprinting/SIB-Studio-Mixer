"""Phase P1 & P2 verification tests: voicings, counter sync, hat choke, stem parity, 4-bar drums, MIDI bends & GUI."""
from __future__ import annotations

import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sib_studio.core import beats as lib
from sib_studio.core.beatgen import drums as D, engine as E, sounds as S, theory as T

SR = 22050
SYNTH = dict(drums="kit:sib", bass="synth:808", chords="synth:pad", melody="synth:pluck", counter="synth:arp")


def test_broken_chord_root_and_extensions():
    root, scale = 2, "minor"   # D minor
    prog = [0, 5, 2, 6]
    rng = T.new_rng(42)
    ch = T.chord_track(root, scale, prog, 4, rng, rhythm="broken", size=4, octave=4, style="melodic_trap", has808=True)
    # On beat 1 (s0 = b * 16) and beat 3 (s0 + 8), the first note emitted in "broken" is the true chord root
    for b, deg in enumerate(prog):
        expected_pc = T.degree_pitch(root, scale, deg, 3) % 12
        bar_bass = [nt[2] for nt in ch if abs(nt[0] - b * 16) < 1e-6 and nt[1] == 8]
        assert bar_bass and bar_bass[0] % 12 == expected_pc

    # Chord Strip helper updates bar degree & voicing quality cleanly
    pl = E.make_plan("melodic trap", seed=8, sounds=SYNTH)
    pl2 = E.update_chord_bar(pl, 1, degree=3, quality="9th")
    assert pl2["progression"][1] == 3
    assert pl2["chord_qualities"][1] == "9th"
    sym = T.chord_symbol(pl2["root"], pl2["scale"], 3, quality="9th", style=pl2["style"])
    assert "9" in sym

    # Reroll("melody") refreshes counter-melody while leaving drums & chords untouched
    r_mel = E.reroll(pl, "melody")
    assert r_mel["drum_events"] == pl["drum_events"]
    assert r_mel["chords"] == pl["chords"]
    assert r_mel["melody"] != pl["melody"]


def test_hat_choke_and_round_robin():
    sps = 0.125
    # Open hat at step 0 alone vs open hat at step 0 choked by closed hat at step 1 (0.125 s)
    alone = S.render_drums("sib", [(0.0, "openhat", 100)], sps, 1.0, SR)["openhat"][:, 0]
    choked = S.render_drums("sib", [(0.0, "openhat", 100), (1.0, "hat", 100)], sps, 1.0, SR)["openhat"][:, 0]
    after_choke = int(0.145 * SR)
    assert float(np.abs(alone[after_choke:after_choke + 2000]).mean()) > 1e-3
    assert float(np.abs(choked[after_choke:after_choke + 2000]).max()) < 1e-5

    # Round-robin makes consecutive synthesized hi-hats subtly distinct (no frozen machine-gun array)
    hats = S.render_drums("sib", [(0.0, "hat", 100), (4.0, "hat", 100)], sps, 1.0, SR)["hat"][:, 0]
    h1 = hats[:int(0.05 * SR)]
    h2 = hats[int(0.5 * SR):int(0.55 * SR)]
    assert not np.allclose(h1, h2)

    # Extra genre percussion voices synthesize clean finite audio
    for v in ("shaker", "crash", "logdrum", "snap"):
        hit = D.synth_hit(v, SR)
        assert len(hit) > 100 and np.isfinite(hit).all() and float(np.abs(hit).max()) > 0.2


def test_stem_mix_parity_and_stems_pack(tmp_path):
    pl = E.make_plan("dark trap", length="short", seed=15, sounds=SYNTH)
    stems, mix = E.render(pl, SR)
    ev, _ = E.arrange(pl)
    sps = 60.0 / pl["bpm"] / 4.0
    t_full0 = time.perf_counter()
    mix2, proc_stems = E.mixdown(pl, stems, ev, SR, sps, return_stems=True)
    full_elapsed = time.perf_counter() - t_full0
    assert "fx" in proc_stems
    assert set(E.PARTS).issubset(set(proc_stems))
    assert np.allclose(mix, mix2, atol=1e-4)

    # Fast cached _remix path is significantly faster than full stem bus mixdown
    unit_proc = E.process_stems(pl, stems, ev, SR, sps, apply_user_gains=False)
    t0 = time.perf_counter()
    fast_mix = E.master_from_processed(pl, unit_proc, None, SR, sps, mutes={"counter"})
    elapsed = time.perf_counter() - t0
    assert np.isfinite(fast_mix).all() and elapsed < full_elapsed * 0.65

    # Export Stems Pack writes WAVs + MIDI + .sibbeat.json + Stem notes.txt
    pack_dir = tmp_path / "stems_pack"
    written = E.export_stems_pack(pl, stems, mix, SR, str(pack_dir))
    exts = {os.path.splitext(p)[1].lower() for p in written}
    assert ".wav" in exts and ".mid" in exts and ".json" in exts and ".txt" in exts


def test_multibar_drum_grid_and_plan_roundtrip(tmp_path, monkeypatch):
    pl = E.make_plan("trap", length="song", seed=19, sounds=SYNTH)
    gb = D.events_to_grid_bars(pl["drum_events"], bars=4)
    # Customize Bar 1 kick=[0, 8], Bar 2 kick=[0, 6, 10] + a 4x 32nd trap roll on Bar 2 hat step 12
    for s in range(16):
        gb[0]["kick"][s]["on"] = s in (0, 8)
        gb[1]["kick"][s]["on"] = s in (0, 6, 10)
    gb[1]["hat"][12] = dict(on=True, vel=110, div=4)

    edited = E.apply_drum_grid_bars(pl, gb)
    assert edited["kick_by_bar"][0] == [0, 8]
    assert edited["kick_by_bar"][1] == [0, 6, 10]
    # Verify 4 sub-hits emitted in Bar 2 step 12..13 ([28.0, 28.25, 28.5, 28.75])
    roll_hits = [st for st, v, _ in edited["drum_events"] if v == "hat" and 28.0 <= st < 29.0]
    assert len(roll_hits) >= 4

    # Custom sections + JSON round-trip
    edited["custom_sections"] = [["Intro", 2, 0.3, ["chords"]], ["Hook", 4, 1.0, list(E.PARTS)]]
    p_json = tmp_path / "beat.sibbeat.json"
    E.save_plan_json(edited, str(p_json))
    loaded = E.load_plan_json(str(p_json))
    assert loaded["kick_by_bar"][1] == [0, 6, 10]
    assert isinstance(loaded["melody"][0], tuple) and len(loaded["melody"][0]) == 4
    assert isinstance(loaded["bass"][0], tuple) and len(loaded["bass"][0]) == 5
    secs = E.sections(loaded)
    assert len(secs) == 2 and secs[0][0] == "Intro" and isinstance(secs[0][3], set)

    # Beat Library card embeds beat_plan
    monkeypatch.setattr(lib, "library_dir", lambda: str(tmp_path))
    loop_pl = E.make_plan("trap", length="loop", seed=3, sounds=SYNTH)
    _st, loop_mix = E.render(loop_pl, SR)
    meta = E.save_plan_to_library(loop_pl, loop_mix, SR, analyse=False)
    assert "beat_plan" in meta and meta["beat_plan"]["title"] == loop_pl["title"]


def test_midi_pitch_bend_track_count(tmp_path):
    pl = E.make_plan("uk drill with sliding 808s", seed=23, glide=0.95, sounds=SYNTH)
    # Guarantee at least one glide note
    b0 = list(pl["bass"][0])
    b0[4] = b0[2] + 12
    pl["bass"][0] = tuple(b0)
    mid_path = E.write_midi(pl, str(tmp_path / "drill.mid"))
    raw = open(mid_path, "rb").read()
    assert raw[:4] == b"MThd"
    assert raw.count(b"MTrk") == 1 + len(E.PARTS)
    assert b"\xe0" in raw   # Pitch-bend events emitted on bass channel 0


def test_panel_and_pianoroll_offscreen_smoke(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import theme
    from sib_studio.gui.beatmaker_panel import BeatMakerPanel
    from sib_studio.gui.state import StudioState

    app = QApplication.instance() or QApplication([])
    theme.apply(app, "glass")
    st = StudioState()
    panel = BeatMakerPanel(st)
    panel.sr = SR

    pl = E.make_plan("dark trap", length="short", seed=6, sounds=SYNTH)
    raw_stems, mix = E.render(pl, SR)
    bundle = panel._build_session_bundle(pl, raw_stems, set())
    gen = panel._next_gen()

    # Stale generation id is ignored cleanly
    panel._show((gen - 1, pl, bundle))
    assert panel.plan is None

    # Current generation populates UI, 4-bar sequencer, chord strip, scrubber & Piano Roll
    panel._show((gen, pl, bundle))
    assert panel.plan is not None
    assert len(panel.scrubber.spans) == len(E.SONG_FORMS["short"][1])

    # Switch sequencer bars & copy bar 1 -> all
    panel.sequencer.select_bar(2)
    panel.sequencer.buttons["kick"][4].setChecked(True)
    panel.sequencer.select_bar(0)
    gb = panel.sequencer.current_grid_bars()
    assert gb[2]["kick"][4]["on"] is True
    panel.sequencer.copy_bar1_to_all()

    # Piano roll layer switch & tuple export
    for p_name in ("melody", "chords", "counter", "bass"):
        panel.pianoroll._switch_part(p_name)
        exported = panel.pianoroll.canvas.export_tuples(p_name)
        assert isinstance(exported, list)
    panel.stop(reset_pos=True)
    panel.close()
    # Release timer- and callback-owned children while Qt is still alive.
    from PySide6.QtCore import QEvent
    panel.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
