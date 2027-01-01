"""Summarise a whole reference take without retaining notes, hits or audio.

All values are integers. Each row in bars is bass weight, drum presence,
high activity, total intensity (0..7) and rest (0 normal, 1 short cutoff,
2 drums out). Each section is start bar, count, inferred role and group.
Roles are intro, verse, hook, bridge and outro (0..4). A positive group
is a recurring phrase family. Group zero is a unique or uncertain phrase.
"""
from __future__ import annotations

import numpy as np


def _levels(x):
    return np.clip(x/max(1.e-5, np.percentile(x, 90)), 0., 1.)


def _bars(bands, fps, bpm, offset, count, half):
    # Beat-aligned bins keep the actual transients when a snare anticipates
    # the beat, without retaining the source pattern in the output.
    step = fps*15/bpm
    cells = np.rint((np.arange(16*count+1)-.36)*step + offset*fps).astype(int)
    cells = np.clip(cells, 0, len(bands[0])-1)
    values, attacks = [], []
    for band in bands:
        level = np.sqrt(np.maximum(band, 0))
        attack = np.maximum(np.diff(band, prepend=band[0]), 0)
        peak = np.maximum.reduceat(attack, cells)[:-1].reshape(count, 16)
        top = np.percentile(peak, 98)
        attacks.append(np.clip(peak/max(1.e-5, top), 0, 1))
        avg = np.add.reduceat(level, cells)[:-1]/np.maximum(1, np.diff(cells))
        values.append(_levels(avg.reshape(count, 16)))
    l, m, h = values
    kick, mid, top = attacks
    back = (8,) if half else (4, 12)
    hands = .66*mid + .34*top
    snare = hands[:, back].mean(axis=1)
    punch = .65*kick.max(axis=1) + .35*kick.mean(axis=1)
    weight = _levels(.59*l.mean(axis=1) + .41*punch)
    drums = _levels(.50*snare + .33*punch + .17*hands.mean(axis=1))
    bright = _levels(.55*top.mean(axis=1) + .45*h.mean(axis=1))
    intensity = _levels(.27*weight + .27*drums + .23*bright + .23*m.mean(axis=1))
    levels = np.stack((weight, drums, bright, intensity), axis=1)
    # Brief cutoffs need quiet audio as well as a missing transient.
    end = .45*l[:, -3:] + .35*m[:, -3:] + .2*h[:, -3:]
    cut = (end.mean(axis=1) < .16) & (hands[:, -3:].max(axis=1) < .09)
    rest = (drums < .24) | ((snare < .12) & (punch < .23))
    # A sustained bass can retrigger the low-band detector without a kit.
    # Require a full phrase with no strong mid attack, very little treble
    # activity and a missing backbeat that was clear elsewhere in the song.
    if np.percentile(snare, 80) > .45:
        for start in range(0, count-3, 4):
            span = slice(start, start+4)
            if (l[span].mean() > .5 and snare[span].mean() < .10
                    and mid[span].max() < .30 and top[span].mean() < .04):
                rest[span] = True
    flags = np.where(rest, 2, np.where(cut, 1, 0))
    bars = np.column_stack((np.rint(7*levels), flags)).astype(int)
    # These extra descriptors are only used in memory to group the
    # phrases. Hot drums alone don't imply two passages are the same.
    detail = np.column_stack((levels, snare, punch, m.mean(axis=1),
                              top.max(axis=1), l.std(axis=1), mid.mean(axis=1)))
    return bars, detail


def _phrases(detail):
    n = len(detail)
    # Compare four-bar statements in a common register, merging adjacent
    # statements. Allow a short odd-length ending to stay with its phrase.
    starts = list(range(0, n-1, 4))
    ends = starts[1:] + [n]
    shape = np.array([detail[a:b].mean(axis=0) for a, b in zip(starts, ends)])
    changes = np.abs(np.diff(shape, axis=0)).mean(axis=1)
    even = np.mean(changes[::2])
    odd = np.mean(changes[1::2])
    if abs(even-odd) > max(.029, .37*max(even, odd)):
        # In a song with a four-bar opening the following eight-bar
        # boundaries land on the opposite side of the eight-bar grid.
        parity = int(odd < even)
        starts = [s for i,s in enumerate(starts) if i == 0 or i%2 == parity]
        ends = starts[1:] + [n]
        shape = np.array([detail[a:b].mean(axis=0) for a, b in zip(starts, ends)])
    return starts, ends, shape


