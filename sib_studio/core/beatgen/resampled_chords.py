"""Turn part of a played chord into a half-speed layer or a backwards swell."""
from __future__ import annotations

import re

import numpy as np
from scipy import signal

from . import drums, studio_depth


SOURCE = (r"(?:chords?|(?:electric |acoustic |nylon |jazz |clean |steel[ -]string )?guitars?|"
           r"(?:drift |synth |ambient |hazy |halo |vowel |choir |airy |ethereal |analog(?:ue)? )?pads?|"
           r"(?:velvet |synth |detuned |analog(?:ue)? )brass|brass pad|(?:tape |synth |fm |muted |felt |electric )?keys|"
           r"(?:muted|felt) grand|soft felt piano|"
           r"(?:electric |fm |grand |tape |felt |rhodes |suitcase )?piano|stage ?73|rhodes|strings|harp|keyboards?)")
_SPEED = r"half[ -]speed|slowed[ -]down|reversed?|backwards?"
_NEGATIVE = r"\b(?:no|without|avoid|skip|remove|don't use|do not use)\s+(?:(?:any|the|a)\s+)?"
_PHRASE = re.compile(rf"\b(?P<speed>{_SPEED})\s+(?P<player>{SOURCE})\b", re.I)
_OFF = re.compile(_NEGATIVE+r"$", re.I)
_REJECT = re.compile(_NEGATIVE+rf"(?P<speed>{_SPEED})\b", re.I)
MODES = ("halfspeed", "backwards")


def instrument_text(text):
    """A rejected processing suggestion should never recruit another player."""
    return _PHRASE.sub(lambda m: " " if _OFF.search(text[:m.start()]) else m[0], text)


def request(text):
    """Read a specific player without confusing a half-time beat or a reverse pickup."""
    text = " ".join((text or "").lower().split())
    def mode(match):
        return "halfspeed" if match["speed"].startswith(("half", "slow")) else "backwards"
    omit = {mode(m) for m in _REJECT.finditer(text)}
    for match in _PHRASE.finditer(text):
        if not _OFF.search(text[:match.start()]):
            return mode(match), match["player"], omit
    return None, None, omit


def _envelope(size, rise, fall):
    """Raised cosine edges for both the wet layer and the dip in the direct signal."""
    rise = min(size//2, max(2, rise))
    fall = min(size-rise, max(2, fall))
    env = np.ones(size, np.float32)
    env[:rise] = np.sin(np.linspace(0., np.pi/2, rise, dtype=np.float32))**2
    env[-fall:] = np.cos(np.linspace(0., np.pi/2, fall, dtype=np.float32))**2
    env[-1] = 0.
    return env


def _print(dst, source, env, gain, pan):
    """Leave the stereo center intact and keep the wash behind the direct attack."""
    # Fold only part of the room back into the center. Keep the remaining
    # side information from the player's real stereo take.
    mid = source.mean(axis=1)
    side = (source[:, 0]-source[:, 1])*.31
    wet = env*gain
    dst *= (1.-.22*wet)[:, None]
    dst[:, 0] += wet*(mid*(1.+pan)-side)
    dst[:, 1] += wet*(mid*(1.-pan)+side)


def process(audio, sr, plan, fx, score=None):
    """Cut on the absolute song clock and work inside one performed harmony at a time."""
    out = audio.copy()
    if not len(audio) or not fx["depth"]:
        return out
    half = fx["mode"] == "halfspeed"
    # Filter *before* slowing the tape: a doubled left hand must stay
    # out of the 808's octave. Upsampling removes the mirrored high band.
    lo, hi = (262., 5600.) if half else (225., 3950.)
    sos = signal.butter(3, (lo, min(hi, sr*.43)), "bandpass", fs=sr,
                        output="sos").astype(np.float32)
    step = 15.*sr/plan["bpm"]
    swing = drums.swing_for(plan)
    offset = plan.get("_audition", {}).get("start", 0)
    origin = round(offset*(15./plan["bpm"])*sr)
    phase = fx["phase"]
    amount = min(1.2, fx["depth"])*(.78 if plan.get("density") == "open" else 1.)
    for role, local, bar, first, stop in studio_depth.chord_windows(plan, sr, len(audio), score):
        def frame(t):
            return round((offset+bar*16+drums.apply_swing(t, swing))*step)-origin

        src = signal.sosfilt(sos, audio[first:stop], axis=0)
        level = np.max(np.abs(src), axis=1)
        peak = float(level.max())
        if peak < .0001:
            continue
        # Find the attack within the written window. A brushed guitar can
        # start on the upstroke and a pad may bloom well after the downbeat.
        onset = max(0, int(np.argmax(level >= peak*.12))-round(.012*sr))
        first += onset
        src = src[onset:]
        side = 1 if (phase+local) % 2 else -1
        gain = amount*{"Verse": .64, "Bridge": 1.12, "Intro": 1.16, "Outro": 1.08}.get(role, 1.)
        if half:
            # Stretch the opening figure through the rest of the bar.
            # Vary the entrance without ever slowing the rhythm section.
            delay = (2, 3, 4, 2)[(phase+local) % 4]
            if role == "Verse":
                delay += 2
            start = max(frame(delay), first+round(min(.10*sr, .8*step)))
            size = stop-start
            if size < .15*sr:
                continue
            wet = signal.resample_poly(src[:(size+1)//2], 2, 1, axis=0, window=("kaiser", 8.))[:size]
            env = _envelope(size, round(.042*sr), round(min(1.8*step, .22*sr)))
            _print(out[start:stop], wet, env, .63*gain, side*.095)
        else:
            # Wind the same attack backwards into an offbeat, well after
            # the pick. Leave the end of every other line open for a reply.
            end = min(stop, frame((11, 15, 10, 14)[(phase+local) % 4]))
            if end-first < 2.75*step:
                end = stop
            size = min(round((5.5+phase%3)*step), end-first-round(.065*sr))
            if size < .17*sr:
                continue
            wet = src[:size][::-1]
            env = _envelope(size, round(.72*size), round(min(.038*sr, .35*step)))
            _print(out[end-size:end], wet, env, .72*gain, side*.23)
    return out
