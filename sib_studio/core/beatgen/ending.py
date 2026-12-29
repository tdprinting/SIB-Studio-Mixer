"""Resolve the last instrumental phrase over the chord the band is playing."""
from __future__ import annotations

from itertools import product

from . import drums, motif, registers, singing, songcraft, voices


def can_play(plan):
    if (plan.get("custom_sections") or plan["length"] in ("loop", "loop8")
            or not plan.get("melody") or not plan.get("chords")
            or {"melody", "counter", "chords"}.intersection(plan.get("edited_parts", ()))):
        return False
    from .engine import sections
    form = sections(plan)
    if not form or form[-1][0] != "Outro" or not {"melody", "chords"} <= form[-1][3]:
        return False
    # A duet owns the last vowel and its pickup.
    return not ("counter" in form[-1][3] and voices.active(plan) and plan["vocal_hook"]["mode"] == "duet")


def _rhythm(plan, cell):
    """Hold, answer the downbeat or resolve a short turn on the hook's pulse."""
    sound = plan["sounds"]["melody"]
    country = plan["style"] == "country"
    # Restoring a guide for an overdub should only affect the choruses.
    sparse = (plan.get("take") == "Space" or plan.get("density") == "open"
              or voices.backing(plan.get("idea")))
    seed = plan["design"]["motif"]
    cue = round(cell[0]) % 4 if cell else 0
    gap = max(2, cell[3]) if cell else 4
    turn = (seed//31 + seed//137) % 8
    if sound == "live:banjo":
        # A last forward roll still alternates fingers on straight eighths.
        if turn < 2 or sparse:
            return (0,) if turn % 2 else (0, 2)
        return ((0, 2, 4), (2, 4, 6), (0, 2), (0, 4), (0, 2, 6), (2, 4))[turn-2]
    if sound == "live:pedalsteel":
        gap = max(4, gap)
    if turn == 0 or sparse and turn < 3:
        return (0,)
    if turn == 1 or sparse and turn < 6:
        # Give the chord player beat one. A late answer can sit behind it.
        return (cue or (2 if seed % 2 or country else 4),)
    if not sparse and turn >= (5 if country else 6) and sound != "live:pedalsteel":
        # Approach the sustained note twice. Keep the last attack within
        # the first half of the bar, where it can carry through the fade.
        space = min(gap, 5)
        beat = 2 if country else 3
        return (0, space, space+beat) if turn % 2 else (0, beat, beat+space)
    start = min(cue or 2, 8-gap) if turn in (3, 5) else 0
    return start, start+gap


def _pitches(steps, tones, root, target, interval, prior, backing):
    """Connect the pickup to a chord member, keeping the last note stable."""
    # Prefer the written root, including on a chart whose final chord isn't
    # the tonic. A seventh in the keys can make a different octave clearer.
    goals = [n for n in tones if n % 12 == root] or tones
    best = None
    for line in product(*([tones]*(len(steps)-1)), goals):
        moves = [b-a for a,b in zip(line, line[1:])]
        if any(not d or abs(d) > 7 for d in moves):
            continue
        first, last = line[0], line[-1]
        price = abs(last-target)
        if moves:
            price += abs(moves[-1]-interval) + .5*sum(map(abs, moves))
            if len(moves) == 2:
                price += 2*(first == last) + (moves[0]*moves[1] < 0)
        jump = abs(first-prior) if prior is not None else 0
        if prior is not None:
            price += 1.4*jump + (5 if not jump else 0)
        clashes = sum(abs(n-m) in (1, 13) for n in line for m in backing)
        cost = (max(0, jump-7), clashes, price, line)
        if best is None or cost < best:
            best = cost
    return best[-1] if best else None


def arrange(plan, score, chart):
    """Replace only a written final downbeat. Never fill a rest or a sung ending."""
    if not chart:
        return
    bar, chord, _ = chart[-1]
    if (bar.role != "Outro" or not bar.last or bar.cut < 16
            or not songcraft.active(plan, "outro_theme")):
        return
    index = len(chart)-1
    start = 16*index
    lead = score["melody"]
    if (not lead or lead[-1][0] != start or lead[-1][1] < 4 or not chord
            or any(index in getattr(score[k], "solos", ()) for k in ("counter", "melody"))
            or any(t+d > start for t,d,*_ in score["counter"])):
        return
    backing = {m for t,_,m,_ in score["chords"] if t >= start}
    if not backing:
        return
    sung = singing.modern(plan) and plan["vocal_hook"]["mode"] in singing.MELODIC
    cell = None
    for i, (source, _, _) in enumerate(chart):
        if source.role == "Hook" and not source.i:
            cell = motif._cell(score, i, sung, source.size)
            if cell:
                break
    steps = _rhythm(plan, cell)
    sound = plan["sounds"]["melody"]
    low, high = registers.bounds(sound, (55, 81))
    tones = [m for m in range(low, high+1) if m % 12 in chord]
    sw = drums.swing_for(plan)
    _, _, target, level = lead[-1]
    prior = None
    if len(lead) > 1:
        t, d, key, _ = lead[-2]
        if (start-drums.apply_swing(t, sw)-d)*15/plan["bpm"] < .55:
            prior = key
    interval = max(-5, min(5, cell[2]-cell[1])) if cell else -3
    notes = _pitches(steps, tones, bar.root_pc, target, interval, prior, backing)
    if not notes:
        return
    seed = plan["design"]["motif"]
    # Leave enough of the sound for a slow bow or slide. Shorten a picked
    # approach so its release doesn't mask the next string.
    end = (10.5, 11.5, 12.5, 13.75)[seed//97 % 4]
    end = max(end, steps[-1]+4.5)
    held = sound in ("live:solo", "live:pedalsteel", "live:harmonica", "live:flute", "synth:silk", "synth:vapor")
    line = []
    for j, (step, pitch) in enumerate(zip(steps, notes)):
        last = j == len(steps)-1
        length = end-step if last else (steps[j+1]-step)*(.94 if held else .80)
        velocity = level if last else round(level*(.87 if j else .93))
        line.append((step, round(length, 4), pitch, max(1, velocity)))
    lead[-1:] = [(start+t, d, m, v) for t,d,m,v in songcraft._release(line, end, sw, plan["bpm"])]
