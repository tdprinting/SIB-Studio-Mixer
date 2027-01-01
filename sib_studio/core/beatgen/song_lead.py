"""A two-bar musical idea shared by the band, written once, in sixteenths.

The source is a real, editable tune. The arrangement quotes, shortens or
hands off that tune rather than asking every instrument to improvise.
"""
from __future__ import annotations

import random
import re

from . import country, country_lines, expression, flow, phrases, registers, theory

RAP = ("trap", "melodic_trap", "drill", "detroit", "rage", "phonk")
SOUL = ("rnb", "lofi", "boombap", "westcoast", "pluggnb")
STYLES = (*RAP, *SOUL, "country", "pop", "latin_trap", "afro", "jersey")
_CHORUS = ("Hook", "Loop", "Loop A", "Loop B")


def active(plan):
    return ((plan.get("design") or {}).get("song_pocket") == 1
            and plan.get("density") in ("balanced", "open")
            and not (plan.get("reference") or plan.get("sketch") or plan.get("instrument_clip")
                     or plan.get("songbook") or plan.get("vocal_fit")))


def sparse(text):
    return bool(re.search(r"\b(?:minimal(?:ist)?|sparse|spacious|stripped[ -](?:back|down)|"
                          r"(?:dry and )?spare|simple|uncluttered|leave (?:more )?room|let .{0,14}breathe)\b",
                          text or "", re.I))


def harmony(progression, style, scale, mood, seed, bars, profile):
    """Give fast rap a slower harmonic pulse. Keep the key and the genre.

    In a double-time bar the listener gets only two backbeat pulses' worth
    of music. Allow the same note to ring over a change of bass. Leave
    more movement for the last two bars, or stay on a two-chord vamp.
    """
    if scale not in ("major", "minor") or style not in RAP or bars not in (4, 8):
        return progression
    rng = random.Random(seed ^ 0xF10A)
    if scale == "minor":
        if mood in ("dark", "mysterious", "aggressive", "hype"):
            away = rng.choice((3, 4, 5, 5, 6))
            release = rng.choice((3, 4, 6) if away == 5 else (4, 5, 6))
        else:
            away = rng.choice((5, 3, 2, 6))
            release = rng.choice((2, 5, 6))
        climb = (5, 6)
    else:
        away = rng.choice((3, 4, 5))
        release = rng.choice((1, 3, 4))
        climb = (3, 4)
    if away == release:
        release = 4 if away != 4 else 3
    # Keep a good existing ostinato, including styles with an off-tonic start.
    if progression[0] == progression[1] and len(set(progression)) <= 3 and rng.random() < .55:
        return progression
    heads = [(0, 0, away, away), (0, 0, 0, away), (0, away, 0, away)]
    if profile in ("push", "swing"):
        heads += [(0, 0, away, release), (0, away, 0, release)]
    elif profile == "float":
        heads.append(heads[0])
    head = rng.choice(heads)
    if bars == 4:
        return list(head)
    tail = rng.choice((head, (*head[:3], release), (*head[:2], *climb), (0, 0, away, release)))
    return list(head + tail)


def colors(progression, qualities, style, mood, seed, scale="minor"):
    """Let one voice move over a static bass, then settle back on the third.

    This is a chord choice, so the lead, bass and guitar all hear the
    change. The second statement recalls the same four-bar gesture.
    """
    if style not in RAP or len(progression) != len(qualities):
        return qualities
    hard = mood in ("aggressive", "hype")
    home = "add9" if seed % 3 == 0 and not hard else "triad"
    result = [home if d == 0 else "7th" if d == 3 and "7th" in qualities else "triad"
              for d in progression]
    if hard or scale not in ("major", "minor"):
        return result
    rng = random.Random(seed ^ 0x434F4C)
    color = rng.choice(("triad", "sus2", "sus4", "add9", "7th"))
    if color == "triad":
        return result
    for i in range(0, len(progression)-1, 4):
        if progression[i] != 0:
            continue
        if progression[i+1] == 0:
            # A three-bar pedal can lean away on the second bar. Leave
            # the last chord clean before the bass changes direction.
            count = 3 if i+2 < len(progression) and progression[i+2] == 0 else 2
            result[i:i+count] = ["triad"] * count
            start = i+1 if count == 3 and color in ("7th", "add9") else i
            result[start] = color
        elif (i+3 < len(progression) and progression[i+2] == 0
              and color in ("7th", "add9")):
            # Let the return home reveal the extra note. Avoid adding
            # another extension on the bass player's turnaround.
            result[i], result[i+2] = "triad", color
    return result


def character(plan):
    """Read the selected mood, including when the idea field was left blank."""
    rng = random.Random(plan["seed"] ^ 0x415243)
    roles = {
        "dark": ("tension", "longing", "heartbreak"),
        "mysterious": ("tension", "longing"),
        "sad": ("heartbreak", "longing"),
        "emotional": ("nostalgia", "longing", "tender"),
        "romantic": ("tender", "longing"),
        "aggressive": ("defiant", "tension"), "hype": ("defiant", "joy"),
        "happy": ("hope", "joy"), "chill": ("nostalgia", "tender"),
    }
    if plan.get("mood") in roles:
        emotion = rng.choice(roles[plan["mood"]])
        return dict(version=1, emotion=emotion, arc=expression.COLORS[emotion].arc)


