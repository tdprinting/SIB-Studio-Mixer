"""Write a two-singer hook and trade its phrases across an arrangement."""
import random

from . import phrases, vocal_phrasing


def _landing(target, chord, reply):
    low, high = (60, 67) if reply else (65, 72)
    return min((k for k in range(58, 76) if k%12 in chord),
               key=lambda k: (max(0, low-k, k-high), abs(k-target)))


def _slow_call(cue, seed, shape, grace):
    """A pickup into the kick, or a longer vowel that turns on the kick."""
    pick = random.Random(seed ^ 0xD531).choice
    if cue == 3:
        pickup, beat = pick(((0., 3.), (1., 3.), (3., 5.), (3., 6.), (3., 7.)))
    else:
        # Sometimes sing across the syncopation instead of striking it.
        beat = pick((cue, cue, cue-2, cue-3))
        pickup = pick([x for x in (0., 1., 2., 3., 4.) if 2 <= beat-x <= 5])
    holds = [d for d in (2., 2.5, 3., 3.5, 4., 4.5) if beat+d+grace*(len(shape)-2) <= 11.75]
    held = cue-beat if cue > beat else pick(holds)
    # After a late run let the first voice ring into beat four and give
    # the reply a little more room to breathe on the other side of the bar.
    reply = pick((2., 3., 4.) if beat+held >= 9 else (0., 1., 2., 3.))
    return pickup, beat, held, reply


def _held_syllables(line, chord):
    """Leave quick suspensions; support exposed vowels over the bassist's chord tones."""
    for i, (t, d, m, v) in enumerate(line[:-1]):
        if d < 2. or m % 12 in chord or (m-1) % 12 not in chord:
            continue
        dest = line[i+1][2]
        before = line[i-1][2] if i else None
        # A fourth over the third can work in a short slur but can beat
        # against an offbeat bass answer for nearly a second at this tempo.
        choices = [n for n in range(max(58, m-3), min(75, m+3)+1)
                   if n % 12 in chord and n != before and (dest-n)*(dest-m) > 0
                   and abs(dest-n) <= max(5, abs(dest-m))
                   and (before is None or abs(n-before) <= max(5, abs(m-before)))]
        if choices:
            line[i] = (t, d, min(choices, key=lambda n: (abs(m-n), abs(dest-n))), v)
    return line


def write(plan):
    """A two-bar conversation. Keep one rhythmic identity across chord changes."""
    from .singing import _neighbor
    rng = random.Random(plan["seed"] ^ 0x66D3)
    scale = phrases.pitches(plan["root"], plan["scale"])
    chords = phrases.harmony(plan["chords"], plan["loop_bars"])
    high = rng.choice((67, 68, 69, 70))
    low = high - rng.choice((5, 6, 7))
    pickup, beat, reply = rng.choice(((2., 5., 2.), (0., 3., 4.), (3., 6., 0.),
                                      (1., 4., 3.), (2., 6., 1.)))
    shape = rng.choice(((2, 1, 0), (1, 2, 1, 0), (-1, 1, 0), (0, -1, 0)))
    # Give the second singer a rhythmic identity independent of the lead's
    # contour and velocity stream. Reuse that timing on the second exchange.
    timing = random.Random(plan["seed"] ^ 0x4782)
    answer_hold = timing.choice((1.5, 2., 2.45, 3.25, 4.))
    answer_shape = timing.choice(((1, 0), (0, -1, 0), (-2, -1, 0), (-1, 0), (-1, 1, 0)))
    cadence_hold = timing.choice((2.25, 3., 3.6, 4., 4.5))
    cadence_start = timing.choice((0., 1., 2., 3., 4.))
    # An answer moves in the opposite direction, with a longer first note.
    sign = 1 if shape[-2] > 0 else -1
    grace = min(1.65, max(.56, plan["bpm"]*.0083))
    call_hold = 3.25
    cue = plan["vocal_hook"].get("duet_cue")
    if cue in (3, 6, 7):
        pickup, beat, call_hold, reply = _slow_call(cue, plan["seed"], shape, grace)
    out = []
    for i, chord in enumerate(chords):
        slot = i % 8
        chord = chord or {m % 12 for m in scale}
        t = beat
        motif = shape
        held, stop = call_hold, 14.5
        center = high
        if slot % 2:
            center = low
            t = reply
            motif = tuple(sign*k for k in answer_shape)
            held = answer_hold
            stop = 10.5
            if slot == 5:
                t = reply + 1.
                motif = (-sign, 0, sign, 0)
                stop = 13.5
            elif slot in (3, 7):
                t = cadence_start if slot == 3 else (2. if cadence_start == 0. else 0.)
                held = cadence_hold
                motif = ((-2*sign, -sign, 0) if slot == 3 else
                         (sign, 2*sign, sign, -sign, 0))
                stop = 13.5 if slot == 3 else 14.7
        elif slot == 6:
            motif = (0, sign, 2*sign, sign, 0)
            t, held, stop = 1., 2.8, 14.
        elif slot == 2:
            t = pickup
            stop = 11.
        anchor = _landing(center, chord, i%2)
        def pitch(degree):
            if degree == 0:
                return anchor
            # Turn down at the top of a singer's range rather than clipping the run.
            m = _neighbor(scale, anchor, degree)
            return m if 58 <= m <= 75 else _neighbor(scale, anchor, -degree)
        line = []
        if slot in (0, 4):
            # A separate syllable before the slurred notes makes the call identifiable.
            line.append((16*i+pickup, round((beat-pickup)*.67, 5), pitch(shape[0]-sign), 75))
        lengths = [held] + [grace]*(len(motif)-2)
        # Even at double time reserve enough of the landing for the duet.
        lengths.append(max(2.5, stop-t-sum(lengths)))
        for j, (degree, d) in enumerate(zip(motif, lengths)):
            velocity = 93 if j == 0 else 87 if j == len(motif)-1 else 77
            line.append((round(16*i+t, 5), round(d, 5), pitch(degree), velocity+rng.randrange(-3, 4)))
            t += d
        out.extend(_held_syllables(line, chord) if cue is not None else line)
    return out


