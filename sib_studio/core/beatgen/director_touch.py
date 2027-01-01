"""Recorded edge, breath and tine detail for the Director's automatic studio players."""
from __future__ import annotations

import numpy as np
from scipy import signal

from . import director_color as color


def _edge(out, sr, source, lo, hi, amount, attack, release, *, side=1):
    """Mix only the upper portion of a recorded articulation over this note."""
    if source is None or sr < 8000:
        return
    limit = min(len(out), len(source), round(sr*1.8))
    if limit < 12:
        return
    y = signal.sosfilt(color._band(sr, round(lo), hi), source[:limit], axis=0)
    read = min(limit, round(sr*.165))
    base = float(np.mean(out[:read]**2))
    power = float(np.mean(y[:read]**2))
    if base <= 1.e-9 or power <= 1.e-11:
        return
    gain = min(5., amount*(base/power)**.5, .28/max(1.e-6, float(np.max(abs(y)))))
    t = np.arange(limit, dtype=np.float32)/sr
    envelope = np.clip(t/attack, 0., 1.)*np.exp(-t/release)
    fade = min(limit//3, round(sr*.048))
    envelope[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)
    y *= (gain*envelope)[:, None]
    # Keep the main player centered. Separate the quiet edges in the room.
    y = y*np.asarray((1.+.23*side, 1.-.23*side), dtype=np.float32)
    out[:limit] += y


def _bend(x, sr, seed, breath):
    """Let the note settle before a few cents of linked finger motion."""
    n = min(len(x), round(sr*2.))
    if n < sr*.15:
        return
    clock = np.arange(n, dtype=np.float32)
    t = clock/sr
    shift = (4.7+.18*(seed % 6))*t+.04*np.sin(2*np.pi*1.3*t)
    amount = np.minimum(1., np.maximum(0., t-.075)*3.)
    amount *= np.minimum(1., (n-1.-clock)/(.092*sr))
    wave = np.sin(2*np.pi*(shift+seed*.21))
    delay = amount*((.00015 if breath else .000088)*wave)
    pick = clock + delay*sr
    for channel in x.T:
        channel[:n] = np.interp(pick, clock, channel[:n])


def touch(phrase, sr, name, key, velocity, index, read, event):
    """Shape a private note before the existing gate and release."""
    if len(phrase) < 12 or sr < 8000:
        return phrase
    force = float(np.clip((velocity-39)/68., 0., 1.))
    rr = (event*19 + key*7) % 17
    side = 1 if rr % 2 else -1
    pitch = 440.*2.**((key-69)/12.)
    amount = (.82+.29*force)*(.85+.26*rr/16.)

    def take(group, layer=0):
        return color._zone(index, group, key, layer, rr, sr, read)

    if name in ("glass", "flute"):
        _bend(phrase, sr, rr, name == "flute")
    if phrase.shape[1] == 1:
        phrase = np.repeat(phrase, 2, axis=1)
    if name == "glass":
        # Let a small tap define the start of a rubbed glass. A second,
        # softer mallet resonance reaches the next gap between notes.
        _edge(phrase, sr, take("chimes"), 1.54*pitch, 3850, amount*(.31+.033*(rr % 5)),
              .018+.005*(rr % 4), .36, side=side)
        _edge(phrase, sr, take("vibes", int(velocity > 78)), 1.75*pitch, 3700,
              amount*.44, .034, .64, side=-side)
        n = min(len(phrase), round(sr*.085))
        phrase[:n] *= np.linspace(.47, 1., n, dtype=np.float32)[:, None]
    elif name == "flute":
        # Tongued consonant followed by the airy portion of the held note.
        _edge(phrase, sr, take("flute_short"), max(1500., 2.25*pitch), 7300,
              amount*.54, .009, .14, side=side)
        _edge(phrase, sr, take("flute", 1), 1.6*pitch, 5600, amount*.30,
              .053, .91, side=-side)
        n = min(len(phrase), round(sr*.93))
        arc = np.interp(np.arange(n)/sr, (0., .072, .24, .61, .93),
                        (.36, .92, 1., .79 if side > 0 else .69, 1.))
        phrase[:n] *= arc.astype(np.float32)[:, None]
    elif name == "stage73":
        # The recorded electric player owns the fundamental and the bell.
        _edge(phrase, sr, take("cp80", 1), max(690., pitch*2.1), 3800,
              amount*.38, .013, .27, side=side)

    return phrase
