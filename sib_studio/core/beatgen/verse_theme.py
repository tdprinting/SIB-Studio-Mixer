"""A quieter instrumental verse built from the opening interval of this take."""
from __future__ import annotations

import re

from . import drums, theory, voices


def explicit(text):
    return bool(re.search(
        r"\b(?:verse (?:melod(?:y|ies)|lead|tune)|melodic verses?|"
        r"(?:melody|lead|tune) (?:(?:in|on|through|during) (?:the )?verses?|throughout))\b", text or "", re.I))


def can_play(plan):
    if (plan["style"] not in ("rnb", "trap", "melodic_trap", "boombap", "westcoast")
            or voices.used(plan) or not plan.get("melody") or "melody" in plan.get("edited_parts", ())):
        return False
    form = plan.get("custom_sections")
    if not form:
        if plan["length"] in ("loop", "loop8") or "melody" in plan["design"].get("omit_parts", ()):
            return False
        if not any(r["role"] == "Verse" for r in plan["design"].get("section_parts", ())):
            return True
        # Inspect the available chairs before the switch is on. Fixed forms
        # normally omit the lead from the first verse until it is requested.
        from . import arrangement, engine
        form = engine.SONG_FORMS[plan["length"]][1]
        if form is None:
            form = arrangement.with_lengths(plan, arrangement.auto_form(plan))
        form = arrangement.section_parts(plan, [(r, n, e, parts | {"melody_soft"})
                                                for r, n, e, parts in form if r == "Verse"])
    return any(role == "Verse" and {"melody", "melody_soft"}.intersection(parts)
               for role, _, _, parts in form)


def requested(plan):
    """A full R&B instrumental can carry the verse. Leave an MC's bars open."""
    text = (plan.get("idea") or "").lower()
    if voices.backing(text) or re.search(
            r"\b(?:(?:open|empty|sparse|quiet|bare) verses?|(?:keep|leave) (?:the )?verses? open|"
            r"(?:no|without|avoid|skip) (?:a |the |any )?(?:verse (?:melod(?:y|ies)|lead)|"
            r"(?:melody|lead) (?:in|on|during) (?:the )?verses?)|"
            r"(?:melody|lead) (?:only )?(?:on|in|during) (?:the )?(?:chorus|hook)(?: only)?)\b", text):
        return False
    if explicit(text):
        return True
    return (plan["style"] == "rnb" and bool(re.search(r"\binstrumentals?\b", text))
            and not re.search(r"\b(?:beats?|rap|hip[ -]?hop|trap|freestyle|type|backing)\b", text)
            and plan.get("density") not in ("open", "original"))


def _gesture(plan):
    source = plan["melody"]
    t, _, pitch, strength = source[0]
    for u, _, key, _ in source[1:]:
        if key != pitch and u-t >= 1.5:
            # Keep the recognizable separation even if the hook started with
            # a held note. Do not repeat the whole hook under a new harmony.
            gap = round(u-t)
            while gap > 6:
                gap -= 4
            return pitch, max(-5, min(5, key-pitch)), gap, strength
    return pitch, -3, 4, strength


