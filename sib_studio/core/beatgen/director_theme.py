"""Develop a small, hummable rhythmic idea across the editable hook.

Use the same voice-leading solver as the session player. A change in the
bass can move a pitch. The timing of the call should remain identifiable.
"""
from __future__ import annotations

import random
import statistics

from . import drums, phrases, registers, session_phrasing, theory

# Distinct ways to project the beginning of a two-bar phrase. Choose a
# breath after the first stroke or a pair, then settle across the bar line.
CELLS = {
    "hold": ((0, 6, 12, 16, 22, 26), (0, 8, 14, 20, 24, 28), (2, 8, 10, 16, 24, 28)),
    "push": ((0, 3, 6, 14, 18, 22), (0, 6, 10, 14, 20, 24), (0, 3, 8, 11, 16, 22)),
    "wait": ((4, 6, 10, 16, 22, 24), (2, 6, 12, 16, 19, 24), (4, 8, 14, 18, 22, 26)),
    "skip": ((0, 2, 6, 10, 16, 22), (0, 4, 7, 12, 18, 26), (2, 4, 8, 12, 18, 24)),
}
SELECT = {2: (0, 3), 3: (0, 1, 4), 4: (0, 1, 2, 4), 5: (0, 1, 2, 3, 4), 6: tuple(range(6))}
SHAPES = {
    "rise": (2, 3, 2, -2, -1), "fall": (-3, -2, -2, 1, 2),
    "reach": (5, -2, -1, -2, 2), "dip": (-5, 2, 1, 2, -1),
    "turn": (2, -2, -3, 2, 2), "pulse": (0, 3, -2, -1, 0),
}


def _call(plan, request, rng):
    sustained = plan["sounds"]["melody"] in ("live:strings", "live:solo", "live:horn", "live:cello", "live:flute")
    flow = (plan.get("rap") or {}).get("flow")
    mode = request["mode"]
    kind = {"late": "wait", "push": "push", "float": "hold", "swing": "skip"}.get(flow)
    if request.get("gate") == "ring" or request.get("hold_first") or sustained:
        kind = "hold"
    elif request.get("syncopate"):
        kind = rng.choice(("skip", "push"))
    elif not kind or rng.random() < .54:
        kind = rng.choice(("wait", "hold") if mode == "space" else
                          ("skip", "push", "skip") if mode == "pulse" else tuple(CELLS))
    patterns = list(CELLS[kind])
    grid = request.get("accent", -1)
    preferred = [p for p in patterns if grid in p[:3]]
    cell = rng.choice(preferred or patterns)
    count = request.get("count") or rng.choice((3, 4, 3) if mode == "space" or sustained else (4, 4, 5, 5, 6))
    times = [cell[i] for i in SELECT[count]]
    if times[-1] < 16:
        times[-1] = cell[4]
    return kind, times, sustained


def _statement(base, times, group, shape, mode, rng):
    # Leave a note out on the answer. Stretch the time before the last
    # statement, then come back to the call with an earlier release.
    rhythm = list(times)
    contour = list(SHAPES[shape])
    if group == 1:
        if len(times) >= 4 and rng.random() < .6:
            rhythm.pop(-2)
        rhythm[-1] = max(rhythm[-2]+2, 16 if times[-1] > 18 else 20)
        contour[len(rhythm)-2] = rng.choice((-3, 2, 3))
    if group == 2:
        if len(times) >= 4:
            rhythm.pop(1)
        if rhythm[-1] <= 24 and mode != "space":
            rhythm.append(rhythm[-1]+rng.choice((2, 4)))
        contour = [-i for i in contour]
    if group == 3:
        if len(times) >= 5:
            rhythm = rhythm[:3] + [max(16, rhythm[2]+2)]
        elif len(times) >= 3:
            rhythm = rhythm[:2]+[max(16, rhythm[1]+2)]
        else:
            rhythm[-1] = 16
        contour[len(rhythm)-2] = -2
    return [base+t for t in rhythm], contour


def _matches(shape, notes):
    """The first interval identifies the call. Its landing must support the contour."""
    leap = notes[1]-notes[0]
    distance = notes[-1]-notes[0]
    if shape == "turn":
        return 0 < abs(leap) <= 2
    if shape == "pulse":
        return not leap
    if shape == "reach":
        return leap >= 4
    if shape == "dip":
        return leap <= -4
    sign = 1 if shape == "rise" else -1
    return sign*leap > 0 and sign*distance > 0


