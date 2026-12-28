"""Tuning and attack preparation for the recorded instruments in Studio depth."""
from __future__ import annotations

import numpy as np


# Corrections in cents, measured across the sustained part of these bank
# recordings. Keep the original approach, vibrato and small tuning variations.
# Each correction is part of the existing sampler transposition, so there is
# only one resampling pass. Other files (including replacement banks) default
# to the tuning of their own sample zone.
_CENTS = {
    "players/flute_long/2.flac": 24,
    "players/flute_short/10.flac": 10,
    "solo/7.flac": -20, "solo/10.flac": 15, "solo/14.flac": -18, "solo/20.flac": -8,
    "players/strings_short/17.flac": -11,
    "banjo/3.flac": -27, "banjo/15.flac": 9, "banjo/20.flac": 12,
    "banjo/37.flac": 8, "banjo/45.flac": 14,
    "harp/2.flac": 11, "players/harp/2.flac": 8, "players/harp/3.flac": 11,
    "harp/5.flac": 8, "harp/7.flac": 10, "players/harp/7.flac": 11,
    "harp/9.flac": 8, "players/harp/9.flac": 9,
}

# In milliseconds, preserve some of the breath or bow before the main note.
_FRONT = {"strings": 56, "cello": 46, "solo": 28, "harmonica": 24,
          "glass": 42, "flute": 30, "clarinet": 34, "horn": 44, "brass": 32}
SUSTAINED = frozenset(_FRONT) | {"sax", "trumpet", "ocarina", "organ"}


def enabled(plan, part):
    from . import studio_depth
    sound = plan["sounds"].get(part, "")
    name = sound.removeprefix("live:")
    return (sound.startswith("live:") and (name in SUSTAINED or name in ("harp", "banjo"))
            and part not in plan.get("edited_parts", ()) and studio_depth.active(plan))


def shift(file, semitones):
    cents = _CENTS.get(file)
    return semitones + cents/100. if cents else semitones


def prepare(wave, sr, name):
    """Measure the source once per zone, independent of played velocity and gate."""
    if name not in _FRONT:
        return 0, 1., 1.
    block = max(1, round(.01*sr))
    frames = min(95, len(wave)//block)
    if frames < 8:
        return 0, 1., 1.
    x = wave[:frames*block].reshape(frames, -1)
    level = np.sqrt(np.einsum("ij,ij->i", x, x)/x.shape[1])
    body = float(np.percentile(level, 77))
    if body < .0001:
        return 0, 1., 1.
    # A few soft strings take more than a quarter-second to speak. Trim
    # quiet pre-roll only, retaining the attack even on very short answers.
    if name == "solo":
        # A single noisy bow scrape can precede the sustained attack by
        # 150 ms. Require bow pressure over four windows before trimming.
        sustained = np.convolve(level, [.25]*4, mode="valid")
        attack = int(np.argmax(sustained > body*.38))+1
    else:
        attack = int(np.argmax(level > body*.34))
    trim = min(max(0, attack-round(_FRONT[name]/10)), 32 if name == "solo" else 27)
    front = float(np.percentile(level[trim:trim+16], 75))
    support = float(np.clip((body/max(front, .001))**.66, 1., 2.25))
    # Do not turn a section's soft bow into a forte attack. The range is
    # wider for a featured soloist whose quiet notes can otherwise vanish.
    solo = name in ("solo", "harmonica", "flute")
    gain = float(np.clip((.115/body)**(.74 if solo else .51), .56 if solo else .72, 2.15 if solo else 1.58))
    return trim*block, gain, support


def shape(phrase, sr, trim, gain, support):
    """Ease into the first sample and let the full recording take over."""
    if trim:
        rise = min(len(phrase)//3, round(.015*sr))
        phrase[:rise] *= np.linspace(0., 1., rise, dtype=np.float32)[:,None]
    if gain != 1.:
        phrase *= gain
    if support > 1.:
        bloom = min(len(phrase), round(.43*sr))
        phrase[:bloom] *= np.linspace(support, 1., bloom, dtype=np.float32)[:,None]


def sustain(wave, sr, length):
    """Carry a held bow or breath past the end of its recorded zone.

    Find a similar stretch of the *same* pitched take. Both channels move
    together and the attack stays untouched. Never loop a released tail.
    """
    n = len(wave)
    if length <= n or n < max(80, round(.28*sr)):
        return wave
    from scipy import signal
    width = min(round(.105*sr), n//10)
    end = min(round(.84*n), n-width)
    first = max(n//3, end-round(1.35*sr))
    last = end - min(round(.52*sr), n//4)
    if width < 2 or first >= last:
        return wave
    window = wave[end:end+width]
    earlier = wave[first:last+width]
    energy = float(np.sum(window**2))
    if energy < 1.e-9*width:
        return wave
    power = np.cumsum(np.r_[0., np.sum(earlier**2, axis=1)], dtype=np.float64)
    totals = power[width:]-power[:-width]
    # Normalizing by the mean energy also favors similar bow pressure.
    dot = sum(signal.correlate(a, b, mode="valid", method="fft")
              for a, b in zip(earlier.T, window.T))
    match = 2.*dot/(totals+energy)
    pos = int(np.argmax(match))
    begin = first + pos
    if totals[pos] < 1.e-9*width:
        return wave
    # A linear mix of correlated waveforms keeps a steady level. Compensate
    # for the small power dip when the bow or breath is less periodic.
    correlation = np.clip(dot[pos]/np.sqrt(totals[pos]*energy), 0., 1.)
    w = (.5-.5*np.cos(np.linspace(0., np.pi, width, dtype=np.float32)))[:, None]
    gain = np.sqrt(1.-2.*(1.-correlation)*w*(1.-w))
    joined = np.empty((length, wave.shape[1]), wave.dtype)
    joined[:end] = wave[:end]
    joined[end:end+width] = (window*(1.-w) + wave[begin:begin+width]*w)/gain
    # The overlap is inside the repeated segment. Immediately after it the
    # recording continues from the next frame, with no skipped samples.
    cursor = end+width
    start = begin+width
    while cursor < length:
        size = min(cursor-start, length-cursor)
        joined[cursor:cursor+size] = joined[start:start+size]
        cursor += size
    return joined
