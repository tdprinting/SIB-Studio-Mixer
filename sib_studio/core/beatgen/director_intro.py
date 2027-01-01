"""Let an unaccompanied opening carry the pulse into the band entrance.

Compare the written intro with the guitar or keyboard actually left after
staging. An answer belongs in a gap. Never overlay an active rhythm section,
write another tune, or replace the hook's requested number of notes.
"""
from __future__ import annotations

import re

from . import director_band, director_score, drums, phrases, registers

_SUSTAIN = ("live:strings", "live:solo", "live:cello", "live:horn", "sf:0:48", "sf:0:49",
            "sf:0:50", "sf:0:51", "synth:strings", "synth:pad")
_KEYBOARD = (*director_band.KEYS, "live:felt", "live:chimes", "live:handpan", "live:pizz")
_SOLO = re.compile(r"\b(?:(?:solo|empty|bare|sparse|minimal|stripped|quiet|silent|unaccompanied|drum only|a cappella)"
                   r" (?:[a-z0-9]+ ){0,2}(?:intro|opening)|(?:intro|opening) (?:with )?"
                   r"(?:only|just|solo|bare|sparse|empty|silent|unaccompanied)|"
                   r"no (?:intro|chords|extra notes|intro answers)|(?:only|just) (?:a |the )?"
                   r"(?:piano|keys|guitar|melody|lead|bells?) (?:at the start|to start|first|intro)|"
                   r"without (?:any )?(?:accompaniment|chords)|no (?:backing|second) (?:part|instrument))\b")


def choose(plan, ask, source):
    """Save a tiny performance brief. Playback never needs the study library."""
    d = plan["director"]
    script = d.get("staging")
    if (not script or not d.get("layout") or d["layout"][0][0] != "Intro" or d["layout"][0][1] < 2
            or ask.get("keep") or ask.get("hold_first") or ask.get("figure") == "off"
            or ask.get("story") == "pluck" or not free(plan)):
        return
    text = " ".join((plan.get("idea") or "").casefold().replace("-", " ").split())
    sparse = re.search(r"\b(?:sparse|minimal|bare|solo|unaccompanied) intro\b", text)
    interlock = re.search(r"\b(?:interlocking (?:intro|opening)|(?:build|open|start) "
                          r"(?:the intro )?(?:around|with) (?:the |a )?(?:motif|theme|hook|melody))\b", text)
    if (sparse or interlock) and re.search(
            r"\b(?:no|avoid|skip|without|don't|do not) (?:an? |the )?"
            r"(?:interlocking|sparse|minimal|bare|solo|unaccompanied) (?:intro|opening)\b", text):
        return
    if sparse or (interlock and not _SOLO.search(text)):
        # An explicit opening changes only this intro. Even where the study
        # starts with a hook, never bury the request in another section.
        width = d["layout"][0][1]
        if width <= 32:
            later = [[max(i, width), i+n-max(i, width), k] for i, n, k in script["cues"] if i+n > width]
            if len(later) < 128:
                script["cues"] = [[0, width, "expose"], *later]
                if sparse and not ask.get("through"):
                    for row in d["parts"][:width]:
                        row[0] = row[1] = row[4] = 0
    if _SOLO.search(text):
        return
    brief = [4, 4, 2, 2] if interlock else (source or {}).get("intro")
    if not brief:
        if source or not any(i == 0 and name == "expose" for i, _, name in script["cues"]):
            return
        # A singer's space is mostly in the verse. A lone opening can set
        # the tempo with one or two strokes before the kick comes in.
        brief = [3, 2, 1, 1]
    d["prelude"] = list(brief)


def free(plan):
    cfg = plan.get("design") or {}
    return (not any(plan.get(k) for k in ("vocal_hook", "instrument_clip", "vocal_fit", "custom_sections",
                                         "songbook", "sketch", "reference"))
            and not any(cfg.get(k) for k in ("omit_parts", "section_parts", "manual_comp", "keyboard_ranges",
                                             "chord_request"))
            and plan.get("density") == "balanced" and plan.get("direction") != "switch"
            and (plan.get("guitar") or {}).get("solo") != "on"
            and not set(plan.get("edited_parts", ())).intersection(("chords", "melody", "counter"))
            and not (plan.get("director") or {}).get("preserve"))


def _pitch(target, chord, line, low, high):
    """Avoid a semitone against a held note, also across octaves."""
    active = [n[2] for n in line]
    keys = [p for p in range(low, high+1) if p % 12 in chord and
            all((p-note) % 12 not in (1, 11) and abs(p-note) > 2 for note in active)]
    if keys:
        return min(keys, key=lambda p: (abs(p-target), p))


