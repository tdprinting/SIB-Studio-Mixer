"""Write a rhythm guitar part in the same sixteenth-note units as the score.

A shape holds one fret per string from low E to high E, -1 muted, 0 open.
Each pitch occurs on just one string, so a note in the score identifies both
the string to damp and the position of the player's left hand.
"""
from __future__ import annotations

from functools import lru_cache
from itertools import product
import random

from . import rap, theory as T


TUNING = (40, 45, 50, 55, 59, 64)
_TRAP = ("trap", "melodic_trap", "drill", "rage", "phonk", "detroit", "jersey")
_RAP = ("boombap", "westcoast", "rap")
_SOUL = ("rnb", "lofi", "pluggnb")


def strings(shape):
    """Map MIDI pitches to zero-based string indices, counted from the low E."""
    return {TUNING[i] + fret: i for i, fret in enumerate(shape or ()) if fret >= 0}


def _position(shape):
    return min((f for f in shape if f > 0), default=0)


@lru_cache(maxsize=256)
def _shapes(pcs):
    """Search a four-fret reach. A barre can cover the lowest fretted notes
    only if no open string needs to sound in between. Allow a skipped string
    above the bass for jazz grips, keeping the upper strings brushable.
    """
    shapes = []
    # Restrict the string sets before combining frets, especially for ninths.
    groups = [tuple(range(start, stop)) for stop in range(3, 7)
              for start in range(stop - 2)]
    groups += [(0, 2, 3, 4), (0, 2, 3, 4, 5), (1, 3, 4, 5)]
    if len(pcs) <= 3:
        # A power chord, or a partial voicing after removing out-of-key
        # pitches. Two strings suffice even if there is no octave doubling.
        groups += [(i, j) for i in range(5) for j in range(i+1, min(6, i+3))]
    if len(pcs) == 1:
        groups += [(i,) for i in range(6)]
    for pos in range(1, 13):
        options = [[f for f in range(0 if pos == 1 else pos, pos + 4)
                    if (pitch + f) % 12 in pcs] for pitch in TUNING]
        for group in groups:
            for frets in product(*(options[i] for i in group)):
                base = _position(frets)
                # The open-position window also includes e.g. 022000 and
                # 320003, neither of which needs a finger on fret one.
                if 0 not in frets and base != pos:
                    continue
                fingers = len(frets) - frets.count(0)
                if fingers > 4:
                    # Index barre, then at most three individual fingers.
                    left = frets.index(base)
                    right = len(frets) - frets[::-1].index(base)
                    if 0 in frets[left:right] or fingers - frets.count(base) > 3:
                        continue
                pitches = tuple(TUNING[i] + f for i, f in zip(group, frets))
                if any(b <= a for a, b in zip(pitches, pitches[1:])):
                    continue
                shape = [-1] * 6
                for i, f in zip(group, frets):
                    shape[i] = f
                missing = len(pcs) - len({m % 12 for m in pitches})
                stretch = max(frets) - base
                cost = 100 * missing + .6 * stretch + .4 * fingers
                if len(pitches) > 1 and pitches[0] < 48 and pitches[1] - pitches[0] < 4:
                    cost += 3  # Close intervals speak more clearly above the bass.
                shapes.append((tuple(shape), pitches, cost))
    return shapes


