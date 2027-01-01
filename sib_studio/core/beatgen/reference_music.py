"""Musical observations from a local guide, independent of the drum clock.

Keep harmonic pace, accent shape and broad playing characteristics.
Neither the original notes nor the original recording travel with a study.
"""
from __future__ import annotations

import numpy as np
from scipy import fft, signal

from .. import analysis

_RATE = 5512.5
_SIZE = 2048


def _spectra(samples, centers, width, size):
    window = np.hanning(width).astype(np.float32)
    offsets = np.arange(width)-width//2
    for i in range(0, len(centers), 128):
        at = np.clip(centers[i:i+128, None]+offsets, 0, len(samples)-1)
        yield np.abs(fft.rfft(samples[at]*window, n=size))


def _pitches(samples, grid, tuning):
    """Estimate the pitch of spectral peaks, taking out their broadband floor."""
    width = 1850
    scale = _RATE/_SIZE
    lo, hi = round(32/scale), round(1700/scale)
    key = np.zeros((len(grid), 12), np.float32)
    bass = np.zeros_like(key)
    for block, mag in enumerate(_spectra(samples, grid, width, _SIZE)):
        # Three-bin log interpolation is important for the bass. On a raw
        # bin index a G1 and a neighboring semitone can be indistinguishable.
        mid = mag[:, lo:hi]
        keep = ((mid >= mag[:, lo-1:hi-1]) & (mid > mag[:, lo+1:hi+1]) &
                (mid > .018*mid.max(axis=1, keepdims=True)))
        t, k = np.nonzero(keep)
        if not len(t):
            continue
        k += lo
        peak = mag[t, k]
        a, b, c = np.log(mag[t, k-1]+1e-8), np.log(peak+1e-8), np.log(mag[t, k+1]+1e-8)
        pos = k + np.clip(.5*(a-c)/np.minimum(a+c-2*b, -1.e-8), -.5, .5)
        hz = pos*scale
        midi = 69 + 12*np.log2(hz/440)-tuning/100.
        near = np.rint(midi)
        weight = np.maximum(.05, 1-2*abs(midi-near))
        power = peak**.72*weight**.7
        pc = near.astype(int) % 12
        np.add.at(key, (block*128+t, pc), power*(hz >= 94))
        np.add.at(bass, (block*128+t, pc), power*(hz <= 126))
    return key, bass


def _normalize(x):
    return x/np.maximum(1.e-9, np.linalg.norm(x, axis=-1, keepdims=True))


def _key(frames, lows):
    """Favor a sounded third over pure root energy in a repeating bass riff."""
    a, b = _normalize(frames), _normalize(lows)
    weights = np.linalg.norm(frames, axis=1)
    reliable = weights > .2*np.median(weights)
    if np.count_nonzero(reliable) < 24:
        return
    top = a[reliable].mean(axis=0)
    bottom = b[reliable].mean(axis=0)
    if not max(top) > 1.38*top.mean():
        return
    blend = top + .21*bottom
    profile = _normalize(blend-blend.mean())
    trials = []
    for mode, template in (("Major", analysis.KK_MAJOR), ("Minor", analysis.KK_MINOR)):
        minor = mode == "Minor"
        intervals = [0, 2, 3, 5, 7, 8, 10] if minor else [0, 2, 4, 5, 7, 9, 11]
        tones = np.array(template, dtype=float)
        tones = _normalize(tones-tones.mean())
        for root in range(12):
            triad = np.roll(top, -root)
            coverage = triad[intervals].sum()/max(1.e-6, triad.sum())
            third = triad[3 if minor else 4]-triad[4 if minor else 3]
            cost = float(profile @ np.roll(tones, root)) + .85*coverage + .24*third
            trials.append((cost, root, mode))
    trials.sort(reverse=True)
    best, runner = trials[:2]
    return best[1], best[2], round(float(best[0]-runner[0]), 3), a


