"""Short horn calls. Rearticulate an existing voice, never add a layer."""
from __future__ import annotations

import re

from . import director_band, director_pocket, director_rhythm, director_score, drums

_HORNS = {"live:brass", "live:trumpet", "live:horn", "synth:velvet",
          "sf:0:56", "sf:0:57", "sf:0:59", "sf:0:60", "sf:0:61"}
_SLOW = {"live:horn", "sf:0:60", "synth:velvet"}
# Each figure has a recurring front and two related answers. The holes
# around the main hand leave room for the snare and the rapper's consonants.
_CALLS = (
    ((0, 2, 4, 6, 10, 14), (0, 2, 6, 10, 12, 14)),
    ((0, 3, 6, 10, 12, 14), (0, 3, 6, 10, 13)),
    ((0, 2, 5, 7, 10, 13), (0, 2, 5, 9, 12, 14)),
    ((0, 3, 5, 9, 11, 14), (0, 3, 5, 9, 13)),
    ((0, 2, 4, 7, 11, 14), (0, 2, 4, 7, 10, 13)),
    ((0, 2, 6, 8, 10, 14), (0, 2, 6, 8, 11, 14)),
)


def _player(plan):
    return next((key for key in ("melody", "chords", "counter")
                 if plan.get("sounds", {}).get(key) in _HORNS), None)


def requested(plan, *, prefer=False):
    """Require both an actual player and a request for horn articulation."""
    if plan.get("style") not in director_rhythm._STYLES or not _player(plan):
        return False
    text = (plan.get("idea") or "").lower().replace("-", " ")
    player = r"(?:brass|horns?|trumpets?|trombones?)"
    hits = r"(?:stabs?|hits?|punches|shots?|staccato|riffs?|jabs?)"
    modifiers = r"(?:(?:a|any|more|short|open|muted|french|loud|clipped|syncopated|staccato) ){0,2}"
    if re.search(r"\b(?:no|without|avoid|skip|long|sustained|legato|smooth) "
                 rf"{modifiers}(?:{player}|stabs?)\b|"
                 r"\b(?:keep the (?:melody|hook)|no new melody|same melody|let (?:it|the notes) ring)\b", text):
        return False
    return prefer or bool(re.search(rf"\b{player}(?: (?:section|lead|chord|hook))?,? {hits}\b|"
                          rf"\b{hits} (?:on|with|from) (?:\w+ )?{player}\b|"
                          rf"\b(?:short|staccato|clipped|punchy|rhythmic|syncopated) {modifiers}{player}\b", text))


def _call(plan):
    # Choose from the same accents as the drummer, independent of preview
    # bounds and of later piano roll or sequencer edits.
    d = plan["director"]
    fast = plan.get("style") in director_rhythm._TRAP
    seed = (plan.get("rhythm") or {}).get("seed", plan["seed"])
    grid = director_rhythm._groove(plan)
    if not d.get("groove"):
        grid = director_pocket.original(grid, seed, fast)
    brief = d.get("drum_brief", {})
    if "feet" in brief or "push" in brief:
        from . import director_requests
        pair = director_requests._pattern(d, brief, seed)
        grid = dict(grid, kick=[.5*sum(s in line for line in pair) for s in range(16)])
    back = (8,) if d.get("half", fast) else (4, 12)

    def fit(i):
        return sum(grid["kick"][s] + .15*grid["hat"][s] - .75*(s in back)
                   for line in _CALLS[i] for s in line) + (.29 if i == seed%len(_CALLS) else 0)
    choice = max(range(len(_CALLS)), key=fit)
    if choice == 0 and 106 <= plan["bpm"] <= 160 and sum(grid["hat"]) > 1.3:
        return ((0, 2, 4, 6, 10, 12, 14), (0, 2, 4, 6, 9, 12, 14))
    return _CALLS[choice]


def _turn(source, chord, direction):
    options = [source+j for j in range(-5, 6)
               if 2 <= abs(j) and 54 <= source+j <= 78 and (source+j)%12 in chord]
    return min(options, key=lambda k: abs(k-source-3*direction), default=source)


