"""A recorded cymbal with a diffuse shoulder behind its short contact.

These are drum sample preparations. The existing player still controls
velocity, pressure, round robin, roll timing and the pedal's closing point.
"""
from __future__ import annotations

from functools import lru_cache
import re

import numpy as np
from scipy import signal

# Inner edge, outer edge, strongest band, decay, mic weight and rise in ms.
_TIPS = (
    (4330., 10100., 6720., 21., .35, 2.9),   # relaxed shoulder
    (3950., 9420., 6410., 27., .30, 4.1),    # short dry tip
    (4520., 9900., 6610., 19., .32, 2.4),    # broad upper wash
)


@lru_cache(maxsize=48)
def _filter(sr, low, high):
    upper = min(.464*sr, high)
    lower = min(.79*upper, low)
    sos = signal.butter(3, (lower, upper), fs=sr, btype="bandpass", output="sos")
    return sos.astype(np.float32)


def _band(x, sr, low, high):
    return signal.sosfilt(_filter(sr, low, high), x)


def _level(x, width):
    return max(1.e-9, float(np.dot(x[:width], x[:width])))**.5


def player(plan, *, writing=False):
    """Read a new automatic Session take, leaving manual cymbals untouched."""
    d = plan.get("director")
    if not isinstance(d, dict) or not writing and d.get("hat_stick") != 1:
        return
    from . import director_depth, session
    design = plan.get("design") or {}
    tone = director_depth.kit(plan)
    if (not tone or len(tone) != 6 or not tone[3] or len(tone[5]) < 7
            or not (tone[4] or len(tone[5]) == 8)
            or (plan.get("sounds") or {}).get("drums", "").removeprefix("kit:") not in session.KITS
            or design.get("session_mix") != 1 or design.get("omit_hits") or design.get("section_parts")
            or re.search(r"\b(?:hi(?:gh)?[ -]?)?hats?\b", plan.get("idea") or "", re.I)):
        return
    pulse = d.get("hat_pulse")
    ring = pulse[2] if pulse else 1
    # A dry close mic already has much of the real tip in the pedal return.
    wood = min(1., tone[5][5]/8.)*(1. if tone[4] else .4)
    return ring, wood


def play(x, sample, sr, velocity, position, player, cache):
    """Leave the pedal in charge of the accent, dry the lighter tip strokes."""
    if sr < 12000 or x.ndim != 1 or sample.ndim != 1 or min(len(x), len(sample)) < 16:
        return x
    ring, weight = player
    anchor = abs(position-round(position/4.)*4.) <= .36
    if velocity >= 76 or anchor and velocity >= 54:
        tip = 0
    else:
        tip = 2 if velocity <= 48 and not anchor else 1
    key = ("hat stick", id(x), id(sample), sr, player, tip)
    if key in cache:
        return cache[key]
    n = len(x)
    w = min(n, round(.018*sr))
    level = _level(x, w)
    if level < .0003:
        return x
    time = np.arange(n, dtype=np.float32)/sr
    y = x.copy()
    # Bring out the kit's own short wooden contact beneath the diffuse metal.
    size = min(n, len(sample), round(.068*sr))
    wood = _band(sample[:size], sr, 2180., 5670.)
    wood *= np.minimum(1., time[:size]*290.)*np.exp(-time[:size]*(32. if ring == 2 else 51.))
    fade = min(size, round(.010*sr))
    wood[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)
    amount = ((.27, .47, .59)[tip]+(.03, 0., .64)[ring])*weight
    y[:size] += wood*(amount*min(16., level/_level(wood, w)))
    # Keep the player's longer ring on the stronger stroke in each pair.
    decay = ((8., 24., 34.), (3., 12., 23.), (0., 5., 10.))[ring][tip]
    y *= np.exp(-np.maximum(0., time-.009)*decay)
    peak = min(.84, float(np.max(np.abs(x))))
    y *= min(level/_level(y, w), 1.04*peak/max(1.e-8, float(np.max(np.abs(y)))))
    cache[key] = y
    return y


def strike(layer, sample, sr, voice, rr, seed, air, mode, ring=0):
    """Shorten the stick spike, leaving some breath between roll strokes."""
    opened = voice == "openhat"
    release = (.099, .135, .185)[ring]
    n = min(len(layer), round((.275 if opened else release)*sr))
    width = min(n, round(.040*sr))
    energy = _level(layer, width)
    if energy < .0003 or n < 16:
        return layer
    lo, hi, center, decay, direct, rise = _TIPS[mode]
    rng = np.random.default_rng((seed+rr*719+133*mode+int(opened)*9851) % 2**32)
    color = 1. + .014*(air-8.) + rng.uniform(-.041, .041)
    color = min(color, .40*sr/center)
    lo, hi, center = lo*color, hi*color, center*color
    decay *= rng.uniform(.91, 1.12)*((1., .71, .52)[ring] if not opened else 1.)
    t = np.arange(n, dtype=np.float32)/sr
    mic = np.zeros(n, np.float32)
    size = min(n, len(sample))
    mic[:size] = sample[:size]
    mic = _band(mic, sr, lo*.79, hi*1.03)
    # Diffuse the metal's upper partials. A narrow ring of pure tones
    # would repeat at the same pitch through every sixteenth-note turn.
    grain = rng.standard_normal(n).astype(np.float32)
    body = _band(grain, sr, lo, hi)
    focus = _band(grain, sr, center-930, center+1080)
    body += .78*focus
    if opened:
        decay = decay*.49
        direct += .19
    body *= np.minimum(1., t*(1000./rise))*np.exp(-t*decay)
    # Dry, fast patterns need a softer stick even when the wrist is firm.
    mic *= np.minimum(1., t*(199. if mode == 1 else 750.))*np.exp(-t*(8. if opened else 3.))
    ratio = min(2.6, _level(body, width)/_level(mic, width))
    body = (1.-direct)*body + direct*ratio*mic
    # Do not extend the selected sample or enter the next closed stroke.
    fade = min(n, round((.035 if opened else .015)*sr))
    body[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)
    gain = (.91, .99, .87, .95)[(seed+rr)%4]
    peak = min(.88, 1.06*float(np.max(np.abs(layer[:n]))))
    body *= min(energy*gain/_level(body, width), peak/max(1.e-7, float(np.max(np.abs(body)))))
    y = np.zeros_like(layer, dtype=np.float32)
    y[:n] = body
    return y
