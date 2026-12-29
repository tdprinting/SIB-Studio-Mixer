"""Four- and eight-bar source charts for new, automatic beats.

The bass outlines a short circuit. Its point of entry, the time spent on
each chord and the approach back to bar one are separate writing decisions.
All parts of a take share one scale; borrowing a chord in isolation would
leave the bass, singer, chord cards and arranged repeats in different keys.
"""
from __future__ import annotations

from functools import lru_cache
from itertools import permutations
import random

from . import theory


# Probability of keeping the tonic first, then weighted rhythms. Digits
# index the circuit: 0011 holds each of two chords for two bars.
_STYLES = {
    "rnb":          (.32, "0011 0012 0112 0122 0102 0123 0123 0123 0123"),
    "boombap":      (.48, "0101 0101 0011 0102 0102 0112 0122 0123 0123"),
    "westcoast":    (.59, "0101 0011 0011 0102 0102 0012 0112 0123"),
    "trap":         (.68, "0001 0001 0011 0011 0011 0101 0102 0012 0012 0122 0123"),
    "melodic_trap": (.51, "0011 0012 0012 0112 0122 0102 0123 0123 0123"),
}
_FEELS = {"float": "0011 0012 0122", "late": "0001 0011 0012",
          "push": "0101 0102 0012", "swing": "0102 0112 0123"}

# Two roots measured *from the destination*, in diatonic steps. Includes
# ii–V, plagal approaches, descending thirds and the two sides of a stepwise
# walk. Resolve to the actual opening bass, even when the hook starts on IV.
_APPROACHES = (
    (1, 4), (3, 4), (5, 4), (5, 3), (2, 5), (2, 3), (3, 5), (4, 3),
    (5, 6), (6, 4), (6, 3), (2, 6), (1, 3), (6, 5), (3, 1), (2, 1),
)


@lru_cache(maxsize=5)
def _roots(scale):
    # Root and perfect fifth anchor both the keyboard and the 808 slides.
    # VI in harmonic minor would also put a raised ninth on Auto R&B keys.
    def interval(d, n):
        return theory.degree_pitch(0, scale, d+n) - theory.degree_pitch(0, scale, d)
    return tuple(d for d in range(7) if interval(d, 4) == 7 and interval(d, 1) <= 2)


def _turns(scale, destination):
    roots = _roots(scale)
    for i, j in _APPROACHES:
        a, b = (destination+i) % 7, (destination+j) % 7
        if a in roots and b in roots:
            yield a, b


@lru_cache(maxsize=15)
def _circuits(scale, size):
    """Find short bass lines with an audible tonic and modal color."""
    roots = _roots(scale)
    turns = tuple(_turns(scale, 0))
    result = []
    for steps in permutations(roots[1:], size-1):
        if size > 2 and steps[-2:] not in turns:
            continue
        if size == 4 and steps[:2] not in _turns(scale, steps[-1]):
            continue
        # Put the characteristic note in the triad. The Phrygian half
        # step and harmonic minor leading tone both resolve to the tonic.
        if scale == "phrygian" and steps[-1] != 1:
            continue
        if scale == "harmonic minor" and steps[-1] != 4:
            continue
        if scale == "dorian" and not (3 in steps or 1 in steps):
            continue
        result.append((0, *steps))
    return tuple(result)


def _call(style, scale, mood, feel, lane, rng):
    home, pattern = _STYLES[style]
    rhythms = [pattern, _FEELS.get(feel, "")]
    if lane == "bars":
        rhythms.append("0001 0101 0102")
    if mood in ("dark", "aggressive", "mysterious"):
        rhythms.append("0011 0012")
    elif mood in ("romantic", "emotional", "sad"):
        rhythms.append("0112 0123")
    rhythm = rng.choice(" ".join(rhythms).split())
    if len(_roots(scale)) < 4 and rhythm == "0123":
        rhythm = "0102"
    lines = _circuits(scale, len(set(rhythm)))
    # Alternate entry points let a relative major, subdominant or ii chord
    # carry the first downbeat. Still hear the tonic in the first four bars.
    line = rng.choice(lines)
    if scale != "harmonic minor" and rng.random() >= home:
        choices = [i for i, d in enumerate(line) if d not in (0, 4)]
        if scale == "phrygian" and rhythm == "0102":
            choices = [2]  # bII–i–bII–x keeps the semitone resolution.
        if choices:
            i = rng.choice(choices)
            line = line[i:] + line[:i]
    return [line[int(i)] for i in rhythm]


def _common(a, b):
    """Shared notes between two different diatonic triads."""
    return (0, 0, 2, 1, 1, 2, 0)[(b-a) % 7]


def _answer(call, style, scale, rng):
    a, b, c, d = call
    count = len(set(call))
    # Change the length of a pedal without losing a two-chord sample.
    # When the 808 has already moved on bar three, save the next move
    # for bar eight. An alternating chop can instead settle into 2+2.
    if style != "rnb" and count == 2 and rng.random() < (.62 if style == "trap" else .4):
        return [a, a, a if c == d else d, d]
    # Keep the R&B singer's two-bar cue. On other vamps, occasionally
    # delay the move to the second bass note or bring it a bar forward.
    if style != "rnb" and rng.random() < .28:
        b = c if a == b and c != d else a
    choices = []
    turns = list(_turns(scale, a))
    if style == "trap" or scale == "harmonic minor":
        turns.append((d, d))
    for x, y in turns:
        if (x, y) == (c, d):
            continue
        # A sampled phrase needs a familiar chord in the turn. Give the
        # R&B player room for two new chords after a simpler opening.
        if x not in call and y not in call and (style != "rnb" or count == 4):
            continue
        # Keep a pitch ringing across a change, including the loop seam.
        common = _common(b, x) + _common(x, y) + _common(y, a)
        if not common:
            continue
        # Reuse part of the vamp in the answer. The stripped-down 808
        # gets one new destination more often than an entirely new line.
        echo = x == c or y == d
        weight = 1 + common + (7 if style == "trap" else 2)*echo
        choices.extend([(x, y)] * weight)
    x, y = rng.choice(choices)
    return [a, b, x, y]


def write(style, scale, seed, *, bars=8, mood=None, feel=None, lane=None):
    """Return fresh zero-based degrees, or None outside the supported styles.

    Call only for a new Auto progression. Feed the result through the
    normal flow colors, songcraft.chord_colors and chord palette before any
    player is written. Store the resulting chart; playback needs no writer.
    """
    if style not in _STYLES or scale not in theory.SCALES or bars not in (4, 8):
        return None
    # A fixed seed can audition several styles and pockets. Use an isolated
    # stream per brief; transposition and instrument edits keep the intervals.
    rng = random.Random(f"harmonic_paths:{seed}:{style}:{scale}:{mood}:{feel}:{lane}")
    call = _call(style, scale, mood, feel, lane, rng)
    return call if bars == 4 else call + _answer(call, style, scale, rng)
