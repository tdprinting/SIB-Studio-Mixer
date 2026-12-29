"""Short melodic sentences, written on the actual chord voicings (steps are sixteenths)."""
from __future__ import annotations

import random

from . import theory as T
from .drums import apply_swing

# Different rhythmic vocabularies for the call and the response. Choose their
# pitches independently. A sustained answer makes the silence after it audible.
RHYTHMS = {
    "country":       (((0, 4, 6, 8, 14), (2, 4, 8, 10, 12), (0, 2, 4, 10)), ((0, 4, 8), (2, 6, 8), (0, 2, 4, 8))),
    "trap":          (((0, 3, 6, 10), (0, 2, 3, 8, 11), (2, 6, 8, 14)), ((0, 3, 8), (2, 4, 7, 8))),
    "melodic_trap":  (((0, 2, 6, 8, 12), (2, 4, 6, 10, 12), (0, 6, 8, 14)), ((0, 4, 6), (0, 2, 6, 8))),
    "rage":          (((0, 3, 6, 8, 11, 14), (0, 4, 7, 8, 12)), ((0, 3, 6, 8), (0, 4, 6, 11))),
    "drill":         (((0, 6, 8, 11), (0, 3, 6, 10, 14), (2, 3, 8, 14)), ((0, 2, 6), (0, 6, 10))),
    "detroit":       (((0, 2, 3, 6, 11, 14), (0, 3, 5, 6, 10)), ((0, 3, 6, 7, 10), (0, 2, 6, 8))),
    "pluggnb":       (((0, 3, 6, 10), (2, 6, 8, 11, 14)), ((0, 4, 7, 8), (0, 6, 9))),
    "boombap":       (((0, 3, 6, 10), (2, 4, 7, 10, 12), (0, 6, 10, 13)), ((0, 4, 6), (2, 6, 9))),
    "lofi":          (((2, 6, 10), (0, 6, 8, 12), (0, 4, 10)), ((0, 6), (2, 4, 8))),
    "rnb":           (((0, 3, 6, 12), (2, 6, 9, 10, 14), (0, 6, 10, 11)), ((0, 4, 6), (2, 6, 8))),
    "westcoast":     (((0, 6, 8, 14), (2, 6, 12)), ((0, 6), (0, 4, 8))),
    "phonk":         (((0, 3, 6, 10, 12), (0, 2, 6, 8, 11, 14)), ((0, 3, 6, 8), (2, 6, 10))),
    "afro":          (((0, 3, 6, 10, 14), (2, 5, 8, 11, 14), (3, 6, 10, 12)), ((0, 3, 6), (2, 5, 8))),
    "latin_trap":    (((0, 3, 6, 10, 12), (2, 6, 8, 11)), ((0, 3, 6), (0, 6, 10))),
    "jersey":        (((0, 4, 7, 10, 14), (0, 3, 6, 8, 12)), ((0, 4, 8, 10), (0, 3, 6))),
    "pop":           (((0, 4, 6, 8, 12), (2, 4, 8, 11, 12), (0, 3, 6, 8, 14)), ((0, 4, 8), (0, 2, 6, 8))),
}

# Direction in scale steps, relative to the starting pitch. The same cell
# can outline very different intervals over major, minor and suspended chords.
CONTOURS = ((0, 2, 1, 0, -1, 1), (0, 0, 3, 2, 1, 2), (0, -2, -1, 1, 0, -1),
            (0, 1, 2, 4, 3, 2), (0, -1, -3, -2, 0, -1), (0, 3, 2, 1, 2, 0),
            (0, 1, -1, -2, 0, 1), (0, -1, 1, 2, 1, 3))


def nearest(target, pcs, low=48, high=93):
    choices = [n for n in range(low, high + 1) if n % 12 in pcs]
    if not choices and pcs and high-low < 11:
        # A single hand-written chord tone can fall just outside a singer's
        # preferred register. Widen the search by the fewest semitones.
        choices = [n for n in range(max(0, low-6), min(127, high+6)+1) if n % 12 in pcs]
        return min(choices, key=lambda n: (max(0, low-n, n-high), abs(n-target)))
    return min(choices, key=lambda n: abs(n-target))


