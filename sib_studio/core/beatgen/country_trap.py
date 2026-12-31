"""Acoustic country phrases over a half-time kit and a syncopated low end."""
from __future__ import annotations

import random
import re


def request(text):
    """Require a named crossover. Adding a sub to an ordinary country song is separate."""
    words = " ".join((text or "").lower().replace("-", " ").split())
    if re.search(r"\b(?:train beat|bluegrass|texas shuffle|western swing|honky tonk|brushes|"
                 r"traditional country|back porch|country rock|country shuffle|"
                 r"(?:no|without|avoid|skip|not) (?:any |a |the )?(?:country )?(?:rap|trap|hip hop))\b", words):
        return False
    return bool(re.search(
        r"\b(?:(?:country|nashville)(?: (?:meets|and|with|x|inspired|style))? (?:trap|rap|hip ?hop)|"
        r"(?:trap|rap|hip ?hop)(?: (?:meets|and|x|inspired|style))? country|"
        r"(?:country|nashville)\b[^.;!?\n]{0,48}\b(?:trap|hip ?hop) (?:drums?|groove|kit|beat))\b", words))


def active(plan):
    return (plan.get("style") == "country" and (plan.get("playing") or {}).get("country") == "trap"
            and not (plan.get("reference") or plan.get("sketch") or plan.get("instrument_clip"))
            and plan.get("sounds", {}).get("drums") != "kit:ref")


def rhythm_bus(plan, part):
    """The drum mics and 808 use the trap mix. A live bass stays with the strings."""
    return (part == "drums" or part == "bass" and plan["sounds"]["bass"] == "synth:808") and active(plan)


def pickup(plan, notes, chord, dest):
    """Play into the incoming register without rubbing against a held guitar grip."""
    from . import theory
    t, d, key, v, slide = notes[-1]
    if slide is not None or key == notes[0][2]:
        return notes
    previous = notes[-2][2]
    goal = 29 + (theory.degree_pitch(plan["root"], plan["scale"], dest)-29) % 12
    if t < 9:
        # Sometimes the last kick of a verse bar is before the backbeat.
        # Keep its octave answer in reach of the next low downbeat.
        if key-goal > 12 and abs(key-12-previous) <= 12:
            return [*notes[:-1], (t, d, key-12, v, None)]
        return notes
    if (abs(key-goal) <= 12 and abs(key-previous) <= 12
            and (d < 1.25 or (key+1) % 12 not in chord)):
        return notes
    scale = theory.scale_notes(plan["root"], plan["scale"])
    # A long reply can stay on the guitarist's third or fifth. For a short
    # pickup prefer a diatonic step into the new bass note.
    choices = [m for m in range(29, 49) if m % 12 in scale and (m+1) % 12 not in chord
               and max(abs(m-previous), abs(m-goal)) <= 12 and (m % 12 in chord or abs(m-goal) <= 2)]
    if not choices:
        return notes
    def cost(m):
        return (3*(m == previous) + 2*(m == goal) + .72*abs(m-goal) + .28*abs(m-previous)
                + (3 if d > 2.5 else .6)*(m % 12 not in chord) + .75*(m % 12 != key % 12))
    return [*notes[:-1], (t, d, min(choices, key=cost), v, slide)]


def band(roles, pinned, seed, *, acoustic=False):
    """Fill empty seats. A named player or a locked channel always owns its part."""
    from . import session
    choices = (("solo", "steelgtr", "banjo"), ("banjo", "guitar", "solo"),
               ("harmonica", "steelgtr", "grand")) if acoustic else (
        ("twang", "steelgtr", "solo"), ("pedalsteel", "steelgtr", "grand"),
        ("solo", "steelgtr", "clean"), ("banjo", "guitar", "pedalsteel"),
        ("clean", "steelgtr", "harmonica"), ("banjo", "steelgtr", "solo"))
    players = random.Random(seed ^ 0xD37C).choice(choices)
    busy = {session.ROLE.get(role, role) for role in roles}
    busy.update(v[5:] for v in pinned.values() if v and v.startswith("live:"))
    for i, (part, player) in enumerate(zip(("melody", "chords", "counter"), players)):
        if part in pinned or i < len(roles) and roles[i]:
            continue
        pool = ("steelgtr", "guitar", "grand") if i == 1 else ("solo", "banjo", "harmonica", "grand")
        name = next((k for k in (player, *pool) if k not in busy), player)
        pinned[part] = "live:"+name
        busy.add(name)


