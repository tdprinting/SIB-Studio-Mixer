"""Bounded overlap-add processing for prepared restoration effects."""
import math

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy import fft, signal

from . import dsp


def subtract_spectrum(x, sr, make_mask, cancel=None, *, interval=None, batch_size=128):
    """Apply a linked spectral mask in bounded batches on one overlap grid."""
    x = dsp.as2d(x)
    if len(x) < 32:
        return x
    size = 2 ** max(6, round(math.log2(sr * .032)))
    hop = size // 4
    batch = batch_size if interval is None else max(1, round(interval * sr / hop))
    mask = make_mask(size, hop)
    pad = size - hop
    window = signal.windows.hann(size, sym=False).astype(np.float32)
    # Four periodic Hann windows squared sum to 1.5 at each fully covered sample.
    synthesis = window * np.float32(2.0 / 3.0)
    frame_count = (len(x) + pad) // hop + 1
    removed = np.zeros((len(x) + pad + size, x.shape[1]), np.float32)
    for first in range(0, frame_count, batch):
        if cancel and cancel():
            raise InterruptedError()
        count = min(batch, frame_count - first)
        start = first * hop
        a, b = start - pad, start - pad + (count - 1) * hop + size
        segment = x[max(0, a):min(len(x), b)]
        if a < 0 or b > len(x):
            segment = np.pad(segment, ((max(0, -a), max(0, b - len(x))), (0, 0)))
        block = sliding_window_view(segment, size, axis=0)[::hop]
        spectrum = fft.rfft(block * window, axis=-1)
        power = np.mean(spectrum.real ** 2 + spectrum.imag ** 2, axis=1)
        sound = fft.irfft(spectrum * mask(power)[:, None, :], n=size, axis=-1) * synthesis

        stop = start + count * hop
        for shift in range(0, size, hop):
            overlap = sound[:, :, shift:shift + hop].transpose(0, 2, 1)
            removed[start + shift:stop + shift] += overlap.reshape(-1, x.shape[1])

    result = removed[pad:pad + len(x)]
    np.subtract(x, result, out=result)
    return result
