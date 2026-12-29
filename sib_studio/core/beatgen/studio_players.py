"""Zone selection and key returns for the additional studio recordings."""
from __future__ import annotations

from bisect import bisect_right
from pathlib import Path

import numpy as np


BANK = Path(__file__).resolve().parents[2] / "data" / "studio-players.zip"
COLORS = BANK.with_name("session-colors.zip")
ACCENTS = BANK.with_name("accent-players.zip")

# Display name, zero-based General MIDI program, release in seconds, synth fallback.
INSTRUMENTS = {
    "mando": ("Mandolin", 25, .24, "pluck"),
    "drawbar": ("Drawbar organ", 16, .16, "pad"),
    "cp80": ("CP80 electric grand", 2, .36, "piano"),
    "pianet": ("Pianet T", 4, .19, "epiano"),
    "wurli": ("Wurlitzer EP200", 4, .28, "epiano"),
    "c5grand": ("C5 concert grand", 0, .40, "piano"),
    "handpan": ("Handpan", 114, .34, "bell"),
    "chimes": ("Tubular bells", 14, .42, "bell"),
    "pickbass": ("Picked electric bass", 34, .095, "finger"),
}
FALLBACK = {"mando": "stickgtr", "drawbar": "organ", "cp80": "grand",
            "pianet": "fmkeys", "wurli": "stage73",
            "c5grand": "grand", "bridgegtr": "clean", "pickbass": "bass",
            "handpan": "vibes", "chimes": "glass"}
WORDS = {
    "c5 piano": "c5grand", "c5 grand": "c5grand", "c5 concert grand": "c5grand",
    "c5 grand piano": "c5grand", "concert grand": "c5grand", "concert grand piano": "c5grand",
    "bridge pickup guitar": "bridgegtr", "bridge electric guitar": "bridgegtr",
    "bridge pickup electric guitar": "bridgegtr", "bridge guitar": "bridgegtr",
    "handpan": "handpan", "hand pan": "handpan", "hang drum": "handpan",
    "tubular bells": "chimes", "tubular bell": "chimes", "orchestral chimes": "chimes",
    "mandolin": "mando", "mando": "mando", "drawbar": "drawbar", "drawbar organ": "drawbar",
    "hammond": "drawbar", "hammond organ": "drawbar", "b3 organ": "drawbar", "b-3 organ": "drawbar",
    "cp80": "cp80", "cp-80": "cp80", "cp 80": "cp80", "electric grand": "cp80",
    "electric grand piano": "cp80", "cp80 electric grand": "cp80", "cp80 electric grand piano": "cp80",
    "pianet": "pianet", "pianet t": "pianet", "hohner pianet": "pianet", "hohner pianet t": "pianet",
    "wurli": "wurli", "wurlie": "wurli", "wurlitzer": "wurli", "wurlitzer ep200": "wurli",
    "wurlitzer piano": "wurli", "wurlitzer electric piano": "wurli", "wurli electric piano": "wurli",
}

# Inclusive lower velocities from the three original SFZ mappings. Root
# coverage varies by dynamic, so select the layer before choosing the root.
VELOCITIES = {"cp80": (50, 82, 104), "pianet": (83,), "wurli": (38, 66, 90),
              "c5grand": (64, 94)}


def take(name, note, velocity, counts, index):
    layer = bisect_right(VELOCITIES.get(name, ()), velocity)
    zones = index[name]
    root = min((key for key in zones if layer in zones[key]), key=lambda key: (abs(key-note), key))
    files = zones[root][layer]
    if len(files) == 1:
        return root, files[0]
    # Alternate pick direction independently for each played mandolin key.
    key = name, note, layer
    i = counts.get(key, 0)
    counts[key] = i+1
    return root, files[i % len(files)]


def seat(phrase, pan):
    """Place one mono recording without a time shift or phase inversion."""
    gain = (1. + pan*pan)**-.5
    return phrase * np.asarray(((1. - pan)*gain, (1. + pan)*gain), dtype=np.float32)


def grand_position(note):
    # Smoothed L/R level trend in the first 520 ms of the original C5
    # microphone pair. Narrow the extremes and avoid hopping across the
    # keyboard with individual treble resonances or changes of velocity.
    return float(np.interp(note, (36, 48, 60, 72, 84), (-.17, -.12, .07, .23, .17)))


def bass_release(duration, note, sr):
    # The player lifts the palm between long notes but keeps it close
    # for short answers. Lower, heavier strings take longer to settle.
    weight = min(1., max(0., (45 - note)/17.))
    return round(sr*(.052 + min(.112, .27*duration) + .023*weight))


def damp_bass(phrase, gate, note, sr):
    """Keep the pick intact. Close the string smoothly at a rest or restrike."""
    # For a close restrike we still need about one fundamental period
    # to bring the low end to rest before the new note starts.
    period = 1./(440.*2**((note-69)/12.))
    close = min(len(phrase)//2, round(sr*min(.033, max(.014, 1.25*period))))
    n = max(2, close, len(phrase) - gate)
    t = np.linspace(0., 1., n, dtype=np.float32)
    phrase[-n:] *= ((1.-t)**2*(1.+2.*t))[:, None]


def key_return(phrase, gate, note, velocity, sr, index, wave):
    """Add the Pianet's unpitched key release inside the existing note-off fade."""
    zones = index.get("pianet_release")
    if not zones or gate >= len(phrase):
        return
    root = min(zones, key=lambda key: (abs(key-note), key))
    sound = wave(zones[root][0][0], 0, sr)[:len(phrase)-gate]
    # The SFZ specifies 6 dB less mechanical noise per second of held note.
    gain = (min(127., velocity)/115.)**1.28 * 10**(-.3*gate/sr)
    tail = sound*gain
    fade = min(len(tail), max(2, round(.006*sr)))
    tail[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)[:, None]
    phrase[gate:gate+len(tail)] += tail
