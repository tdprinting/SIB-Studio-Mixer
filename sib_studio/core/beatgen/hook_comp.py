"""Vary a returning hook's accompaniment inside the original chord shapes."""
from __future__ import annotations

from collections import Counter
from itertools import groupby
import re

from . import drums, guitar


def eligible(plan):
    if (not (plan.get("playing") or {}).get("comp") or plan.get("custom_sections")
            or plan.get("length") in ("loop", "loop8") or not plan.get("chords")
            or "chords" in plan.get("edited_parts", ()) or "chords" in plan["design"].get("omit_parts", ())):
        return False
    if guitar.active(plan, "chords"):
        if not guitar.accompany(plan):
            return False
        if plan["guitar"]["mode"] != "pick":
            # These players already have separate response patterns.
            if plan["playing"].get("country") in ("radio", "shuffle", "trap"):
                return False
            if plan["style"] == "rnb":
                return False
        return True
    return plan["style"] != "rnb"


def can_play(plan):
    if plan["design"].get("comp_phrasing") != 1 or not eligible(plan):
        return False
    from .engine import sections
    played = [n for role, n, _, parts in sections(plan) if role == "Hook" and "chords" in parts]
    return any(n > 2 for n in played[1:])


def requested(text):
    return not re.search(
        r"\b(?:(?:same|steady|unchanged|repeat(?: the)?) (?:hook|chorus) (?:backing|accompaniment|strums?|picking|chord rhythm)"
        r"|(?:no|without|skip|avoid) (?:hook |chorus )?(?:accompaniment|strum|picking|chord rhythm) variations?)\b",
        text or "", re.I)


def answers(plan, sections):
    """Keep the first audible statement and the opening two bars of every return."""
    from . import songcraft
    if not songcraft.active(plan, "hook_comp"):
        return {}
    visits = {}
    first = True
    index = 0
    for role, size, _, parts in sections:
        if role == "Hook" and "chords" in parts:
            if not first:
                for i in range(2, size):
                    if i % 4 in (2, 3) or i == size-1:
                        visits[index+i] = "close" if i % 4 == 3 or i == size-1 else "lift"
            first = False
        index += size
    return visits


def _turn(plan, bar):
    return plan["arrangement_seed"]//17 + bar.visit + bar.phrase


def guitar_hits(plan, bar, hits, mode, gesture):
    """Play a pinch or leave out a light upstroke. The thumb keeps time."""
    if not gesture or len(hits) < 3:
        return hits
    turn = _turn(plan, bar)
    repeats = Counter(m for _, _, _, pitches in hits for m in pitches)
    attacks = Counter(t for t, *_ in hits)
    close = gesture == "close"
    if mode == "pick":
        # A finger can land with the thumb instead of in between beats.
        # Don't disturb the thumb at seven in the R&B answering bar.
        free = [(t, j) for j, (t, d, v, notes) in enumerate(hits) if t >= 5 and t % 4
                and not (plan["style"] == "rnb" and t == 7)
                and attacks[t] == 1 and len(notes) == 1]
        if not close:
            for dest in ((8, 12) if turn % 2 else (12, 8)):
                if attacks[dest] != 1:
                    continue
                chord = next(row[3] for row in hits if row[0] == dest)
                if len(chord) != 1:
                    continue
                for t, j in sorted(free, key=lambda row: (abs(row[0]-dest), row[0] < dest)):
                    _, d, v, notes = hits[j]
                    if abs(t-dest) > 3 or notes[0] <= chord[0]:
                        continue
                    if any(k != j and abs(s-dest) < 2 and notes[0] in group
                           for k, (s, _, _, group) in enumerate(hits)):
                        continue
                    result = list(hits)
                    result[j] = (dest, min(d, 15.8-dest), min(82, v+5), notes)
                    return sorted(result, key=lambda h: (h[0], h[3][0]))
    else:
        # Keep the bass and both downstrokes. Leave the two highest
        # strings ringing through one upstroke at the end of the phrase.
        free = [(t, j) for j, (t, _, v, group) in enumerate(hits)
                if t in (2, 6, 10, 14) and v <= 70 and attacks[t] == 1]
    # Remove only a repeated string. A guide tone that occurs once must
    # still reach the chart, even when the bass or soloist is muted.
    options = [(t, j) for t, j in free if all(repeats[m] > 1 for m in hits[j][3])]
    if not options:
        return hits
    target = (14 if bar.last or turn % 2 else 10) if close else (6 if turn % 2 else 10)
    t, j = min(options, key=lambda pair: (abs(pair[0]-target), -pair[0]))
    result = list(hits)
    if not close and mode != "pick":
        # Shift one light brush to the other side of the same backbeat.
        dest = {2: 6, 6: 2, 10: 14, 14: 10}[t]
        if not attacks[dest] and not (dest == 14 and bar.last):
            _, d, v, stroke = result[j]
            result[j] = (dest, min(d, 15.8-dest), v, stroke)
            return sorted(result)
    result.pop(j)
    return result


def _syncopate(notes, group, front, sw, offsets):
    """Move an upper stab into a free subdivision, keeping the same fingers."""
    old = round(group[0][0])
    rest = [row for row in notes if row not in group]
    for step in offsets:
        if step == old:
            continue
        start = drums.apply_swing(step, sw)
        end = start + max(t-old+d for t,d,*_ in group)
        if end > 15.85 or any(abs(drums.apply_swing(t, sw)-start) < 1.75 for t,*_ in rest):
            continue
        if any(at < end+.12 and at+d > start-.12 and abs(m-k) in (0, 1, 13)
               for at,d,k in front for _,_,m,_ in group):
            continue
        if any(drums.apply_swing(t, sw) < end+.25 and drums.apply_swing(t, sw)+d > start-.25
               and abs(m-k) in (0, 1, 13) for t,d,k,_ in rest for _,_,m,_ in group):
            continue
        return sorted(rest+[(t-old+step, d, m, v) for t,d,m,v in group], key=lambda n: n[0])


