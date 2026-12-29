"""Instrumental breaks for the recorded guitar and pedal steel players."""
from __future__ import annotations

import random

from . import drums, phrases, theory


def enabled(plan):
    return ((plan.get("design") or {}).get("solo_phrasing") in (1, 2)
            and (plan.get("guitar") or {}).get("version") == 3
            and plan.get("writing") == 1 and bool(plan.get("rhythm"))
            and plan.get("density") != "original"
            and not (plan.get("reference") or plan.get("instrument_clip") or plan.get("sketch"))
            and plan["sounds"].get("drums") != "kit:ref")


def _rhythm(style, hook, rng, group):
    """Give the third bar the first bar's pickup, then change the landing."""
    if style == "steel":
        heads = ((0, 4), (2, 6), (0, 6), (2, 8), (4, 8), (0, 8), (0, 4), (2, 6))
        tails = ((8,), (10,), (12,), (8, 12))
        replies = ((0, 6), (2, 6), (0, 4, 8), (2, 8), (4, 8), (0, 8))
    elif style == "picked":
        heads = ((0, 2), (0, 4), (2, 4), (0, 3), (2, 6), (0, 6), (2, 4, 6), (0, 2, 4))
        tails = ((6, 10), (8, 12), (6, 8, 10), (8, 10), (6, 8, 12), (8,), (10,))
        replies = ((0, 4, 6), (2, 4, 8), (0, 2, 6), (2, 6), (0, 3, 6, 8),
                   (2, 4, 6, 8), (0, 4, 8), (0, 2, 4, 8))
    else:
        heads = ((0, 4), (0, 5), (2, 6), (3, 6), (0, 3), (3, 7), (2, 5), (0, 6))
        tails = ((8,), (10,), (11,), (8, 11), (9, 12), (7, 10))
        replies = ((0, 6), (2, 7), (0, 4, 7), (3, 6), (0, 3, 8), (2, 5, 8), (0, 5))
    # Borrow the two opening attacks when the rhythm suits this player.
    # A banjo roll is too close for the steel's volume pedal to open.
    head = rng.choice(heads)
    opening = tuple(round(t) for t, *_ in hook[:2])
    gap = 4 if style == "steel" else 2
    if (len(opening) == 2 and 0 <= opening[0] <= 4 and opening[1] <= 7
            and opening[1]-opening[0] >= gap and rng.randrange(3) == 0):
        head = opening
    tails = {tuple(t for t in tail if t >= head[-1]+gap) for tail in tails}
    endings = sorted(tail for tail in tails if tail)
    call = head+rng.choice(endings)
    echo = rng.choice([head+tail for tail in endings if head+tail != call] or [head])
    reply = rng.choice(replies)
    close = rng.choice([r for r in replies if r != reply])
    # An eight-bar solo can answer the first four one register higher.
    if group % 2:
        return echo, close, call, reply
    return call, reply, echo, close


