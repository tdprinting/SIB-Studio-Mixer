"""Regressions found during the effects comparison."""
import numpy as np
import pytest
from scipy import signal

from sib_studio.core import analysis, dsp, effects
from sib_studio.core.project import Project


def test_true_peak_meter_matches_whole_file_at_analysis_block_boundaries():
    sr = 1000
    rng = np.random.default_rng(4)
    x = rng.uniform(-0.3, 0.3, (sr * 12, 2)).astype(np.float32)
    x[2 * sr * 5 - 10:2 * sr * 5 + 10, 0] *= 3
    reference = dsp.lin_to_db(np.max(np.abs(signal.resample_poly(x, 4, 1, axis=0))))
    assert analysis.true_peak_db(x, sr) == pytest.approx(reference, abs=1e-6)
    long_file = np.zeros((601 * 64, 1), np.float32)
    long_file[-8] = 0.75
    assert analysis.true_peak_db(long_file, 64) == pytest.approx(dsp.lin_to_db(0.75), abs=0.01)


def test_mastering_enforces_true_peak_ceiling_on_intersample_overs():
    sr = 44100
    t = np.arange(sr * 2)
    x = 0.008 * np.sin(t * (2 * np.pi * 173 / sr))
    high = slice(16540, 16540 + 240)
    x[high] = 0.9 * np.sin(np.pi * t[high] / 2 + np.pi / 4)
    stereo = np.column_stack((x, x)).astype(np.float32)
    master = effects.new_instance("mastering", glue_on=False, low_db=0, high_db=0, ceiling_db=-1, target_lufs=-6)
    result = effects.process_chain(stereo, sr, [master])
    assert analysis.true_peak_db(result, sr) == pytest.approx(-1.0, abs=0.005)


def test_two_sidechained_vocals_do_not_create_a_render_cycle(tmp_path):
    sr = 8000
    p = Project("Sidechain", sr, folder=str(tmp_path))
    a, b = [p.add_track(name) for name in ("Lead", "Double")]
    tone = (0.25 * np.sin(2 * np.pi * 200 * np.arange(sr) / sr)).astype(np.float32)
    p.add_clip_from_array(a, tone, 0, "Lead")
    p.add_clip_from_array(b, tone, sr // 2, "Double")
    a.fx = [effects.new_instance("sidechain_duck")]
    b.fx = [effects.new_instance("beat_carve")]
    _, ducked = p.render_track(a)
    assert np.max(np.abs(ducked[:sr // 4])) == pytest.approx(0.25, abs=0.01)
    assert np.max(np.abs(ducked[3 * sr // 4:sr])) < 0.2
    assert np.isfinite(p.render_track(b)[1]).all()
