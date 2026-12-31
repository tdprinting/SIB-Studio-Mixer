"""Shared phrasing for rap songs. A step is one sixteenth before swing."""
from __future__ import annotations

import random

from . import phrases


CHOICES = {"auto": "Auto", "float": "Floating half-time", "push": "Driving syncopation",
           "swing": "Loose pocket", "late": "Late entry", "classic": "Classic"}
MODES = ("float", "push", "swing", "late")


def choose(rap, choice, style, seed):
    if not rap or rap.get("phrasing") != 2:
        return None
    if choice in MODES:
        return choice
    if choice == "auto":
        preferred = {"boombap": "swing", "westcoast": "swing",
                     "melodic_trap": "float", "trap": "push"}[style]
        return random.Random(seed ^ 0x1862).choice((*MODES, preferred))


def mode(plan):
    key = (plan.get("rap") or {}).get("flow")
    if key in MODES and not plan.get("reference") and not plan.get("sketch"):
        return key


def harmony(key, seed):
    """Keep a recognisable harmonic rhythm, then change course in the second half."""
    rng = random.Random(seed ^ 0x9251)
    away = rng.choice((3, 5, 6))
    color = rng.choice([d for d in (2, 3, 5) if d != away])
    back = rng.choice((4, 6) if away != 6 else (3, 4))
    turn = rng.randrange(6)
    # Harmonic rhythm carries as much of the feel as the choice of chords.
    # Keep a pedal under some calls; on others move the bass at the answer
    # and leave a common tone ringing across it. Avoid a diminished landing.
    if key == "float":
        if turn == 2:
            return [0, 0, away, back, 0, 0, color, back]
        if turn == 3:
            return [0, away, away, 0, 0, color, color, back]
        if turn == 4:
            return [0, 6, 5, 5, 0, 6, color, 4]
        if turn == 5:
            return [0, 0, color, away, 0, 0, 3, 4]
        return [0, 0, away, away, 0, 0, color, back]
    if key == "push":
        if turn in (2, 3):
            return [0, away, 0, back, 0, away, color, back]
        if turn == 4:
            return [0, 0, 5, 4, 0, 0, color, 4]
        if turn == 5:
            return [0, 6, 0, 3, 0, 6, away, 4]
        return [0, 0, away, 0, 0, color, away, back]
    if key == "swing":
        if turn in (2, 3):
            return [0, color, 3, 4, 0, color, away, back]
        if turn >= 4:
            return [0, away, 5, 4, color, 3, 0, back]
        return [0, away, color, 4, 0, away, 3, back]
    if turn == 2:
        return [0, 0, away, away, color, color, 0, back]
    if turn == 3:
        return [0, 0, away, 0, color, color, away, back]
    if turn == 4:
        return [0, away, 0, away, 0, 0, color, back]
    if turn == 5:
        return [0, 0, 5, back, 0, 0, color, 4]
    return [0, 0, 0, away, color, color, away, back]


def colors(key, prog):
    if key == "push":
        return ["sus2" if i % 4 == 0 else "triad" for i in range(len(prog))]
    return [("9th" if key == "swing" else "7th") if i % 4 in (0, 2)
            else "sus2" if degree == 0 else "7th" if key == "swing" else "triad"
            for i, degree in enumerate(prog)]


def pair(key, seed):
    """The hook's first accent also cues the lead and the sung pickup."""
    rng = random.Random(seed ^ 0x21AB)
    pick = rng.choice
    if key == "float":
        return (0, pick((5, 6, 7)), pick((10, 11, 13))), (0, pick((7, 9, 10, 11)))
    if key == "push":
        a = pick((2, 3))
        return (0, a, a+pick((3, 4)), pick((10, 11, 13))), (0, pick((5, 6, 7)), pick((9, 10, 11)), 14)
    if key == "swing":
        return (0, pick((3, 7)), pick((9, 10))), (0, pick((6, 7)), pick((11, 14)))
    return (0, pick((5, 6, 7)), pick((12, 14))), (pick((2, 3)), pick((9, 11)), 14)


