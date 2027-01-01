"""Write a recurring two-bar answer with the automatic trap rhythm section.

The foot and the hand take turns. Both read the same original kick accents,
even if the user later changes the bass register, hand sound or hat pattern.
All times here are written sixteenths, before swing and sequencer edits.
"""
from __future__ import annotations

from . import drums, flow, hi_hats, song_pocket, sub_bass


def active(plan):
    design = plan.get("design") or {}
    rhythm = plan.get("rhythm") or {}
    return (design.get("session_groove") == 1 and plan.get("style") in ("trap", "melodic_trap")
            and song_pocket.active(plan) and plan.get("density") == "balanced"
            and rhythm.get("groove_version") == 2 and rhythm.get("fills") == "auto"
            and design.get("swing_division") != 8 and not design.get("lean")
            and not plan.get("vocal_hook") and plan.get("take") != "Space"
            and plan.get("energy", 1.) >= .8 and plan.get("direction") != "coast")


def _answer(key, seed, feet, verse):
    """Complete an existing double or answer it beyond beat three."""
    if (feet[0] or len(feet) > 3 or len(feet) == 3 and (key != "push" or verse)
            or verse and feet[-1] >= 9):
        return
    # A pushed double can become three equally spaced attacks. A late
    # entrance keeps the first half clear. Never add a foot on the snare.
    early = 5 if len(feet) > 1 and feet[1] == 2 else 6
    choices = {
        "push": (early, 6, 11, 14),
        "swing": (6, 11, 13, 3),
        "float": (10, 13, 11),
        "late": (11, 14, 10),
    }.get(key, (6, 10, 13, 3))
    shift = (seed // 41) % len(choices)
    if key == "push" and early == 6 and seed % 2:
        shift = 0
    for t in choices[shift:] + choices[:shift]:
        if min(abs(t-u) for u in feet) >= 3:
            return t


def _low(line, step, mode, swing, key, held):
    """Let one kick ride a held root, then articulate it on the reply."""
    if not line or line[0][0] or mode not in ("auto", "lock"):
        return line
    locked = mode == "lock"
    if not locked and (len(line) > 2 or any(n[-1] is not None for n in line)):
        return line
    j = sum(t < step for t, *_ in line)
    nxt = line[j][0] if j < len(line) else 16
    t, d, m, v, g = line[j-1]
    at = drums.apply_swing(step, swing)
    before = min(step-t, at-drums.apply_swing(t, swing)) - .05
    room = min(nxt-step, drums.apply_swing(nxt, swing)-at) - .05
    if min(before, room) < .6:
        return line
    if not locked:
        # Passing kicks can speak alone over a long 808. Don't force
        # another note where the bassist is already playing an answer.
        if (held and d >= before+.85) or (j > 1 and m != line[0][2]):
            return line
        if j < len(line) and nxt-step < 4:
            return line
    # A short separation before the pickup brings out both attacks.
    release = before if locked else max(.6, before-.45)
    out = list(line)
    out[j-1] = (t, round(min(d, release), 4), m, v, g)
    sustain = 5.5 if key in ("float", "late") else 3.2
    length = min(room, max(.75, min(sustain, room*(.83 if held else .68))))
    _, _, root, power, _ = line[0]
    out.insert(j, (step, round(length, 4), root, max(1, round(power*.87)), None))
    return out


def _hands(kit, feet, key, seed, verse, soft, lead):
    """Put the same small group of strokes in the space left by the foot."""
    hats = [h for h in kit if h[1] in ("hat", "openhat")]
    if (len(hats) < 2 or len(hats) > 8 or any(abs(t-round(t)) > .16 for t, *_ in hats)
            or any(k in ("perc", "pedal", "shaker") for _, k, _ in kit)):
        return kit
    # Make the upstroke speak over the harmony and keep the alternating
    # strong and weak strokes. Leave existing rolls and pedal releases alone.
    lift = .17 if soft else .34 if verse else .52

    def touch(t, name, v):
        if name not in ("hat", "openhat"):
            return v
        target = 75 if name == "openhat" else 80 if round(t)%4 else 84
        return v + round(max(0, target-v)*lift)

    kit = [(t, name, touch(t, name, v)) for t, name, v in kit]
    # Airier flows answer after three. Push can run up to the backbeat.
    # Select one two-step window and leave the far side of it empty.
    order = (10, 12, 4, 2) if key in ("float", "late") else (4, 2, 10, 12)
    if seed // 7 % 2:
        order = order[1::2] + order[::2]
    blocks = feet + [t for t, k, _ in kit if k not in ("hat", "kick")]
    start = next((s for s in order if not any(s-.75 < t < s+2 for t in blocks)), None)
    if start is None:
        return kit
    color = seed // 17 % 4
    gain = .84 if verse else 1.
    if soft:
        # Hint at the figure without the subdivisions in the opening verse.
        if not lead:
            return kit
        figure = [(0, "hat", 84)]
    elif not lead:
        # One short timbre on the other bar answers the moving hand.
        # Allow the quiet bar to remain quiet in verses.
        if verse:
            return kit
        figure = [(0, "shaker" if color >= 2 else "hat", 85)]
    elif color == 0:
        figure = [(0, "shaker", 102), (1, "shaker", 71)]
    elif color == 1:
        figure = [(0, "hat", 87), (1, "perc", 86)]
    elif color == 2:
        figure = [(0, "hat", 98), (2/3, "hat", 75), (4/3, "hat", 56)]
    else:
        figure = [(0, "hat", 62), (2/3, "hat", 74), (4/3, "hat", 94)]
    result = [h for h in kit if h[1] != "hat" or not start-.25 <= h[0] < start+1.75]
    result.extend((start+t, k, round(v*gain)) for t, k, v in figure)
    return result


def arrange(plan, output, chart):
    """After song_pocket and before the drum grid, mutes and expression."""
    if not chart or not active(plan):
        return
    r = plan["rhythm"]
    seed, key = r["seed"], flow.mode(plan)
    swing = drums.swing_for(plan)
    hands = hi_hats.style(plan) == "auto" and hi_hats.timing(plan) == "auto"
    written = "bass" in plan.get("edited_parts", ())
    mode = r["bass"]
    if mode == "auto" and (not r.get("sub") or plan["design"].get("slide_request")
                           or sub_bass.glide_amount(plan.get("idea")) is not None
                           or sub_bass.pickup_request(plan.get("idea")) is not None):
        mode = None
    kits = [[] for _ in chart]
    lows = [[] for _ in chart]
    for t, k, v in output["drums"]:
        i = min(len(chart)-1, drums._slot(t, k)[0])
        kits[i].append((t-16*i, k, v))
    if not written:
        for t, *n in output["bass"]:
            i = int(t//16)
            lows[i].append((t-16*i, *n))
    feet = [[t for t, k, _ in kit if k == "kick"] for kit in kits]
    for i, (bar, _, parts) in enumerate(chart):
        if (bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B")
                or bar.cut < 16 or bar.last or bar.size < 4 or bar.i % 8 == 7
                or not {"drums", "bass"} <= parts):
            continue
        kit = kits[i]
        steps = feet[i]
        if not steps or bar.i % 4 == 3 and not any(t >= 8 and k not in ("hat", "openhat") for t, k, _ in kit):
            continue
        verse = bar.role == "Verse"
        soft = verse and bar.i < 4 and not bar.visit
        # Give the hand the busier kick bar, leaving the other foot
        # room to answer. Recall those roles throughout the section.
        base = i-bar.i
        a, b = len(feet[base]), len(feet[base+1])
        hand_side = (seed // 23) % 2 if a == b else int(b > a)
        lead = bar.i % 2 == hand_side
        if not lead and not soft and bar.i % 4 != 3:
            step = _answer(key, seed, steps, verse)
            if step is not None:
                strength = max(v for t, k, v in kit if k == "kick")
                kit.append((step, "kick", max(1, round(strength*(.78 if verse else .87)))))
                steps = [*steps, step]
                if not written:
                    lows[i] = _low(lows[i], step, mode, swing, key, (bar.i//2) % 2 == 0)
        if hands:
            kit = _hands(kit, steps, key, seed, verse, soft, lead)
        kits[i] = sorted(kit, key=lambda h: h[0])
    output["drums"][:] = [(16*i+t, k, v) for i, row in enumerate(kits) for t, k, v in row]
    if not written:
        output["bass"][:] = [(16*i+t, *n) for i, row in enumerate(lows) for t, *n in row]
