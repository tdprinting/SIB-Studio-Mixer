"""Country mandolin strokes, written into the score before MIDI and audio part ways."""
from __future__ import annotations

from itertools import groupby, product

from . import country, drums, performance, registers, songcraft, studio_players


_SOUND = "live:mando"
_LOW, _HIGH = registers.bounds(_SOUND)
_TAIL = studio_players.INSTRUMENTS["mando"][2]
_COURSES = (55, 62, 69, 76)  # G D A E, each doubled in unison


def active(plan, part):
    """An explicit chord rhythm, an import or a roll edit owns its notes."""
    return (plan["sounds"].get(part) == _SOUND and country.enabled(plan)
            and part in ("chords", "melody", "counter") and part not in plan.get("edited_parts", ())
            and (part != "chords" or plan["playing"].get("comp"))
            and plan.get("density") != "original" and not plan.get("reference")
            and not plan.get("sketch") and not plan.get("instrument_clip"))


def _picks(note, chord, turn, room, rate, clock):
    """Choose a measured subdivision that the pick can play even after swing."""
    t, d, m, v = note
    keys, touches = (m, m), (1., .78)
    if turn in (1, 4) and room >= .48*rate:
        keys, touches = (m, m, m, m), (1., .68, .87, .75)
    elif turn == 3 and room >= .39*rate:
        # A quiet lower grace back into the held note. Keep the first
        # attack in place and never anticipate the note through a rest.
        grace = next((k for k in range(m-1, max(_LOW-1, m-4), -1) if k % 12 in chord), None)
        if grace is not None:
            keys, touches = (m, grace, m), (1., .55, .85)
    target = (.135 if len(keys) == 2 else .095)*rate
    for step in sorted((.25, 1/3, .5, 2/3, 1., 4/3, 1.5, 2.), key=lambda s: abs(s-target)):
        starts = [t+j*step for j in range(len(keys))]
        times = [clock(u) for u in starts]
        gaps = [b-a for a, b in zip(times, times[1:])]
        if min(gaps) < .073*rate or max(gaps) > 1.32*target:
            continue
        last = min(t+d-starts[-1], room+times[0]-times[-1])
        if last < .095*rate:
            continue
        # Lift before the next strike even with humanization disabled.
        gates = [min(step, gap)-.016*rate for gap in gaps] + [last]
        return [(u, length, k, max(1, round(v*level)))
                for u, length, k, level in zip(starts, gates, keys, touches)]
    if len(keys) > 2:
        # A heavy shuffle can squeeze the middle of a roll. A single
        # upstroke still fits without changing the player's swing.
        return _picks(note, chord, 0, room, rate, clock)


