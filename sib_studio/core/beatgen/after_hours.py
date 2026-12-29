"""Slow R&B: a two-bar drum conversation and a longer harmonic turnaround."""
from __future__ import annotations

import random

from . import balance, flow, theory


def harmony(chords, scale, seed):
    """Keep the call, then let the second four bars take a different route home."""
    if scale not in ("major", "minor") or len(chords) != 4:
        return chords
    # A half-diminished chord is a passing harmony here. Don't sit on it
    # for two bars, or hold it at the end of the hook under the vocal.
    diminished = 1 if scale == "minor" else 6
    call = list(chords)
    for i in (3, 2, 1):
        if call[i] == diminished and (i == 3 or call[i-1] == diminished):
            call[i] = 3 if i < 3 else 4
    turns = ((5, 3), (3, 4), (5, 6), (2, 3), (6, 4), (3, 0), (3, 6)) if scale == "minor" else (
        (5, 3), (1, 4), (3, 4), (2, 5), (3, 0), (5, 4))
    choices = [pair for pair in turns if pair != tuple(call[2:]) and pair[0] != call[1]]
    close = random.Random(seed ^ 0x8B7A).choice(choices)
    return [*call, *call[:2], *close]


def active(plan):
    from . import production_mix
    return ((plan.get("design") or {}).get("night_pocket") == 1
            and plan.get("direction") in (None, "night") and plan["style"] == "rnb"
            and production_mix.active(plan) and plan["density"] != "full"
            and plan["rhythm"].get("fills") != "more"
            and not plan.get("sketch") and not plan.get("instrument_clip")
            and plan["sounds"].get("drums") != "kit:ref"
            and not {"drums", "bass"}.intersection(plan.get("edited_parts", ())))