def _sections(detail):
    starts, ends, shape = _phrases(detail)
    if len(shape) < 4:
        return
    energy = shape[:, 3]
    if np.ptp(energy) < .14:
        return
    weight, drums, high = shape[:, :3].T
    front = .22*weight + .36*drums + .23*high + .19*energy
    distance = np.abs(shape[:, None] - shape[None, :]).mean(axis=2)
    # A candidate chorus must recur across a section boundary and sit in
    # the foreground. An isolated loud ending isn't necessarily the hook.
    ii = np.arange(len(starts))
    near = (np.abs(ii[:, None]-ii[None, :]) >= 2) & (distance < .090)
    returning = near.sum(axis=1)
    leader = int(np.argmax(front + .09*np.minimum(3, returning)))
    chorus = ((distance[leader] < .126) & (front > front[leader]-.16)
              & (high > high[leader]-.23)
              & (drums > .45) & (weight > .42))
    if chorus.sum() > len(shape)*.65:
        # Some arrangements repeat a full groove for most of each
        # verse. Prefer its highest register, unless nearly constant.
        if np.ptp(high[chorus]) > .16:
            chorus &= high > np.percentile(high[chorus], 33)
        elif np.ptp(front[chorus]) > .1:
            chorus &= front >= np.percentile(front[chorus], 25)
    if not returning[leader] or not np.any(chorus & near[leader]):
        chorus[:] = False
    roles = np.where(chorus, 2, 1)
    early = (drums < .40) | (weight < .4) | (energy < .50)
    for j in range(len(roles)-1):
        if starts[j] >= 16 or not (early[j] or j == 0 and front[j] < .62):
            break
        roles[j] = 0
    for j in range(len(roles)-1, len(roles)-3, -1):
        if not early[j]:
            break
        roles[j] = 4
    for j in range(1, len(roles)-1):
        if roles[j] == 1 and early[j] and (drums[j] < .34 or weight[j] < .33):
            roles[j] = 3
    # Keep a later phrase's role even when a thinner version of its
    # opening was used for an interlude.
    result = []
    for i, role in enumerate(roles):
        if result and result[-1][2] == role:
            result[-1][1] = ends[i]-result[-1][0]
        else:
            result.append([starts[i], ends[i]-starts[i], int(role), 0])
    # Don't present a very long stretch of similar drum activity as a
    # known chorus. Label its recurring entrance and leave the extended
    # groove to the verse, retaining the exact energy map across both.
    blocks = []
    for start, count, role, group in result:
        if role == 2 and count >= 20:
            blocks.append([start, 8, 2, group])
            start, count, role = start+8, count-8, 1
        if blocks and blocks[-1][2] == role:
            blocks[-1][1] += count
        else:
            blocks.append([start, count, role, group])
    if len(blocks) < 2:
        return
    result = []
    for start, count, role, group in blocks:
        # An extended vamp can fill several consecutive verses. Give the
        # writer a phrase boundary without pretending there was a drop.
        while count > 24:
            result.append([start, 16, role, group])
            start += 16
            count -= 16
        result.append([start, count, role, group])
    groups = []
    repeated_hook = sum(row[2] == 2 for row in result) >= 2
    for j, (start, count, role, _) in enumerate(result):
        current = detail[start:start+count].mean(axis=0)
        if role == 2 and repeated_hook:
            result[j][3] = 1
        elif role in (1, 3):
            match = next((k for k, (old, x) in enumerate(groups)
                          if result[old][2] == role and np.mean(abs(current-x)) < .085), None)
            if match is None:
                groups.append((j, current))
            else:
                result[groups[match][0]][3] = result[j][3] = match+2
    return result


def analyse(low, mid, high, fps, clock):
    """Convert a measured constant-tempo reference to a compact form map."""
    if not clock or clock.get("strength", 0) < .28 or not 30 <= fps <= 300:
        return
    bpm, offset = clock.get("bpm", 0), clock.get("offset", -1)
    if not 55 <= bpm <= 210 or not 0 <= offset <= 240/bpm:
        return
    n = int(clock.get("n_bars", 0))
    if not 16 <= n <= 512 or not 0 < len(low) <= fps*900:
        return
    if n > ((len(low)-1)/fps-offset)*bpm/240+.2:
        return
    bands = [np.asarray(x, dtype=np.float32) for x in (low, mid, high)]
    if any(x.shape != (len(low),) or not np.isfinite(x).all() for x in bands):
        return
    if np.percentile(bands[1], 98) < .01:
        return
    bars, detail = _bars(bands, fps, bpm, offset, n, clock.get("half", False))
    # Count a dissipating reverb at the end as a tail, not a new section.
    if len(bars) > 16 and len(bars)%4 == 1 and bars[-1, 3] <= 3 and bars[-1, 1] <= 2:
        bars = bars[:-1]
    sections = _sections(detail[:len(bars)])
    if sections:
        return dict(version=1, bars=bars.tolist(), sections=sections)
