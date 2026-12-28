"""Perform an original topline with the installed VocalSet recordings."""
from __future__ import annotations

from functools import lru_cache

import numpy as np


def written(plan):
    return (plan.get("design") or {}).get("performance") == 2


def active(plan):
    hook = plan.get("vocal_hook") or {}
    from . import country_player
    return ((written(plan) or country_player.active(plan, "counter"))
            and hook.get("version") == 3 and hook.get("live", False)
            and hook.get("mode") != "chop" and "counter" not in plan.get("edited_parts", ())
            and plan["sounds"].get("counter") == "live:voxair")


def breathe(plan, notes, chords, *, vary=False):
    """Connect a question across the bar, then break for a shorter response.

    Store the two halves on their own bars for the editor. The performance
    joins them only if both halves actually play in this arrangement.
    """
    import random
    from . import phrases
    from .singing import _neighbor
    if not written(plan) or plan["vocal_hook"]["mode"] == "duet":
        return notes
    scale = phrases.pitches(plan["root"], plan["scale"])
    seed = plan["vocal_hook"].get("seed", plan["seed"])
    bars = [[] for _ in chords]
    for note in notes:
        bars[int(note[0]//16)].append(note)
    for i in (0, 2, 6):
        if i+1 >= len(bars) or not bars[i] or not bars[i+1] or not chords[i+1]:
            continue
        # At slower tempos keep a full breath between questions.
        if plan["bpm"] < 106 or i == 2 and seed % 3 or i == 6 and seed % 2:
            continue
        line = bars[i]
        t, d, m, v = line[-1]
        seam = 16*(i+1)
        if seam-t > 9 or seam-t < 2:
            continue
        line[-1] = (t, seam-t, m, v)
        # Approach the new harmony by step. A common tone can ring through
        # the downbeat before the last turn. Leave space for the band.
        last = bars[i+1][-1][2]
        aim = phrases.nearest(min(m+4, max(m-4, last)), chords[i+1], 60, 73)
        direction = (1 if aim > m else -1) if aim != m else (1 if m < 66 else -1)
        passing = _neighbor(scale, m, direction)
        step = 1.5 if plan["bpm"] < 140 else 2
        hold = 4.4 + (seed//5+i) % 3
        if vary:
            # Answer in one breath. Place the resolution on a different
            # subdivision from the opening turn, and leave beat four free.
            pick = random.Random((seed ^ 0xBE4D) + i).choice
            step = pick((1.5, 2., 2.5, 3.)) if plan["bpm"] <= 156 else pick((2., 2.5, 3.))
            hold = pick((4.25, 5., 5.75, 6.5))
        if i == 6:
            hold += 1.8
        answer = [(seam, step, passing, 76)]
        if passing == aim:
            answer.append((seam+step, step, _neighbor(scale, aim, direction), 72))
        if vary:
            hold = min(hold, (14. if i == 6 else 12.) - step*len(answer))
        answer.append((seam+step*len(answer), hold, aim, 87))
        bars[i+1] = answer
    return [n for bar in bars for n in bar]


def casting(plan, role, seed, line):
    """Choose the voice once per song. Change the vowel within the same voice."""
    from . import flow, continuity
    key = flow.mode(plan)
    # f5 is the mezzo with the largest bank of matching recorded vowels.
    person = {"float": "f5", "swing": "f5", "late": "f3", "push": "f8"}.get(
        key, ("f5", "f3", "f8")[seed % 3])
    if continuity.connected_voice(plan):
        # This singer has several matching vowels. Keep one timbre while
        # the quicker calls and sustained answers alternate vowel colour.
        person = "f5"
    if plan["vocal_hook"]["mode"] == "hum":
        return "hush", "f5"
    if role == "reply":
        person = "f3" if person != "f3" else "f8"
    elif role == "low":
        person = "f8" if person != "f8" else "f5"
    elif role == "high":
        return "high", None
    if person != "f5":
        return ("soft" if person == "f3" else "alto"), person
    if role == "low":
        return "round", person
    # Keep the colour of the opening question when it comes back.
    bar = int(line[0][0] // 16)
    choices = ("round", "open", "round", "air") if seed % 2 else ("open", "air", "open", "round")
    return choices[(bar + seed//3) % 4], person


def articulate(y, line, step, sr, index, mode, singer):
    """Choose a syllable for a breath, keeping short pickups on a clean vowel."""
    from . import vocal_phrasing
    duration = (line[-1][0]+line[-1][1]-line[0][0])*step
    if duration < .42 and mode != "hum":
        return y
    # Use a recorded soft closure only after a settled note. The long
    # passages are one vowel, with a consonant reserved for the next line.
    pattern = (0, 5, 3, 4, 3, 0, 3, 2)
    syllable = pattern[index % len(pattern)]
    if duration > 1.32 or line[-1][1]*step < .38:
        syllable = 0 if index % 3 else 4
    if syllable == 3:
        return y
    return vocal_phrasing.articulate(y, line, step, sr, syllable, mode, singer)


def _cycles(clock, midi):
    hz = 440. * np.exp2((midi-69.) / 12.)
    return np.r_[0., np.cumsum(.5*(hz[:-1]+hz[1:])*np.diff(clock))]


@lru_cache(maxsize=12)
def rests(key):
    """Find breaks in the recorded scales that the interpolated pitch track hides."""
    from . import singing
    audio, rate, _ = singing._recording(key)
    hop = round(.025*rate)
    blocks = audio[:len(audio)//hop*hop].reshape(-1, hop)
    power = np.einsum("ij,ij->i", blocks, blocks)/hop
    quiet = power < np.median(power)*.08
    return tuple((i+.5)*hop/rate for i in np.flatnonzero(quiet))


def resing(y, rate, clock, native, pitch, frames, sr):
    """Overlap adjacent pitch-synchronous grains on a new glottal clock.

    Each grain plays at the recorded rate to retain the vowel resonances.
    Cycle selection follows real time, so a high note cannot speed through
    the rest of the singer's breath. Interpolate only inside this phrase.
    """
    if not frames:
        return np.empty(0, dtype=np.float32)
    original = _cycles(clock, native)
    target = _cycles(clock, pitch)
    epochs = np.arange(int(target[-1])+2)
    times = np.interp(epochs, target, clock)
    source_cycles = np.rint(np.interp(times, clock, original))
    offsets = np.interp(source_cycles, original, clock) - times
    t = np.arange(frames)/sr
    phase = np.interp(t, clock, target)
    j = phase.astype(np.intp)
    blend = .5 - .5*np.cos(np.pi*(phase-j))

    def grain(index):
        at = np.clip((t+offsets[index])*rate, 0., len(y)-1.001)
        pos = at.astype(np.intp)
        return y[pos]+(at-pos)*(y[pos+1]-y[pos])

    return (grain(j)*(1.-blend)+grain(j+1)*blend).astype(np.float32)


def sing(line, step, sr, key, take):
    from . import singing, refrain
    clock, pitch, dynamics, duration, tail = singing._line(line, step, take, connected=True)
    y, rate, f0 = singing._recording(key)
    pos = singing._window(pitch, clock, f0, key, rests(key))
    x = np.arange(len(f0))*singing._index()["interval"]
    # Retain local instability in the unprocessed singer's pitch. Leave
    # a couple of source periods at each boundary for the grain overlap.
    room = (len(y)-1)/rate
    pos = max(.012, min(room-duration-.014, pos))
    duration = min(duration, room-pos-.012)
    native = np.interp(pos+clock, x, f0)
    pitch = refrain.detailed_pitch(pitch, x, f0, pos+clock)
    source = y[round(pos*rate):]
    frames = round(sr*duration)
    mono = resing(source, rate, clock, native, pitch, frames, sr)
    if not len(mono):
        return mono
    t = np.arange(len(mono))/sr
    rms = float(np.sqrt(np.mean(mono**2)))
    mono *= np.clip(.141/max(rms, .001), .52, 2.1)
    mono *= np.interp(t, clock, dynamics/115.)**1.18
    # Articulate repeated notes without the full fade of a line ending.
    attack = min(.041, duration*.19)
    release = min(tail+.035, duration*.38)
    mono *= np.sin(np.minimum(1., t/attack)*np.pi/2)**2
    mono *= np.sin(np.minimum(1., (t[-1]-t)/release)*np.pi/2)**2
    return mono
