"""Turn a written part into a repeatable performance shared by the renderer and MIDI."""
from __future__ import annotations

from itertools import groupby
import math
import random

from .drums import apply_swing, swing_for
from . import singing

# Time behind the beat (ms), length, emphasis of unaccented beats.
FEELS = {"laid back": (12., 1.04, .91), "flowing": (3., 1.10, .96),
         "driving": (-5., .90, .86)}
_STREAM = {"chords": 91, "melody": 152, "counter": 209, "bass": 288}
_RINGING = ("live:harp", "live:dantranh", "live:kalimba", "live:vibes")
_KEYS = ("live:grand", "live:felt", "live:piano", "live:fmkeys", "live:clavi", "live:organ", "live:stage73")


def section(plan, part):
    """In a chord slot, each note needs its own player even on a wind patch."""
    from . import session, studio_depth
    sound = plan["sounds"].get(part, "")
    return (part == "chords" and sound.startswith("live:") and sound[5:] in session.SOLOISTS
            and part not in plan.get("edited_parts", ()) and studio_depth.active(plan))


def _single(plan, part, score):
    if part == "counter" and singing.modern(plan):
        return singing.perform(plan, score)
    notes, swing, expressive = _interpret(plan, part, score)
    from . import studio_depth
    if (notes and plan.get("humanize", .2) > 0
            and part in ("melody", "counter", "chords") and studio_depth.active(plan)
            and part not in plan.get("edited_parts", ())):
        notes = _releases(plan, part, score, notes, swing)
    return notes, swing, expressive


