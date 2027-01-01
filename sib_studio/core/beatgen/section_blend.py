"""Let the two recorded string sections overlap at the bottom of the violins."""
from __future__ import annotations

import math

from . import recorded_tone


# The section's lowest three recorded violin keys have much stronger upper
# harmonics than fundamentals. Keep the stereo bow but let the high cellos
# supply the body through that register. Values are fractions of power.
_CELLO = (.78, .76, .68, .56, .40, .21)


def support(phrase, sr, note, velocity, index, preparation, read):
    """Blend the same written pitch before its existing note-off envelope."""
    if not 55 <= note <= 60:
        return
    roots = index.get("cello", {})
    # At G3 the A3 zone still has a full fundamental, while the
    # equidistant F3 has a pronounced second harmonic of its own.
    root = min(roots, key=lambda m: (abs(m-note), -m), default=None)
    if root is None or abs(root-note) > 2 or not roots[root].get(0):
        return
    # Both groups are already in the session bank. Stay on the soft
    # articulation even when the upper bow changes pressure.
    file = roots[root][0][0]
    shift = recorded_tone.shift(file, note-root)
    wave = read(file, shift, sr)
    key = file, shift, True
    if key not in preparation:
        preparation[key] = recorded_tone.section_pressure(wave, sr)
    trim, time, gain = preparation[key]
    wave = wave[trim:]
    if len(phrase) > len(wave):
        wave = recorded_tone.sustain(wave, sr, len(phrase))
    if len(wave) < len(phrase):
        return
    body = wave[:len(phrase)] * (min(127., velocity)/115.)**1.28
    recorded_tone.section_attack(body, sr, note, velocity, time, gain)
    share = _CELLO[note-55] * max(.68, min(1., (126-velocity)/34.))
    phrase *= math.sqrt(1.-share)
    phrase += math.sqrt(share)*body
