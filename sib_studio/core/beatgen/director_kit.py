"""Short synthesized layers for a Director kit, before velocity and choke.

Keep the dry strike and sample rotation. One color per take, small changes
per round robin. Reuse each result only inside its current render cache.
"""
from __future__ import annotations

import numpy as np

from .texture import _filter


def _body(t, dry, seed, fast):
    # A light beater precedes the body. Align the new low cycles with
    # the drum's real polarity instead of summing two competing kick tails.
    hz = (50, 55, 53, 58)[seed%4] + (0 if fast else 4)
    phase = 2*np.pi*(hz*t+1.3*(1.-np.exp(-t*132))+1.08*(1.-np.exp(-t*30)))
    env = np.minimum(1., 730*t)*np.exp(-t*(13 if fast else 17))
    core = (np.sin(phase)+.51*np.sin(2*phase+.37)*np.exp(-t*9)
            +.24*np.sin(3*phase+.7)*np.exp(-t*30))*env
    # A second, shorter membrane resonance lets the kick speak through
    # sustained 808 fundamentals. The beater is still the chosen kit.
    core += .6*np.sin(2*np.pi*(127*t+.8*(1.-np.exp(-t*100))))*env*np.exp(-t*29)
    if np.dot(core, dry) < 0.:
        core *= -1
    return core


def _palm(t, sr, seed, fast, voice, rng, cache=None):
    # Three contacts through a short, broad wire response. A snare keeps
    # a larger lower shell, while a clap has a softer, higher resonance.
    snare = voice == "snare"
    gap = (.0052, .0069, .0081, .0059)[(seed//7)%4]
    noise = rng.standard_normal(len(t)).astype(np.float32)
    wire = _filter(noise, sr, 1300 if snare else 970, "highpass", cache)
    wire = _filter(wire, sr, 6650 if fast else 5600, "lowpass", cache)
    env = np.zeros_like(t)
    for i, level in enumerate((.58, .69, .86)):
        dt = t-(i*gap+.001)
        env += level*np.where(dt >= 0., np.exp(-np.maximum(0.,dt)*(177 if i < 2 else 19)), 0.)
    hz = (173 if snare else 221) + 10*((seed//31)%4)
    shell = np.sin(2*np.pi*(hz*t+.51*(1.-np.exp(-t*95))))
    shell *= np.minimum(1.,t*540)*np.exp(-t*38)
    return wire*env + (.93 if snare else .76)*shell


def _air(t, sr, seed, rr, rng, cache=None):
    # The closed tip dies first. A second, much lighter metallic sustain
    # reaches the next quiet stroke. Leave the pedal in charge of releases.
    bright = _filter(rng.standard_normal(len(t)).astype(np.float32), sr, min(5700, .27*sr), "highpass", cache)
    ring = np.zeros_like(t)
    base = min(6700+53*rr+60*(seed%5), sr*.33)
    for partial in (.87, 1., 1.13, 1.21):
        ring += np.sin(t*(2*np.pi*base*partial))
    return (bright + .085*ring)*np.minimum(1., t*2100)*np.exp(-t*(31+rr*2))


def strike(x, voice, sr, rr, cache, color, *, sample=None):
    if len(color) == 6:
        cymbal = (color[3] and (color[4] or len(color[5]) == 8)
                  and len(color[5]) in (7, 8) and voice in ("hat", "openhat")
                  and sample is not None and sample.ndim == 1 and len(sample) >= 8)
        if (x.ndim != 1 or sr < 8000 or len(x) < 8 or
                not (voice == "kick" or color[2] and voice in ("snare", "clap", "snap", "rim")
                     or color[3] and voice == "hat" or cymbal)):
            return x
        key = ("kit_print", id(x), id(sample), sr, voice, rr, color)
        if key not in cache:
            from . import director_print
            layer = strike(x, voice, sr, rr, cache, color[:5] if color[4] else color[:4])
            if cymbal:
                from . import director_hats
                cache[key] = director_hats.strike(layer, sample, sr, voice, rr, color[0], *color[5][5:])
            else:
                cache[key] = director_print.shape(layer, x, sample, sr, voice, color[5])
        return cache[key]
    if len(color) == 5:
        from .director_depth import contact
        return contact(x, voice, sr, rr, cache, color)
    seed, fast, hands, top = color
    if (x.ndim != 1 or sr < 8000 or len(x) < 8 or
            not (voice == "kick" or hands and voice in ("snare", "clap", "snap")
                 or top and voice == "hat")):
        return x
    key = ("director", id(x), voice, rr, color)
    if key in cache:
        return cache[key]
    n = min(len(x), round(sr*(.12 if voice == "hat" else .24)))
    size = min(n, round(sr*.040))
    dry = np.asarray(x[:n], dtype=np.float32)
    power = float(np.dot(dry[:size], dry[:size]))
    if power < 1.e-7:
        return x
    t = np.arange(n, dtype=np.float32)/sr
    if voice == "kick":
        layer = _body(t, dry, seed, fast)
        amount = 1.08 if fast else .84
    else:
        salt = {"snare": 31, "snap": 97, "clap": 167, "hat": 719}[voice]
        rng = np.random.default_rng((seed+rr*6977+salt*103)%2**32)
        if voice == "hat":
            layer = _air(t, sr, seed, rr, rng, cache)
            amount = .96
        else:
            layer = _palm(t, sr, seed, fast, voice, rng, cache)
            amount = .95 if voice == "snare" else 1.23
    ratio = (power/max(1.e-8, float(np.dot(layer[:size], layer[:size]))))**.5
    layer *= min(.91, ratio*amount)
    fade = min(n, round(sr*.008))
    layer[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)
    mixed = np.array(x, dtype=np.float32, copy=True)
    mixed[:n] += layer
    mixed *= .82 if voice == "kick" else .79
    cache[key] = mixed
    return mixed
