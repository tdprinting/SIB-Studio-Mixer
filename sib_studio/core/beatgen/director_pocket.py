"""Write a kick response, a bass articulation and a hat figure for a whole take.

The learned input is one bar of stroke likelihoods. In the absence of a
guide, the player's written kit contributes to one of several broad feels.
Cues, fills and edit protection belong to director_rhythm and director_score.
"""
from __future__ import annotations

import random

from . import drums

# Ordered by emphasis, not a sequence of steps to play. Each pair describes
# the strongest low accents and the upper hand's contrasting subdivisions.
_FEELS = (
    ((0, 10, 3), (6, 12, 2)),                 # sustained, broken
    ((0, 3, 6, 11), (2, 10, 11, 0, 7)),       # forward push
    ((0, 14, 12, 5), (4, 6, 14)),             # late double and a pickup
    ((0, 7, 10, 2), (9, 2, 14, 6)),           # behind the middle beat
    ((0, 4, 2), (3, 7, 6, 14, 11)),           # front loaded
    ((0, 6, 13, 10, 2, 4), (0, 4, 10, 14, 6, 2)),  # rolling
    ((0, 10, 13), (0, 2, 4, 6, 10, 12, 14)),      # late call
    ((0, 7, 2, 14), (3, 6, 11, 14, 10, 0)),      # syncopated pickup
    ((0, 5), (0, 2, 7, 10, 12, 14)),              # held
    ((0, 2, 5, 11, 14), (6, 10, 2, 5, 13, 14)),  # split accents
)


def original(g, seed, fast):
    group = random.Random(seed ^ (0xA741 if fast else 0x1D08)).choice(_FEELS)
    result = dict(g)
    for name, accents in zip(("kick", "hat"), group):
        rolling = name == "hat" and len(accents) >= 6
        row = [(.47 if rolling else .22)*x for x in g[name]]
        for rank, s in enumerate(accents):
            strength = (.79 if name == "kick" else .50) - (.032 if rolling else .07)*rank
            row[s] = min(1., row[s]+strength)
        result[name] = row
    return result


def feet(k, back, seed):
    """Shape both bars around the strongest evidence, leaving one end free."""
    # Subtract a sustained low floor. Sub harmonics can suggest many more
    # hits than the beater played. Never erase a measured heavy pickup.
    floor = sorted(k)[4]
    strength = [max(0., x-floor) for x in k]
    pulse = max(strength)
    candidates = [s for s in range(2, 15) if s not in back]
    value = {s: strength[s]+(.032 if (s+seed)%3 == 0 else 0.) for s in candidates}
    order = sorted(candidates, key=value.get, reverse=True)
    strong = [s for s in order if strength[s] >= max(.14, .46*pulse)]
    upper = [s for s in strong if s < 8]
    lower = [s for s in strong if s >= 8]
    first = upper[0] if upper else max((s for s in candidates if s < 8), key=value.get)
    last = lower[0] if lower else max((s for s in candidates if s >= 9), key=value.get)
    if not strong:
        # A little room around one sustained note, then a different answer.
        if strength[first] > strength[last]:
            return [0, first], [0, last] if strength[last] >= .06 else [0]
        return [0, last], [0, first] if strength[first] >= .06 else [0]
    if 7 in upper and 8 in lower:
        # A one-bar average can show both sides of an anticipation. They
        # usually belong in different measures, not a machine-gun double.
        a, b = [0, 7], [0, 8]
        early = next((s for s in order if s <= 5 and strength[s] > .15), None)
        if early is not None:
            (a if early <= 2 else b).insert(1, early)
        if strength[last] > .08 and last >= 10:
            b.append(last)
        return a, b
    if not lower:
        # Let the snare close the statement. A weak late pickup earns a
        # place in the *answer* only, never in both bars.
        a = [0, first]
        b = [0, next((s for s in upper if abs(s-first) >= 2), first)]
        if strength[last] >= .10:
            b.append(last)
        elif len(upper) <= 1:
            b.pop()
    elif not upper:
        a, b = [0, last], [0]
        if strength[first] >= .15 and min(lower)-first >= 2:
            a.insert(1, first)
        if len(lower) > 1 and abs(last-lower[1]) >= 2:
            b.append(lower[1])
            if strength[lower[1]] > .45:
                a.append(lower[1])
        elif strength[first] >= .09:
            b.append(first)
            if last == 14 and first >= 4 and strength[last] > strength[0]:
                b = [first, last]
    elif 3 in upper and 6 in upper:
        a, b = [0, 3, 6], [0, 3 if seed%2 else 6, last]
        if strength[last] > .56:
            a.append(last)
        if seed%3 == 0:
            b.pop(0)
    elif len(strong) >= 4:
        # A rolling part can be dense without asking for the exact same
        # attack at each downbeat. Carry a late pair into the next bar.
        a = [0, first, last]
        b = [0, first]
        for row, pool in ((a, lower), (b, upper), (b, lower[1:]+lower[:1])):
            t = next((s for s in pool if min(abs(s-u) for u in row) >= 2), None)
            if t is not None:
                row.append(t)
        if len(strong) >= 6 and 14 in a:
            t = next((s for s in lower if min(abs(s-u) for u in a) >= 2), None)
            if t is not None:
                a.append(t)
        elif 14 in a and min(b[1:]) <= 4 and seed%2:
            b.pop(0)
    elif last >= 12 and last >= first+4:
        a, b = [0, first], [0, last]
        second = next((s for s in lower[1:] if abs(s-last) >= 2), None)
        if second is not None:
            a.append(last)
            b.append(second)
        elif strength[last] > strength[first]:
            a.append(last)
        elif first >= 4:
            b.insert(1, first)
    else:
        # Offset the return of the low answer against the hand.
        a, b = [0, first, last], [0]
        second = next((s for s in upper[1:] if abs(s-first) >= 2), None)
        if second is not None:
            b.extend((second, first if seed%2 else last))
        else:
            b.append(first if seed%2 else last)
    return sorted(set(a)), sorted(set(b))


