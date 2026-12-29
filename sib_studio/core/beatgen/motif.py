"""Introduce a song's hook and recall its rhythm on the way back to the tonic."""
from __future__ import annotations

from . import beat_switch, drums, singing, songcraft


def _cell(score, first, sung, size=2, *, min_gate=1.25, min_distance=1.8):
    """Find the first pitched gesture. Skip grace notes and harmony doubles."""
    player = score["counter" if sung else "melody"]
    roles = getattr(player, "roles", {})
    start = 16*first
    call = None
    for t, d, m, v in player:
        if t < start or d < min_gate or roles.get((t, m), "lead") != "lead":
            continue
        if t >= start+16*min(size, 2):
            break
        if call is None:
            call = (t-start, m, v)
        elif t-start-call[0] >= min_distance and m != call[1]:
            # A long held note can be quoted with a shorter breath. Keep
            # the player on the original subdivision, including late entries.
            gap = round(t-start-call[0])
            while gap > 7:
                gap -= 4
            return call[0] % 16, call[1], m, gap, call[2], v


def _fit(notes, chord, low, high, target, backing):
    """Keep the interval on a new chord, then favor a short step into the downbeat."""
    a, b = notes
    tones = [m for m in range(low, high+1) if m % 12 in chord]
    if len(tones) < 2:
        return ()

    def cost(pair):
        m, n = pair
        span = n-m
        voice = abs(m-a)+abs(n-b)+1.35*abs(span-(b-a))
        voice += 4*max(0, abs(span)-5)
        if target is not None:
            leap = abs(n-target)
            voice += 1.5*abs(leap-2) + 5*max(0, leap-5)
        # An adjacent ninth can be part of the keys. The exposed pickup
        # shouldn't double the dissonant side of that chord.
        conflicts = sum(abs(p-k) in (1, 13) for p in pair for k in backing)
        return (max(0, abs(span)-7), conflicts, voice)

    return min(((m, n) for m in tones for n in tones if m != n), key=cost)


