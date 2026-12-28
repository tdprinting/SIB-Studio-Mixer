"""A pitched stereo return made entirely from the chord player's own performance."""
from __future__ import annotations

from functools import lru_cache
import re

import numpy as np
from scipy import signal

from . import studio_depth


def requested(text):
    text = " ".join((text or "").lower().split())
    if re.search(r"\b(?:without|no|skip|avoid|remove) (?:any |the )?(?:octave )?shimmer(?:ing)?\b"
                 r"|\b(?:no reverb|dry chords|dry keys)\b", text):
        return False
    if re.search(r"\b(?:octave shimmer|shimmer(?:ing)? (?:reverb|chords|keys|pad|verb)|shimmer)\b", text):
        return True


@lru_cache(maxsize=4)
def _room(sr, phase):
    """A slow build into a diffuse tail with a common center and independent sides."""
    rng = np.random.default_rng(0x4155 + phase)
    t = np.arange(round(2.35*sr), dtype=np.float32)/sr
    gain = np.minimum(1., t/.132)**2 * np.exp(-t*2.78)
    gain /= np.sqrt(np.sum(gain*gain))
    mid, side = rng.standard_normal((2, len(t)), dtype=np.float32)
    mid *= gain*.82
    side *= gain*.57
    return np.stack((mid + side, mid - side), axis=1)


def _return(dry, sr, sos, phase):
    """An octave up, with no recirculation or feedback from an earlier harmony."""
    mono = dry.mean(axis=1)
    if np.max(np.abs(mono)) < .0001:
        return None
    send = signal.sosfilt(sos, mono)
    # Downsample before double-speed playback: neither the pick noise nor
    # a high synth partial should fold back down into the vocal range.
    up = signal.resample_poly(send, 1, 2, window=("kaiser", 8.))
    wet = signal.fftconvolve(up[:, None], _room(sr, phase), axes=0)
    return wet[:len(dry)]


def process(audio, sr, plan, fx, score=None):
    """Leave the attack clear and fade the octave away before the chord changes."""
    step = sr*15./plan["bpm"]
    sos = signal.butter(3, (158., min(.19*sr, 2630.)), "bandpass", fs=sr,
                        output="sos").astype(np.float32)
    out = audio.copy()
    depth = min(1.2, fx["depth"]) * (.78 if plan.get("density") == "open" else 1.)
    for role, local, _, first, stop in studio_depth.chord_windows(plan, sr, len(audio), score):
        # The wash comes up behind the opening and the band break. A shorter
        # send in the verse leaves the center available for the next line.
        send = {"Verse": .12, "Intro": .31, "Bridge": .32, "Outro": .26}.get(role, .24)
        delay = round(min(.19*sr, step*(1.25 if local % 2 else .85)))
        length = stop-first-delay
        if length < .17*sr:
            continue
        dry = audio[first:stop]
        wet = _return(dry, sr, sos, fx["phase"])
        if wet is None:
            continue
        # At 40 BPM a bar can outlast this room's entire decay.
        length = min(length, len(wet))
        wet = wet[:length]
        fade = min(length//2, round(min(2.4*step, sr*.27)))
        wet[-fade:] *= np.cos(np.linspace(0., np.pi/2, fade, dtype=np.float32))[:, None]**2
        # A sparse chord and a sustained pad excite different room modes.
        # Limit the return both by energy and by the player's peak. Never
        # normalize quiet material up to a fixed level.
        power = np.einsum("ij,ij->", dry, dry)
        tail = np.einsum("ij,ij->", wet, wet)
        trim = min(1.6, np.sqrt(power/max(1.e-16, tail)),
                   1.6*np.max(np.abs(dry))/max(.0001, np.max(np.abs(wet))))
        if (local + fx["phase"]) % 2:
            wet = wet[:, ::-1]
        out[first+delay:first+delay+length] += wet * (trim*depth*send)
    return out