@lru_cache(maxsize=1024)
def _choose(pcs, root, register, country, previous, thumb=False, acoustic=False, spaced=False,
            octave_reply=None, guides=()):
    # Position changes cost more than a single finger changing frets. Holding
    # common tones on their original strings is preferable to re-fingering.
    old = _position(previous) if previous else None

    def cost(candidate):
        shape, pitches, effort = candidate
        position = _position(shape)
        # Let an acoustic player use all six strings while favoring smaller
        # four-string grips behind an electric bass or an 808.
        effort += (max(0, 5 - len(pitches)) if country else abs(len(pitches) - 4)) * 2.5
        effort += abs(register - sum(pitches) / len(pitches)) * .85
        effort += (14 if thumb else 4 if country else 2) * (pitches[0] % 12 != root)
        if guides:
            # A fret under the thumb can be skipped when the bass alternates.
            # Put the suspension or extension where a light brush reaches it.
            treble = {m % 12 for m in pitches[-3:]}
            effort += 24 * sum(pc not in treble for pc in guides)
        if spaced:
            # Prefer the seventh below the ninth and the third below both.
            # Playing a ninth with the thumb can leave a flat ninth between
            # that string and the third, even on a simple minor-nine chord.
            effort += 5 * (pitches[0] % 12 != root)
            for j, lower in enumerate(pitches):
                if octave_reply is not None and abs(lower-octave_reply) == 1:
                    effort += 12
                for upper in pitches[j+1:]:
                    if upper-lower in (1, 13):
                        effort += 24 if lower < 60 else 18
                    elif lower < 50 and upper-lower < 4:
                        effort += 4
        if acoustic:
            # Leave three strings above the thumb for independent fingers.
            # A D chord can still use an open A below the root for the fifth.
            bass = {m % 12 for m in pitches[:2]}
            effort += 5 * max(0, 4-len(pitches)) + 7 * (root not in bass)
            if country and (root+7) % 12 in pcs:
                effort += 3 * (not any((m-root) % 12 == 7 for m in pitches[:3]))
        effort += .4 * max(0, pitches[0] - 53)
        if country:
            effort -= shape.count(0) * 1.5
        if old is not None:
            effort += .7 * abs(position - old)
            for a, b in zip(previous, shape):
                if a >= 0 and b >= 0:
                    effort += .14 * abs(a - b) if a != b else -.6
        return effort

    return min(_shapes(pcs), key=cost)[0]


# Two-bar calls and answers. Pitch indices run down from the first string
# actually played. The thumb has its own rhythm and does not follow this grid.
_PICK = (
    (((0, -1), (2, -3), (6, -2), (9, -1), (11, -2), (14, -3)),
     ((2, -2), (5, -1), (7, -3), (10, -2), (14, -1))),
    (((2, -3), (3, -2), (6, -1), (8, -2), (11, -3), (14, -2)),
     ((0, -1), (3, -2), (6, -3), (9, -2), (12, -1))),
)
_SPARSE = (
    (((3, -2), (6, -1), (11, -3)), ((0, -1), (3, -2), (9, -3))),
    (((0, -2), (6, -1), (10, -2)), ((2, -3), (5, -2), (7, -1))),
    (((2, -3), (6, -2), (9, -1)), ((0, -1), (7, -2), (10, -3))),
)


def _rolling_pick(bar, seed, low, notes):
    """Repeat the right hand across chord changes. Let each new grip sing."""
    upper = sorted(m for m in notes if m > low) or [low]
    middle = upper[-2] if len(upper)>1 else upper[0]
    high = upper[-1]
    inner = upper[0]
    # The thumb marks one and three. The octave and the fifth answer
    # each other across the backbeat, with a breath at each line ending.
    patterns = ((inner, middle, high, middle, inner),
                (middle, high, inner, middle, high),
                (inner, high, middle, inner, middle))
    a,b,c,d,e = patterns[seed%len(patterns)]
    hits = [(0, 7.8, 90, [low]), (2, 5.8, 68, [a]), (4, 7.5, 82, [b]),
            (6, 5.6, 65, [c]), (8, 7.7, 79, [low]), (10, 5.7, 68, [d]),
            (12, 3.9, 78, [e])]
    if bar.role=="Bridge":
        return [hits[k] for k in (0, 2, 4, 6)]
    if bar.role=="Verse" and bar.i%4==3:
        return hits[:5]
    if bar.role=="Verse" and bar.phrase%2 and not bar.visit:
        # Leave a second four-bar pocket for the vocalist without taking
        # the whole guitar out of the arrangement.
        return [hits[k] for k in (0,2,3,4,6)]
    if bar.i%2==0 and bar.role in ("Intro","Hook","Loop","Loop A","Loop B"):
        hits.append((14, 1.9, 61, [middle if e!=middle else inner]))
    if bar.final_hook or bar.role=="Verse" and bar.visit:
        hits[2] = (4, 7.5, 83, sorted({middle,high}))
    return hits


