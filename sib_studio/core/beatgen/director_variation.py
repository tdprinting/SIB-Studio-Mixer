"""Small, reversible phrase edits using the chord chart heard on this take.

Choose a closing note only after the section substitutions, performance and
previous directions are known. Never rebuild the loop for a local change.
"""
from __future__ import annotations

from collections import defaultdict

from . import registers


def allowed(plan, lane, trade=False):
    if (plan.get("writing") != 1 or not plan.get("director") or plan.get("custom_sections")
            or any(plan.get(k) for k in ("songbook", "instrument_clip", "sketch", "vocal_hook", "reference"))
            or plan.get("design", {}).get("player_edits")):
        return False
    parts = (lane, "counter") if trade else (lane,)
    written = plan.get("edited_parts", ())
    if "chords" in written or any(k in written for k in parts):
        return False
    if trade:
        from . import director_moves
        if (plan["sounds"]["counter"] == plan["sounds"]["melody"]
                or not all(director_moves._audible(plan, k) for k in parts)):
            return False
    return True


def _turn(notes, j, chord, root, lo, hi, direction, support):
    """A close chord tone with a clean landing and an easy next entrance."""
    t, length, old, vel = notes[j]
    left = notes[j-1][2] if j and notes[j-1][0] >= t-18 else old
    right = notes[j+1][2] if j+1 < len(notes) and notes[j+1][0] < t+18 else None
    options = []
    for midi in range(max(old-7, lo), min(old+7, hi)+1):
        if midi == old or midi % 12 not in chord or direction and (midi-old)*direction < 0:
            continue
        if abs(midi-left) > 7 or right is not None and abs(right-midi) > 8:
            continue
        # An exposed semitone against a sounding answer is more conspicuous
        # than an ordinary colour inside the accompaniment.
        if any(abs(midi-m) <= 1 and min(t+length, at+d) > max(t, at)+.25
               for at, d, m, _ in support):
            continue
        step = abs(midi-old) + .52*abs(midi-left)
        step += 3.0*(midi == left) - 1.45*(midi % 12 == root)
        if right is not None:
            step += .51*abs(midi-right) + 2.*(midi == right)
        options.append((step, midi))
    if options:
        pitch = min(options)[1]
        notes[j] = (t, length, pitch, vel)
        return True


def _trade(source, indexes, reply, bar, lo, hi, chord):
    """Let a second player take the end of a line. Add no attacks."""
    candidates = []
    for j in indexes[-2:]:
        note = source[j]
        t, span, midi, v = note
        if (midi % 12 not in chord or span < .36
                or any(min(t+span, at+d) > max(t, at)-.32 for at, d, *_ in reply)):
            candidates.clear()
            continue
        playable = [p for p in (midi, midi-12, midi+12) if lo <= p <= hi]
        if not playable:
            candidates.clear()
            continue
        key = min(playable, key=lambda m: abs(m-midi))
        if candidates and (key - candidates[-1][1][2] != midi-source[j-1][2]
                           or candidates[-1][1][0]+candidates[-1][1][1] > t):
            candidates.clear()
        candidates.append((j, (t, span, key, max(1, round(v*.92)))))
    if candidates:
        # A lone held note may answer the previous bar. Never move the
        # only statement available to the listener.
        if len(candidates) == len(indexes) and (len(indexes) > 1 or not bar.i):
            candidates = candidates[1:]
        return candidates
    return []


def apply(plan, output, chart, move):
    lane = move["lane"]
    trade = move["action"] == "trade"
    if not chart or not allowed(plan, lane, trade):
        return
    notes = output[lane]
    reply = output["counter" if lane == "melody" else "melody"]
    if hasattr(notes, "roles") or trade and hasattr(reply, "roles"):
        return
    sound = plan["sounds"]["counter" if trade else lane]
    lo, hi = registers.lead_bounds(sound)
    by_bar = defaultdict(list)
    support = defaultdict(list)
    for j, (t, *_) in enumerate(notes):
        by_bar[int(t//16)].append(j)
    for n in reply:
        i = int(n[0]//16)
        for onset in (i-1, i, i+1):
            support[onset].append(n)
    removed = set()
    changed = None
    rows = plan["director"].get("parts")
    for start, end in move["windows"]:
        # Leave the start of a statement alone. In each group of four,
        # work backwards to a note in the second half of the phrase.
        for a in range(start, min(end, len(chart)), 4):
            b = min(a+4, end, len(chart))
            for i in range(b-1, a+(b-a)//2-1, -1):
                indexes = by_bar.get(i)
                if not indexes or i in getattr(notes, "solos", ()):
                    continue
                bar, chord, seats = chart[i]
                if not chord or len(chord) >= 7:
                    continue
                if trade and ("counter" not in seats or i in getattr(reply, "solos", ())
                              or rows and i < len(rows) and not rows[i][4]):
                    continue
                if len(indexes) < 2 and not any(by_bar.get(k) for k in range(max(0, i-2), i)):
                    continue
                def free(j):
                    t, length, pitch, _ = notes[j]
                    return (t+length <= (i+1)*16+.01 and length >= .36
                            and not any((t, pitch) in getattr(notes, key, ())
                                        for key in ("landings", "fingers", "steel_chords"))
                            and (not j or notes[j-1][0]+notes[j-1][1] <= t+.07)
                            and (j+1 == len(notes) or notes[j+1][0] >= t+length-.07))
                if trade:
                    take = _trade(notes, indexes, support[i], bar, lo, hi, chord)
                    if take and all(free(j) for j, _ in take):
                        for j, note in take:
                            removed.add(j)
                            reply.append(note)
                        break
                else:
                    j = indexes[-1]
                    if free(j) and _turn(notes, j, chord, bar.root_pc, lo, hi, move["amount"], support[i]):
                        changed = i
                        break
    if removed:
        notes[:] = [n for i, n in enumerate(notes) if i not in removed]
        reply.sort(key=lambda n: n[0])
    return changed


def repeated(notes, sections):
    """Return one four-bar statement on the last hook which repeats wholesale.

    Compare the actual pitches and sixteenth-note positions, ignoring touch.
    Only the answering half can change. Leave a recognized opening intact.
    """
    hooks = []
    offset = 0
    for role, width, *_ in sections:
        if role == "Hook" and width >= 4:
            hooks.append((offset, width))
        offset += width
    if len(hooks) < 2:
        return
    played = defaultdict(list)
    for t, _, m, _ in notes:
        played[int(t//16)].append((round(t%16), m))
    def phrase(start):
        return tuple((i, step, pitch) for i in range(4) for step, pitch in played[start+i])
    previous = {phrase(a+j) for a, n in hooks[:-1] for j in range(0, n-3, 4)}
    start, n = hooks[-1]
    for j in reversed(range(0, n-3, 4)):
        closing = phrase(start+j)
        if len(closing) >= 3 and closing[-1][0] >= 2 and closing in previous:
            return [start+j, start+j+4]


def reprise(plan, output, chart, window):
    """Play a saved return with the same operation that drives the edit desk."""
    if window[1] <= len(chart):
        return apply(plan, output, chart,
                     dict(lane="melody", action="turn", amount=0, windows=[window]))
