"""Estimate a constant 4/4 clock for a new import from broad-band energies.

Use the low, mid and high log magnitudes from reference._band_flux. The
phase belongs to the STFT attack peaks, not to sample slicing. An unknown
clock returns None so callers can fall back to their regular analysis.
"""
from __future__ import annotations

import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d


def _onsets(energy, fps):
    # Compare an attack with its immediate past. An already ringing sub
    # under a snare must not nominate a second kick.
    gap = max(2, round(fps*.045))
    base = np.pad(uniform_filter1d(energy, gap, mode="nearest"), (gap, 0))[:len(energy)]
    fast = np.diff(energy,prepend=energy[0])
    peaks = np.maximum(0, fast + .24*(energy-base))
    top = np.percentile(peaks, 99.4)
    return np.clip(peaks/max(top, 1e-6), 0, 1.5)


def _periodicity(voices, fps):
    # Weight the return of four and eight beats. In rap a single lag
    # frequently follows a three-stroke figure instead of the measure.
    length = len(voices[0])
    out = np.zeros(length)
    for x, w in zip(voices, (.4, .4, .2)):
        y = x - uniform_filter1d(x, max(2, int(fps*.5)))
        ac = signal.correlate(y, y, mode="full", method="fft")[length-1:]
        out += w*ac/(ac[0]+1e-9)
    grid = np.arange(58., 188., .05)
    frame = 60*fps/grid
    scores = np.zeros_like(grid)
    samples = np.arange(length)
    for k, w in zip((1, 2, 3, 4, 6, 8, 12, 16), (.85, .95, .38, 1., .45, .9, .5, .8)):
        scores += w*np.interp(frame*k, samples, out, right=0)
    return grid, scores


