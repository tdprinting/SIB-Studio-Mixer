"""Choose the bass register from the phrase, including its approach notes.

A one-octave pitch-class lookup can turn F descending to E-flat into a
ten-semitone *ascent*. For automatic parts, audition the alternate position
of each bar in the actual rhythm and pick a four-bar path.
"""
from __future__ import annotations

from itertools import groupby

from . import theory


def low_key(root, scale, progression, seed):
    """Choose a nearby *automatic* key before writing a deep 808 arrangement.

    The low instrument has exactly one usable octave on downbeats. If a
    stepwise line crosses C#2/D1, the register pass cannot fix it without
    defeating that choice. Try both sides of the initial key, including the
    return to the first chord. Stay in the given key on an ordinary leap.
    """
    offsets = [theory.degree_pitch(0, scale, degree) % 12 for degree in progression]

    def price(key):
        pitches = [(key+step-26) % 12 for step in offsets]
        jumps = [abs(a-b) for a, b in zip(pitches, pitches[1:]+pitches[:1])]
        return sum(j >= 10 for j in jumps), sum(max(0, j-7)**2 for j in jumps)

    if not price(root)[0]:
        return root
    direction = 1 if seed % 2 else -1
    choices = [(root + direction*d) % 12 for d in (0, 1, -1, 2, -2, 3, -3, 4, -4)]
    return min(choices, key=price)


def active(plan):
    design = plan.get("design") or {}
    return (design.get("voice_leading") == 1 and not design.get("low_808")
            and not design.get("slide_request") and plan.get("density") != "original"
            and "bass" not in plan.get("edited_parts", ())
            and not any(plan.get(k) for k in ("reference", "sketch", "instrument_clip",
                                               "songbook", "vocal_fit")))


def _positions(row, root):
    """Keep the root, octave accents and walking steps on the same string.

    Try the fifth on the other side of its root, or bring a high pickup
    back by one string. Only the last leap can pivot. That gives at most
    four choices per bar, including the untouched performance.
    """
    yield row
    first = row[0][2]
    if first % 12 != root or row[0][4] is not None:
        return
    by = 12 if first <= 32 else -12
    pivot = 0
    reverse = 0
    for j in range(len(row)-1, 0, -1):
        if row[j][2] % 12 == root or row[j][4] is not None or row[j-1][4] is not None:
            break
        leap = row[j][2]-row[j-1][2]
        if 4 < abs(leap) <= 20 and abs(leap) != 12:
            pivot, reverse = j, -12 if leap > 0 else 12
            break
        if abs(leap) > 3:
            break
    for shift in (0, by):
        if shift and not 28 <= first+shift <= 44:
            continue
        for turn in ((0, reverse) if pivot else (0,)):
            if not shift and not turn:
                continue
            moved = []
            for i, (t, d, n, v, slide) in enumerate(row):
                offset = shift + (turn if i >= pivot else 0)
                if abs(offset) > 12 or not 28 <= n+offset <= 53:
                    break
                if slide is not None and not 26 <= slide+offset <= 51:
                    break
                moved.append((t, d, n+offset, v, slide+offset if slide is not None else None))
            else:
                yield moved


def _effort(old, row):
    # Keep an intentional octave pop within a bar. A fifth, an inversion
    # or a pickup can make the difference between two reachable positions.
    change = 0. if old is row else 6. + max(0, row[0][2]-41)**2
    for left, right in zip(row, row[1:]):
        jump = abs((left[4] or left[2])-right[2])
        if jump != 12:
            change += 4*max(0, jump-8)**2
    return change


def _join(a, b, before, after):
    """Hear the change of root and the last actual step into the next bar."""
    jump = abs(b[0][2]-a[0][2])
    step = abs((a[-1][4] or a[-1][2])-b[0][2])
    prior = abs((before[-1][4] or before[-1][2])-after[0][2])
    if step > max(8, prior) or step != prior and (prior <= 3 or prior == 12 or before[-1][4] is not None):
        return float("inf")
    # The bass actually played the intervening fifth. A descending
    # F-C-G is two easy moves even if the two roots span a seventh.
    if step <= 5 and a[-1][2] != a[0][2]:
        jump = min(jump, step+2)
    elif jump > max(8, abs(after[0][2]-before[0][2])):
        return float("inf")
    return jump + 3*max(0, jump-7)**2 + 2*step + 5*max(0, step-7)**2


def walking(plan):
    """An automatic country rhythm section can use the third on the way past."""
    return ((plan.get("design") or {}).get("country_walk") == 1 and active(plan)
            and plan["style"] == "country" and plan["scale"] in ("major", "minor")
            and (plan.get("playing") or {}).get("country") in ("brushes", "porch", "train", "radio",
                                                         "highway", "shuffle")
            and not plan.get("fixed_harmony") and not plan.get("custom_sections")
            and not {"chords", "drums"}.intersection(plan.get("edited_parts", ()))
            and not plan["design"].get("section_parts") and not plan["design"].get("omit_parts")
            and (plan.get("rhythm") or {}).get("bass") == "auto"
            and not plan["rhythm"].get("sub") and not plan.get("vocal_hook"))