def _roll(source, chord, seed, pickup, target, backing):
    """Quote the actual thumb and finger order on a new three-note grip."""
    row = source[:5]
    if (len(row) < 5 or any(t != 2*j for j, (t, *_) in enumerate(row))
            or len(chord) < 3):
        return
    strings = sorted({m for _, _, m, _ in row})
    if len(strings) != 3:
        return
    # A recording assigned to an unrelated line is still that original
    # performance. Only an alternating three-finger roll can be moved here.
    order = [strings.index(m) for _, _, m, _ in row]
    if order[0] != 1 or any(a == b for a, b in zip(order, order[1:])):
        return
    count = 3 + seed % 3
    notes = [m for m in range(48, 76) if m % 12 in chord]
    grips = [notes[j:j+3] for j in range(len(notes)-2) if 55 <= notes[j+1] <= 66]
    if not grips:
        return

    def distance(grip):
        reach = sum(abs(a-b) for a, b in zip(grip, strings))
        # The thumb and high string can span a sixth. Prefer a compact
        # inversion when those two strings alternate in a short pickup.
        reach += 4*max(0, grip[2]-grip[0]-8)
        if target is not None:
            step = abs(grip[order[count-1]]-target)
            reach += 2*abs(step-2) + 5*max(0, step-6)
        return reach + 9*sum(abs(p-k) in (1, 13) for p in grip for k in backing)

    grip = min(grips, key=distance)
    # Let the final string ring into the rest. Keep the inside plucks
    # softer than the thumb, with the original eighth-note spacing.
    end = (12, 14)[seed//5 % 2] if pickup else 2*count+(0, 2, 4)[seed//3 % 3]
    start = end-2*count
    return [(start+2*j, 1.82 if j+1 < count else min(3.4, 15.8-start-2*j),
             grip[order[j]], round(v*(.84 if pickup else .78)))
            for j, (_, _, _, v) in enumerate(row[:count])]


def _clear(line, other, swing):
    """Let the singer finish. Keep the head of an answer that precedes a vowel."""
    if not other:
        return line
    spans = [(drums.apply_swing(t, swing), drums.apply_swing(t+d, swing)) for t,d,*_ in other]
    out = []
    for t, d, m, v in line:
        onset = drums.apply_swing(t, swing)
        for start, end in spans:
            if end+.38 > onset:
                d = min(d, start-onset-.38)
        if d >= .9:
            out.append((t, round(d, 4), m, v))
    return out


def verse(plan, bar, chord, line):
    """Move a short quote into a different pocket when a verse comes back.

    Keep the MC's empty bars and the exposed hook quotation in a breakdown.
    The rhythm lives with the tune, so changing the drum player can't move it.
    """
    if (len(line) < 2 or len(chord) < 2 or bar.cut < 6
            or bar.i >= 8 and bar.i % 8 == 6 and not beat_switch.supported(plan)):
        return line
    seed = plan["design"]["motif"]
    profile = "night" if plan["style"] == "rnb" else songcraft.profile(plan)
    if beat_switch.supported(plan):
        profile = "push" if beat_switch.double_time(plan, bar) else "late"
    # A late entry lands behind the clap. In double time, answer with a
    # close pair between the backbeats. Keep slow keys out of beat one.
    cells = {
        "late": ((6, 10), (8, 11), (7, 10), (9, 12), (5, 10), (6, 11), (8, 12), (7, 12)),
        "float": ((2, 6), (5, 9), (6, 10), (2, 7), (6, 9), (4, 10), (7, 11), (3, 6)),
        "night": ((6, 10), (7, 10), (5, 8), (2, 6), (9, 12), (6, 9), (4, 7), (5, 10)),
        "swing": ((3, 6), (7, 11), (6, 9), (5, 7), (2, 5), (7, 10), (5, 9), (9, 11)),
        "push": ((3, 6), (6, 9), (2, 5), (5, 7), (9, 11), (3, 5), (6, 10), (5, 10)),
    }[profile]
    # The first pair is the cue. Answer on the other side of the beat,
    # then bring its rhythm back once before turning toward the chorus.
    turn = (bar.i//2 + bar.phrase) % 3
    pick = seed + (0, 1+seed//11, 3+seed//29)[turn] + 3*bar.visit + bar.i//8
    first, second = cells[pick % len(cells)]
    if not line[0][0] and profile not in ("night", "late") and not turn:
        first, second = 0, second-first
    if second > bar.cut-1.6:
        return line
    steps = [first, second]
    if len(line) >= 3 and second+2 <= bar.cut-1.6 and plan.get("take") != "Space":
        steps.append(second+2)
    pitches = [n[2] for n in line[:len(steps)]]
    if pitches[0] == pitches[1]:
        # Repeated chord tones can come from rounding both ends of a
        # passing figure to the same key. Resolve to the written last note.
        if pick % 5 == 0 and len(steps) == 2:
            steps = steps[:1]
        else:
            aim = pitches[1] + (3 if pick % 2 else -3)
            pitches[0] = songcraft._near(aim, chord, pitches[1])
    if (bar.visit or bar.phrase % 2) and beat_switch.supported(plan) and len(steps) == 2:
        pitches.reverse()
    out = []
    for j, t in enumerate(steps):
        _, held, _, velocity = line[j]
        if j+1 < len(steps):
            held = (steps[j+1]-t) * (.67 if profile == "push" else .86)
        elif len(steps) == 1:
            held = min(6., second-first+1.)
        else:
            held = max(1.7 if profile == "push" else 2.35, min(4.6, held))
        velocity += 3 if j+1 == len(steps) else -3
        out.append((t, round(held, 4), pitches[j], min(127, max(1, velocity))))
    return songcraft._release(out, bar.cut, drums.swing_for(plan), plan["bpm"])


def arrange(plan, score, chart):
    """Only write into the intro and outro of a new generated performance.

    Read the finished lead line before making room for overdubs. A singer
    takes the tune on Counter; in an instrumental the cue belongs to Melody.
    """
    if ((plan.get("design") or {}).get("theme_reprise") != 1 or not songcraft.active(plan)
            or not plan.get("melody")
            or {"melody", "counter", "chords"}.intersection(plan.get("edited_parts", ()))):
        return
    hooks = [i for i, (bar, chord, parts) in enumerate(chart) if bar.role == "Hook" and not bar.i]
    if not hooks or not any(bar.role in ("Intro", "Outro") for bar, *_ in chart):
        return
    mode = plan["vocal_hook"]["mode"] if singing.modern(plan) else None
    sung = mode in singing.MELODIC
    cell = None
    for first in hooks:
        cell = _cell(score, first, sung, chart[first][0].size)
        if cell:
            break
    line = score["melody"]
    solos = set(getattr(line, "solos", ())) | set(getattr(score["counter"], "solos", ()))
    lanes = {}
    for key in ("melody", "counter", "chords"):
        lanes[key] = [[] for _ in chart]
        for t, d, m, v in score[key]:
            lanes[key][int(t//16)].append((t % 16, d, m, v))
    melody = lanes["melody"]
    swing = drums.swing_for(plan)
    seed = plan["design"]["motif"]
    country = plan["style"] == "country"
    banjo = plan["sounds"]["melody"] == "live:banjo"
    steel = plan["sounds"]["melody"] == "live:pedalsteel"
    low = 60 if plan["sounds"]["melody"] == "live:harmonica" else 56
    staged = ((plan.get("rap") or {}).get("intro") == "staged"
              and plan.get("length") == "auto_song" and not plan.get("custom_sections"))
    for i, (bar, chord, parts) in enumerate(chart):
        if (bar.role not in ("Intro", "Outro") or "melody" not in parts
                or i in solos or not chord):
            continue
        voice = lanes["counter"][i]
        if voice:
            if sung or mode == "answer":
                melody[i] = _clear(melody[i], voice, swing)
            continue
        if not cell:
            continue
        t, first, second, gap, v, w = cell
        if steel:
            gap = max(gap, 4)
        intro = bar.role == "Intro"
        # Leave the first two bars of a staged opening to the chord player.
        # A short opening should hint at the phrase, not play the hook twice.
        if intro and staged and bar.size >= 8:
            if bar.i < 2 and lanes["chords"][i]:
                melody[i] = []
            cue = 2
        else:
            cue = 0 if bar.size <= 2 or melody[i-bar.i] else seed % 2
        pickup = (bar.last and bar.size > 1) if intro else bar.i == bar.size-2
        if intro and bar.i == cue:
            start = min(round(t), 12-gap)
            if bar.size > 2:
                start = min(12-gap, start + (0, 2, 4)[(seed//3) % 3])
            end = min(14., start+gap+(5.4 if country or steel else 3.8))
            gain = .84 if bar.size <= 2 else .77
            target = None
        elif pickup:
            # Move the same two attacks to the back of the bar. Release
            # before the verse, or hold through the dominant into the close.
            landing = (10, 12, 12, 14)[(seed//(7 if intro else 13)) % 4]
            if steel:
                landing = min(12, landing)
            start, end = landing-gap, 15.2 if intro else 15.8
            gain = .73 if not intro else .82
            following = melody[i+1] if i+1 < len(melody) else ()
            target = following[0][2] if following and following[0][0] < 8 else first
        else:
            continue
        backing = {m for u,d,m,_ in lanes["chords"][i] if u+d > start and u < end}
        if banjo:
            roll = _roll(melody[hooks[0]], chord, seed//(13 if not intro else 7 if pickup else 1),
                         pickup, target, {m for _, _, m, _ in lanes["chords"][i]})
            if roll:
                melody[i] = roll
            continue
        pitches = _fit((first, second), chord, low, 79 if country else 81, target, backing)
        if not pitches:
            continue
        a, b = pitches
        hold = gap-.18 if country or steel else min(gap-.24, 4.4)
        notes = [(start, hold, a, round(v*gain)), (start+gap, end-start-gap, b, round(w*gain))]
        melody[i] = songcraft._release(notes, end, swing, plan["bpm"])
    line[:] = [(i*16+t,d,m,v) for i,group in enumerate(melody) for t,d,m,v in group]
