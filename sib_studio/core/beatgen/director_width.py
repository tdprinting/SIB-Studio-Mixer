"""Scoped mid/side rides for instruments with existing stereo information."""
from __future__ import annotations

LANES = ("melody", "chords", "counter")


def curve(plan, moves, lane, count):
    """Read the last selection on each bar. Keep edited or vocal players dry."""
    levels = [0]*count
    if lane not in LANES or lane in plan.get("edited_parts", ()):
        return levels
    from . import voices
    if (lane in voices.vocal_parts(plan)
            or lane == "counter" and plan.get("vocal_hook")
            or lane == "melody" and (plan.get("sketch") or (plan.get("instrument_clip") or {}).get("enabled"))):
        return levels
    for m in moves:
        if m["action"] == "width" and m["lane"] in (lane, "all"):
            for start, end in m["windows"]:
                levels[start:end] = [m["amount"]]*(end-start)
    masks = (plan.get("design") or {}).get("player_edits")
    if masks and any(levels):
        first, visit = 0, {}
        for role, size in plan["directions"]["form"]:
            j = visit.get(role, 0)
            mask = masks.get(f"{role}/{j}")
            if mask and lane in mask[0]:
                levels[first:first+size] = [0]*size
            first += size
            visit[role] = j+1
    return levels


def apply(audio, sr, bpm, levels, start, *, consume):
    """Move only existing side signal. Fade inside the selected boundaries."""
    import numpy as np
    if (audio.ndim != 2 or audio.shape[1] != 2 or not audio.strides[1]
            or not len(audio) or not any(levels[start:])):
        return audio
    frames = sr*240./bpm
    ramp = max(2, round(.024*sr))
    out = audio
    copied = False
    previous = 0.
    for i in range(start, len(levels)):
        a = round((i-start)*frames)
        if a >= len(audio):
            break
        b = min(len(audio), round((i+1-start)*frames))
        if not levels[i] or b-a < 4:
            previous = 0.
            continue
        l, r = audio[a:b, 0], audio[a:b, 1]
        if np.array_equal(l, r):
            previous = 0.
            continue
        side = (l-r)*.5
        if levels[i] > 0:
            # At most +1.94 dB on the side. Do not push a wide bar toward
            # negative correlation or amplify a near-silent room.
            mid = (l+r)*.5
            ss, mm = float(side@side), float(mid@mid)
            amount = min(.25, .90*(mm/max(ss, 1.e-20))**.5-1.) if ss > (b-a)*1.e-12 else 0.
            amount = max(0., amount)
        else:
            amount = -.32
        head = amount if i and levels[i-1] and i == start else previous
        if not amount and not head:
            previous = 0.
            continue
        if not copied:
            out = audio if consume and audio.flags.writeable else audio.copy()
            copied = True
        n = min(ramp, (b-a)//2)
        side[:n] *= np.linspace(head, amount, n, dtype=audio.dtype)
        side[n:-n] *= amount
        if i+1 == len(levels) or not levels[i+1]:
            side[-n:] *= np.linspace(amount, 0., n, dtype=audio.dtype)
        else:
            side[-n:] *= amount
        # Opposite changes, so the original mono projection remains intact.
        out[a:b, 0] += side
        out[a:b, 1] -= side
        previous = amount
    return out
