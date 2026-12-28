"""Phase P0 verification tests for Beat Maker: parser, Verse 808 lock, 808 choke, DSP, reference & Qt-free core."""
from __future__ import annotations

import ast
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sib_studio.core.beatgen import brain as B, drums as D, engine as E, mixing as M, reference as R, sounds as S, theory as T

SR = 22050
SYNTH = dict(drums="kit:sib", bass="synth:808", chords="synth:pad", melody="synth:pluck", counter="synth:arp")


def test_parse_idea_no_false_am_and_longest_role():
    p = E.parse_idea("i am making an aggressive phonk cowbell beat in a club")
    assert p["root"] is None and p["scale"] is None
    assert p["roles"] == ["cowbell"]

    p2 = E.parse_idea("chill electric piano beat in F#m at 92 bpm")
    assert p2["root"] == 6 and p2["scale"] == "minor"
    assert p2["roles"] == ["rhodes"]

    # Explicit user scale "minor" is not overwritten by mood scale (epic -> harmonic minor)
    pl = E.make_plan("epic anthem in C minor", seed=7, sounds=SYNTH)
    assert pl["root"] == 0 and pl["scale"] == "minor"


def test_verse_kick_808_lock_and_drop():
    pl = E.make_plan("hard trap", length="song", seed=12, sounds=SYNTH)
    ev, _bars = E.arrange(pl)
    secs = E.sections(pl)
    # Locate Verse 1 bar range
    bar = 0
    verse_span = None
    hook2_bar = None
    for idx, (nm, b, _en, _pts) in enumerate(secs):
        if nm == "Verse" and verse_span is None:
            verse_span = (bar, bar + b)
            if idx + 1 < len(secs) and secs[idx + 1][0] == "Hook":
                hook2_bar = bar + b
        bar += b
    assert verse_span is not None and hook2_bar is not None

    v_s0, v_s1 = verse_span[0] * 16, verse_span[1] * 16
    drop_start = v_s1 - 2   # default 0.5 beat = 2 steps

    # Verse kicks and Verse 808 onsets align (every Verse 808 starts on a Verse kick step)
    verse_kicks = {round(st, 2) for st, v, _ in ev["drums"] if v == "kick" and v_s0 <= st < drop_start}
    verse_bass = {round(nt[0], 2) for nt in ev["bass"] if v_s0 <= nt[0] < drop_start}
    assert verse_bass and verse_bass.issubset(verse_kicks)

    # Pre-Hook drop window has zero kicks, snares, or 808 onsets
    assert not any(drop_start <= st < v_s1 and v in ("kick", "snare", "clap") for st, v, _ in ev["drums"])
    assert not any(drop_start <= nt[0] < v_s1 for nt in ev["bass"])

    # Hook arrival has downbeat crash cymbal
    assert any(abs(st - hook2_bar * 16) < 1e-6 and v == "crash" for st, v, _ in ev["drums"])


def test_808_monophonic_choke():
    sps = 0.125  # 120 BPM
    single = S.render_notes("synth:808", [(2, 6, 36, 115, None)], sps, 1.5, SR)
    overlapped = S.render_notes("synth:808", [(0, 8, 36, 115, None), (2, 6, 36, 115, None)], sps, 1.5, SR)
    # Past the 3ms choke fade after step 2 (0.25s + 10ms = 0.26s), overlapped matches single (no +6 dB doubling!)
    chk_start = int(0.27 * SR)
    chk_end = int(0.65 * SR)
    diff = float(np.abs(overlapped[chk_start:chk_end, 0] - single[chk_start:chk_end, 0]).max())
    assert diff < 0.02


def test_duck_click_free():
    env = M._duck([0.25, 0.75], SR, SR, depth=0.6, release=0.07, attack_ms=3.5)[:, 0]
    max_step_jump = float(np.abs(np.diff(env)).max())
    assert max_step_jump < 0.05


