"""Find places where the opening two measures return under the band.

The matching lives entirely in memory. Keep only bar numbers, so a new
performance can bring its own opening back on the right occasions.
"""
from __future__ import annotations


def valid(places, count):
    return (isinstance(places, list) and 0 < len(places) <= count//2
            and all(type(x) is int and 2 <= x <= count-2 for x in places)
            and all(b-a >= 2 for a, b in zip(places, places[1:])))


def _entry(shape):
    rows = shape.get("sections") or ()
    return (len(rows) > 1 and rows[0][0] == 0 and rows[0][1] >= 2 and rows[0][2] == 0
            and all(hands < 3 and low < 4 for low, hands, *_ in shape["bars"][:2]))


def matches(features, shape):
    """Compare to the opening on the beat and with its timing rotated.

    A repeated chord, a sustained sample or the same drum mix throughout
    can sound very similar at every displacement. Require both a match
    and a clear improvement when the figure is aligned to the bar.
    """
    import numpy as np
    if not _entry(shape) or len(features) < 6:
        return []
    places = [i for start, n, part, _ in shape["sections"][1:] if part in (1, 2, 3, 4)
              for i in range(start, start+n-1, 2) if 2 <= i <= len(features)-2]
    if not places:
        return []
    take = np.array([0]+places)[:, None]+np.arange(2)
    data = features[take].reshape(len(take), 32, -1)
    norm = np.linalg.norm(data, axis=2, keepdims=True)
    if (norm[0].max() < 1.e-6 or np.sum(norm[0] > norm[0].max()*.09) < 5
            or min(np.max(norm[0, :16]), np.max(norm[0, 16:])) < .09*norm[0].max()):
        return []
    # A lone loud hit should not decide whether the phrase comes back.
    data /= np.maximum(1.e-7, norm+.27*np.median(norm, axis=1, keepdims=True))
    flat = data.reshape(len(data), -1)
    flat /= np.maximum(1.e-7, np.linalg.norm(flat, axis=1, keepdims=True))
    shifts = (0, 1, -1, *range(2, 32, 2))
    model = np.stack([np.roll(data[0], j, axis=0).ravel() for j in shifts])
    score = flat[1:] @ model.T
    best = np.maximum(score[:, 0], .88*np.max(score[:, 1:3], axis=1))
    contrast = best-np.median(score[:, 3:], axis=1)
    keep = ((best >= .53) & (contrast >= .175) | (best >= .80) & (contrast >= .095))
    if keep.sum() < 2 and not np.any((best >= .85) & (contrast >= .25)):
        return []
    return [i for i, yes in zip(places, keep) if yes]


def hear(samples, grid, step, shape):
    """Measure the midrange between note attacks on the existing drum clock."""
    import numpy as np
    from scipy.ndimage import uniform_filter1d
    from . import reference_music as music

    if not _entry(shape):
        return []
    width = min(760, round(.95*step))
    hz = music._RATE/1024
    lo, hi = round(174/hz), round(1850/hz)
    positions = np.rint(grid+.54*step).astype(int)
    analysis = np.empty((len(grid), hi-lo), np.float32)
    at = 0
    for spectrum in music._spectra(samples, positions, width, 1024):
        # Narrow peaks survive this subtraction. Wideband snare energy
        # and low kick harmonics contribute much less to the comparison.
        tones = spectrum[:, lo:hi]
        floor = uniform_filter1d(tones, size=17, axis=1)
        analysis[at:at+len(tones)] = np.maximum(0., tones-1.32*floor)
        at += len(tones)
    return matches(analysis.reshape(-1, 16, hi-lo), shape)


def from_score(rows, shape):
    """Use only sounding players. The beat may have been edited or soloed."""
    import numpy as np
    if not _entry(shape):
        return []
    data = np.zeros((len(rows), 16, 36), np.float32)
    for i, row in enumerate(rows):
        for j, key in enumerate(("melody", "chords", "counter")):
            for t, pc, velocity, length, fresh in row[key]:
                if velocity < 27:
                    continue
                at = min(15, max(0, round(t)))
                end = min(16, at+max(1, round(length)))
                data[i, at:end, 12*j+pc] += velocity
                if fresh:
                    data[i, at, 12*j+pc] += .5*velocity
    return matches(data, shape)