def _line(plan, part, score, chart, rate, clock, sparse):
    track = score[part]
    other = score["counter" if part == "melody" else "melody"]
    protected = set(getattr(track, "solos", ())) | set(getattr(other, "solos", ()))
    if part == "melody" and songcraft.active(plan, "trade_leads"):
        _, guest = performance._divide(plan, track)
        protected.update(int(t//16) for t, *_ in guest)
    # Let a sung vowel (including one tied across a bar) or an instrumental
    # answer finish. Only embellish notes the mandolin already has to itself.
    busy = [(clock(t), max(clock(t)+d, clock(t+d))) for t, d, *_ in other]
    spacing = 4 if sparse else 3 if part == "counter" else 2
    minimum = 5 if sparse else 1.8 if part == "counter" else 2.8
    out = []
    last = -spacing
    for i, rows in groupby(track, key=lambda n: int(n[0]//16)):
        line = list(rows)
        bar, chord, _ = chart[i]
        if i in protected:
            out.extend(line)
            continue
        if any(not _LOW <= m <= _HIGH for _, _, m, _ in line):
            registers._place(line, 0, len(line), _LOW, _HIGH)
        if i-last >= spacing and not (bar.role == "Outro" and bar.last):
            stop = 16*i+bar.cut
            # A late answer may ring into the next measure like the
            # original pick. Leave the entire tail at an arranged stop.
            tail = _TAIL if bar.cut < 16 or bar.last else .075
            for j in sorted(range(len(line)), key=lambda j: -line[j][1]):
                note = t, d, m, v = line[j]
                if m % 12 not in chord or d < minimum or v < 42:
                    continue
                at = clock(t)
                following = clock(line[j+1][0]) if j+1 < len(line) else stop
                room = min(d, following-at-.03*rate, stop-at-tail*rate)
                if room < .23*rate or any(a < at+room and b > at for a, b in busy):
                    continue
                if any(k == m and abs(clock(u)-at) < .45*rate for u, _, k, _ in line if u != t):
                    continue
                turn = 0 if sparse else (plan["seed"]+i+bar.visit) % 7
                picks = _picks(note, chord, turn, room, rate, clock)
                if picks:
                    line[j:j+1] = picks
                    last = i
                    break
        out.extend(line)
    track[:] = out


def _grip(chord, bar, previous):
    """Closed strings on adjacent courses: lifting the left hand stops the chop."""
    choices = []
    for size in (3, 2, 1):
        for i in range(5-size):
            strings = _COURSES[i:i+size]
            frets = [[f for f in range(1, 11) if (s+f) % 12 in chord] for s in strings]
            for shape in product(*frets):
                span = max(shape)-min(shape)
                if span > 4:
                    continue
                notes = tuple(s+f for s, f in zip(strings, shape))
                pcs = {m % 12 for m in notes}
                if len(pcs) != size:
                    continue
                cost = (12*len(set(bar.guides)-pcs) + 4*(bar.root_pc not in pcs)
                        + abs(notes[-1]-previous) + abs(notes[-1]-75) + span)
                choices.append((cost, notes))
        if choices:
            return min(choices)[1]


def _backing(plan, track, chart, rate, clock, sparse):
    out = []
    top = 75
    for i, rows in groupby(track, key=lambda n: int(n[0]//16)):
        notes = list(rows)
        bar, chord, parts = chart[i]
        if not chord or not bar.has_chords or not bar.cut:
            continue
        grip = _grip(chord, bar, top)
        top = grip[-1]
        end = bar.role == "Outro" and bar.last
        exposed = not parts.intersection(("bass", "drums"))
        turn = (bar.i+bar.visit+plan["seed"]) % 4
        # Bass takes one and three. Brush two and four only where the
        # original comp is sounding; never restore a skipped backbeat.
        slots = [4, 12]
        if not sparse and turn == 2 and bar.role in songcraft.CHORUS:
            slots.insert(1, 6)
        starts = [16*i+s for s in slots if clock(16*i+s)+(_TAIL+.035)*rate <= 16*i+bar.cut
                  and any(t <= 16*i+s < t+d for t, d, *_ in notes)]
        if end or not starts:
            starts = [notes[0][0]]
        elif exposed and notes[0][0] < starts[0]-2:
            starts.insert(0, notes[0][0])
        for t in starts:
            sounding = [(d+clock(u)-clock(t), v) for u, d, _, v in notes if u <= t < u+d]
            room = 16*i+bar.cut-clock(t)-_TAIL*rate
            pick = t % 16 not in (4, 12) and not end
            gate = min(room, max(d for d, _ in sounding), rate*(.26 if end else .105 if pick else .062))
            if gate < .035*rate:
                continue
            keys = (top,) if pick else grip
            velocity = max(v for _, v in sounding) * (.79 if pick else .93 if t % 16 == 12 else 1.)
            for j, key in enumerate(keys):
                delay = j*.005*rate if plan.get("humanize", .2) else 0.
                out.append((t+delay, gate-delay, key, max(1, round(velocity)-3*j)))
    track[:] = out


def arrange(plan, score, chart):
    """Run once on the finished chart, before release checks and user octave shifts."""
    for part in ("melody", "counter", "chords"):
        if not active(plan, part) or not score[part]:
            continue
        rate = plan["bpm"]/15  # sixteenths per second
        swing = drums.swing_for(plan)
        sparse = plan.get("density") == "open" or plan.get("take") == "Space"

        def clock(t):
            return drums.apply_swing(t, swing)

        if part == "chords":
            _backing(plan, score[part], chart, rate, clock, sparse)
        else:
            _line(plan, part, score, chart, rate, clock, sparse)