def arrange(plan, bar, notes, chord, melody):
    """Trade the hook, leaving the verses to the artist. All times are sixteenths."""
    from .singing import _neighbor, _harmony
    from . import flow
    if bar.role == "Intro" and bar.i < bar.size-2:
        return []
    if bar.role == "Pre-Hook" and bar.i < bar.size-2:
        return []
    if bar.cut < 1:
        return []
    slot = (bar.i + (4 if bar.role == "Loop B" else 0)) % 8
    if bar.role == "Verse":
        # Leave four bars clear, then use fragments of the earlier voices as fills.
        if bar.i % 4 != 3 or (bar.i == 3 and bar.size > 4):
            return []
        if flow.mode(plan):
            return flow.fragments(plan, bar, notes, chord)
        target = _landing(notes[-1][2], chord, True)
        if (bar.i//4 + bar.visit) % 2:
            return [(10., 1.65, target, 84, "cut"), (13., 1.15, target, 72, "cut")]
        other = phrases.nearest(target+4, chord, 60, 74)
        return [(6., 2.2, other, 79, "cut"), (10., 1., target, 70, "cut"),
                (11., 2.15, target, 86, "cut")]
    is_hook = bar.role in ("Hook", "Loop", "Loop A", "Loop B")
    if is_hook and slot == 5 and not bar.final_hook:
        if flow.mode(plan):
            return flow.fragments(plan, bar, notes, chord)
        m = _landing(notes[-1][2], chord, False)
        return [(4., 1.7, m, 83, "cut"), (7., .85, m, 69, "cut"), (8., 2.8, m, 93, "cut")]
    if bar.role == "Hook" and bar.visit and not bar.final_hook and slot == 2:
        return []
    reply = bool(slot % 2)
    if bar.role == "Bridge":
        reply = not reply
    voice = "reply" if reply else "lead"
    notes = vocal_phrasing.ending(plan, bar, notes)
    # Select one transposition for the whole line, including the ornamental notes.
    scale = phrases.pitches(plan["root"], plan["scale"])
    end = notes[-1][2]
    dest = _landing(end, chord, reply)
    delta = min(range(-8, 9), key=lambda k: abs(_neighbor(scale, end, k)-dest))
    if bar.role == "Bridge" and slot % 4 == 0:
        notes = [(1., 12.5, end, 79)]
    if bar.role == "Hook" and bar.visit and not bar.final_hook and slot == 1:
        # Answer the second call late. Leave the downbeat to the kick.
        shift = min(3., 14.-sum(notes[-1][:2]))
        notes = [(t+shift, d, m, v) for t,d,m,v in notes]
    if bar.role == "Outro":
        if bar.last:
            notes = [(1., 8., end, 73)]
        elif slot % 4 == 2:
            return []
    result = []
    for i, (t, d, m, v) in enumerate(notes):
        if i == len(notes)-1:
            m = dest
        elif delta:
            m = _neighbor(scale, m, delta)
        gain = .81 if bar.role in ("Intro", "Outro") else 1.
        if any(abs(t-a) < .45 for a,*_ in melody):
            gain *= .92
        result.append((t, d, m, round(gain*v), voice))
    # The two soloists meet on the final hook. The answer begins on the
    # sustained part of the call so that it leads into the next measure.
    t, d, m, v, _ = result[-1]
    if bar.final_hook and slot in (0, 4) and d >= 2.4:
        below = _harmony(m, chord, False)
        if below is not None:
            result.append((t+.55, d-.55, below, round(v*.77), "reply"))
            return result
    if d >= 2.4 and ((is_hook and (slot % 4 == 3 or bar.final_hook))
                     or (bar.role == "Bridge" and slot % 2)):
        sides = (True, False) if bar.final_hook and bar.last else (reply,)
        for above in sides:
            k = _harmony(m, chord, above)
            if k is not None:
                result.append((t, d*.95, k, round(v*.61), "high" if above else "low"))
    return result