def test_synths_bandlimited_stereo_and_fast_pluck():
    # SURGE_DEFAULTS covers every parameter touched across all SURGE_RECIPES
    recipe_keys = {k for _lbl, d in S.SURGE_RECIPES.values() for k in d}
    assert recipe_keys.issubset(set(S.SURGE_DEFAULTS))

    # Built-in unison synths render genuine stereo (L != R) while synth_note stays 1D
    for nm in ("rage", "pad", "choir", "epiano", "bell", "arp"):
        st = S.synth_note_stereo(nm, 60, 0.35, 100, SR)
        assert st.ndim == 2 and st.shape[1] == 2 and np.isfinite(st).all()
        assert float(np.abs(st[:, 0] - st[:, 1]).mean()) > 1e-4
        m1 = S.synth_note(nm, 60, 0.35, 100, SR)
        assert m1.ndim == 1 and len(m1) == len(st)

    # Fractional Karplus-Strong pluck stays accurately in tune at C5 (MIDI 72) and C6 (MIDI 84)
    for midi in (72, 84):
        y = S.synth_note("pluck", midi, 0.5, 100, 44100)
        seg = y[int(0.02 * 44100):int(0.28 * 44100)].astype(np.float64)
        n_fft = 65536
        spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), n=n_fft))
        freqs = np.fft.rfftfreq(n_fft, 1.0 / 44100)
        target_f = 440.0 * 2 ** ((midi - 69) / 12.0)
        band = (freqs >= target_f * 0.85) & (freqs <= target_f * 1.15)
        meas_f = float(freqs[band][int(np.argmax(spec[band]))])
        cents_err = abs(1200.0 * np.log2(meas_f / target_f))
        assert cents_err < 18.0, f"MIDI {midi}: expected {target_f:.1f} Hz, got {meas_f:.1f} Hz ({cents_err:.1f} cents)"


def test_reference_808_pitch_and_clap_separation():
    # Build synthetic beat with an A1 (55 Hz, MIDI 33) 808 on kicks + a loud F1 (43.65 Hz) drone elsewhere
    sr = 22050
    bpm = 140.0
    sps = 60.0 / bpm / 4.0
    n = int(8 * 16 * sps * sr) + sr
    x = np.zeros(n, np.float32)
    a1_808 = D.synth_808(33, 0.65, sr, drive=0.2)
    sn = D.synth_hit("snare", sr)
    ht = D.synth_hit("hat", sr)
    for b in range(8):
        i_k = int((b * 16) * sps * sr)
        x[i_k:i_k + len(a1_808)] += a1_808[:n - i_k] * 0.85
        i_s = int((b * 16 + 8) * sps * sr)
        x[i_s:i_s + len(sn)] += sn[:n - i_s] * 0.8
        for hs in range(0, 16, 2):
            i_h = int((b * 16 + hs) * sps * sr)
            x[i_h:i_h + len(ht)] += ht[:n - i_h] * 0.25
        # Add off-kick F1 rumble between beats 3.5-4 so whole-song spectrum would have been misled
        i_f = int((b * 16 + 12) * sps * sr)
        ln_f = int(0.22 * sr)
        t_f = np.arange(ln_f) / sr
        x[i_f:i_f + ln_f] += (np.sin(2 * np.pi * 43.65 * t_f) * 0.7).astype(np.float32)

    _feats, samples = R.analyse(np.stack([x, x], 1), sr)
    assert "clap" not in samples        # never aliases snare onto clap
    if "808" in samples:
        assert abs(samples["808_midi"] - 33) <= 1


def test_brain_reference_mood_merge_and_dislike(tmp_path):
    b = B.BeatBrain(str(tmp_path / "brain.json"))
    # Dislike on an unseen style initializes grids cleanly instead of no-oping
    pl = E.make_plan("rage", seed=2, sounds=SYNTH)
    b.rate(pl, False)
    assert b.grids("rage")

    # Reference learning stays visible when querying mood progressions even after rating a beat
    fake_ref = dict(
        style="trap", scale="minor", swing=0.0, bpm=140.0,
        grids=D.STYLES["trap"]["grids"], progression=[0, 6, 5, 4],
    )
    b.learn_reference(fake_ref, "RefTrap")
    trap_pl = E.make_plan("dark trap", seed=4, sounds=SYNTH)
    b.rate(trap_pl, True)
    progs = b.progressions("dark")
    assert "0-6-5-4" in progs and progs["0-6-5-4"] > 0


def test_core_qt_free():
    core_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sib_studio", "core")
    forbidden = ("PySide6", "PyQt5", "PyQt6", "shiboken6")
    for root, _dirs, files in os.walk(core_dir):
        for fn in files:
            if not fn.endswith(".py"):
                continue
            full = os.path.join(root, fn)
            tree = ast.parse(open(full, encoding="utf-8").read(), filename=full)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not alias.name.startswith(forbidden), f"{full} imports {alias.name}"
                elif isinstance(node, ast.ImportFrom) and node.module:
                    assert not node.module.startswith(forbidden), f"{full} imports from {node.module}"
