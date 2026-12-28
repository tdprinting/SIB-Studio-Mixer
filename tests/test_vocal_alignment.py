"""Vocal alignment is a reviewable edit bounded by scope and take overlaps."""
import numpy as np
import pytest

from sib_studio.core.project import Project
from sib_studio.core.vocal_edit import detect_phrases, plan_alignment


def _burst_pattern(sr):
    time = np.arange(sr) / sr
    envelope = sum(amp * np.exp(-((time - pos) / width) ** 2) for pos, amp, width in (
        (0.12, 0.8, 0.018), (0.22, 0.45, 0.042), (0.39, 0.7, 0.028), (0.58, 1.0, 0.037),
    ))
    return (0.35 * envelope * np.sin(2 * np.pi * 255 * time)).astype(np.float32)


def test_alignment_plan_scopes_and_applies_only_a_fraction_of_the_move(tmp_path):
    sr = 16000
    project = Project("Stack", sr=sr, folder=str(tmp_path))
    guide, stack = project.add_track("Guide"), project.add_track("Stack")
    voice = _burst_pattern(sr)
    late = round(0.052 * sr)
    project.add_clip_from_array(guide, voice, sr, "Lead verse")
    project.add_clip_from_array(guide, voice, 3 * sr, "Lead hook")
    verse = project.add_clip_from_array(stack, 0.5 * voice, sr + late, "Verse double")
    hook = project.add_clip_from_array(stack, voice, 3 * sr + late, "Hook double")

    plan = plan_alignment(project, guide, stack, strength=0.5, split_first=False, span=(3 * sr, 5 * sr))

    [move] = plan.moves
    assert move.shift * 1000 / sr == pytest.approx(-26, abs=2)
    assert [c.start for c in stack.clips] == [sr + late, 3 * sr + late]
    assert plan.clips[0] == verse
    assert plan.clips[1].start == hook.start + move.shift
    assert plan.clips[1].file_id == hook.file_id and plan.clips[1].src_in == hook.src_in
    assert not plan_alignment(project, guide, stack, clip_ids={hook.id}, max_shift_ms=10).moves


def test_alignment_protects_overlapping_takes_and_rejects_silent_guide(tmp_path):
    sr = 8000
    project = Project("Protected", sr=sr, folder=str(tmp_path))
    guide, stack = project.add_track("Guide"), project.add_track("Stack")
    voice = _burst_pattern(sr)
    lead = project.add_clip_from_array(guide, voice, sr, "Original lead")
    original = project.add_clip_from_array(stack, voice, sr + 400, "First take")
    upper = project.add_clip_from_array(stack, voice, sr + 400, "Second take")
    plan = plan_alignment(project, guide, stack)
    assert not plan.moves and plan.protected == 2 and plan.clips == stack.clips

    upper.muted = True
    assert plan_alignment(project, guide, stack).moves
    lead.muted = True
    plan = plan_alignment(project, guide, stack)
    assert not plan.moves and plan.clips == [original, upper]


def test_alignment_split_keeps_source_ranges_and_existing_edge_fades(tmp_path):
    sr = 8000
    project = Project("Two lines", sr=sr, folder=str(tmp_path))
    guide, stack = project.add_track("Guide"), project.add_track("Stack")
    voice = _burst_pattern(sr)
    lead = np.r_[voice, np.zeros(sr // 2, np.float32), voice]
    double = np.r_[np.zeros(sr // 25, np.float32), lead]
    project.add_clip_from_array(guide, lead, sr, "Lead")
    clip = project.add_clip_from_array(stack, double, sr, "Double")
    clip.fade_in, clip.fade_out = 50, 60
    plan = plan_alignment(project, guide, stack)
    assert len(plan.moves) == 2
    one, two = plan.clips
    assert one.id == clip.id and two.id != clip.id
    assert one.file_id == two.file_id == clip.file_id
    assert one.src_in + one.length == two.src_in
    assert one.length + two.length == clip.length
    assert one.fade_in == 50 and two.fade_out == 60


def test_phrase_detection_preserves_voice_at_clip_edges():
    sr = 8000
    audio = np.r_[np.full(sr // 3, 0.5), np.zeros(sr // 2), np.full(sr // 3, 0.5)]
    first, second = detect_phrases(audio, sr)
    assert first[0] == 0 and second[1] == len(audio)
