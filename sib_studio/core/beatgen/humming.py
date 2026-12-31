"""Offline pitch and phrasing for a single hummed or sung line, in recording time."""
from __future__ import annotations

from math import gcd

import numpy as np
from scipy import fft, signal
from scipy.ndimage import median_filter

from .sketching import mono_input


_RATE = 12000
_HOP = 120                         # 10 ms between readings
_WINDOW = 600                      # 50 ms, including three periods at low C
_MIN = 7                           # shortest stable note in frames
_MAX_SECONDS = 36


def _track(x):
    """Find the shortest strongly repeating period in each centered frame."""
    pad = np.pad(x, _WINDOW // 2)
    frames = np.lib.stride_tricks.sliding_window_view(pad, _WINDOW)[:: _HOP]
    mid = _WINDOW // 2
    level = np.sqrt(np.mean(frames[:, mid-_HOP:mid+_HOP] ** 2, axis=1))
    midi = np.zeros(len(frames))
    confidence = np.zeros(len(frames))
    # Normalize by the energy on both sides of each lag. The unwindowed
    # overlap avoids a bias toward shorter periods on low voices.
    lags = np.arange(191)
    for start in range(0, len(frames), 256):
        batch = frames[start:start+256]
        spectrum = fft.rfft(batch, 1024, axis=1)
        corr = fft.irfft(np.abs(spectrum) ** 2, axis=1)[:, :len(lags)]
        energy = np.pad(np.cumsum(batch ** 2, axis=1), ((0, 0), (1, 0)))
        denom = energy[:, _WINDOW-lags] + energy[:, -1:] - energy[:, lags]
        score = 2 * corr / np.maximum(denom, 1e-12)
        left, middle, right = score[:, :-2], score[:, 1:-1], score[:, 2:]
        peaks = (middle > left) & (middle >= right) & (middle > .64)
        # Compare interpolated peak heights too. At high pitches a half-sample
        # error can otherwise make the second period look more plausible.
        height = middle + (right-left)**2 / np.maximum(8*(2*middle-left-right), 1e-8)
        # Prefer the first peak close to the best match. A much better
        # second peak indicates a strong overtone over a softer fundamental.
        best = np.max(np.where(peaks, height, 0.), axis=1)
        candidates = peaks & (height >= best[:, None] - .045)
        lag = np.argmax(candidates, axis=1) + 1
        row = np.arange(len(batch))
        a, b, c = (score[row, lag+j] for j in (-1, 0, 1))
        period = lag + .5 * np.clip((c-a) / np.maximum(2*b-a-c, 1e-9), -1, 1)
        pitch = 69 + 12 * np.log2((_RATE / 440) / period)
        valid = (best > 0) & (pitch >= 35.25) & (pitch <= 83.75)
        midi[start+row[valid]] = pitch[valid]
        confidence[start+row[valid]] = b[valid]
    return midi, confidence, level


def _runs(mask):
    boundaries = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return zip(boundaries[::2], boundaries[1::2])


def _split(pitch, level):
    """Find sustained pitch changes and re-attacks within one voiced phrase."""
    smooth = median_filter(pitch, 5, mode="reflect")
    # Compare successive windows roughly a vibrato cycle long. A quick
    # slide produces one change at its center.
    size = len(pitch)
    points = np.arange(size + 1)
    sums = np.r_[0., np.cumsum(smooth)]
    left, right = np.maximum(0, points-14), np.minimum(size, points+14)
    before = (sums[points] - sums[left]) / np.maximum(1, points-left)
    after = (sums[right] - sums[points]) / np.maximum(1, right-points)
    change = np.abs(after-before)
    change[:_MIN] = change[size-_MIN+1:] = 0
    steps = signal.find_peaks(change, height=.73, distance=_MIN, prominence=.15)[0]
    # A short dip between two hummed syllables can remain periodic even
    # through the gap. Require recovery on both sides, not just a fade.
    dips = signal.find_peaks(-20*np.log10(np.maximum(level, 1e-9)),
                             prominence=8, distance=_MIN, wlen=17)[0]
    cuts = [0, size]
    for point in [*dips, *steps]:
        if all(abs(point-k) >= _MIN for k in cuts):
            cuts.append(point)
    cuts.sort()
    # A turn or a brief octave error can propose two cuts for one change.
    # Keep a repeated pitch only when there was a physical re-attack.
    def center(a, b):
        values = smooth[a+1:b-1]
        middle = np.median(values)
        return float(np.mean(np.clip(values, middle-.5, middle+.5)))

    a, b = cuts[:2]
    for stop in cuts[2:]:
        # A partial vibrato cycle at either edge can imitate a short step.
        threshold = 1.05 if min(b-a, stop-b) < 10 else .72
        if b in dips or abs(center(a, b)-center(b, stop)) >= threshold:
            yield a, b, center(a, b)
            a = b
        b = stop
    yield a, b, center(a, b)


def detect(audio, sr) -> list[tuple[float, float, int, int]]:
    """Return (onset seconds, duration seconds, MIDI pitch, velocity) for up to 36 s.

    Time zero is the beginning of the input. Silence and unpitched sounds
    produce no events. The caller owns any grid, tempo or key constraints.
    """
    sr = int(sr)
    data = np.asarray(audio)
    if not 4000 <= sr <= 384000 or data.ndim not in (1, 2) or data.size == 0:
        return []
    data = data[:sr*_MAX_SECONDS]
    if len(data) < .07 * sr:
        return []
    seconds = len(data) / sr
    x = np.nan_to_num(data.astype(np.float32), copy=False, posinf=0., neginf=0.)
    if x.ndim == 2:
        x = mono_input(x)
    x -= x.mean()
    if np.max(np.abs(x)) < 1e-5:
        return []
    if sr != _RATE:
        # Avoid enormous polyphase filters for unusual capture rates.
        if sr // gcd(sr, _RATE) > 1000:
            x = signal.resample(x, round(seconds*_RATE))
        else:
            x = signal.resample_poly(x, _RATE, sr)
    filt = signal.butter(3, (62, 1800), fs=_RATE, btype="bandpass", output="sos")
    x = signal.sosfilt(filt, x).astype(np.float32)
    midi, confidence, level = _track(x)
    reference = max(1e-5, float(np.percentile(level, 95)), float(level.max()) * .2)
    voiced = (midi > 0) & (level > max(1e-5, .03 * reference))
    # Bridge up to 30 ms of ambiguous pitch during a connected interval,
    # but keep genuine breath gaps and separate attacks on the same pitch.
    for a, b in _runs(~voiced):
        if a and b < len(midi) and b-a <= 3 and level[a:b].min() > .2*min(level[a-1], level[b]):
            midi[a:b] = np.linspace(midi[a-1], midi[b], b-a+2)[1:-1]
            voiced[a:b] = True
    notes = []
    for start, end in _runs(voiced):
        if end-start < _MIN:
            continue
        for a, b, center in _split(midi[start:end], level[start:end]):
            lo, hi = start+a, start+b
            if np.median(confidence[lo:hi]) < .72:
                continue
            strength = float(np.percentile(level[lo:hi], 75))
            velocity = int(np.clip(round(101 + 38*np.log10(strength/reference)), 32, 120))
            t = float(lo) / 100
            duration = round(min(seconds, float(hi)/100) - t, 6)
            notes.append((t, duration, center, velocity))
    # Estimate a shared tuning offset only for consistent, multi-note lines.
    # Each note gets one vote so a long final note cannot set the tuning.
    tuning = 0.
    if len(notes) >= 3:
        phase = np.mean(np.exp(2j * np.pi * np.array([n[2] for n in notes])))
        offset = np.angle(phase) / (2 * np.pi)
        if abs(phase) > .65 and abs(offset) < .43:
            tuning = offset
    return [(t, d, max(36, min(83, int(round(pitch-tuning)))), v) for t, d, pitch, v in notes]
