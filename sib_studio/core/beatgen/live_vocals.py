"""Small performance gestures on the existing two-millisecond pitch clock."""
import random

import numpy as np


def identity(seed, line):
    """A repeatable take per singer and entrance, independent of muting or export order."""
    offsets = {"lead": 0x35C1, "reply": 0x729D, "high": 0xE013, "low": 0x9D41}
    t, _, m, _, role = line[0]
    return (int(seed) * 65537 + round(t*64)*313 + m*17) ^ offsets[role]


def contour(notes, step, clock, pitch, dynamics, duration, tail, take):
    """Shape a single breath. MIDI note boundaries and nominal pitches stay fixed."""
    rng = random.Random(take)
    start, _, _, _, role = notes[0]
    harmony = role in ("high", "low")
    # A slow entrance and a quick pickup should not use the same scoop.
    first = notes[0][1]*step
    attack = min(first*.41, rng.uniform(.062, .137))
    pitch -= rng.uniform(.14, .72)*np.maximum(0., 1-clock/attack)**2
    end = duration-tail
    fall = np.clip((clock-end+tail*.28)/(1.28*tail), 0., 1.)
    pitch -= rng.uniform(.37, 1.16)*fall**2
    # Let the intensity peak inside the phrase. A quieter harmony breathes
    # independently of either soloist, even when the score is identical.
    crest = rng.uniform(.32, .66)
    envelope = np.interp(clock/duration, (0., crest, .86, 1.), (.89, 1.06, .97, .78))
    dynamics *= envelope
    tone = rng.uniform(-.048, .048)
    pitch += tone + rng.uniform(-.068, .068)*(clock/duration-.5)
    rate = rng.uniform(4.85, 5.75)
    depth = rng.uniform(.085, .194) * (.72 if harmony else 1.)
    delay = rng.uniform(.17, .38)
    for j, (t, d, midi, _, _) in enumerate(notes):
        age = clock-(t-start)*step
        length = d*step
        if j:
            # Approach the next pitch from the opposite side before the slide,
            # pass it slightly, then settle. Keep short runs light and distinct.
            interval = midi-notes[j-1][2]
            before = min(.084, notes[j-1][1]*step*.29)
            after = min(.082, length*.32)
            movement = np.clip(interval*.068, -.25, .25)*min(1., length/.21)
            pitch += movement*(np.exp(-((age-after)/(.69*after))**2)
                               -.43*np.exp(-((age+before)/(.63*before))**2))
            dynamics *= 1.-rng.uniform(.026, .093)*np.exp(-(age/.037)**2)
        if length <= delay:
            continue
        bloom = np.clip((age-delay)/.24, 0., 1.) * np.clip((length+.018-age)/.12, 0., 1.)
        phase = 2*np.pi*(age*rate + rng.uniform(-.16, .16)*age**2 + rng.random())
        pitch += depth*bloom*np.sin(phase)
        dynamics *= 1.+.031*bloom*np.sin(phase-.78)
