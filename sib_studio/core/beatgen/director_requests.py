"""Resolve explicit drum directions on an existing performance.

A learned groove can supply the details but does not have the final say
about meter. Move the existing main stroke, retain its microphone, and
match the bass to any new kick phrase before the editable sequencer.
"""
from __future__ import annotations

from . import director_pocket, director_rhythm, director_score as score, drums, sub_bass

# Two related bars. The emptier one keeps a breath before the answer.
_PAIRS = (
    ((0, 3, 6, 10, 14), (0, 6, 10, 13)),
    ((0, 2, 7, 10), (0, 3, 6, 11, 14)),
    ((0, 5, 10, 13), (0, 2, 5, 9, 14)),
    ((0, 3, 7, 11, 14), (0, 2, 6, 11)),
    ((0, 2, 6, 9), (0, 5, 7, 10, 13)),
    ((0, 6, 9, 11), (0, 3, 6, 10, 14)),
)
_KEYS = {"half": (True, False), "feet": (0, 2), "push": (1, 2)}


def valid(value):
    return (isinstance(value, dict) and 0 < len(value) <= len(_KEYS)
            and all(key in _KEYS and type(n) is type(_KEYS[key][0]) and n in _KEYS[key]
                    for key, n in value.items()))


def write(plan, want):
    if plan["style"] not in director_rhythm._STYLES or plan.get("density") == "original":
        return
    request = {key: want[key] for key in _KEYS if key in want}
    d = plan["director"]
    # Space thins a kit and Bounce can change the hand sample. Neither
    # should halve or double a clearly measured pulse when the guide
    # crosses genres. Use the same clock through all three auditions.
    half = d.get("half")
    grid = d.get("groove") or {}
    if ("half" not in request and type(half) is bool
            and half != (plan["style"] in director_rhythm._TRAP)
            and grid and not plan.get("reference")):
        def stroke(step):
            return max((grid[k][step] for k in ("clap", "snare") if k in grid), default=0.)
        wanted, other = ((8,), (4, 12)) if half else ((4, 12), (8,))
        if min(map(stroke, wanted)) >= .38 and max(map(stroke, other)) < .24:
            request["half"] = half
    if request:
        d["drum_brief"] = request
        if "half" in request:
            d["half"] = request["half"]


def _pattern(d, ask, seed):
    weights = d.get("groove", {}).get("kick", ())
    i = seed//7 % len(_PAIRS)
    if weights:
        def fit(n):
            return sum(weights[s] for block in _PAIRS[n] for s in block)/9.+(.09 if n == i else 0.)
        i = max(range(len(_PAIRS)), key=fit)
    a, b = _PAIRS[i]
    if ask.get("feet") == 0:
        return ((0, a[-1]), (0,)) if not ask.get("push") else ((0, a[-1]), (b[1], b[-1]))
    if ask.get("feet") != 2:
        return ((0, a[1], a[-1]), (b[1], b[-1])) if ask["push"] == 2 else (
            (0, a[2], a[-1]), (0, b[1], b[-1]))
    return a, b


def _hand(row, back, stop):
    # A hand may be stacked. Use the strongest contact and its layers
    # as a unit, and keep non-metrical ghost notes and short fills.
    hands = director_rhythm._HAND
    main = [(t, k, v) for t, k, v in row if k in hands and
            round(t) in (4, 8, 12) and abs(t-round(t)) < .18]
    if not main:
        return row
    anchor = round(max(main, key=lambda h: h[2])[0])
    if {round(t) for t, _, _ in main} == set(back):
        return row
    core = [h for h in main if round(h[0]) == anchor]
    out = [h for h in row if h not in main and
           not (h[1] in hands and any(abs(h[0]-s) < .24 for s in back))]
    for s in back:
        if s >= stop:
            continue
        own = [h for h in main if round(h[0]) == s]
        for t, k, v in own or core:
            vel = v if own or s == back[-1] else max(1, round(v*.95))
            out.append((s+t-round(t), k, vel))
    return out


