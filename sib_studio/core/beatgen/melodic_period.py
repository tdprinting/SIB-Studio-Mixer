"""Create an answer to the hook while the score is still editable.

The first four bars establish a two-bar call. In the second four bars a
fragment changes register, breathes and leads back to the opening pitch.
This pass runs at composition time only. The saved notes, the editor and
the performing musicians all hear the same decisions.
"""
from __future__ import annotations

import random


def _answer(line, lift, lean, short, rng):
    """Displace a fragment by a beat, stretch it or give a beat back."""
    bars = [[n for n in line if n[0]//16 == i] for i in range(8)]
    # The source can include a deliberately empty answer in a custom chart.
    if not all(bars) or len(bars[4]) < 2:
        return line
    head, tail = bars[4:6]
    start = head[0][0] - 64
    # Keep the drummer's accent or the first note of the motif. The
    # displacement is in eighths or quarters, never free timing jitter.
    mode = rng.choice(("space", "echo") if lean else ("reach", "echo", "space", "turn"))
    if mode == "space":
        t, d, m, v = head[0]
        head[:] = [(t, max(d, min(6 if short else 9, 13-start)), m, v)]
    elif mode == "echo":
        shift = -4 if start >= 4 else 4 if head[-1][0] <= 72 else 2
        head[:] = [(t+shift, min(d, 79.7-t-shift), m, v-3) for t, d, m, v in head if t+shift <= 77]
    elif mode == "turn":
        # Hand the last pick to the second half of the bar. If the call
        # was already late, answer it with a downbeat and a longer rest.
        t, d, m, v = head[-1]
        move = 4 if t <= 72 else -2 if t-head[-2][0] >= 4 else 2
        head[-1] = t+move, min(d, 79.7-t-move), m, v-3
    else:
        t, d, m, v = head[0]
        # A long first note leans into just the end of the original figure.
        left = head[-1][0]
        at = min(76, max(t+4, left+2))
        head[:] = [(t, round(.94*(at-t), 3), m, v), (at, min(3.6, 79.7-at), *head[-1][2:])]
    if len(tail) == 1:
        # Let a single answer occupy a different beat when the call is short.
        t, d, m, v = tail[0]
        if mode == "space" or (mode == "reach" and t == bars[1][0][0]+64):
            at = 84 if t < 84 else 80
            tail[:] = [(at, min(6 if short else 7.8, d+1.3), m, v)]
    # Arc of intensity. Soften the pickup and release the landing. Lift
    # is a pitch direction, not an instruction to get louder on every note.
    for i, gain in enumerate((3 if lift > 0 else -3, 1, -2, -6), 4):
        bars[i] = [(t, d, m, v+gain) for t, d, m, v in bars[i]]
    if len(bars[7]) > 1:
        t, d, _, v = bars[7][0]
        bars[7] = [(t, max(d, min(6 if short else 8, 124-t)), bars[7][-1][2], v)]
    return [n for bar in bars for n in bar]


def _follow(line, keys, chords, lift, pentatonic=None):
    """Find one playable route through all the changes, including the seam.

    Strong beats, long holds and landings carry the harmony. A short,
    unaccented note between chord tones can step away and back or pass
    through. After a rest, a short approach can lead in by step. Keep semitone
    rubs short and avoid stacking a leap on the way back into the loop.
    """
    # Search over the instrument's actual playable scale tones. The cost
    # remembers the previous pitch and whether it still needs to resolve.
    index = {m: i for i, m in enumerate(keys)}
    home = line[0][2]
    country = pentatonic is not None
    states = {}
    for j, (t, dur, m, _) in enumerate(line):
        i = int(t//16)
        target = index[m]
        if i in (4, 5):
            target += lift
        elif i == 6:
            target += 1 if lift > 0 else -1
        elif i == 7:
            target = index[home] if not country or j == len(line)-1 else index[m]
        # A quick offbeat that starts after a breath can also lean into
        # the next note. Never put an unresolved pitch on a strong beat.
        passing = (j+1 < len(line) and t % 4 and dur <= 3.4 and line[j+1][0]-t <= 4)
        # On an acoustic hook an accented common note may lean over a
        # chord change. Resolve in one beat while the new bass still sounds.
        held = (country and j and j+1 < len(line) and t % 16 == 0 and dur <= 3.9
                and t-line[j-1][0]-line[j-1][1] <= 2 and line[j+1][0]-t <= 4)
        after_rest = not j or line[j-1][0]+line[j-1][1] <= t-3
        next_states = {}
        for k, pitch in enumerate(keys):
            member = pitch % 12 in chords[i]
            if not member and not (passing or held):
                continue
            # A short neighbour can win over a broken double attack.
            cost = abs(k-target) * (1.14 if i < 4 else .88) + (0 if member else .25)
            if country:
                if pitch % 12 not in pentatonic:
                    cost += .32 if member else .8
                if j == len(line)-1 and pitch % 12 == home % 12:
                    cost -= .8
            if not states:
                next_states[pitch] = cost, (pitch,), member
                continue
            best = None
            for last, (prior, path, landed) in states.items():
                step = abs(last-pitch)
                if held and not member:
                    if not landed or pitch != last:
                        continue
                elif not landed or (not member and not after_rest):
                    if not (landed or member) or step not in (1, 2) or abs(k-index[last]) != 1:
                        continue
                price = cost + prior + .12*step + .48*max(0, step-4) + 2.*max(0, step-6)
                if country and after_rest and step in (5, 7) and member and landed:
                    # Let a singer reach into a fresh phrase.
                    price -= .75 if step == 5 else 2.2
                if not after_rest and step in (1, 2):
                    price -= .65
                if not step:
                    price += 1.7 if line[j-1][0]//16 == i else .42
                    if j > 1 and path[-2] == last:
                        price += 3.
                if i == 7:
                    price += 1.5*max(0, abs(pitch-path[0])-4)
                if best is None or price < best[0]:
                    best = price, path+(pitch,), member
            if best is not None:
                next_states[pitch] = best
        if not next_states:
            return line
        states = next_states
    route = min(states.values())[1]
    if len(set(route)) == 1:
        return line
    return [(t, round(min(d, line[j+1][0]-t-.08) if j+1 < len(line) else d, 3), route[j],
             max(1, min(127, v - (7 if route[j] % 12 not in chords[int(t//16)] else 0))))
            for j, (t, d, _, v) in enumerate(line)]


def country_phrase(plan, line, notes, chords, lean, short):
    """Answer in the rhythm of the band. Keep the thumb and train beat intact."""
    if not line or len(chords) not in (4, 8):
        return line
    from . import theory
    scale = theory.scale_notes(plan["root"], plan["scale"])
    keys = sorted(set(notes.values()))
    if len(scale) != 7 or any(m not in keys for _, _, m, _ in line):
        return line
    steps = (0, 1, 2, 4, 5) if scale[2] == (scale[0]+4) % 12 else (0, 2, 3, 4, 6)
    sweet = {scale[i] for i in steps}
    mode = (plan.get("playing") or {}).get("country")
    rng = random.Random(plan["seed"] ^ 0x43545259)
    # The player can answer by sustaining through a middle pick or by
    # delaying the last syllable. Keep the returning downbeat recognizable.
    lift = -1 if line[0][2] > keys[-1]-5 or rng.random() < (.55 if lean else .3) else 1
    if len(chords) == 8:
        first = [a for a in line if 64 <= a[0] < 80]
        if len(first) >= 2:
            t, d, m, v = first[0]
            at, gate, pitch, vel = first[-1]
            if len(first) == 3 and (mode == "brushes" or rng.random() < .62):
                length = round(min(6. if short else 8.5, .89*(at-t)), 3)
                phrase = [(t, length, m, v+2), (at, gate, pitch, vel-3)]
            elif at <= 75 and not lean and mode not in ("train", "shuffle"):
                phrase = first[:-1] + [(at+2, min(gate, 77.75-at), pitch, vel-3)]
            elif at-t >= 5 and len(first) == 2:
                phrase = [(t, min(6. if short else 8.5, at-t+1.5), m, v)]
            else:
                # Keep both short bow strokes together on a swinging beat.
                phrase = first
            line = [a for a in line if a[0] < 64] + phrase + [a for a in line if a[0] >= 80]
    return _follow(line, keys, chords, lift, sweet)


def develop(plan, line, notes, chords, lean, short):
    if not line or len(chords) not in (4, 8):
        return line
    keys = sorted(set(notes.values()))
    rng = random.Random(plan["seed"] ^ 0x5448454D45)
    # A reach should fit on the same instrument. Prefer to open in the
    # second half of a bright hook, or sink into the answer on a sad one.
    dark = plan.get("mood") in ("dark", "mysterious", "sad", "emotional")
    up = rng.random() < (.4 if dark else .72)
    center = sum(n[2] for n in line)/len(line)
    lift = 2 if (up and center < keys[-1]-5) or center < keys[0]+5 else -2
    if len(chords) == 8:
        line = _answer(line, lift, lean, short, rng)
    return _follow(line, keys, chords, lift)
