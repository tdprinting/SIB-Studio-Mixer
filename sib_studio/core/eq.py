"""Parametric EQ band definitions shared by the rack, editor and renderer."""
import math

import numpy as np
from scipy import signal

from . import dsp


BAND_TYPES = {
    "peak": "Bell", "lowshelf": "Low shelf", "highshelf": "High shelf", "notch": "Notch",
    "highpass": "High-pass", "lowpass": "Low-pass", "bandpass": "Band-pass",
}
GAIN_TYPES = frozenset(("peak", "lowshelf", "highshelf"))
CUT_TYPES = frozenset(("highpass", "lowpass"))
SHELF_TYPES = frozenset(("lowshelf", "highshelf"))
SLOPES = (1, 2, 4, 6, 8)
MAX_BANDS = 16


def finite_number(value, fallback, low, high):
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return fallback
    return min(max(value, low), high) if math.isfinite(value) else fallback


def max_frequency(sr):
    return min(20000.0, sr * 0.49)


def normalize_bands(bands):
    if not isinstance(bands, (list, tuple)):
        return None
    result = []
    for band in bands[:MAX_BANDS]:
        kind = band.get("type") if isinstance(band, dict) else None
        if not isinstance(kind, str) or kind not in BAND_TYPES:
            continue
        order = band.get("order", 2)
        result.append(dict(type=kind, enabled=bool(band.get("enabled", True)),
                           freq=finite_number(band.get("freq"), 1000.0, 10.0, 20000.0),
                           gain=finite_number(band.get("gain"), 0.0, -24.0, 24.0),
                           q=finite_number(band.get("q"), .707, .10, 2.0 if kind in SHELF_TYPES else 24.0),
                           order=int(order) if order in SLOPES else 2))
    return result


def output_db(params):
    return finite_number(params.get("output_db"), 0.0, -18.0, 18.0)


def bands_from_params(params):
    custom = normalize_bands(params.get("bands"))
    if custom is not None:
        return custom
    slope = {"12 dB/oct": 2, "24 dB/oct": 4, "48 dB/oct": 8}.get(params.get("hpf_slope"), 4)
    return [
        dict(type="highpass", freq=params["hpf_freq"], order=slope, enabled=params["hpf_on"]),
        dict(type="lowshelf", freq=params["low_shelf_freq"], gain=params["low_shelf_gain"], q=.7),
        dict(type="peak", freq=params["mud_freq"], gain=params["mud_gain"], q=params["mud_q"]),
        dict(type="peak", freq=params["nasal_freq"], gain=params["nasal_gain"], q=params["nasal_q"]),
        dict(type="peak", freq=params["presence_freq"], gain=params["presence_gain"], q=params["presence_q"]),
        dict(type="highshelf", freq=params["air_freq"], gain=params["air_gain"], q=.7),
        dict(type="lowpass", freq=params["lpf_freq"], order=4, enabled=params["lpf_on"]),
    ]


def solo_band(band):
    """Use an isolated passband to hear the region this control addresses."""
    kind = band["type"]
    listen = {"lowshelf": "lowpass", "highshelf": "highpass", "peak": "bandpass", "notch": "bandpass"}
    return {**band, "type": listen.get(kind, kind), "enabled": True, "gain": 0.0}


def spectrum(samples, sr):
    """Average channel power so opposite stereo phases remain visible."""
    size = min(4096, len(samples))
    frequencies, power = signal.welch(dsp.as2d(samples), fs=sr, nperseg=size, nfft=4096, axis=0)
    return frequencies, 10 * np.log10(np.maximum(power.mean(axis=1), 1e-20))
