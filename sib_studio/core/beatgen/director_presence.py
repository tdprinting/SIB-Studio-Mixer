"""Offbeat answers for bright, driving studies with two strong hands."""
from __future__ import annotations

import re
import numpy as np


def profile(plan, *, writing=False):
    """Require independent evidence for the extra hand, not just bright hats."""
    from . import director_rhythm, session
    if (plan.get("_audition") or {}).get("generated_form"):
        plan = dict(plan, custom_sections=None)
    d = plan.get("director") or {}
    r = plan.get("rhythm") or {}
    design = plan.get("design") or {}
    if (not isinstance(d, dict) or (not writing and d.get("hand_response") != 1)
            or d.get("pocket") != 2 or d.get("mode") != "pulse"
            or d.get("source") not in ("library", "reference") or d.get("half") is not False
            or not (d.get("band") or d.get("staging")) or not d.get("groove")
            or plan.get("palette") != "session" or plan.get("take") == "Space"
            or plan.get("embedded_kit") or plan.get("kit_source")
            or plan.get("humanize", .2) <= 0 or "drums" in plan.get("edited_parts", ())
            or design.get("session_mix") != 1 or design.get("swing_division") == 8
            or design.get("backbeat", "written") != "written" or design.get("omit_hits")
            or r.get("soft_snare")
            or re.search(r"\b(?:soft|quiet|light|muted|sparse|simple|dry|short|tight|dark|warm|no)"
                         r"[ -]+(?:drums?|kits?|snares?|claps?|rims?|backbeats?)\b",
                         plan.get("idea") or "", re.I)):
        return
    tone = director_rhythm.color(plan)
    if not tone or not tone[2]:
        return
    key = (plan.get("sounds") or {}).get("drums", "").removeprefix("kit:")
    kit = session.KITS.get(key)
    if not kit or kit.hat == "brushHat" or kit.kick == "feltKick" or kit.snare == "shortSnare":
        return
    balance = d.get("balance") or ()
    hand = (d.get("kit_profile") or {}).get("hand") or ()
    if len(balance) < 5 or len(hand) != 3 or hand[1] < -6.:
        return
    high = max(balance[3:5])-balance[0]
    if high < -12.:
        return
    g = director_rhythm._groove(plan)
    back = [max(s, c) for s, c in zip(g["snare"], g["clap"])]
    hat = g["hat"]
    if min(back[4], back[12]) < .62 or back[8] > .30:
        return
    # Secondary hands are capped by the analyzer. Require an upper attack
    # at the same step, near the strength of the backbeat's own attack.
    floor = max(.20, .55*max(hat))
    candidates = [s for s in (6, 7, 9, 10)
                  if .11 <= back[s] <= .35 and hat[s] >= floor and g["kick"][s] < .35]
    if not candidates:
        return
    slots = sorted(candidates, key=lambda s: -hat[s]*back[s])
    power = min(1., max(0., (high+9.)/5.))
    return round(power, 2), tuple(slots[:2])


def reply(row, profile, bar, voices):
    """Keep the backbeat. Leave existing ghosts, pickups and rolls space."""
    if bar.role not in ("Verse", "Hook") or bar.last or len(row) > 21:
        return row
    strong = [(t, k, v) for t, k, v in row if k in ("snare", "clap") and v >= 88]
    if not all(any(abs(t-s) < .22 for t, _, _ in strong) for s in (4, 12)):
        return row
    power, slots = profile
    _, voice, level = max(strong, key=lambda h: h[2])
    for i, s in enumerate(slots):
        if (i and bar.i % 4 == 3) or (bar.role == "Verse" and bar.i % 4 == 2):
            continue
        if any((k in voices and abs(t-s) < 1.7) or (k in ("kick", "perc") and abs(t-s) < .56)
               or (k in ("hat", "openhat") and .18 < abs(t-s) < .72)
               for t, k, _ in row):
            continue
        # A single stick mark under a broad snare. For a pair, play the
        # leading stroke with the other hand and lean into the second.
        tone = voice
        strength = .79+.12*power
        if len(slots) == 1 and power <= .25:
            tone, strength = "rim", .76
        elif len(slots) > 1 and s == min(slots):
            tone, strength = ("snare" if voice == "clap" else "clap"), .82
        row = [*row, (s, tone, round(level*(strength+.04*((bar.i+i)%2))))]
    return row


def shoulder(y, noise, t, length, power, w):
    """Let the same wire carry on beyond the contact."""
    if len(y) < 2*w:
        return
    peak = float(np.max(abs(y)))
    env = np.minimum(1., np.maximum(0., t-(.023-.019*power))*95.)
    env *= np.exp(-np.maximum(0., t-.038)*(31.-23.*length+17.*power))
    cloud = noise*env
    window = slice(w, 2*w)
    ref = float(np.dot(y[:w], y[:w]))
    want = (.55+.24*power)**2*ref
    extra = want-float(np.dot(y[window], y[window]))
    if extra <= 0. or peak < 1.e-6:
        return
    grain = float(np.dot(cloud[window], cloud[window]))
    fade = min(len(y), max(2, w//2))
    cloud[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)
    y += cloud*min(1.4, (extra/max(grain, 1.e-7))**.5)
    # A bright snap can take a firmer contact. A broader snare keeps
    # its original ceiling, even on those takes with almost no release.
    if power:
        y *= 1.+.46*power
    limit = peak*(1.+.35*power)
    knee = abs(y) > .84*limit
    hot = abs(y[knee])/limit
    y[knee] = np.sign(y[knee])*limit*(.84+.16*np.tanh((hot-.84)/.16))