def _rhythm(plan, rng, lean):
    """An entrance and an answer, each with its own breath and stress."""
    if country_lines.enabled(plan) and country.enabled(plan) != "trap":
        return country_lines.rhythm(plan, lean)
    pocket = flow.mode(plan)
    slow = plan["bpm"] < 112
    style = plan["style"]
    # The first two attacks say where the pulse is. Short offbeats never
    # replace both of them. Give different flows a different centre of gravity.
    if pocket == "late":
        start, distances = rng.choice((2, 4, 4, 6)), (2, 4, 4, 6)
    elif pocket == "float" or style == "rnb":
        start, distances = rng.choice((0, 0, 2, 4)), (4, 6, 6, 8)
    elif pocket == "push" or style in ("drill", "rage", "detroit", "jersey"):
        start, distances = rng.choice((0, 0, 2, 3)), (3, 4, 6)
    elif pocket == "swing" or style in ("boombap", "westcoast", "lofi", "afro", "latin_trap"):
        start, distances = rng.choice((0, 0, 2, 4)), (3, 4, 6, 6)
    else:
        start, distances = rng.choice((0, 0, 2, 4)), (2, 4, 4, 6, 8)
    distance = rng.choice(distances)
    head = [start, min(12, start + distance)]
    # A third note either leans into the accent or delays its resolution.
    triple = rng.random() < (.17 if lean else .72 if slow else .48)
    if triple:
        if head[-1] <= 8 and (distance <= 4 or rng.random() < .5):
            head.append(min(12, head[-1] + rng.choice((2, 4, 4, 6))))
        elif distance >= 4:
            head.insert(1, head[-1] - 2)
    answer = rng.choice((0, start, head[-1] % 8, 4))
    tail = [answer]
    if rng.random() < (.27 if lean else .78 if slow else .62):
        rest = min(10, answer + rng.choice((distance, 4, 6)))
        if rest >= answer + 2:
            tail.append(rest)
    head, tail = _accent(plan, head, tail, lean)
    if (plan["design"].get("voice_leading") == 1 and not lean and style in (*RAP, *SOUL)
            and not any(t % 4 == 0 for t in head + tail)):
        # A displaced call can keep all its syncopation. Let one note of
        # the answer land on a pulse. Keep at least an eighth between notes.
        pulse = (4, 8, 0) if pocket == "late" else (0, 4, 8)
        choices = [(abs(tail[0]-t), t) for t in pulse if len(tail) == 1 or t+2 <= tail[1]]
        if choices:
            distance, at = min(choices, key=lambda item: item[0])
            if distance <= 2:
                tail = [at, *tail[1:]]
    return head, tail


def _accent(plan, head, tail, lean):
    """Let one player catch the drummer's accent while the other answers.

    This is the same sixteenth used to design the opening kick and hat.
    Keep an early statement of the meter and at least an eighth between
    picks. Never move every note onto the kick.
    """
    groove = plan["rhythm"]
    mode = flow.mode(plan)
    accent = flow.pair(mode, groove["seed"])[0][1] if mode else groove["cell"][0]
    rng = random.Random(plan["seed"] ^ 0x4645454C)
    # Allow the melody to float independently on some takes, especially
    # on wide, sparsely played hooks. Do not straighten a deliberate push.
    if rng.random() < (.44 if lean else .26) or any(t % 2 for t in head):
        return head, tail
    if accent not in head and 2 <= accent <= 9:
        choices = []
        for j, t in enumerate(head):
            if not j and (not t or mode == "late" and accent < 3):
                continue
            before = head[j-1] if j else -2
            after = head[j+1] if j+1 < len(head) else 16
            if abs(t-accent) <= 2 and before+2 <= accent <= after-2:
                choices.append((abs(t-accent), j))
        if choices:
            _, index = min(choices)
            head = head.copy()
            head[index] = accent
    # If both voices still sound like equal quarters, play one note just
    # before the beat. Leave the first and last strong attacks where they are.
    if len(tail) == 2 and all(t % 4 == 0 for t in head + tail):
        tail = [tail[0], tail[1]-1]
    return head, tail


