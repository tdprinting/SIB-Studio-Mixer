"""Sample-based envelope math shared by the playback worker and offline mix."""
from bisect import bisect_right
from dataclasses import dataclass
import math

import numpy as np

from .dsp import db_to_lin


SEND_OFF_DB = -59.5
INSERT_LANES = ("wet", "bypass")


def control_curve(points):
    """Build a comparable, immutable pair of sample and level sequences."""
    if not points:
        return None
    return tuple(zip(*sorted(points)))


def send_gain(level_db, curve, start, frames):
    """Convert an absolute send envelope into post-fader linear gain."""
    if curve is None:
        return float(db_to_lin(level_db)) if level_db > SEND_OFF_DB else 0.0
    db = np.interp(np.arange(start, start + frames), *curve)
    gain = db_to_lin(db).astype(np.float32)
    gain[db <= SEND_OFF_DB] = 0.0
    return gain[:, None]


def normalize_insert_automation(lanes):
    """Canonicalize saved points and keep the last edit at each sample."""
    if not isinstance(lanes, dict):
        return {}
    result = {}
    for lane in INSERT_LANES:
        points = {}
        entries = lanes.get(lane)
        if not isinstance(entries, (tuple, list)):
            continue
        for entry in entries:
            try:
                sample, level = entry
                sample, level = int(sample), float(level)
            except (TypeError, ValueError, OverflowError):
                continue
            if sample >= 0 and math.isfinite(level):
                points[sample] = float(level >= 0.5) if lane == "bypass" else min(max(level, 0.0), 1.0)
        if points:
            result[lane] = sorted(points.items())
    return result


def _curve_at(curve, start, frames):
    if not isinstance(curve, tuple):
        return curve
    samples, levels = curve
    end = start + frames - 1
    if end <= samples[0]:
        return levels[0]
    if start >= samples[-1]:
        return levels[-1]
    i = bisect_right(samples, start) - 1
    if i >= 0 and end <= samples[i + 1] and levels[i] == levels[i + 1]:
        return levels[i]
    return np.interp(np.arange(start, start + frames), samples, levels).astype(np.float32)[:, None]


def _compact_curve(points, default):
    if not points:
        return default
    if all(level == points[0][1] for _, level in points):
        return points[0][1]
    return control_curve(points)


@dataclass(frozen=True, slots=True)
class InsertEnvelope:
    wet: tuple | float
    active: tuple | float

    @classmethod
    def compile(cls, lanes, sr):
        if not lanes:
            return None
        wet = _compact_curve(lanes.get("wet"), 1.0)
        bypass = lanes.get("bypass")
        active = 1.0
        if bypass:
            # Hold the requested state until the next point and crossfade for up to 5 ms there.
            fade = max(1, round(0.005 * sr))
            switches = [(bypass[0][0], 1.0 - bypass[0][1])]
            switches.extend((sample, 1.0 - level) for (_, before), (sample, level)
                            in zip(bypass, bypass[1:]) if level != before)
            points = [switches[0]]
            for i, (start, level) in enumerate(switches[1:], 1):
                stop = min(start + fade, switches[i + 1][0]) if i + 1 < len(switches) else start + fade
                points.extend(((start, switches[i - 1][1]), (stop, level)))
            active = _compact_curve(points, 1.0)
        return None if wet == active == 1.0 else cls(wet, active)

    @property
    def always_dry(self):
        return self.wet == 0.0 or self.active == 0.0

    def gain(self, start, frames):
        wet = _curve_at(self.wet, start, frames)
        if self.active == 1.0:
            return wet
        active = _curve_at(self.active, start, frames)
        return active if self.wet == 1.0 else wet * active


def blend_insert(dry, processed, gain):
    if np.isscalar(gain):
        if gain == 1.0:
            return processed
        if gain == 0.0:
            return dry
    return dry * (1.0 - gain) + processed * gain
