"""Small, anonymous attack and release measurements from a full mix.

Score a few windows at repeated backbeats, kicks and offbeats. Measure the
additional energy over the local bed, not the whole song's bright/dark EQ.
Never save windows, waveforms, spectral frames or the recording's level.
"""
from __future__ import annotations

import numpy as np
from scipy import fft

RATE = 22050
_WIDTH = 512
# Spectrum on the low thump, head, hand, wire and cymbal.
_BANDS = (38, 171, 520, 1350, 4850, 10400)


def _db(a, b):
    return 10.*np.log10(np.maximum(1.e-10, a)/np.maximum(1.e-10, b))


def _views(mono, centers):
    """A few megabytes even on a long phone import."""
    window = np.hanning(_WIDTH).astype(np.float32)
    edge = np.searchsorted(fft.rfftfreq(_WIDTH, 1./RATE), _BANDS)
    # 11.6 ms apart, from just before an attack through its release.
    indices = np.arange(-8, 13)*256
    offset = np.arange(_WIDTH)-_WIDTH//2
    rows = np.empty((len(centers), len(indices), len(edge)-1), np.float32)
    for i in range(0, len(centers), 24):
        ix = centers[i:i+24, None, None] + indices[None, :, None] + offset
        frame = mono[ix]*window
        power = np.abs(fft.rfft(frame, axis=-1))**2
        for j, (lo, hi) in enumerate(zip(edge, edge[1:])):
            rows[i:i+len(frame), :, j] = power[:, :, lo:hi].sum(axis=2)
    return rows


def _profile(mono, clock, spots, voice):
    if not spots:
        return
    n = min(256, clock["n_bars"])
    step = RATE*15/clock["bpm"]
    moments = np.array(spots, dtype=float)
    moments += (moments % 2)*clock.get("swing", 0.)
    centers = np.rint(RATE*clock["offset"] + (16*np.arange(n)[:, None]+moments)*step).astype(int).ravel()
    centers = centers[(centers >= RATE*.12) & (centers < len(mono)-RATE*.17)]
    if len(centers) < 6:
        return
    if len(centers) > 192:
        centers = centers[np.linspace(0, len(centers)-1, 192, dtype=int)]
    field = _views(mono, centers)
    baseline = np.median(field[:, :5, :], axis=1)
    clear = np.maximum(0., field-baseline[:, None, :])
    bands = slice(0, 1) if voice == "kick" else slice(2, 5) if voice == "hand" else slice(4, 5)
    hit = clear[:, 5:13, bands].sum(axis=2)
    peak = hit.max(axis=1)
    which = np.flatnonzero((peak > max(1.e-6, .13*np.percentile(peak, 93))) &
                           (peak > 1.8*baseline[:, bands].sum(axis=1)))
    if len(which) < 5:
        return
    pos = 5+hit[which].argmax(axis=1)
    main = clear[which[:, None], pos[:, None]+np.arange(-1, 3)]
    body = main.mean(axis=1)
    if voice == "hat":
        # Avoid a misclassified loud cymbal crash or an uncovered consonant.
        ratio = _db(body[:, 4], body[:, 3])
        return [float(np.median(ratio))]
    after = clear[which[:, None], pos[:, None]+np.arange(5, 9)]
    release = _db(after[:, :, bands].mean(axis=(1, 2)), main[:, :, bands].mean(axis=(1, 2)))
    if voice == "kick":
        # Compare against the head rather than simultaneous hats.
        tone = _db(body[:, 1], body[:, 0])
        return [float(np.median(v)) for v in (tone, release)]
    chest = _db(body[:, 1]+body[:, 2], body[:, 3])
    wire = _db(body[:, 4], body[:, 3])
    return [float(np.median(v)) for v in (chest, wire, release)]


def measure(mono, clock):
    """Estimate relative spectral shape. Drums are still in the mix."""
    if (not clock or not 8 <= clock.get("n_bars", 0) <= 256 or mono.ndim != 1
            or not 40 <= clock.get("bpm", 0) <= 220 or len(mono) < RATE*10):
        return
    grid = clock["grids"]
    hand = (8,) if clock["half"] else (4, 12)
    low, top = grid["kick"], grid["hat"]
    feet = sorted((i for i in range(16) if i not in hand and low[i] >= .12),
                  key=lambda i: -low[i])[:3]
    hats = sorted((i for i in range(16) if i not in hand and i not in feet and top[i] >= .08),
                  key=lambda i: low[i]-.6*top[i])[:4]
    result = {}
    for name, idx in (("kick", feet), ("hand", hand), ("hat", hats)):
        values = _profile(mono, clock, idx, name)
        if values and all(np.isfinite(values)):
            result[name] = [round(max(-36., min(30., v)), 1) for v in values]
    return result or None