def _pitches(plan, target, hook, lengths, previous, style, position, group, rng):
    """Phrase in scale steps but resolve held notes and cadences into the grip."""
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    low = 58 if style == "steel" else 55
    notes = [m for m in range(low, 80) if m % 12 in scale]
    tones = [m for m in notes if m % 12 in target] or notes
    root = hook[0][2]
    jump = next((m-root for _,_,m,_ in hook[1:5] if m != root), 3)
    direction = 1 if jump > 0 else -1
    interval = 1 if abs(jump) <= 2 else 2 if abs(jump) <= 5 else 3
    # Rising call, answering phrase, higher reprise, then a homeward line.
    # Retain the direction of the actual hook even if it begins on a pickup.
    contour = ((0, interval, 1, 2, 0, 1), (1, 0, -1, -2),
               (0, interval, 1, 3, 2, 1), (1, 0, -1, -2))[position]
    home = 60+(root-60) % 12
    center = home + (0, -2, 4, -1)[position] + 2*(group % 2)
    center += rng.choice((-2, 0, 0, 2))
    origin = min(range(len(notes)), key=lambda i: abs(notes[i]-center))
    # Consider the destination and approach together. Otherwise the nearest
    # fret for a held note can box the next two attacks into the same pitch.
    paths = {previous: (0., ())}
    safe = [m for m in notes if m in tones or
            (m-1) % 12 not in target and (m+1) % 12 not in target]
    for j, length in enumerate(lengths):
        goal = notes[max(0, min(len(notes)-1, origin+direction*contour[j]))]
        inside = j and j+1 < len(lengths)
        # Let a ninth or sixth sing briefly between chord tones. Keep
        # semitone approaches short enough to resolve under one pick.
        seconds = length*15/plan["bpm"]
        candidates = (notes if inside and seconds <= .24 else
                      safe if inside and seconds <= .76 else tones)
        choices = {}
        for m in candidates:
            color = m not in tones
            fee = abs(m-goal)*.72 + 1.8*(color and m not in safe)
            best = None
            for old, (cost, path) in paths.items():
                move = abs(m-old) if old is not None else 0
                change = .26*move + 1.4*max(0, move-4) + 12*max(0, move-7)
                change += 12*(m == old)
                if j and old not in tones:
                    # Resolve the color by step, especially after a lean
                    # against a ringing open string.
                    change += 4*max(0, move-2) + 3*color
                if j:
                    change += 2.*((m-old)*direction*(contour[j]-contour[j-1]) < 0)
                if j >= 2 and m == path[-2] and move >= 3:
                    change += 2.5
                item = cost+change+fee, (*path, m)
                if best is None or item < best:
                    best = item
            choices[m] = best
        paths = choices
    return min(paths.values())[1]


def write(plan, bar, target, hook, previous, player):
    """Use a separate seed so a new solo leaves the song and rhythm section intact."""
    country = (plan.get("playing") or {}).get("country")
    steel = plan["sounds"][player] == "live:pedalsteel"
    style = "steel" if steel else "picked" if country else "space"
    measure = bar.i if bar.role != "Hook" else bar.i-max(0, bar.size-4)
    group, position = divmod(measure, 4)
    seed = plan["design"].get("solo_seed", plan["guitar"]["seed"])
    rng = random.Random(seed ^ 0xA843 ^ (bar.visit << 15))
    clock = _rhythm(style, hook, rng, group)
    # Leave the end of the answer for a band reply or a pre-hook drop.
    end = min(bar.cut, (14.6, 11.6, 15.25, 13.65)[position])
    sw = drums.swing_for(plan)
    times = [t for t in clock[position] if end-drums.apply_swing(t, sw) >= 1.25]
    if not times and end >= 1.25:
        times = [0]
    if not times:
        return []
    rng = random.Random(seed ^ 0x5AF1 ^ (bar.visit << 15) ^ measure)
    lengths = []
    for j, t in enumerate(times):
        last = j+1 == len(times)
        stop = end if last else times[j+1]
        gate = stop-drums.apply_swing(t, sw)-(.24 if last else .08)
        if not last and gate > 3.5 and j and not steel and rng.randrange(3) == 0:
            gate -= rng.choice((.7, 1.25))
        lengths.append(round(gate, 4))
    pitches = _pitches(plan, target, hook, lengths, previous if measure else None,
                       style, position, group, rng)
    result = []
    for j, (t, d, key) in enumerate(zip(times, lengths, pitches)):
        velocity = 90 if j == 0 else 92 if j == len(times)-1 else 84 if not t % 4 else 75
        if position == 1:
            velocity -= 6
        elif position == 2:
            velocity += 3
        result.append((t, d, key, velocity+rng.randint(-4, 4)))
    if (style == "picked" and plan["design"].get("country_harmony") == 1
            and "chords" not in plan.get("edited_parts", ())):
        result = phrases.resolve_neighbor(result, target, sw, plan["bpm"], guitar=True)
    return result
