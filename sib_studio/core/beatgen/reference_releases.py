"""Where the rhythm section makes space before a returning downbeat.

Only the bar number and the role of the surviving players leave this module.
All thresholds are relative to the performance being studied.
"""
from __future__ import annotations

import numpy as np

TYPES = ("bass", "kit", "hand")
MAX = 96


def valid(rows, bars, *, playback=False):
    allowed = TYPES+("scratch", "scratch-lead") if playback else TYPES
    if not isinstance(rows, list) or not 1 <= len(rows) <= min(MAX, bars-1):
        return False
    last = -1
    for x in rows:
        if (not isinstance(x, list) or len(x) != 2 or type(x[0]) is not int
                or not last < x[0] < bars-1 or x[1] not in allowed):
            return False
        last = x[0]
    return True


def _recurring(rows):
    """A lone dropout could be a kick tail. Require a return elsewhere."""
    if len(rows) < 2:
        return []
    times = {b for b, _ in rows}
    return [[b, mode] for b, mode in rows if any(t != b and (t-b) % 2 == 0 for t in times)][:MAX]


def _stop(body):
    """Require a sustained midrange drop after the backbeat, even in quiet bars."""
    tail = body[13:]
    # The upper quartile ignores rests between attacks in a sparse bar.
    return tail.max() <= -12 and np.median(tail) <= min(-16, np.percentile(body[:12], 75)-9)


def measure(low, mid, bright, fps, clock, bars, *, study=None):
    """A study keeps the backbeat locations for requested scratches separately
    from the decision to stop the upper players. Otherwise return playable cues.
    """
    if not clock or not 8 <= bars <= 256 or not 40 <= clock.get("bpm", 0) <= 220 or fps <= 0:
        return []
    step = fps*15/clock["bpm"]
    # Sample the centers, away from attacks belonging to the adjacent beat.
    t = (np.arange(16*bars)[:, None]+np.linspace(.10, .87, 7))*step+clock.get("offset", 0)*fps
    bands = []
    for x in (low, mid, bright):
        if np.ndim(x) != 1 or len(x) < 16 or not np.isfinite(x).all():
            return []
        level = np.interp(t, np.arange(len(x)), x)
        power = np.sqrt(np.mean(level*level, axis=1)).reshape(bars, 16)
        scale = np.percentile(power, 92)
        if scale < 1e-6:
            return []
        bands.append(20*np.log10(np.maximum(power/scale, .0005)))
    sub, body, top = bands
    sustain = np.percentile(sub[:, 3:12], 65, axis=1)
    results = []
    for i, row in enumerate(sub[:-1]):
        # A played beginning and a return in the next bar are both essential.
        if (row[:11].max() < -7 or sustain[i] < -17.5 or row[8:12].mean() < -22
                or sub[i+1, :6].max() < -9 or row[15] > -8 or row[12:14].max() > -19
                or row[12:15].mean() > min(-21, sustain[i]-10)):
            continue
        if (top[i, 12] >= -6 and top[i, 13:].max() <= -12
                and body[i, 12] >= -7 and body[i, 13:].min() < -6):
            mode = "hand"  # exposed clap or snare
        elif body[i, 12:].max() <= -10:
            mode = "kit"  # hats or another upper percussion figure
        else:
            mode = "bass"
        results.append((i, mode))
    rows = _recurring(results)
    # A single trough under a clap also occurs over a held note or pickup.
    ring = [i for i, mode in rows if mode != "bass" and not _stop(body[i])]
    if study is not None:
        if ring:
            study["ring_through"] = ring
        return rows
    return [[i, "bass" if i in ring else mode] for i, mode in rows]


def from_score(rows):
    """Tied notes are already split across bars by take_study._events."""
    result = []
    for i, row in enumerate(rows[:-1]):
        bass = row["bass"]
        if (not bass or not row["drums"] or not any(t < 6 for t, *_ in rows[i+1]["bass"])
                or not 9.5 <= max(t+d for t, _, _, d, _ in bass) <= 12.15
                or any(k == "kick" and t >= 11.9 for t, k, v in row["drums"])):
            continue
        top = [k for t, k, v in row["drums"] if t >= 11.9]
        if not top:
            continue
        if any(t+d > 12.15 for k in ("chords", "melody", "counter") for t, _, _, d, _ in row[k]):
            kind = "bass"
        else:
            kind = "hand" if set(top) <= {"clap", "rim", "snare", "snap"} else "kit"
        result.append((i, kind))
    return _recurring(result)
