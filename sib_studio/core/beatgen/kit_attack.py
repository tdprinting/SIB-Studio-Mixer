"""Attack preparation for selected session-v1 drum takes, once per render cache."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Setup:
    tuning: tuple
    damped: bool


# Measured lead-ins in ms on unpitched takes. Keep about 2 ms before the
# pedal closes: the open hat fades over 4 ms from the scheduled pedal hit.
# Shakers have a much slower rise; leave a little of the original sweep.
_LEAD_IN = {
    "pedal/0.flac": 24, "pedal/1.flac": 17, "pedal/2.flac": 16, "pedal/4.flac": 11,
    "shaker/0.flac": 34, "shaker/2.flac": 22, "tamb/1.flac": 42,
    "cabasa/0.flac": 15, "cabasa/1.flac": 8, "cabasa/2.flac": 10, "cabasa/3.flac": 10,
}


def prepare(file, x, sr, damped):
    """Work on the private mono hit, before any extra hands or hat roll tuning."""
    ms = _LEAD_IN.get(file)
    if ms:
        start = round(ms*.001*sr)
        fade = max(2, round(.001*sr))
        if start + fade >= len(x):
            return x
        x = x[start:]
        x[:fade] *= np.linspace(0., 1., fade, dtype=np.float32)
        if damped and file.startswith(("shaker/", "tamb/")):
            # texture.hit applies exp(-14*t) to these two mics. Preserve the
            # damping at the original strike rather than boosting late takes.
            x *= np.exp(-14*start/sr)
    elif file.startswith(("shankHat/", "clap/")):
        # The stick and center hand are on time but their wash peaks 15–30
        # ms later. Bring out the existing strike without cutting into it or
        # moving the other hands. Hold the 40 ms mic meter level steady.
        amount, decay = (2.3, .006) if file.startswith("shankHat/") else (1.5, .008)
        front = x[:round(.04*sr)]
        energy = np.dot(front, front)
        if energy > 1.e-9:
            x *= 1. + amount*np.exp(-np.arange(len(x), dtype=np.float32)/(sr*decay))
            x *= min(np.sqrt(energy/np.dot(front, front)), .98/np.max(abs(x)))
    return x