def _divide(plan, score):
    """Assign whole phrases to two players, never splitting a featured solo."""
    from . import engine, guitar
    guest_bars = set()
    cursor = visit = 0
    for name, bars, _, _ in engine.sections(plan):
        if name == "Hook":
            visit += 1
        for i in range(bars):
            if name in ("Hook", "Loop", "Loop A", "Loop B"):
                answer = (i//2 + (name == "Loop B")) % 2
            elif name == "Verse":
                answer = (i//4 + visit) % 2
            else:
                answer = name in ("Bridge", "Outro")
            if answer:
                guest_bars.add(cursor+i)
        cursor += bars
    solos = getattr(score, "solos", set())
    guest_bars.difference_update(solos)
    sounding = sorted({int(n[0]//16) for n in score})
    # A sparse hook may have just two replies in the same half of the
    # phrase. Keep the first one familiar and give the player the next.
    if len(sounding) > 1 and (not guest_bars.intersection(sounding) or guest_bars.issuperset(sounding)):
        guest_bars = set(sounding[1::2])-solos
    main, guest = guitar.Notes(), guitar.Notes()
    main.solos.update(solos)
    main.fingers.update(getattr(score, "fingers", {}))
    for row in score:
        (guest if int(row[0]//16) in guest_bars else main).append(row)
    return main, guest


def players(plan, part, score):
    """Return each player's plan, written notes, performance, swing and expression."""
    from . import songcraft, studio_depth
    if part != "melody" or not songcraft.active(plan, "trade_leads"):
        return [(plan, score, *_single(plan, part, score))]
    lead, guest = _divide(plan, score)
    if not guest:
        return [(plan, score, *_single(plan, part, score))]
    other = dict(plan, sounds=dict(plan["sounds"], melody=plan["vocal_hook"]["sound"]))
    # Each instrument gets its own attack, fingering, bends and phrasing.
    # Share one release clock so a handover can't swallow a pickup.
    tracks = []
    timeline = []
    for i, (player, written) in enumerate(((plan, lead), (other, guest))):
        notes, swing, expressive = _interpret(player, part, written)
        tracks.append((player, written, [], 0., expressive))
        timeline.extend((apply_swing(t, swing), i, row) for t, *row in notes)
    timeline.sort(key=lambda row: row[0])
    played = [(t, *row) for t, _, row in timeline]
    if plan.get("humanize", .2) > 0 and studio_depth.active(plan):
        played = _releases(plan, part, score, played, 0.)
    for (_, i, _), row in zip(timeline, played):
        tracks[i][2].append(row)
    return tracks


def perform(plan, part, score):
    """Return notes, remaining swing, and whether to use the expanded articulations."""
    tracks = players(plan, part, score)
    if len(tracks) == 1:
        return tracks[0][2:]
    notes = sorted((n for row in tracks for n in row[2]), key=lambda n: n[0])
    return notes, 0., any(row[4] for row in tracks)


def ringing_line(plan, part, score):
    """Account for a mallet, finger or sustain pedal when spacing other parts."""
    from . import guitar
    sound = plan["sounds"].get(part)
    sustained = ((sound in ("live:strings", "live:cello", "live:solo") or guitar.active(plan, part))
                 and plan["design"].get("harmony_performance") == 1)
    if (not score or (not sustained and sound not in _RINGING + _KEYS) or not plan.get("humanize", .2)
            or plan["design"].get("performance") != 2 or part in plan.get("edited_parts", ())):
        return score
    # The player lifts the damper on a phrase ending, sometimes extending
    # across the next chord attack. Project just that extension back onto
    # the written line. A guest player must not revoice the accompaniment.
    # Project the original player's sustain. A later Feel change is an
    # interpretation of this written score, and must not rewrite its gates.
    player = dict(plan, player_feel=None) if plan.get("player_feel") else plan
    played, swing, _ = _single(player, part, score)
    sw = swing_for(plan)
    out = []
    # The pianist can reverse the order of a broken grip. Match the
    # successive releases of each key, retaining the written attack order.
    releases = {}
    for u, length, key, *_ in reversed(played):
        releases.setdefault(key, []).append(apply_swing(u, swing)+length)
    for t, d, m, v in score:
        if releases.get(m):
            d = max(d, releases[m].pop()-apply_swing(t, sw))
        out.append((t, d, m, v))
    return out


def _releases(plan, part, score, notes, swing, *, form=None):
    """Keep the player's release clear of the next attack and of arranged rests.

    A plucked string still has its own decay. The key or damper must lift
    first, especially on a repeated note shared by two strings in MIDI.
    """
    from .engine import sections
    from . import studio_depth
    limits = studio_depth.windows(plan, sections(plan) if form is None else form, part)
    # Timing is allowed to cross a bar line. A bowed chord can start more
    # than a quarter step early. Match by attack order, as in region playback.
    bars = sorted(int(row[0]//16) for row in score)
    result = list(notes)
    following = {}
    ms = plan["bpm"]/15000.
    # A flowing gate can add several sixteenths to a held chord. Release
    # moving voices at the change, while a common tone can keep ringing.
    changes = {}
    new_voicing = (plan.get("design") or {}).get("harmony_performance") == 1
    if part == "chords":
        for bar, (t, _, key, *_) in zip(bars, notes):
            if bar not in changes:
                changes[bar] = apply_swing(t, swing), set(), set()
            changes[bar][1].add(key % 12)
            if new_voicing:
                # A common tone can move an octave for the next inversion.
                # Lift the old register if it would rub the incoming chord.
                changes[bar][2].update((key-13, key-1, key+1, key+13))
    for i in reversed(range(len(result))):
        t, d, key, *rest = result[i]
        onset = apply_swing(t, swing)
        bar = bars[i]
        floor, stop = limits[bar] if 0 <= bar < len(limits) else (0, math.inf)
        if onset < floor:
            onset = t = floor
        if bar+1 in changes:
            entry, pitches, clashes = changes[bar+1]
            if key % 12 not in pitches or key in clashes:
                stop = min(stop, max(onset+50*ms, min((bar+1)*16, entry-6*ms)))
        voice = key if part == "chords" else 0
        if voice in following:
            # On extremely swung sixteenths shorten the rest before
            # shortening an already brief passing tone.
            gap = max(ms, min(6*ms, following[voice]-onset-50*ms))
            stop = min(stop, following[voice]-gap)
        if 0 < stop-onset < d:
            d = stop-onset
        result[i] = (t, d, key, *rest)
        following[voice] = onset
    return result


def _interpret(plan, part, score):
    sw = swing_for(plan)
    name = plan["sounds"].get(part, "")
    feel = plan.get("player_feel") or (plan.get("design") or {}).get("feel")
    amount = min(1., max(0., float(plan.get("humanize", .2))))
    if (name == "synth:silk" and score and amount and part in ("melody", "counter")
            and part not in plan.get("edited_parts", ())):
        from . import studio_depth, synth_palette
        if studio_depth.active(plan):
            return synth_palette.silk_line(plan, score, sw, math.sqrt(amount))
    if (not score or not amount or not name.startswith("live:") or feel not in FEELS
            or part in plan.get("edited_parts", ())):
        return score, sw, False

    # Use elapsed milliseconds so the same players work at double-time tempos.
    strength = math.sqrt(amount)
    from . import guitar as guitarist
    if name == "live:pedalsteel":
        from . import pedal_steel
        return pedal_steel.perform(plan, part, score, FEELS[feel], strength)
    if guitarist.active(plan,part):
        return guitarist.perform(plan,part,score,FEELS[feel],strength)
    ms = plan["bpm"] / 15000.
    delay, gate, offbeat = FEELS[feel]
    rng = random.Random(plan.get("arrangement_seed", plan["seed"]) ^ _STREAM[part])
    name = name[5:]
    natural = (plan.get("design") or {}).get("performance") == 2
    guitar = name in ("clean", "guitar", "stickgtr", "nylon", "jazzgtr", "steelgtr", "banjo", "twang")
    piano = plan["sounds"][part] in _KEYS
    wind = name in ("flute", "sax", "trumpet", "clarinet", "ocarina", "horn", "brass", "harmonica")
    bass = part == "bass"
    bowed = name in ("strings", "cello", "solo")
    plucked = plan["sounds"][part] in _RINGING
    # Written strums can span several milliseconds. Keep the score immutable.
    groups = [list(g) for _, g in groupby(sorted(score, key=lambda n: n[0]),
              key=lambda n: round(n[0]) if part == "chords" else n[0])]
    take = []
    for i, group in enumerate(groups):
        first = group[0][0]
        beat = round(first)
        phase = (first % 32.) / 32.
        # Two-bar phrase: grow into the answer, then relax at the cadence.
        arc = math.sin(math.pi * phase)
        motion = .92 + .17 * arc
        if beat % 4:
            motion *= offbeat
        elif beat % 16 == 0:
            motion *= 1.09
        late = max(0., phase - .75) * 40
        drift = (delay + late + rng.uniform(-5, 5)) * strength
        # Leave space to breathe at a line ending. Fast repeated attacks need
        # more separation than a held note leading into a new pitch.
        nxt = groups[i+1][0][0] if i+1 < len(groups) else None
        line_end = nxt is None or nxt - first >= max(5., group[0][1] + 2.)
        repeated = nxt is not None and group[0][2] == groups[i+1][0][2]
        if guitar and len(group) > 1:
            group.sort(key=lambda n: n[2], reverse=bool(beat % 4))
        top = max(n[2] for n in group)
        # Follow the hands through a chord change. The thumb can remain
        # down while the other fingers travel up to a new top voice.
        ordered = sorted({n[2] for n in group})
        previous = {n[2] for n in groups[i-1]} if i else set()
        if natural and len(ordered) > 1 and (piano or bowed or plucked):
            roll = (beat//16 + plan["arrangement_seed"]) % 4
            spread = (49 if plucked else 35 if bowed else (31, 11, 22, 9)[roll])
            spread *= strength*rng.uniform(.82, 1.14)
            if roll == 2 and not bowed:
                ordered.reverse()
        stride = (rng.uniform(9, 18) if beat % 4 else rng.uniform(16, 26)) * strength
        for j, (st, duration, key, velocity, *extra) in enumerate(group):
            timing = apply_swing(st, sw)
            touch = motion + rng.uniform(-.045, .045)
            hold = gate
            offset = drift
            if bass:
                # Lock the start to the kick. The finger still damps the string.
                offset = 0.
                hold *= .87 if repeated else .97
            elif guitar:
                if len(group) > 1:
                    timing = apply_swing(first, sw)
                    offset += min(58., j * stride)
                    touch *= 1.09 if not j else .95
                hold *= .86 if beat % 4 else .98
            elif piano and len(group) > 1:
                # Voice the top of a chord. Let inner fingers land just after it.
                touch *= 1.12 if key == top else 1. if j == 0 else .84
                offset += strength * (-5 if key == top else rng.uniform(2, 13))
            elif wind:
                hold *= .81 if repeated or line_end else 1.05
                if line_end:
                    touch *= .90
            elif name in ("strings", "cello", "solo"):
                offset += strength * rng.uniform(-7, 7)
                hold *= 1.06
            elif name in ("vibes", "harp", "marimba", "balafon", "pizz", "kalimba", "dantranh"):
                touch *= .92 if repeated else 1.04
                offset += strength * rng.uniform(-5, 6)
            if natural and not bass and (piano or bowed or plucked):
                if len(ordered) > 1:
                    timing = apply_swing(first, sw)
                    position = ordered.index(key)/(len(ordered)-1)
                    offset = drift + spread*position
                    if key in previous and key != top:
                        touch *= .81 if bowed else .89
                    elif key == top and piano:
                        touch *= 1.05
                elif line_end:
                    # Release a melodic line with the hand still resting on
                    # the key. The next hammer on this note lifts the pedal.
                    hold *= 1.12 if piano else 1.06
                    touch *= .94
                if plucked:
                    hold *= 1.25 if not repeated else .89
                if bowed:
                    hold *= 1.07 if not line_end else .96
                    offset -= min(22., 5.+duration*1.6)*strength
            t = max(0., timing + offset * ms)
            length = duration * (1. + strength * (hold - 1.))
            if bass and plan.get("rhythm"):
                length = min(length, duration)
            if guitar and len(group) > 1:
                length -= (t - apply_swing(st, sw))
            vel = max(1, min(127, round(velocity * (1. + strength * (touch - 1.)))))
            take.append((t, max(.08, length), key, vel, *extra))
    take.sort(key=lambda n: n[0])
    # End the previous MIDI voice before a restrike and leave a small gap
    # for the next tongue, pick or hammer. Avoid one note-off cutting another.
    upcoming = {}
    mono = bass or (wind and not section(plan, part))
    for i in reversed(range(len(take))):
        t, d, key, *rest = take[i]
        voice = 0 if mono else key
        if voice in upcoming:
            gap = (32 if wind and upcoming[voice] - t > 4 else 10) * ms * strength
            d = min(d, max(.025, upcoming[voice] - t - gap))
            take[i] = (t, d, key, *rest)
        upcoming[voice] = t
    if name in ("solo", "harmonica"):
        from . import country_player
        take = country_player.inflect(plan, part, take, strength)
    return take, 0., True
