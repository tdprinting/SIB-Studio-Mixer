"""A score-only level suggestion for tapped lyric entrances. Never commits an edit.

The caller supplies an independently bound full-song chart and explicit taps
as [zero-based text row, absolute sample or second, bar span]. No lyric text,
recording, project or synthesizer is needed in the analysis payload.
"""
from __future__ import annotations

import math

from . import flow_coach


def _number(value):
    return type(value) in (int, float) and -1e12 <= value <= 1e12 and math.isfinite(value)


def _windows(chart, draft):
    """Use up to two beats from each tap. Never infer a vocal end from an empty bar."""
    if not isinstance(draft, dict) or not isinstance(chart, dict):
        return
    rate, tempo = draft.get("rate"), draft.get("bpm")
    if (not _number(rate) or not (rate == 1 or 4000 <= rate <= 768000)
            or not _number(tempo) or draft.get("meter") != 4 or not _number(draft.get("offset"))
            or draft["offset"] != 0 or not isinstance(draft.get("map"), dict)):
        return
    saved = draft["map"]
    if (saved != chart or saved != flow_coach.clean_snapshot(saved) or saved["bpm"] != tempo
            or sum(n for _, n in saved["form"]) != len(saved["bars"])):
        return
    rows = draft.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1024:
        return
    by_bar = {}
    last_row, last_step = -1, -1
    limit = 16*len(chart["bars"])
    swing = chart["swing"]
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            return
        index, when, bars = row
        if (type(index) is not int or not last_row < index < 1000000
                or not _number(when) or when < 0 or not _number(bars) or not .25 <= bars <= 8):
            return
        raw = when/rate*tempo/15
        # A swung offbeat can be closer to the *next* straight-grid slot.
        base = int(raw)
        step = min(range(max(0,base-1),base+2), key=lambda t: abs(t+swing[t%4]-raw))
        if not last_step < step < limit or raw >= limit:
            return
        last_row, last_step = index, step
        bar, at = divmod(step, 16)
        windows = by_bar.setdefault(bar, [])
        if windows:
            prev, a, b = windows[-1]
            windows[-1] = prev, a, min(b, at)
        windows.append((index, at, min(16, at+min(8, round(16*bars)))))
    return by_bar