def _opening(plan, bar):
    """Move one pickup between the two bars; keep the singer's first cue."""
    r = plan["rhythm"]
    a, b = r["cell"]
    seed = r["seed"]
    # Keep the main accent when a hook returns. The last hook moves
    # the answer across the clap, leaving the other bar to ring.
    turn = (seed ^ (seed >> 6)) + bar.i//8 + bar.visit
    late = (9, 10, 11, 13, 14)
    echo = late[(turn//11 + bar.visit) % len(late)]
    second = (3, 6, 7)[turn//53 % 3]
    phrases = (
        ((0, a), (0, b)),
        ((0, a), (0, echo)),
        ((0, a), (0, second, echo)),
        ((0, a, b), (0,)),
        ((0, a, echo), (0, second)),
        ((0, a), (0, a, b)),
        ((0, a), (0, second, 13)),
        ((0, a, echo), (0, b)),
        ((0, a), (0, second)),
    )
    return phrases[turn % len(phrases)][bar.i % 2]


def feet(plan, bar, written):
    """An answering kick can move, but the opening syncopation remains the cue."""
    if not written or bar.last or bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B"):
        return written
    i = flow.slot(bar)
    if i in (3, 7) or plan.get("take") == "Bounce":
        return written
    a, b = plan["rhythm"]["cell"]
    seed = plan["rhythm"]["seed"]
    verse = bar.role == "Verse"
    turn = ((seed ^ (seed >> 5)) + bar.visit + bar.i//8 + verse) % 4
    space = plan["density"] == "open" or plan.get("take") == "Space" or plan["energy"] < .8
    if i < 2 and not verse and not space and plan["design"].get("kick_answers") == 1:
        return _opening(plan, bar)
    if i == 0:
        return written
    if i == 1:
        # Leave a long tone on one; answer behind the second clap only
        # when the first bar wasn't already followed by a lyric pickup.
        if space or verse and not bar.visit and bar.i < 4:
            return (0,) if turn % 2 else (0, b)
        return (0, b) if turn < 2 else (0, 7, 13) if turn == 2 else (0, 3, 10)
    if i == 2:
        return (0, a) if verse or space or turn != 3 else (0, a, 14)
    if i == 4:
        if space or verse and not bar.visit:
            return (0,)
        # The lead is back; echo the accent rather than playing over it.
        return ((0, a), (0, b), (0,), (0, a, 11))[turn]
    if i == 5:
        if space:
            return (0,)
        return ((3, 10), (0, 6, 13), (0, b), (0, 7))[turn]
    if space or verse:
        return (0, a) if turn % 2 else (0,)
    if bar.final_hook:
        return 0, a, 14
    return (0, 9) if turn % 2 else (0, a)


def bass_cues(plan, bar, kit):
    """Let the foot answer a low pedal without striking the same 808 three times."""
    r = plan["rhythm"]
    if ((plan.get("design") or {}).get("kick_answers") != 1 or not active(plan)
            or not r["sub"] or r["bass"] != "auto" or r["touch"] == "space"
            or plan.get("take") in ("Space", "Bounce") or flow.slot(bar) != 0
            or bar.role not in ("Hook", "Loop", "Loop A") or bar.last):
        return kit
    kicks = [t for t, name, _ in kit if name == "kick"]
    if len(kicks) == 3 and kicks[-1] >= 9:
        return [hit for hit in kit if hit[:2] != (kicks[-1], "kick")]
    return kit


def early_hat(plan, bar, step):
    """Bring the eighths back a little at a time after the exposed lyric."""
    if (not active(plan) or bar.i % 8 < 2 or plan["density"] == "open" or plan.get("take") == "Space"):
        return False
    accent = (2, 6, 10, 14)[(plan["rhythm"]["seed"]//17 + bar.phrase) % 4]
    return step in (8, accent) or bar.i % 8 == 3 and step in (0, (accent+8) % 16)


def hands(plan, bar, hits):
    """Let the rim carry the pulse when the hat lifts. Save a ghost for the gap."""
    if not hits or bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B"):
        return hits
    r = plan["rhythm"]
    i = flow.slot(bar)
    seed = r["seed"]
    verse = bar.role == "Verse"
    light = verse or plan["density"] == "open" or plan.get("take") == "Space"
    full = bar.final_hook or plan.get("take") == "Bounce"
    side = (i + bar.visit + seed//13) % 2
    turn = (seed//19 + bar.phrase + bar.visit) % 4
    kicks = {round(t) for t, k, _ in hits if k == "kick"}
    # The first verse uses a soft rim. At high humanization it can play
    # quieter than a ghost, but it still carries beats two and four.
    back = {round(t) for t, k, _ in hits if k in balance.BACK and abs(t % 8 - 4) < .16}
    # Accents stay with the two-bar pattern. Choose one weak eighth to
    # omit, first behind the kick and then in front of the opposite clap.
    rest = (2, 10, 6, 14)[(turn + side*2) % 4]
    ghost = []
    out = []
    for t, name, v in hits:
        step = round(t)
        if name in ("hat", "openhat", "shaker", "pedal"):
            if step in back:
                if light or not full or step != (4 if side else 12):
                    continue
                v = round(.68*v)
            elif step == rest and step not in kicks and name != "openhat" and not full:
                continue
            elif name == "hat" and step % 4:
                v = round(v*(.96 if step in kicks else .81 if light else .88))
            elif name == "hat" and step == (8 if side else 0):
                v = round(.8*v)
        elif name in balance.BACK and abs(t % 8 - 4) >= .16 and (name == "rim" or v < 62):
            if step not in kicks and (step not in back or abs(t-step) > .22):
                ghost.append((t, name, min(61, v)))
            continue
        out.append((t, name, v))
    if ghost and r["fills"] != "off" and (bar.last or not light and (i % 2 or full)):
        busy = {round(t) for t, *_ in out}
        out.append(min(ghost, key=lambda h: (round(h[0]) in busy, abs(h[0]-r["ghost"]))))
    return sorted(out)


def release(plan, bar, start, gap, gate, limit):
    """Alternate a long sub with a short answer and a breath before the clap."""
    if (not active(plan) or not plan["rhythm"]["sub"] or plan["rhythm"]["bass"] != "auto"
            or plan.get("take") in ("Space", "Bounce")
            or bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B")):
        return gate, limit
    i = flow.slot(bar)
    if not start and i % 4 == 0:
        return gate, limit
    if start >= 9:
        return .74, 3.7
    if i % 2 and start < 8 and gap+start >= 12:
        return .88, 11.6-start
    if i in (2, 6) and gap >= 6:
        return .74, 7.35 if start else 9.8
    return (.83 if start else .88), limit


def finger_bass(plan):
    """The chosen rhythm, including the kind of bassist, survives recasting."""
    return ((plan.get("design") or {}).get("finger_bass") == 1
            and active(plan) and not plan["rhythm"]["sub"] and plan["rhythm"]["bass"] == "auto")


def suspension_cues(plan, bar=None):
    """Write the bassist's cues once, when the harmony and bass take are chosen.

    A held fourth resolving into the third is part of the tune. Save the
    relevant pitches and times with the bass so later melody or vocal edits
    don't move a player's fretting hand. A chord card replaces one bar only.
    """
    prior = plan["design"].get("bass_cues", ())
    cues = [row for row in prior if row[0] != bar] if bar is not None else []
    omitted = () if plan.get("custom_sections") else plan["design"].get("omit_parts", ())
    spacing = plan["design"].get("line_spacing") == 1 and not plan.get("fixed_harmony")
    for name in ("melody", "counter"):
        if name in omitted or name in plan.get("edited_parts", ()):
            continue
        line = plan[name]
        sung = name == "counter" and bool(plan.get("vocal_hook"))
        for (t, d, pitch, _), (u, _, dest, _) in zip(line, line[1:]):
            index = int(t//16)
            if bar is not None and index != bar:
                continue
            # The first singer can breathe before the long syllable.
            # The bassist hears the pickup even when the two aren't tied.
            breath = 1.6 if spacing and sung else 1.
            if u//16 != index or u > t+d+breath or d*15/plan["bpm"] < .29:
                continue
            prog = plan["progression"]
            root = theory.degree_pitch(plan["root"], plan["scale"], prog[index % len(prog)])
            below = pitch-1
            if (below-root) % 12 not in (3, 4, 7):
                continue
            if below != dest:
                # A singer may circle the fifth via the seventh. A long
                # instrumental pickup can also rise to the seventh, with
                # the fifth left to the bass player after the resolution.
                modal = sung and plan["design"].get("modal_turns") == 1
                interval = (below-root) % 12
                # A singer can rise from the flat sixth to the upper root
                # before dropping into the seventh. Hold back the fifth
                # during that vowel as well as during a stepwise approach.
                rises = (sung and plan["design"].get("night_resolution") == 1
                         and interval == 7 and dest-pitch == 4)
                neighbor = (sung or name == "melody") and spacing and (abs(dest-pitch) <= 3 or rises)
                if not (modal and interval == 7 or neighbor):
                    continue
                chord = {m % 12 for s, _, m, _ in plan["chords"] if s//16 == index}
                # The pianist can omit the fifth in a four-note ninth.
                # The bassist still has that string available, just as a
                # returning fourth can sit above the third of an add9.
                hidden_fifth = neighbor and interval == 7 and (root+2) % 12 in chord
                if pitch % 12 in chord or not hidden_fifth and below % 12 not in chord:
                    continue
            cues.append([index, t%16, d, below%12, sung])
    return sorted(cues)


def _suspensions(plan, bar):
    """Read the stored cues on the same swung clock for either bass rhythm."""
    from . import drums
    swing = drums.swing_for(plan)
    avoid = []
    if bar.role in ("Hook", "Loop", "Loop A", "Loop B"):
        for index, t, d, pitch, vocal in plan["design"].get("bass_cues", ()):
            if index == flow.slot(bar) % plan["loop_bars"]:
                start = drums.apply_swing(t, swing)
                end = drums.apply_swing(t+d, swing) if vocal else start+d
                avoid.append((start, end, pitch))
    return swing, avoid


def full_line(plan, bar, low, chord=()):
    """The busier drummer keeps every accent while a held note resolves."""
    suspended = (chord and plan["design"].get("night_resolution") == 1
                 and not (plan.get("custom_sections") or plan.get("fixed_harmony"))
                 and (bar.root_pc+5) % 12 in chord and (bar.root_pc+4) % 12 not in chord)
    if (len(low) < 2 or plan["design"].get("line_spacing") != 1
            or not (suspended or plan["design"].get("bass_cues"))
            or plan["rhythm"]["bass"] != "auto" or plan["rhythm"]["sub"]
            or {"bass", "drums", "chords"}.intersection(plan.get("edited_parts", ()))):
        return low
    from . import drums
    swing, avoid = _suspensions(plan, bar)
    root = low[0][2]
    for j, (t, d, pitch, level, glide) in enumerate(low):
        if (not j or glide is not None or (pitch-root) % 12 not in (3, 4, 7)
                or j == len(low)-1 and t >= 9 and (bar.i % 2 or bar.last)):
            continue
        at = drums.apply_swing(t, swing)
        if ((suspended and (pitch-bar.root_pc) % 12 == 4 and d*15/plan["bpm"] >= .24)
                or any(pitch % 12 == n and min(end, at+d)-max(start, at) >= max(1.25, .24*plan["bpm"]/15)
                       for start, end, n in avoid)):
            low[j] = t, d, root, level, glide
    return low


def finger_line(plan, bar, low, chord, dest, kit):
    """Damp repeats, answer the root and stay within a string crossing of the next chord."""
    if not low or any(g is not None for *_, g in low):
        return low
    target = 29 + (theory.degree_pitch(plan["root"], plan["scale"], dest)-29) % 12
    if len(low) > 1:
        # A high passing note above a low destination can be a major ninth
        # away, especially in the unaccompanied bridge. Keep the approach on
        # the incoming string without moving the root or changing its pitch class.
        t, d, m, v, g = low[-1]
        # A leading tone can also sit one semitone above the bottom of a
        # sustained bridge voicing. Play the step into the next root below it.
        near = ((plan["design"].get("modal_turns") == 1 or plan["design"].get("night_resolution") == 1)
                and bar.role == "Bridge" and chord
                and "chords" not in plan.get("edited_parts", ()) and 10 <= m-target <= 11
                and m >= 41 and (m-1) % 12 in chord and (m+1) % 12 not in chord)
        if t >= 9 and (m-target > 12 or near) and abs(m-12-low[-2][2]) <= 12:
            low = [*low[:-1], (t, d, m-12, v, g)]
    if not kit or bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B"):
        return low
    r = plan["rhythm"]
    seed = r.get("bass_seed", r["seed"])
    i = flow.slot(bar)
    # The four-bar figure keeps its interval when it returns; the second half
    # and returning verses have their own last accent and left-hand release.
    turn = ((seed ^ (seed >> 5)) + i//4*(1+seed//37) + bar.visit + (bar.role == "Verse")) % 4
    root = low[0][2]
    ghost = any(k == "deadpluck" for _, k, _ in kit)
    short = plan.get("take") == "Bounce" or r["touch"] == "staccato"
    quiet = plan.get("take") == "Space" or plan.get("density") == "open"
    from . import drums
    swing, avoid = _suspensions(plan, bar)
    played = []
    for j, (t, d, m, v, g) in enumerate(low):
        last = j == len(low)-1
        pickup = last and t >= 9 and (i % 2 or bar.last)
        # Leave the downbeat and the approach to the next root intact. A
        # muted offbeat can answer with the third, fifth or a high octave.
        if j and not pickup and chord and "chords" not in plan.get("edited_parts", ()):
            previous = played[-1][2]
            goal = target if last else low[j+1][2]
            tones = [k for k in range(29, 49)
                     if k % 12 in chord and (k+1) % 12 not in chord
                     and (k-root) % 12 in (0, 3, 4, 7)
                     and abs(k-previous) <= 12 and abs(goal-k) <= 12]
            if avoid:
                # Let the third arrive with its resolution. A fifth or an
                # octave can still answer the kick under a long suspension.
                at = drums.apply_swing(t, swing)
                minimum = (max(1.2, .24*plan["bpm"]/15) if plan["design"].get("line_spacing") == 1
                           else max(1.5, .28*plan["bpm"]/15))
                hold = {pc for start, end, pc in avoid if min(end, at+d)-max(start, at) >= minimum}
                tones = [k for k in tones if k % 12 not in hold or k % 12 == root % 12] or tones
            if tones:
                accent = (turn + i % 2 + j-1 + (i//2 % 2)*(seed//13)) % 4
                step = (0, 4, 7, 12 if short and not quiet else -5)[accent]
                if quiet and not i % 2:
                    step = 0
                def cost(k):
                    return (abs(k-(root+step)) + .35*abs(k-goal) + .16*abs(k-previous)
                            + (2.6 if step and k == previous else 0))
                m = min(tones, key=cost)
        if d > .95:
            shape = (turn + i + j + seed//11) % 4
            # Let the first low note ring; make the reply or return shorter.
            # Gate reductions leave swing, prior stops and short kicks intact.
            ratio = ((.92, .76, 1., .84) if j else (1., .9, .96, .8))[shape]
            if not j and i % 4 == 0:
                ratio = 1.
            if j and played[-1][2] == m:
                ratio *= .88
            d = round(d*ratio, 4)
            if ghost and t < 8:
                d = min(d, 8.65-t)
        played.append((t, d, m, v, g))
    return played
