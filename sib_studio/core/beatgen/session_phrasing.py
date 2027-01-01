"""Shape an automatic instrumental's opening four bars before saving any notes.

Let a two-bar idea keep its strongest interval through the first chord
changes. Spend the quick attacks on one side of the bar line and give the
other side to the band. The original lift and cadence close the phrase.
"""
from __future__ import annotations

import random


def _rhythm(kind, source, count, rng, slow):
    """Keep one cue from the drummer and move the other fingers together."""
    at = int(source[0][0])
    space = int(source[1][0]) - at
    gap = rng.choice((2, 2, 3, 4) if slow else (2, 3, 4))
    if kind == "late":
        # Leave most of a bar empty before the answering figure.
        end = rng.choice((24, 26, 28))
        tail = [end-gap, end]
        for remaining in range(count-3, 0, -1):
            tail.insert(0, max(16+2*(remaining-1), tail[0]-rng.choice((2, 2, 3))))
        return [at, *tail]
    if kind == "pickup":
        # Let a soft, high note precede a much stronger landing.
        lead = rng.choice((13, 14, 14))
        tail = [16]
        if count >= 4:
            tail.append(16+rng.choice((4, 6, 8)))
        if count == 5:
            tail.append(tail[-1]+gap)
        return [at, lead, *tail]
    # An accented jump and a little turn, answered by a lone long note.
    next_at = min(14-2*(count-3), at+max(3, space))
    head = [at, next_at]
    for i in range(count-3):
        head.append(min(14-2*(count-4-i), head[-1]+(2 if not i else gap)))
    return [*head, rng.choice((18, 20, 22, 24))]


def _sing(times, chords, keys, anchor, intervals, *, prior=None, after=None, model=()):
    """Price intervals and common pitches together, including the next entry."""
    paths = {}
    for j, at in enumerate(times):
        bar = at//16
        approach = 0 < j < len(times)-1 and at % 4 and times[j+1]-at <= 3
        next_paths = {}
        for pitch in keys:
            member = pitch % 12 in chords[bar]
            if not member and not approach:
                continue
            if not j:
                if prior is not None and abs(pitch-prior) > 7:
                    continue
                cost = .92*abs(pitch-anchor)
                if not model and bar == 0 and pitch % 12 in chords[2]:
                    cost -= 3.5
                next_paths[pitch] = cost, (pitch,), True
                continue
            # A repeated word should be audible even if the bass changes.
            # Its last note is free to follow the harmony.
            last = j == len(times)-1
            aim = intervals[j-1]
            weight = 0 if member else .35
            if model and not last:
                weight += 1.3*abs(pitch-model[j])
            if last and after is not None:
                gap = abs(pitch-after)
                if gap > 7:
                    continue
                weight += .35*gap + .85*(gap == 0)
            best = None
            for prev, (price, path, landed) in paths.items():
                move = pitch-prev
                step = abs(move)
                if step > 7 or (not landed and (not member or step not in (1, 2))):
                    continue
                if (not member and times[j]-times[j-1] <= 4 and step not in (1, 2)):
                    continue
                cost = price+weight+abs(move-aim)
                if not step:
                    cost += 3.5
                elif step <= 2 and j > 1 and (prev-path[-2])*move < 0:
                    cost -= .9
                if best is None or cost < best[0]:
                    best = cost, path+(pitch,), member
            if best is not None:
                next_paths[pitch] = best
        if not next_paths:
            return ()
        paths = next_paths
    return min(paths.values())[1]