def downbeats(line):
    """Read the actual lowest voice for the automatic chart, after octave choices."""
    return {int(t//16): m % 12 for t, _, m, _, _ in line if t % 16 == 0}


def _walk(bar, classes, before, middle, after):
    # The three downbeats have to form a line on the played instrument.
    # Matching pitch classes alone can put the last note an octave away.
    start, end = before[0][2], after[0][2]
    if abs(start-end) not in (3, 4) or len(middle) > 3:
        return
    if any(row[0][0] % 16 or row[0][4] is not None for row in (before, middle, after)):
        return
    root = bar.root_pc
    old = middle[0][2]
    if root is None or old % 12 != root or any(note[4] is not None for note in middle):
        return
    for third in range(min(start, end)+1, max(start, end)):
        if (third % 12 not in classes or (third-root) % 12 not in (3, 4)
                or max(abs(start-third), abs(third-end)) > 2
                or not 28 <= third <= 44 or abs(before[-1][2]-third) > 5):
            continue
        # C–G/B–Am. The strong beats descend C–B–A. Answer the B with
        # a low G on beat three so the alternating bass still swings.
        home = third-((third-root) % 12)
        if len(middle) > 1 and (home < 28 or abs(home-end) > 5):
            return
        out = []
        for t, d, m, v, g in middle:
            step = t % 16
            if step not in (0, 8) and not (step == 14 and m == old):
                return  # Keep a syncopation, octave or written walk intact.
            out.append((t, d, home if step == 8 else third, v, g))
        return out


def _fits(turn, root, voices):
    """A slash chord needs its root above the bass and a clear lower octave."""
    start = turn[0][0]
    if not any(t < start+8 and m % 12 == root for t, d, m, v in voices["chords"]):
        return False
    for t, dur, pitch, velocity in (n for lane in voices.values() for n in lane):
        if velocity < 36:
            continue
        for b, span, low, *_ in turn:
            overlap = min(b+span, t+dur)-max(b, t)
            if overlap > .45 and (pitch-low < 7 or (pitch-low) % 12 in (1, 11)):
                return False
    return True


def connect(plan, line, chart, output):
    """Change pitch only, with one complete phrase in view in ranked previews."""
    if not line or not walking(plan):
        return line
    # Check the actual fretted notes and performed piano registers, not the
    # abstract chord. A C shape played over E can put G right next to it.
    lanes = ("chords", "melody", "counter")
    voices = [{key: [] for key in lanes} for _ in chart]
    for key in lanes:
        for note in output.get(key, ()):
            t, d = note[:2]
            for j in range(max(0, int(t//16)), min(len(chart), 1+int((t+d)//16))):
                voices[j][key].append(note)
    rows = [[] for _ in chart]
    for n in line:
        rows[int(n[0]//16)].append(n)
    for i, (bar, classes, parts) in enumerate(chart):
        if (bar.role not in ("Hook", "Verse", "Bridge") or bar.i % 4 not in (1, 2)
                or bar.last or not {"chords", "bass"} <= parts or i == 0 or i+1 >= len(rows)
                or not rows[i-1] or not rows[i] or not rows[i+1]):
            continue
        # A passing chord must not become the start of a second one.
        if (rows[i-1][0][2] % 12 != chart[i-1][0].root_pc
                or rows[i+1][0][2] % 12 != chart[i+1][0].root_pc):
            continue
        if turn := _walk(bar, classes, rows[i-1], rows[i], rows[i+1]):
            if _fits(turn, bar.root_pc, voices[i]):
                rows[i] = turn
    return [n for row in rows for n in row]


def place(plan, line, chart, destinations):
    """Use the same complete four-bar groups in a ranked prefix and a full song."""
    if not line or not active(plan):
        return line
    acoustic = plan["style"] == "country" and (plan.get("playing") or {}).get("country") != "trap"
    base = 30 if acoustic else 29

    def phrase(note):
        i = int(note[0]//16)
        return i - chart[i][0].i % 4

    result = []
    last = original = None
    for _, notes in groupby(line, phrase):
        bars = [(i, list(row)) for i, row in groupby(notes, lambda n: int(n[0]//16))]
        rows = [row for _, row in bars]
        options = [tuple(_positions(row, chart[i][0].root_pc)) for i, row in bars]
        end = bars[-1][0]
        following = None
        if destinations and end < len(destinations):
            target = theory.degree_pitch(plan["root"], plan["scale"], destinations[end])
            # The arranger already knows the next chord even at a preview
            # cutoff. Do not take the next attack from a truncated score.
            following = [(0, 0, base+(target-base) % 12, 0, None)]

        # The choice for each bar depends only on its immediate neighbour.
        # Keep the cheapest way to reach each grip, then price its exit.
        best = rows
        if any(len(o) > 1 for o in options):
            paths = [(0., ())]
            for j, choices in enumerate(options):
                prior = rows[j-1] if j else original
                near = prior and int(prior[0][0]//16)+1 == bars[j][0]
                candidates = []
                for row in choices:
                    routes = []
                    for score, path in paths:
                        if near:
                            score += _join(path[-1] if j else last, row, prior, rows[j])
                        routes.append((score, path))
                    cost, path = min(routes, key=lambda pair: pair[0])
                    cost += _effort(rows[j], row)
                    if following and j == len(options)-1:
                        cost += .58*_join(row, following, rows[j], following)
                    candidates.append((cost, path+(row,)))
                paths = candidates
            best = min(paths, key=lambda pair: pair[0])[1]
        result.extend(n for row in best for n in row)
        last, original = best[-1], rows[-1]
    return result
