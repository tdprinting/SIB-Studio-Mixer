"""Let an upper chord tone answer the hook without adding another lead part."""
from __future__ import annotations

from itertools import groupby
import re

from . import beat_switch, drums


_SLOW = {"live:strings", "live:cello", "live:organ", "synth:pad", "synth:choir",
         "synth:drift", "synth:halo", "synth:velvet"}


def available(plan):
    design = plan["design"]
    if (design.get("comp_phrasing") != 1 or not (plan.get("playing") or {}).get("comp")
            or plan["style"] not in ("trap", "melodic_trap", "rnb")
            or plan["sounds"]["chords"] not in beat_switch.CHORD_PLAYERS
            or plan.get("custom_sections") or plan.get("length") in ("loop", "loop8")
            or not plan.get("chords") or "chords" in design.get("omit_parts", ())
            or "chords" in plan.get("edited_parts", ())):
        return False
    from .engine import sections
    return any(role in ("Intro", "Verse") and size >= 2 and "chords" in parts
               for role, size, _, parts in sections(plan))


def requested(text):
    return not re.search(
        r"\b(?:(?:steady|static|straight|unchanged|held|sustained|block) (?:intro |verse )?chords?"
        r"|(?:hold|sustain) (?:the )?(?:intro |verse )?chords?"
        r"|(?:no|without|skip|avoid) (?:intro |verse )?(?:key(?:board)?|piano|chord) (?:answers?|fills?|variations?))\b",
        text or "", re.I)


def _pulse(plan):
    """Quote one offbeat from the original tune and answer across the backbeat."""
    seed = plan["design"]["motif"]
    line = () if "melody" in plan["design"].get("omit_parts", ()) else plan.get("melody", ())
    cues = [round(t % 16) for t, *_ in line if t < 32 and 3 <= t % 16 <= 11 and round(t) % 4]
    call = cues[seed % len(cues)] if cues else (3, 6, 7, 10)[seed % 4]
    reply = (9, 10, 11)[seed//7 % 3] if call < 8 else (3, 5, 6, 7)[seed//7 % 4]
    return call, reply


def _held(notes, bar, front, swing, slow, space, pulse, turn):
    """Keep the lowest voice down and stay inside the original sustain."""
    # Leave some chords whole, including a different one on the way back.
    # A two-bar pickup only needs one gesture. A verse needs longer gaps.
    if bar.role == "Intro":
        if (bar.last and bar.size <= 2) or (bar.size > 2 and bar.i % 4 == 1 + turn % 3):
            return notes
    elif bar.i % 4 == (2 if turn % 2 else 0) and (space or turn % 3):
        return notes
    upper = sorted(notes, key=lambda n: -n[2])[:-1]
    if len(upper) > 1 and turn % 3 == 1:
        upper[0], upper[1] = upper[1], upper[0]
    call, reply = pulse if bar.i % 4 < 2 else pulse[::-1]
    for step in dict.fromkeys((call, reply, 6, 3, 10)):
        at = drums.apply_swing(step, swing)
        # The answer has to be audible as its own onset. Don't double the
        # consonant of the next lyric, or the tail of the previous line.
        if any(a-.95 < at < b+.4 for a, b, _ in front):
            continue
        for row in upper:
            t, d, pitch, v = row
            stop = min(t+d, bar.cut)
            if pitch < 49 or stop-at < (4.3 if slow else 2.5):
                continue
            if any(a < stop and b > at and abs(pitch-m) in (0, 1, 13) for a, b, m in front):
                continue
            result = list(notes)
            if slow or space or (turn + bar.i//2) % 2:
                # A pad or bow blooms in one motion. Never retrigger it.
                result.remove(row)
                level = .97
            else:
                # Release just this finger before a softer second strike.
                result[result.index(row)] = (t, round(step-t-.48, 4), pitch, v)
                level = .81
            result.append((step, round(stop-at, 4), pitch, max(1, round(v*level))))
            return sorted(result, key=lambda n: n[0])
    return notes


def _block(notes, bar, front, swing, turn):
    """Turn an R&B block re-strike into a smaller reply. Keep ninth resolutions."""
    if bar.i % 4 == (turn % 2)*2:
        return notes
    initial = {m for t, d, m, v in notes if t < 2}
    right = [row for row in notes if row[0] >= 5]
    if len(initial) < 3 or len(right) < 2 or len({round(n[0]) for n in right}) != 1:
        return notes
    at = drums.apply_swing(right[0][0], swing)
    busy = any(a-.95 < at < b+.4 for a, b, _ in front)
    # On a vocal entrance leave only actual changes in pitch. Otherwise
    # answer with the top note or a pair of fingers, never a second bass.
    echoes = sorted((n for n in right if n[2] in initial), key=lambda n: -n[2])
    keep = 0 if busy else 1 + (turn+bar.i) % 2
    omit = echoes[keep:]
    return [n for n in notes if n not in omit]


def arrange(plan, score, chart):
    from . import songcraft
    if not songcraft.active(plan, "key_answers"):
        return
    swing = drums.swing_for(plan)
    slow = plan["sounds"]["chords"] in _SLOW
    space = plan.get("take") == "Space" or plan["density"] == "open"
    pulse = _pulse(plan)
    seed = plan["design"]["motif"]
    solos = set()
    front = [[] for _ in chart]
    for part in ("melody", "counter"):
        solos.update(getattr(score[part], "solos", ()))
        for t, d, m, _ in score[part]:
            at = drums.apply_swing(t % 16, swing)
            stop = at+d
            if part == "counter" and getattr(score[part], "roles", None):
                stop = drums.apply_swing(t % 16+d, swing)
            front[int(t//16)].append((at, stop, m))
    result = []
    for i, group in groupby(score["chords"], key=lambda n: int(n[0]//16)):
        bar = chart[i][0]
        if (bar.role not in ("Intro", "Verse") or bar.size < 2 or i in solos
                or bar.cut < 10 or beat_switch.double_time(plan, bar)):
            result.extend(group)
            continue
        notes = [(t % 16, *rest) for t, *rest in group]
        turn = seed//11 + bar.phrase + bar.visit + (bar.role == "Verse")
        if len(notes) >= 2 and all(t < .5 and d >= 8 for t, d, *_ in notes):
            notes = _held(notes, bar, front[i], swing, slow, space, pulse, turn)
        elif bar.role == "Verse" and plan["style"] == "rnb" and not slow:
            notes = _block(notes, bar, front[i], swing, turn)
        result.extend((i*16+t, *rest) for t, *rest in notes)
    score["chords"][:] = result
