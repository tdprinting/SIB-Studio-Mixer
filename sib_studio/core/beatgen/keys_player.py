"""Accompany the written theme on one keyboard. All times are in sixteenths."""
from __future__ import annotations

from itertools import combinations
import re

from . import drums, song_bed, theory


def prepare(plan, chart, rows, source, swing):
    """Choose a hand for an automatic part. Leave edits and staged breaks alone."""
    d = plan["director"]
    band = d["band"]
    organ = plan["sounds"]["chords"] in ("live:organ", "live:drawbar")
    if (type(band.get("comping")) is not int or band["comping"] != 1 or not source
            or not (organ or plan["sounds"]["chords"] in song_bed._PIANO)
            or d.get("preserve") or plan.get("length") != "auto_song" or plan.get("density") == "original"
            or plan.get("fixed_harmony") and not d.get("vamp")
            or {"bass", "melody", "counter", "chords"}.intersection(plan.get("edited_parts", ()))
            or any(plan["design"].get(k) for k in ("omit_colors", "manual_comp", "chord_request",
                                                    "keyboard_ranges", "player_edits", "section_parts", "omit_parts"))):
        return
    actions = {i: action for a, n, action in d.get("staging", {}).get("cues", ()) for i in range(a, a+n)}
    breaks = {i for a, b in d.get("breaks", ()) for i in range(a, b)}
    jazz = d.get("signature") == "jazz"
    riff = not jazz and d.get("riff") == 1
    connected = not (jazz or riff) and (organ or plan["style"] in ("boombap", "rnb", "lofi", "westcoast")
                                      or band["kind"] == "float" and not d.get("vamp"))
    if not (jazz or riff or organ) and band["kind"] in ("roll", "cut"):
        return
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    # When the opening is a repeating keyboard figure, let the lower
    # finger hold through the upper player's pickup. A short or empty
    # opening keeps its original rests.
    count, body, _, late = d.get("prelude") or (0,)*4
    carry_time = (actions.get(0) == "keys" and (jazz or riff)
                  and count >= 4 and body >= 3 and late == 2
                  and plan.get("density") == "balanced" and not plan.get("direction")
                  and not plan.get("sketch") and not plan.get("vocal_fit")
                  and not plan.get("instrument_clip") and not plan.get("songbook")
                  and not re.search(r"\b(?:short|clipped|staccato|muted|dry|chopped|choppy)\b",
                                    plan.get("idea") or "", re.I))

    def play(bar, chord, bass, front, previous, cut):
        i = bar.absolute
        cue = actions.get(i)
        if (bar.role not in ("Intro", "Hook", "Verse") or cut < 4 or bar.root_pc is None
                or not set(bar.guides) <= chord or i in breaks
                or cue in ("floor", "bare", "tail", "expose", "distant", "fade")
                or cue in ("stabs", "pulse") and not bar.guides
                or cue == "answer" and rows[i][4] and "counter" in chart[i][2]):
            return
        # The arranger clears both front seats on a keys feature. A ghost
        # of the muted lead must not drive the piano into another register.
        if cue == "keys":
            front = []
        if not (jazz or riff or connected) and (front or cue in ("echo", "double")):
            return  # keep a moving keyboard answer under an active non-keyboard band
        change = bar.i == 0 or bar.root_pc != chart[i-1][0].root_pc
        model = source[bar.i % len(source)]
        if riff and bar.i % 4 < 2 and source[0]:
            model = source[0]
        return _line(bar, chord, bass, front, model, previous, cut, swing, band,
                     jazz, riff, connected, change, scale, cue, carry_time)
    return play


