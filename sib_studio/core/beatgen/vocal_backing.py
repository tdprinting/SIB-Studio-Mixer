"""Portable accompaniment for a vocal performance.

A bar holds three 16th-note masks (voice, accents, entries), dynamics,
a diatonic chord and a contour sign. The score has no dependency on the
singer's recording, its location or the desktop analyser.
"""
from __future__ import annotations

import numpy as np

from . import drums, phrases


def rows(plan):
    fit = plan.get("vocal_fit")
    return fit["bars"] if fit and fit.get("version") == 1 else ()


def after_take(plan):
    """First empty bar after the entire take. Mid-song breaths are still vocal bars."""
    fit = plan.get("vocal_fit")
    if (not fit or fit.get("performance") != 1 or not fit.get("call")
            or not fit.get("follow_chords", True)):
        return None
    data = rows(plan)
    for i in reversed(range(len(data))):
        if data[i][0]:
            return i+1 if i+1 < len(data) else None
    return None


def validate(plan):
    fit = plan.get("vocal_fit")
    if fit is None:
        return
    if isinstance(fit, dict) and fit.get("version") == 1:
        bars = fit.get("bars")
        call = fit.get("call", ())
        valid = (isinstance(call, (tuple, list)) and len(call) <= 6 and
                 all(isinstance(pair, (tuple, list)) and len(pair) == 2 and
                     all(type(i) is int for i in pair) and 0 <= pair[0] < 32 and -1 <= pair[1] <= 11
                     for pair in call) and all(b[0]-a[0] >= 2 for a,b in zip(call, call[1:])))
        if valid and isinstance(bars, (list, tuple)) and 1 <= len(bars) <= 256 and all(
                isinstance(row, (list, tuple)) and len(row) == 6
                and all(type(n) is int for n in row)
                and all(0 <= mask < 65536 for mask in row[:3])
                and 0 <= row[3] <= 100 and 0 <= row[4] < 7 and -1 <= row[5] <= 1
                for row in bars):
            return
    raise ValueError("This vocal accompaniment map is damaged or from a newer version of SIB.")


def harmony(plan, bar, original):
    data = rows(plan)
    if 0 <= bar.absolute < len(data) and plan["vocal_fit"].get("follow_chords", True):
        return data[bar.absolute][4]
    return original