def response(k, back):
    """Find a leading offbeat or two alternating pairs in a measured low part."""
    floor = sorted(k)[4]
    g = [max(0., v-floor) for v in k]
    early = max((s for s in range(2, 8) if s not in back), key=g.__getitem__)
    if (early >= 4 and g[early] > max(.29, g[0]*1.15) and sum(g) < 3.4 and g[1] < .15):
        # One strong push followed by open space. Keep the answer across
        # the centre separate from a pickup at the end of the bar.
        where = "cross" if early == 7 and 8 not in back and g[8] > g[7]*.55 else "push"
        return where, early, 0
    if len(back) == 1 and g[0] > .4 and sum(g) < 3.4:
        # Two adjacent peaks can be alternatives on successive bars.
        # Putting both on every pass would make a double kick.
        a, b = (max(pool, key=lambda s: min(g[s], g[s+1]))
                for pool in (range(3, 7), range(9, 13)))
        if min(g[a], g[a+1], g[b], g[b+1]) >= max(.17, g[0]*.33):
            return "pairs", a, b


def answer(hits, k, pattern, back, bar, stop):
    """A low pickup can leave beat one to the bassist on the second bar."""
    if not pattern or bar.i%4 == 3 or stop < 14:
        return hits
    mode, lead, late = pattern
    side = bar.i%4
    reply = set(hits)
    if mode == "pairs":
        reply = {0, lead+int(side != 1), late+int(side == 1)}
        if side == 0 and k[12] > .22 and max(reply) <= 10:
            reply.add(12)
    else:
        early = [s for s in range(2, lead-1) if k[s] >= .18 and s not in back]
        pickup = max(early, key=k.__getitem__, default=0)
        if mode == "cross":
            if side == 1 and pickup:
                reply = {pickup, 8}
        elif max(k[10:15]) < k[lead]*.4:
            if side == 1 and pickup:
                reply = {pickup, lead}
        elif side == 0 and pickup:
            reply = {0, pickup, lead}
        elif side == 2:
            close = [s for s in range(10, 14) if s not in back and k[s] > .18]
            if close:
                reply = {0, lead, max(close, key=k.__getitem__)}
    return sorted(reply)


