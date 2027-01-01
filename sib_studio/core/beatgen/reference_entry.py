"""Read the last beats before a hook, off the render path.

Only an agreed broad contour leaves this module. No audio, frequencies,
timings, or individual pitches are part of a study.
"""
from __future__ import annotations

KINDS = ("cut", "ring", "rise", "hold", "dive")


def _contour(x, rate, boundary, beat):
    """None means no clear return. An empty string means an ambiguous lead-in."""
    import numpy as np

    # Measure 24 frames per beat, keeping the nearest eighth of a beat
    # clear on each side. A slightly early kick should not count as a pickup.
    before = np.arange(-62, -2)
    centers = np.rint(boundary + np.r_[before, 3:19] * beat/24).astype(int)
    width = int(min(.078*rate, beat*.18))
    if centers[0]-width//2 < 0 or centers[-1]+width >= len(x):
        return
    frames = x[centers[:, None]+np.arange(width)-width//2]
    if not np.isfinite(frames).all() or np.max(abs(frames[len(before):])) < 1.e-4:
        return
    size = 1 << (2*width-1).bit_length()
    power = abs(np.fft.rfft(frames*np.hanning(width), n=size))**2
    hz = rate/size

    def db(y):
        return 10*np.log10(np.maximum(y, 1.e-14))

    level = db(power.sum(axis=1))
    bass = db(power[:, round(30/hz):round(135/hz)].sum(axis=1))
    head, tail = slice(len(before), None), slice(len(before)-9, len(before))
    ref = np.percentile(level[head], 75)
    jump = ref - np.median(level[tail])
    low = np.percentile(bass[head], 75)
    # Allow a bass return under a sustained lead, but not a weak change
    # in an already negligible bass band.
    if jump < 1 or (jump < 5 and (low < ref-10 or low-np.median(bass[tail]) < 10)):
        return
    # A short sound repeated on every beat also leaves a gap. A hook
    # return has to stand out against the two preceding beat attacks.
    band_db = bass if low >= ref-10 else level
    attack = np.percentile(band_db[head], 75)-np.median(band_db[tail])
    if all(np.percentile(band_db[i+5:i+21], 75)-np.median(band_db[i-9:i]) >= attack-3
           for i in (len(before)-24, len(before)-48)):
        return
    if jump >= 30 and np.percentile(level[tail], 80) < ref-26:
        return "cut"

    # Follow a prominent pitched component, not overall brightness. A hat
    # roll or a filtered noise swell has no stable narrow ridge.
    lo, hi = round(145/hz), round(2350/hz)
    band = power[:len(before), lo:hi]
    center = np.argmax(band, axis=1) + lo
    rows = np.arange(len(before))
    a, b, c = (db(power[rows, center+k]) for k in (-1, 0, 1))
    fine = center+np.clip(.5*(a-c)/np.minimum(a-2*b+c, -1.e-5), -.5, .5)
    pitch = 12*np.log2(fine*hz/440)
    half = round(1.45*size/width)
    tone = power[rows[:, None], center[:, None]+np.arange(-half, half+1)].sum(axis=1)
    volume = db(tone)
    total = band.sum(axis=1)
    voiced = ((tone > .28*total) & (volume > ref-35)
              & (center > lo+1) & (center < hi-2))

    # Several consecutive moves distinguish a slide from a jump between
    # two independent notes. Allow a short release before the downbeat.
    for end in range(len(before), len(before)-10, -1):
        for n in (10, 12, 18, 26):
            window = slice(end-n, end)
            if not voiced[window].all():
                continue
            path = pitch[window]
            span = path[-1]-path[0]
            if not 1.55 <= abs(span) <= 10:
                continue
            changes = np.diff(path)*np.sign(span)
            if (abs(changes).sum() < 1.22*abs(span)
                    and changes.max() < .58*abs(span) and (changes > .07).sum() >= 5):
                return "rise" if span > 0 else "dive"

    # A ringing note can remain traceable after another instrument has
    # overtaken most of its energy. Require prominence before that fade.
    audible = (tone > .12*total) & (volume > ref-40)
    for n in (34, 25, 19, 14, 10, 8):
        notes = pitch[-n:]
        clear = audible[-n:] & (abs(notes-np.median(notes)) < .5)
        if clear.mean() < .82 or clear[-4:].sum() < 3 or (clear & voiced[-n:]).mean() < .55:
            continue
        dynamics = volume[-n:][clear]
        groups = [np.median(chunk) for chunk in np.array_split(dynamics, 3)]
        fall = groups[0]-groups[-1]
        if fall > (4.3 if n >= 14 else 9.) and np.corrcoef(dynamics, np.flatnonzero(clear))[0, 1] < -.73:
            return "ring"
        if n >= 19 and np.ptp(groups) < 4.3 and np.ptp(np.percentile(dynamics, [10, 90])) < 8:
            return "hold"
    return ""


def _consensus(cues):
    """Require repeated support when available, and no contrary contour."""
    heard = [cue for cue in cues if cue is not None]
    kinds = {cue for cue in heard if cue}
    if len(kinds) != 1:
        return ""
    choice = kinds.pop()
    count = heard.count(choice)
    return choice if count >= min(2, len(cues)) and count*2 > len(heard) else ""


def measure(mono, clock, shape, rate=22050):
    """Summarize clear returns into one optional guide cue."""
    import numpy as np
    if not isinstance(clock, dict) or not isinstance(shape, dict):
        return ""
    bpm, offset = clock.get("bpm"), clock.get("offset")
    sections = shape.get("sections")
    if not (isinstance(sections, (tuple, list)) and 0 < len(sections) <= 256
            and isinstance(rate, (int, float)) and 8000 <= rate <= 48000
            and isinstance(bpm, (int, float)) and 55 <= bpm <= 210
            and isinstance(offset, (int, float)) and 0 <= offset <= 240/bpm):
        return ""
    x = np.asarray(mono)
    if x.ndim != 1 or x.dtype.kind not in "fi":
        return ""
    starts = []
    for section in sections:
        if not isinstance(section, (list, tuple)) or len(section) != 4:
            return ""
        start, length, role, _ = section
        if (role == 2 and type(start) is int and 1 <= start < 256 and
                type(length) is int and length >= 2 and start not in starts):
            starts.append(start)
    beat = 60*rate/bpm
    cues = [_contour(x, rate, offset*rate+4*beat*bar, beat) for bar in starts[:12]]
    return _consensus(cues)
