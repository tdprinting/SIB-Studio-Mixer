"""Guard true peaks without shrinking the remainder of a generated beat."""
import numpy as np
import pytest
from scipy import signal

from sib_studio.core import analysis
from sib_studio.core.beatgen import engine, mixing, production_mix


@pytest.mark.parametrize("sr", [24000, 44100])
def test_instrument_accents_are_local_smooth_and_stereo_linked(sr):
    block = sr//5
    y = np.full((25*block+11, 2), (.25, -.15), np.float32)
    power = np.full(25, 1.e-3, np.float32)
    original = y.copy()
    production_mix._ease_accents(y, block, power, -30., 1.7)
    assert np.array_equal(y, original)
    power[[8, 10]] *= 10.
    production_mix._ease_accents(y, block, power, -30., 1.7)
    reduction = -20*np.log10(y[:, 0] / original[:, 0])
    assert 1.8 < max(reduction) < 1.86
    assert np.all(reduction[:block*6] == 0) and np.all(reduction[block*14:] == 0)
    assert min(reduction[block*8:block*11]) > .5
    assert max(np.abs(np.diff(reduction))) < .002
    np.testing.assert_allclose(y[:, 0]/.25, y[:, 1]/-.15, atol=2.e-7)


def test_player_ride_keeps_imports_and_edits_and_invalidates_only_the_ridden_stems():
    p = engine.make_plan("moody trap beat with electric guitar", seed=764, length="auto_song",
                         style="trap", flow="late", sounds={"melody": "live:bridgegtr", "chords": "live:grand"})
    assert p["design"]["player_dynamics"] == 1
    assert production_mix.player_margin(p, "melody") == 1.7
    old = dict(p, design=dict(p["design"], player_dynamics=0))
    for q in (old, dict(p, edited_parts=["melody"]), dict(p, vocal_fit={"version": 1}),
              dict(p, sketch={"notes": []}), dict(p, guitar=dict(p["guitar"], solo="on")),
              dict(p, density="original"), production_mix.change(p, False)):
        assert production_mix.player_margin(q, "melody") is None
    assert production_mix.player_margin(p, "drums") is None
    assert production_mix.player_margin(dict(p, sounds={"bass": "synth:808"}), "bass") is None
    score, _ = engine.arrange(p)
    cached = {k: object() for k in engine.PARTS}
    reuse = engine.reusable_units(old, p, score, score, [], cached)
    assert "melody" not in reuse and "chords" not in reuse and "drums" in reuse


@pytest.mark.parametrize("sr", [16000, 22050, 24000, 32000, 44100, 48000])
def test_print_protects_a_short_over_across_boundaries_preserving_distant_music(sr):
    t = np.arange(6*sr+57)
    x = np.column_stack((.1*np.sin(2*np.pi*160*t/sr), .15*np.cos(2*np.pi*53*t/sr)))
    hop = round(.004*sr)
    for at in [0, hop*1024-23, sr*5-11, len(t)-41]:
        clip = slice(at, at+45)
        x[clip, 0] = 1.16*np.sin(np.pi*t[clip]/2+np.pi/4)
    x = x.astype(np.float32)
    before = x.copy()
    assert np.max(np.abs(x)) < .83
    whole = signal.resample_poly(x, 4, 1, axis=0)
    peak = float(np.abs(whole).max())
    assert peak > 1.1
    assert analysis.true_peak_windows(x, sr, hop).max() == pytest.approx(peak, abs=1.e-6)
    mixing._true_peak_finish(x, sr)
    assert analysis.true_peak_db(x, sr) <= -1.3999
    np.testing.assert_array_equal(x[sr:2*sr], before[sr:2*sr])
    np.testing.assert_allclose(x[:, 0]*before[:, 1], x[:, 1]*before[:, 0], atol=2e-8)
    assert np.isfinite(x).all()


def test_no_gain_change_for_quiet_print_and_silence():
    for n in [0, 1, 29, 80023]:
        x = np.zeros((n, 2), dtype="f")
        x[12:20] = .05
        earlier = x.copy()
        mixing._true_peak_finish(x, 22050)
        np.testing.assert_array_equal(x, earlier)


@pytest.mark.parametrize("sr,hop", [(16000, 7), (22050, 88), (24000, 96), (44100, 176), (48000, 192)])
def test_sparse_gain_recheck_equals_complete_polyphase_filter(sr, hop, monkeypatch):
    rng = np.random.default_rng(182)
    x = rng.normal(0, .18, (6*sr+17, 2)).astype("f")
    readings = analysis.true_peak_windows(x, sr, hop)
    knots = np.ones(len(readings)+1)
    knots[[0, 1, 8, len(knots)//3, sr*5//hop, -1]] = [.2, .5, .8, .1, .3, .55]
    x *= np.interp(np.arange(len(x)), np.arange(len(knots))*hop, knots)[:, None]
    complete = analysis.true_peak_windows(x, sr, hop)
    measured = []
    original = analysis.true_peak_windows

    def timed(samples, *args):
        measured.append(len(samples))
        return original(samples, *args)

    monkeypatch.setattr(analysis, "true_peak_windows", timed)
    analysis.refresh_true_peaks(x, sr, hop, readings, knots)
    np.testing.assert_array_equal(readings, complete)
    assert sum(measured) < len(x)*.1


def test_new_generation_uses_guard_but_saved_design_keeps_original_master(monkeypatch):
    p = engine.make_plan(style="trap", seed=1147, bpm=144, length="loop", beat_vocals=False)
    assert p["design"]["print_dynamics"] == 1
    old = engine.serializable_plan(p)
    old["design"] = dict(old["design"])
    old["design"].pop("print_dynamics")
    old = engine.deserialize_plan(old)
    calls = []
    original = mixing._true_peak_finish

    def record(audio, sr):
        calls.append(sr)
        original(audio, sr)

    monkeypatch.setattr(mixing, "_true_peak_finish", record)
    for plan in (old, p):
        sr = 16000
        secs = engine.sections(plan)
        x = np.random.default_rng(10).normal(0, .1, (sr*10, 2)).astype("f")
        result = mixing.master(x, sr, plan, secs, 15./plan["bpm"])
        assert analysis.true_peak_db(result, sr) <= -1.399
    assert calls == [16000]
