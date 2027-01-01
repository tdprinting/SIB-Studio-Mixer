"""Learn the space around recurring low attacks, independent of bass motion."""
from __future__ import annotations

import numpy as np


def _levels(thump, fps, clock):
    """Compare 30–120 Hz amplitude before and after each strong low hit."""
    if not isinstance(clock, dict) or not isinstance(clock.get("grids"), dict):
        return
    bpm, bars, offset = clock.get("bpm"), clock.get("n_bars"), clock.get("offset", 0)
    if (type(bars) is not int or not 8 <= bars <= 256
            or any(type(v) not in (int, float) for v in (bpm, fps, offset))
            or not 40 <= bpm <= 220 or not 40 <= fps <= 1000 or not 0 <= offset <= 480):
        return
    grid = clock["grids"].get("kick")
    if (not isinstance(grid, (list, tuple)) or len(grid) != 16
            or any(type(v) not in (int, float) or not 0 <= v <= 1 for v in grid)
            or max(grid) < .2):
        return
    grid = np.asarray(grid)
    try:
        thump = np.asarray(thump)
    except (TypeError, ValueError):
        return
    if (thump.ndim != 1 or thump.dtype.kind not in "iuf" or not thump.size
            or not np.isfinite(thump).all() or thump.min() < 0):
        return
    slots = np.flatnonzero((grid > max(.24, .6*grid.max())) | (np.arange(16) == 0))
    steps = (np.arange(bars)[:, None]*16+slots).ravel()
    t = (offset+steps*15/bpm)*fps
    t = t[(t >= .11*fps) & (t+.32*fps < len(thump))]
    if len(t) < 12:
        return
    x = np.interp(t[:, None]+np.arange(-10, 32)*(.01*fps), np.arange(len(thump)), thump)
    if x.max() > 1:
        x /= x.max()
    x **= 2
    peak = x[:, 9:19].max(axis=1)
    top = np.percentile(peak, 94)
    active = peak > .25*top
    if top < 1e-12 or active.sum() < 12 or np.percentile(x, 10) > .5*top:
        return
    x = x[active]

    def db(a, b):
        return 10*np.log10(x[:, a+10:b+10].mean(axis=1)+1e-15)

    hit = db(0, 9)
    return db(-10, -3)-hit, db(22, 32)-hit


def measure(thump, fps, clock):
    """Quantize two different gestures. Is the low end ringing into, or out of, each hit?"""
    if levels := _levels(thump, fps, clock):
        before, after = levels
        # Require a recurrent trait rather than a narrow majority of attacks.
        return [0 if (before < -16).mean() >= .60 else 2 if (before > -8).mean() >= .60 else 1,
                0 if (after < -6).mean() >= .60 else 2 if (after > -3).mean() >= .60 else 1]


def play(plan, notes, feet, chart, rows, swing):
    """A quick low call leaves its answering strike room. Connected parts lean into the foot."""
    from . import director_memory, director_score as score, drums
    d = plan["director"]
    if d.get("preserve") or not director_memory._row(d.get("bass_touch"), (2, 2)):
        return
    before, after = d["bass_touch"]
    if before != 2 and (before, after) != (1, 0):
        return
    sec = 15/plan["bpm"]
    protected = {i for i, _ in d.get("releases", ())} | set(getattr(notes, "solos", ()))
    touched = set()
    for j, n in enumerate(notes[:-1]):
        if (len(n) != 5 or n[-1] is not None or len(notes[j+1]) != 5
                or notes[j+1][-1] is not None or (j and notes[j-1][-1] is not None)):
            continue
        t, duration, pitch, velocity, slide = n
        i = int(t//16)
        if i in protected or i in touched or not 0 <= i < len(chart):
            continue
        bar, _, active = chart[i]
        if (bar.role not in ("Hook", "Verse") or bar.last or bar.i%4 == 3
                or min(rows[i][-1], bar.cut) < 16 or rows[i][1] < score.PLAY
                or pitch%12 != bar.root_pc or pitch > 41 or round(t) not in feet[i]
                or not score._open_lane(plan, bar, "bass", active)):
            continue
        next_t = notes[j+1][0]
        k = int(next_t//16)
        if (next_t > (i+1)*16 or k in protected or not 0 <= k < len(chart)
                or rows[k][1] < score.PLAY or round(next_t) not in feet[k]
                or not score._open_lane(plan, chart[k][0], "bass", chart[k][2])):
            continue
        room = (drums.apply_swing(next_t, swing)-drums.apply_swing(t, swing))*sec
        held = duration*sec
        if before == 2 and held >= .24 and .06 < room-held < min(.28, .4*held):
            gate = room-.042
        elif (before == 1 and bar.role == "Hook" and t == 16*i and next_t-t in (2, 4)
              and not any(t < foot < next_t for foot in feet[i])):
            # A repeated root can answer either side of the foot. Keep its
            # written end, leave pitch changes and phrase pickups untouched.
            _, length, other, level, _ = notes[j+1]
            if pitch != other or length*sec < .55 or not 0 <= room-held <= .14:
                continue
            step = t+3
            moved = (drums.apply_swing(step, swing)-drums.apply_swing(t, swing))*sec
            if not .30 <= moved <= .44 or step in feet[i]:
                continue
            gate = min(held, .27, moved-.045)
            notes[j+1] = step, round(length+(room-moved)/sec, 4), other, level, None
        else:
            continue
        notes[j] = t, round(gate/sec, 4), pitch, velocity, slide
        touched.add(i)
