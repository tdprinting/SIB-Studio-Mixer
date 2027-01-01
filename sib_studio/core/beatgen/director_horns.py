"""Session trumpet calls and the driven synth part behind them."""
from __future__ import annotations

import re
from functools import lru_cache

import numpy as np
from scipy import signal


def voice(plan, part):
    """Use an alignment key so edits also invalidate the right stem."""
    from . import recorded_tone as tone, sends
    d = plan.get("director")
    if (part not in ("melody", "chords") or not isinstance(d, dict)
            or d.get("version") != 1 or d.get("signature") != "brass"
            or type(d.get("brass_touch")) is not int or d["brass_touch"] != 1
            or d.get("mode") == "classic" or d.get("preserve")
            or plan.get("style") not in ("rage", "trap", "melodic_trap", "drill")
            or plan.get("palette") != "session" or plan.get("humanize", .2) <= 0
            or plan.get("density") == "original" or plan.get("direction") == "switch"
            or (plan.get("custom_sections") and not (plan.get("_audition") or {}).get("generated_form"))
            or part in plan.get("edited_parts", ()) or plan.get("vocal_fit")
            or plan.get("reference") or plan.get("sketch") or plan.get("songbook")
            or (plan.get("instrument_clip") or {}).get("enabled")
            or (plan.get("treatment") or {}).get("enabled") is False):
        return
    options = plan.get("design") or {}
    send = sends.route(plan, part)
    if (send.dry or send.room != "auto" or not send.echo or options.get("session_mix") != 1
            or options.get("player_edits") or options.get("section_parts")
            or options.get("omit_parts") or options.get("keyboard_ranges")):
        return
    sound = (plan.get("sounds") or {}).get(part)
    if sound == "live:brass" and part == "melody":
        if re.search(r"\b(?:soft|smooth|gentle|dry|solo|single|subtle) (?:open )?(?:brass|horns?|trumpets?)\b",
                     plan.get("idea") or "", re.I):
            return
        return tone.BRASS_PUSH if plan.get("style") == "rage" else tone.BRASS_TOUCH
    if (part == "chords" and sound == "synth:lead" and not options.get("manual_comp")
            and re.search(r"\b(?:distorted|overdriven|fuzz(?:y)?) synth\b", plan.get("idea") or "", re.I)):
        return tone.BRASS_DRIVE


@lru_cache(maxsize=10)
def _edge(sr):
    return signal.butter(2, [1580., min(6200., .405*sr)], btype="bandpass",
                         fs=sr, output="sos").astype(np.float32)


def _shape(x, sr, force, bite, pressure):
    """Push a little more lip buzz through a parallel band-limited path."""
    level = float(np.mean(x*x))**.5
    if level < 1.e-5:
        return x
    peak = float(np.max(np.abs(x)))
    y = x/level
    bias = np.float32(.37)
    wet = np.tanh(y*(pressure*(.66+.44*force))+bias)-np.tanh(bias)
    filt = _edge(sr)
    edge = signal.sosfilt(filt, wet, axis=0)
    edge = signal.sosfilt(filt, edge[::-1], axis=0)[::-1]
    support = min(3., bite/(float(np.mean(edge*edge))**.5+1.e-6))
    y += support*edge
    scale = min(1.08*level/(float(np.mean(y*y))**.5+1.e-8),
                1.12*peak/(float(np.max(np.abs(y)))+1.e-8))
    return y*scale


def _take(x, sr, note, stroke, level, index, read):
    roots = [k for k, layers in index.get("brass", {}).items() if layers.get(1) and abs(k-note) <= 4]
    if not roots:
        return
    roots.sort(key=lambda k: (abs(k-note), k))
    root = roots[1] if len(roots) > 1 and stroke % 3 == 1 else roots[0]
    files = index["brass"][root][1]
    wet = read(files[stroke % len(files)], note-root, sr)
    offset = round((.002+.0011*((stroke+note)%5))*sr)
    n = min(len(wet), len(x)-offset)
    if n < 48:
        return
    width = min(n, round(.12*sr))
    strength = np.mean(wet[:width]**2)
    if strength > 1.e-7:
        support = wet[:n]*min(1.6, level/float(strength)**.5)
        attack = min(n//2, round(.002*sr))
        ramp = np.linspace(0., 1., attack, dtype=np.float32)[:, None]
        support[:attack] *= ramp
        support[-attack:] *= ramp[::-1]
        x[offset:offset+n] += support


def call(x, sr, velocity, note, stroke, push, index, read):
    """Vary the attack pressure of this recorded take, retaining its pitch."""
    if sr < 12000 or len(x) < 96:
        return x
    x = x.copy()
    accent = min(1., max(0., (velocity-54.)/50.))
    # A small lip scoop reaches concert pitch as the note opens. Both
    # microphones follow the same time path and the gate stays in place.
    n = min(len(x), round(.23*sr))
    pos = np.arange(n, dtype=np.float32)
    t = pos/sr
    dip = (.00034 if push else .00022)*(.73+.06*((stroke+note)%6))
    skew = pos-dip*sr*(1.-np.exp(-t/.018))*np.maximum(0., 1.-t/.23)**2
    for ch in range(2):
        x[:n, ch] = np.interp(skew, pos, x[:n, ch])
    original = float(np.mean(x*x))**.5
    peak = float(np.max(np.abs(x)))
    level = float(np.mean(x[:round(.12*sr)]**2))**.5
    # Reinforce short calls with the bright layer of the same trumpet.
    # Only the higher Rage calls take the lower octave too.
    _take(x, sr, note, stroke, level*((.73 if push else .23)+.65*accent), index, read)
    if push and note >= 65:
        _take(x, sr, note-12, stroke+2, level*(.96+.32*accent), index, read)
    bite = (.40 if push else .18)*(.43+.83*accent)
    y = _shape(x, sr, accent, bite, 1.8 if push else 1.25)
    y[:n] *= (1.+(.36 if push else .24)*accent*np.exp(-t/.064))[:, None]
    attack = min(n//2, round(.003*sr))
    y[:attack] *= np.linspace(0., 1., attack, dtype=np.float32)[:, None]
    y *= min(1.08*original/(float(np.mean(y*y))**.5+1.e-8), 1.12*peak/(float(np.max(np.abs(y)))+1.e-8))
    return y


def drive(x, sr, velocity):
    """Apply overdrive before summing the notes of a chosen synth chord."""
    if sr < 12000 or len(x) < 96:
        return x
    force = min(1., max(0., velocity/102.))
    y = _shape(x, sr, force, .56, 2.55)
    if y is x:
        return x
    t = np.arange(len(y), dtype=np.float32)/sr
    mix = (.33+.67*np.exp(-t/.245))[:, None]
    edge = min(len(y)//2, round(.003*sr))
    ramp = np.linspace(0., 1., edge, dtype=np.float32)[:, None]
    mix[:edge] *= ramp
    mix[-edge:] *= ramp[::-1]
    y[:] = x+(y-x)*mix
    return y
