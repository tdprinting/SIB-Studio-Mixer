"""Local starting levels from an explicit Learn mix. No faders move on save."""
from __future__ import annotations

from copy import deepcopy
from math import isfinite, log10
from statistics import median

LANES = ("drums", "bass", "chords", "melody", "counter")
_LABEL = {"drums": "drums", "bass": "bass", "melody": "lead", "counter": "replies", "chords": "chords"}


def clean(raw):
    """Store relative levels in tenths of a decibel, bounded in either direction."""
    if not isinstance(raw, dict):
        return {}
    return {k: raw[k] for k in LANES if type(raw.get(k)) is int and 0 < abs(raw[k]) <= 30}


def preferences(brain, style):
    rows = getattr(brain, "data", {}).get("mix_preferences")
    return clean(rows.get(style)) if isinstance(rows, dict) else {}


def summary(profile):
    return " · ".join(f"{_LABEL[k]} {v/10:+g} dB" for k, v in clean(profile).items())


def _read(plan):
    from . import director_moves, engine
    events, width = engine.arrange(plan)
    excluded = engine.mix_mutes(plan) | engine.voices.vocal_parts(plan)
    moves = director_moves.active(plan, engine.sections(plan))
    levels = {}
    for key in LANES:
        gain = (plan.get("gains") or {}).get(key, 1.)
        if key in excluded or not events.get(key):
            continue
        if type(gain) not in (int, float) or not isfinite(gain) or gain <= 0.:
            continue
        # A specific verse fade, a duck or a single louder snare is not
        # a vote to change this entire instrument on future songs.
        user = sum(m["amount"] for m in moves if m["action"] == "level"
                   and m["lane"] in (key, "all") and m["windows"] == [[0, width]])
        levels[key] = 20.*log10(gain) + user
    if len(levels) < 2:
        raise ValueError("Play at least two instruments together to teach their balance.")
    center = median(levels.values())
    result = clean({k: max(-30, min(30, round(10*(db-center)))) for k, db in levels.items()})
    if not result:
        raise ValueError("Move a part fader or change its level for the full song first.")
    return result


def teach(brain, plan, remember):
    """Replace only the settings for this genre. Never count a fader as a style vote."""
    style = plan["style"]
    if not remember and not preferences(brain, style):
        raise ValueError("No saved mix for this genre.")
    levels = _read(plan) if remember else None
    previous = deepcopy(brain.data)
    try:
        book = brain.data.setdefault("mix_preferences", {})
        if remember:
            book[style] = levels
        else:
            book.pop(style, None)
        brain.save()
    except (OSError, TypeError, ValueError):
        brain.data = previous
        raise
    return ("Saved starting levels · " + summary(levels) if remember
            else "Starting levels cleared. Current beat and other genres kept.")


def apply(plan, brain, locked):
    """Seeded takes, an explicit fader, imported performances and singers stay independent."""
    from . import voices
    d = plan["director"]
    if not brain or d.get("preserve") or plan.get("vocal_hook") or plan.get("vocal_fit"):
        return
    saved = preferences(brain, plan["style"])
    if not saved:
        return
    skip = set(locked) | voices.vocal_parts(plan) | set(plan["design"].get("omit_parts", ()))
    profile = {k: db for k, db in saved.items() if k not in skip}
    if profile:
        d["initial_mix"] = profile
        plan["gains"] = dict(plan["gains"], **gains(profile))


def gains(profile):
    # Both interfaces use whole percentages. A second Learn has a fixed point.
    return {key: round(10**(db/200.), 2) for key, db in clean(profile).items()}


def manual(gain, previous):
    """An untouched starting level is never a request to carry it into another genre."""
    learned = gains(((previous or {}).get("director") or {}).get("initial_mix"))
    base = (previous or {}).get("gains", {})
    return {k: v for k, v in gain.items() if v != base.get(k, 1.) or (v != 1. and v != learned.get(k))}
