import numpy as np
import pytest
from scipy import signal

from sib_studio.core import adaptive_noise, realtime
from sib_studio.core.effects import new_instance, process_chain
from sib_studio.core.fx_audition import render_preview
from sib_studio.core.project import Project


def noisy_vocal(sr):
    t = np.arange(4 * sr) / sr
    envelope = np.zeros_like(t)
    for start in (.2, 1.1, 2.52, 3.05):
        u = t - start
        envelope += np.clip(u / .02, 0, 1) * np.clip((.26 - u) / .04, 0, 1)
    vocal = .19 * envelope * sum(np.sin(2 * np.pi * h * 173 * t) / h for h in range(1, 8))
    rng = np.random.default_rng(77)
    quiet = .008 * rng.standard_normal(2 * sr)
    louder = .04 * signal.sosfilt(signal.butter(2, [900, 3700], "bandpass", fs=sr, output="sos"),
                                  rng.standard_normal(2 * sr))
    return vocal.astype(np.float32), (vocal + np.r_[quiet, louder]).astype(np.float32)


def test_tracks_a_changed_noise_floor_and_protects_voiced_harmonics():
    sr = 24000
    voice, noisy = noisy_vocal(sr)
    cleaned = adaptive_noise.suppress(noisy, sr)[:, 0]
    sections = [(.62, .92), (3.6, 3.95)]
    for first, last in sections:
        region = slice(round(first * sr), round(last * sr))
        assert np.linalg.norm(cleaned[region]) < .72 * np.linalg.norm(noisy[region])
    voiced = np.abs(voice) > .08
    assert np.linalg.norm(cleaned[voiced]) > .95 * np.linalg.norm(noisy[voiced])
    early = slice(round(2.25 * sr), round(2.49 * sr))
    quick = adaptive_noise.suppress(noisy, sr, tracking_s=.4)[:, 0]
    slow = adaptive_noise.suppress(noisy, sr, tracking_s=2)[:, 0]
    assert np.linalg.norm(quick[early]) < np.linalg.norm(slow[early])


def test_bypass_silence_and_stereo_linkage():
    sr = 16000
    _, x = noisy_vocal(sr)
    stereo = np.stack([x, -.6 * x], axis=1)
    np.testing.assert_array_equal(adaptive_noise.suppress(stereo, sr, 0), stereo)
    np.testing.assert_array_equal(adaptive_noise.suppress(np.zeros((128, 2), np.float32), sr), 0)
    y = adaptive_noise.suppress(stereo, sr)
    assert y.shape == stereo.shape and np.isfinite(y).all()
    np.testing.assert_allclose(y[:, 1], -.6 * y[:, 0], atol=2e-7)


def test_adaptive_insert_reopens_and_runs_as_prepared_with_removed_audition(tmp_path):
    p = Project("Adaptive Noise", sr=24000, folder=str(tmp_path))
    track = p.add_track("Lead")
    effect = new_instance("adaptive_noise", reduction_db=16, tracking_s=.8)
    track.fx = [effect, new_instance("gain")]
    _, x = noisy_vocal(p.sr)
    p.add_clip_from_array(track, x, 1300)
    assert realtime.split_chain(track.fx) == 1
    assert not realtime.can_print_input([effect])
    before, processed, removed = render_preview(p, "track", track, track.fx, 0, (1300, 1300 + len(x))).buffers
    assert not np.array_equal(before, processed)
    assert np.max(np.abs(removed)) > .001
    reopened = Project.open(p.save())
    assert reopened.track(track.id).fx[0]["params"] == effect["params"]
    np.testing.assert_array_equal(reopened.track_audio(reopened.track(track.id))[1], p.track_audio(track)[1])
    polls = iter((False, False, True))
    with pytest.raises(InterruptedError):
        process_chain(x, p.sr, [effect], cancel=lambda: next(polls))
