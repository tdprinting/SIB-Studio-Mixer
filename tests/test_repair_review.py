import numpy as np
import pytest

from sib_studio.core import dsp, repair
from sib_studio.core.project import Project, UndoStack


SR = 48000


def _tone(samples=48000, amplitude=.35):
    time = np.arange(samples) / SR
    return (amplitude * np.sin(2 * np.pi * 190 * time)).astype(np.float32)


def test_declick_finds_isolated_impulse_without_touching_other_channel_or_start():
    clean = _tone()
    stereo = np.stack([clean, clean], axis=1)
    sample = 16237
    stereo[sample, 0] = .99
    regions = repair.find_clicks(stereo, SR)
    assert len(regions) == 1 and regions[0].channel == 0 and regions[0].start <= sample < regions[0].end
    out = dsp.declick(stereo, SR)
    np.testing.assert_array_equal(out[:, 1], stereo[:, 1])
    np.testing.assert_array_equal(out[:regions[0].start], stereo[:regions[0].start])
    assert abs(out[sample, 0] - clean[sample]) < abs(stereo[sample, 0] - clean[sample]) * .22
    assert dsp.declick(np.empty(0), SR).shape == (0, 1)


def test_declip_requires_real_flat_tops_and_rebuilds_shifted_clipping_in_one_channel():
    clean = _tone(amplitude=1.04)
    high = clean * .93
    assert not repair.find_clipping(high, SR)
    np.testing.assert_array_equal(dsp.declip(high, SR, output_db=0)[:, 0], high)

    # Scan a recording whose flattened peaks were subsequently turned down.
    flat = np.clip(clean, -.8, .8)
    stereo = np.stack([flat, high], axis=1)
    regions = repair.find_clipping(stereo, SR)
    assert regions and {r.channel for r in regions} == {0}
    rebuilt = dsp.declip(stereo, SR, output_db=0)
    error = np.linalg.norm(rebuilt[:, 0] - clean)
    assert error < np.linalg.norm(flat - clean) * .05
    np.testing.assert_array_equal(rebuilt[:, 1], high)
    assert rebuilt[:, 0].max() > 1.0


def test_review_respects_trimmed_clip_selection_and_writes_only_checked_spans(tmp_path):
    p = Project("Review take", sr=SR, folder=str(tmp_path))
    track = p.add_track("Lead")
    clean = _tone()
    stereo = np.stack([clean, clean], axis=1)
    for sample in (6400, 17980, 28510, 37960):
        stereo[sample, 0] = .98
    clip = p.add_clip_from_array(track, stereo, 950, "Verse")
    clip.src_in, clip.length = 10000, 28500
    other = p.add_track("Original take")
    same = p.add_clip_from_array(other, stereo, 300, "Same source")
    same.file_id = clip.file_id
    capture = repair.RepairSource.from_clip(track, clip, clip.start + 3900, clip.start + 22000)
    source, found = capture.scan(p, "click", 6, 2.0)
    assert len(found) == 2
    assert all(capture.scan_start <= capture.song_sample(r.start) < capture.scan_end for r in found)
    chosen, unchecked = found
    dry, wet, difference = repair.repair_excerpt(source, chosen, SR, "click", "spline",
                                                 (clip.src_in, clip.src_in + clip.length))
    np.testing.assert_allclose(dry - wet, difference, atol=1e-7)
    assert np.max(np.abs(difference)) > .2

    fid, gain = repair.stage_repair(p, capture, source, [chosen], "click", "spline", trim=False)
    assert capture.current_clip(p) is clip
    undo = UndoStack(p)
    undo.push("Repair clip audio")
    clip.file_id, clip.gain_db = fid, gain
    assert capture.current_clip(p) is None
    np.testing.assert_array_equal(p.pool.get(fid)[unchecked.start:unchecked.end], stereo[unchecked.start:unchecked.end])
    np.testing.assert_array_equal(p.pool.get(fid)[:, 1], stereo[:, 1])
    np.testing.assert_array_equal(p.pool.get(same.file_id), stereo)
    reopen = Project.open(p.save())
    np.testing.assert_array_equal(reopen.pool.get(fid), p.pool.get(fid))
    assert undo.do_undo() == "Repair clip audio" and capture.current_clip(p) is not None
    assert undo.do_redo() == "Repair clip audio" and p.track(track.id).clips[0].file_id == fid


def test_optional_headroom_uses_clip_gain_and_preserves_float_peaks(tmp_path):
    p = Project("Headroom", sr=SR, folder=str(tmp_path))
    track = p.add_track("Ad-libs")
    x = np.clip(_tone(16000, 1.04), -.8, .8)
    clip = p.add_clip_from_array(track, x, 500)
    capture = repair.RepairSource.from_clip(track, clip, clip.start, clip.end)
    source, regions = capture.scan(p, "clip", .97, 6.0)
    fid, gain = repair.stage_repair(p, capture, source, regions, "clip", "spline", trim=True)
    assert p.pool.get(fid).max() > 1.0 and gain < 0
    clip.file_id, clip.gain_db = fid, gain
    peak = np.max(np.abs(p.render_clip(clip)))
    assert float(dsp.lin_to_db(peak)) == pytest.approx(-1, abs=1e-5)