def _pickup(plan, line, chords, notes=()):
    """Use an existing reply to lead into bar three, once per four bars.

    Only do this if it can resolve to the returning tune. A brisk note
    needs a different gate from a sustained answer. Bar four still belongs
    to the drummer and the original cadence.
    """
    if (plan.get("density") == "open" or plan["design"].get("lean")
            or plan["sounds"]["melody"] in ("live:strings", "live:cello", "live:horn", "live:solo")
            or plan["seed"] % 7 == 6):
        return
    for i in range(1, len(line)-1):
        t, _, m, v = line[i]
        prev, dur, key, vel = line[i-1]
        following, _, home, _ = line[i+1]
        bar, step = divmod(t, 16)
        if (bar % 4 != 1 or prev//16 != bar or step < 5 or key == m
                or following//16 != bar+1 or following % 16 > 4 or abs(home-m) > 5):
            continue
        if m == home:
            # Break a repeated attack with a quiet passing step only
            # when it can resolve immediately to the next downbeat.
            if following % 16 > 2:
                continue
            link = [n for n in notes if 0 < abs(home-n) <= 2 and (key-n)*(n-home) > 0]
            if not link:
                continue
            m = min(link, key=lambda n: abs(key-n))
        # A longer approach on straight material, a short upbeat on a
        # swinging or late one. Both stay clear of the next downbeat.
        at = bar*16 + (13 if following % 16 == 0 and plan["seed"] % 3 == 0 else 14)
        if at-prev < 5:
            continue
        if plan["design"].get("period") == 1 or plan["design"].get("country_motion") == 1:
            # Don't move the resolution out from under a passing note or
            # leave a pickup hanging across a rest before the next call.
            if key % 12 not in chords[bar]:
                continue
            if m % 12 not in chords[bar] and (following-at > 4 or home % 12 not in chords[bar+1]
                                              or abs(m-home) not in (1, 2)):
                continue
        line[i] = (at, 1.55 if at%16 == 14 else 2.28, m, v-7)
        # Free the previous note to sing into the rest. Do not suspend
        # a passing tone beyond its natural resolution.
        if dur >= 3.4 and key % 12 in chords[bar]:
            line[i-1] = (prev, max(dur, min(at-prev-2, dur+1.65)), key, vel)


# Directions are *relative scale steps*. The pitch solver fits the shape to
# the actual chord, not a transposed stock MIDI clip. A repeated pivot with
# a change of bass can be more expressive than another pitch.
_GESTURES = {
    "sigh": ((0, -1, -2), (-2, -3)),
    "fall": ((0, -2, -1), (-3, -4)),
    "turn": ((0, 1, 0), (-2, 0)),
    "reach": ((0, 2, 3), (2, 0)),
    "echo": ((0, 0, -2), (-1, 0)),
    "arch": ((0, 3, 2), (1, 0)),
    "question": ((0, -2, 0), (2, 1)),
    "lift": ((0, 1, 2), (3, 2)),
    "suspend": ((0, -1, 0), (0, -2)),
}
_FEEL = {
    "heartbreak": ("fall", "sigh", "suspend", "turn"),
    "nostalgia": ("turn", "fall", "reach", "arch"),
    "longing": ("question", "arch", "reach", "sigh"),
    "tender": ("sigh", "lift", "suspend", "arch"),
    "tension": ("suspend", "echo", "question", "turn"),
    "defiant": ("echo", "reach", "lift", "question"),
    "hope": ("reach", "arch", "lift", "turn"),
    "joy": ("lift", "question", "arch", "echo"),
}


def _shape(gesture, head, tail, rng):
    a, b = _GESTURES[gesture]
    if len(head) == 2:
        a = (a[0], a[1] if a[2] == 0 or rng.random() < .56 else a[2])
    if len(tail) == 1:
        b = (rng.choice(b),)
    return a + b


def _home(plan, shape, harmony, rng, color):
    """Choose one playable register and a common anchor across the verse."""
    root, scale = plan["root"], plan["scale"]
    low, high = registers.lead_bounds(plan["sounds"]["melody"])
    center = min(high-4, max(low+4, color.register + rng.choice((-3, -1, 0, 1, 3))))
    if plan["style"] in RAP and plan.get("mood") in ("dark", "mysterious"):
        center = max(low+4, center-2)
    if plan["sounds"]["melody"] == "live:harmonica" and country_lines.enabled(plan):
        # Phrase around the middle reeds. Reserve the top for a short reach.
        center = min(68, center)
    # Include only playable sample keys as *starts*, but also price the
    # full gesture when it would overshoot an instrument's top or bottom.
    notes = {d: m for d in range(-28, 29)
             if low <= (m := theory.degree_pitch(root, scale, d)) <= high}
    def cost(d):
        line = [theory.degree_pitch(root, scale, d+x) for x in shape]
        register = abs(sum(line)/len(line) - center)*.33
        outside = sum(max(0, low-m, m-high) for m in line)
        clash = sum(notes[d] % 12 not in chord for chord in harmony[::2])
        return register + 4*outside + .54*clash + rng.random()*2.8
    home = min((d for d in notes if notes[d] % 12 in harmony[0]), key=cost)
    return notes, home


def _sing(notes, target, prior, chord, root, rhythm, model=()):
    """Fit a gesture to the harmony without a new contour on every chord.

    Weigh the phrase as a whole. A resolving step can sing through a chord
    change, but a held landing or a downbeat over the sub needs a safe tone.
    """
    paths = {None: (0., [])}
    for i, (d, t) in enumerate(zip(target, rhythm)):
        last = i + 1 == len(rhythm)
        quick = not last and rhythm[i+1]-t <= 2
        scores = {}
        candidates = any(abs(k-d) <= 4 and n % 12 in chord for k, n in notes.items())
        for key, m in notes.items():
            if abs(key-d) > 4 and candidates:
                continue
            member = m % 12 in chord
            # A short neighbour may rub against the harmony before resolving.
            # A major seventh or a flat ninth over the sub shouldn't hang.
            rub = (m-root) % 12 in (1, 6, 11)
            if not member and (last or rub and not quick):
                continue
            cost = 1.15*abs(key-d) + (0 if member else .42 if quick else 1.7)
            if i < len(model):
                cost += .83 * abs(m-model[i])**.72
            def score(prev):
                step = m - prev
                intended = d - target[i-1]
                penalty = max(0, abs(step)-5)*1.55
                if (intended and not step) or (not intended and step):
                    penalty += 2.3
                elif step*intended < 0:
                    penalty += 2.6
                if prev % 12 not in chord and abs(step) > 2:
                    penalty += 3.2
                return penalty + paths[prev][0]
            if i:
                best = min(paths, key=score)
                scores[m] = (cost + score(best), paths[best][1] + [m])
            else:
                cost += 0 if prior is None else max(0, abs(m-prior)-6)*1.5
                scores[m] = (cost, [m])
        paths = scores
    return min(paths.values())[1]


def _cadence(rhythm, pitches, first, chord, notes, lead, *, lift, final, lean):
    """Answer a repeated two-bar call with one change near the end.

    A scale step in the sketch can collapse onto the very same chord tone.
    If that happens, try a close alternate landing, or leave the note out.
    Don't add more attacks just to make two phrases distinguishable.
    """
    if not first or not pitches:
        return rhythm, pitches
    if first != pitches:
        if final and len(rhythm) > 1:
            # A longer breath as the drum turnaround takes over.
            return rhythm[:1], pitches[-1:]
        return rhythm, pitches
    note = pitches[-1]
    previous = pitches[-2] if len(pitches) > 1 else lead[-1][2]
    fitting = [m for m in notes.values()
               if m % 12 in chord and 1 < abs(m-note) <= 5 and abs(m-previous) <= 5 and m != previous]
    if fitting:
        goal = lead[0][2] if final else note + 3*lift
        landing = min(fitting, key=lambda m: abs(m-goal)+.25*abs(previous-m))
        return rhythm, [*pitches[:-1], landing]
    if len(pitches) > 1:
        return rhythm[:1], pitches[-1:]
    t = rhythm[0]
    # Keep a repeated pitch when it is the only convincing way home.
    # Its entrance can still lean into or lay back from the backbeat.
    if t <= 4 and not lean:
        return [t+2], pitches
    return [max(0, t-2)], pitches


def write(plan):
    """The four-/eight-bar piano-roll performance for a new take."""
    band = country_lines.enabled(plan)
    if band and plan["sounds"]["melody"] == "live:banjo" and plan["design"].get("country_roll"):
        return country_lines.roll(plan)
    rng = random.Random(plan["seed"] ^ 0x4D5553)
    lean = bool(plan["design"].get("lean") or plan["density"] == "open")
    bars = plan["loop_bars"]
    chords = phrases.harmony(plan["chords"], bars)
    # A source with a deliberate rest can still imply an underlying chord.
    roots = [theory.degree_pitch(plan["root"], plan["scale"],
                                plan["progression"][i % len(plan["progression"])]) for i in range(bars)]
    scale = set(theory.scale_notes(plan['root'], plan['scale']))
    chords = [target & scale or {m % 12} for m, target in zip(roots, chords)]
    emotion, _ = expression.settings(plan)
    color = expression.COLORS[emotion]
    sound = plan["sounds"]["melody"]
    head, tail = _rhythm(plan, rng, lean)
    gesture = rng.choice(_FEEL.get(emotion, tuple(_GESTURES)))
    shape = _shape(gesture, head, tail, rng)
    notes, base = _home(plan, shape, chords, rng, color)
    short = sound in ("live:pizz", "live:mando", "live:banjo", "live:chimes", "live:glass")
    sustained = sound in ("live:strings", "live:solo", "live:horn", "live:cello", "live:flute")
    fast = plan["bpm"] > 120
    width = rng.choice((4, 5, 6) if fast else (3, 4, 5))
    strength = rng.choice((79, 82, 84, 86)) + (3 if short else -6 if sustained else 0)
    # Keep the cadence in rhythm. Moving its last *pitch* is enough.
    resolution = rng.choice((-2, -1, 1, 2))
    lead = []
    first = {}
    for i in range(bars):
        side = i % 2
        rhythm = tail if side else head
        degrees = list(shape[len(head):] if side else shape[:len(head)])
        if i % 4 == 3:
            degrees[-1] += resolution if i == 3 else -resolution
        if i == 5 and len(degrees) == 2 and not lean:
            degrees[-1] += 1 if resolution > 0 else -1
        if i == 4 and not lean and bars == 8 and rng.random() < .45:
            degrees[-1] += 1 if degrees[-1] > 0 else -1
        pitches = _sing(notes, [base+x for x in degrees], lead[-1][2] if lead else None,
                        chords[i], roots[i], rhythm, first.get(side, ()) if i % 4 != 3 else ())
        if i % 4 == 3:
            rhythm, pitches = _cadence(rhythm, pitches, first.get(1), chords[i], notes, lead,
                                        lift=1 if resolution > 0 else -1, final=i == 7, lean=lean)
        first.setdefault(side, pitches)
        start = len(lead)
        for j, (t, m) in enumerate(zip(rhythm, pitches)):
            last = j == len(rhythm)-1
            room = 16-t if last else rhythm[j+1]-t
            if last:
                # Leave the last quarter clear to let the snare, a sustained
                # note or a vocalist finish the thought.
                bloom = (2.5 if i % 4 == 3 else 0.) + (1.5 if sustained else 0.)
                if not side and i >= 4 and fast:
                    bloom += 1.5
                if (not lean and not short and not sustained and i % 4 in (1, 2)
                        and room >= 8 and plan.get("mood") not in ("aggressive", "hype")):
                    # A soft landing can ring through the empty beat.
                    # Make the answering finger linger before the rest.
                    bloom += 2.5 if side else 1.25
                length = min(width + bloom, max(1.6, room-(4 if side else 2)))
            else:
                length = min(room, width+1)
            gate = (.72 if short else .965 if sustained else .89) if not last else .95
            dynamic = (0 if not j else -12 if not last else -5) - 4*side
            if i % 4 == 2:
                dynamic -= 4
            if i >= 4 and last:
                dynamic += 3 if i % 4 != 3 else -3
            if j and m == pitches[j-1]:
                dynamic -= 4
            lead.append((16*i+t, round(length*gate, 3), m, strength+dynamic))
        if band and country.enabled(plan) != "trap":
            lead[start:] = country.chorus_notes(lead[start:], lead[:start], chords[i],
                                                *registers.lead_bounds(sound))
    if plan["design"].get("period") == 1 and not band:
        from . import melodic_period
        lead = melodic_period.develop(plan, lead, notes, chords, lean, short)
    elif band and plan["design"].get("country_motion") == 1:
        from . import melodic_period
        lead = melodic_period.country_phrase(plan, lead, notes, chords, lean, short)
    _pickup(plan, lead, chords, notes.values())
    if (not band and not lean and not sustained and plan["design"].get("period") == 1
            and plan["design"].get("voice_leading") == 1 and plan["style"] in (*RAP, *SOUL, "pop")):
        lead = melodic_period.lead_in(lead, notes, chords, plan["seed"], plan["bpm"])
    if not band and plan["design"].get("session_phrasing") == 1:
        from . import session_phrasing
        lead = session_phrasing.phrase(plan, lead, notes, chords, lean=lean, short=short, sustained=sustained)
    if band:
        from . import drums
        return phrases.swing_releases(country_lines.place_hook(plan, lead), drums.swing_for(plan))
    return lead


def answers(plan):
    """A single answering player in the rests of the source, ready to edit."""
    melody = plan["melody"]
    chords = phrases.harmony(plan["chords"], plan["loop_bars"])
    low, high = registers.bounds(plan["sounds"]["counter"], (52, 83))
    rng = random.Random(plan["seed"] ^ 0x454348)
    result = []
    lift = rng.choice((-7, -5, 3, 5, 7))
    for i in range(3, plan["loop_bars"], 4):
        target = chords[i]
        before = [n for n in melody if n[0] < (i+1)*16]
        if not target or not before:
            continue
        t = next((s for s in (8, 10, 12, 13) if before[-1][0]+before[-1][1]+1 <= 16*i+s), None)
        if t is not None:
            pitch = phrases.nearest(before[-1][2]+lift, target, low, high)
            result.append((16*i+t, min(4.5, 15.6-t), pitch, 66))
    return result


def _fit(notes, target, gain, changed, bounds=(52, 87)):
    return [(s, d, phrases.nearest(m, target, *bounds) if changed and (not i or i == len(notes)-1) else m,
             max(1, min(127, round(v*gain)))) for i, (s, d, m, v) in enumerate(notes)]


def _verse(plan, bar, notes, lean):
    """Choose an entire verse pattern. The vocal line gets consecutive rests."""
    cfg = plan["design"]
    i = bar.i
    if cfg.get("verse_lead") or cfg.get("verse_theme"):
        # A full instrumental can still let an acoustic answer ring.
        if i % 8 == 5:
            return notes[-1:], .77
        if i % 4 == 3:
            return (notes[:1] if bar.visit or not lean else []), .8
        return notes, .9
    # Phrases are two bars long even when reduced to a single cue. Some
    # records introduce the rapper over the riff, some wait for an opening.
    # The second verse can start on the other half of the same four bars.
    motif = cfg["motif"]
    late = bool(motif % 3 == 0) ^ bool(bar.visit and motif % 5 < 3)
    phase = (i % 4 - (2 if late and bar.size >= 4 else 0)) % 4
    sentence = (i//4 + bar.visit + motif//5) % 4
    if phase == 0:
        if sentence == 1:
            return (notes[-1:] if lean else notes[:1]), .73
        if sentence == 3 and bar.size > 8 and bar.has_chords:
            return [], .76
        return notes, .85 if sentence == 0 else .79
    if phase == 1:
        if sentence == 3:
            return notes, .8
        if not lean and sentence in (0, 2):
            return (notes[:1] if sentence == 2 else notes[-1:]), .74
    if phase == 3 and sentence == 1 and not lean and not bar.last:
        return notes[-1:], .73
    return [], .81


def _landing(plan, line, target, previous):
    """Settle a long, exposed leap on a nearby tonic in the closing chord."""
    s, d, pitch, v = line[0]
    home = plan["root"] % 12
    gap = abs(pitch-previous)
    if home not in target or pitch % 12 == home or gap < 4:
        return line
    low, high = registers.lead_bounds(plan["sounds"]["melody"])
    note = phrases.nearest(previous, {home}, low, high)
    # A lift belongs on a build. A release or fade should come to rest.
    rising = note > previous
    if (not low <= note <= high or not 0 < abs(note-previous) < min(6, gap)
            or rising and expression.settings(plan)[1] != "build"):
        return line
    return [(s, d, note, max(1, round(v * (.96 if rising else .87))))]


def line(plan, bar, notes, target, parts, changed, *, sung=False, previous=None):
    """State, answer, withdraw, return. No dependence on later score events."""
    if not notes or not bar.cut:
        return []
    cfg = plan["design"]
    i, role = bar.i, bar.role
    carry = not (parts & {"chords", "bass", "drums"})
    lean = plan.get("take") == "Space" or plan["density"] == "open" or cfg.get("lean")
    develop = cfg.get("hook_dynamics") == 1
    is_90s = cfg.get("nashville_90s") == 1
    is_anthem = (plan.get("rap") or {}).get("color") == "anthem"
    gain = 1.
    if is_90s and not carry and not sung:
        # 90s Neon Moon Nashville arrangement:
        # Full Intro statement, spacious open Verse (weeping E9 pedal-steel fill ONLY
        # on phrase-end bar 3/7 so the singer & rhythm section own the verse!),
        # and HUGE full soaring Chorus bloom!
        if role == "Verse":
            if i % 4 != 3:
                return []
            gain = 0.78
            notes = notes[:1]
        elif role == "Intro":
            gain = 0.90
        elif role in _CHORUS:
            gain = 1.04 if bar.final_hook else 1.0
        elif role == "Pre-Hook":
            gain = 0.88
            notes = notes[:1] if i % 2 == 0 else []
        elif role == "Outro":
            gain = 0.85 - 0.18 * i / max(1, bar.size - 1)
        return _fit(notes, target, gain, changed, registers.lead_bounds(plan["sounds"]["melody"]))
    if role in _CHORUS:
        if not carry:
            if sung and "counter" in parts:
                # A singer gets the foreground. Leave a short, recurring
                # instrumental cue in the gaps outside the sung line.
                notes = notes[:1] if i % 4 in (0, 3) else []
            elif cfg.get("open_hook"):
                # Leave the full cadence to open_hook. That pass will slide
                # the last note into a space after the singer's line.
                pass
            elif is_anthem and plan.get("take") != "Space":
                # Keep the full anthemic Post Malone hook singing across every chorus bar!
                if bar.final_hook:
                    gain = 1.05
            elif plan.get("take") == "Space":
                notes = notes[:1] if i%2 else notes
            elif develop and i % 8 >= 4:
                if bar.visit == 1 and not bar.final_hook:
                    # A restatement in half-sentences. Keep the first four
                    # bars exact so the return still feels like the hook.
                    if i % 8 == 5:
                        notes = []
                    elif i % 8 == 6:
                        notes = notes[:1]
                elif bar.final_hook and i % 8 == 7:
                    notes = notes[:1]
                elif not bar.visit and not bar.final_hook and i % 8 == 6 and len(notes) > 1:
                    notes = [notes[0], notes[-1]] if len(notes) > 2 else notes[:1]
            if develop and bar.final_hook and i % 4 == 3:
                gain = 1.07
        if role == "Loop B":
            gain *= .9
    elif role == "Intro":
        gain = .83 + .12*i/max(1, bar.size-1)
        if not carry and not is_anthem and i < bar.size-2 and (i%2 or lean):
            notes = notes[:1]
    elif role == "Verse":
        if not carry and not sung and target and cfg.get("verse_lead") and country_lines.enabled(plan):
            from . import songcraft
            if songcraft.active(plan, "verse_lead"):
                return country_lines.verse(plan, bar, target, previous, lean)
        if carry:
            gain = .91
        else:
            notes, gain = _verse(plan, bar, notes, lean)
    elif role == "Pre-Hook":
        gain = .84
        if not carry:
            notes = notes[:1] if i%2 == 0 or cfg.get("pre_hook_theme") else []
            if bar.last:
                notes = notes[:1] if bar.size <= 2 else []
    elif role == "Bridge":
        gain = .85
        if not carry and not cfg.get("bridge_theme"):
            notes = notes[:1] if not i%2 else []
        elif notes and i % 2:
            notes = notes[-1:]
    elif role == "Outro":
        gain = .86 - .22*i/max(1, bar.size-1)
        if bar.last:
            s, _, m, v = notes[0]
            notes = [(0, min(12, bar.cut), phrases.nearest(m, target), v)]
        elif not carry and (i%2 or not cfg.get("outro_theme")):
            notes = notes[:1]
    line = _fit(notes, target, gain, changed or len(notes) == 1 and notes[0][1] >= 3.,
                registers.lead_bounds(plan["sounds"]["melody"]))
    if (bar.final_hook and bar.last and bar.size >= 8 and bar.size % 4 == 0 and bar.cut == 16
            and develop and cfg.get("phrase_dynamics") == 1 and plan.get("take") == "Space"
            and not (sung or carry or cfg.get("open_hook") or plan.get("custom_sections"))
            and previous is not None and len(line) == 1 and "chords" not in plan.get("edited_parts", ())):
        line = _landing(plan, line, target, previous)
    if cfg.get("country_performance") == 1 and not (sung or carry) and role in ("Hook", "Outro"):
        line = country_lines.reprise(plan, bar, line, target)
    if len(line) > 1 and cfg.get("continuity") and not sung:
        from . import continuity
        if continuity.active(plan):
            # Join neighbouring notes that belong to the same gesture. A
            # deliberate breath, a repeated attack or a leap stays detached.
            for j, ((s, d, m, v), (n, _, pitch, _)) in enumerate(zip(line, line[1:])):
                if 0 < abs(pitch-m) <= 4 and 0 < n-s-d < min(1., .24*(n-s)):
                    line[j] = (s, round(max(d, n-s-.08), 3), m, v)
    return line


def resolve_pickups(plan, track, chart):
    """If a section rests through the resolution, land on the current chord.

    A two-bar hook may become a single note of a verse. Check the actual
    successor, including any changed chord. Leave long tensions, intentional
    solos and every note of an edited melody alone.
    """
    design = plan["design"]
    if (design.get("period") != 1 or design.get("voice_leading") != 1 or not track
            or "melody" in plan.get("edited_parts", ()) or plan.get("vocal_hook")
            or design.get("section_parts") or plan.get("custom_sections")):
        return
    bounds = registers.lead_bounds(plan["sounds"]["melody"])
    solos = getattr(track, "solos", ())
    for j, (t, d, key, v) in enumerate(track):
        if not t % 4 or d > 3.4:
            continue
        i = int(t//16)
        bar, target, _ = chart[i]
        if (i in solos or bar.role not in (*_CHORUS, "Verse") or not target
                or key % 12 in target):
            continue
        if j+1 < len(track):
            at, _, landing, _ = track[j+1]
            if (0 < at-t <= 4 and abs(landing-key) in (1, 2)
                    and landing % 12 in chart[int(at//16)][1]):
                continue
        track[j] = (t, d, phrases.nearest(key, target, *bounds), v)


def handover(plan, line):
    """Trade the phrase in the other instrument's playable register."""
    lo, hi = registers.bounds(plan["sounds"]["counter"])
    return [(t, d, phrases.nearest(m, {m % 12}, lo, hi), v) for t, d, m, v in line]


def _answer(plan, bar, target, lead):
    """A player added in the section editor answers in a real gap."""
    source = plan.get("counter") or plan.get("melody")
    if not source or not (bar.i % 4 == 3 or bar.last) or bar.cut < 3:
        return []
    low, high = registers.bounds(plan["sounds"]["counter"])
    _, _, m, strength = source[bar.phrase % len(source)]
    m = phrases.nearest(m, target, low, high)
    for start in (8, 10, 6, 12, 4, 2, 0):
        end = min(bar.cut-.5, start+3.5)
        if end-start >= 1.5 and all(start >= s+d+.5 or end+.5 <= s for s, d, *_ in lead):
            return [(start, end-start, m, min(74, strength))]
    return []


def reply(plan, bar, notes, target, parts, changed, lead, *, requested=False):
    """One response, with a rest before it. No rolls under a drum turn."""
    from . import interplay
    cfg = plan["design"]
    if cfg.get("nashville_90s") == 1 and not requested:
        return country.answer(plan, bar, target, lead)
    exposed = not parts & {"melody", "melody_soft", "chords", "bass", "drums"}
    if exposed or (not requested and not parts & {"melody", "melody_soft"} and not lead and "chords" not in parts):
        if notes:
            return _fit(notes, target, 1., changed)
        if exposed and plan.get("counter"):
            return [(0, min(9, bar.cut), phrases.nearest(plan["counter"][0][2], target), 71)]
        return []
    if requested:
        return _answer(plan, bar, target, lead)
    is_anthem = (plan.get("rap") or {}).get("color") == "anthem"
    rich_modern = (
        cfg.get("musical_cohesion") == 1 and bool(plan.get("idea"))
        and not cfg.get("open_hook") and not cfg.get("lean")
        and plan.get("take") != "Space" and plan.get("density") != "open"
        and (is_anthem or plan.get("style") in ("pop", "melodic_trap"))
    )
    if rich_modern and notes and bar.role in (*_CHORUS, "Pre-Hook"):
        if not interplay.active(plan, "replies") and interplay.available(plan, "replies"):
            return _fit(notes, target, 1., changed)
        last = max((s + d for s, d, *_ in lead), default=-1)
        gap_notes = [n for n in notes if n[0] >= last + 0.5]
        if gap_notes:
            return _fit(gap_notes[:3], target, 0.96, changed)
        return []
    if not notes or bar.role not in _CHORUS:
        return []
    if not interplay.active(plan, "replies") and interplay.available(plan, "replies"):
        return _fit(notes, target, 1., changed)
    if cfg.get("open_hook") or plan.get("take") == "Space":
        return []
    if (bar.role == "Hook" and bar.visit == 0 and bar.size > 4
            and cfg.get("hook_dynamics") and not cfg.get("manual_answer")):
        return []
    first = bar.i % 8 == 3
    if not first and not (bar.final_hook and bar.size > 4 and not cfg.get("lean")):
        return []
    if plan["density"] == "open" or cfg.get("lean"):
        if bar.role == "Hook" and not bar.final_hook and not bar.visit:
            return []
    last = max((s+d for s, d, *_ in lead), default=-1)
    reply = _fit([n for n in notes if n[0] >= last + 1][:1], target, .94, changed)
    if (reply and cfg.get("country_groove") == 1 and country_lines.enabled(plan)
            and plan.get("humanize", .2) > 0 and not cfg.get("manual_answer")
            and not plan.get("vocal_hook") and "counter" not in plan.get("edited_parts", ())
            and plan["sounds"]["counter"] in ("live:solo", "live:harmonica")):
        # A single detached bow at the end of a drum fill sounds like a
        # stray accent. Only play when there is time for a sustained reply.
        from . import drums
        swing = drums.swing_for(plan)
        t, d, pitch, level = reply[0]
        room = bar.cut - drums.apply_swing(t, swing) - .28
        enough = .45 * plan["bpm"] / 15
        if room < enough:
            return []
        reply = [(t, round(min(room, max(enough, d)), 4), pitch, level)]
    return reply


def trade(plan, bar, lead, parts):
    """Pass a complete answer to the named player instead of doubling it."""
    from . import songcraft
    if plan["design"].get("nashville_90s") == 1 or (plan.get("rap") or {}).get("color") == "anthem":
        return False
    if not (lead and "counter" in parts and bar.role in _CHORUS and bar.i % 4 == 3
            and not {"melody", "counter"}.intersection(plan.get("edited_parts", ()))):
        return False
    # A requested counter gets its own slot even in the first loop. A
    # re-rolled answer uses its actual new notes rather than the old lead.
    if plan["design"].get("manual_answer") and not plan["design"].get("reply_seed"):
        return not songcraft.active(plan, "open_hook") and plan.get("take") != "Space"
    from . import interplay
    # The second voice can finish a line exactly where the lead was about
    # to land. Keep its first entrance out of the opening statement.
    return (bar.visit == 1 and bar.i == 3 and songcraft.active(plan) and bool(plan.get("counter"))
            and not (plan.get("take") == "Space" or plan["design"].get("lean"))
            and not songcraft.active(plan, "open_hook") and interplay.active(plan, "replies"))


def configure(plan, *, auto_emotion=True, manual_comp=False):
    """Commit material before casting the singer or selecting a take."""
    cfg = plan["design"]
    cfg["song_pocket"] = 1
    # Saved charts without this marker keep their original phrase endings,
    # guitar attacks and cymbal balance.
    cfg["phrase_dynamics"] = 1
    cfg["verse_support"] = 1
    if plan["style"] != "country" and (plan.get("rap") or {}).get("color") != "anthem":
        cfg["period"] = 1
        if (plan["style"] in ("trap", "melodic_trap", "drill")
                and plan["length"] == "auto_song" and not plan.get("custom_sections")):
            cfg["verse_response"] = 1
    if country.enabled(plan) and active(plan) and not plan.get("custom_sections"):
        cfg["country_performance"] = 1
        cfg["country_strings"] = 1
        cfg["country_motion"] = 1
        if country.enabled(plan) != "trap":
            cfg["country_plucks"] = 1
        if country.enabled(plan) in ("brushes", "porch", "train"):
            cfg["country_release"] = 1
        if country.enabled(plan) in ("highway", "radio", "porch", "shuffle"):
            cfg["country_groove"] = 1
        from . import hook_comp
        if hook_comp.requested(plan.get("idea")):
            cfg["country_pick"] = 1
    cfg["piano_roll"] = 1
    if sparse(plan.get("idea")):
        cfg["lean"] = 1
    if manual_comp:
        cfg["manual_comp"] = 1
    if auto_emotion and not cfg.get("expression"):
        color = character(plan)
        if color:
            cfg["expression"] = color
    is_anthem = (plan.get("rap") or {}).get("color") == "anthem"
    rich_modern = (
        cfg.get("musical_cohesion") == 1 and bool(plan.get("idea"))
        and not cfg.get("lean") and plan.get("density") != "open"
        and (is_anthem or plan.get("style") in ("pop", "melodic_trap"))
    )
    if cfg.get("nashville_lead") == 1 and plan["sounds"].get("melody") != "live:banjo":
        from . import cohesion
        plan["melody"] = cohesion.singing_country_melody(plan)
        if cfg.get("nashville_90s") == 1:
            plan["counter"] = cohesion.nashville_telecaster_counter(plan)
        else:
            plan["counter"] = answers(plan)
    elif is_anthem and cfg.get("musical_cohesion") == 1:
        from . import cohesion
        plan["melody"] = cohesion.anthem_melody(plan)
        plan["counter"] = cohesion.rich_answers(plan, anthem=True)
    else:
        plan["melody"] = write(plan)
        if rich_modern:
            from . import cohesion
            plan["counter"] = cohesion.rich_answers(plan, anthem=False) or answers(plan)
        else:
            plan["counter"] = answers(plan)