# i/m/a are the index, middle and ring fingers. Keep the same first half
# through the changes, then answer it on the second trip around the grip.
_ROLLS = (
    ("ima", "mim", "im"),
    ("mai", "mam", "am"),
    ("iam", "iam", "mi"),
    ("ami", "mam", "ia"),
    ("mam", "ima", "mi"),
    ("mia", "imi", "ma"),
)


def _upper_answer(bar, seed, head, line):
    """Answer a recurring roll on the same three strings, over a steady thumb."""
    if bar.role not in ("Verse", "Hook") or bar.cut < 12:
        return line
    # The first pair establishes the roll. Leave it recognisable at the
    # next entrance. Between statements the high voice can ring through an
    # omitted pluck. Use a wider response on the last refrain.
    slot = bar.i % 4
    if slot == 0 or (slot == 1 and not (bar.phrase or bar.visit)):
        return line
    rising = (seed // 6 + bar.phrase + bar.visit) % 2
    start, landing = ("i", "a") if rising else ("a", "i")
    if slot == 1:
        return {2: head[0], 4: head[1], 10: start, 12: "m"}
    if slot == 2:
        # The short rest before beat three separates the top string
        # from the existing thumb-and-finger pinch on a return.
        if bar.final_hook or (bar.role == "Verse" and bar.visit):
            return {2: "i", 4: "m", 10: "m", 12: "i"}
        return {2: head[0], 4: head[1], 6: head[2], 12: landing}
    if bar.role == "Verse":
        return {4: landing, 6: "m"}
    if bar.final_hook:
        return {2: "m", 4: "a", 6: "m", 10: "i", 12: "m"}
    return {4: start, 6: "m", 10: landing}


def _finger_roll(bar, seed, low, alternate, notes, *, develop=False):
    upper = [m for m in notes if m > low][-3:]
    if not upper:
        return [(0, 7.8, 81, [low]), (8, 7.6, 74, [low])]
    fingers = dict(i=upper[0], m=upper[len(upper)//2], a=upper[-1])
    head, call, answer = _ROLLS[seed % len(_ROLLS)]
    tail = answer if bar.i % 2 else call
    line = dict(zip((2, 4, 6, 10, 12, 14), head + tail))
    if develop and len(upper) == 3:
        line = _upper_answer(bar, seed, head, line)
    # Keep the bass clock audible in every section. An occasional fifth
    # on beat three is a reply, provided it leaves the fingers free.
    bass = low
    if (bar.i % 2 and (alternate-low) % 12 == 7 and
            alternate < fingers["m"] and alternate not in
            (fingers.get(line.get(6)), fingers.get(line.get(10)))):
        bass = alternate
    hits = [(0, 7.85, 87, [low]), (8, 7.65, 78, [bass])]
    verse = bar.role == "Verse"
    closing = verse and bar.i % 4 == 3
    thin = bar.role == "Bridge" or (verse and bar.phrase % 2 and not bar.visit)
    # One thumb-and-finger pinch on the lift. These are separate attacks,
    # never a sweep across all the intervening strings.
    if (bar.final_hook or (verse and bar.visit)) and bar.i % 4 == 2:
        hits.append((8, 7.7, 73, [upper[-1]]))
    last = None
    for t, finger in line.items():
        if (thin and t % 4) or (closing and t > 8):
            continue
        if t == 14 and bar.role not in ("Intro", "Hook", "Loop", "Loop A", "Loop B"):
            continue
        m = fingers[finger]
        # A partial grip may collapse two fingers onto a single pitch.
        # Alternate available strings or let the one upper note ring.
        if t % 4 and len(upper) == 1:
            continue
        if m == last and len(upper) == 2:
            m = upper[1] if m == upper[0] else upper[0]
        accent = {2:64, 4:76, 6:65, 10:66, 12:72, 14:59}[t]
        high = m == upper[-1]
        hits.append((t, min(15.8-t, 9.6 if high else 7.5), accent + 6*high, [m]))
        last = m
    return sorted(hits)


def _pick(bar, style, seed, low, alternate, notes, *, fast_swing=False):
    """Alternating bass under a ringing finger line, with occasional pinches."""
    sparse = style in _TRAP + _RAP
    full = bar.role in ("Loop", "Loop A", "Loop B", "Hook")
    answer = bar.i % 2
    patterns = _SPARSE if sparse else _PICK
    variant = seed + bar.visit + (bar.role == "Bridge") + (bar.role == "Verse" and bar.phrase % 2)
    line = patterns[variant % len(patterns)][answer]
    if sparse:
        thumb = (0, 8) if full and not answer else (0,)
        if not full and answer:
            line = line[:2]
    elif style in _SOUL:
        thumb = (0, 7, 12) if answer else (0, 8)
        line = ((0, -2), (3, -1), (6, -3), (11, -2), (14, -1)) if not answer else line
    else:
        thumb = (0, 4, 8, 12)
    if bar.i % 4 == 3:
        # Resolve the answer early, or play back into the next downbeat.
        line = line[:-1]
        if full or bar.next_hook:
            line += ((14, -2),)
    if bar.role == "Outro":
        line = line[:3]
    hits = []
    for j, t in enumerate(thumb):
        pitch = alternate if j % 2 else low
        hits.append((t, 2.65 if style == "country" else 5.5, 82 if not j else 73, [pitch]))
    treble = [m for m in notes if m != low] or notes
    for t, index in line:
        pitch = treble[max(index, -len(treble))]
        if fast_swing and t % 2 and any(step == t+1 and pitch in group for step, _, _, group in hits):
            # At fast tempos a late finger and the next thumb strike can be
            # less than 40 ms apart. Leave that string free for the thumb.
            pitch = min((m for m in treble if m != pitch), key=lambda m: abs(m-pitch), default=pitch)
        if any(t == step and pitch in sounded for step, _, _, sounded in hits):
            continue
        # A finger and thumb can strike together, without sweeping the strings
        # between them. Bring the melody out above the inside voices.
        hold = 5.8 if index == -1 else 3.8
        hits.append((t, hold, 81 if index == -1 else 68, [pitch]))
    return hits


def _country_strum(bar, seed, low, alternate, notes):
    """Keep the low strings ringing under a lighter eighth-note upstroke."""
    chorus = bar.role in ("Hook","Loop","Loop A","Loop B")
    build = chorus or bar.visit
    bright = (seed+bar.i)%2
    hits = [(0,7.6,86,[low]), (8,7.4,77,[alternate])]
    # Keep the pick moving down and up even through rests. An upstroke
    # only catches the two treble strings, never a reversed full chord.
    if build and bright:
        hits.append((2,1.8,52,notes[-1:-3:-1]))
    hits.append((4,5.9,73 if chorus else 68,notes[-4:] if chorus else notes[-3:]))
    if bright or build:
        hits.append((6,3.8,55,notes[-1:-3:-1]))
    if build or not bright:
        hits.append((10,1.85,57,notes[-1:-3:-1]))
    if not (bar.role=="Verse" and bar.i%4==3 and not bar.visit):
        hits.append((12,3.9,69,notes[-3:]))
        if build and not bar.last:
            hits.append((14,1.9,54,notes[-1:-3:-1]))
    return sorted(hits)


# Upstrokes within a two-bar pattern. The hand still travels across
# the silent eighths, so a missed stroke never shifts the next backbeat.
_BRUSHES = (
    ((6, 10, 14), (2, 6, 14)),
    ((2, 6, 10), (6, 10, 14)),
    ((6, 14), (2, 6, 10)),
    ((2, 10, 14), (6, 14)),
    ((6, 10), (2, 6, 10, 14)),
    ((2, 6, 14), (10, 14)),
)


def _brush(bar, seed, low, alternate, notes):
    chorus = bar.role in ("Hook", "Loop", "Loop A", "Loop B")
    lift = chorus or bar.visit or bar.role == "Pre-Hook"
    ups = _BRUSHES[seed % len(_BRUSHES)][bar.i % 2]
    close = bar.role == "Verse" and bar.i % 4 == 3 and not bar.visit
    hits = [(0, 7.8, 86, [low]), (8, 7.55, 77, [alternate])]
    for t, bass in ((4, low), (12, alternate)):
        if close and t == 12:
            break
        # Clear the ringing bass string. Cross more of the grip on the
        # stronger backbeat, then let those inner notes ring under the ups.
        strong = (t == 4) != bool((seed + bar.i) % 2)
        width = 3 + int(chorus and strong)
        treble = [m for m in notes if m > bass] or notes
        hits.append((t, 7.65 if t == 4 else 3.8, 68 + 6*strong + 3*chorus, treble[-width:]))
    for t in ups:
        if (not lift and t in (2, 14)) or (close and t > 8) or (t == 14 and bar.last):
            continue
        # Lighter flicks sometimes touch just the top string. A broader
        # return into beat four lifts the chorus without adding attacks.
        width = 1 if t == 2 else 3 if t == 10 and chorus and bar.i % 2 else 2
        bass = low if t < 8 else alternate
        treble = [m for m in reversed(notes) if m > bass][:width]
        if treble:
            hits.append((t, min(15.8-t, 4.5), 49+4*len(treble), treble))
    return sorted(hits)


def _shuffle_strum(bar, seed, low, alternate, notes):
    """Damped alternating thumb, with clipped chords and late upstrokes."""
    chorus = bar.role in ("Hook", "Loop", "Loop A", "Loop B")
    turn = (seed//17 + bar.phrase + bar.visit) % 4
    width = 4 if chorus and bar.i % 2 else 3
    hits = [(0, 2.68, 84, [low]), (8, 2.53, 77, [alternate])]
    # Relax the fretting hand after two and four. Bring back the top
    # pair of strings right before the foot lands on the next bass note.
    for t in (4, 12):
        if t == 12 and bar.last and not chorus:
            continue
        hits.append((t, 1.43 if chorus else 1.19, 79 if chorus else 72, notes[-width:]))
        flick = (t == 4) == bool((turn+bar.i) % 2)
        if (flick or chorus and turn == 2) and not (bar.last and t == 12):
            hits.append((t+2, .92, 56 if chorus else 49, notes[-1:-3:-1]))
    if chorus and (bar.i+turn) % 4 == 2:
        hits.append((2, .87, 54, notes[-1:]))
    return sorted(hits)


def _radio_strum(bar, seed, low, alternate, notes):
    """Short lower strings under the verse; open the whole grip on the chorus."""
    chorus = bar.role in ("Hook", "Loop", "Loop A", "Loop B")
    turn = (seed // 11 + bar.phrase + bar.visit) % 4
    side = (bar.i + seed) % 2
    treble = notes[-1:-4:-1]
    # Don't make the finger movements follow a drummer reroll. The pick
    # keeps its own two-bar part against the changing bass drum.
    if not chorus and bar.role != "Pre-Hook":
        # Stop the pair of low strings together with the heel of the hand.
        # A quiet upward flick sometimes rings through the muted stroke.
        muted = [p for p in notes if p >= low][:2]
        hits = [(0, 2.85, 77, muted), (4, 1.65, 66, notes[-3:]),
                (8, 2.45, 72, [alternate])]
        if side or bar.visit:
            hits.append((6, 3.65, 56, treble[:2]))
        if bar.i % 4 != 3 or bar.visit:
            hits.append((12, 1.78, 64, notes[-3:]))
        if bar.visit and not bar.last:
            hits.append((10 if side else 14, 1.8, 55, treble[:2]))
        return sorted(hits)

    # A ringing downstroke on one, then a push into three. Play the
    # answering upstroke on one side of the backbeat, leaving four free
    # for the full downstroke and a lift on the final return.
    hits = [(0, 7.6, 86 if chorus else 77, notes[-5:]),
            (4, 2.8, 70, notes[-3:]), (6, 5.75, 69, treble),
            (12, 3.8, 78 if chorus else 73, notes[-4:])]
    if side or bar.final_hook:
        hits.append((8, 3.78, 74, notes[:2]))
    if (turn+side) % 3 != 1 or bar.final_hook:
        hits.append((10, 1.85, 57, treble[:2]))
    if not bar.last and (side == turn % 2 or bar.final_hook):
        hits.append((14, 1.82, 60, treble[:2]))
    if chorus and (turn+side) % 4 == 0:
        hits.append((2, 1.85, 52, treble[:1]))
    return sorted(hits)


def _strum(bar, style, seed, low, alternate, notes, train):
    """A downstroke travels bass to treble. Return strokes catch fewer strings."""
    full = bar.role in ("Loop", "Loop A", "Loop B", "Hook")
    turn = (seed + bar.visit + bar.i) % 4
    if style == "country":
        hits = [(0, 3.68, 87, [low]), (8, 3.48, 80, [alternate])]
        for t in (4, 12):
            if t == 12 and bar.role == "Verse" and bar.i % 4 == 3:
                continue
            up = (full and (t == 12 or turn % 2)) or train or (turn == 1 and t == 4)
            hits.append((t, 1.25 if train else 2.4 if up else 4.75, 84,
                         notes[-4:] if full and t == 4 else notes[-3:]))
            if up:
                hits.append((t+2, 1.2 if train else 1.45, 64, notes[-1:-3:-1]))
        return hits
    if style in _RAP + _TRAP:
        # Clipped stabs on rap backbeats, longer swells in half-time trap.
        rap = style in _RAP
        accents = ((7, 10), (3, 11), (6, 9), (7, 14)) if rap else (
            (6, 11), (7, 10), (3, 12), (6, 14))
        a, b = accents[(seed + bar.i % 2 + bar.visit) % 4]
        hits = [(0, 2.45 if rap else 5.2, 87, notes[-4:])]
        if full or bar.i % 4 != 2:
            hits.append((a, 1.1 if rap else 2.15, 68, notes[-1:-3:-1]))
        if full and bar.i % 4 != 3:
            hits.append((b, 1.55 if rap else 3.5, 76, notes[-3:]))
        return hits
    if style in _SOUL:
        answer = (7, 10, 9, 11)[turn]
        hits = [(0, 14.5, 79, notes), (answer, 3.9, 74, notes[-1:-4:-1])]
        if full and turn % 2:
            hits.append((14, 1.4, 60, notes[-2:]))
        return hits
    # The hand keeps moving in eighths through the skipped downstrokes.
    patterns = ((0, 4, 6, 10, 12, 14), (0, 2, 6, 8, 12, 14),
                (0, 4, 6, 8, 10, 14), (0, 6, 10, 12))
    steps = patterns[turn] if full else ((0, 6, 12, 14) if turn % 2 else (0, 4, 10))
    hits = []
    for t in steps:
        if t % 4:
            hits.append((t, 1.55, 67, notes[-1:-4:-1] if t == 6 else notes[-1:-3:-1]))
        else:
            hits.append((t, 3.4, 89 if t == 0 else 79, notes if t == 0 else notes[-3:]))
    return hits


def _play(hits, shape, plan, bar, acoustic=False):
    """Translate string travel in milliseconds to the local sixteenth grid."""
    amount = min(1., max(0., plan.get("humanize", .2)))
    ms = plan["bpm"] / 15000.
    rng = random.Random(plan["guitar"]["seed"] + 101 * bar.visit + bar.i)
    indices = strings(shape)
    gain = .76 + .24 * bar.energy
    if acoustic:
        # A small four-bar rise and fall, shared by every string. Place the
        # lighter offbeats behind the bass, easing back into the downbeat.
        gain *= (1., .965, 1.04, .95)[bar.i % 4]
        lag = (0, 15, 7, 19, 4, 16, 9, 6)
    out = []
    for t, hold, velocity, pitches in hits:
        if t >= bar.cut:
            continue
        if plan["style"] in _RAP:
            hold = min(hold, 2.6)
        first = indices[pitches[0]]
        width = indices[pitches[-1]] - first
        # Quicker return strokes. The odd-sixteenth swing window must contain
        # the entire attack, including the last string of an upstroke.
        limit = .085 if t % 2 else .46
        if acoustic and t:
            delay = min(.14, limit*.7, (lag[t//2] + rng.uniform(-3, 3)) * ms * amount)
        else:
            delay = min(.06, rng.uniform(0, 8) * ms * amount) if t else 0.
        if not width and any(round(n[0]) == t for n in out):
            delay = min(.07, delay + 4 * ms * amount)
        hold *= 1. + rng.uniform(-.06, .03) * amount
        if acoustic:
            travel = 6.5 if width < 0 else 10.5 if velocity >= 73 else 13.
            spacing = travel * ms * (1 + rng.uniform(-.24, .28) * amount)
        else:
            spacing = (6 if width < 0 else 10) * ms * (1 + rng.uniform(-.3, .75) * amount)
        spacing = min(spacing, (limit - delay) / max(1, abs(width)))
        for j, pitch in enumerate(pitches):
            distance = abs(indices[pitch] - first)
            if acoustic and width:
                # The pick accelerates through the strings. End at the same
                # overall width so the entire stroke stays on its own beat.
                distance *= 1 + .23*(1 - distance/abs(width))
            start = round(t + delay + spacing * distance, 5)
            duration = min(t + hold, bar.cut) - start
            if duration < .08:
                continue
            accent = 0 if not j else -3 if j == len(pitches)-1 else -8
            v = round(gain * (velocity + accent + rng.uniform(-6, 6) * amount))
            out.append((start, round(duration, 5), pitch, min(127, max(1, v))))
    # Only a restruck string stops ringing. The other strings can sustain.
    out.sort()
    next_attack = {}
    for j in reversed(range(len(out))):
        t, d, pitch, v = out[j]
        if pitch in next_attack:
            d = min(d, next_attack[pitch] - t - 12 * ms)
            out[j] = (t, round(d, 5), pitch, v)
        next_attack[pitch] = t
    return out


def accompany(plan, bar, degree, keys, previous=None, *, gesture=None):
    """Return local (step, duration, MIDI, velocity) notes and the next grip."""
    scale = T.scale_notes(plan["root"], plan["scale"])
    keys = [m for m in keys if m % 12 in scale]
    style = plan["style"]
    rolling = rap.steady(plan)
    if not keys or not bar.cut:
        return [], previous
    breath = (not rolling and style in _RAP + _TRAP and bar.role == "Verse"
              and bar.i % 4 == 3 and not bar.visit)
    if breath:
        from . import phrase_development
        theme = plan.get("songbook") and plan["design"].get("theme_accompaniment") == 1
        if (not (theme or phrase_development.connect(plan)) or bar.cut < 12
                or bar.last and (bar.cut < 16 or theme)
                or plan["guitar"]["mode"] != "auto"):
            return [], previous
    root = scale[degree % len(scale)]
    pcs = frozenset(m % 12 for m in keys)
    country = style == "country"
    # Follow the editor's octave within the real instrument's compass.
    register = round(sum(keys) / len(keys)) - (6 if country else 2)
    if rolling:
        register -= 6
    mode = plan["guitar"]["mode"]
    train = (plan.get("playing") or {}).get("train", False)
    acoustic = plan["guitar"].get("version") == 3 and (
        (rolling and mode in ("auto", "pick")) or (country and not train))
    spaced = (plan.get("design") or {}).get("chord_spacing") == 1
    from . import sub_bass
    shape = _choose(pcs, root, register, country, previous, rolling, acoustic, spaced,
                    sub_bass.octave_reply(plan, root), bar.guides)
    notes = list(strings(shape))
    low = next((m for m in notes[:2] if m % 12 == root), notes[0])
    alternate = min((m for m in notes[:3] if m != low),
                    key=lambda m: ((m - low) % 12 != 7, m), default=low)
    seed = plan["guitar"]["seed"]
    if mode == "auto":
        quiet = bar.role in ("Intro", "Bridge", "Outro")
        if (plan.get("playing") or {}).get("country")=="brushes" and bar.role=="Verse":
            quiet = not bar.visit or bar.i%4<2
        pick = quiet or style in _TRAP or (style in _SOUL and bar.role == "Verse")
        if not rolling and bar.role == "Hook" and style in _TRAP and (bar.i % 4 == 0 or bar.final_hook):
            pick = False
        mode = "pick" if pick else "strum"
    if breath:
        # Keep one finger down while the strumming hand rests. Use the
        # real grip so the held string and the answer can ring together.
        inner = notes[len(notes)//2]
        hits = [(4, 8., 59, [inner])] if bar.last else [(0, 9., 63, [inner])]
        if not bar.last and bar.phrase % 2 and notes[-1] != inner:
            hits.append((7, 5., 55, [notes[-1]]))
    elif bar.role == "Outro" and bar.last:
        hits = [(0, 13., 76, notes)] if mode == "strum" else [
            (i * 2, 13. - i * 2, 79 - i * 3, [m]) for i, m in enumerate(notes)]
    elif (country and acoustic and plan["guitar"]["mode"] == "auto"
          and (plan.get("playing") or {}).get("country") == "trap"
          and bar.role in ("Verse", "Hook", "Loop", "Loop A", "Loop B")):
        from . import country_trap
        hits = country_trap.guitar(plan, bar, seed, low, alternate, notes)
    elif mode == "pick" and rolling:
        develop = ((plan.get("design") or {}).get("phrase_development") == 1
                   and plan["guitar"]["mode"] == "auto"
                   and not (plan.get("custom_sections") or plan.get("sketch")
                            or plan.get("reference") or plan.get("vocal_fit")
                            or plan.get("instrument_clip") or plan.get("take") == "Space")
                   and "chords" not in plan.get("edited_parts", ()))
        hits = (_finger_roll(bar, seed, low, alternate, notes, develop=develop) if acoustic
                else _rolling_pick(bar,seed,low,notes))
    elif mode == "pick":
        fast_swing = ((plan.get("playing") or {}).get("country") == "trap"
                      and (1-plan["swing"])*15/plan["bpm"] < .075)
        hits = _pick(bar, style, seed, low, alternate, notes, fast_swing=fast_swing)
    else:
        country_pattern = (plan.get("playing") or {}).get("country")
        if country and acoustic and country_pattern == "shuffle":
            hits = _shuffle_strum(bar, seed, low, alternate, notes)
        elif country and acoustic and country_pattern == "radio" and plan.get("density") != "original":
            hits = _radio_strum(bar, seed, low, alternate, notes)
        elif country and acoustic:
            hits = _brush(bar, seed, low, alternate, notes)
        elif country and not train and plan["guitar"].get("version")==2:
            hits = _country_strum(bar,seed,low,alternate,notes)
        else:
            hits = _strum(bar, style, seed, low, alternate, notes, train)
    if gesture:
        from . import hook_comp
        hits = hook_comp.guitar_hits(plan, bar, hits, mode, gesture)
    from . import balance
    sketch = plan.get("sketch") or {}
    if ((sketch.get("rebuild") or balance.active(plan) and sketch.get("follow")) and plan["guitar"]["mode"]=="auto"
            and bar.role in ("Intro","Hook","Loop","Loop A","Loop B")):
        from .reinterpret import strums
        hits = strums(plan,bar,low,notes) or hits
    played = _play(hits, shape, plan, bar, acoustic)
    return played, shape if played else previous