def _refine(voices, fps, guess):
    # Tighten the lag fit using phase coherence across the whole song.
    # A .1 BPM drift alone shifts the grid by more than one sixteenth
    # in three minutes. The strongest subdivision stays measurable under
    # syncopation and half-time backbeats.
    x = sum(voices)
    idx = np.flatnonzero(x > .24)
    time = idx * (2j*np.pi/(15*fps))
    weights = x[idx]

    def phase(bpm):
        return np.sum(np.exp(time*bpm)*weights)

    freq = np.arange(guess-.22, guess+.23, .02)
    val = [abs(phase(v)) for v in freq]
    i = int(np.argmax(val))
    bpm = freq[i]
    if 0 < i < len(freq)-1:
        a, b, c = val[i-1:i+2]
        bpm += .01*(a-c)/(a-2*b+c+1e-12)
    if abs(bpm-round(2*bpm)/2) < .012:
        bpm = round(2*bpm)/2
    z = phase(bpm)
    offset = np.angle(z)/(2*np.pi) * 15/bpm
    # A stable loop followed by a tempo change can have a high global
    # score. Confirm its subdivision phase in the other active thirds.
    if len(x) >= 45*fps and len(idx):
        thirds = np.minimum(2, 3*idx//len(x))
        for section in range(3):
            part = thirds == section
            mass = weights[part].sum()
            if mass < .18*weights.sum():
                continue
            local = np.sum(np.exp(time[part]*bpm)*weights[part])
            if abs(local) < .12*mass or abs(np.angle(local*np.conj(z))) > 1.75:
                return bpm, offset, 0.
    return bpm, offset, abs(z)/(weights.sum()+1e-9)


def _fold(v, fps, minimum, step, offset, bars):
    j = signal.find_peaks(v, height=.20, distance=max(1, round(minimum*fps)))[0]
    u = (j/fps-offset)/step
    pos = np.rint(u).astype(int)
    strength = np.clip((v[j]-.20)/.67, 0, 1)**1.3
    strength *= np.clip((.5-np.abs(u-pos))/.23, 0, 1)
    return np.bincount(pos%16, weights=strength, minlength=16) / bars


def _pattern(voices, fps, bpm, offset):
    step = 15/bpm
    bars = len(voices[0])/(fps*step*16)
    k, m, h = [_fold(x, fps, d, step, offset, bars)
               for x, d in zip(voices, (.09, .10, .044))]
    # Broad, noisy attacks favor a backbeat. Ignore ringing bass under a
    # short high or mid transient. Count hats between the strong accents.
    hand = np.maximum(0, np.minimum(m, h+.13) - .67*k)
    sh = np.maximum(0, h-.48*m)

    def score(i, half):
        x, y = (i+4)%16, (i+12)%16
        back = hand[(i+8)%16] if half else min(hand[x], hand[y])+.48*max(hand[x], hand[y])
        preference = .14 if half == (bpm >= 115) else 0.
        return (back + .50*k[i] + .05*sh[i%2::2].sum() + preference
                + (.19 if i == 0 else .025 if i%4 == 0 else 0))

    _, rot, half = max((score(i, half), i, half) for i in range(16) for half in (True, False))
    back = (8,) if half else (4, 12)
    kick, snare, hat = (np.roll(x, -rot) for x in (k, hand, sh))
    # These are likelihoods for interpolation with the genre template.
    # A snare accent should not turn into four independent backbeats.
    sn = np.minimum(.14, .24*snare)
    for pos in back:
        sn[pos] = min(1., 1.6*snare[pos])
    grids = dict(kick=kick, snare=sn, hat=hat)
    for name, row in grids.items():
        grids[name] = np.clip(row, 0, 1).round(3).tolist()
    grids["clap"] = [0.]*16
    return rot, half, grids


def _feel(high, fps, bpm, offset):
    # Compare offbeat hats with the same hand's strong strokes. Counting
    # only the late even strokes gives even a straight song positive swing.
    peaks = signal.find_peaks(high, height=.20, distance=max(1, round(.045*fps)))[0]
    pos = (peaks/fps-offset)*bpm/15
    error = pos - np.rint(pos)
    early = error[np.rint(pos)%2 == 0]
    late = error[np.rint(pos)%2 != 0]
    swing = 0.
    if len(early) > 8 and len(late) > max(8, len(early)//14):
        gap = np.median(late)-np.median(early)
        if gap > .055 and np.median(abs(late-np.median(late))) < .13:
            swing = min(.45, float(gap))
    return round(swing, 3), round(float(len(peaks)*240*fps/(bpm*len(high))), 1)


def estimate(low, mid, high, fps):
    """Return a compact, independent clock or None for uncertain material."""
    if not 30 <= fps <= 300 or not fps*15 <= len(low) <= fps*900:
        return
    bands = [np.asarray(row, dtype=np.float32) for row in (low, mid, high)]
    if any(x.shape != (len(low),) or not np.isfinite(x).all() for x in bands):
        return
    if np.percentile(bands[1], 98) < .01:
        return
    voices = [_onsets(x, fps) for x in bands]
    grid, scores = _periodicity(voices, fps)
    if scores.max() < .9:
        return
    new, offset, conf = _refine(voices, fps, grid[scores.argmax()])
    if conf < .28:
        return
    # Resolve the equivalent tempo with the actual backbeat. Sparse
    # hats alone are a poor distinction between R&B and half-time trap.
    if new < 80:
        _, half, fast = _pattern(voices, fps, new*2, offset)
        if half and fast["snare"][8] >= .5:
            new *= 2
    rot, half, grids = _pattern(voices, fps, new, offset)
    back = grids["snare"]
    if (max(back) < .26 or sum(grids["kick"]) < .5
            or np.count_nonzero(voices[0] > .4) < 8):
        return
    offset += rot*15/new
    if offset < -.02:
        offset += 240/new
    offset = max(0., float(offset))
    swing, density = _feel(voices[2], fps, new, offset)
    bars = int(((len(low)-1)/fps-offset)*new/240+.12)
    return dict(bpm=round(float(new), 3), offset=round(offset, 4), grids=grids, half=half,
                strength=round(float(conf), 3), swing=swing, hat_density=density, n_bars=bars)


def classify(features, clock, original):
    """Keep a strong half-time backbeat even outside a kit's default BPM."""
    style, scores = original(features)
    if not clock or not clock["half"] or clock["strength"] < .4:
        return style, scores
    sn = clock["grids"]["snare"]
    if sn[8] < .48 or sn[8] <= 3*max(sn[4], sn[12]):
        return style, scores
    # The old classifier can rank two-and-four presets higher solely
    # because of tempo. They would force two extra snares into every bar.
    if style not in ("trap", "melodic_trap", "drill", "rage", "detroit", "phonk", "pluggnb"):
        # Re-score with the same onset evidence at a neutral trap tempo
        # to avoid imposing both the two-and-four and half-time backbeats.
        # Preserve the measured BPM in the returned reference.
        style, scores = original(dict(features, bpm=135.))
    # A close kick-grid similarity alone is weak evidence to select a
    # distorted 808 and aggressive kit. Prefer a neutral trap player when
    # their scores are within a tenth and the part is relatively sparse.
    if style == "rage" and sum(clock["grids"]["kick"]) < 3.25:
        scores["rage"] = round(scores["rage"]-.10, 3)
        style = max(scores, key=scores.get)
    return style, scores