def _strikes(mag):
    """Measure brief upper-register attacks. Each grid slot has a before and after frame."""
    from scipy.ndimage import uniform_filter1d

    bin_hz = _RATE/1024.
    lo, hi = round(178/bin_hz), round(1360/bin_hz)
    # Take narrow peaks away from the broad clap and leading edge of the kick.
    band = mag[:, :hi+14]
    peaks = np.maximum(0., band - 1.7*uniform_filter1d(band, 17, axis=1))[:, lo:hi]
    rise = np.maximum(0., peaks[1:-2:2]-.96*peaks[:-2:2])
    power = np.sum(rise**2, axis=1)
    pos = np.argmax(rise, axis=1)
    i = np.arange(len(pos))
    peak = rise[i, pos]
    # A strong lower peak might make this one an overtone. Compare the
    # upper attack with how much of it remains one sixteenth later.
    lower = np.sum(rise**2 * (np.arange(lo, hi) < .72*(pos[:, None]+lo)), axis=1)
    after = np.maximum.reduce([peaks[3::2][i, np.clip(pos+j, 0, hi-lo-1)] for j in (-1, 0, 1)])
    high = (peak**2 > .08*power) & (lower < .16*power) & ((pos+lo)*bin_hz >= 370.)
    brief = after < .56*peaks[1:-2:2][i, pos]
    return power, high & brief, pos+lo


def _upper_touch(blocks):
    if not blocks:
        return False
    power, strikes, bins = (np.concatenate(rows) for rows in zip(*blocks))
    if len(power) < 32:
        return False
    strong = power > max(1.e-8, .5*np.percentile(power, 90))
    heard = strikes & strong
    # Require many strikes above B4. Allow the answering tone to sit
    # below this line, so a call played across the split still counts.
    top = heard & (bins >= 494.*1024./_RATE)
    if top.sum() < max(10, .30*strong.sum()):
        return False
    # A single tuned rim shot or click cannot teach a melodic register.
    steps = np.log2(bins[heard])*12.
    return bool(np.percentile(steps, 90)-np.percentile(steps, 10) > 1.7)


def _touch(samples, centers, step, *, upper=None):
    """Pitched changes just after each beat, ignoring most sub and cymbal energy."""
    width = min(620, round(.75*step))
    f = np.arange(513)*(_RATE/1024)
    values = []
    positions = np.stack((centers-round(.28*step), centers+round(.35*step)), axis=1).ravel()
    previous = None
    for mag in _spectra(samples, positions, width, 1024):
        if upper is not None:
            # Reuse these transforms. Carry the last grid slot across the join.
            upper.append(_strikes(np.vstack((previous, mag)) if previous is not None else mag))
            previous = mag[-2:].copy()
        pitch = mag[:, (f >= 147) & (f < 1420)]
        # A snare raises the local floor. Remove it before measuring change.
        center = np.maximum(0, pitch-1.35*pitch.mean(axis=1, keepdims=True))
        gain = np.maximum(0, center[1::2]-center[::2])
        values.append(np.sqrt((gain*gain).sum(axis=1)))
    return np.concatenate(values).reshape(-1, 16)


def _rhythm(strength, bars):
    """Fold recurring rhythmic emphasis on two bars, not isolated source hits."""
    count = len(bars)//2
    energy = strength[:2*count].reshape(count, 32)
    normalized = _normalize(energy)
    # Listen first where the band is exposed. A consistency weight keeps
    # a loud original attack or a cymbal fill from steering the whole result.
    hands = np.array([row[1] for row in bars[:count*2]]).reshape(count, 2).mean(axis=1)
    weight = np.where(hands < 3, 3., np.where(hands < 5, 1.5, .6))
    support = np.average(normalized, axis=0, weights=weight)
    norm = support/(np.max(support)+1e-6)
    if max(support) < .17 or float(norm.mean()) > .78:
        return []
    order = sorted(range(32), key=lambda i: (-norm[i], i))
    pattern = [0]*32
    for i in order:
        if norm[i] < .42 or sum(v > 0 for v in pattern) >= 12:
            break
        if pattern[(i+1)%32] or pattern[i-1]:
            continue
        pattern[i] = 3 if norm[i] > .76 else 2 if norm[i] > .58 else 1
    return pattern