def release(line, hits, pattern, bar, stop, swing, sub):
    """Leave room for an answering kick. Retain chord changes and slides."""
    if (not pattern or stop < 14 or bar.i%4 == 3 or not line or len(line) > 2
            or line[0][0] != 0 or any(len(n) != 5 or n[-1] is not None for n in line)):
        return line
    mode, lead, late = pattern
    # A repeated low note can carry across a beater stroke. Never erase a
    # pitch change or create attacks outside this chord.
    same = len(line) == 2 and line[0][2] == line[1][2]
    if mode == "push" and sub:
        if same and line[1][0] <= 7 and (lead >= 5 or bar.i%4 == 1):
            line = line[:1]
        if len(line) == 1 and lead >= 5 and bar.i%4 == 1 and hits[-1] >= 12:
            _, _, pitch, v, _ = line[0]
            line = [*line, (12, 3.1, pitch, max(1, round(.82*v)), None)]
    out = []
    for ix, (t, span, pitch, v, slide) in enumerate(line):
        if mode == "cross" and not sub:
            if ix and same and t == 7 and bar.i%4 == 2:
                t = 8
            span = min(span, 4.1 if not ix else 3.4)
        elif mode == "push" and sub:
            if ix and same and lead >= 5 and t >= 12 and bar.i%4 == 1:
                t = max(11, t-2)
                span = max(span, 3.1)
            if t < 8:
                end = 7.84 if lead >= 5 else 8.65
                if len(line) == 1 or line[1][0] >= 10:
                    span = end-t
                else:
                    span = min(span, end-t)
        elif mode == "pairs" and sub:
            if ix and same and t >= late and bar.i%4 == 1:
                t = late
            span = min(span, 5.2 if not ix else 3.5)
        end = line[ix+1][0] if ix+1 < len(line) else stop
        room = min(end-t, drums.apply_swing(end, swing)-drums.apply_swing(t, swing))-.16
        overlap = out and out[-1][1]+.1 > min(t-out[-1][0],
            drums.apply_swing(t, swing)-drums.apply_swing(out[-1][0], swing))
        if overlap or room < .7 or span < .7:
            return line
        out.append((t, round(min(room, span), 4), pitch, v, slide))
    return out


def lower(line, feet, bar, stop, swing, sub):
    """Release a compact reply, or hold through an answering foot stroke."""
    if (not line or len(line) > 2 or any(len(n) != 5 or n[0] < 0 or n[-1] is not None for n in line)
            or not feet):
        return line
    # Preserve chord entry when the drummer anticipates or delays a return.
    head = 0 if feet[0] and line[0][0] < 1 else feet[0]
    target = [head]
    later = [s for s in feet if head+2 <= s < stop-1]
    if len(line) == 2:
        if not later:
            return line
        target.append(min(later, key=lambda s: abs(s-line[1][0])))
    elif later:
        if not sub:
            target.append(later[0])
        elif bar.i%2 == 0 and later[-1] >= 6:
            target.append(later[-1])
    # A single quiet repetition gives a clipped, syncopated part a
    # third accent. Never insert a pitch change or move an existing slide.
    if sub and not bar.i%2 and len(feet) >= 4 and len(target) == 2 and target[-1] >= 10:
        follow = next((t for t in later if 3 <= t <= 6), None)
        if follow:
            target.insert(1, follow)
    elif not sub and len(target) == 2 and target[-1] <= 5 and later[-1] >= 10:
        target.append(later[-1])
    out = []
    for j, t in enumerate(target):
        first = j == 0 or (sub and j+1 < len(target))
        _, span, pitch, velocity, _ = line[0 if first else -1]
        end = target[j+1] if j+1 < len(target) else stop
        room = min(end-t, drums.apply_swing(end, swing)-drums.apply_swing(t, swing))-.14
        if room < .6:
            return line
        if j and (first or len(line) == 1 or j >= len(line) and not sub):
            velocity = max(1, round(velocity*.86))
        if sub:
            gate = .94 if len(target) == 1 else .85 if not j else .61 if bar.i%2 else .78
            sustain = max(1.4, min(room, span)*.85, room*gate)
        elif len(feet) <= 2:
            sustain = max(1.3, min(span, room*.89, 9.5))
        elif j:
            sustain = max(1.05, min(span, room*.62, 4.3))
        else:
            sustain = max(1.8, min(span, room*.82, 5.3))
            # A delayed bass reply can leave the first snare exposed when
            # the opening note was written for a much earlier answer.
            if (bar.role == "Hook" and head == 0 and 6 <= end <= 8
                    and len(target) == 2 and len(feet) == 3 and span >= 2.):
                sustain = max(sustain, min(4.5, room*.66))
        out.append((t, round(min(room, sustain), 4), pitch, velocity, None))
    return out


