"""Offline drum measurements and the performed, selected kit."""
import json
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import (director_depth, director_kit, director_memory, director_print,
                                     director_score, engine, reference_dynamics as dynamics,
                                     study_book, workstation)


def _exercise():
    sr = dynamics.RATE
    # A little synthetic exercise. Make kick, hand and cymbal attacks
    # distinct without needing any user audio or a bundled bank.
    grid = dict(kick=[1.] + [0.]*15, hat=[0., 0., .6]+[0.]*13)
    clock = dict(grids=grid, n_bars=8, bpm=120, offset=0., half=True)
    x = np.zeros(sr*16, np.float32)
    rng = np.random.default_rng(41)
    t = np.arange(sr//9)/sr
    for b in range(8):
        for pos, freq, decay in ((0., 81, 24), (.25, 6700, 78), (1., 1570, 42)):
            start = int((2*b+pos)*sr)
            strike = (np.sin(freq*2*np.pi*t)+rng.normal(size=len(t))*.14)*np.exp(-t*decay)
            x[start:start+len(t)] += strike
    return x, clock


def _example():
    return dict(style="trap", bpm=122, kit_profile=dict(kick=[-16, -3], hand=[1, -5, -10], hat=[6.1]),
                shape=dict(version=1, bars=[[4, 6, 4, 6, 0] for _ in range(32)],
                           sections=[[0, 8, 2, 0], [8, 16, 1, 0], [24, 8, 2, 0]]))


def test_attack_ratios_survive_a_level_change():
    x, clock = _exercise()
    before = x.copy()
    a = dynamics.measure(x, clock)
    b = dynamics.measure(x*.28, clock)
    assert np.array_equal(x, before)
    assert set(a) == {"kick", "hand", "hat"} == set(b)
    for key in a:
        np.testing.assert_allclose(a[key], b[key], atol=.1)
        assert all(-36 <= v <= 30 for v in a[key])
    assert a["kick"][1] < -6 and a["hand"][2] < -10
    assert a["hat"][0] > 5.
    for mono in (x[:2000], np.zeros_like(x), x[:, None]):
        assert dynamics.measure(mono, clock) is None


def test_import_allows_only_numbers_and_guided_kit_follows_plan():
    row = _example()
    d = deepcopy(row)
    d["kit_profile"].update(path="private", samples=[1.]*100)
    doc = study_book.import_text(json.dumps(dict(format=director_memory.FORMAT, guides=[d])))
    assert doc == [row]
    p = workstation.compose(False, director="auto", idea="full dark trap beat", style="trap",
                            reference=row, length="auto_song", seed=7001)[0]
    q = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(p))))
    assert p["director"]["kit_profile"] == q["director"]["kit_profile"] == row["kit_profile"]
    assert director_depth.kit(p) == director_depth.kit(q)
    assert q["director"]["kit_profile"] is not row["kit_profile"]
    q["director"]["kit_profile"]["hat"][0] = 15
    assert "drums" in engine.performance_changes(p, q)
    assert engine.arrange(p) == engine.arrange(q)


@pytest.mark.parametrize("bad", [None, [], {}, {"kick": [-5]}, {"hand": True},
    {"hat": [-37]}, {"snare": [0]}, {"hat": [False]}, {"hat": [np.inf]}, {"hat": [np.nan]},
    {"kick": [-12., 5.], "file": "sample.wav"}])
def test_malformed_profile_rejected(bad):
    with pytest.raises(ValueError):
        director_score.check(dict(version=1, mode="lift", kit_profile=bad))


def _context(text=""):
    return dict(seed=15, director=dict(version=1, pocket=2, mode="pulse", band=True,
                kit_profile=_example()["kit_profile"]), idea=text, style="trap",
                density="balanced", design=dict(session_mix=1))


def test_a_brief_beats_a_study_and_an_edited_drum_has_priority():
    p = _context("short kick, warm snare, airy hi-hats")
    a = director_print.settings(p)
    assert a[1] == -11 and a[2] == 3 and a[3] == -12 and a[5] == 17
    assert director_depth.kit(p)[5] == a
    assert director_depth.kit(dict(p, edited_parts=["drums"])) == director_depth._tone(p)
    assert director_depth.kit(dict(p, sounds=dict(drums="kit:ref"))) is None
    assert director_depth.kit(dict(p, humanize=0)) == director_depth._tone(p)


@pytest.mark.parametrize("kind", ["hat", "rim", "kick", "snare", "clap"])
def test_voice_actual_mic_without_losing_level_or_mutating_it(kind):
    rate = 24000
    rng = np.random.default_rng(233)
    t = np.arange(3200)/rate
    raw = (.24*rng.normal(size=len(t))*np.exp(-15*t)).astype(np.float32)
    mic = (.48*rng.normal(size=len(t))*np.exp(-22*t)).astype(np.float32)
    design = director_depth.kit(_context())
    before = raw.copy(), mic.copy()
    cache = {}
    base = director_kit.strike(raw, kind, rate, 0, cache, design[:5])
    shot = director_kit.strike(raw, kind, rate, 0, cache, design, sample=mic)
    assert shot is director_kit.strike(raw, kind, rate, 0, cache, design, sample=mic)
    assert np.array_equal(shot, director_kit.strike(raw, kind, rate, 0, {}, design, sample=mic))
    assert not np.array_equal(shot, director_kit.strike(raw, kind, rate, 0, {}, design))
    assert np.array_equal(raw, before[0]) and np.array_equal(mic, before[1])
    assert np.isfinite(shot).all() and shot.shape == raw.shape and shot.dtype == np.float32
    assert abs(shot[-1]) < 1.e-7
    level = np.linalg.norm(shot[:960])/np.linalg.norm(base[:960])
    assert .72 <= level <= 1.28
    bypass = director_depth.kit(dict(_context(), design=dict(hand_mic="rim", hat_pitch=1)))
    if kind != "kick":
        assert director_kit.strike(raw, kind, rate, 0, {}, bypass, sample=mic) is raw