def _strings(line, bar, chord, origin, end):
    """A single long guide tone, changing register as the lead goes up."""
    top = min((n[2] for n in line), default=72)
    root = bar.root_pc
    preferred = {pc for pc in chord if (pc-root) % 12 in (3, 4)}
    pitch = _pitch(min(63, top-9), preferred or chord, line, 49, min(69, top-5))
    if pitch is None:
        pitch = _pitch(58, chord, line, 48, 66)
    if pitch is not None:
        # Let the piano land first when it plays beat one.
        start = 2 if any(t-origin < 1.5 for t, *_ in line) else 0
        return [(origin+start, min(14.2, end-start-.48), pitch, 47 if bar.i % 2 else 54)]
    return []


def _keyboard(line, chord, bar, d, end, swing):
    """Derive an inner answer from the written lead and its two-bar rhythm."""
    count, body, down, late = d["prelude"]
    origin = bar.absolute*16
    onsets = sorted({round(n[0]-origin) for n in line})
    number = min(3, max(0, count-len(onsets)))
    if not number:
        return []
    # Bring back the same rhythm on bar three. Clear the last eighth
    # before the full band. A close or sustained call needs less answering.
    cells = (d.get("band") or {}).get("cells")
    taps = list(cells[bar.i % 2]) if cells else []
    starts = ([0] if down else []) + ([12] if late else []) + [8]
    starts += taps + ([6, 10, 4] if bar.i % 2 else [4, 6, 10])
    chosen = []
    for t in dict.fromkeys(starts):
        if t > min(12 if bar.last else 14, end-2):
            continue
        if any(abs(t-s) < 2 for s in onsets+chosen):
            continue
        if t < 4 and not down or t >= 12 and not late:
            continue
        chosen.append(t)
        if len(chosen) == number:
            break
    notes = []
    guide = line[0][2]
    old = None
    for j, at in enumerate(sorted(chosen)):
        # Step back below the melody. Answer its contour in contrary motion.
        direction = 1 if (line[-1][2] < guide) != bool(bar.i % 2) else -1
        aim = min(69, max(55, guide-9)) if not j else old+direction*(4 if j == 1 else -3)
        near = [n for n in line if n[0]-origin < at+3.7 and n[0]-origin+n[1] > at]
        pitch = _pitch(aim, bar.guides, near, 51, 72) if bar.guides and not j else None
        if pitch is None:
            pitch = _pitch(aim, chord, near, 51, 72)
        if pitch is None:
            break
        old = pitch
        stop = min([end-.28]+[drums.apply_swing(t, swing)-.19 for t in chosen if t > at])
        duration = min(1.24+.39*body, stop-drums.apply_swing(at, swing))
        if duration < .42:
            continue
        level = max(36, min(68, round(max(n[3] for n in line)*(.77 if not j else .62))))
        notes.append((origin+at, round(duration, 3), pitch, level))
    return notes


def _mallet(plan, line, chord, bar, end, swing):
    """A two-bar ostinato for the exposed lead using its own notes and fingering.

    The three notes of a requested hook are still the three notes of the
    hook. Here the player repeats some attacks to set the time on their own.
    """
    d = plan["director"]
    target, body, strong, late = d["prelude"]
    regular = target >= 6 and body < 3
    if regular:
        patterns = ((0, 4, 6, 10, 12, 14), (0, 4, 6, 8, 12))
    elif d.get("theme", (None,))[0] in ("push", "skip"):
        patterns = ((0, 3, 6, 10), (0, 4, 7, 12))
    else:
        patterns = ((0, 6, 10, 14), (0, 6, 12))
    offset = bar.absolute*16
    existing = {round(n[0]-offset) for n in line}
    model = [pitch for t, _, pitch, *_ in plan["melody"] if t < 32]
    if not model:
        return
    lo, hi = registers.lead_bounds(plan["sounds"]["melody"])
    # Keep the quick answer in the same hand. Set a home pitch before
    # taking the same small step on the next chord.
    home = line[0][2]
    lo, hi = max(lo, home-7), min(hi, home+7)
    if lo > hi or not [p for p in range(lo, hi+1) if p % 12 in chord]:
        return
    slots = []
    for t in patterns[bar.i%2]:
        if len(existing)+len(slots) >= min(target, 6):
            break
        if (t < 2 and not strong or t > 10 and not late or t+1.2 >= end
                or bar.last and t >= 12 or any(abs(t-at) < 2 for at in existing)):
            continue
        slots.append(t)
    strength = max(n[3] for n in line)
    for j, t in enumerate(slots):
        ring = min([s for s in existing if s > t] or [end])-t
        prev = max((n for n in line if n[0] <= offset+t), default=None)
        degree = (j + bar.i % 2) % len(model)
        aim = model[degree]
        if t == 0:
            aim = max(lo, home-(5 if regular else 3))
        elif j == 1:
            aim = home+(3 if bar.i % 2 == 0 else -4)
        pitch = phrases.nearest(aim, chord, lo, hi)
        if prev and prev[2] == pitch and prev[0]+prev[1] > offset+t-.27:
            continue
        stop = min(end, min([s for s in slots if s > t] or [end]), t+ring)
        duration = min(1.18 if regular else 2.32, drums.apply_swing(stop, swing)-drums.apply_swing(t, swing)-.35)
        if duration < .5:
            continue
        stress = .97 if not t else .91 if t == 10 else .78 if t in (6, 7, 14) else .86
        yield (offset+t, round(duration, 3), pitch, min(93, max(46, round(strength*stress))))


