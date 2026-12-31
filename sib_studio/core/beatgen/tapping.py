"""Offline onset times and drum voices for a short microphone performance."""
from __future__ import annotations

import numpy as np
from scipy import fft, ndimage, signal

from .sketching import mono_input


_RATE = 16000
_HOP = 64                  # 4 ms
_WINDOW = 256              # 16 ms


def _levels(x, sr):
    """RMS in four bands, centered on the original recording clock."""
    if sr != _RATE:
        x = signal.resample_poly(x, _RATE, sr)
    sos = signal.butter(2, 48, "highpass", fs=_RATE, output="sos")
    x = signal.sosfilt(sos.astype(np.float32), x)
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(x, _WINDOW//2), _WINDOW)[::_HOP]
    window = np.hanning(_WINDOW).astype(np.float32)
    window *= np.sqrt(2 / (_WINDOW * np.sum(window**2)))
    # Preserve some useful sibilant bandwidth on lower-rate mic inputs.
    top = min(3500, sr*.33)
    edges = np.rint(np.array([375, 1000, top])*_WINDOW/_RATE).astype(int)
    levels = np.empty((len(frames), 4), np.float32)
    for start in range(0, len(frames), 1024):
        spectrum = np.abs(fft.rfft(frames[start:start+1024]*window))
        np.square(spectrum, out=spectrum)
        levels[start:start+len(spectrum)] = np.sqrt(np.add.reduceat(spectrum, [0, *edges], axis=1))
    return levels


def _voice(profile, low_cut):
    """Distinguish a low voiced pop, a noisy midrange snap and a hiss."""
    low, body, _, air = profile
    if low > low_cut or (low+body > .63 and low > .04 and air < .21):
        return "kick"
    if air > .6 and low+body < .075:
        return "hat"
    return "snare"


def detect(audio, sr, *, beatbox=True):
    """Return (seconds from recording start, voice, MIDI velocity) for each hit.

    Accept mono audio, or sample-major microphone channels. A single tap
    lane preserves the player's timing and dynamics without inferring tempo.
    """
    x = np.asarray(audio, dtype=np.float32)
    if x.ndim == 2 and x.shape[1]:
        x = mono_input(x)
    if (x.ndim != 1 or not sr or not 4000 <= sr <= 384000 or
            len(x) < .025*sr or not np.isfinite(x).all()):
        return []
    x = x - np.float32(np.mean(x, dtype=np.float64))
    peak = np.max(np.abs(x))
    if peak < 1e-5:
        return []
    bands = _levels(x/peak, int(sr))
    rms = np.linalg.norm(bands, axis=1)
    # Compare each band with the room and with the preceding 16-40 ms.
    # A quiet hiss can emerge over a low drum's decay in another band.
    floor = ndimage.percentile_filter(bands, 25, size=(101,1))
    prior = np.zeros_like(bands)
    prior[7:] = ndimage.maximum_filter1d(bands, 7, axis=0)[:-7]
    rise = bands - np.maximum(3.6*floor, 1.65*prior)
    score = np.maximum(0, rise).sum(axis=1)
    threshold = max(.002, .021*float(score.max()))
    # Padding admits a strike right at record start or at the final frame.
    peaks = signal.find_peaks(np.pad(score, 1), height=threshold, distance=12)[0]-1
    hits = []
    for i in peaks:
        # A sudden cutoff also spreads energy into previously quiet bands.
        # Ignore that short edge when the envelope falls on both sides.
        if 3 <= i < len(rms)-3 and rms[i-3] > rms[i] > 2*rms[i+3]:
            continue
        # Window padding can spread a steady room tone into other bands
        # at either edge. Require an actual change in total level there.
        if i < 4 or i >= len(bands)-4:
            region = rms[max(0, i-24):i+25]
            if rms[i] < 1.6*np.median(region):
                continue
        # Backtrack the fastest rise to the leading edge, not the loudest
        # part of the syllable. No trimming of leading silence.
        band = int(rise[i].argmax())
        edge = max(prior[i,band]*1.2, bands[i,band]*.2)
        j = i
        while j > max(0, i-6) and bands[j-1,band] > edge:
            j -= 1
        t = float(j*_HOP/_RATE)
        if t >= len(x)/sr:
            continue
        # Integrate 52 ms of body, discounting sound already present before
        # the hit. A short burst at the start of a kick can be very bright.
        power = np.maximum(0, bands[j:j+13]**2 - prior[i]**2)
        energy = power.sum(axis=0)
        profile = energy / max(1e-12, energy.sum())
        strength = float(np.sqrt(power.sum(axis=1).max()))
        if hits:
            previous_frame, previous, level = hits[-1]
            # Suppress quieter reflections of the same timbre. Preserve
            # quick changes of voice and deliberate repeated taps.
            gap = j-previous_frame
            if gap < 33:
                similar = not beatbox or np.abs(profile-previous).sum() < .65
                if similar and strength < .36*level:
                    continue
                # The vowel of a voiced kick often swells after its pop.
                # Keep the time of the pop, with the color of the whole hit.
                if beatbox and gap < 22 and profile[0]+profile[1] > .5:
                    combined = (level*previous + strength*profile)/(level+strength)
                    hits[-1] = (previous_frame, combined, max(strength, level))
                    continue
                # Demand a valley before counting a repeated strike.
                between = np.maximum(0, bands[previous_frame+3:j+1] - floor[i])
                valley = np.linalg.norm(between, axis=1).min()
                if (similar or profile[0] > .35) and valley > .24*min(level, strength):
                    continue
        hits.append((j, profile, strength))
    if not hits:
        return []
    reference = float(np.percentile([hit[2] for hit in hits], 90))
    # A phone mic can roll away much of the low end. Adapt only when
    # the take contains both a thin hiss and distinct low-frequency pops.
    low_cut = .42
    if beatbox and len(hits) >= 6:
        profiles = np.array([hit[1] for hit in hits])
        quiet, loud = np.percentile(profiles[:,0], (40, 90))
        if loud > max(.012, 6*quiet) and np.percentile(profiles[:,:2].sum(axis=1), 90) < .4:
            low_cut = max(.01, .5*loud)
    return [(float(j*_HOP/_RATE), _voice(profile, low_cut) if beatbox else "kick",
             min(127, round(32 + 80*(strength/reference)**.5)))
            for j, profile, strength in hits]