def _openings(steps, harmony, keys, anchor, shape):
    """Find singable openings without losing a specific melodic request.

    Keep one path per pair of beginning and current pitches. A passing
    note can borrow the next chord tone by step, but may not become the
    landing. A neighbour of the first pitch can give a stepwise motif a
    real second even when the chord only contains thirds.
    """
    intervals = SHAPES[shape]
    first = harmony[0]
    options = {(m, m): (.86*abs(m-anchor), (m,), True) for m in keys if m % 12 in first}
    for j, at in enumerate(steps[1:], 1):
        chord = harmony[at//16]
        landing = j == len(steps)-1
        nxt = {}
        for pitch in keys:
            stable = pitch % 12 in chord
            if not stable and (landing or not (shape == "turn" and j == 1 or
                                               at % 4 and steps[j+1]-at <= 4)):
                continue
            for (root, prev), (price, path, landed) in options.items():
                step = pitch-prev
                span = abs(step)
                if span > 7 or abs(pitch-root) > 10:
                    continue
                if (not landed or not stable) and (span not in (1, 2) or not (landed or stable)):
                    continue
                if j == 1 and not _matches(shape, (root, pitch)):
                    continue
                if landing and not _matches(shape, path+(pitch,)):
                    continue
                cost = price + abs(step-intervals[j-1]) + (not stable)*.6
                if not step and (shape != "pulse" or j > 1):
                    cost += 8.
                cost += 1.35*max(0, path.count(pitch)-1)
                if shape == "turn" and span > 2:
                    cost += 1.5*(span-2)
                if shape in ("rise", "fall") and not landing and step*intervals[0] < 0:
                    cost += .9
                if landing:
                    cost += .26*abs(root-pitch)
                    # With four attacks there is room to leave the two-note
                    # seesaw, even if the first chord spans an entire bar.
                    if j >= 3 and shape != "pulse" and len(set((*path, pitch))) < 3:
                        cost += 5.
                key = root, pitch
                if key not in nxt or cost < nxt[key][0]:
                    nxt[key] = cost, path+(pitch,), stable
        options = nxt
    return [row[1] for row in sorted(options.values())[:6]]


def _write(steps, shape, harmony, keys, anchor, mode, rng, direct):
    original = session_phrasing._sing(steps, harmony, keys, anchor, SHAPES[shape])
    # A short upper neighbour has to resolve within a beat. Otherwise
    # the verse player quite rightly replaces it with a chord tone.
    if shape == "turn" and len(steps) >= 3 and steps[2]-steps[1] > 4:
        if not original or not _matches(shape, original) or original[1] % 12 not in harmony[steps[1]//16]:
            steps = list(steps)
            steps[1] = steps[2]-4
            original = ()
    clean = (original and _matches(shape, original)
             and len(set(original)) >= (1 if shape == "pulse" else 2)
             and all(a != b for a, b in zip(original[1:], original[2:]))
             and (len(original) < 4 or len(set(original)) >= 3 or direct and shape == "pulse"))
    openings = [original] if clean else _openings(steps, harmony, keys, anchor, shape)
    if not openings and original and _matches(shape, original):
        openings = [original]
    if not openings and shape == "pulse" and len(steps) == 2:
        # When consecutive chords share no notes, echo the first attack
        # before the harmony changes and let the second bar breathe.
        steps = [steps[0], min(14, steps[0]+8)]
        openings = _openings(steps, harmony, keys, anchor, shape)
    if not openings and shape == "turn" and len(steps) == 2:
        b = 16
        moves = [(m, n) for m in keys if m % 12 in harmony[b//16]
                 for n in keys if 0 < abs(n-m) <= 2]
        if moves:
            steps = [b-2, b]
            openings = [p[::-1] for p in sorted(moves, key=lambda p: abs(p[1]-anchor))[:5]]
    statements = [_statement(group*32, steps, group, shape, mode, rng)
                  for group in range(1, len(harmony)//2)]
    for first in openings:
        result = [(steps, first)]
        for group, (times, contour) in enumerate(statements, 1):
            prior = result[-1][1][-1]
            after = first[0] if group == len(statements) else None
            model = first if group in (1, 3) else ()
            if group == 3 and shape == "pulse":
                # One echo establishes the repeated attack. Open the last
                # statement into a third, then return to the downbeat.
                contour = [3, *contour[1:]]
                model = ()
            pitches = session_phrasing._sing(times, harmony, keys, first[0], contour,
                                            prior=prior, after=after, model=model)
            if not pitches:
                break
            result.append((times, pitches))
        else:
            return result


def _landing(times, word, keys, harmony, prior, after, *, tonic=None, answer=None):
    """Change one destination without losing a pickup or jumping at the seam."""
    prev = word[-2]
    approach = prev % 12 not in harmony[times[-2]//16]
    chord = harmony[times[-1]//16]
    options = [m for m in keys if m % 12 in chord and abs(m-after) <= 7 and abs(m-prev) <= 7
               and (not approach or abs(m-prev) in (1, 2))]
    if not options:
        return word

    def cost(m):
        distance = abs(m-prev)
        return (.38*abs(m-word[-1]) + .25*abs(m-after) + .46*abs(distance-2)
                + 5*(m == prev) + 2.6*(m == answer) + .68*(m == after)
                + .9*max(0, abs(m-after)-5) + .85*max(0, distance-5)
                + .52*prior.count(m) - 3.3*(m % 12 == tonic))

    return (*word[:-1], min(options, key=cost))


def _develop(take, shape, harmony, keys, root):
    """Let the third statement reach a different register before the return."""
    if len(take) < 2:
        return take
    first = take[0][1]
    t, reply = take[1]
    after = take[2][1][0] if len(take) > 2 else first[0]
    answer = _landing(t, reply, keys, harmony, first, after, answer=first[-1])
    take[1] = t, answer
    if len(take) != 4:
        return take
    t, original = take[2]
    closing = take[3][1]
    low, high = min(first+answer), max(first+answer)
    heard = first + answer
    # A new starting point moves the figure as one. Score whole phrases
    # on both sides of the turnaround, including the return to the hook.
    candidates = [original] if abs(original[0]-answer[-1]) <= 7 else []
    mirror = [-n for n in SHAPES[shape]]
    for shift in (-5, 0, 5):
        line = session_phrasing._sing(t, harmony, keys, first[0]+shift, mirror,
                                     prior=answer[-1], after=closing[0])
        if line:
            candidates.append(line)
    if candidates:
        def price(line):
            song = heard+line+closing
            moves = [abs(a-b) for a, b in zip((answer[-1], *line), (*line, closing[0]))]
            width = max(song)-min(song)
            return (sum(3.5*(x == 0) + .92*max(0, x-4) for x in moves)
                    + .24*sum(moves) + 1.8*(line[0] == first[0])
                    + .45*sum(heard.count(m) for m in line)
                    + 2.1*max(0, 7-width) + 1.45*max(0, width-12)
                    + 2.2*max(0, song.count(max(song))-2)
                    - 2.4*(min(line) < low or max(line) > high))

        take[2] = t, min(candidates, key=price)
    times, close = take[3]
    take[3] = times, _landing(times, close, keys, harmony, heard+take[2][1], first[0], tonic=root % 12)
    return take


def _register(take, sound, bounds):
    """Let a low mallet phrase clear the pianist's hand as one intact shape."""
    notes = [m for _, pitches in take for m in pitches]
    if sound != "live:vibes" or min(notes) >= 60 or max(notes)+12 > min(82, bounds[1]):
        return take
    return [(times, tuple(m+12 for m in pitches)) for times, pitches in take]


def develop(plan, request):
    """Return a playable theme, or leave the existing session performance intact."""
    source = plan["melody"]
    bars = plan["loop_bars"]
    if not source or bars not in (4, 8):
        return
    chords = phrases.harmony(plan["chords"], bars)
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    harmony = [set(pcs) & scale for pcs in chords]
    if not all(harmony):
        return
    rng = random.Random(plan["seed"] ^ 0xBEAD5)
    kind, times, sustained = _call(plan, request, rng)
    sid = plan["sounds"]["melody"]
    low, high = registers.lead_bounds(sid)
    center = statistics.median(n[2] for n in source)
    keys = [m for m in range(low, high+1) if m % 12 in scale and abs(m-center) <= 10]
    shape = request.get("shape") or rng.choice(tuple(SHAPES))
    anchor = source[0][2]
    mode = request["mode"]
    if (shape == "pulse" and "shape" not in request and mode != "pulse"
            and len(source) > 1 and source[1][2] != anchor):
        # Keep the source player's direction when a pulse would have to
        # manufacture a repeated pair in an otherwise moving line.
        movement = source[1][2]-anchor
        shape = ("reach" if movement > 3 else "dip" if movement < -3 else
                 "rise" if movement > 0 else "fall")
    lean = mode == "space" or plan["density"] == "open"
    short = sid in ("live:pizz", "live:mando", "live:banjo", "live:chimes", "live:glass")
    if request.get("gate"):
        short = request["gate"] == "short"
        sustained = not short
    strength = min(92, max(69, max(n[3] for n in source[:6])))
    line = []
    take = _write(times, shape, harmony, keys, anchor, mode, rng, "shape" in request)
    if not take:
        piano = [m for m in range(low, high+1) if m % 12 in scale]
        keys = piano
        take = _write(times, shape, harmony, keys, int(center), mode, rng, True)
        if not take:
            return
    take = _develop(take, shape, harmony, keys, plan["root"])
    if not (plan.get("design") or {}).get("keyboard_ranges"):
        take = _register(take, sid, (low, high))
    for group, (steps, notes) in enumerate(take):
        level = strength + (0, -4, 2 if mode == "lift" else -4, -2)[group]
        phrase = session_phrasing._play(steps, notes, level, harmony, short, sustained, lean)
        if request.get("hold_first") and group == 0 and len(phrase) >= 2:
            t, duration, pitch, v = phrase[0]
            if pitch % 12 in harmony[t//16]:
                hold = min(8.2, phrase[1][0]-t-.28, 16-t%16-.2)
                phrase[0] = (t, round(max(hold, duration), 3), pitch, v)
        line += phrase
    if abs(line[-1][2]-line[0][2]) > 7:
        return
    return phrases.swing_releases(line, drums.swing_for(plan)), kind, shape, len(times)
