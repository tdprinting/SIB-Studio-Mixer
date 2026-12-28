"""Studio beat-arrangement & DJ transition tools: tape stop, stutter, underwater filter sweep,
section loop extend, and automatic hook-entry vocal drops.

Every edit operates on Project clip pools cleanly (no Qt imports, single-undo ready).
"""
from __future__ import annotations

import copy
import numpy as np

from . import dsp
from .project import Project, Clip, uid, delete_range, process_range


def _extract_range(project: Project, track, start: int, end: int) -> np.ndarray:
    """Render dry audio for [start, end) on a single track."""
    start, end = int(max(0, start)), int(max(start, end))
    n = end - start
    if n <= 0:
        return np.zeros((0, 2), np.float32)
    off, dry = project.render_track_dry(track, start, end)
    out = np.zeros((n, 2), np.float32)
    if len(dry):
        a = max(start, off)
        b = min(end, off + len(dry))
        if b > a:
            out[a - start:b - start] = dry[a - off:b - off]
    return out


def tape_stop_audio(x: np.ndarray, sr: int, curve: float = 2.0) -> np.ndarray:
    """Vinyl / DJ turntable brake slowdown to a stop across the entire buffer `x`."""
    x = dsp.as2d(x)
    n = len(x)
    if n < 16:
        return x.copy()
    t = np.linspace(0.0, 1.0, n, dtype=np.float64)
    # Instantaneous playback speed drops smoothly from 1.0 down to 0.02
    speed = np.maximum(0.02, (1.0 - t) ** max(0.5, float(curve)))
    pos = np.cumsum(speed)
    pos = pos - pos[0]
    if pos[-1] > 0:
        # Never read past the input buffer
        scale = min(1.0, (n - 1) / pos[-1])
        pos = pos * scale
    idx = np.arange(n, dtype=np.float64)
    out = np.empty_like(x, dtype=np.float32)
    for ch in range(x.shape[1]):
        out[:, ch] = np.interp(pos, idx, x[:, ch]).astype(np.float32)
    # Smooth micro fade-out at the very end so there is no click
    fade = min(n // 4, max(8, int(0.015 * sr)))
    out[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)[:, None]
    return out


def tape_stop(project: Project, beat_tracks, start: int, end: int, curve: float = 2.0) -> int:
    """Apply a DJ vinyl tape-stop pitch slowdown to [start, end) on the beat tracks."""
    start, end = int(max(0, start)), int(max(start, end))
    sr = project.sr
    if end - start < max(32, int(0.05 * sr)):
        return 0
    changed = 0
    for tr in beat_tracks:
        if not tr.clips:
            continue
        process_range(project, tr, start, end,
                      lambda seg: tape_stop_audio(seg, sr, curve=curve),
                      label="tape_stop")
        changed += 1
    return changed


def stutter_audio(seg: np.ndarray, sr: int, repeats: int = 4, ramp: bool = True) -> np.ndarray:
    """Repeat a short rhythmic slice `repeats` times with tight crossfades and optional build ramp."""
    seg = dsp.as2d(seg)
    n = len(seg)
    if n < 8 or repeats < 1:
        return seg.copy()
    repeats = int(max(1, min(16, repeats)))
    fade = min(n // 6, max(4, int(0.004 * sr)))
    chunk = dsp.apply_fade(seg.copy(), fade_in=fade, fade_out=fade)
    parts = []
    for i in range(repeats):
        g = (0.68 + 0.32 * (i / max(1, repeats - 1))) if (ramp and repeats > 1) else 1.0
        parts.append((chunk * g).astype(np.float32))
    return np.concatenate(parts, axis=0)


def beat_stutter(project: Project, beat_tracks, pos: int, beat_frac: float = 0.5,
                 repeats: int = 4, ramp: bool = True) -> int:
    """Classic hip-hop rhythmic beat stutter at `pos` (replaces `repeats` slices with the first slice)."""
    sr = project.sr
    bpm = max(40.0, float(project.bpm or 90.0))
    slice_len = max(32, int(round((60.0 / bpm) * float(beat_frac) * sr)))
    pos = int(max(0, pos))
    end = pos + slice_len * int(max(1, repeats))
    changed = 0
    for tr in beat_tracks:
        if not tr.clips:
            continue
        seg = _extract_range(project, tr, pos, pos + slice_len)
        if not len(seg) or float(np.abs(seg).max()) < 1e-5:
            continue
        stut = stutter_audio(seg, sr, repeats=repeats, ramp=ramp)
        delete_range(project, [tr], pos, end)
        fid = project.pool.add_array(stut, f"{tr.name}_stutter")
        fade = min(int(0.004 * sr), len(stut) // 8)
        tr.clips.append(Clip(fid, pos, len(stut), 0, fade_in=fade, fade_out=fade, name=f"{tr.name} stutter"))
        tr.clips.sort(key=lambda c: c.start)
        project.invalidate(tr)
        changed += 1
    return changed


def underwater_sweep(project: Project, beat_tracks, start: int, end: int,
                     direction: str = "down", f_low: float = 550.0, f_high: float = 14000.0) -> int:
    """Apply a Drake / Travis-style filtered underwater sweep ('down', 'up', or 'hold') over [start, end)."""
    start, end = int(max(0, start)), int(max(start, end))
    sr = project.sr
    if end - start < max(64, int(0.05 * sr)):
        return 0
    changed = 0
    for tr in beat_tracks:
        if not tr.clips:
            continue
        if direction == "hold":
            fn = lambda seg: dsp.lowpass(seg, sr, f_low, order=4)
        elif direction == "up":
            fn = lambda seg: dsp.filter_sweep(seg, sr, kind="lowpass", f_start=f_low, f_end=f_high)
        else:
            fn = lambda seg: dsp.filter_sweep(seg, sr, kind="lowpass", f_start=f_high, f_end=f_low)
        process_range(project, tr, start, end, fn, label=f"sweep_{direction}")
        changed += 1
    return changed


def extend_beat_section(project: Project, beat_tracks, start: int, end: int, extra_copies: int = 1) -> int:
    """Duplicate the beat audio in [start, end) `extra_copies` times, shifting later beat clips forward."""
    start, end = int(max(0, start)), int(max(start, end))
    span = end - start
    extra_copies = int(max(1, min(8, extra_copies)))
    if span < max(64, int(0.1 * project.sr)):
        return 0
    shift = span * extra_copies
    changed = 0
    for tr in beat_tracks:
        if not tr.clips:
            continue
        seg = _extract_range(project, tr, start, end)
        if not len(seg) or float(np.abs(seg).max()) < 1e-5:
            continue
        # Split any clip straddling `end` so everything from `end` onward shifts cleanly
        new_clips = []
        for c in tr.clips:
            if c.start >= end:
                nc = copy.deepcopy(c)
                nc.start += shift
                new_clips.append(nc)
            elif c.end <= end:
                new_clips.append(c)
            else:
                left_len = end - c.start
                left = copy.deepcopy(c)
                left.length = left_len
                left.fade_out = min(left.fade_out, left_len // 2)
                right = copy.deepcopy(c)
                right.id = uid()
                right.src_in = c.src_in + left_len
                right.length = c.length - left_len
                right.start = end + shift
                right.fade_in = min(right.fade_in, right.length // 2)
                new_clips.extend([left, right])
        fade = min(int(0.005 * project.sr), span // 8)
        fid = project.pool.add_array(seg, f"{tr.name}_loop")
        for k in range(extra_copies):
            new_clips.append(Clip(fid, end + k * span, span, 0, fade_in=fade, fade_out=fade,
                                  name=f"{tr.name} ext {k + 1}"))
        new_clips.sort(key=lambda c: c.start)
        tr.clips = new_clips
        project.invalidate(tr)
        changed += 1
    return changed


def auto_hook_drops(project: Project, beat_tracks, drop_beats: float = 1.0, max_drops: int = 4) -> list[tuple[int, int]]:
    """Cut crisp vocal-only beat drops right before Hook / Chorus markers (classic rap transition)."""
    if not beat_tracks or not project.markers:
        return []
    sr = project.sr
    bpm = max(40.0, float(project.bpm or 90.0))
    drop_len = max(int(0.08 * sr), int(round((60.0 / bpm) * float(drop_beats) * sr)))
    targets = []
    for mk in sorted(project.markers, key=lambda m: m.pos):
        lbl = (getattr(mk, "name", "") or "").lower()
        if ("hook" in lbl or "chorus" in lbl) and mk.pos > drop_len:
            targets.append(int(mk.pos))
    done = []
    for pos in targets[:max_drops]:
        a, b = max(0, pos - drop_len), pos
        if b - a < int(0.05 * sr):
            continue
        for tr in beat_tracks:
            if not tr.clips:
                continue
            delete_range(project, [tr], a, b)
            for c in tr.clips:
                if c.end == a:
                    c.fade_out = max(c.fade_out, int(0.01 * sr))
                if c.start == b:
                    c.fade_in = max(c.fade_in, int(0.005 * sr))
            project.invalidate(tr)
        done.append((a, b))
    return done
