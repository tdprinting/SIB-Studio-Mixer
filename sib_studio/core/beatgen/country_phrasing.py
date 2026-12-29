"""Cadences for the generated country singer."""
from __future__ import annotations

from . import songcraft


def cadence(plan, bar, source, chord, vocal, feature=False):
    """Keep one vowel when the final country resolution supersedes a turn.

    vocal_phrasing.ending splits the last source note into A–B–A. On the
    last chorus country.refrain lands early, replacing B–A with A. A second
    attack on that pitch starts a new syllable in singing._phrases. Tie only
    the two pieces of that one source note, after harmony has been written.
    """
    if ((plan.get("design") or {}).get("country_phrasing") != 1
            or bar.role != "Hook" or not bar.final_hook or not bar.last or bar.i % 8 != 7
            or feature or not source or not chord or not (plan.get("vocal_hook") or {}).get("vary")
            or plan.get("fixed_harmony") or plan.get("custom_sections")
            or {"counter", "melody", "chords"}.intersection(plan.get("edited_parts", ()))
            or not songcraft.sung_country(plan)):
        return vocal
    leads = [i for i, n in enumerate(vocal) if n[4] == "lead"]
    if len(leads) < 2:
        return vocal
    i, j = leads[-2:]
    t, d, m, v, role = vocal[i]
    u, length, pitch, level, _ = vocal[j]
    # Separate source attacks, breaths, accented repeats and passing notes
    # keep their articulation. Neither the chart nor a soloist follows us.
    start, duration, _, _ = source[-1]
    if (t != start or not start < u < start+duration or pitch != m or m % 12 not in chord or level > v
            or abs(t+d-u) > .00001 or u+length > bar.cut+.00001):
        return vocal
    held = (t, round(u+length-t, 5), m, v, role)
    return [*vocal[:i], held, *vocal[i+1:j], *vocal[j+1:]]
