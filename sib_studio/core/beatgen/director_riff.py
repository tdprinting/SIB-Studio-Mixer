"""A one-bar signature, set against the changing chords of a longer phrase.

Only the rhythm of the original accents can guide the choice of pocket.
Write actual lead notes into the same editor roll as a two-bar theme. The
player can then quote or omit the phrase as the arrangement opens up.
"""
from __future__ import annotations

import random
import re

from . import director_theme as theme, drums, phrases, registers, session_phrasing, theory


# A short group and a landing. Leave different gaps for the answer.
_CELLS = {
    2: ((0, 6), (2, 8), (0, 10), (4, 10), (0, 4)),
    3: ((0, 2, 6), (0, 3, 6), (2, 4, 10), (0, 6, 10), (0, 4, 7), (4, 6, 10)),
    4: ((0, 2, 4, 10), (0, 2, 6, 9), (0, 3, 6, 12), (2, 4, 7, 10), (0, 4, 6, 10), (2, 5, 8, 12)),
    5: ((0, 2, 4, 7, 12), (0, 3, 6, 8, 10), (2, 4, 6, 10, 12), (0, 2, 6, 8, 11)),
    6: ((0, 2, 4, 6, 10, 12), (0, 2, 4, 7, 9, 12), (0, 3, 5, 8, 10, 12)),
}
_SHORT = re.compile(
    r"\b(?:(?:one|1)[ -]bar(?: [\w-]+){0,3} (?:riff|hook|loop|motif|phrase|melody|call|figure)|"
    r"ostinato|looping(?: [\w-]+){0,2} (?:riff|hook|piano|keys|melody|motif)|"
    r"(?:riff|melody|hook|phrase|motif)(?: that)?(?: repeats?)? every bar)\b", re.I)
_LONG = re.compile(r"\b(?:(?:two|four|eight|[248])[ -]bar (?:\w+ ){0,2}(?:riff|hook|phrase|melody|motif)|"
                   r"(?:no|avoid|without) (?:a |the )?(?:repeating |looping |one[ -]bar |1[ -]bar |ostinato))", re.I)
_SLOW = ("live:solo", "live:strings", "live:horn", "live:cello", "live:brass", "live:sax", "live:trumpet")


def request(plan, ask, guide, *, prefer=False):
    """A written duration wins. In auto, listen for the same pickup in both halves."""
    text = plan.get("idea") or ""
    if _LONG.search(text) or ask.get("keep") or plan.get("vocal_hook"):
        return
    pulse = ((guide or {}).get("music") or {}).get("accents", ())
    if len(pulse) != 32:
        pulse = (0,)*32
    accent = [min(x, y) for x, y in zip(pulse, pulse[16:])]
    if _SHORT.search(text) or (prefer and not (ask.get("hold_first") or ask.get("gate") == "ring")):
        return accent
    if (ask.get("count") or ask.get("hold_first") or ask.get("gate") == "ring" or plan.get("fixed_harmony")
            or plan["sounds"]["melody"] in _SLOW or plan.get("style") == "country"
            or plan.get("density") != "balanced"):
        return
    # A common downbeat and backbeat alone do not imply a melodic riff.
    if guide:
        if (sum(x > 0 for x in accent) >= 3 and sum(accent) >= 5
                and any(accent[i] for i in (2, 3, 5, 6, 7, 9, 10, 11, 13, 14))
                and plan["seed"] % 3 != 2):
            return accent
    elif plan["seed"] % 13 in (2, 9) and plan["style"] in ("trap", "melodic_trap", "boombap", "detroit",
                                                            "westcoast", "rnb", "pop", "drill"):
        return accent


def _pattern(ask, rng):
    count = ask.get("count") or rng.choice((2, 3, 3, 4) if ask["mode"] == "space" else (3, 4, 4, 5))
    pool = list(_CELLS[count])
    rng.shuffle(pool)
    focus = ask["riff"]
    def cost(row):
        match = sum(focus[t] for t in row) + .8*(ask.get("accent") in row)
        if ask.get("syncopate"):
            match += 1.65*sum(bool(at % 4) for at in row)
        return match
    return max(pool, key=cost)


def _answer(first, shape, notes, harmony, keys):
    """Build two pairs of calls and an open fourth bar before returning home."""
    start = notes[0]
    out = [(first, notes)]
    intervals = [b-a for a, b in zip(notes, notes[1:])]
    for i in range(1, len(harmony)):
        cells = list(first)
        line = list(notes)
        turn = i%4 == 3
        if turn and len(line) >= 3:
            # A shorter response ending on the current harmony. Never copy
            # a passing note from an earlier chord into the last position.
            del cells[-2], line[-2]
            cells[-1] = max(cells[-2]+2, min(12, cells[-1]-2 if i == 3 else cells[-1]+2))
        elif i == 6 and len(line) >= 4:
            del cells[1], line[1]
        aim = [b-a for a, b in zip(line, line[1:])]
        if turn:
            aim[-1] = -3 if intervals[0] >= 0 else 3
        steps = tuple(16*i+t for t in cells)
        carry = out[-1][1][-1]
        if (not turn and i != 6 and harmony[i] == harmony[0] and abs(carry-start) <= 7
                and (i % 2 or len(notes) == 2 or shape == "pulse")):
            pitch = notes
        else:
            if i == 2 and len(aim) > 1:
                aim[-1] = -2 if aim[-1] >= 0 else 2
            pitch = session_phrasing._sing(steps, harmony, keys, start, aim,
                                           prior=carry, after=start if turn else None, model=line)
        if not pitch:
            return
        out.append((steps, pitch))
    return out


def develop(plan, ask):
    source, bars = plan["melody"], plan["loop_bars"]
    if not source or bars not in (4, 8):
        return
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    chords = [set(row) & scale for row in phrases.harmony(plan["chords"], bars)]
    if not all(chords):
        return
    rng = random.Random(plan["seed"] ^ 0x497A)
    steps = _pattern(ask, rng)
    sound = plan["sounds"]["melody"]
    lo, hi = registers.lead_bounds(sound)
    keys = [k for k in range(lo, hi+1) if k%12 in scale]
    shape = ask.get("shape") or rng.choice(("rise", "fall", "dip", "reach", "turn", "pulse"))
    anchor = max(lo+3, min(hi-4, source[0][2]))
    options = theme._openings(steps, chords, keys, anchor, shape)
    for notes in options:
        if abs(notes[0]-notes[-1]) > 7:
            continue
        take = _answer(steps, shape, notes, chords, keys)
        if take:
            break
    else:
        return
    gate = ask.get("gate")
    loud = max(73, min(92, max(row[3] for row in source[:6])))
    levels = (0, -5, -1, -8, 2, -4, 0, -6)
    result = []
    for i, (times, pitches) in enumerate(take):
        line = session_phrasing._play(times, pitches, loud+levels[i], chords, gate != "ring", gate == "ring",
                                      ask["mode"] == "space" and gate != "ring")
        result.extend(line)
    kind = "wait" if steps[0] else "push" if any(t%2 for t in steps) else "skip"
    return phrases.swing_releases(result, drums.swing_for(plan)), kind, shape, len(steps)
