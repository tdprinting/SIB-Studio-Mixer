"""Prepared suppression of a changing background on recorded audio."""
import numpy as np
from scipy.ndimage import uniform_filter1d

from . import dsp
from .spectral import subtract_spectrum


def suppress(x, sr, reduction_db=12.0, tracking_s=1.0, cancel=None):
    if reduction_db <= 0:
        return dsp.as2d(x)
    depth = np.float32(1 - dsp.db_to_lin(-reduction_db))

    def make_mask(_size, hop):
        history_frames = max(1, round(tracking_s * sr / hop))
        history = previous = None

        def mask(power):
            nonlocal history, previous
            power = np.maximum(uniform_filter1d(power, size=3, axis=1), 0)
            history = (power if history is None else np.concatenate((history, power)))[-history_frames:]
            energy = history.sum(axis=1)
            valid = np.flatnonzero(energy > 1e-10)
            if not len(valid):
                return np.zeros_like(power)
            # Learn from quieter frames in the recent window. A median across those
            # frames tolerates a few syllables, breaths, or sudden clicks in the sample.
            count = max(1, (len(valid) + 2) // 3)
            quiet = valid[np.argpartition(energy[valid], count - 1)[:count]]
            estimate = np.median(history[quiet], axis=0)
            if previous is None:
                previous = estimate
            weight = np.linspace(0, 1, len(power) + 1, dtype=np.float32)[1:, None]
            noise = previous + weight * (estimate - previous)
            previous = estimate

            # Strong narrow peaks can be vocal harmonics even in a window with no pause.
            nearby = uniform_filter1d(power, size=15, axis=1)
            tonal = np.clip((power / np.maximum(nearby, 1e-10) - 1.8) / 2.6, 0, 1)
            likely_noise = np.clip((noise / np.maximum(power, 1e-10) - .16) / .68, 0, 1)
            return depth * likely_noise * (1 - .92 * tonal)

        return mask

    return subtract_spectrum(x, sr, make_mask, cancel, interval=.21)
