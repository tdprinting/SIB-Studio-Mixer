"""Let the response player carry a variation of the hook through a band break."""
from __future__ import annotations

from . import drums, guitar, registers, verse_theme, voices


def featured(role, size, parts):
    return (role == "Bridge" and size >= 4 and {"counter", "chords"} <= set(parts)
            and not {"melody", "melody_soft"}.intersection(parts))


def can_play(plan):
    if (voices.used(plan) or not plan.get("melody") or not plan.get("counter")
            or {"chords", "melody", "counter"}.intersection(plan.get("edited_parts", ()))
            or guitar.soloist(plan)):
        return False
    from .engine import sections
    form = sections(plan)
    return (any(role == "Hook" and "melody" in parts for role, _, _, parts in form)
            and any(featured(role, n, parts) for role, n, _, parts in form))


def _rhythm(bar, cue, gap, seed, legato, sparse, country):
    """State the hook's pickup twice, letting the second answer lead out."""
    slot = bar.i % 4
    turn = seed + seed//7 + 3*bar.phrase + bar.visit
    if bar.last or slot == 3:
        # A two-beat stop needs its cadence before the third beat.
        if bar.cut <= 10:
            return (0, 3) if not sparse else (0,)
        if sparse or legato and turn % 3 == 1:
            return ((0,), (2,), (4,))[turn % 3]
        return ((0, 6), (3, 7), (2, 8), (0, 4, 7), (4, 9), (0, 5))[turn % 6]
    if slot == 1:
        if sparse:
            return ((4,), (7,), (2,), (6,))[turn % 4]
        if country and not legato:
            return ((2, 6, 9), (4, 7, 10), (0, 4, 6), (2, 4, 8))[turn % 4]
        return ((2, 7), (5, 9), (3, 8, 11), (6, 10), (0, 6, 9), (4, 10))[turn % 6]
    # Bring back the original separation on beat one or after the downbeat.
    # Move the pickup to a different beat on a longer break.
    at = round(cue) % 8
    if bar.phrase:
        at = (at+(2, 4, 6)[(bar.phrase-1) % 3]) % 8
    at = min(at, 11-gap)
    call = (at, at+gap)
    if not sparse and slot == 2 and at+gap <= 9 and (not legato or turn % 2):
        return (*call, min(12, at+gap+(3 if country else 4)))
    return call


def arrange(plan, score, chart):
    """Develop the performed motif, preserving solo bars and the rhythm section."""
    from . import motif, songcraft
    if not songcraft.active(plan, "bridge_theme"):
        return
    hooks = [(i, bar.size) for i, (bar, _, parts) in enumerate(chart)
             if bar.role == "Hook" and not bar.i and "melody" in parts]
    # A mallet or pluck can state the whole answer in staccato notes.
    # Prefer sustained material, then accept a clear, short second attack.
    cell = next((c for gate in (1.25, .9) for i, size in hooks
                 if (c := motif._cell(score, i, False, size, min_gate=gate))), None)
    if not cell:
        return
    cue, first, second, gap, v, w = cell
    interval = max(-5, min(5, second-first))
    voice = plan["sounds"]["counter"]
    low, high = registers.bounds(voice, (55, 79))
    center = min(range(low+2, high-1), key=lambda m: (m % 12 != first % 12, abs(m-(low+high)/2)))
    legato = voice in ("live:strings", "live:cello", "live:solo", "live:pedalsteel",
                       "synth:drift", "synth:halo", "synth:velvet")
    from . import song_lead
    sparse = song_lead.active(plan) or plan.get("density") == "open" or plan.get("take") == "Space"
    # A reroll with the original seed should still play the original answer.
    # Share the take's reply seed with the country and rap players.
    seed = plan["design"].get("reply_seed", plan["arrangement_seed"])
    country = plan["style"] == "country"
    swing = drums.swing_for(plan)
    keys = [set() for _ in chart]
    for t, _, m, _ in score["chords"]:
        keys[int(t//16)].add(m)
    reply = score["counter"]
    solos = set(getattr(reply, "solos", ())) | set(getattr(score["melody"], "solos", ()))
    line = [[] for _ in chart]
    for t, d, m, strength in reply:
        line[int(t//16)].append((t % 16, d, m, strength))
    for i, (bar, chord, parts) in enumerate(chart):
        if not featured(bar.role, bar.size, parts) or i in solos or bar.cut < 6:
            continue
        tones = verse_theme.safe_tones(chord, keys[i], low, high)
        if not tones:
            continue
        steps = _rhythm(bar, cue, gap, seed, legato, sparse, country)
        stop = min(bar.cut-.3, 13.7 if bar.last else 14.5 if bar.i%2 else 15.65)
        steps = [s for s in steps if stop-drums.apply_swing(s, swing) >= 1.45]
        if not steps:
            continue
        slot = bar.i % 4
        previous = line[i-1][-1][2] if i and line[i-1] else None
        # Turn the answer around; climb on the second statement, then aim
        # the last note at the register of the hook's opening.
        aim = interval if slot % 2 == 0 else -interval
        target = center + (0, interval, 3, 1)[slot] + (2 if bar.phrase % 2 else 0)
        following = center if bar.last and bar.next_hook else None
        pitches = verse_theme._voice(steps, tones, target, aim, previous, following, keys[i])
        strength = max(72, min(91, round((v+w)*.46))) + (0, -6, 4, -3)[slot]
        notes = []
        for j, (s, pitch) in enumerate(zip(steps, pitches)):
            end = steps[j+1] if j+1 < len(steps) else stop
            hold = .94 if legato else .78 if country else .85
            gate = min(10.5 if legato else 7.7, (end-s)*hold)
            if notes and notes[-1][2] == pitch:
                a, _, _, accent = notes[-1]
                notes[-1] = a, min(11., s+gate-a), pitch, accent
            else:
                notes.append((s, gate, pitch, strength+(0, -5, -2)[j]))
        line[i] = songcraft._release(notes, stop, swing, plan["bpm"])
        # Ignore the old answer in the next bar; its replacement will
        # connect from this phrase. Protect the join back to the band.
        verse_theme._join(line, i, swing, following=bar.last or i+1 in solos)
    reply[:] = [(i*16+t, d, m, v) for i, notes in enumerate(line) for t, d, m, v in notes]
