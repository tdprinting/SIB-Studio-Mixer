"""Channel-local repair detection and reviewed clip edits."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import signal
from scipy.interpolate import CubicHermiteSpline
from scipy.ndimage import uniform_filter1d

from . import dsp
from .audio_io import to_stereo


@dataclass(frozen=True, order=True, slots=True)
class Candidate:
    start: int
    end: int
    channel: int


def _runs(mask):
    edges = np.flatnonzero(np.diff(mask, prepend=False, append=False))
    return zip(edges[::2], edges[1::2])


def find_clicks(x, sr, sensitivity=6.0, max_click_ms=2.0):
    """Find brief high-frequency impulses relative to their local surroundings."""
    x = dsp.as2d(x)
    if len(x) < 3:
        return []
    sos = dsp.biquad_sos("highpass", min(3000.0, .22 * sr), sr, order=4)
    # Warm the high-pass with a short odd reflection to avoid a false click at its start.
    warm_length = min(len(x) - 1, max(1, round(.004 * sr)))
    warm = 2 * x[0] - x[warm_length:0:-1]
    initial = signal.sosfilt_zi(sos)[:, :, None] * warm[0]
    _, state = signal.sosfilt(sos, warm, axis=0, zi=initial)
    high, _ = signal.sosfilt(sos, x, axis=0, zi=state)
    longest = max(1, round(max_click_ms * sr / 1000))
    gap = max(1, min(longest // 2, round(.0007 * sr)))
    pad = min(longest // 5, gap // 2, round(.0004 * sr))
    found = []
    for channel, samples in enumerate(high.T):
        magnitude = np.abs(samples)
        average = uniform_filter1d(magnitude, size=max(3, round(.02 * sr) | 1))
        hits = np.flatnonzero(magnitude > np.maximum(.002, average * sensitivity))
        if not len(hits):
            continue
        breaks = np.flatnonzero(np.diff(hits) > gap) + 1
        for group in np.split(hits, breaks):
            a, b = int(group[0]), int(group[-1]) + 1
            if b - a > longest:
                continue
            margin = min(pad, (longest - (b - a)) // 2)
            a, b = max(1, a - margin), min(len(x) - 1, b + margin)
            if b > a:
                found.append(Candidate(a, b, channel))
    return sorted(found)


def find_clipping(x, sr, threshold=.97, max_run_ms=6.0):
    """Require a near-constant high plateau with measurable shoulders on both sides."""
    x = dsp.as2d(x)
    if len(x) < 9:
        return []
    longest = max(3, round(max_run_ms * sr / 1000))
    found = []
    for channel, ch in enumerate(x.T):
        level = np.abs(ch)
        peak = float(np.max(level))
        if not np.isfinite(peak) or peak < .02:
            continue
        tol = max(3e-7, peak * 5e-5)
        hot = level >= peak * threshold - tol
        edges = hot[:-1] & hot[1:] & (np.abs(np.diff(ch)) <= tol)
        for a, last in _runs(edges):
            b = last + 1
            if not 3 <= b - a <= longest or a < 3 or b + 3 > len(ch):
                continue
            plateau = float(np.max(level[a:b]))
            if plateau - float(np.min(level[a:b])) > tol:
                continue
            if plateau - max(float(level[a - 1]), float(level[b])) < tol * 2:
                continue
            found.append(Candidate(int(a), int(b), channel))
    return sorted(found)


def rebuild(x, candidate, kind, method="spline"):
    """Compute replacement samples from the original channel and its clean shoulders."""
    a, b, channel = candidate.start, candidate.end, candidate.channel
    samples = x[:, channel]
    left, right = float(samples[a - 1]), float(samples[b])
    left_edge, right_edge = max(0, a - 3), min(len(samples) - 1, b + 2)
    slope_in = (left - float(samples[left_edge])) / max(1, a - 1 - left_edge)
    slope_out = (float(samples[right_edge]) - right) / max(1, right_edge - b)
    positions = np.arange(a, b)
    if kind == "click":
        limit = 2.0 * max(abs(left), abs(right), .02) / (b - a + 1)
        slopes = np.clip([slope_in, slope_out], -limit, limit)
        fit = CubicHermiteSpline([a - 1, b], [left, right], slopes)
        return fit(positions).astype(np.float32)

    sign = 1.0 if samples[a] >= 0 else -1.0
    crest = np.abs(samples[a:b]).astype(np.float64)
    peak = float(np.max(crest))
    # Derivatives use the slope on each shoulder and point toward the damaged crest.
    gentle = method == "gentle"
    extra = peak * (.45 if gentle else 1.0)
    limit = 6.0 * extra / (b - a + 1)
    slopes = np.clip([sign * slope_in, -sign * slope_out], 0, limit) * (.8 if gentle else 1.0)
    fit = CubicHermiteSpline([a - 1, b], [sign * left, sign * right], [slopes[0], -slopes[1]])
    restored = np.clip(fit(positions), crest, peak + extra)
    return (sign * restored).astype(np.float32)


def repair_audio(x, candidates, kind, method="spline"):
    source = dsp.as2d(x)
    y = source.copy()
    for region in candidates:
        y[region.start:region.end, region.channel] = rebuild(source, region, kind, method)
    return y


@dataclass(frozen=True, slots=True)
class RepairSource:
    track_id: str
    clip_id: str
    file_id: str
    name: str
    start: int
    length: int
    src_in: int
    gain_db: float
    scan_start: int
    scan_end: int

    @classmethod
    def from_clip(cls, track, clip, start, end):
        return cls(track.id, clip.id, clip.file_id, f"{track.name} · {clip.name}", clip.start,
                   clip.length, clip.src_in, clip.gain_db, start, end)

    def current_clip(self, project):
        track = project.track(self.track_id)
        clip = next((c for c in track.clips if c.id == self.clip_id), None) if track else None
        if clip and (clip.file_id, clip.start, clip.length, clip.src_in, clip.gain_db) == (
                self.file_id, self.start, self.length, self.src_in, self.gain_db):
            return clip
        return None

    def song_sample(self, source_sample):
        return self.start + source_sample - self.src_in

    def scan(self, project, kind, threshold, duration):
        source = project.pool.get(self.file_id)
        lo = self.src_in + self.scan_start - self.start
        hi = min(len(source), self.src_in + self.scan_end - self.start)
        if hi <= lo:
            return source, []
        pad = round(project.sr * .04)
        a, b = max(0, lo - pad), min(len(source), hi + pad)
        scanner = find_clicks if kind == "click" else find_clipping
        regions = scanner(source[a:b], project.sr, threshold, duration)
        return source, [Candidate(region.start + a, region.end + a, region.channel) for region in regions
                        if lo <= region.start + a and region.end + a <= hi]


def repair_excerpt(source, region, sr, kind, method, clip_bounds=None):
    """Listen to one candidate with context. All three sides share the same volume scale."""
    half = round(sr * .6)
    lo, hi = clip_bounds or (0, len(source))
    a, b = max(lo, region.start - half), min(len(source), hi, region.end + half)
    dry = source[a:b]
    wet = dry.copy()
    wet[region.start - a:region.end - a, region.channel] = rebuild(source, region, kind, method)
    difference = dry - wet
    peak = max(float(np.max(np.abs(y))) for y in (dry, wet, difference))
    scale = min(1.0, float(dsp.db_to_lin(-1.0)) / max(peak, 1e-8))
    fade = min(round(sr * .004), len(dry) // 4)
    return tuple(to_stereo(dsp.apply_fade(y, fade, fade, "linear")) * scale for y in (dry, wet, difference))


def stage_repair(project, capture, source, regions, kind, method, trim):
    """Write a replacement to the audio pool. The caller publishes the new clip reference."""
    y = repair_audio(source, regions, kind, method)
    gain_db = capture.gain_db
    if trim:
        clip = y[capture.src_in:capture.src_in + capture.length]
        level = float(dsp.lin_to_db(np.max(np.abs(clip)))) + gain_db
        gain_db -= max(0.0, level + 1.0)
    return project.pool.add_array(y, f"{capture.name.split(' · ', 1)[-1]} repaired"), gain_db
