"""Give instrumental hook answers the timing of their own opening phrase.

The cue, pitches and cadence belong to the writer. The player can quote a
rhythm on a new chord, leave the drum pickup clear or play just the landing.
All times here are score steps. Swing is used to check space, not printed
into the score a second time.
"""
from __future__ import annotations

from . import drums, flow, songcraft, voices


def _spacing(call):
    """Find a repeatable accent pair without copying a grace note or a long rest."""
    steps = [round(t) for t, d, *_ in call if d >= 1]
    if not steps:
        return ()
    accents = [steps[0]]
    for step in steps[1:]:
        if step - accents[-1] >= 2:
            accents.append(step)
    return tuple(b - a for a, b in zip(accents, accents[1:]) if b - a <= 7)


def _answer(line, call, bar, chord, other, keys, mode, motif, swing):
    """Return a two- or three-note response that fits the existing handover."""
    if (len(line) not in (2, 3) or not chord or any(d < 1 or t % 1 for t, d, *_ in line)
            or not (intervals := _spacing(call))):
        return line
    # Do not use the spaces reserved for a second player or the next bar.
    stop = min(bar.cut, line[-1][0] + line[-1][1])
    if other:
        stop = min(stop, other[0][0] - .4)
    if stop < line[-1][0] + 1:
        return line
    second = bar.i % 8 == 5
    # On the inner return expose the downbeat by saving only the answer's
    # destination. The last hook brings back the full phrase. Keep the
    # intact short-answer rhythm in the other half of an eight-bar refrain.
    if (bar.visit and not bar.final_hook and (bar.size < 6 or second == bool(motif % 2))
            and line[-1][2] % 12 in chord and line[-1][0] >= 4):
        t, d, pitch, v = line[-1]
        return [(t, d, pitch, min(114, v + 4))]

    # Keep the interval contour of the first call. The back half answers
    # with the tail of the same call. A return can pick up across a different
    # beat without changing either player's notes or moving the drum groove.
    gaps = intervals[::-1] if second else intervals
    pair = gaps[0]
    tail = gaps[1] if len(gaps) > 1 else line[-1][0] - line[-2][0]
    pickup = next((t for t, *_ in call if 2 <= t <= 7), pair)
    first = line[0][0]
    choices = (first, call[0][0], pickup, 2 if mode in ("push", "swing") else 4)
    cue = choices[(motif // 3 + second + 2 * bar.final_hook) % len(choices)]
    # Only a few positions have a musical relationship to the call. Choose
    # the closest playable one, respecting weak passing notes and held keys.
    best = None
    for start in sorted({first, round(cue), round(pickup), 2, 4}):
        if start < first:
            continue
        for distance in {pair, line[1][0] - first}:
            if distance < 2:
                continue
            times = (start, start + distance)
            if len(line) == 3:
                times += (times[-1] + tail,)
            if times[-1] > stop - 1:
                continue
            if any(t != old and pitch % 12 not in chord and t % 4 == 0
                   for t, (old, _, pitch, _) in zip(times, line)):
                continue
            cost = 1.25 * abs(distance - pair) + abs(start - cue)
            option = cost, times
            if best is None or option < best:
                best = option
    if best is None:
        return line
    # Reflect the player's touch as well as their timing. A soft legato cue
    # needs less contrast than a picked double with a pronounced downbeat.
    velocities = [v for _, _, _, v in call]
    accent = min(6, max(2, round((max(velocities) - min(velocities)) / 3)))
    clip = .8 if mode in ("push", "swing") and call[0][1] < 3 else .91
    times = best[1]
    answer = []
    for j, (t, (old, d, pitch, velocity)) in enumerate(zip(times, line)):
        landing = j == len(line) - 1
        edge = stop if landing else times[j+1]
        attack = drums.apply_swing(t, swing)
        gate = min(d, edge - attack - .14)
        if gate < .85:
            return line
        if not landing:
            # A clipped pickup makes a longer answer read as a destination.
            gate = max(.85, gate * clip)
        if t != old and any(abs(pitch - m) in (1, 13)
                            and attack - w < drums.apply_swing(u, swing) < attack + gate
                            for u, w, m, _ in keys):
            return line
        gain = accent if landing else -accent if j or t != old else 0
        answer.append((t, round(gate, 4), pitch, min(120, max(1, velocity + gain))))
    return answer


def arrange(plan, score, chart):
    """Phrase only the answering bars of generated, instrumental rap hooks."""
    design = plan.get("design") or {}
    if (design.get("studio_pocket") != 1 or not (mode := flow.mode(plan))
            or plan.get("direction") == "switch" or plan.get("custom_sections")
            or plan.get("fixed_harmony") or plan.get("vocal_hook") or voices.vocal_parts(plan)
            or plan.get("take") == "Space" or not songcraft.active(plan)
            or songcraft.active(plan, "open_hook")
            or {"melody", "counter", "chords"}.intersection(plan.get("edited_parts", ()))):
        return
    lead = score["melody"]
    solos = set(getattr(lead, "solos", ())) | set(getattr(score["counter"], "solos", ()))
    targets = {i for i, (bar, _, parts) in enumerate(chart)
               if bar.role == "Hook" and bar.i % 4 == 1 and not bar.last and "melody" in parts
               and i not in solos and i - bar.i not in solos}
    if not targets:
        return
    lanes = {}
    for key in ("melody", "counter", "chords"):
        groups = {}
        for t, d, m, v in score[key]:
            i = int(t // 16)
            if key == "melody" or i in targets:
                groups.setdefault(i, []).append((t % 16, d, m, v))
        lanes[key] = groups
    swing = drums.swing_for(plan)
    lines = lanes["melody"]
    for i in sorted(targets.intersection(lines)):
        bar, chord, _ = chart[i]
        lines[i] = _answer(lines[i], lines.get(i - bar.i, ()), bar, chord,
                           lanes["counter"].get(i), lanes["chords"].get(i, ()),
                           mode, design["motif"], swing)
    # Preserve the guitar player's list subclass and its solo metadata.
    lead[:] = [(16 * i + t, d, m, v) for i, row in lines.items() for t, d, m, v in row]
