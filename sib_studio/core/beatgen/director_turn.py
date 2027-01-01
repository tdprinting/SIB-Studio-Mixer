"""Answer a phrase on a familiar low accent, without adding another fill."""
from __future__ import annotations

import re

from . import drums


def active(plan):
    # Called from the automatic Director kit only. Never move a played kick
    # under a locked or independently edited low part.
    d = plan["director"]
    r = plan.get("rhythm") or {}
    ask = d.get("drum_brief") or {}
    design = plan.get("design") or {}
    return (d.get("phrase_touch") == 1 and d.get("pocket") == 2 and not d.get("preserve")
            and d.get("mode") != "classic" and d.get("source") in ("reference", "library")
            and bool(d.get("groove")) and not ("feet" in ask or "push" in ask)
            and design.get("backbeat", "written") == "written"
            # Cell edits are applied after this performance. A legacy whole-hook
            # edit still owns its timing. A new one must leave verses intact.
            and (not r.get("hook_edits") or r.get("hook_touch") == 1)
            and not design.get("player_edits")
            and not (plan.get("transitions") or {}).get("bridge_tape_stop")
            and not plan.get("direction") and not plan.get("kit_source") and not plan.get("embedded_kit")
            and not re.search(r"\b(?:no|without|avoid|skip|keep|unchanged)\b[^.,\n]{0,32}"
                              r"\b(?:kicks?|drums?|groove|rhythm|bass|808s?|sub|pickups?|fills?|turnarounds?)\b",
                              plan.get("idea") or "", re.I))


def settle(kit, low, grid, back, swing, bar):
    """Prefer a nearby earlier push when the template doubles an unlikely kick."""
    if (bar.role not in ("Hook", "Verse") or bar.i % 4 != 3
            or len(low) < 2 or any(len(n) != 5 or n[4] is not None for n in low)):
        return kit, low
    feet = [(s, i) for i, (s, key, _) in enumerate(kit) if key == "kick"]
    if len(feet) < 2:
        return kit, low
    t, index = max(feet)
    old = round(t)
    onset, span, pitch, v, _ = low[-1]
    prev, dur, note, pv, _ = low[-2]
    if (not 9 <= old <= 14 or abs(t-old) > .08 or abs(onset-t) > .10
            or grid[old] >= min(.09, .24*max(grid)) or v < 60 or kit[index][2] < 65
            or span < .75):
        return kit, low
    # Leave every backbeat and fill intact. A pitched change gets at
    # most one sixteenth of movement. A repeated tone may move a beat.
    others = [s for s, i in feet if i != index]
    hands = [t for t, k, _ in kit if k in ("clap", "snare", "rim", "snap", "htom", "ltom")]
    floor = max(.16, .32*max(grid), grid[old]+.13)
    first = max(6, old-4 if note == pitch else old-1)
    spots = [s for s in range(first, old) if s not in back and grid[s] >= floor
             and s >= max(prev, max(others))+2 and all(abs(s-u) >= .5 for u in hands)]
    if spots:
        target = max(spots, key=lambda s: grid[s]-.04*(old-s))
        space = min(target-prev, drums.apply_swing(target, swing)-drums.apply_swing(prev, swing))-.16
        if space >= 1. and dur-space <= 4.:
            kit = list(kit)
            kit[index] = (target, "kick", kit[index][2])
            low = [*low[:-2], (prev, min(dur, round(space, 4)), note, pv, None),
                   (target, span, pitch, v, None)]
    return kit, low