def _line(bar, chord, bass, front, model, previous, cut, swing, band,
          jazz, riff, connected, change, scale, cue, carry_time=False):
    origin = bar.absolute*16
    root = bar.root_pc
    intro = bar.role == "Intro"
    verse = bar.role == "Verse"
    phase = bar.i % 4
    touch = (band["touch"]+bar.visit+bar.phrase) % 3
    moving = bool(front) or cue in ("echo", "double")
    exposed = not moving and (intro or cue == "keys")
    level = 70 - 3*verse - 4*moving + 3*exposed - 9*(riff and moving and verse)
    last_low, last_top = previous or (None, None)
    notes = []

    def clock(step):
        return drums.apply_swing(step, swing)

    def room(m, start):
        """Release before a bass slide, a semitone or another player's hammer."""
        ends = [cut-.19]
        ends.extend(a-.16 for a, b, p in bass if b > start and m-p < 6)
        ends.extend(a-.16 for a, b, p in front if b > start and abs(m-p) in (0, 1, 13, 25))
        return min(ends)-start

    def write(t, span, m, v):
        start = clock(t)
        span = min(span, room(m, start))
        if span < .58:
            return
        for j, (a, dur, p, vel) in enumerate(notes):
            if abs(m-p) not in (0, 1, 2, 13, 25):
                continue
            at = clock(a-origin)
            if at > start:
                span = min(span, at-start-.16)
            elif start-at < .8:
                return
            elif at+dur > start-.16:
                notes[j] = (a, round(start-at-.16, 3), p, vel)
        if span >= .58:
            notes.append((round(origin+t, 3), round(span, 3), m, v))

    # A one-bar riff can belong to this player for the first four bars.
    # Keep the saved weak-beat passing note only when it resolves by step
    # into this harmony. No new passing notes or implied chord changes.
    carry = riff and exposed and 2 <= len(model) <= 4
    if carry:
        pitches = [n[2] for n in model]
        shift = min((-24, -12, 0, 12, 24), key=lambda x: abs(max(pitches)+x-69))
        for j, (at, length, m, v) in enumerate(model):
            t = at % 16
            passing = (0 < j < len(model)-1 and t % 4 and length < 2.6 and m % 12 in scale
                       and abs(m-model[j+1][2]) <= 2 and model[j+1][2] % 12 in chord
                       and model[j-1][2] % 12 in chord)
            if (m % 12 not in chord and not passing) or not 55 <= m+shift <= 74:
                return
            gate = min(length, clock(model[j+1][0] % 16)-clock(t)-.15) if j+1 < len(model) else length
            write(t, gate, m+shift, max(48, min(88, v-4+3*intro)))
        if len(notes) != len(model):
            return
        # Keep both left-hand fingers behind even the quiet passing note.
        level = min(level, min(n[3] for n in notes))

    # In a repeating harmony play off the second accent of the call.
    # A change underneath a singer gets its first voicing earlier.
    accents = [t % 16 for t, *_ in model if 3 <= t % 16 <= 10]
    pulse = accents[0] if accents else min(band["cells"][phase % 2][1:], key=lambda t: abs(t-6))
    entry = 0.
    if jazz and phase % 2 and not change:
        entry = 2. if pulse >= 5 else 1.
    elif connected and not intro and bass and phase == 1:
        entry = 2. if touch != 2 else 3.
    elif verse and not change and phase == 2 and bass:
        entry = 2. if pulse != 3 else 1.
    elif not change and not intro and moving and phase == 1 and bass:
        entry = 3. if touch == 1 else 2.
    if entry+2 > cut:
        entry = 0.
    at = clock(entry)
    held = connected and intro
    gate = (14.9 if held else 6.4+phase*.7 if connected else 2.82 if jazz else
            6.7 if riff else 5.2+touch)
    if bar.last and bar.next_hook:
        gate = min(gate, 9.)
    if carry:
        gate = min(gate, max(3.1, notes[-1][0]-origin+1.85))
    # Find a compact inversion with a third and the specified colour.
    # A bass underneath frees the thumb to play a third or seventh.
    target = max(52, min(57, band["register"]-4)) - 2*bool(riff)
    top = 65 if not moving else 60
    if model and not moving:
        top += max(-2, min(2, (model[0][2]-65)//2))
    if carry:
        top = min(n[2] for n in notes)-5
        target = min(target, top-6)
    available = [m for m in range(max(45, target-6), min(72, top+6))
                 if m % 12 in chord and room(m, at) > 1.7
                 and all(m <= p-3 and p-m not in (13, 25) for _, _, p, _ in notes)]
    guide = set(bar.guides) - {n[2] % 12 for n in notes}
    # A requested colour can clash with the top of a falling riff. Let
    # it answer after the line releases instead of dropping it two octaves.
    if carry and guide and not guide <= {m % 12 for m in available}:
        t = max(t-origin+d for t, d, *_ in notes)+.31
        for pc in sorted(guide):
            write(t, 2.28, 57+(pc-57) % 12, level-10)
        guide -= {n[2] % 12 for n in notes}
    width = 2 if moving or carry or verse and not jazz else 3
    best = None
    for size in ((width,) if carry else (width, 5-width)):
        for hand in combinations(available, size):
            low, high = hand[0], hand[-1]
            if (high-low > 14 or high-low in (12, 13) or any(b-a < 3 for a, b in zip(hand, hand[1:]))
                    or low < 50 and hand[1]-low < 5):
                continue
            pcs = {m % 12 for m in hand}
            if not guide <= pcs:
                continue
            third = any((m-root) % 12 in (3, 4) for m in pcs)
            cost = (abs(low-target)+.8*abs(high-top)+4*(not third and not carry)
                    + 7*(root not in pcs and not bass) + 2*(root in pcs and bool(bass))
                    + .3*abs(high-low-9))
            for m, prev in ((low, last_low), (high, last_top)):
                if prev:
                    cost += .6*abs(m-prev)+2*max(0, abs(m-prev)-6)
            if moving:
                cost += 3*sum(abs(m-p) in (2, 11) for m in hand for a, b, p in front if a < at+gate and b > at)
            if best is None or cost < best[0]:
                best = cost, hand
        if best:
            break
    if best is None:
        return
    hand = best[1]
    spread = .038 if jazz else .072 if connected else .048
    for j, m in enumerate(hand):
        high = j == len(hand)-1
        span = gate - (.3 if high else .14*j) - (1.45 if verse and not high and not jazz else 0)
        if carry_time and not moving:
            span = max(span, (4.4 if high else 6.9 if j else 9.1)-entry)
        # Keep a finger down across a change without sustaining every
        # hammer. A delayed lead gives the top of the grip its own pickup.
        offset = j*spread
        if held and j == 1:
            span -= 3.5
        if high and exposed and not (jazz or carry) and model and 1 <= model[0][0] % 16 <= 3:
            offset = model[0][0] % 16
        write(entry+offset, span, m, level+(5 if high else -4)-8*carry)
    if not any(n[2] in hand for n in notes):
        return

    # Leave a late opening in every other bar for the existing upper
    # answer, and let the melodic player have the turning point alone.
    if jazz and phase != 3 and not (moving and phase == 1):
        late = (10 if intro and phase == 1 else max(5, min(10, pulse)))
    elif held and not moving and len(model) > 2 and phase in (0, 2):
        late = max(5, min(12, model[2][0] % 16))
    elif connected and not moving and (phase % 2 if intro else phase == 1):
        late = 10 if pulse <= 6 else 12
    elif not (jazz or connected or carry) and not moving and phase != 3:
        late = max(4, min(10, pulse))
    else:
        late = None
    if late and all(abs(a-clock(late)) > 1.25 for a, _, _ in front):
        aim = (min(model, key=lambda n: abs(n[0] % 16-late))[2]
               if model else hand[-1]+4*band["turn"])
        choices = [m for m in available if 2 < abs(m-hand[-1]) <= 7 and m > hand[0]+3
                   and m not in hand and room(m, clock(late)) > 1]
        if choices:
            note = min(choices, key=lambda m: (m % 12 != aim % 12, abs(m-aim)))
            # Make room with the inside finger, never a fourth simultaneous key.
            if len(hand) == 3:
                for j, (t, dur, m, v) in enumerate(notes):
                    if m == hand[1]:
                        gap = clock(late)-clock(t-origin)-.15
                        if gap > .65:
                            notes[j] = (t, round(min(dur, gap), 3), m, v)
            write(late, 1.85 if jazz else 3.6, note, level+3-3*bool(phase % 2))
            if jazz and not moving and phase % 2 == 0:
                inside = next((m for m in reversed(hand) if 3 <= note-m <= 9), None)
                if inside:
                    write(late+.047, 1.55, inside, level-7)
                if intro and late <= 7:
                    write(late+3.54, 1.32, hand[-1], level-9)
    elif carry and phase in (1, 2) and not bar.last:
        # A quiet echo between statements, below the hook's last note.
        t = max(10., notes[len(model)-1][0]-origin+notes[len(model)-1][1]+.28)
        if t < 12.4:
            write(t, 1.85, hand[-1], level-14)
    if (carry_time and not moving and not bar.last and cut >= 15 and not front
            and cue not in ("answer", "stabs", "pulse") and notes
            and max(n[0] for n in notes) < origin+10.5):
        # Answer the first voicing once inside the last beat. Keep it
        # below the top of the riff. The next phrase owns the pickup.
        step = 12 if 12 in band["cells"][phase % 2] else 11
        if not phase % 2 or not verse:
            pitch = hand[0 if phase % 2 else 1]
            write(step, 2.95 if not (phase % 2) else 2.1, pitch, level-7)
    if not set(bar.guides) <= {n[2] % 12 for n in notes}:
        return
    return sorted(notes, key=lambda n: (n[0], n[2])), (hand[0], hand[-1])
