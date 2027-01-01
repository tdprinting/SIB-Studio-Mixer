"""How much time the instruments carry before the drummer comes in.

Keep four small counts. No attacks, notes, audio or identifying labels
from the source need to travel with a guide.
"""
from __future__ import annotations


def valid(data):
    return (isinstance(data, list) and len(data) == 4 and
            all(type(x) is int and 0 <= x <= limit for x, limit in zip(data, (8, 8, 2, 2)))
            and data[0] >= 1)


def bars(shape):
    """Stop at the first active rhythm bar, even in a long introduction."""
    count = 0
    for low, hands, _, _, _ in shape["bars"][:4]:
        if hands >= 3 or low >= 4:
            break
        count += 1
    return count


def summarize(attack, volume):
    """Count clear changes, including quiet replies. Group an ornament as one attack."""
    import numpy as np
    if len(attack) < 2 or len(volume) != len(attack):
        return
    ranks, floor, first, last = [], [], [], []
    peak = float(np.max(volume))
    if not peak > 1.e-6:
        return
    for notes, level in zip(attack, volume):
        if float(np.max(level)) < peak*.03 or float(np.max(notes)) <= 1.e-7:
            continue
        soft, high = np.percentile(level, (20, 90))
        if high <= 1.e-7:
            continue
        ref = float(np.percentile(notes, 86))
        gate = max(.15*float(np.max(notes)), .5*ref, 1.35*float(np.median(notes)))
        strikes = []
        for t in np.argsort(-notes, kind="stable"):
            if notes[t] < gate:
                break
            if all(abs(t-other) >= 2 for other in strikes):
                strikes.append(t)
        if not strikes:
            continue
        ranks.append(len(strikes))
        floor.append(soft/high)
        first.append(min(strikes) <= 1)
        last.append(max(strikes) >= 12)
    if len(ranks) < 2:
        return
    return [max(1, min(8, round(sum(ranks)/len(ranks)))), round(8*float(np.median(floor))),
            round(2*sum(first)/len(first)), round(2*sum(last)/len(last))]


def measure(mono, clock, shape):
    """The source is the same 22.05 kHz mono buffer used to read harmony."""
    import numpy as np
    from scipy import signal
    from . import reference_music as music

    n = bars(shape)
    if n < 2:
        return
    step = music._RATE*15/clock["bpm"]
    start = clock["offset"]*music._RATE
    stop = int(start+16*n*step)
    if stop*4 > len(mono) or start < 0:
        return
    x = signal.resample_poly(mono[:4*stop+2048], 1, 4)
    times = step*np.arange(16*n)+start
    times[1::2] += step*clock.get("swing", 0.)
    strength = music._touch(x, np.rint(times).astype(int), step)
    mid = signal.butter(3, (155., 2240.), fs=music._RATE, btype="bandpass", output="sos")
    y = signal.sosfilt(mid, x)
    edges = np.rint(np.arange(16*n+1)*step+start).astype(int)
    volume = np.array([np.sqrt(np.mean(y[a:b]**2)) for a, b in zip(edges, edges[1:])])
    return summarize(strength, volume.reshape(n, 16))


def from_score(rows, shape):
    """Read the same four traits from audible, editable instrumental parts."""
    import numpy as np
    n = bars(shape)
    if n < 2:
        return
    level = np.zeros(16*n)
    attack = np.zeros(16*n)
    for i, row in enumerate(rows[:n]):
        for part in ("melody", "counter", "chords"):
            for t, _, v, dur, fresh in row[part]:
                if v < 27:
                    continue
                at = 16*i+min(15, max(0, round(t)))
                end = max(at+1, min(len(level), at+round(dur)))
                if fresh:
                    attack[at] = max(attack[at], v)
                level[at:end] = np.maximum(level[at:end], v)
    return summarize(attack.reshape(n, 16), level.reshape(n, 16))