def _phrase(line, cell, chord, bar, cut, t0, replies, kicks, sparse):
    """Anchor the written pitches in order. Light restrikes use local chord tones."""
    # Respect a late entrance, a cutoff and any existing sax or vocal answer.
    first = line[0][0]-t0
    strokes = [s for s in cell if first-.55 <= s < cut-.9]
    if sparse or bar.last:
        strokes = [s for j, s in enumerate(strokes) if j != 1 and (not bar.last or s <= 11)]
    if sparse and len(strokes) > 4:
        strokes = [s for s in strokes if s%4 or s == 0][:4]
    if len(strokes) < len(line):
        return line
    start = 0
    anchors = {}
    for i, note in enumerate(line):
        end = len(strokes)-(len(line)-i)+1
        place = min(range(start, end), key=lambda j: abs(strokes[j]+t0-note[0]))
        anchors[place] = note
        start = place+1

    def occupied(at):
        return any(t-1.9 < at < t+d+.35 for t, d, *_ in replies)

    if any(abs(t0+strokes[j]-note[0]) > 3.1 or occupied(t0+strokes[j]) for j, note in anchors.items()):
        return line
    result = []
    peak = max(n[3] for n in line)
    home = line[0][2]
    direction = 1 if (bar.i//2+bar.visit)%2 == 0 else -1
    for j, s in enumerate(strokes):
        at = t0+s
        if j in anchors:
            _, _, m, v = anchors[j]
        else:
            if not result or occupied(at):
                continue
            m = result[-1][2]
            if m%12 not in chord:
                continue
            # A two-note answer to a held tone. Broader lines return to
            # their first pitch instead of improvising over the changes.
            if len(line) == 1:
                if j in (2, 3):
                    m = _turn(home, chord, direction)
                else:
                    m = home
            elif s >= 10 and home%12 in chord and abs(home-m) <= 7:
                m = home if j != len(strokes)-1 else line[-1][2]
            if m%12 not in chord:
                continue
            v = round(peak*(.91 if s in kicks else .80 if j%2 else .87))
        result.append((at, 2., m, max(1, v)))
    return result or line


def _tongue(line, kicks, t0, cut, bpm, swing, slow):
    result = []
    for i, (t, length, m, v) in enumerate(line):
        local = t-t0
        strong = round(local) in kicks or local == 0
        ms = (116 if strong else 93) + (43 if slow else 0) + (14 if i == len(line)-1 else 0)
        # Stop on both the written and the swung clock. Leave a breath
        # before the next attack, even with the player's timing disabled.
        gap = min(cut-local, cut-drums.apply_swing(local, swing))
        nxt = next((n[0] for n in line[i+1:] if n[0] > t+.40), None)
        if nxt is not None:
            gap = min(gap, nxt-t, drums.apply_swing(nxt, swing)-drums.apply_swing(t, swing))
        duration = min(length, ms*bpm/15000., gap*.66)
        if duration >= .12:
            result.append((t, round(duration, 3), m, min(119, max(1, round(v*(1.10 if strong else 1.04))))))
    return result


def _breath(line, start, bpm, swing):
    """Lean into one repeated attack, then breathe before the next answer."""
    if len(line) < 5:
        return line
    for j in range(min(3, len(line)-2)):
        t, duration, pitch, level = line[j]
        next_t, _, answer, _ = line[j+1]
        if not (pitch == answer and t-start < 5 and 1.8 <= next_t-t <= 2.2):
            continue
        end = min(next_t-t, drums.apply_swing(next_t, swing)-drums.apply_swing(t, swing))
        hold = min(end*.86, .169*bpm/15.)
        if hold > duration:
            line[j] = (t, round(hold, 3), pitch, min(119, level+3))
            break
    return line


def _register(plan, by_bar, chart, rows, solos):
    """Use the body of the open trumpet. Move a whole two-bar call together."""
    if (plan["sounds"]["melody"] != "live:brass" or plan["director"].get("opening")
            or plan.get("octaves", {}).get("melody")
            or re.search(r"\b(?:high|soaring|upper|bright)\b", plan.get("idea") or "", re.I)):
        return
    for i, (bar, _, _) in enumerate(chart):
        if bar.i%2 or bar.role not in ("Intro", "Hook"):
            continue
        pair = range(i, min(len(chart), i+min(2, bar.size-bar.i)))
        if any(j in solos or not rows[j][3] or min(rows[j][-1], chart[j][0].cut) < 1 or
               not director_score._open_lane(plan, chart[j][0], "melody", chart[j][2]) for j in pair):
            continue
        notes = [n for j in pair for n in by_bar[j]]
        if notes and all(len(n) == 4 and 65 <= n[2] <= 83 for n in notes):
            for j in pair:
                by_bar[j] = [(t, d, m-12, v) for t, d, m, v in by_bar[j]]


def apply(plan, out, chart, rows):
    """After the Director's staging, before transposition and the player pass."""
    d = director_score.read(plan)
    key = _player(plan)
    design = plan.get("design") or {}
    if (d.get("signature") != "brass" or d.get("preserve") or d.get("mode") == "classic"
            or not key or not out.get(key)
            or not chart or not rows or len(rows) < len(chart) or not director_rhythm._enabled(plan)
            or plan.get("direction") == "switch" or key in plan.get("edited_parts", ())
            or design.get("section_parts") or design.get("omit_parts")
            or key == "chords" and (design.get("manual_comp") or design.get("keyboard_ranges"))):
        return
    lane = director_score.LANES.index(key)
    notes = out[key]
    by_bar = director_band._by_bar(notes, len(chart))
    replies = director_band._by_bar(out.get("counter", ()), len(chart))
    kits = director_band._by_bar(out.get("drums", ()), len(chart))
    swing = drums.swing_for(plan)
    cells = _call(plan)
    slow = plan["sounds"][key] in _SLOW
    solos = set(getattr(notes, "solos", ())) | set(getattr(out.get("counter"), "solos", ()))
    if key == "melody":
        _register(plan, by_bar, chart, rows, solos)
    chords = director_band._by_bar(out.get("chords", ()), len(chart))
    for i, (bar, chord, parts) in enumerate(chart):
        line = by_bar[i]
        cut = min(rows[i][-1], bar.cut)
        if (not line or not rows[i][lane] or not chord or cut < 1 or i in solos or len(line) > 48
                or bar.role == "Outro" and bar.last
                or not director_score._open_lane(plan, bar, key, parts)
                or any(len(n) != 4 for n in line)):
            continue
        t0 = 16*i
        kicks = {round(t-t0) for t, voice, v in kits[i] if voice == "kick" and v >= 55}
        # Keep a numbered two-bar call literal. Leave the verses, support
        # parts and answer-only bars short without filling their rests.
        if (key == "melody" and (bar.role in ("Intro", "Hook") or bar.role == "Bridge" and not chords[i])
                and not (d.get("opening") and bar.i < 2)):
            cell = cells[bar.i%2]
            sparse = slow or d.get("mode") == "space" or bar.role == "Bridge" or len(chords[i]) > 16
            nearby = replies[i] + (replies[i-1] if i else [])
            line = _phrase(line, cell, chord, bar, cut, t0, nearby, kicks, sparse)
        spoken = _tongue(line, kicks, t0, cut, plan["bpm"], swing, slow)
        if (bar.role == "Intro" and bar.i >= 4 and not bar.last and key == "melody"
                and not chords[i] and not replies[i] and not d.get("opening")
                and d.get("prelude") and d["prelude"][0] >= 5):
            spoken = _breath(spoken, t0, plan["bpm"], swing)
        by_bar[i] = spoken
    notes[:] = [n for block in by_bar for n in block]
    for attr in ("roles", "fingers"):
        if hasattr(notes, attr):
            keep = {(n[0], n[2]) for n in notes}
            setattr(notes, attr, {k: v for k, v in getattr(notes, attr).items() if k in keep})
