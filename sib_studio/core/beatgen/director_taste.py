"""Remember performed choices, separately for each genre, on this device.

A vote is a handful of signed counts. There is no fitted model, recording,
filename, lyric, or device-dependent inference. Whole-song votes also feed
BeatBrain. A targeted vote changes only the requested family of decisions.
"""
from __future__ import annotations

import math
import random
from statistics import median

from . import drums

FOCUS = {"song": "Whole beat", "groove": "Drums & bass", "hook": "Melody & chords",
         "space": "Vocal space & contrast", "mix": "Mixer balance"}
_FAMILIES = {"groove": ("feet", "top", "push", "bass"), "hook": ("call", "motion", "gate", "pace", "register"),
             "space": ("verse", "lift")}
_WORDS = {
    "feet": ("few kicks", "a steady kick", "busy kick patterns"),
    "top": ("light hats", "steady hats", "fast hats"),
    "push": ("grounded kicks", "syncopated kicks", "offbeat kicks"),
    "bass": ("short bass notes", "a pulsing bass", "long bass notes"),
    "call": ("short calls", "four-note calls", "longer calls"),
    "motion": ("rising lines", "falling lines", "repeated notes", "wide leaps"),
    "gate": ("clipped notes", "connected notes", "held notes"),
    "pace": ("a held chord", "two chord centers", "moving harmony"),
    "register": ("low lead", "middle register", "high lead"),
    "verse": ("open verses", "short verse replies", "a flowing verse lead"),
    "lift": ("a steady band", "a gentle lift", "a big hook entrance"),
}


def _bucket(x, a, b):
    return 0 if x < a else 1 if x < b else 2


def _notes(rows, start, width):
    # A sustained lead across the bar line still occupies vocal space.
    cells = set()
    for t, d, _, v, *_ in rows:
        if v >= 38 and t+d > start and t < start+width:
            lo = max(0, round(2*(t-start)))
            hi = min(2*width, round(2*(t+d-start)))
            cells.update(range(lo, hi))
    return cells


def room(score, start, width):
    lead = _notes(score["melody"], start, width)
    reply = _notes(score["counter"], start, width)
    return len(lead | reply)/(2*width), len(lead & reply)/(2*width)


def played(plan):
    """Match the comparison passage, or use the actual custom score."""
    from . import engine, producer
    if plan.get("custom_sections"):
        score, bars = engine.arrange(plan)
        return score, min(128, 16*bars)
    score, width = producer._preview(plan)
    return score, width or (128 if plan.get("length") == "loop8" else 64)


