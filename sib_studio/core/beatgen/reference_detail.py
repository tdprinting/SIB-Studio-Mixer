"""Listen for recurring groups of light strokes between the main beats.

The existing 16-slot profile cannot represent a triplet or a 32nd-note
turn. Measure at most two small *kinds* of ornament, skipping isolated
crashes and ambiguous subdivisions. Keep no hit list from the source.
"""
from __future__ import annotations

import numpy as np
from scipy import signal

from . import reference_clock

# (length in sixteenths, number of strokes). A very fast buzz is played
# more gently than the heavy straight pulses which frame it.
_KINDS = ((4, 3), (2, 3), (2, 4), (2, 6), (2, 8), (1, 2))


def valid_pulse(row):
    return (isinstance(row, (list, tuple)) and len(row) == 3
            and all(type(k) is int for k in row)
            and 1 <= row[0] <= 3 and 0 <= row[1] <= 2 and 0 <= row[2] <= 2)


def pulse(high, fps, clock):
    """Read repeated offbeats even when the snare dominates global levels."""
    count = clock.get("n_bars", 0)
    if count < 8 or count > 256 or not len(high):
        return
    onsets = reference_clock._onsets(high, fps)
    ix = signal.find_peaks(onsets, prominence=.026, distance=max(1, round(fps*.042)))[0]
    steps = (ix/fps-clock["offset"])*clock["bpm"]/15.
    grid = np.rint(steps).astype(int)
    # Remove the played swing before measuring alignment. On a shuffled
    # shaker the quiet "&"s can outnumber the direct downbeat.
    error = steps-grid-(grid % 2)*clock.get("swing", 0.)
    strong = (abs(error) < .25) & (onsets[ix] > .3)
    if strong.sum() >= 8:
        error -= np.median(error[strong])
    keep = (abs(error) < .18) & (grid >= 0) & (grid < 16*count)
    hits = np.zeros((count, 16))
    np.maximum.at(hits.ravel(), grid[keep], onsets[ix[keep]])
    hits[:, (8,) if clock["half"] else (4, 12)] = 0.
    bright = hits > .07
    density = bright.sum(axis=1)
    played = density >= max(4, np.percentile(density, 60))
    if played.sum() < max(4, count*.13):
        return
    off = hits[played, 2::4]
    inner = hits[played, 1::2]
    # Each measure must establish a pulse on its own. One ornamental
    # roll in the same corner every bar is a different gesture.
    eighth = np.mean((off > .07).sum(axis=1) >= 3)
    taps = np.mean((inner > .07).sum(axis=1) >= 5)
    if max(eighth, taps) < .55:
        return
    style = 3 if min(eighth, taps) >= .55 else 1 if taps >= .55 else 2
    hand = (grid % 2 == 1) if style == 1 else (grid % 4 == 2)
    valid_hits = keep & hand & (onsets[ix] > .07)
    cells = ix[valid_hits]
    if len(cells) < 12:
        return
    peak = np.median(onsets[cells])
    # A tight hat dies well before the next sixteenth. Compare its
    # shoulder with the attack without counting the next stroke.
    def probe(t):
        return high[np.clip(cells+round(fps*t), 0, len(high)-1)]
    top = np.maximum.reduce((probe(.006), probe(.02), probe(.03)))
    ends = np.minimum(probe(.065), probe(.083))
    tail = np.median(ends/np.maximum(.0001, top))
    return [style, int(peak > .29)+int(peak > .54), int(tail > .055)+int(tail > .28)]


def valid(data):
    return (isinstance(data, list) and 1 <= len(data) <= 2
            and all(isinstance(row, list) and len(row) == 4 and
                    all(type(v) is int for v in row) and (row[1], row[2]) in _KINDS and
                    0 <= row[0] <= 16-row[1] and (row[0]%2 == 0 or row[1] == 1)
                    and row[3] in (1, 2, 4, 8)
                    for row in data) and (len(data) == 1 or data[0][0] != data[1][0]))


def _strokes(high, fps, clock):
    sharp = reference_clock._onsets(high, fps)
    step = 15./clock["bpm"]
    # An onset is strongest slightly before the hit. Remove that common
    # bias with the median of repeated, unambiguous strong attacks.
    where = signal.find_peaks(sharp, prominence=.11, height=.15,
                              distance=max(1, round(fps*.030)))[0]
    pos = (where/fps-clock["offset"])/step
    level = sharp[where]
    err = pos-np.rint(pos)
    clear = (abs(err) < .23) & (level > .39)
    if clear.sum() > 6:
        pos -= np.median(err[clear])
    return pos, level


def _probe(pos, level, bars, fps, step, width, count, swing):
    gap = width/count
    if gap*step < .028 or count == 3 and width == 4 and swing > .16:
        return ()
    # Count a real chain, never a subset of every second or third tip.
    advance = 1 if width == 1 else 2
    frames = np.arange(bars)[:, None]*16+np.arange(0, 17-width, advance)
    delta = frames[..., None]+gap*np.arange(count)
    idx = np.minimum(len(pos)-1, np.searchsorted(pos, delta))
    idx -= abs(pos[np.maximum(0, idx-1)]-delta) < abs(pos[idx]-delta)
    err = np.abs(pos[idx]-delta)
    radius = min(gap*.46, max(.215 if count == 4 else .14, .84/(fps*step)))
    close = err <= radius
    valid = close[..., 0] & (close.sum(axis=2) >= count-(count >= 6))
    valid &= (level[idx]*close).sum(axis=2) >= count*.28
    valid &= idx[..., -1]-idx[..., 0] <= count-1
    if width == 1:
        # A lone buzz can be the tail of a clap. Require two clear tips,
        # away from a full roll or a second strong attack on the same beat.
        valid &= level[idx].min(axis=2) > .39
        valid &= np.diff(level[idx], axis=2)[..., 0] > -.82
        valid &= (np.diff(pos[idx], axis=2)[..., 0] > .40)
        valid &= (np.diff(pos[idx], axis=2)[..., 0] < .60)
    score = np.where(valid, (np.minimum(1., level[idx])*close).sum(axis=2)/count, 0.)
    return [(round(float(power), 3), int(hits), advance*i) for i, (power, hits) in
            enumerate(zip(score.sum(axis=0), valid.sum(axis=0))) if hits >= max(3, bars*.055)]


def measure(high, fps, clock):
    """Find recurrent subdivisions on a stable pulse, down to a 30ms brush."""
    bars = clock.get("n_bars", 0)
    if not 8 <= bars <= 256 or not 40 <= clock.get("bpm", 0) <= 220:
        return
    pos, level = _strokes(high, fps, clock)
    if len(pos) < 16:
        return
    choices = []
    for width, count in _KINDS:
        for score, hits, start in _probe(pos, level, bars, fps, 15./clock["bpm"],
                                        width, count, clock.get("swing", 0)):
            amount = hits/bars
            period = 1 if amount > .55 else 2 if amount > .18 else 4 if amount > .10 else 8
            if width == 1:
                score *= .36
                period = max(2, period)
            choices.append((score, start, width, count, period))
    result = []
    for score, start, width, count, period in sorted(choices, reverse=True):
        if result and score < .22*max(choices)[0]:
            break
        if not any(start < row[0]+row[1] and start+width > row[0] for row in result):
            result.append([start, width, count, period])
            if len(result) == 2:
                break
    return result or None
