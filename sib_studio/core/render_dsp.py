"""Optional offline rendering kernels. Regular recording and effects stay on their existing paths."""
from __future__ import annotations

import ctypes as ct
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
import platform
import sys

import numpy as np
from scipy import fft, signal

active = ContextVar("sib_offline_mix", default=False)


@contextmanager
def rendering():
    token = active.set(True)
    try:
        yield
    finally:
        active.reset(token)


@lru_cache(maxsize=1)
def library():
    suffix = {"win32": "dll", "darwin": "dylib"}.get(sys.platform, "so")
    filename = f"mix_{sys.platform}_{platform.machine().lower()}.{suffix}"
    path = Path(__file__).resolve().parents[1] / "data" / filename
    try:
        lib = ct.CDLL(str(path))
        if lib.sib_mix_version() != 1:
            return None
        common = [ct.c_void_p, ct.c_void_p, ct.c_int, ct.c_int, ct.c_void_p, ct.c_int]
        lib.sib_filter.argtypes = common
        lib.sib_shape.argtypes = common + [ct.c_double, ct.c_double]
        lib.sib_filter.restype = lib.sib_shape.restype = None
        return lib
    except (OSError, AttributeError):
        return None


def _supported(x):
    return (active.get() and x.ndim == 2 and x.shape[1] in (1, 2)
            and 1024 <= len(x) < 2**29 and x.dtype == np.float32 and library() is not None)


def room(src, impulse):
    """Stereo overlap-add convolution cropped to the duration of the source.

    A whole-song FFT would reserve several song-sized scratch arrays per
    channel. Keep only one block and the transform of each room response.
    """
    size = fft.next_fast_len(max(65536, 2*len(impulse)), real=True)
    hop = size-len(impulse)+1
    spectrum = fft.rfft(impulse.T, n=size)
    wet = np.zeros((len(src), len(spectrum)), dtype=np.float32)
    for i in range(0, len(src), hop):
        block = src[i:i+hop]
        if not block.any():
            continue
        # A mono send shares one transform between the two microphones.
        dry = fft.rfft(block.T, n=size)
        tail = fft.irfft(dry*spectrum, n=size)
        dest = wet[i:i+len(block)+len(impulse)-1]
        dest += tail[:, :len(dest)].T
    return wet


def filtered(x, sos):
    if not _supported(x):
        return None
    h = np.ascontiguousarray(sos, dtype=np.float64)
    if h.ndim != 2 or h.shape[1] != 6 or not 1 <= len(h) <= 16 or not np.all(h[:,3] == 1.):
        return None
    x = np.ascontiguousarray(x)
    y = np.empty_like(x)
    library().sib_filter(x.ctypes.data, y.ctypes.data, len(x), x.shape[1], h.ctypes.data, len(h))
    return y


@lru_cache(maxsize=2)
def _taps(factor):
    return signal.firwin(20*factor + 1, 1./factor, window=("kaiser", 5.))


def shaped(x, mode, drive, gain):
    if not _supported(x) or mode not in ("tape", "tube", "clip"):
        return None
    x = np.ascontiguousarray(x)
    y = np.empty_like(x)
    h = _taps(4 if mode == "clip" else 2)
    kind = {"tape": 0, "tube": 1, "clip": 2}[mode]
    library().sib_shape(x.ctypes.data, y.ctypes.data, len(x), x.shape[1], h.ctypes.data,
                        kind, float(drive), float(gain))
    return y