def kit(plan, bar, cut, rng):
    """Hold beat three, answering a repeated guitar figure on alternate sides of it."""
    from .drums import apply_swing, swing_for
    r = plan["rhythm"]
    seed = r["seed"]
    hook = bar.role in ("Hook", "Loop", "Loop A", "Loop B")
    quiet = bar.role in ("Bridge", "Intro", "Outro")
    verse = bar.role == "Verse"
    sparse = plan.get("take") == "Space" or plan["density"] == "open" or plan["energy"] < .78
    busy = plan.get("take") == "Bounce" or plan["density"] == "full"
    i = bar.i + (4 if bar.role == "Loop B" else 0)
    first, late = r["cell"]
    answer = (9, 10, 11, 13)[(seed//5 + bar.visit + i//4) % 4]
    inside = (3, 5, 6, 7)[(seed//11 + bar.visit) % 4]
    # Open the verse around a singer. The second line echoes the same first
    # kick, with a stronger pickup when the full band returns.
    if quiet or bar.role == "Pre-Hook":
        feet = (0, 10) if i % 2 and not bar.last else (0,)
    elif sparse or verse and not bar.visit and i < 4:
        feet = ((0, first), (0,), (0, first), (0, answer))[i % 4]
    else:
        feet = ((0, first, late), (0, answer), (0, first, answer), (0, inside, late))[i % 4]
        if busy or bar.final_hook:
            if i % 4 == 1:
                feet = (0, inside, answer)
            if feet[-1] <= 11:
                feet += (14,)
        if verse and i % 4 == 3 and not busy:
            feet = (0, late)
    amount = plan.get("humanize", .2)
    swing = swing_for(plan)
    hits = []

    def add(t, name, v):
        if 0 <= t < cut and apply_swing(t, swing) < cut:
            hits.append((t, name, round(v+rng.uniform(-6, 6)*amount)))

    for t in feet:
        add(t, "kick", (116 if not t else 103 if t < 12 else 94) - (12 if quiet else 5 if verse else 0))
    lag = min(.11, 11*amount*plan["bpm"]/15000)
    # A rim on the stripped-down passages, a recorded clap at the chorus.
    hand = "rim" if quiet or verse and not bar.visit and i < 4 else "clap" if hook else "snare"
    add(8+lag, hand, 111 if hook else 88 if hand == "rim" else 101)
    if hook and not i and not sparse:
        add(0, "crash", 88 if bar.final_hook else 74)
    eighths = not (quiet or sparse and i % 2 or verse and not bar.visit and i < 2)
    for t in range(0, 16, 2 if eighths else 4):
        if t == 8 and not busy:
            continue
        if hook and t == 14 and i % 4 == 2 and not sparse and r["fills"] != "off":
            add(t, "openhat", 69)
        else:
            add(t, "hat", (75 if not t % 4 else 54) + (6 if t in feet else 0) - (8 if quiet else 0))
    if (not sparse and not quiet and r["fills"] != "off" and
            (bar.last or r["fills"] == "more" and i % 2 or r["fills"] == "auto" and i % 8 == 7)):
        # A ghost on the way back to one. Keep the last half-beat clear
        # when the arrangement calls for a stop before the chorus.
        for t, v in ((cut-3, 49), (cut-2, 74)):
            if t >= 10 and t not in feet:
                add(t, "snare", v)
    return sorted(hits)


def fingerstyle(plan, bar, grip, strings, bass, front, swing):
    """A quiet two-finger answer to a long 808, played inside the current grip."""
    from . import country_lines, drums
    if (not active(plan) or not country_lines.enabled(plan)
            or plan["sounds"].get("bass") != "synth:808" or plan["density"] != "balanced"
            or plan["sounds"]["chords"] not in ("live:steelgtr", "live:guitar", "live:nylon")
            or plan.get("take") == "Space" or plan["design"].get("lean")
            or not plan.get("humanize") or plan.get("vocal_hook") or bar.cut < 16
            or (plan.get("guitar") or {}).get("mode") != "auto"
            or not bass or len(grip) < 2 or bar.last):
        return []
    phase = bar.i % 4
    if bar.role == "Verse":
        if front or phase % 2:
            return []
    elif bar.role != "Hook" or not bar.visit or phase != 1 or len(front) > 2:
        return []

    lower, upper = grip[0], grip[-1]
    if (strings[lower] >= strings[upper] or lower < 46
            or not set(bar.guides).issubset({lower % 12, upper % 12})):
        return []
    # Leave the half-time clap alone. When the sub moves in the back
    # half of the bar, play the returning string with it, never after it.
    off = (4, 6)[(plan["design"]["motif"]+bar.phrase+bar.visit) % 2]
    late = next((round(a) for a, _, _ in bass if 9 <= a < 13.6), 10)
    reply = phase == 2 or bar.final_hook
    if front:
        off = late
        if any(a < 15 and b > drums.apply_swing(off, swing)-.5 for a, b, _ in front):
            return []
    if any(a < 9 and abs(key-lower) in (0, 1, 11, 13) for a, _, key in front):
        return []
    ring = min(15.25, off+6.5)
    gestures = [((lower,), 0, 8.25 if reply else 9.75, -2, False),
                ((upper,), off, ring, -6 if not front else -10, False)]
    if reply and not front:
        gestures.append(((lower,), late, min(15.6, late+3.7), -11, False))
    return gestures


def guitar(plan, bar, seed, low, alternate, strings):
    """Thumb and two treble strings in the verse; open the grip for the refrain."""
    hook = bar.role in ("Hook", "Loop", "Loop A", "Loop B")
    short = plan.get("take") == "Space" or plan["density"] == "open"
    accent = (3, 6, 5, 6)[(seed+bar.i % 2) % 4]
    answer = (11, 10, 12, 10)[(seed//7 + bar.i % 2 + bar.visit) % 4]
    if hook:
        hits = [(0, 5.7, 87, strings), (accent, 1.65, 69, strings[-1:-4:-1])]
        if not short or bar.i % 2 == 0:
            hits.append((answer, 3.15, 78, strings[-4:]))
        if (bar.final_hook or plan.get("take") == "Bounce") and answer <= 11 and not bar.last:
            hits.append((14, 1.34, 63, strings[-1:-3:-1]))
        return hits
    thumb = alternate if bar.i % 2 and bar.visit else low
    hits = [(0, 7.1, 80, [thumb]), (accent, 4.65, 70, strings[-2:])]
    if bar.i % 4 != 3 and (not short or bar.i % 2 == 0):
        hits.append((answer, 3.25, 65, strings[-3:-1] or strings[:1]))
    return hits
