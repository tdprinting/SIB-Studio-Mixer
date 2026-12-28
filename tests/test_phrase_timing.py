import numpy as np
import pytest

from sib_studio.core.project import Project
from sib_studio.core.vocal_edit import plan_phrase_timing, quantize_phrases


SR = 8000


def _track(tmp_path):
    project = Project("Phrase timing", sr=SR, folder=str(tmp_path))
    project.bpm = 120
    return project, project.add_track("Lead")


def _voice(attack=160):
    audio = np.zeros(SR // 3, np.float32)
    audio[attack:attack + SR // 6] = 0.3
    return audio


def test_phrase_plan_uses_beat_offset_triplets_scope_and_timing_pocket(tmp_path):
    project, track = _track(tmp_path)
    project.beat_offset_s = 0.050
    first = project.add_clip_from_array(track, _voice(), SR, "Verse")
    second = project.add_clip_from_array(track, _voice(), 3 * SR, "Hook")

    plan = plan_phrase_timing(project, track, division=3, strength=0.5, pocket_ms=-15,
                              span=(3 * SR - 100, 4 * SR), clip_ids={second.id})
    [move] = plan.moves
    assert move.cue == 3 * SR + 160
    assert move.shift == 60
    assert plan.clips[0] == first
    assert plan.clips[1].start == second.start + 60
    assert plan.clips[1].file_id == second.file_id and plan.clips[1].src_in == second.src_in
    assert track.clips[1] is second and second.start == 3 * SR

    limited = plan_phrase_timing(project, track, division=3, strength=1, max_ms=10, clip_ids={second.id})
    assert not limited.moves and limited.over_limit == 1 and limited.clips == track.clips
    exact = plan_phrase_timing(project, track, span=(second.start, second.end), strength=1)
    assert not exact.moves and exact.protected == 1
    assert plan_phrase_timing(project, track, span=(second.start + 1, second.end)).scoped_clips == 0


def test_phrase_plan_keeps_voice_and_only_trims_enough_quiet_to_make_room(tmp_path):
    project, track = _track(tmp_path)
    voice = np.zeros(SR * 2, np.float32)
    voice[3360:4640] = 0.3
    voice[5000:5040] = 0.11  # short breath in the first pause
    voice[8400:9680] = 0.4
    clip = project.add_clip_from_array(track, np.r_[np.zeros(20, np.float32), voice], SR, "Full take", take=3)
    clip.src_in, clip.length, clip.fade_in, clip.fade_out, clip.is_comp = 20, len(voice), 32, 64, True

    plan = plan_phrase_timing(project, track, division=1, strength=1)
    assert [move.shift for move in plan.moves] == [640, -400]
    first, second = plan.clips
    trim = second.src_in - (first.src_in + first.length)
    assert trim == 1040
    gap = voice[first.length:second.src_in - clip.src_in]
    assert np.max(np.abs(gap)) <= 0.004
    assert first.end == second.start
    assert first.fade_in == 32 and second.fade_out == 64
    assert first.src_in == 20 and second.src_in + second.length == 20 + len(voice)
    assert all(piece.file_id == clip.file_id and piece.take == 3 and piece.is_comp for piece in plan.clips)
    assert first.id == clip.id != second.id
    assert track.clips == [clip]

    moves_ms = quantize_phrases(project, track, division=1, strength=1)
    assert moves_ms == pytest.approx([80, -50])


def test_phrase_plan_preserves_silent_clips_overlapping_takes_and_zero_moves(tmp_path):
    project, track = _track(tmp_path)
    edge = project.add_clip_from_array(track, _voice(520), 0, "Start of session")
    base = project.add_clip_from_array(track, _voice(), SR, "First take")
    top = project.add_clip_from_array(track, _voice(), SR + 10, "Alternate take")
    silent = project.add_clip_from_array(track, np.zeros(SR, np.float32), 2 * SR, "Silent")
    on_grid = project.add_clip_from_array(track, _voice(0), 3 * SR, "Already tight")

    plan = plan_phrase_timing(project, track, division=1, strength=1)
    assert not plan.moves and plan.protected == 3
    assert plan.clips == [edge, base, top, silent, on_grid]
    assert quantize_phrases(project, track, division=1, strength=1) == []
    assert track.clips == plan.clips

    top.muted = True
    [move] = plan_phrase_timing(project, track, division=1, strength=1, clip_ids={base.id}).moves
    assert move.shift == -160