def _feet(row, pair, bar, stop):
    old = [h for h in row if h[1] == "kick"]
    if not old:
        return row, ()
    chosen = list(pair[bar.i%2])
    # An answering pickup can land at a different point every fourth bar.
    if bar.i%4 == 3 and len(chosen) > 1:
        tail = round(old[-1][0])
        if tail >= max(9, chosen[-2]+2) and tail < 15 and tail != 12:
            chosen[-1] = tail
    if bar.role == "Verse" and len(chosen) >= 4 and bar.i%2:
        del chosen[1]
    hits = [s for s in chosen if s < stop]
    if not hits:
        return row, ()
    front = max(h[2] for h in old)
    out = [h for h in row if h[1] != "kick"]
    for j, t in enumerate(hits):
        gain = 1. if j == 0 else .93 if j == len(hits)-1 else .79 if j%2 else .87
        out.append((t, "kick", max(1, min(127, round(front*gain)))))
    return out, hits


def play(plan, output, chart, rows):
    d = score.read(plan)
    ask = d.get("drum_brief")
    design = plan.get("design") or {}
    rhythm = plan.get("rhythm") or {}
    edited = set(plan.get("edited_parts", ()))
    if (not ask or not chart or plan.get("custom_sections") or "drums" in edited
            or plan.get("reference") or plan.get("sketch") or plan.get("vocal_fit")
            or plan.get("instrument_clip") or plan.get("songbook") or plan.get("vocal_hook")
            or plan.get("style") not in director_rhythm._STYLES
            or plan.get("density") == "original" or d.get("preserve")
            or rhythm.get("fills") not in (None, "auto") or (d.get("parts") and not rows)):
        return
    back = (8,) if ask.get("half") else (4, 12)
    hand = ("half" in ask and design.get("backbeat") != "off"
            and not set(design.get("omit_hits", ())).intersection(director_rhythm._HAND))
    foot = ("feet" in ask or "push" in ask) and "kick" not in design.get("omit_hits", ())
    if not (hand or foot):
        return
    if foot:
        seed = rhythm.get("seed", plan["seed"])
        pair = _pattern(d, ask, seed)
    link = (foot and rhythm.get("bass", "auto") == "auto" and "bass" not in edited
            and not design.get("slide_request") and sub_bass.glide_amount(plan.get("idea")) is None
            and sub_bass.pickup_request(plan.get("idea")) is None)
    swing = drums.swing_for(plan)
    kits = [[] for _ in chart]
    low = [[] for _ in chart]
    for t, key, v in output["drums"]:
        i = min(len(chart)-1, drums._slot(t, key)[0])
        kits[i].append((t-16*i, key, v))
    if link:
        for t, *n in output["bass"]:
            i = min(len(chart)-1, max(0, int(t//16)))
            low[i].append((t-16*i, *n))
    for i, (bar, _, mask) in enumerate(chart):
        if not kits[i] or not score._open_lane(plan, bar, "drums", mask):
            continue
        level = rows[i][0] if rows else score.PLAY
        if level in (score.REST, score.COUNT_IN):
            continue
        stop = min(bar.cut, rows[i][-1]) if rows else bar.cut
        row = _hand(kits[i], back, stop) if hand else kits[i]
        if (foot and level in (score.PLAY, score.LIFT, score.NO_HATS)
                and bar.role in ("Hook", "Verse", "Loop", "Loop A", "Loop B")):
            row, hits = _feet(row, pair, bar, stop)
            if (link and hits and score._open_lane(plan, bar, "bass", mask)
                    and i not in getattr(output["bass"], "solos", ())):
                low[i] = director_pocket.lower(low[i], hits, bar, stop, swing, rhythm.get("sub"))
        kits[i] = sorted(row, key=lambda n: n[0])
    output["drums"][:] = [(16*i+t, k, v) for i, row in enumerate(kits) for t, k, v in row]
    if link:
        output["bass"][:] = [(16*i+t, *n) for i, row in enumerate(low) for t, *n in row]