def hand(row, g, back, bar, seed, verse, stop, voices):
    """Let a strong measured backbeat correct an incompatible preset."""
    main = [(t, key, v) for t, key, v in row if key in voices]
    if not main or min(g[s] for s in back) < .38:
        return row
    # Change only the conflicting main stroke. Retain the written layer,
    # fractional turns and the pressure of each surviving backbeat.
    other = (8,) if len(back) == 2 else (4, 12)
    conflict = [(t,k,v) for t,k,v in main if any(abs(t-s) <= .14 for s in other)]
    _, voice, level = max(main, key=lambda h: h[2])
    anchors = {round(t) for t, _, v in main if abs(t-round(t)) <= .14 and v >= .76*level}
    if conflict and not set(back) <= anchors and max(g[s] for s in other) < .24:
        _, voice, level = max(conflict, key=lambda h: h[2])
        row = [item for item in row if item not in conflict]
        row.extend((s, voice, level) for s in back if s < stop and
                   not any(abs(t-s) < .22 for t,_,_ in main))
    if verse or bar.last or bar.i%4 != (seed//13)%3 or len(main) > len(back)+1:
        return row
    used = [round(t) for t, k, _ in row if k in voices or k == "kick"]
    free = [s for s in range(2, 15) if s < stop and g[s] >= (.035 if len(back) == 1 else .07) and
            all(abs(s-u) >= 2 for u in used)]
    if free:
        reply = max(free, key=g.__getitem__)
        row.append((reply, voice, max(1, round(level*.54))))
    return row


def carry_pulse(row, pulse, bar, seed, back, stop):
    """Keep a light common subdivision under the drummer's changing accents."""
    if not pulse or bar.last:
        return row
    voices = ("hat", "openhat", "shaker", "pedal")
    cymbal = [t for t, k, _ in row if k in voices]
    if not cymbal:
        return row
    feel, pressure, _ = pulse
    # 1 is the softer hand between eighths, 2 a steady eighth-note
    # pulse and 3 both hands. Leave shoulders and all rolls intact.
    slots = (2, 6, 10, 14) if feel != 1 else ()
    if feel != 2:
        slots += tuple(range(1, 16, 2))
    if feel == 2 and pressure:
        slots += (0, 4, 8, 12)
    verse = bar.role == "Verse"
    phase = seed//17 + bar.visit
    maximum = (7 if feel == 2 else 11)+(0 if verse else 2)
    taken = [t for t, k, _ in row if k != "kick"]
    open_notes = [t for t, k, _ in row if k == "openhat"]
    needed = []
    for step in slots:
        if (step >= stop or step in back or any(abs(t-step) < .8 for t in taken)
                or any(0 < step-t < 1.7 for t in open_notes)):
            continue
        if (bar.i % 4 == 3 and step >= 13) or (verse and (bar.i+phase) % 4 == 2 and step % 4 == 1):
            continue
        # The quiet hand follows the stronger accent through this phrase.
        accent = (step//2+phase) % 4
        velocity = (48, 54, 68)[pressure]+(6, -4, 3, -6)[accent]
        if step % 2 and feel == 3:
            velocity -= 7
        if verse:
            velocity -= 5
        needed.append((step, "hat", velocity))
    # Prioritize stronger strokes across the bar rather than overplaying
    # beat one and running out of space at the turn.
    room = max(0, maximum-len(cymbal))
    return row+sorted(needed, key=lambda t: -t[2])[:room]


def top(row, g, bar, back, seed, verse, stop, voices):
    """Toggle between an open answer, a pair of strokes and a rolling hat."""
    if not any(key in voices for _, key, _ in row):
        return row
    # A clap often contributes most of the measured high energy. Count
    # only the useful evidence outside its slots when choosing density.
    free = [s for s in range(16) if s not in back]
    strong = max(free, key=g.__getitem__)
    peak = g[strong]
    threshold = max(.13, peak*.40)
    core = {s for s in free if g[s] >= threshold}
    amount = sum(g[s] for s in free)
    odd = bar.i%2
    if amount >= 3.6:
        core.update(s for s in free if s%2 == 0)
        core = {s for s in core if s%2 == 0 or g[s] > .27 and (s//2+odd)%2}
    elif amount < .95 and len(core) < 2:
        core.update((2, 14) if not odd else (6, 10))
    elif len(core) < 3:
        core.update((2, 10))
    # Preserve a recognizable stroke through the change of hands, but
    # leave a breath at the end of one bar and a pickup at the next.
    if amount < 3.6 and odd:
        skip = min((s for s in core if s >= 8 and s != strong), key=g.__getitem__, default=-1)
        if len(core) >= 4:
            core.discard(skip)
        if not any(s >= 9 for s in core):
            tail = max((s for s in free if s >= 9), key=g.__getitem__)
            if g[tail] > .085:
                core.add(tail)
    if verse:
        core = {s for s in core if s == strong or g[s] >= .18 or not s%4}
        if len(core) < 2:
            core.add(6 if odd else 14)
    if not verse and bar.i%4 == 3 and amount >= 1.2:
        core.add(14)
    if not verse and odd and len(back) == 1 and .6 < amount < .95:
        core.add(14)
    release = -1
    if not verse and peak > .12 and (odd or amount < .95):
        choices = [s for s in core if s and s+1 not in core and s not in back]
        release = max(choices, key=g.__getitem__, default=-1)
    roll = strong
    if amount >= 3.6 and strong == 0:
        roll = max((s for s in core if s >= 6 and s%2 == 0), key=g.__getitem__, default=-1)
        if release == roll:
            release = -1
    row = [(t, k, v) for t, k, v in row if k not in voices]
    sparse = 0 < len(core) <= 4
    side = (bar.i+2*bar.visit+seed//11)%4
    if sparse and side == 2 and len(core) <= 3 and peak < .28:
        # A weak pickup into a lone stroke, once per phrase. Leave any
        # existing turn or cymbal clear and keep the backbeat exposed.
        silent = [t for t, k, _ in row if k != "kick"]
        lead = max(core, key=g.__getitem__)
        for t in (lead-1, lead+2):
            if (0 < t < stop and t not in core and t not in back
                    and all(abs(t-u) > .6 for u in silent)):
                row.append((t, "hat", 38 if verse else 46))
                break
    for s in sorted(core):
        if s >= stop or s == 0 and any(k == "crash" for _, k, _ in row):
            continue
        pressure = min(1., g[s]/max(.16, peak))
        level = (56 + 32*pressure + (5 if s == strong else 0))*(.84 if verse else 1.)
        if sparse:
            level *= (1., .89, 1.09, .94)[(side+s//4)%4]
        if s == release:
            row.append((s, "openhat", round(level*.81)))
        elif (s == roll and amount >= .95 and not verse and s+2 <= stop
              and bar.i%4 == (seed//7)%2):
            # Keep one short rattle per phrase, away from the open stroke.
            if amount >= 3.6 and s+1 not in core:
                row.extend(((s, "hat", round(level)), (s+2/3, "hat", round(level*.59)),
                            (s+4/3, "hat", round(level*.76))))
            else:
                row.extend(((s, "hat", round(level)), (s+.5, "hat", round(level*.61))))
        else:
            row.append((s, "hat", round(level)))
    return row