def _recall(plan, i, line, chord, end, swing, strong):
    """When the accompaniment takes over, let one call reach across the seam."""
    first = sorted((n for n in plan["melody"] if 0 <= n[0] < 32), key=lambda n: n[0])
    if not first:
        return []
    lo, hi = registers.lead_bounds(plan["sounds"]["melody"])
    offset = i*16
    model = [n for n in first if int(n[0]//16) == i % 2] or first[:1]
    result = []
    for at, _, pitch, v, *_ in model[:2 if strong else 1]:
        local = round(at % 16)
        if (local > end-2 or any(abs(n[0]-offset-local) < 1.5 for n in line+result)):
            continue
        pitch = _pitch(pitch, chord, line, lo, hi)
        if pitch is None:
            continue
        duration = min(2.7, end-drums.apply_swing(local, swing)-.28)
        if result:
            t, length, prior, vel = result[-1]
            gap = drums.apply_swing(local, swing)-drums.apply_swing(t-offset, swing)
            if gap < .8:
                continue
            result[-1] = (t, min(length, round(gap-.34, 3)), prior, vel)
        result.append((offset+local, round(duration, 3), pitch, max(50, min(77, round(v*.9)))))
    return result


def play(plan, out, chart, rows):
    d = director_score.read(plan)
    if not d.get("prelude") or not d.get("staging") or not rows or not free(plan):
        return
    swing = drums.swing_for(plan)
    sounds = plan["sounds"]
    cells = d["prelude"]
    cues = {k: mode for start, width, mode in d["staging"]["cues"] for k in range(start, start+width)}
    if not cues:
        return
    front = out["melody"]
    keys = out["chords"]
    initial = len(front), len(keys)
    voices = {k: director_band._by_bar(out[k], len(chart)) for k in director_score.LANES}
    for i, (bar, chord, seats) in enumerate(chart[:8]):
        if bar.role != "Intro":
            break
        end = min(bar.cut, rows[i][-1])
        if (end < 12 or not chord or bar.root_pc is None or
                not rows[i][2] or not rows[i][3] or not {"melody", "chords"} <= seats or
                (plan.get("design") or {}).get("player_edits", {}).get(f"{bar.role}/{bar.visit}") or
                i in getattr(front, "solos", ()) or i in getattr(keys, "solos", ()) or
                voices["counter"][i] or voices["bass"][i] or
                any(key in ("kick", "snare", "clap", "rim", "snap") for _, key, _ in voices["drums"][i])):
            continue
        line, bed = voices["melody"][i], voices["chords"][i]
        if cues.get(i) == "expose" and line and not bed and len(line) <= 3:
            if d.get("string_touch") or d.get("riff"):
                continue
            if (sounds["melody"] in ("live:vibes", "live:kalimba", "live:pizz", "live:marimba",
                                    "live:handpan", "live:dantranh", "live:mando", "live:banjo")
                    and cells[0] >= 3 and cells[1] <= 3):
                front.extend(_mallet(plan, line, chord, bar, end, swing))
            elif sounds["chords"] in _SUSTAIN and cells[1] >= 2:
                keys.extend(_strings(line, bar, chord, 16*i, end))
            elif sounds["chords"] in _KEYBOARD and (cells[0] >= 3 or len(line) == 1):
                keys.extend(_keyboard(line, chord, bar, d, end, swing))
        elif (cues.get(i) == "keys" and bed and not line and cells[0] >= 3
              and sounds["melody"] in _KEYBOARD and not d.get("riff")
              and (sounds["chords"] in _SUSTAIN or d.get("signature") == "jazz")
              and len({round(t) for t, *_ in bed}) <= 3):
            front.extend(_recall(plan, i, bed, chord, end, swing, sounds["chords"] in _SUSTAIN))
    # The order of notes at a shared time is a voicing instruction. A
    # new pickup may precede them, but must never reverse a later strum.
    for count, notes in zip(initial, (front, keys)):
        if len(notes) != count:
            notes.sort(key=lambda n: n[0])
