"""Zone selection and key returns for the additional studio recordings."""
from __future__ import annotations

from bisect import bisect_right
from pathlib import Path

import numpy as np


BANK = Path(__file__).resolve().parents[2] / "data" / "studio-players.zip"

# Display name, zero-based General MIDI program, release in seconds, synth fallback.
INSTRUMENTS = {
    "mando": ("Mandolin", 25, .24, "pluck"),
    "drawbar": ("Drawbar organ", 16, .16, "pad"),
    "cp80": ("CP80 electric grand", 2, .36, "piano"),
    "pianet": ("Pianet T", 4, .19, "epiano"),
    "wurli": ("Wurlitzer EP200", 4, .28, "epiano"),
}
FALLBACK = {"mando": "stickgtr", "drawbar": "organ", "cp80": "grand",
            "pianet": "fmkeys", "wurli": "stage73"}
WORDS = {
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
VELOCITIES = {"cp80": (50, 82, 104), "pianet": (83,), "wurli": (38, 66, 90)}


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