def low_gestures(bass):
    """Estimate held sub tones, repeated roots and changes inside a bar.

    A kick can register as a pitched note. Count a new bass tone only if
    the peak survives a second reading. Isolated attacks can affect the
    length estimate but never establish a melody on their own.
    """
    if len(bass) < 64 or len(bass)%8:
        return
    peak = bass.max(axis=1)
    top = np.percentile(peak, 94)
    if top < 1.e-4:
        return
    clear = (peak > top*.21) & (peak > .36*bass.sum(axis=1))
    pitch = bass.argmax(axis=1)
    same = clear[1:] & clear[:-1] & (pitch[1:] == pitch[:-1])
    held = (np.r_[same, False] | np.r_[False, same]).reshape(-1, 8)
    bars = held.sum(axis=1) >= 2
    if np.count_nonzero(bars) < max(5, len(bars)*.23):
        return
    notes = pitch.reshape(-1, 8)[bars]
    mask = held[bars]
    first = notes[np.arange(len(mask)), mask.argmax(axis=1)]
    changes = np.mean(((notes != first[:, None]) & mask).any(axis=1))
    repeats = np.mean(first[1:] == first[:-1])
    # A pitch bend or a ringing kick over the bass can hide its fundamental.
    # Measure how much of an active bar still has low energy, independently
    # of the pitch test. Keep at least two sustained observations per bar.
    levels = bass.sum(axis=1).reshape(-1, 8)
    strong = np.percentile(levels, 95)
    active = levels.max(axis=1) > strong*.54
    length = int(mask.mean() >= .45)+int(mask.mean() >= .62)
    if (np.any(active) and np.mean(levels[active] > .23*strong) >= .775
            and np.mean(mask) >= .38):
        length = 2
    # Only three coarse observations travel with a study, never the notes.
    return [int(changes >= .09)+int(changes >= .21)+int(changes >= .36),
            length,
            int(repeats >= .30)+int(repeats >= .67)]


def analyse(mono, clock, shape, tuning, *, returns=None, performance=None):
    """Return a key suggestion, confidence margin and small performance guide."""
    count = len(shape["bars"])
    if not 8 <= count <= 256:
        return
    if performance is not None:
        from . import reference_entry
        if entry := reference_entry.measure(mono, clock, shape):
            performance["entry"] = entry
    samples = signal.resample_poly(mono, 1, 4)
    step = 15/clock["bpm"]*_RATE
    times = clock["offset"]*_RATE + np.arange(16*count)*step
    times[1::2] += step*clock.get("swing", 0.)
    if returns is not None:
        from . import reference_recall
        returns.extend(reference_recall.hear(samples, times, step, shape))
    key, bass = _pitches(samples, np.rint(times[::2]+.78*step).astype(int), tuning)
    result = _key(key, bass)
    if not result:
        return
    root, mode, certainty, pc = result
    # Compare the same point in the phrase one, two and four bars later.
    # Stable harmony under a busy rhythmic cell should stay stable.
    harmonic = _normalize(pc.reshape(count, 8, 12).mean(axis=1))
    match = [float(np.median(np.sum(harmonic[:-n]*harmonic[n:], axis=1))) for n in (1, 2, 4)]
    if match[2] > max(.85, match[1]+.085):
        pace = "journey"
    elif match[0] >= .91 and max(match)-match[0] < .063:
        pace = "pedal"
    else:
        pace = "pair" if match[1] >= max(.79, match[0]+.045) else "journey"
    upper = [] if performance is not None else None
    strength = _touch(samples, np.rint(times).astype(int), step, upper=upper)
    if performance is not None and _upper_touch(upper):
        performance["upper_touch"] = True
    contour = _rhythm(strength, shape["bars"])
    music = dict(pace=pace, accents=contour)
    if low := low_gestures(bass):
        music["low"] = low
    return root, mode, certainty, music, match
