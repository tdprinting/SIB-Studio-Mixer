"""Cast complementary instruments without rewriting the requested players."""
from __future__ import annotations

import random

from . import prompt


# The first player carries the hook, the second carries the changes, the
# third answers. A sharp attack works well against a rounder held sound.
_BANDS = {
    "pop": (("bridgegtr", "c5grand", "strings"), ("c5grand", "bridgegtr", "handpan"),
            ("nylon", "cp80", "pizz"), ("handpan", "stage73", "bridgegtr"),
            ("steelgtr", "wurli", "solo"), ("c5grand", "strings", "clean")),
    "westcoast": (("bridgegtr", "wurli", "brass"), ("clavi", "drawbar", "clean"),
                  ("stage73", "bridgegtr", "sax"), ("sax", "pianet", "bridgegtr")),
    "boombap": (("jazzgtr", "wurli", "trumpet"), ("solo", "pianet", "jazzgtr"),
                ("sax", "c5grand", "pizz"), ("bridgegtr", "drawbar", "vibes")),
    "rnb": (("c5grand", "nylon", "cello"), ("handpan", "wurli", "clean"),
            ("jazzgtr", "cp80", "solo"), ("bridgegtr", "pianet", "flute")),
    "drill": (("chimes", "cello", "pizz"), ("c5grand", "strings", "chimes"),
              ("pizz", "cp80", "solo")),
    "float": (("bridgegtr", "wurli", "glass"), ("handpan", "cp80", "nylon"),
              ("c5grand", "jazzgtr", "solo"), ("nylon", "pianet", "handpan")),
    "swing": (("jazzgtr", "pianet", "flute"), ("c5grand", "clean", "vibes"),
              ("handpan", "stage73", "cello"), ("bridgegtr", "wurli", "pizz")),
    "push": (("chimes", "strings", "bridgegtr"), ("c5grand", "cello", "chimes"),
             ("bridgegtr", "cp80", "pizz"), ("pizz", "drawbar", "chimes")),
    "late": (("glass", "c5grand", "bridgegtr"), ("chimes", "cello", "pianet"),
             ("handpan", "nylon", "solo"), ("bridgegtr", "strings", "chimes")),
}
_PARTS = ("melody", "chords", "counter")
_FAMILIES = (
    frozenset("piano grand c5grand felt cp80 fmkeys stage73 pianet wurli clavi epiano tapekeys".split()),
    frozenset("clean guitar jazzgtr bridgegtr steelgtr nylon twang stickgtr".split()),
    frozenset("strings solo cello".split()),
    frozenset("chimes vibes glass kalimba handpan marimba balafon bells alloy".split()),
)


def _family(sid):
    name = sid.partition(":")[-1]
    return next((i for i, group in enumerate(_FAMILIES) if name in group), name)


def same_family(a, b):
    """Would these players have much the same attack and tone?"""
    return _family(a) == _family(b)


def kit_request(text):
    if not prompt.KIT_REQUEST.search(text or ""):
        return None
    clean, excluded, _ = prompt.omissions(text)
    for match in prompt.KIT_REQUEST.finditer(clean):
        kit = prompt.DRUM_KITS[match[1].lower()]
        if "kit:"+kit not in excluded:
            return kit


def allowed_kits(choices, blocked):
    """Keep the original order and weights, removing only declined kits."""
    return tuple(k for k in choices if "kit:"+k not in blocked) if blocked else choices


def backing_players(style, feel, seed):
    """Audition a contrasting trio alongside the usual mood-led session."""
    if style in ("trap", "melodic_trap"):
        family = feel if feel in _BANDS else "float" if style == "melodic_trap" else "push"
    else:
        family = style
    bands = _BANDS.get(family)
    if family == "country":
        bands = (("steelgtr", "c5grand", "solo"), ("harmonica", "nylon", "c5grand"),
                 ("c5grand", "steelgtr", "solo"), ("clean", "guitar", "piano"))
    if not bands:
        return {}
    names = random.Random(seed ^ 0x473D5).choice(bands)
    return {part: "live:"+name for part, name in zip(_PARTS, names)}


def repetition(sounds, recent):
    """A small tie-breaker for recent bands, newest first. Silence never matches."""
    voices = kit = 0.
    repeated_kit = 0
    for age, old in enumerate(recent[:4]):
        if not isinstance(old, dict):
            continue
        shared = {k for k in ("melody", "chords", "drums")
                  if isinstance(sounds.get(k), str) and sounds[k] and isinstance(old.get(k), str)}
        exact = {k for k in shared if sounds[k] == old[k]}
        families = sum(same_family(sounds[k], old[k]) for k in shared if k != "drums")
        # Match the front line and drums independently. A familiar lead
        # two songs ago mustn't hide the sound of yesterday's snare.
        voices = max(voices, (.17*("melody" in exact) + .11*("chords" in exact)
                              + .13*({"melody", "chords"} <= exact)
                              + .06*families) * .68**age)
        if "drums" in exact:
            kit = max(kit, .35 * .55**age)
            if age < 2:
                repeated_kit += 1
    # Always less than the cost of repeating an opening progression. No
    # forced substitutions when the familiar take has the strongest hook.
    return min(.74, 1.3*voices + kit + .12*(repeated_kit == 2))


def cast(sounds, style, feel, seed, pinned, roles, blocked, *, color=False):
    """Keep the existing band's personality and fill vacant or doubled jobs.

    No draws come from the chart or drum writer. Choosing a kit, changing
    the key or locking a player shouldn't silently regenerate a melody.
    """
    family = (feel or ("float" if style == "melodic_trap" else "push")) if style in (
        "trap", "melodic_trap") else style
    bands = _BANDS.get(family)
    if not bands:
        return
    # A directed color has already chosen its own trio. Resolve conflicts
    # but don't replace that trio with the default genre interpretation.
    rng = random.Random(seed ^ 0x7D0C3)
    recast = not color and rng.random() < (.64 if family == "pop" else .35)
    rows = list(bands)
    rng.shuffle(rows)
    # A hybrid trio already gave its synth a specific part. Keep that lead
    # or pad and change the acoustic players around it.
    fixed = {part for i, part in enumerate(_PARTS)
             if part in pinned or i < len(roles) and roles[i] or sounds[part].startswith("synth:")}
    used = {_family(sounds[k]) for k in fixed}
    for i, part in enumerate(_PARTS):
        if part in fixed:
            continue
        original = sounds[part]
        group = _family(original)
        if recast or group in used:
            for row in rows:
                sid = "live:"+row[i]
                if sid not in blocked and _family(sid) not in used:
                    sounds[part] = sid
                    break
        used.add(_family(sounds[part]))