def instrument_rhythm(key, kick, response, seed):
    """Write a two-bar phrase around the actual syncopation in the kick."""
    pick = random.Random(seed ^ 0xC6A2).choice
    hit, last = kick[1], kick[-1]
    if key == "late":
        # The bass enters alone. Come in behind it or lead the second kick
        # by one eighth, then let a high note hang over the half-time clap.
        end = pick((hit+4, hit+5, last-2, last-1))
        call = pick(((hit, hit+2, end), (hit-2, hit, end), (hit, hit+3, end),
                     (2, hit, hit+2, end), (hit-3, hit, hit+3, end),
                     (0, hit, end), (hit, end, min(14, end+2))))
        # Land in the second bar's empty downbeat, or meet the delayed kick.
        catch = response[0]
        answer = pick(((0, catch, 6), (0, 5), (catch, catch+4), (0, catch),
                       (0, 4, 7), (catch, 5, 7)))
        close = pick(((0, 2, 5), (0, 6), (2, 4, 8), (0, 3, 7)))
    elif key == "swing":
        # Lean on the swung kick. The preceding pickup and the climb
        # after it are alternatives, so the vocal still has an opening.
        if hit == 3:
            head = pick(((0, hit), (0, hit), (1, hit), (hit, 5), (hit, 6),
                         (0, hit, 5), (0, hit, 6), (1, hit, 6), (hit, 7)))
        else:
            head = pick(((0, hit), (2, hit), (3, hit), (0, 3, hit),
                         (0, 5, hit), (2, 4, hit), (hit-2, hit),
                         (0, 2, hit), (1, 4, hit), (3, 5, hit), (4, hit)))
        end = pick((last, 11, 12, 13))
        if len(head) == 2 and end-head[-1] >= 5 and (end-head[-1] > 8 or pick((False, True))):
            call = (*head, pick((head[-1]+2, end-2)), end)
        else:
            call = (*head, end)
        echo = response[1]
        answer = pick(((0, echo), (2, echo), (3, echo), (0, 3, echo),
                       (1, 5, 9), (3, 6, 9), (0, echo, 10), (2, echo, echo+2),
                       (3, echo, 10), (2, 5, 8), (0, 5, 9)))
        close = pick(((0, 3, 7), (1, 6), (2, 5, 8), (0, echo), (3, 7, 10)))
    else:
        # Play through the downbeat, leaving a long space for the chord.
        # The second accent answers the held tone or leads into the next one.
        end = pick((hit+3, hit+4, 12, last))
        call = pick(((0, hit, end), (0, hit-2, hit, end), (2, hit, end),
                     (0, 3, hit, end), (0, hit, hit+2, end), (0, hit, end, 13)))
        echo = min(7, response[1]-4)
        answer = pick(((0, 4), (0, echo), (2, echo), (2, 6), (0, 2, 6), (0, 4, 7)))
        close = pick(((0, 4, 6), (2, 7), (0, 3, 6), (0, 5), (0, 8)))
    # Coincident accents are one gesture. Keep the syncopation itself
    # when two choices would have made a one-sixteenth stutter.
    starts = []
    for t in sorted(set(call)):
        if not starts or t-starts[-1] >= 2:
            starts.append(t)
    return tuple(starts), answer, close


def slot(bar):
    return (bar.i + 4 * (bar.role == "Loop B")) % 8


