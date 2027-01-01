"""Voicing the selected kit from an offline study or a short brief.

The profile describes ratios from a finished mix. A bass line can mask a
kick. A bright key can register as a cymbal. Use bounded, partial moves
and recheck the attack *level* after voicing each velocity layer. Never
load the recording or use its amplitude envelope to synthesize a sound.
"""
from __future__ import annotations

import re
import numpy as np

from .. import dsp

# Head over thump, kick release, snare body, wire, hand release, hat air.
# Small sets of compatible colours for songs without a measured guide.
_CHOICES = (
    (-14, -8, -2, -8, -16, 12),  # short sub and a dry palm
    (-10, -4,  3, -5, -10,  7),  # a forward shell
    ( -6, -7,  2, -2,  -8,  5),  # a pronounced beater with longer wires
    (-15, -2, -3, -9, -11, 15),  # round low end with a thin, high tip
    ( -9, -6, -1, -4, -15,  9),
    (-12, -4,  5, -6, -12,  4),
)
# Individual directions override only the requested colour.
_BRIEFS = (
    (r"kicks?", (
        ("short|tight|dry|clipped", {1: -11}),
        ("long|booming|boomy", {1: -1}),
        ("soft|deep|round|smooth", {0: -19}),
        ("sharp|hard|punchy|snappy", {0: -4, 1: -7}))),
    (r"snares?|claps?|backbeats?|rims?", (
        ("short|tight|dry|clipped", {4: -20}),
        ("big|wide|long|ringing", {4: -6}),
        ("soft|warm|dark", {2: 3, 3: -12}),
        ("bright|crisp|snappy|sharp", {2: -3, 3: -1}),
        ("deep|thick|heavy|fat", {2: 6}))),
    (r"(?:hi[ -]?)?hats?", (
        ("dull|dark|dusty|warm|soft", {5: 1}),
        ("bright|airy|crisp|sharp", {5: 17}))),
)
_CONTROLS = tuple((re.compile(r"\b(?:" + adj + r")[ -]+(?:" + noun + r")\b", re.I), controls)
                  for noun, group in _BRIEFS for adj, controls in group)


def settings(plan):
    d = plan["director"]
    k = plan["seed"]
    choice = ((k*1664525+1013904223) % 2**32) >> 13
    values = list(_CHOICES[choice % len(_CHOICES)])
    profile = d.get("kit_profile") or {}
    for field, start in (("kick", 0), ("hand", 2), ("hat", 5)):
        for i, measure in enumerate(profile.get(field, ()), start):
            values[i] = .16*values[i]+.84*measure
    text = plan.get("idea") or ""
    for pattern, pairs in _CONTROLS:
        if pattern.search(text):
            for i, value in pairs.items():
                values[i] = value
    limits = ((-19, -4), (-11, -1), (-5, 6), (-12, -1), (-20, -6), (1, 17))
    result = tuple(round(min(hi, max(lo, v)), 2) for v, (lo, hi) in zip(values, limits))
    # Keep the mic choice in the drum cache key. Editing a kick or a
    # snare alone must not change a returning cymbal.
    edits = (plan.get("rhythm") or {}).get("hook_edits") or ()
    if (d.get("pocket") == 2 and d.get("mode") != "classic" and plan.get("palette") == "session"
            and not plan.get("kit_source") and not plan.get("embedded_kit")
            and not any(isinstance(row, dict) and any(v in row for v in ("hat", "openhat", "pedal"))
                        for row in edits)):
        soft = plan.get("style") in ("melodic_trap", "pluggnb")
        metal = (2 if result[5] >= 10 else 0 if soft else 1) if profile.get("hat") else choice%3
        pulse = d.get("hat_pulse")
        if pulse and pulse[2]:
            return (*result, metal, pulse[2])
        return (*result, metal)
    return result


def _energy(x, w):
    return float(np.dot(x[:w], x[:w]))


def _eq(x, sr, *rows):
    return dsp.eq_bands(x, sr, [dict(type=kind, freq=min(sr*.4, hz), gain=db, q=q)
                                for kind, hz, db, q in rows])[:, 0]


def _blend(x, kit, w, direct):
    strength = _energy(kit, w)
    if strength < 1.e-8:
        return x.copy()
    amount = min(2.5, (_energy(x, w)/strength)**.5)
    if np.dot(x[:w], kit[:w]) < 0:
        amount *= -1.
    y = x*(1.-direct)
    n = min(len(y), len(kit))
    y[:n] += kit[:n]*(direct*amount)
    return y


def shape(x, dry, sample, sr, voice, settings):
    """Keep the real mic, cap changes to the kit's existing dynamics."""
    w = min(len(x), round(.04*sr))
    before = _energy(x, w)
    if before < 1.e-8 or voice not in ("kick", "hat", "snare", "clap", "snap", "rim"):
        return x
    head, release, chest, wire, tail, air = settings[:6]
    # A real close mic often has a louder attack and a quieter middle
    # than its preprocessed copy. Mix at matched power per velocity layer.
    if sample is None or sample.ndim != 1 or len(sample) < w:
        sample = dry
    n = min(round(sr*.32), len(x))
    time = np.arange(n, dtype=np.float32)/sr
    if voice == "kick":
        mic = _eq(sample[:n], sr, ("highpass", 38, 0, .72),
                  ("lowpass", 2100+55*head, 0, .68))
        y = _blend(x, mic, w, .35+.012*(head+11))
        y = _eq(y, sr, ("peak", 252, 1.7+.73*(head+11), .81))
        decay, onset = (release+1.5)*1.09, .021
    elif voice == "hat":
        mic = _eq(sample[:n], sr, ("highpass", 2700, 0, .72))
        y = _blend(x, mic, w, .49)
        y = _eq(y, sr, ("highshelf", 6100, .70*(air-8.), .7))
        decay, onset = -6., .010
    else:
        mic = _eq(sample[:n], sr, ("highpass", 210 if voice == "rim" else 142, 0, .72))
        y = _blend(x, mic, w, .30 if voice == "rim" else .46)
        y = _eq(y, sr, ("lowshelf", 1100, 1.7+.78*chest, .70),
                ("highshelf", 4660, 1.5+.91*(wire+6.), .7))
        decay, onset = .91*(tail+10.), .024
    # Reach the release target about 70ms after the hit. Never extend
    # one sample beyond a written stop or a closed cymbal.
    y[:n] *= np.exp(np.minimum(1.5, np.maximum(0., time-onset)*16.)*(decay*.11513))
    fade = min(n, round(.006*sr))
    y[n-fade:n] *= np.linspace(1., 0., fade, dtype=np.float32)
    y[n:] = 0.
    recover = (before/max(1.e-8, _energy(y, w)))**.5
    y *= min(1.6, max(.42, recover))
    return y