def _cell(plan, bar, gap):
    """Call, continuation, breath and the original fourth-bar answer."""
    slow = plan["style"] == "rnb"
    sparse = plan.get("take") == "Space" or plan.get("density") == "open"
    seed = plan["design"]["motif"]
    slot = bar.i % 4
    if slot == 3:
        return ()
    if sparse:
        if slot != 1:
            return ()
        start = (2, 5, 6, 3)[(seed+bar.phrase+bar.visit) % 4]
        return start, start+gap
    if slot == 0:
        # Return to the same downbeat or pickup in the next four. Move
        # the pickup on the second visit but keep its internal rhythm.
        starts = (2, 0, 3, 5, 4, 6) if slow else (3, 6, 2, 4, 0, 5)
        start = starts[(seed+3*bar.visit) % len(starts)]
        return start, start+gap
    pick = seed//7 + bar.phrase + 2*bar.visit
    if slot == 1:
        if not slow and pick % 3 == 2:
            return ()
        return ((0, 6), (3, 6, 9), (2, 5, 10), (0, 3, 7),
                (5, 9), (2, 8), (3, 7, 10), (2, 4, 8))[pick % 8]
    if slow and (bar.visit or pick % 3 == 0):
        return ((6,), (3, 8), (6, 9), (2,))[(pick//3 + bar.phrase) % 4]
    if not slow and pick % 3 == 2:
        return (4, 4+gap)
    return ()


def safe_tones(chord, keys, low, high):
    """Use chord members that can ring above the band through a bass reroll."""
    return [n for n in range(low, high+1) if n % 12 in chord and (n-1) % 12 not in chord
            and not any(abs(n-k) in (1, 13) for k in keys)]


def _voice(steps, tones, start, interval, previous, following, keys):
    """Preserve the interval's direction while connecting two different grips."""
    paths = {previous: (0., ())}
    for j in range(len(steps)):
        target = start + (0, interval, 0)[j]
        def cost(before, pitch):
            distance = .65*abs(pitch-target) + .9*(pitch in keys)
            if before is not None:
                delta = pitch-before
                distance += 2.5*max(0, abs(delta)-5) + .38*abs(delta) + 5*(delta == 0)
                if not j:
                    distance += 16*max(0, abs(delta)-7)
                if not j and delta == 0:
                    distance += 9
                if j:
                    aim = interval if j == 1 else -interval
                    distance += .55*abs(aim-delta) + 2*(delta*aim < 0)
            if j == len(steps)-1 and following is not None:
                jump = abs(pitch-following)
                distance += 2.2*max(0, jump-5) + 16*max(0, jump-7) + 12*(jump == 0)
            return distance
        # Each internal step always has the option to keep holding the
        # current key. Allow a register break only at an outside breath.
        paths = {m: min((price+cost(k, m), (*path, m)) for k, (price, path) in paths.items()
                        if not j or abs(k-m) <= 7)
                 for m in tones}
    return min(paths.values())[1]


def _breath(left, right, swing):
    """Allow time to cross registers or reattack a unison at a bar line."""
    if not left or not right:
        return 0.
    t, d, m, _ = left[-1]
    u, _, n, _ = right[0]
    rest = 3.6 if abs(m-n) > 7 else 1.4 if m == n else 0.
    if not rest:
        return 0.
    gap = 16 + min(u-t, drums.apply_swing(u, swing)-drums.apply_swing(t, swing)) - d
    return max(0., rest-gap)


def _join(line, i, swing, *, following=True):
    """When a grip has one safe pitch, take a breath inside the new bar."""
    notes = line[i]
    if i:
        while wait := _breath(line[i-1], notes, swing):
            t, d, m, v = notes[0]
            # Move by an even subdivision so the pair retains its swing.
            shift = 2 if wait <= 2 else 4
            if d-shift >= 1.5:
                notes[0] = t+shift, d-shift, m, v
                break
            notes.pop(0)
    if following and i+1 < len(line):
        while wait := _breath(notes, line[i+1], swing):
            t, d, m, v = notes[-1]
            if d-wait >= 1.5:
                notes[-1] = t, round(d-wait, 4), m, v
                break
            notes.pop()


def _turn(plan, line, scale, swing):
    """Slide through one short diatonic note into a sustained third."""
    if len(line) < 2 or plan["sounds"]["melody"] in (
            "live:strings", "live:cello", "live:glass", "live:pedalsteel", "synth:drift", "synth:halo"):
        return
    a, d, m, v = line[-2]
    b, _, key, _ = line[-1]
    if abs(key-m) not in (3, 4) or b-a < 3:
        return
    between = [n for n in range(min(m, key)+1, max(m, key)) if n % 12 in scale]
    if len(between) != 1:
        return
    # A short approach should still speak after swing at double time.
    gap = drums.apply_swing(b, swing)-drums.apply_swing(b-1, swing)
    length = min(gap-.1, .135*plan["bpm"]/15.)
    if length*15/plan["bpm"] < .075:
        return
    line[-2] = a, min(d, b-1-a-.18), m, v
    line.insert(-1, (b-1, length, between[0], v-10))


def arrange(plan, score, chart):
    """Add the verse line only to vacant bars. Leave fills, solos and hooks intact."""
    from . import songcraft, registers
    if not songcraft.active(plan, "verse_theme"):
        return
    lead = score["melody"]
    occupied = set()
    for part in ("melody", "counter"):
        occupied.update(getattr(score[part], "solos", ()))
        for t, d, *_ in score[part]:
            occupied.update(range(int(t//16), int((t+d-.0001)//16)+1))
    line = [[] for _ in chart]
    keys = [set() for _ in chart]
    for t, d, m, v in lead:
        line[int(t//16)].append((t % 16, d, m, v))
    for t, _, m, _ in score["chords"]:
        keys[int(t//16)].add(m)
    first, interval, gap, accent = _gesture(plan)
    sw = drums.swing_for(plan)
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    low, high = registers.bounds(plan["sounds"]["melody"], (56, 79))
    seed = plan["design"]["motif"]
    for i, (bar, chord, parts) in enumerate(chart):
        if (bar.role != "Verse" or bar.cut < 8 or i in occupied
                or not {"melody", "melody_soft"} & parts or not chord):
            continue
        steps = [s for s in _cell(plan, bar, gap) if s <= bar.cut-1.6]
        if not steps:
            continue
        # A change of bassist must not rewrite the tune. Avoid a held minor
        # ninth above any chord member that could be played by the bass.
        tones = safe_tones(chord, keys[i], low, high)
        if not tones:
            continue
        previous = line[i-1][-1][2] if i and line[i-1] else None
        following = line[i+1][0][2] if i+1 < len(line) and line[i+1] else None
        slot = bar.i % 4
        aim = interval if slot == 0 else -interval
        center = max(low+3, min(high-3, first-3 + 2*bool(bar.visit)))
        if slot and bar.phrase % 2:
            center += 2 if aim < 0 else -2
        pitches = _voice(steps, tones, center, aim, previous, following, keys[i])
        stop = min(bar.cut, 14.2 if slot < 2 else 12.8)
        strength = max(64, min(87, round(accent*.85))) + 3*bool(bar.visit)
        for j, (at, pitch) in enumerate(zip(steps, pitches)):
            end = steps[j+1] if j+1 < len(steps) else stop
            gate = min(7.4, (end-at)*(.88 if slot != 2 else .74))
            velocity = strength + (2, -5, -2)[j] - 4*slot
            if j and pitch == pitches[j-1]:
                # A restricted voicing can leave a single safe landing.
                # Lean into it instead of picking the same note again.
                onset, _, _, velocity = line[i][-1]
                line[i][-1] = onset, min(9., at+gate-onset), pitch, velocity
                continue
            line[i].append((at, gate, pitch, velocity))
        _join(line, i, sw)
        if slot == 1 and (bar.phrase+bar.visit+seed) % 2 and plan.get("take") != "Space":
            _turn(plan, line[i], scale, sw)
        line[i] = songcraft._release(line[i], stop, sw, plan["bpm"])
    lead[:] = [(16*i+t, d, m, v) for i, notes in enumerate(line) for t, d, m, v in notes]
