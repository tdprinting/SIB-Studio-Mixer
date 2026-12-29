"""Complete a four-bar instrumental phrase using the lead's opening accents."""
from __future__ import annotations

import random

from . import phrases


def _accents(head, answer, rng, slow):
    """Echo the pickup, contract an interval or wait for the second accent."""
    pickup = min(5, round(head[0][0] % 16))
    next_hit = head[1][0]-head[0][0] if len(head) > 1 else 4
    gap = max(2, min(6, round(next_hit / 2 if next_hit > 7 else next_hit)))
    reply = min(6, round(answer[0][0] % 16)) if answer else 2
    start = rng.choice((0, pickup, reply, 2 if pickup == 0 else pickup))
    # A single long answer is part of the vocabulary, especially at low
    # tempos. Sometimes the downbeat belongs entirely to the bass.
    if rng.random() < (.32 if slow else .14):
        return (rng.choice((start, gap, reply, 0)),)
    if start >= 5:
        start = max(0, start-gap)
    end = min(8, start+rng.choice((gap, gap, max(2, 8-gap), 3, 5)))
    return start, end


def write(notes, chords, bars, seed, *, slow=False):
    """Keep the take's opening and destinations; leave beat four open for a reply."""
    groups = [[] for _ in range(bars)]
    for note in notes:
        groups[int(note[0] // 16)].append(note)
    harmony = phrases.harmony(chords, bars)
    if not groups[0]:
        return notes
    for i in range(3, bars, 4):
        old, chord = groups[i], harmony[i]
        if not old or len(chord) < 2:
            continue
        # Keep a written turn into the landing. These passing tones give
        # the strings a cue to lift, and the slow player's syncopated
        # two-note response already has its own pickup.
        if (len(old) >= 3 and (slow or any(n[2] % 12 not in chord for n in old[:-1]))
                or slow and len(old) == 2 and old[0][0] % 16):
            continue
        head = groups[i-3] or groups[0]
        answer = groups[i-2]
        prev = (groups[i-1] or answer or head)[-1][2]
        rng = random.Random(seed ^ (0xC432+i*13))
        rhythm = _accents(head, answer, rng, slow)
        # On the second pass keep a different resolution when the first
        # phrase had the same reply. Never add a new pickup to a silent bar.
        if i >= 7 and rhythm == tuple(t % 16 for t, *_ in groups[i-4]):
            rhythm = (rhythm[-1],) if len(rhythm) == 2 else (0, max(3, rhythm[0]))
        dest = phrases.nearest(old[-1][2], chord, 55, 81)
        offset = 16*i
        result = []
        if len(rhythm) == 2:
            # Move in the opposite direction to the first interval. Favor
            # a common tone with the call over a wide leap to a new pitch.
            rise = next((m-head[0][2] for _,_,m,_ in head if m != head[0][2]), dest-prev)
            aim = dest + (1 if rise >= 0 else -1)*min(5, max(2, abs(rise)))
            choices = [m for m in range(max(55, dest-7), min(81, dest+7)+1)
                       if m % 12 in chord and m != dest]
            if choices:
                def cost(m):
                    return (abs(m-aim) + .5*abs(m-prev) + 2.4*max(0, abs(m-prev)-6)
                            + 2*(m == prev) - 1.2*(m % 12 == head[0][2] % 12))
                pitch = min(choices, key=cost)
                gate = (rhythm[1]-rhythm[0]) * rng.choice((.61, .78, .88))
                result.append((offset+rhythm[0], round(gate, 3), pitch, max(48, old[0][3]-7)))
        landing = rhythm[-1]
        strength = min(111, max(67, old[-1][3]+(5 if result else 0)))
        stop = rng.choice((9.5, 10.5, 11.5) if slow else (9.75, 10.5, 11.75))
        result.append((offset+landing, min(stop-landing, 6.5 if slow else 7.75), dest, strength))
        groups[i] = result
    return [note for group in groups for note in group]