def drum_grids(score, width):
    """A drag or a three-stroke roll occupies one sequencer cell."""
    cells = {v: [0]*16 for v in drums.VOICES}
    struck = {drums._slot(t, name) for t, name, v in score["drums"] if v >= 27}
    for bar, name, offset in struck:
        if name in cells and bar*16 < width:
            cells[name][offset] += 1
    return {name: [round(n/max(1, width//16), 4) for n in row] for name, row in cells.items()}


def describe(plan, score, width):
    """Small comparable traits of the played hook and the first verse."""
    out = {}
    kicks = [t for t, key, v in score["drums"] if key == "kick" and v >= 43 and 0 <= t < width]
    high = [t for t, key, v in score["drums"] if key in ("hat", "openhat", "shaker", "pedal")
            and v >= 29 and 0 <= t < width]
    if kicks:
        out["feet"] = _bucket(len(kicks)*16/width, 2.35, 3.45)
        out["push"] = _bucket(sum(bool(round(t) % 4) for t in kicks)/len(kicks), .4, .7)
    if high or kicks:
        out["top"] = _bucket(len(high)*16/width, 5, 9.5)
    lows = [length for t, length, *_ in score["bass"] if 0 <= t < width]
    if lows:
        out["bass"] = _bucket(median(lows), 2.6, 5)
    line = sorted((t, note, length) for t, length, note, v, *_ in score["melody"]
                  if 0 <= t < width and v >= 35)
    if line:
        first = [(t, note) for t, note, _ in line if t < 32]
        if first:
            out["call"] = _bucket(len({round(t*2) for t, _ in first}), 4, 5)
        if len(first) >= 2:
            dy = first[1][1]-first[0][1]
            out["motion"] = 3 if abs(dy) >= 5 else 2 if not dy else 1 if dy < 0 else 0
        out["gate"] = _bucket(median(d for _, _, d in line), 1.7, 3.7)
        from . import director_register
        if len(line) >= 3 and director_register.eligible(plan):
            out["register"] = _bucket(median(m for _, m, _ in line), 63, 72)
    if plan.get("progression") and score["chords"]:
        prog = plan["progression"]
        distinct = len(set(prog))
        out["pace"] = (0 if distinct == 1 or max(prog.count(v) for v in set(prog)) >= .75*len(prog)
                       else 1 if distinct == 2 else 2)
    if getattr(score, "verse", None) is not None:
        hook = room(score, 0, width)[0]
        verse = room(score, width, 64)[0]
        out["verse"] = _bucket(verse, .065, .22)
        out["lift"] = _bucket(hook-verse, .08, .30)
    return out


def agreement(score, width, guide):
    """How well do the band's *stresses* agree with this study?

    Compare proportions on a common clock. A printed drum roll is one slot.
    Weight the kick and backbeat separately so a dense top cannot overwhelm
    them. A guide can have head movement without unbroken hi-hats.
    """
    ref = guide.get("grids") or {}
    seen = drum_grids(score, width)
    fit = weight = 0.
    def cosine(a, b):
        mag = math.sqrt(sum(v*v for v in a)*sum(v*v for v in b))
        return sum(x*y for x, y in zip(a, b))/mag if mag else 0.
    def hands(g):
        return [max(x, y) for x, y in zip(g.get("snare", ()), g.get("clap", ()))]
    for w, a, b in ((.34, ref.get("kick"), seen["kick"]), (.24, hands(ref), hands(seen)),
                    (.13, ref.get("hat"), seen["hat"])):
        if a and max(a) > .14:
            fit += w*cosine(a, b)
            weight += w
    accents = guide.get("music", {}).get("accents")
    if accents and any(x >= 2 for x in accents):
        rhythm = [0.]*32
        for part in ("melody", "chords"):
            for t, _, _, v, *_ in score[part]:
                if 0 <= t < width and v >= 40:
                    pos = round(t)%32
                    rhythm[pos] = max(rhythm[pos], v)
        strong = [max(0, x-1) for x in accents]
        fit += .29*cosine(strong, rhythm)
        weight += .29
    return fit/max(.5, weight)


def record(taste, traits, liked, focus):
    """An unlike cancels a like on the same trait. Limit long-term inertia."""
    keys = _FAMILIES.get(focus, tuple(_WORDS))
    book = taste.setdefault("performance", {})
    if not isinstance(book, dict):
        return
    for name in keys:
        if name not in traits:
            continue
        choice = str(traits[name])
        row = book.setdefault(name, {})
        if isinstance(row, dict):
            old = row.get(choice)
            n = old if type(old) is int and -8 <= old <= 8 else 0
            row[choice] = min(8, max(-8, n + (1 if liked else -1)))


def preferences(brain, style):
    """Read only known counters from a device's local memory."""
    if brain is None or not hasattr(brain, "style_stats"):
        return {}
    stats = brain.style_stats(style)
    taste = stats.get("taste") if isinstance(stats, dict) else None
    book = taste.get("performance") if isinstance(taste, dict) else None
    clean = {}
    if isinstance(book, dict):
        for name, words in _WORDS.items():
            row = book.get(name)
            if not isinstance(row, dict):
                continue
            counts = [v if type(v := row.get(str(i))) is int and -8 <= v <= 8 else 0
                      for i in range(len(words))]
            if max(counts) > min(counts):
                clean[name] = counts
    return clean


def weight(prefs, key, i):
    counts = prefs.get(key)
    if counts:
        # Temper a single opinion. A preference common to all takes is neutral.
        return math.tanh((counts[i] - sum(counts)/len(counts))*.42)
    return 0.


def score_traits(prefs, traits):
    if not prefs:
        return 0.
    match = [weight(prefs, key, traits[key]) for key in prefs if key in traits]
    return 1.25*sum(match)/max(2, len(match))


def summary(prefs, *, limit=3):
    """Show only choices the user has actually voted for or against."""
    rows = []
    for key, counts in prefs.items():
        i = max(range(len(counts)), key=lambda j: (abs(counts[j]), counts[j]))
        rows.append((abs(counts[i]), ("" if counts[i] > 0 else "avoid ") + _WORDS[key][i]))
    return " · ".join(s for _, s in sorted(rows, key=lambda v: -v[0])[:limit])


def suggest(prefs, seed, ask):
    """Occasionally start a freehand call with a favorite gesture."""
    if not prefs or ask.get("keep"):
        return
    rng = random.Random(seed ^ 0x712E9)
    for name, key, choices in (("call", "count", (3, 4, 5)), ("motion", "shape", ("rise", "fall", "pulse", "reach")),
                               ("gate", "gate", ("short", None, "ring")),
                               ("register", "register", ("low", None, "high"))):
        if name not in prefs or key in ask:
            continue
        power = max(abs(weight(prefs, name, j)) for j in range(len(choices)))
        if rng.random() < .7*power:
            winner = rng.choices(choices, [2**(2.2*weight(prefs, name, i)) for i in range(len(choices))])[0]
            if winner is not None:
                ask[key] = winner