def _play(times, pitches, level, chords, short, sustained, lean):
    line = []
    for j, (at, pitch) in enumerate(zip(times, pitches)):
        room = 16-at%16
        space = times[j+1]-at if j+1 < len(times) else 32-at%32
        # The quiet brush of a pickup, a resonant first stroke and the
        # accent after a rest all have different attack and release.
        pickup = pitch % 12 not in chords[at//16] or at%16 >= 13
        if pickup:
            hold, gain = min(2.6, .75*space), -16
        elif not j:
            hold = 3.8 if short else 8.2 if sustained else 5.1
            gain = 2
        elif j == len(times)-1:
            # Let the resolving pitch ring once, then release the answer
            # sooner to make the turn of the four bars easy to hear.
            hold = (4.7 if short else 8.4 if sustained else 6.5) * (.68 if at >= 32 else 1.)
            gain = -6 if at >= 32 else -2
        elif at-times[j-1] >= 7:
            hold, gain = (3.1 if short else 5.4 if sustained else 4.3), 1
        elif space <= 4:
            hold, gain = .78*space, -11
        else:
            hold, gain = (3 if short else 6.4 if sustained else 4.2), -5
        if lean:
            hold *= .8
        duration = round(min(hold, room-.2, space-.28), 3)
        line.append((at, duration, pitch, max(1, min(127, level+gain))))
    return line


def phrase(plan, lead, notes, chords, *, lean, short, sustained):
    """Only the automatic writer calls this. Saved and edited notes are final."""
    design = plan.get("design") or {}
    if (design.get("session_phrasing") != 1 or design.get("period") != 1
            or design.get("song_pocket") != 1 or design.get("manual_comp")
            or plan.get("length") != "auto_song" or len(chords) != 8
            or plan.get("style") not in ("trap", "melodic_trap", "drill", "boombap", "westcoast")
            or plan.get("density") not in ("open", "balanced")
            or (plan.get("rap") or {}).get("color") == "anthem" or plan.get("direction") == "switch"
            or any(plan.get(k) for k in ("edited_parts", "reference", "sketch", "songbook",
                                          "instrument_clip", "vocal_fit", "vocal_hook",
                                          "fixed_harmony", "custom_sections"))):
        return lead
    cells = [[n for n in lead if n[0]//32 == i] for i in range(4)]
    first, second, contrast, cadence = cells
    if (min(len(first), len(second)) < 3 or len(contrast) < 2 or not cadence
            or first[1][0] >= 16 or first[0][0] > 6):
        return lead
    keys = sorted(set(notes.values()))
    rng = random.Random(plan["seed"] ^ 0x534F4E47)
    flow = (plan.get("rap") or {}).get("flow")
    extra = "late" if flow == "late" or lean else "pickup" if flow == "push" else "reach"
    kind = rng.choice(("late", "pickup", "reach", extra))
    count = min(len(first), len(second)+(kind != "reach"), 4 if lean or sustained else 5)
    times = _rhythm(kind, first, count, rng, plan["bpm"] < 112)
    if min(b-a for a, b in zip(times, times[1:])) < 2:
        return lead
    # Aim for one identifiable interval, then turn back by step. The
    # direction and register come from this take's original melodic gesture.
    anchor = first[0][2]
    motion = next((m-anchor for _, _, m, _ in first if m != anchor), 0)
    sign = -1 if motion < 0 or not motion and anchor > keys[len(keys)//2] else 1
    reach = rng.choice((3, 4, 5, 7)) if abs(motion) < 3 else rng.choice((5, 7, abs(motion)))
    intervals = [sign*i for i in (reach, -2, rng.choice((-3, -2, 2)), -2)]
    word = _sing(times, chords, keys, anchor, intervals)
    if not word:
        return lead
    reply = [t+32 for t in times]
    if reply[-2] >= 48:
        # Take the last syllable away the second time. The preceding
        # note now has the weight of a landing.
        reply.pop()
    else:
        reply[-1] = 48+(4 if times[-1] == 16 else 0)
    answer = _sing(reply, chords, keys, word[0], intervals, prior=word[-1],
                   after=contrast[0][2], model=word)
    if not answer:
        return lead
    level = max(n[3] for n in first)
    a = _play(times, word, level, chords, short, sustained, lean)
    b = _play(reply, answer, level-3, chords, short, sustained, lean)
    from . import drums, phrases
    return phrases.swing_releases(a+b, drums.swing_for(plan))+contrast+cadence
