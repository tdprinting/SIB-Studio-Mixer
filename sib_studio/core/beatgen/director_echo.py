"""Optional tempo delay printed on a single player's bus, one bar at a time."""
from __future__ import annotations


def opening(plan, sections, events, moves):
    """Find one space for a three-tap answer, without playing over the other hand."""
    from . import director_register

    if (not sections or sections[0][0] != "Intro" or not director_register.eligible(plan)
            or plan["sounds"]["melody"] not in (*director_register._METAL, "live:clavi")):
        return
    count = min(8, sections[0][1])
    if any(start < count and (move["action"] in ("stop", "space", "fill", "trade", "echo")
                              or move["lane"] in ("melody", "counter", "all"))
           for move in moves for start, _ in move["windows"]):
        return
    candidates = []
    for bar in range(count):
        a, b = 16*bar, 16*(bar+1)
        if any(t < b and t+length > a for t, length, *_ in events["counter"]):
            continue
        heard = [(t, length) for t, length, _, v, *_ in events["melody"]
                 if v > 20 and t < b and t+length > a]
        if (not 1 <= len(heard) <= 3 or min(t for t, _ in heard) < a
                or max(n for _, n in heard) > 2.6):
            continue
        rest = b-max(t+n for t, n in heard)
        if rest >= 6:
            candidates.append((rest, bar))
    if candidates:
        rest, i = max(candidates)
        return (f"Add bounce echo to melody in bar {i+1}",
                f"Bar {i+1} leaves {rest/4:.1f} beats after a short lead. Try three fading eighths in the gap.")


def curve(moves, lane, count, *, plan=None, sections=()):
    """A written bar edit can replace or clear a composed echo."""
    values = [0]*count
    if plan and lane == "melody" and (plan.get("director") or {}).get("handoffs"):
        from . import director_handoff, sends
        if sends.route(plan, lane).echo:
            for index in director_handoff.live(plan, sections, "ring"):
                if index < count:
                    values[index] = 2
    for move in moves:
        if move["action"] == "echo" and move["lane"] == lane:
            for a, b in move["windows"]:
                values[a:b] = [move["amount"]]*(b-a)
    return values


def _throw(dry, sr, step, mode, band):
    """Filter the send and duck its repeats under the next direct sound."""
    import numpy as np
    from scipy import signal

    # Short is a single eighth. Tape uses dotted eighths. Bounce answers
    # on consecutive eighths, useful for a short pluck in an open bar.
    first = 3 if mode == 2 else 2
    if len(dry) < round(first*step)+16:
        return
    # A short envelope from the live signal also catches slides or notes
    # ringing over the bar. No dependence on a MIDI or piano-roll attack.
    hop = max(8, round(sr*.008))
    positions = np.arange(0, len(dry), hop)
    peak = np.maximum.reduceat(np.max(np.abs(dry), axis=1), positions)
    ref = float(peak.max())
    if ref < 1.e-6:
        return
    level = np.maximum(peak, np.r_[peak[1:], peak[-1]])
    for j in range(1, len(level)):
        level[j] = max(level[j], .87*level[j-1])
    duck = 3.2 if mode == 3 else 3.8
    post = np.interp(np.arange(len(dry)), positions, 1./(1.+duck*level/ref)).astype(np.float32)
    n = max(1, min(len(dry)//6, round(.038*sr)))
    post[-n:] *= np.linspace(1., 0., n, dtype=np.float32)
    wet = signal.sosfilt(band, dry, axis=0)
    # A selected passage may start on the tail of a held chord.
    wet[:n//4] *= np.linspace(0., 1., n//4, dtype=np.float32)[:, None]
    wet *= np.float32(.62 if mode == 3 else .43 if mode == 2 else .32)
    repeats = 1 if mode == 1 else 3
    for tap in range(1, repeats+1):
        lag = round(first*step*tap)
        if lag >= len(dry):
            break
        # Keep the centre. Let the following repeat move to the other side.
        left, right = (1., .57) if tap % 2 else (.57, 1.)
        if mode == 1 or dry.shape[1] != 2:
            dry[lag:] += wet[:-lag]*post[lag:, None]
        else:
            dry[lag:, 0] += wet[:-lag, 0]*post[lag:]*left
            dry[lag:, 1] += wet[:-lag, 1]*post[lag:]*right
        if tap < repeats:
            wet *= np.float32(.56 if mode == 3 else .53)


def send(audio, sr, bpm, levels, moves, start, *, consume):
    """Never carry a delay across a requested stop or section boundary."""
    import numpy as np
    from scipy import signal

    if sr < 8000 or not any(levels[start:]):
        return audio
    stops = {i for move in moves if move["action"] == "stop"
             for a, b in move["windows"] for i in range(a, b)}
    frames = sr*240./bpm
    band = signal.butter(2, (180., min(3250., .41*sr)), fs=sr, btype="bandpass",
                         output="sos").astype(np.float32)
    out = audio if consume and audio.flags.writeable else audio.copy()
    channels = out if out.ndim == 2 else out[:, None]
    for i in range(start, len(levels)):
        a = round((i-start)*frames)
        if a >= len(out):
            break
        if not levels[i]:
            continue
        b = round((i-start+(.75 if i in stops else 1.))*frames)
        _throw(channels[a:b], sr, frames/16., levels[i], band)
    return out