def detect(chart, draft, score, first, count, *, available):
    """Pure, deterministic proposal from fresh per-lane score notes, never combined masks.

    available holds (absolute zero-based bar, editable instrumental lane) pairs
    authorized by the current editor for the selected passage.
    """
    windows = _windows(chart, draft)
    if windows is None:
        return dict(detail="Check the tap order, tempo and beat source. Use full-song taps on this take.")
    if (type(first) is not int or type(count) is not int or not 1 <= count <= 4
            or not 0 <= first <= len(chart["bars"])-count):
        return dict(detail="Select a passage on the current take.")
    if not any(i in windows for i in range(first, first+count)):
        return dict(detail="No tapped lyric starts in this passage.")
    candidates, replies = [], []
    for lane in ("melody", "counter"):
        notes = {}
        for t, duration, _, level, *_ in score.get(lane, ()):
            if level < 38 or duration <= 0 or not 16*first <= t < 16*(first+count):
                continue
            # Attribute an attack to the same bar as director_moves._propose_move.
            # Simultaneous notes in a chord count as one entrance.
            bar = int(t//16)
            if bar in windows and (bar, lane) in available:
                notes.setdefault(bar, set()).add(min(15, round(t-16*bar)))
        for bar, attacks in notes.items():
            if len(attacks) < 2:
                continue
            openings = windows[bar]
            # A level direction affects the whole bar. Preserve a player
            # whose scored answer lands in a gap between or after the taps.
            outside = sorted(t for t in attacks if not any(a <= t < b for _, a, b in openings))
            for index, start, stop in openings:
                hits = sorted(t for t in attacks if start <= t < stop)
                if len(hits) >= 2 and hits[0]-start <= 2:
                    if not outside:
                        candidates.append((-len(hits), hits[0]-start, bar, index, lane))
                    elif outside[-1] >= stop:
                        later = next(t for t in outside if t >= stop)
                        replies.append((bar, index, later//4+1, "melody" if lane == "melody" else "reply"))
    if not candidates:
        if replies:
            bar, index, beat, player = min(replies)
            return dict(detail=f"Bar {bar+1} · The {player} plays again during beat {beat}. "
                        f"A whole-bar cut would lower that note too. Try a breath there on line {index+1}.")
        bar = next(i for i in range(first, first+count) if i in windows)
        index, start, stop = windows[bar][0]
        # Give the writer a concrete rehearsal cue even when a cut would be too broad.
        for t in range(start, stop):
            kick, back, *_ = flow_coach._accents(chart["bars"], 16*bar+t)
            if kick or back:
                beat = str(t//4+1) + ("", "e", "&", "a")[t%4]
                drum = "kick" if kick else "backbeat"
                return dict(detail=f"Bar {bar+1} · Try stressing a word in line {index+1} on the {drum} at {beat}. "
                            "No clear whole-bar cut fits these starts.")
        return dict(detail=f"Bar {bar+1} · Try line {index+1} over this phrase at its current level. "
                    "No clear whole-bar cut fits these starts.")
    minus_hits, _, bar, index, lane = min(candidates)
    player = "melody" if lane == "melody" else "reply"
    return dict(first=bar, request=f"Lower {lane} 2 dB in bar {bar+1}",
                detail=f"Bar {bar+1} · {-minus_hits} {player} attacks near the tap on line {index+1}. "
                       "Compare a 2 dB cut for that whole bar. Other bars keep their levels.")


def review(plan, passage, draft):
    """Engine worker only. Use the live plan, never a supplied lane or command."""
    from . import compare, director_moves as moves, engine, voices

    if not isinstance(passage, str):
        return dict(detail="Choose a passage from this take.")
    if plan.get("_audition") or plan.get("_skip_directions") or (plan.get("mixer") or {}).get("solo"):
        return dict(detail="Use the full arrangement with solos off.")
    sections = engine.sections(plan)
    if sum(n for _, n, *_ in sections) > 256:
        return dict(detail="Check a complete arrangement of up to 256 bars.")
    group = compare.runs(sections).get(passage) or compare.passages(plan).get(passage)
    if not group:
        return dict(detail="Choose a passage from this take.")
    previous = moves.active(plan, sections)
    if plan.get("directions") and (not previous or len(previous) >= moves.LIMIT):
        return dict(detail="Check the current direction history before adding a level change.")
    first, count = group[0]//16, group[1][1]
    protected = set(plan.get("edited_parts", ())) | voices.vocal_parts(plan)
    if plan.get("vocal_hook"):
        protected.add("counter")
    if any(plan.get(k) for k in ("songbook", "sketch", "instrument_clip")):
        protected.add("melody")
    available = set()
    for bar in range(first, first+count):
        if compare._region_at(plan, bar)[0] != group[0]:
            continue
        for lane in ("melody", "counter"):
            if lane in protected or not moves._audible(plan, lane):
                continue
            if not any((m["lane"] in ("all", lane) or m["action"] == "trade")
                       and any(a <= bar < b for a,b in m["windows"]) for m in previous):
                available.add((bar, lane))
    if not available:
        return dict(detail="No unedited instrumental lead or reply is available here.")
    arranged = engine.arrange(plan)
    chart = flow_coach.clean_snapshot(flow_coach.snapshot(plan, arranged=arranged))
    idea = detect(chart, draft, arranged[0], first, count, available=available)
    if "request" not in idea:
        return idea
    _, checked = moves.propose(plan, idea["request"])
    if checked["first"] != idea["first"]:
        return dict(detail="The beat changed. Check the new take.")
    part = passage if passage in compare.passages(plan) else checked["part"]
    return dict(checked, **idea, part=part)