def _bows(notes, lead, sw, gesture, turn):
    """Stagger a held upper bow while the lower player carries the chord."""
    if len(notes) != 2 or notes[0][0] or notes[1][2] <= notes[0][2]:
        return notes
    lower, upper = notes
    t, d, pitch, v = upper
    stop = t+d
    # An exposed lower part may already lift early for a passing tone.
    # Keep that handover and any two-note suspension exactly as written.
    if lower[1] < stop-.1 or stop < 12:
        return notes
    entries = (6, 8, 4) if gesture == "lift" else (10, 7, 6)
    if turn % 2:
        entries = (entries[1], entries[0], entries[2])
    for step in entries:
        at = drums.apply_swing(step, sw)
        if abs(step-t) < 2 or stop-at < 4:
            continue
        if any(a < stop and a+w > at-.6 and abs(m-pitch) in (0, 1, 13) for a,w,m in lead):
            continue
        return [lower, (step, round(stop-at, 4), pitch, v)]
    return notes


def _keys(plan, bar, notes, front, gesture, sw):
    """Answer on upper keys within the written gate, or let the last stab breathe."""
    from . import continuity
    close = gesture == "close"
    turn = _turn(plan, bar)
    pulse = plan["design"]["pulse"]
    lead = [(drums.apply_swing(t, sw), d, m) for t,d,m,_ in front]
    if (plan["sounds"]["chords"] == "live:strings" and continuity.active(plan)
            and plan["chord_rhythm"] not in ("stabs", "pulse")):
        return _bows(notes, lead, sw, gesture, turn)
    groups = [list(group) for _, group in groupby(notes, key=lambda row: round(row[0]))]
    # The downbeat, pedal and unique guide tones stay where the arranger
    # played them. A clipped or broken figure can leave a rest near its end.
    if len(groups) >= 2 and groups[-1][0][0] >= 6:
        country = plan["style"] == "country"
        if country:
            positions = [i for i, rows in enumerate(groups) if round(rows[0][0]) in (6, 14)]
            if close:
                positions.reverse()
        else:
            positions = [-2, -1] if not close and len(groups) >= 3 else [-1]
        counts = Counter(m for t, d, m, v in notes)
        for index in positions:
            group = groups[index]
            optional = [row for row in group if counts[row[2]] > 1 and row[2] >= 49]
            if not optional:
                continue
            if len(group) == len(optional):
                if not close and len(group) <= 2 and max(n[1] for n in group) < 2.5:
                    # Answer the backbeat on either side of three. Keep an
                    # eighth-note clock for the country pianist's right hand.
                    taps = (pulse[1], 7, 9, 6) if turn % 2 else (9, 6, pulse[1], 7)
                    moved = _syncopate(notes, group, lead, sw, (10,) if country else taps)
                    if moved:
                        return moved
                if close and (bar.last or len(groups) > 2):
                    return [row for row in notes if row not in group]
            if len(group) > 1:
                # Let the top voice speak clearly above a softer shell.
                leave = max(group, key=lambda row: row[2])
                if any(row != leave for row in optional):
                    return [row for row in notes if row == leave or row not in optional]

    # A sustained texture needs only one moving finger. Keep its existing
    # release, and don't land on a lead, reply, or singer's unison.
    long = [row for row in notes if row[0] < 2 and row[1] >= 7.]
    if len(long) < 2:
        return notes
    steps = (pulse[1], 6, 4, 3) if close else (pulse[-1], 10, 7, 6)
    if turn % 2:
        steps = (steps[2], *steps)
    for s in dict.fromkeys(steps):
        at = drums.apply_swing(s, sw)
        if any(abs(drums.apply_swing(t, sw)-at) < 1.5 for t, *_ in notes):
            continue
        for row in sorted(long, key=lambda n: -n[2])[:-1]:
            t, d, m, v = row
            gap = at-drums.apply_swing(t, sw)
            end = min(t+d, bar.cut)
            if gap < 2.5 or end-at < 2.:
                continue
            if any(abs(m-pitch) in (0, 1, 13) and a < end and a+w > at-.6 for a,w,pitch in lead):
                continue
            delay = close or plan.get("density") == "open" or plan.get("take") == "Space"
            result = list(notes)
            if delay:
                result.remove(row)
            else:
                result[result.index(row)] = t, round(min(s-t, gap)-.32, 4), m, v
            result.append((s, round(end-at, 4), m, max(1, round(v*(.93 if delay else .76)))))
            return sorted(result, key=lambda n: n[0])
    return notes


def play_keys(plan, score, chart, gestures):
    """Keep the accompaniment independent of other players' writing and solos."""
    if not gestures or guitar.accompany(plan):
        return
    chords = score["chords"]
    sw = drums.swing_for(plan)
    solos = set(getattr(score["melody"], "solos", ())) | set(getattr(score["counter"], "solos", ()))
    front = {i: [] for i in gestures}
    for track in (score["melody"], score["counter"]):
        for t, *row in track:
            i = int(t//16)
            if i in front:
                front[i].append((t % 16, *row))
    result = []
    for i, group in groupby(chords, key=lambda n: int(n[0]//16)):
        if i not in gestures or i in solos:
            result.extend(group)
            continue
        original = list(group)
        notes = [(t % 16, *row) for t, *row in original]
        played = _keys(plan, chart[i][0], notes, front[i], gestures[i], sw)
        if played is notes:
            result.extend(original)
        else:
            result.extend((i*16+t, *row) for t,*row in played)
    chords[:] = result
