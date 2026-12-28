"""Cut a short answering phrase from each bar of the chord player's own take."""
from __future__ import annotations

import re

import numpy as np
from scipy import signal

from . import drums, resampled_chords


WORDING = re.compile(
    r"\b(?:tape[ -]chops?|sample flip|(?:chopped|sliced|resampled|choppy) "
    rf"{resampled_chords.SOURCE}|{resampled_chords.SOURCE} chops?)\b", re.I)


def requested(text):
    """Keep vocal chops, guitar strums and a request for dry chords distinct."""
    text = text or ""
    if re.search(r"\b(?:no|without|avoid|skip) (?:any )?(?:chops?|chopping)\b", text, re.I):
        return False
    if re.search(r"\b(?:no|without|skip|avoid) (?:any |the )?" + WORDING.pattern, text, re.I):
        return False
    if WORDING.search(text):
        return True


def assign(idea, roles):
    """'Chopped piano and flute' and 'flute with chopped piano' mean the same band."""
    if not roles or not requested(idea):
        return roles
    return chord_player(WORDING.search(idea)[0].lower(), roles)


def chord_player(wording, roles):
    """Place the named sample source at the chord seat, preserving the other roles."""
    from . import sounds
    candidates = sorted(sounds.WORD_ROLE, key=len, reverse=True)
    role = next((sounds.WORD_ROLE[word] for word in candidates
                 if re.search(r"\b"+re.escape(word)+r"s?\b", wording)), None)
    if role not in roles:
        return roles
    rest = [r for r in roles if r != role]
    return [rest[0] if rest else "", role, *rest[1:]]


# Sixteenth, gate, playback speed. Negative speed pulls the chord into the
# next offbeat. All sources stay inside one harmony, including the reverses.
_CALLS = (
    ((6, 2.7, 1), (11, 2.1, 2)),
    ((3, 1.5, 2), (6, 2.8, 1), (12, 2.6, -1)),
    ((5, 2.3, 1), (10, 1.55, 2), (13, 1.7, 1)),
    ((6, 3.1, -1), (10, 2.6, 1)),
)
_ANSWERS = (
    ((10, 2.6, -2), (13, 1.7, 1)),
    ((7, 3.25, 1),),
    ((4, 1.55, 1), (7, 1.55, 2)),
    ((9, 3.4, -1),),
)


def _phrase(fx, role, bar):
    choice = fx["phase"] % 4
    if role in ("Verse", "Outro"):
        return _ANSWERS[choice][-1:] if bar % 2 else ()
    if bar % 4 == 3:
        return _ANSWERS[(choice + fx["period"]) % 4]
    if bar % 2:
        return _ANSWERS[choice]
    return _CALLS[choice]


def _slice(source, rate, size, sr):
    """A tapered splice with anti-alias filtering before double-speed playback."""
    if abs(rate) == 2:
        source = signal.resample_poly(source[:size*2], 1, 2)
    tap = source[:size]
    if rate < 0:
        tap = tap[::-1]
    # A reversed attack needs a longer ramp into the swell and a short
    # release. Start and end at zero even on an off-grid sustained note.
    up = min(len(tap)//2, round(sr*(.066 if rate < 0 else .009)))
    down = min(len(tap)//2, round(sr*(.022 if rate < 0 else .064)))
    env = np.ones(len(tap), np.float32)
    env[:up] = np.sin(np.linspace(0., np.pi/2, up))**2
    env[-down:] = np.cos(np.linspace(0., np.pi/2, down))**2
    return tap, env


def process(audio, sr, plan, fx, score=None):
    """Use the player's swing and real attacks. Leave dry downbeats and stops alone."""
    from . import studio_depth
    step = 15.*sr/plan["bpm"]
    swing = drums.swing_for(plan)
    clock = plan.get("_audition", {})
    offset = clock.get("start", 0)
    origin = round(offset*(15./plan["bpm"])*sr)

    def frame(t):
        # Round each source cut and destination on the full song clock. At
        # fractional tempos a single sample can change a reversed pick attack.
        return round((offset+t)*step)-origin

    out = audio.copy()
    # Filter before cutting. Never read a previous slice or a different bar
    # into the splice, and allocate only one bar of working audio at a time.
    sos = signal.butter(2, [285., min(.41*sr, 3850.)], btype="bandpass",
                        fs=sr, output="sos").astype(np.float32)
    depth = min(1.15, fx["depth"]) * (.74 if plan.get("density") == "open" else 1.)
    for role, local, bar, first, stop in studio_depth.chord_windows(plan, sr, len(audio), score):
        phrase = _phrase(fx, role, local)
        if not phrase:
            continue
        src = signal.sosfilt(sos, audio[first:stop].mean(axis=1))
        peak = np.max(np.abs(src))
        if peak < .0003:
            continue
        attack = max(0, np.argmax(np.abs(src) > .18*peak)-round(.006*sr))
        for j, (t, gate, rate) in enumerate(phrase):
            pos = frame(drums.apply_swing(16*bar+t, swing))
            size = min(stop-pos, round(gate*step), (len(src)-attack)//abs(rate))
            if pos < first+attack+.8*step or size < .08*sr:
                continue
            tap, env = _slice(src[attack:], rate, size, sr)
            pan = (1., .56) if (local+j+fx["phase"]) % 2 else (.56, 1.)
            wet = (.52 if abs(rate) == 2 else .71)*depth
            if role in ("Verse", "Outro"):
                wet *= .64
            dst = out[pos:pos+size]
            dst *= (1.-.48*wet*env)[:, None]
            dst += (wet*tap*env)[:, None]*np.asarray(pan, np.float32)
    return out