def sung_pickup(pitch, dest, previous, chord):
    """Find a chord tone in the same direction without repeating the previous syllable."""
    choices = [n for n in range(max(58, pitch-3), min(75, pitch+3)+1)
               if n % 12 in chord and n != previous and (dest-n)*(dest-pitch) > 0
               and abs(dest-n) <= max(5, abs(dest-pitch))
               and (previous is None or abs(n-previous) <= max(5, abs(pitch-previous)))]
    return min(choices, key=lambda n: (abs(pitch-n), abs(dest-n)), default=pitch)


def pitches(root, scale):
    pcs = set(T.scale_notes(root, scale))
    return [m for m in range(128) if m % 12 in pcs]


def harmony(chords, bars):
    result = [set() for _ in range(bars)]
    for t, _, m, _ in chords:
        result[int(t // 16) % bars].add(m % 12)
    return result


def refit_bar(notes, bar, chord):
    """Retune a written response to one new chord without rewriting its rhythm."""
    result = []
    for t, d, m, v in notes:
        # Leave short passing tones in place. A held note or an accented
        # landing should agree with the new chord in the same register.
        if int(t//16) == bar and m % 12 not in chord and (d >= 3 or abs(t-4*round(t/4)) < .18):
            previous = result[-1][2] if result else m
            choices = [n for n in range(max(24, m-6), min(108, m+6)+1) if n % 12 in chord]
            if choices:
                m = min(choices, key=lambda n: abs(n-m) + .24*abs(n-previous)
                        + 1.25*(n == previous and m != previous))
        result.append((t, d, m, v))
    return result


def _voice(targets, rhythm, chord, scale, previous, *, sung=False, land=False, max_passing=None):
    """Find a smooth path through a whole bar. Short weak notes can pass
    between chord tones. Resolve those by step and recover after a leap."""
    pool = [n for n in scale if 60 <= n <= 81]
    costs = {previous: (0., ())}
    if max_passing is None:
        max_passing = 4 if sung else 3
    for i, (want, onset) in enumerate(zip(targets, rhythm)):
        accent = not i or onset % 4 == 0 or i == len(rhythm)-1 or rhythm[i+1] - onset > max_passing
        options = [n for n in pool if not accent or n % 12 in chord]
        if not options:
            # The user can play a chromatic chord in the piano roll.
            options = [n for n in range(60, 82) if n % 12 in chord] or pool
        if land and i==len(targets)-1:
            options = [want]
        new = {}
        for n in options:
            def cost(item):
                last, (score, path) = item
                step = n - last
                dist = abs(step)
                score += .86 * abs(n-want) + .09 * dist + 1.4 * max(0, dist-5)
                if not i:
                    score += .46 * max(0, dist-3)
                if sung:
                    # Favor a singable link into and out of a leap, including
                    # across the bar line. A weak passing note resolves by step.
                    score += .42*max(0,dist-2) + 1.65*max(0,dist-5)
                    if i and last%12 not in chord:
                        score += 2.6*max(0,dist-2)
                    if len(path)>=2 and abs(last-path[-2])>=4 and 0<dist<=2:
                        score -= 1.4 if (last-path[-2])*step<0 else .5
                if i:
                    score += .46 * abs(step - (want-targets[i-1]))
                    if not step:
                        score += (6.8 if sung else 1.4) if want != targets[i-1] else .25
                    if last % 12 not in chord:
                        score += 2 * max(0, dist-2) + 2 * (not step)
                if len(path) >= 2:
                    jump = last - path[-2]
                    score += 3 * (path[-2] == last == n)
                    if abs(jump) >= 5 and jump * step >= 0:
                        score += 1.6
                return score, path + (n,)
            new[n] = min(map(cost, costs.items()))
        costs = new
    return min(costs.values())[1]


def write(root, scale, chords, bars, rng, style, density, mood, pocket, learned=None, steps=None, motif=None):
    """Call, answer, recall and cadence. Longer takes develop the same cell."""
    full = pitches(root, scale)
    pcs = harmony(chords, bars)
    calls, answers = RHYTHMS[style]
    call, response = rng.choice(calls), rng.choice(answers)
    if motif is not None:
        from .variation import rhythm
        call, response = rhythm(call, response, T.STYLE_MELODY_PROFILES[style]["steps"], motif)
    if learned and rng.random() < .45:
        pattern = rng.choices(list(learned), weights=[max(.01, v) for v in learned.values()])[0]
        learned_call = tuple(i for i, c in enumerate(pattern[:15]) if c == "x")
        if 3 <= len(learned_call) <= 6:
            call = learned_call
    if density < .38 and len(call) >= 4:
        # Preserve the first syncopation of a slow phrase.
        call = call[:2] + call[3:]
    elif density > .6 and len(call) < 6:
        add = [i for i in T.STYLE_MELODY_PROFILES[style]["steps"] if i not in call and i > call[0]]
        if add:
            call = tuple(sorted((*call, rng.choice(add))))
    curve = list(rng.choice(CONTOURS))
    if motif is not None:
        # Retain the first interval while turning a later interval around,
        # or extend the line to one more scale degree at its high point.
        j = rng.randrange(2, len(call)) if len(call) > 2 else 1
        curve[j] = min(4, max(-4, curve[j]+rng.choice((-1,0,1))))
    if steps and rng.random() < .45:
        learned_step = T._sample_interval(rng, steps, 0)
        if learned_step is not None and 0 < abs(learned_step) <= 3:
            curve[1] = learned_step
    if mood in ("dark", "sad", "mysterious") and curve[1] > 0 and rng.random() < .68:
        curve = [-d for d in curve]
    home = full.index(nearest(rng.randint(67, 74), pcs[0]))
    question = rng.choice(((2, 1, 0, -1, 0), (-1, 0, 2, 1, 0), (3, 2, 0, 1, 2)))
    span = rng.choice((1, 2, -1))
    last = full[home]
    staccato = style in ("jersey", "detroit", "phonk")
    legato = style in ("rnb", "westcoast", "melodic_trap", "lofi", "pluggnb")
    out = []
    for b in range(bars):
        pos = b % 8
        timing = call if not b % 2 else response
        offsets = list(curve if not b % 2 else question)
        if pos == 2:
            offsets[len(timing)-1] += span
        elif pos in (3, 7):
            # Different answer rhythm, a longer destination note and air.
            timing = rng.choice(((0, 3, 6), (2, 6), (0, 4), (0, 2, 4, 6)))
            offsets = [span+1, span, 0, -1]
        elif pos == 5:
            timing = tuple(s+2 for s in timing if s < 10)
            offsets = [d+2 for d in offsets]
        elif pos == 6:
            # Sequence the head higher, with a shorter, inverted tail.
            timing = call[:3]
            offsets = [2, 2-curve[1], 2-curve[2]]
        targets = [full[home+d] for d in offsets[:len(timing)]]
        if pos in (3, 7):
            goal = nearest(full[home] - (2 if pos == 3 else 0), pcs[b])
            targets[-1] = goal
            targets[-2] = full[full.index(goal) + (1 if targets[0] >= goal else -1)]
        line = _voice(targets, timing, pcs[b], full, last)
        for i, (s, m) in enumerate(zip(timing, line)):
            end = (12 if pocket else 14) if b % 2 else 16
            gap = (timing[i+1] if i+1 < len(timing) else end) - s
            gate = .58 if staccato else .95 if legato else .83
            if s % 2:
                gate *= .83
            if b % 2 and i == len(line)-1:
                gate = .89
            ln = round(min(gap*gate, 7 if legato or b % 2 else 4.5, gap-(.45 if s%2 else 0)), 3)
            v = (95 if not i else 85 if not s % 4 else 76) + rng.randint(-3, 3)
            v += 4 * (m == max(line)) - 5 * (b % 2) - 3 * (i == len(line)-1)
            out.append((b*16+s, ln, m, v))
        last = line[-1]
    return out


def shape_answer(call, answer, chord):
    """Vary one chord tone if fitting the reply flattened a two-bar motif."""
    if not call or not answer:
        return answer
    phrase = (*call, *answer)
    flat = len(set(phrase)) < 3
    leap = abs(call[-1]-answer[0]) > 7
    triples = [i for i in range(len(call), len(phrase))
               if i >= 2 and phrase[i-2] == phrase[i-1] == phrase[i]]
    if not leap and (len(phrase) < 4 or not (flat or triples)):
        return answer
    choices = []
    candidates = (len(call),) if leap else triples or range(len(call), len(phrase))
    for i in candidates:
        neighbors = phrase[i-1:i] + phrase[i+1:i+2]
        for m in range(min(60, call[-1]), 82):
            if m % 12 not in chord or m == phrase[i] or m in neighbors:
                continue
            jumps = [abs(m-other) for other in neighbors]
            if max(jumps) > (7 if triples or leap else 6) or flat and m in phrase:
                continue
            # Prefer stepwise motion and retain the original landing.
            cost = (sum(jumps)/len(jumps) + max(0, max(jumps)-5)
                    + .25*abs(m-phrase[i]) + (i == len(phrase)-1))
            choices.append((cost, i-len(call), m))
    if not choices:
        return answer
    _, index, pitch = min(choices)
    return (*answer[:index], pitch, *answer[index+1:])


def develop(notes, chords, bars, root, scale, style, seed, kicks):
    """Recover the shape of a short hook when simplifying it flattened the line.

    Keep the attack of the take, place one answering accent with the drummer
    and use the same contour over the next chord. The fourth bar gets its
    own destination. Longer takes revisit the call before a higher answer.
    """
    # Simplification sometimes moved only half the motif down an octave.
    # Restore its small intervals before deciding whether it needs rewriting.
    joined = []
    for t, d, m, v in notes:
        if joined:
            previous = joined[-1][2]
            if abs(previous-m) > 7:
                m = nearest(previous, {m % 12}, 55, 81)
        joined.append((t, d, m, v))
    notes = joined
    head = [m for t, _, m, _ in notes if t < 32]
    same = sum(a == b for a, b in zip(head, head[1:]))
    if not head or len(set(head)) >= 3 and same < 2:
        return notes
    rng = random.Random(seed ^ 0x3B51)
    full = pitches(root, scale)
    harmony_by_bar = harmony(chords, bars)
    start = int(notes[0][0]) % 16
    if start > 6 or not all(harmony_by_bar):
        return notes
    warm = style in ("rnb", "lofi", "pluggnb")
    # A long gap can swallow the middle of a two-note figure. Put the
    # signature syncopation there, preserving the original first attack.
    accents = [s for s in kicks[0] if start+2 <= s <= 10 and s % 4]
    middle = rng.choice(accents or [s for s in (3, 6, 7, 9, 10) if s >= start+2])
    tail = [s for s in (8, 10, 11, 12, 14) if middle+2 <= s <= middle+6]
    call = (start, middle, rng.choice(tail))
    reply = rng.choice(((0, 6), (2, 6), (3, 8), (0, 3, 7), (2, 4, 8)))
    direction = 1 if head[0] <= 64 else -1 if head[0] >= 72 else rng.choice((-1, 1))
    span = direction * rng.choice((2, 3, 3, 4))
    # Leave room for the answer to move a scale step below the first tone.
    # At the lower edge of the melody range every target could fold onto C4.
    anchor = full.index(nearest(head[0], harmony_by_bar[0], 63, 76))
    prev = full[anchor]
    out = []
    for b, chord in enumerate(harmony_by_bar):
        slot = b % 8
        times = call
        shape = (0, span, direction)
        if slot in (1, 5):
            times = reply if slot == 1 else tuple(t+2 for t in reply)
            shape = (span-direction, 0, -direction) if slot == 1 else (direction, span, span-direction)
        elif slot in (3, 7):
            times = (0, 4, 6) if slot == 3 else (2, 6)
            shape = (direction, 0, -direction) if slot == 3 else (span, 0)
        elif slot == 6:
            shape = (direction, span+direction, span)
        targets = [full[anchor+k] for k in shape[:len(times)]]
        line = _voice(targets, times, chord, full, prev, sung=True)
        if slot in (1, 5):
            line = shape_answer([m for t, _, m, _ in out if t >= (b-1)*16], line, chord)
        for j, (t, m) in enumerate(zip(times, line)):
            end = times[j+1] if j+1 < len(times) else 12 if b % 2 else 16
            gate = .87 if warm else .62
            duration = min(6.5 if warm else 4., (end-t)*gate)
            velocity = (92 if not j else 84 if t in kicks[b] else 76) + rng.randint(-3, 3)
            out.append((16*b+t, round(duration, 3), m, velocity))
        prev = line[-1]
    return out


def resolve_neighbor(line, chord, swing, bpm, *, guitar=False, root=None):
    """Play a short upper neighbor, then hold its resolution to the original release.

    A picked solo can hammer on and pull off on the same string. A keyboard
    or lead can also descend into the landing. Keep the first two attacks
    of the call intact and choose the next subdivision on the swung clock.
    """
    # When the bass explicitly anchors the destination, even a two-note
    # pickup has a clear resolution. The general case needs a whole turn.
    first = 1 if root is None or guitar else 0
    if len(line) < first+2:
        return line
    result = list(line)
    for i in range(first, len(result)-1):
        t, d, m, v = result[i]
        u, w, n, level = result[i+1]
        if (n != m-1 or n % 12 not in chord or m % 12 in chord or root is not None and n % 12 != root
                or guitar and result[i-1][2] != n or u-t-d > .6):
            continue
        start = apply_swing(t, swing)
        landing = apply_swing(u, swing)
        # A legato player's finger holds right up to the next attack, even
        # when the written gate leaves a little air between the two notes.
        if (landing-start)*15/bpm < .235:
            continue
        # A swung sixteenth on a slow ballad can itself last 300 ms.
        # Allow a dotted thirty-second or a grace note in that pocket.
        for step in (2, 1, .75, .5):
            dest = t+step
            arrival = apply_swing(dest, swing)
            if dest >= u or not .075 <= (arrival-start)*15/bpm <= .20:
                continue
            gate = min(dest, arrival)-start-.08
            if gate < max(.4, .055*bpm/15):
                continue
            result[i] = (t, round(gate, 4), m, v)
            result[i+1] = (dest, round(w+landing-arrival, 4), n, level)
            break
    return result


def swing_releases(notes, swing):
    """A delayed pickup still has to release before the next straight attack."""
    if not swing:
        return notes
    result = []
    for i, (t, d, *note) in enumerate(notes):
        end = 16 * (t//16 + 1)
        if i+1 < len(notes):
            end = min(end, apply_swing(notes[i+1][0], swing))
        # Keep the note at its written location. Playback and MIDI both
        # swing the attack later; only shorten a gate that would run over.
        gap = end - apply_swing(t, swing)
        if d > gap > 0:
            d = round(max(.05, gap-.05), 4)
        result.append((t, d, *note))
    return result


def answers(melody, chords, bars, rng, style):
    """A second instrument echoes a few contour notes in the actual rests."""
    pcs = harmony(chords, bars)
    replies = []
    shape = rng.choice(((0, 3, -2), (0, -3, 2), (0, 5, 3)))
    register = rng.randint(68, 76)
    for bar in range(bars):
        if not pcs[bar]:
            # A rest in hand-edited chords has no target for a new answer.
            continue
        if bar % 2 == 0 and (bar % 4 == 0 or rng.random() < .65):
            continue
        start = bar*16
        stop = start + 16
        current = [n for n in melody if n[0] < stop and n[0]+n[1] > start]
        end = max((s+d for s,d,_,_ in current), default=start+6)
        entry = max(start + 8, int(end+.99))
        if entry >= stop:
            continue
        if entry % 2 and entry < stop-1:
            entry += 1
        anchor = nearest(register + (2 if bar % 4 == 1 else -2), pcs[bar])
        short = style in ("phonk", "drill", "jersey", "afro", "detroit")
        for i, t in enumerate(range(entry, min(entry+6,stop), 2)):
            m = nearest(anchor + shape[i], pcs[bar])
            if i and replies[-1][2] == m:
                m = nearest(m+(4 if shape[i] > 0 else -4), pcs[bar])
            replies.append((t, min(stop-t, 1.3 if short else 1.83), m, 79-i*6))
    return replies
