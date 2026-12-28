"""Throws retain their absolute timing in the full mix, preview, and saved sessions."""
import numpy as np
import pytest

from sib_studio.core.project import Project
from sib_studio.core.vocal_throws import new_throw, settings


def _word(project, track, start):
    time = np.arange(project.sr // 8) / project.sr
    voice = (0.15 * np.sin(2 * np.pi * 630 * time)).astype(np.float32)
    return project.add_clip_from_array(track, voice, start, "Last word")


def test_reverse_swell_reaches_before_first_clip_and_preview_matches(tmp_path):
    sr = 8000
    p = Project("Swell", sr=sr, folder=str(tmp_path))
    track = p.add_track("Lead", style="Raw (no effects)")
    clip = _word(p, track, sr * 3)
    track.throws = [dict(start=clip.start, end=clip.end, kind="reverse", decay_s=1.6)]
    off, audio = p.render_track(track)
    assert off < clip.start - sr // 4
    assert np.max(np.abs(audio[:clip.start - off])) > 1e-4
    _, dry = p.render_track_dry(track)
    np.testing.assert_array_equal(audio[clip.start - off:], dry)
    win_at, win = p.render_track_window(track, clip.start - sr // 4, clip.start)
    np.testing.assert_array_equal(win, audio[win_at - off:clip.start - off])


def test_late_repeat_survives_mixdown_and_respects_stereo_and_level(tmp_path):
    sr = 8000
    p = Project("Echo", sr=sr, folder=str(tmp_path))
    p.bpm = 60
    track = p.add_track("Hook", style="Raw (no effects)")
    clip = _word(p, track, 0)
    throw = new_throw(clip.start, clip.end)
    throw.update(division="1/2", feedback=0.8, repeats=3)
    track.throws = [throw]
    off, full = p.render_track(track)
    assert off == 0 and p.mix_end() > sr * 6
    assert len(p.mixdown(master=False)) > sr * 6
    for i in range(3):
        start = (i + 1) * 2 * sr
        echo = full[start:start + 600]
        assert np.max(np.abs(echo[:, i % 2])) > 0.01
        assert not echo[:, 1 - i % 2].any()
    at, view = p.render_track_window(track, 6 * sr, 6 * sr + 600)
    np.testing.assert_array_equal(view, full[at:at + 600])
    throw["ping_pong"] = False
    throw["amount_db"] -= 6
    reopened = Project.open(p.save())
    assert reopened.tracks[0].throws == [throw]
    _, centered = reopened.render_track(reopened.tracks[0])
    np.testing.assert_array_equal(centered[:, 0], centered[:, 1])
    assert np.max(np.abs(centered[2 * sr:3 * sr, 0])) == pytest.approx(
        np.max(np.abs(full[2 * sr:3 * sr, 0])) * 10 ** (-6 / 20), rel=1e-5)


def test_legacy_throw_defaults_are_unchanged_and_longer_decay_extends_tail(tmp_path):
    assert settings({"kind": "delay"})["amount_db"] == 0
    assert settings({"kind": "delay"})["feedback"] == 0.45
    assert settings({"kind": "reverse"})["decay_s"] == 2.2
    sr = 8000
    p = Project("Verb", sr=sr, folder=str(tmp_path))
    track = p.add_track("Lead", style="Raw (no effects)")
    clip = _word(p, track, sr)
    event = dict(start=clip.start, end=clip.end, kind="reverb", decay_s=0.5)
    track.throws = [event]
    _, short = p.render_track(track)
    event["decay_s"] = 5.0
    _, long = p.render_track(track)
    assert len(long) > len(short) + sr