def develop_kicks(plan, bar, written, call, reply):
    """Repeat the opening syncopation, trading its answer between the two fours."""
    key = mode(plan)
    i = slot(bar)
    verse = bar.role == "Verse"
    seed = plan["rhythm"]["seed"]
    # Choose once for the whole phrase. Either the call carries through
    # beat three or the response picks up its missing accent. Reverse the
    # exchange on a return, including the second eight of a long verse.
    shape = random.Random(seed ^ 0x729D).randrange(6)
    cycle = bar.visit + bar.i // 8 + int(verse)
    short = bool((shape + cycle) % 2)
    rest = (3, 5, 7)[(shape // 2 + cycle) % 3]
    cue = call[1]
    echo = min(14, cue + 8)
    # Lift the answer from the other half of the original figure. When
    # both feet hit the same subdivision, answer on a straight eighth.
    catch = call[2] if key == "push" else next((s for s in reply if 2 <= s <= 7), call[-1] - 8)
    if catch == cue or catch not in (2, 3, 5, 6, 7):
        catch = 2 if cue == 6 else 6
    head = (0, cue)

    if i < 2:
        if verse:
            if i == 1 and key != "late":
                if written[-1] >= 9:
                    return 0, written[-1]
                if rest == 3:
                    return 0, echo
                if bar.visit and not short:
                    return 0, catch
                return (0,)
            return written
        if key == "push" and short:
            # Hand the second half of the double to the answering bar.
            return (0, cue, written[-1]) if not i else (0, catch, written[-1])
        if not i and key == "float" and len(written) == 3 and short and written[-1] >= 11:
            # Feather one stroke after the clap. Keep the original landing
            # and the full bar of air over the answering bass note.
            return 0, cue, written[-1] - 2, written[-1]
        if not i and key == "late" and short:
            # Set up the delayed re-entry with a straight eighth when
            # the call already leans on a swung sixteenth.
            return 0, cue, 10 if cue % 2 else reply[1]
        if not i and not key and short:
            return (*head, *(s for s in written[2:] if s >= 9))
        return written

    if i in (2, 6):
        if verse and not bar.visit and bar.i < 4:
            return written
        if bar.final_hook and written[-1] == 14:
            return 0, cue, 14
        if key == "push":
            # A double is a single bass gesture. Keep the two strokes
            # close on either side of the clap, without an octave jump.
            if len(written) == 3 and written[1] < 8:
                return 0, cue, min(cue + 3, catch)
            if len(written) > 1 and written[-1] >= 9:
                return written
            return head if not verse else written
        if verse:
            if key == "late" and len(written) > 1:
                # The isolated second foot carries the octave answer.
                return written
            if (i == 2) != short:
                return head if rest != 5 else (0, catch)
            return written if len(written) == 2 and written[-1] >= 9 else (0,)
        if i == 2:
            if not short and rest == 3:
                return 0, echo
            return head if short or rest == 5 else (0, cue, echo)
        # Bring back the missing half of bar three. On a sparse call
        # use the other player's offbeat instead of a second double.
        if short and rest != 7:
            return 0, cue, echo
        return head if rest != 7 else (0, catch)

    if i == 4:
        if bar.final_hook:
            return head
        if verse:
            return (0, catch) if rest == 7 else head
        if len(written) > 1 and written[-1] >= 9 and (key == "late" or rest == 5):
            return 0, written[-1]
        return (0,)

    # Bars four, six and eight already have a bass pickup writer. Leave
    # its landing alone, alternating a light anticipation and a long rest
    # before it. Preserve the opening verse stop and the cut into a lyric.
    if verse and not bar.visit and bar.i < 4:
        return written
    if verse and not bar.visit and i == 5:
        return (0, *written[1:])
    tail = tuple(s for s in written if s >= 9)
    if i == rest or verse and (i != 3 or not short):
        return (0, *tail)
    # Between the answer and the returning cue, lean on an eighth on
    # the opposite beat instead of repeating the same pickup three times.
    accent = {3: catch, 5: 6 if catch < 5 else 2, 7: cue}[i]
    return (0, accent, *tail)


def feet(plan, bar):
    seed = plan["rhythm"]["seed"]
    key = mode(plan)
    a, b = pair(key, seed)
    i = slot(bar)
    turn = (seed // 13 + bar.visit + bar.i // 8) % 3
    pickup = (10, 11, 13)[turn]
    if bar.role == "Verse":
        # Start on the floor under the first lyric. Later, answer a bar early,
        # then suspend the downbeat for a bar without losing the snare.
        if not bar.visit and bar.i < 4:
            return ((0, a[1]), (0,), (0, a[1]), (0, pickup))[i]
        accents = ((0, a[1]), (0, pickup), a, (0, 6, 9),
                   a[:2], b, (0, a[1], 11), (0,))
        if bar.visit and i in (1, 5):
            return (3, pickup) if key != "push" else (0, 3, 6, pickup)
    elif bar.role == "Pre-Hook":
        return (0,) if not bar.last else ()
    elif bar.role in ("Intro", "Bridge", "Outro"):
        return (0,) if i % 2 == 0 else (0, pickup)
    else:
        accents = (a, b, a[:2], (0, a[1], pickup),
                   (0, a[1], 10) if key != "late" else (0, 11),
                   (0, 7, 10) if key != "float" else (0, pickup),
                   a, (0, 6) if key != "push" else (0, 3, 6))
        if i == 4 and bar.visit and not bar.final_hook:
            return (a[1],)
        if bar.final_hook and i in (2, 6):
            return (*[s for s in a if s <= 12], 14)
    steps = accents[i]
    if plan.get("take") == "Space" or plan["energy"] < .72:
        return steps[:2]
    if plan.get("take") == "Bounce" and i in (2, 4, 6):
        return (*[s for s in steps if s <= 12], 14)
    if plan.get("density") == "open":
        return steps[:3]
    return steps


def hands(plan, bar, hits):
    """Keep the backbeat and drummer's fills. Write the hat as an independent line."""
    key = mode(plan)
    i = slot(bar)
    verse = bar.role == "Verse"
    if bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B"):
        return hits
    if i == 4 and bar.visit and not bar.final_hook and not verse:
        return [h for h in hits if h[1] not in ("hat", "openhat") or h[0] >= 8]
    seed = plan["rhythm"]["seed"]
    accent = pair(key, seed)[0][1]
    odd = (i + bar.visit + seed // 17) % 2
    # On alternate phrases move the accent to the other side of the snare.
    off = 8 if (i // 4 + bar.visit) % 2 else 0
    if key == "push":
        weak = (2, 6, 10, 14) if odd else (2, 6, 10)
        extra = off + (3 if odd else 5)
    elif key == "swing":
        weak = (2, 6, 10, 14) if odd else (2, 6, 14)
        extra = off + (1 if odd else 7)
    elif key == "late":
        weak = (6, 10) if odd else (2, 14)
        extra = off + 5
    else:
        weak = (6, 14) if odd else (2, 10)
        extra = off + 7
    sparse = (verse and bar.i < 4 or plan["energy"] < .8 or plan.get("take") == "Space")
    out = []
    for t, name, vel in hits:
        if name in ("snare", "clap") and vel > 68 and verse:
            # A rim in the exposed verse. Bring the snare back as the
            # accompaniment fills out. The attack stays on the same clock.
            if (key == "late" and not bar.visit or key == "swing" and bar.i < 4):
                name, vel = "rim", round(.82*vel)
        if name not in ("hat", "openhat") or (t >= 14 and i % 4 == 3) or abs(round(t)-t) > .24:
            out.append((t, name, vel))
        elif not round(t) % 4 or round(t) in weak and not sparse:
            if round(t) in (accent, accent+8):
                vel += 11
            elif round(t) % 4:
                vel -= 6
            if round(t) == 6+off and i in (2, 5) and not sparse and key in ("late", "swing"):
                name = "openhat"
            out.append((t, name, vel))
    if (not sparse and (key == "push" or i in (2, 6) or bar.final_hook and i % 2)
            and plan["rhythm"]["fills"] not in ("off", "less")
            and not any(abs(t-extra) < .8 for t, _, _ in out)):
        out.append((extra, "hat", 46 if key != "push" else 55))
    # A distinct hand pattern on the return, between the kick and the snare.
    if (verse and bar.visit and i < 4 and key in ("push", "late")
            and not sparse and plan["rhythm"]["fills"] not in ("off", "less")):
        tick = 11 if key == "late" else 9
        if not any(abs(t-tick) < .8 for t, _, _ in out):
            out.append((tick, "rim", 59 if i % 2 else 45))
    return out


def gate(key, bar, j):
    """Give the 808 its own articulation. Pull up short before a sung response."""
    if key == "float":
        return (.96, 13.5) if not j else (.83, 6.)
    if key == "late":
        return (.93, 11.) if slot(bar) % 2 or j else (.64, 3.25)
    if key == "push":
        return (.58, 3.) if j or slot(bar) % 4 != 3 else (.89, 8.)
    return (.77, 5.5) if not j else (.65, 3.8)


def _sung_call(key, hit, seed):
    """Build a pickup and a sustained vowel around the kit's second kick."""
    pick = random.Random(seed ^ 0xA51E).choice
    if key == "late":
        # Let the bass start alone. Sometimes sing a short approach to the
        # syncopation, sometimes let it open the line without a pickup.
        lead = pick((1.5, 2, 3, 4))
        reach = pick((3, 4, 5, 6))
        return pick(((hit-lead, hit, hit+reach), (hit, hit+1.5, hit+reach),
                     (hit, hit+2, hit+max(4, reach)), (hit, hit+3, hit+5),
                     (hit-lead, hit, hit+2)))
    # For the floating groove an early, long tone is usually the anchor.
    # Sing through the clap or sustain the pickup across the bar line.
    first = pick((0, 0, 2, hit-2))
    end = pick((8, 9, 10, 11, 12))
    return pick(((first, hit, max(hit+1.5, end)), (0, hit, hit+2),
                 (hit-3, hit, hit+3), (0, hit-1.5, hit), (first, hit, hit+4)))


def _gestures(key, hit, rng, *, call_seed=None):
    """Start times in a bar. Connect the notes within a breath."""
    pick = rng.choice
    if key == "float":
        call = pick(((0, hit, hit+1.5), (2, hit, hit+1.5), (hit-2, hit, hit+4),
                     (0, hit-1.5, hit), (hit, hit+2, hit+3.5)))
        answer = pick(((3, 5), (0, 3), (5, 7)))
        lift = (2, 6, 8, 9.5)
    elif key == "push":
        call = pick(((hit, hit+3, hit+6, hit+7.5), (0, hit, hit+2, hit+6),
                     (hit, hit+1.5, hit+3, hit+7), (hit, 6, 8, 10),
                     (0, hit, 8, 9.5)))
        answer = pick(((0, 3, 5), (2, 5, 6.5), (4, 7)))
        lift = (0, 3, 6, 10)
    elif key == "swing":
        call = pick(((hit-1, hit, hit+3), (0, hit, hit+2), (hit, hit+2, hit+4),
                     (hit-2, hit, hit+1)))
        answer = pick(((2, 3, 6), (1, 4, 7), (4, 6)))
        lift = (1, 4, 5, 8)
    else:
        call = pick(((hit, hit+3, hit+5), (hit, hit+1.5, hit+5),
                     (hit-1.5, hit, hit+4), (hit, 9, 11)))
        answer = pick(((0, 1.5, 4), (0, 2), (2, 4)))
        lift = (4, 8, 10, 12)
    if call_seed is not None:
        call = _sung_call(key, hit, call_seed)
    # Let the high point spill into a long, exposed vowel. Shorten the
    # returning question, then sing the cadence on the way back down.
    repeat = pick((call, call, call[1:], tuple(t+1 for t in call)))
    cadence = pick(((0, 3, 4.5, 6), (4, 6, 7.5, 9), (2, 5), (6, 8, 10)))
    resolution = pick(((0, 2, 3.5, 5), (2, 5, 6.5, 8), (0, 4), (3, 4.5, 6)))
    return (call, answer, repeat, cadence, lift, (pick((0, 2, 4)),), call[:2], resolution)


def topline(plan):
    from . import songcraft
    from .singing import _neighbor
    key = mode(plan)
    seed = plan["vocal_hook"].get("seed", plan["seed"])
    rng = random.Random(seed ^ 0x348D)
    hit = pair(key, plan["rap"]["seed"])[0][1]
    develop = (key in ("late", "float") and plan["vocal_hook"]["mode"] == "refrain"
               and songcraft.supported(plan) and plan.get("density") != "original")
    timing = _gestures(key, hit, rng, call_seed=seed if develop else None)
    scale = phrases.pitches(plan["root"], plan["scale"])
    pcs = phrases.harmony(plan["chords"], plan["loop_bars"])
    home = rng.choice((64, 66, 67, 69))
    sign = rng.choice((-1, 1))
    call = rng.choice(((2, 1, 0), (0, 1, 0), (-2, -1, 0), (1, -1, 0)))
    if key == "push":
        call = rng.choice(((2, 2, 1, 0), (0, 0, 1, 0), (-1, 1, 2, 0)))
    answer = rng.choice(((2, 1, 0), (0, -1, 0), (-2, 1, 0)))
    run = rng.choice(((-1, 1, 2, 0), (2, 1, -1, 0), (-2, -1, 1, 0)))
    shapes = (call, answer, call, run, (-2, 0, 1, 0), (0,),
              (call[0] or -1, 0), tuple(-d for d in run))
    arc = rng.choice(((0, -2, 0, 2, 4, 2, 0, -1), (0, 2, 0, -3, 2, 4, 1, 0),
                      (0, -3, 0, -2, -4, -2, 2, 0)))
    out = []
    for i, chord in enumerate(pcs):
        chord = chord or {plan["root"]}
        anchor = phrases.nearest(home+arc[i], chord, 62, 71)
        starts = timing[i]
        shape = shapes[i][-len(starts):]
        for j, t in enumerate(starts):
            last = j == len(starts)-1
            release = {"float": 5.8, "push": 2.7, "swing": 3.8, "late": 6.4}[key]
            duration = (min(15-t, 8 if i in (5, 7) else release)
                        if last else starts[j+1]-t)
            pitch = _neighbor(scale, anchor, sign*shape[j]) if shape[j] else anchor
            if not last and duration >= 3 and pitch % 12 not in chord:
                pitch = phrases.nearest(pitch, chord - {anchor % 12} or chord, 60, 74)
            if not 59 <= pitch <= 75:
                pitch = phrases.nearest(pitch, {n % 12 for n in scale}, 59, 75)
            # A repeated pitch before a syncopation is articulated separately.
            if key == "push" and not last and j == 0:
                duration *= .61
            vel = (91 if t == hit or last else 84 if j == 0 else 74) + rng.randint(-3, 3)
            out.append((16*i+t, round(duration, 4), pitch, vel))
    if key in ("float", "late"):
        from . import vocal_takes
        return vocal_takes.breathe(plan, out, pcs, vary=develop)
    return out


def fragments(plan, bar, notes, chord):
    """Use the actual tune as the sample source, thinning the first verse."""
    key = mode(plan)
    if bar.role == "Verse" and not bar.visit and bar.i < 4 and bar.size > 4:
        return []
    hit = pair(key, plan["rap"]["seed"])[0][1]
    times = {"float": (hit+2, 12), "push": (hit+4, hit+7, hit+9),
             "swing": (7, 10, 11), "late": (10, 13)}[key]
    if (bar.phrase + bar.visit) % 2:
        times = times[-2:]
    start, end = notes[0][2], notes[-1][2]
    target = phrases.nearest(end, chord, 60, 73)
    return [(t, 1.85 if t == times[-1] else .78, target if t == times[-1] else start,
             82 if t == times[-1] else 71, "cut") for t in times]


def verse_answer(plan, bar, notes, chord, lead):
    """Develop one hook syllable into a sung answer in the instrumental rests."""
    quote = fragments(plan, bar, notes, chord)
    if not quote or bar.size < 8 or not chord:
        return quote

    # The first answer establishes the sound of the cut. Later verses start
    # with a held answer and leave an entire phrase to the rapper.
    if not bar.visit and bar.phrase == 1 and not bar.last:
        return quote
    if bar.visit and bar.size >= 12 and bar.phrase == 1:
        return []
    key = mode(plan)
    accent, response = pair(key, plan["rap"]["seed"])
    call = accent[1]
    stop = min(15.25, bar.cut-.35)
    # Keep the last syllable clear of guitar pickups and the next downbeat.
    # Try accents from the actual two-bar pattern before a square fallback.
    short = key in ("push", "swing")
    width = 4.25 if short else 6.5
    openings = [response[-1], call+2, 8, 10, 12, 6] if bar.visit else [call+2, 8, 10, 12, 6]
    def room(t):
        end = stop
        for s, d, *_ in lead:
            if s < t < s+d+.28:
                return 0.
            if s >= t:
                end = min(end, s-.35)
        return min(width, max(0., end-t))
    start = max(openings, key=lambda t: room(t) - .16*openings.index(t))
    space = room(start)
    if space < 1.95:
        return []

    # A later pickup revisits the initial slice on the answering accent.
    # Avoid a second identical chopped note just before the verse turns.
    if bar.visit and bar.phrase % 4 == 2:
        t = start+min(2, int(space-1.75))
        return [(t, min(2.45, start+space-t), quote[-1][2], 75, "cut")]

    last = notes[-1][2]
    target = phrases.nearest(last - (3 if bar.visit and bar.phrase % 2 == 0 else 0),
                             chord, 60, 72)
    peak = min(82, max(68, round(notes[-1][3]*.86)))
    if space < 3.75 or (not bar.visit and bar.phrase % 4 == 2):
        return [(start, min(space, 4.65), target, peak, "lead")]

    # Sing the last step of the tune into a chord tone. Repeated pitches
    # become a lower neighbour on the return. One breath spans both notes.
    scale = phrases.pitches(plan["root"], plan["scale"])
    sign = 1 if notes[0][2] > last or (notes[0][2] == last and not bar.visit) else -1
    approach = [m for m in scale if 59 <= m <= 74 and 0 < (m-target)*sign <= 3]
    if not approach:
        return [(start, space, target, peak, "lead")]
    pickup = 1 if short else 1.5 if space < 5.5 else 2
    return [(start, pickup, min(approach, key=lambda m: abs(m-target)), peak-10, "lead"),
            (start+pickup, space-pickup, target, peak, "lead")]


def verse_line(plan, bar, source, pcs):
    """Trade a clipped piece of the hook with the MC on a different beat each phrase."""
    key = mode(plan)
    i = slot(bar)
    entry = {"float": (3, 6), "late": (2, 7), "swing": (1, 6), "push": (2, 5)}[key]
    later = bar.i >= 8
    if later and i == 6:
        # The chord player rests here. Quote the opening interval in the
        # clear, then let the singer pick up the end of the line.
        idea = [n for n in plan["melody"] if n[0] < 16][:3]
        if idea:
            first = phrases.nearest(idea[0][2], pcs, 56, 76)
            scale = {k % 12 for k in phrases.pitches(plan["root"], plan["scale"])}
            return [(t, min(d, 4.5), phrases.nearest(first + m - idea[0][2], scale), round(.84*v))
                    for t,d,m,v in idea]
    if i not in entry and not (bar.visit and i == 4):
        return []
    excerpt = source[:2] if i == entry[0] else source[-2:]
    start = (6 if key != "late" else 8) if i == entry[0] else 0
    if later and i == entry[0]:
        start = 2
    return [(start+t-excerpt[0][0], min(d, 3.6), phrases.nearest(m, pcs, 55, 81),
             round(v*.77)) for t,d,m,v in excerpt if start+t-excerpt[0][0] < 14]


def voice(key, index):
    """A consistent lead colour with matching consonants from the vocal bank."""
    tones, singer = {
        "float": (("air", "round", "open", "air"), "f5"),
        "push": (("alto", "soft", "alto", "alto"), "f3"),
        "late": (("soft", "soft", "hush", "soft"), "f8"),
        "swing": (("open", "round", "eh", "hush"), "f5"),
    }[key]
    return tones[index % 4], singer


def throw_kind(key, slot):
    if key in ("float", "late") and slot % 4 == 0:
        return "reverse"
    if slot % 4 == (2 if key == "push" else 1):
        return "echo"


def throw(out, y, pos, key, sr, step, slot):
    """Print a short send from this audible phrase only. No second song-length buffer."""
    import numpy as np
    from . import texture

    # Retrigger a dark, octave-down end syllable into an empty space. On
    # floating phrases lead into the attack with the singer's own reversed tail.
    kind = throw_kind(key, slot)
    if not kind:
        return
    reverse = kind == "reverse"
    size = min(len(y), round(sr*step*(3 if reverse else 1.7)))
    if size < .065*sr:
        return
    x = texture._filter(y[-size:], sr, min(.4*sr, 2450), "lowpass")
    if key != "swing":
        slow = np.empty(2*size-1, dtype=np.float32)
        slow[::2] = x
        slow[1::2] = .5*(x[1:]+x[:-1])
        x = slow
    x = texture._filter(x, sr, 155, "highpass")
    if reverse:
        x = x[::-1] * np.linspace(0., 1., len(x), dtype=np.float32)
        start = pos - len(x)
        if start < 0:
            return
    else:
        start = pos + len(y) - size + round(step*sr*(2 if key == "swing" else 3))
    fade = min(len(x)//3, round(.032*sr))
    ramp = np.linspace(0., 1., fade, dtype=np.float32)
    x[:fade] *= ramp
    x[-fade:] *= ramp[::-1]
    for channel in (0, 1):
        side = (slot//4 + channel) % 2
        offset = start + side*round(.027*sr)
        n = min(len(x), len(out)-offset)
        if n > 0:
            out[offset:offset+n, channel] += x[:n] * (.24 if side else .43)