def rhythm(plan, bar, kit, low):
    """Support one important accent with the rhythm section, leaving the backbeat fixed."""
    data = rows(plan)
    if not 0 <= bar.absolute < len(data) or not kit or "drums" in plan.get("edited_parts", ()):
        return kit, low
    mask, accents, entries, level, _, _ = data[bar.absolute]
    if not mask:
        return kit, low
    feet = [t for t, part, v in kit if part == "kick"]
    hands = [t for t, part, v in kit if part in ("snare", "clap", "rim") and v >= 77]
    # Keep downbeats, planned drum breaks, turnarounds and bass pickups.
    # A drum edit or a piano-roll bass edit always has the last word.
    written = ("bass" in plan.get("edited_parts", ()) or
               bar.role == "Hook" and (plan.get("rhythm") or {}).get("hook_edits"))
    end = min(14, int(bar.cut) - (2 if bar.last else 0))
    targets = [s for s in range(2, end) if (entries | accents) & (1 << s)
               and all(abs(s-t) >= 1.45 for t in hands)]
    targets.sort(key=lambda s: (not entries & (1 << s), s % 2, s))
    answer = targets[0] if targets else None
    if answer is not None and feet and not written:
        # A fitted entry moves attacks on the written grid. Its release
        # also has to fit the played interval after swing. Earlier maps
        # calculated both positions on the straight grid.
        fitted = plan["vocal_fit"].get("rhythm_version") == 2
        swing = drums.swing_for(plan) if fitted else 0.
        at = drums.apply_swing(answer, swing)
        locked = fitted and (plan.get("rhythm") or {}).get("bass") == "lock"

        def remaining(t, d):
            return min(t+d-answer, drums.apply_swing(t, swing)+d-at)

        def release(t, d):
            return min(d, answer-t-.04, at-drums.apply_swing(t, swing)-.04)

        near = min(feet, key=lambda t: abs(t-answer))
        moved = False
        if (near >= 2 and near < 14 and near % 4 and 0.8 <= abs(near-answer) <= 2.05
                and all(abs(t-answer) >= 2 for t in feet if t != near)
                and not any(abs(t-answer) < 1.25 and abs(t-near) > .1 for t, *_ in low)):
            # Land a kick and its paired note together. Preserve the note-off
            # wherever feasible and never drag a glide through another note.
            pair = [note for note in low if abs(note[0]-near) < .1]
            if not pair or all(g is None and remaining(t, d) >= .75 for t, d, m, v, g in pair):
                kit = [(answer if t == near and name == "kick" else t, name, v) for t, name, v in kit]
                low = [(answer, remaining(t, d), m, v, g) if abs(t-near) < .1 else
                       (t, release(t, d), m, v, g) if pair and t < answer else (t, d, m, v, g)
                       for t, d, m, v, g in low]
                moved = True
        if (not moved and len(feet) <= 3 and abs(near-answer) >= 2.75
                and (entries & (1 << answer) or level >= 70 and bar.i % 2)
                and (bar.cut == 16 or answer <= bar.cut-4)):
            # Auto can sustain through a new foot. Follow kick needs a
            # paired attack, so split a held root or leave a slide alone.
            clear = all(t >= answer+2 or t+d <= answer-.2 and drums.apply_swing(t, swing)+d <= at-.2
                        for t, d, *_ in low)
            if locked and not clear and all(t >= answer+2 or t < answer and g is None
                                             for t, d, m, v, g in low):
                low = [(t, release(t, d) if t < answer else d, m, v, g) for t, d, m, v, g in low]
                clear = True
            if not locked or clear:
                kit = [*kit, (answer, "kick", 83 + level//5)]
            if low and clear:
                pitch = min(range(24, 52), key=lambda m: (m % 12 != bar.root_pc, abs(m-low[0][2])))
                low = [*low, (answer, 1.65, pitch, 82 + level//8, None)]

    result = []
    for t, part, value in kit:
        bit = 1 << max(0, min(15, round(t)))
        if part == "kick":
            value = min(123, max(35, round(value*(.90+level*.0014)) + (6 if bit & accents else 0)))
        elif part in ("hat", "openhat", "shaker", "perc") and bit & mask:
            value = max(20, round(value*(.70 if bit & (accents | entries) else .87)))
        result.append((t, part, value))
    if not written:
        low = [(t, d, m, min(123, max(28, round(v*(.88+.0017*level)))
                         + (5 if accents & (1 << max(0, min(15, round(t)))) else 0)), g)
               for t,d,m,v,g in low]
    return sorted(result), sorted(low, key=lambda note: note[0])


def _length(t, end, swing):
    return max(.4, round(drums.apply_swing(end, swing)-drums.apply_swing(t, swing)-.23, 4))


def _answer(plan, bar, target, contour, direction, t, end, swing):
    """Play an actual breath, in the feel of the drummer, up to two beats."""
    theme = plan["seed"]
    index = (bar.phrase + bar.visit + theme) % len(contour)
    center = max(55, min(74, contour[index]))
    first = phrases.nearest(center, target, 54, 77)
    move = direction or (-1 if first < 65 else 1)
    options = [n for n in range(max(52, first-6), min(78, first+6)+1) if n != first and n % 12 in target]
    second = min(options, key=lambda n: (move*(n-first) > 0, abs(abs(n-first)-3)), default=first)
    mode = (theme//7 + bar.phrase + bar.visit + bar.i//2) % 4
    # Pick a straight or swung eighth, or let the backbeat go by before
    # answering. Avoid the exact same late pair at every line ending.
    start = t + (t % 2 if end-t >= 4 and mode != 1 else 0)
    if mode == 2 and end-start >= 6:
        start += 2
    end = min(end, start+8)
    weight = 60 + round(13*bar.energy)
    if end-start < 4 or mode == 0 or first == second:
        return [(start, _length(start, min(end, start+5), swing), first, weight)]
    if mode == 3 and end-start >= 7:
        return [(start, _length(start, start+2, swing), first, weight-4),
                (start+2, _length(start+2, start+4, swing), second, weight-11),
                (start+4, _length(start+4, end, swing), first, weight)]
    arrive = start+(3 if mode == 1 and end-start >= 5 else 2)
    return [(start, _length(start, arrive, swing), first, weight-6),
            (arrive, _length(arrive, end, swing), second, weight)]


def _recall(plan, output, chart, data, contour, swing):
    """Let an instrument recall the vocalist's accents after the take ends."""
    call = plan["vocal_fit"].get("call")
    if not call or not plan["vocal_fit"].get("follow_chords", True):
        return
    last = max((i for i, row in enumerate(data) if row[0]), default=len(chart))
    lead = output["melody"]
    untouched = set(getattr(lead, "solos", ()))
    busy = {int(t//16) for t, *_ in output["counter"]}
    lines = {}
    for i,(bar,target,parts) in enumerate(chart):
        if (i <= last or i in busy or i in untouched or "melody" not in parts
                or not target or not bar.cut):
            continue
        # Two bars identify the singer. On a later verse let the second
        # bar surface as a quieter, lower answer to the original figure.
        echo = bar.role == "Verse" and bar.visit and bar.i == 7
        if not (echo or bar.role == "Hook" and bar.i <= 1):
            continue
        cell = [(t%16, pc) for t,pc in call if t//16 == bar.i%2 and t%16 <= bar.cut-1.5]
        if not cell:
            continue
        prev = None
        for j,(step,pc) in enumerate(cell):
            aim = contour[(bar.i+2*j) % len(contour)]
            if echo:
                aim -= 5
            if prev is not None:
                aim = max(prev-5, min(prev+5, aim))
            choice = {pc} if pc in target else target
            m = phrases.nearest(max(55, min(75, aim)), choice, 53, 79)
            if m == prev and len(choice) > 1:
                m = phrases.nearest(m + (3 if aim >= m else -3), set(choice)-{m%12}, 53, 79)
            next_step = cell[j+1][0] if j+1 < len(cell) else bar.cut
            end = min(next_step, step + (3 if echo else 6 if pc >= 0 or bar.final_hook else 4))
            t = i*16+step
            lines.setdefault(i, []).append((t, _length(t, i*16+end, swing), m,
                                           (65 if echo else 86 if j == 0 else 77)))
            prev = m
    if lines:
        lead[:] = [n for n in lead if int(n[0]//16) not in lines]
        for notes in lines.values():
            lead.extend(notes)
        lead.sort(key=lambda n: n[0])


def arrange(plan, output, chart):
    """Give the lead player space at the ends of lines and leave the singer in front."""
    data = rows(plan)
    if not data:
        return
    edited = set(plan.get("edited_parts", ()))
    busy = [bool(row[0] & (1 << i)) for row in data for i in range(16)]
    # A one-sixteenth hole between words is still part of the line.
    busy = [v or 0 < i < len(busy)-1 and busy[i-1] and busy[i+1] for i,v in enumerate(busy)]
    for part in ("melody", "counter"):
        track = output[part]
        if part in edited or hasattr(track, "roles") or not track:
            continue
        keep = []
        for note in track:
            t,d,m,v = note
            index, step = int(t//16), max(0, int(t+.15))
            if index < 0 or index >= len(data) or step >= len(busy):
                keep.append(note)
                continue
            if busy[step]:
                # A restrained recurring downbeat identifies the song even
                # under a dense verse. Keep other replies for a real breath.
                if part == "melody" and t % 16 < 1 and not data[index][2] & 3:
                    keep.append((t, min(d, 1.75), m, max(25, round(v*.60))))
                continue
            space = next((s for s in range(step+1, min(len(busy), int(t+d)+2)) if busy[s]), None)
            if space is not None:
                d = min(d, space-t-.22)
            if d >= .55:
                keep.append((t,d,m,v))
        track[:] = keep

    # Rephrase a short fragment of this beat's own motif as a reply. A
    # falling vocal can cue a rising answer and the reverse. Never echo audio.
    if "melody" in edited or not plan.get("melody"):
        return
    lead = output["melody"]
    contour = [note[2] for note in plan["melody"][:5]]
    shaped = plan["vocal_fit"].get("performance") == 1
    swing = drums.swing_for(plan)
    if shaped:
        _recall(plan, output, chart, data, contour, swing)
    lines = [*lead, *output["counter"]]
    last = -64
    for i, (bar, target, parts) in enumerate(chart[:len(data)]):
        if not ({"melody", "melody_soft"} & parts) or not target or bar.cut < 6:
            continue
        base = i*16
        limit = base + int(bar.cut)
        if shaped:
            for t in range(max(base, last+18, 1), limit-2):
                if not busy[t-1] or busy[t]:
                    continue
                end = next((u for u in range(t+1, limit) if busy[u]), limit)
                end = min([end]+[int(s) for s,d,*_ in lines if s < end and s+d > t])
                if end-t < 3:
                    continue
                lead.extend(_answer(plan, bar, target, contour, data[(t-1)//16][5], t, end, swing))
                last = t
                break
            continue
        for t in range(base, limit-3):
            if (t < 1 or t-last < 18 or not busy[t-1] or any(busy[t:t+4])
                    or any(s < t+4 and s+d > t for s,d,*_ in lines)):
                continue
            direction = data[(t-1)//16][5] or (1 if plan["seed"] % 2 else -1)
            midi = contour[(i+plan["seed"]) % len(contour)]
            first = phrases.nearest(midi, target, 48, 87)
            second = phrases.nearest(first-direction*4, target, 48, 87)
            lead.extend([(t+.25, 1.36, first, 78), (t+2, 1.65, second, 69)])
            last = t
            break
    lead.sort(key=lambda n: n[0])


def ride(audio, sr, plan, part):
    """Subtle anticipatory fader moves under the singer, smoothed across breaths."""
    data = rows(plan)
    if not data or not len(audio) or not plan.get("vocal_pocket", True):
        return
    depth = {"melody": .26, "counter": .28, "chords": .16}.get(part)
    if depth is None:
        return
    step = 15.*sr/plan["bpm"]
    # Section previews carry the start on the same sixteenth clock as MIDI.
    start = (plan.get("_audition") or {}).get("start", 0)
    pressure = np.asarray([(0.45+level*.0055) if mask & (1 << i) else 0.
                           for mask, _, _, level, *_ in data for i in range(16)])
    gain = 1-depth*np.convolve(pressure, [.18, .52, .30], mode="same")
    ticks = (np.arange(len(gain))+.30-start)*step
    for offset in range(0, len(audio), 65536):
        block = audio[offset:offset+65536]
        block *= np.interp(np.arange(offset, offset+len(block)), ticks, gain, right=1.)[:, None]
