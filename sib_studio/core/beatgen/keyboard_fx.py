"""Three ways to record an accompaniment. Keep one performance and its clock."""
from __future__ import annotations

import re

import numpy as np
from scipy import signal

from .. import dsp

MODES = {"suitcase": "Suitcase tremolo", "record": "Worn record", "piano_room": "Piano room"}
_BANDS = {
    # First voice the pickup/cabinet. Saturation follows the player's actual touch.
    "suitcase": ((330., 1.6, .86), (1190., -7., .62), (2710., -3., .7)),
    "record": ((260., -3., .92), (1330., 5.8, .78), (2370., 2., .81)),
    "piano_room": ((310., -2.3, .72), (780., 2., .85), (2230., 1.5, .9)),
}


_ELECTRIC = ("live:stage73", "live:fmkeys", "live:wurli", "live:pianet", "live:cp80",
             "synth:tapekeys", "synth:epiano")
_KEYS = (*_ELECTRIC, "live:piano", "live:grand", "live:c5grand", "live:felt", "synth:piano")
PATTERN = r"(?:suitcase (?:tremolo|keys)|worn[ -]record(?: keys)?|piano room(?! (?:to|for|around)\b))"
_SKIP = (r"\b(?:no|skip|avoid|without|don't (?:add|use|want)|remove|disable)"
         r" (?:(?:the|a|any|extra|more) )?")


def instrument_text(text):
    """A 'piano room' print shouldn't recruit another piano or mute guitar."""
    return re.sub(rf"\b(?:{_SKIP})?{PATTERN}\b", " ", text, flags=re.I)


def request(text):
    """An explicit choice also works on non-keyboard chord instruments."""
    for match in re.finditer(rf"\b{PATTERN}\b", text, re.I):
        if re.search(_SKIP+"$", text[:match.start()], re.I):
            return "off"
        return {"s": "suitcase", "w": "record", "p": "piano_room"}[match[0][0].lower()]


def preferred(plan, text):
    """Pick a recording style for a new accompaniment at writing time only."""
    d = plan.get("director") or {}
    sound = plan["sounds"].get("chords")
    if (not (d.get("band") or d.get("staging")) or d.get("preserve")
            or sound not in _KEYS or plan.get("humanize", .2) <= 0
            or plan.get("palette") == "acoustic" or plan.get("style") == "country"
            or plan.get("edited_parts") or plan.get("vocal_hook")
            or (plan.get("design") or {}).get("manual_comp")
            or re.search(r"\b(?:dry|unprocessed|no effects?|no fx|no reverb|mono|"
                         r"no (?:tremolo|room|panning|modulation|tape)|without effects?)\b", text)):
        return
    if sound in _ELECTRIC and re.search(r"\b(?:soul(?:ful)?|tremolo|pulsing keys|swaying)\b", text):
        return "suitcase"
    if d.get("signature") == "jazz" or re.search(r"\b(?:jazz|jazzy|smoky|small club)\b", text):
        return "piano_room"
    if d.get("riff") or re.search(r"\b(?:worn|dusty|vinyl|vintage|tape loop|old record|piano riff)\b", text):
        return "record"
    # Keep plain takes in the rotation. In particular, a bright moving
    # lead can use a stable, even accompaniment instead of two pulses.
    choice = (plan["seed"] ^ 0x28B4) % 9
    if choice == 0 or choice == 1 and sound not in _ELECTRIC:
        return "piano_room"
    if choice in (1, 2) and sound in _ELECTRIC:
        return "suitcase"
    if choice in (3, 4) and plan.get("mood") in ("dark", "sad", "mysterious", "emotional"):
        return "record"


def process(a, sr, mode, fx, bpm, origin):
    if not len(a) or sr < 8000:
        return a
    strength = min(1.18, max(0., float(fx["depth"])))
    if strength == 0.:
        return a
    phase = int(fx["phase"]) % 8
    out = np.empty_like(a)
    bands = [dsp.biquad_sos("peak", min(hz, .42*sr), sr, q, db*strength)
             for hz, db, q in _BANDS[mode]]
    bands = np.vstack(bands).astype(np.float32)
    state = np.zeros((len(bands), 2, 2), np.float32)
    history = np.zeros((round(.003*sr)+4, 2), np.float32)
    # Keep opposite channels and the pitch wobble on the same clock even
    # for a four-bar comparison started partway through the performance.
    beat = bpm / 60.
    rate = beat*min((1., 1.5, 2., 3.), key=lambda n: abs(3.25-beat*n))
    for i in range(0, len(a), 65536):
        dry = a[i:i+65536]
        x, state = signal.sosfilt(bands, dry, axis=0, zi=state)
        if mode != "piano_room":
            t = (np.arange(len(x))+i+origin)/sr
        if mode == "suitcase":
            # The two lamps illuminate alternately. Put movement on the
            # common signal. In mono, only the gentle tremolo survives.
            gain = np.tanh(1.6*np.sin(2.*np.pi*rate*t + .8*phase)).astype(np.float32)
            x = np.tanh(x*2.13)*.47
            x *= (1.-.125*strength*np.cos(2.*np.pi*rate*t+.8*phase)).astype(np.float32)[:, None]
            sway = gain*(strength*.195)*(x[:, 0]+x[:, 1])
            x[:, 0] += sway
            x[:, 1] -= sway
        elif mode == "record":
            # Bias a parallel preamp to let a quiet tine show an octave
            # above its fundamental. Speed is shared by the stereo pair.
            bias = np.float32(.29)
            tone = (np.tanh(x*5.3+bias)-np.tanh(bias))*.212
            x = .51*x + .56*tone
            x += (x[:, :1]-x[:, 1:]) * np.array([.18, -.18], np.float32)
            wow = np.sin(2.*np.pi*(.38+.037*phase)*t+.77*phase)
            flutter = np.sin(2.*np.pi*4.8*t+.93*wow)
            delay = sr*(.00121+strength*(.00081*wow+.000054*flutter))
            source = np.concatenate((history, x))
            clock = np.arange(len(x))+len(history)-delay
            older = clock.astype(np.int32)
            frac = (clock-older).astype(np.float32)[:,None]
            history = source[-len(history):].copy()
            x = source[older]+frac*(source[older+1]-source[older])
        else:
            # Alternate left/right early arrivals, then send the result to
            # the same room as the rest of the players. No feedback tail.
            x = .88*x
            for left, right, gain in ((.0127,.0192,.39), (.0291,.023,-.28), (.042,.052,.23),
                                      (.071,.081,.15), (.099,.116,-.09)):
                for ch,d in enumerate((left, right)):
                    offset = round(sr*d)
                    start = max(offset, i)
                    end = i+len(dry)
                    if end > start:
                        z = a[start-offset:end-offset]
                        x[start-i:, ch] += (z[:,0]+z[:,1])*(.5*gain*strength)
        out[i:i+len(x)] = x
    return out
