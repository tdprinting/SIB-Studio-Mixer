"""Prepared, stereo-linked suppression of late room energy in recorded vocals."""
from __future__ import annotations

import math

import numpy as np
from scipy import fft, signal
from scipy.ndimage import uniform_filter1d

from . import dsp
from .spectral import subtract_spectrum


FOCUS_CHOICES = ("Full range", "Low", "Mid", "High", "Low and high")
_FFT_BATCH = 128


def _focus(frequencies, focus):
    low = 1.0 / (1.0 + (frequencies / 480.0) ** 4)
    high = 1.0 - 1.0 / (1.0 + (frequencies / 2800.0) ** 4)
    return {"Low": low, "Mid": 1.0 - low - high, "High": high, "Low and high": low + high}.get(focus, 1.0)


def suppress(x, sr, amount=45.0, decay_s=.65, focus="Full range", cancel=None):
    """Reduce decaying spectral energy after an onset, with a linked stereo mask."""
    if amount <= 0:
        return dsp.as2d(x)

    def make_mask(size, hop):
        delay = max(2, round(.045 * sr / hop))
        decay = np.float32(math.exp(-math.log(1e6) * hop / (max(.2, decay_s) * sr)))
        estimate_coeff = np.array([1 - decay], dtype=np.float32), np.array([1, -decay], dtype=np.float32)
        mask_coeff = np.array([.55], dtype=np.float32), np.array([1, -.45], dtype=np.float32)
        bins = size // 2 + 1
        previous = np.zeros((delay, bins), np.float32)
        tail_state = np.zeros((1, bins), np.float32)
        mask_state = np.zeros_like(tail_state)
        strength = np.float32(1 - 10 ** (-24 * min(1.0, amount / 100.0) / 20))
        strength = strength * _focus(fft.rfftfreq(size, 1 / sr).astype(np.float32), focus)

        def mask(power):
            nonlocal previous, tail_state, mask_state
            count = len(power)
            power = uniform_filter1d(power, size=5, axis=-1, mode="nearest")
            history = np.concatenate((previous, power), axis=0)
            delayed, previous = history[:count], history[count:]
            late, tail_state = signal.lfilter(*estimate_coeff, delayed, axis=0, zi=tail_state)

            local_ratio = power / np.maximum(late, 1e-10)
            room = np.clip((.56 - local_ratio) / .50, 0, 1)
            total_ratio = np.sum(power, axis=1) / np.maximum(np.sum(late, axis=1), 1e-10)
            protection = 1 - .85 * np.clip((total_ratio - .20) / .60, 0, 1)
            desired = (room * protection[:, None]).astype(np.float32, copy=False)
            smooth, mask_state = signal.lfilter(*mask_coeff, desired, axis=0, zi=mask_state)
            return np.minimum(desired, smooth) * strength

        return mask

    return subtract_spectrum(x, sr, make_mask, cancel, batch_size=_FFT_BATCH)
