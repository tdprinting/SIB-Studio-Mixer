"""Carry a measured upper-hand accent through an exposed intro or bridge."""
from __future__ import annotations


def move(plan, row, grid, back, bar, presence):
    """Trade a plain closed hat for a missing accent without adding hits.

    The caller admits only an open, automatic full-kit bar. The usual
    hook player would also bring back a foot pattern and extra strokes.
    Keep this bar's own kicks, fills, dynamics and number of contacts.
    """
    d = plan["director"]
    design = plan.get("design") or {}
    if (d.get("source") not in ("library", "reference") or not d.get("staging")
            or d.get("preserve") or d.get("mode") == "classic" or not d.get("groove")
            or design.get("session_mix") != 1 or design.get("hand_mic", "written") != "written"
            or plan.get("palette") != "session" or plan.get("kit_source") or plan.get("embedded_kit")
            or plan.get("humanize", .2) <= 0 or (plan.get("treatment") or {}).get("enabled") is False):
        return row
    hands = [(t, k, v) for t, k, v in row if k in ("snare", "clap", "rim", "snap")]
    if not all(any(abs(t-s) < .17 and v >= 55 for t, _, v in hands) for s in back):
        return row

    # A busy fill and a swung flourish are already a response. Keep those
    # and the final pickup intact, even if the measured hat seems stronger.
    tips = [(i, round(t)) for i, (t, k, _) in enumerate(row)
            if k == "hat" and abs(t-round(t)) < .06 and 0 <= round(t) <= 12
            and not any(j != i and v in ("hat", "openhat") and abs(at-t) < .8
                        for j, (at, v, _) in enumerate(row))]
    if len(tips) < 2:
        return row
    hat = grid["hat"]
    floor = max(.20, .45*max(hat))
    slots = [s for s in range(2, 12) if s % 4 and hat[s] >= floor
             and all(abs(t-s) >= (.94 if k == "openhat" else .78) for t, k, _ in row)]
    if not slots:
        return row
    slots.sort(key=lambda s: -hat[s])
    if len(slots) > 1 and hat[slots[1]] >= .75*hat[slots[0]] and (bar.i+bar.visit) % 2:
        slots[:2] = slots[1::-1]

    # Only a saved, independently corroborated hand profile can change a
    # cymbal to a drum. Even a strong paired response gets one hand at most.
    strong = presence and presence[0] >= .5 and len(presence[1]) == 2
    limit = 2 if strong and len(tips) >= 5 and not bar.last else 1
    out = list(row)
    moved = []
    for s in slots:
        if len(moved) >= limit or any(abs(s-u) < 2 for u in moved):
            continue
        donors = [(abs(u-s), i, u) for i, u in tips
                  if abs(u-s) <= 3 and (u in back or hat[u] < .70*hat[s])]
        if not donors:
            continue
        _, j, old = min(donors)
        tips.remove((j, old))
        t, k, v = row[j]
        if (strong and not moved and s in presence[1]
                and all(abs(at-s) >= 1.8 for at, _, _ in hands)):
            _, main, strength = max(hands, key=lambda h: h[2])
            k = "snare" if main == "clap" else "clap"
            v = min(v, round(.84*strength))
        out[j] = (s+t-old, k, v)
        moved.append(s)
    return sorted(out, key=lambda h: h[0]) if moved else row
