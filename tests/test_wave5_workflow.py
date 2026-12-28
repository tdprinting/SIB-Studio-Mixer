"""Wave 5 tests: beat arrangement/chop tools, modern ducked vocal presets,
teleprompter inline ad-lib cues, and Beat Maker producer presets / octave shift."""
from __future__ import annotations

import numpy as np

from sib_studio.core import beat_arrange, presets
from sib_studio.core.beatgen import engine as E
from sib_studio.core.project import Clip, Marker, Project
from sib_studio.gui.teleprompter import split_adlib_cues


SR = 22050


def _beat_project(tmp_path, seconds: float = 8.0, bpm: float = 120.0):
    p = Project("Wave5Test", folder=str(tmp_path), sr=SR)
    p.bpm = bpm
    bt = p.add_track("Beat", "beat", "Beat")
    n = int(seconds * SR)
    t = np.arange(n, dtype=np.float32) / SR
    sig = (0.45 * np.sin(2 * np.pi * 110.0 * t) + 0.25 * np.sin(2 * np.pi * 1800.0 * t)).astype(np.float32)
    stereo = np.stack([sig, sig], axis=1)
    fid = p.pool.add_array(stereo, "beat_loop")
    bt.clips.append(Clip(fid, 0, n, 0, name="Beat"))
    return p, bt


def test_beat_tape_stop_stutter_and_underwater(tmp_path):
    p, bt = _beat_project(tmp_path, seconds=6.0, bpm=120.0)

    # Tape stop slows down (lower zero-crossing pitch in 2nd half) and fades cleanly
    orig_seg = beat_arrange._extract_range(p, bt, int(1.0 * SR), int(1.5 * SR))
    ts_direct = beat_arrange.tape_stop_audio(orig_seg, SR)
    assert np.isfinite(ts_direct).all() and float(np.abs(ts_direct[-10:]).max()) < 0.05
    n_ts = beat_arrange.tape_stop(p, [bt], int(1.0 * SR), int(1.5 * SR))
    assert n_ts == 1
    seg_ts = beat_arrange._extract_range(p, bt, int(1.0 * SR), int(1.5 * SR))
    assert np.isfinite(seg_ts).all()
    zc_first = int(np.sum(np.diff(np.signbit(seg_ts[:len(seg_ts) // 3, 0]))))
    zc_last = int(np.sum(np.diff(np.signbit(seg_ts[2 * len(seg_ts) // 3:-int(0.01 * SR), 0]))))
    assert zc_last < zc_first * 0.6

    # Beat stutter inserts a rhythmic repeated clip
    n_st = beat_arrange.beat_stutter(p, [bt], int(2.0 * SR), beat_frac=0.5, repeats=4, ramp=True)
    assert n_st == 1
    assert any("stutter" in c.name for c in bt.clips)

    # Underwater filter sweep reduces high-frequency energy
    orig = beat_arrange._extract_range(p, bt, int(3.0 * SR), int(4.0 * SR))
    n_uw = beat_arrange.underwater_sweep(p, [bt], int(3.0 * SR), int(4.0 * SR), direction="hold", f_low=450.0)
    assert n_uw == 1
    swept = beat_arrange._extract_range(p, bt, int(3.0 * SR), int(4.0 * SR))
    assert float(np.sqrt(np.mean(swept ** 2))) < float(np.sqrt(np.mean(orig ** 2)))


def test_extend_beat_section_and_auto_hook_drops(tmp_path):
    p, bt = _beat_project(tmp_path, seconds=6.0, bpm=120.0)
    orig_end = max(c.end for c in bt.clips)
    span = int(1.0 * SR)
    n_ext = beat_arrange.extend_beat_section(p, [bt], int(1.0 * SR), int(2.0 * SR), extra_copies=2)
    assert n_ext == 1
    assert max(c.end for c in bt.clips) == orig_end + 2 * span

    # Auto hook drops cut 1 beat before Hook markers
    p.markers.append(Marker(int(4.0 * SR), "Hook 1"))
    drops = beat_arrange.auto_hook_drops(p, [bt], drop_beats=1.0)
    assert len(drops) == 1
    a, b = drops[0]
    gap = beat_arrange._extract_range(p, bt, a + int(0.02 * SR), b - int(0.02 * SR))
    assert float(np.abs(gap).max()) < 1e-4


def test_new_modern_ducked_vocal_presets():
    expected = [
        "Modern Melodic Trap (Ducked Space)",
        "Atmospheric Auto-Tune (Ducked)",
        "Detroit / Fast Flow Punch",
        "West Coast / Crisp Clear",
        "R&B Harmony / Lush Stack",
        "Radio / Phone Ad-lib Throw",
    ]
    for name in expected:
        chain = presets.style_chain(name)
        assert chain and any(fx["id"] in ("reverb", "delay") for fx in chain)
        for fx in chain:
            if fx["id"] in ("reverb", "delay"):
                assert float(fx["params"].get("duck", 0.0)) >= 45.0


def test_teleprompter_adlib_cue_split():
    main, cues = split_adlib_cues("Came from the bottom (yeah!) now we up (skrrt!)")
    assert main == "Came from the bottom now we up"
    assert cues == ["yeah!", "skrrt!"]
    main2, cues2 = split_adlib_cues("Straight bars no adlib")
    assert main2 == "Straight bars no adlib" and cues2 == []


def test_beat_maker_presets_and_octave_shift():
    assert len(E.BEAT_PRESETS) >= 8
    bp = E.BEAT_PRESETS[0]
    synth = dict(drums="kit:sib", bass="synth:808", chords="synth:pad", melody="synth:bell", counter="synth:arp")
    plan = E.make_plan(idea=bp["idea"], style=bp["style"], mood=bp["mood"], bpm=bp["bpm"],
                       progression=bp["progression"], chord_rhythm=bp["chord_rhythm"], seed=7, sounds=synth)
    up = E.shift_part_octave(plan, "melody", 1)
    dn = E.shift_part_octave(plan, "melody", -1)
    assert up["melody"][0][2] == min(108, plan["melody"][0][2] + 12)
    assert dn["melody"][0][2] == max(24, plan["melody"][0][2] - 12)
