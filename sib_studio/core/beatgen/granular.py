"""Granular chord return. Borrow the player's sustain and scatter it into the gaps."""
from __future__ import annotations

import re

import numpy as np
from scipy import signal

from . import resampled_chords, sends, studio_depth


_SOURCE = re.compile(
    r"\bgranular(?:[ -](?:freeze|wash|texture|effect))?(?:\s+(?:on|from|of))?"
    rf"[ -](?:(?:the|a|an)\s+)?(?P<player>{resampled_chords.SOURCE})\b", re.I)
_NEGATIVE = r"\b(?:no|without|avoid|skip|remove|don't use|do not use)\s+(?:(?:any|the|a)\s+)?"
_BEFORE = re.compile(_NEGATIVE + "$", re.I)
_OFF = re.compile(_NEGATIVE + r"granular\b|\bgranular(?: (?:freeze|wash|texture|effect))? off\b", re.I)


def instrument_text(text):
    """Don't recruit a piano when the brief says 'no granular piano'."""
    return _SOURCE.sub(lambda m: " " if _BEFORE.search(text[:m.start()]) else m[0], text)


def request(text):
    text = " ".join((text or "").lower().split())
    if _OFF.search(text):
        return False, None
    if re.search(r"\bgranular\b", text):
        match = _SOURCE.search(text)
        return True, match["player"] if match else None
    return None, None


def _spray(source, sr, step, phase, rng, octave):
    """Window short, detuned grains around two related points in the performance."""
    size = len(source)
    hop = max(1, round(.018*sr))
    count = size//hop
    if not count:
        return None
    blocks = source[:count*hop].reshape(count, hop)
    power = np.einsum("ij,ij->i", blocks, blocks)
    if power.max() < hop*1.e-10:
        return None
    # Choose two audible patches of sustain. Avoid dead time at the end of
    # a staccato stroke, or the grain stream will drop out unpredictably.
    active = np.flatnonzero(power > .08*power.max())
    first = active[len(active)//5]*hop
    last = active[3*len(active)//4]*hop
    delay = round(min(.23*sr, 1.7*step))
    length = min(round(sr*rng.uniform(.115,.205)), (size-delay)//2)
    if length < .05*sr:
        return None
    shape = np.hanning(length).astype("f")
    wet = np.zeros((size,2), np.float32)
    x = np.arange(length, dtype=np.float32)
    distance = max(1, round(length*.34))
    # Alternate left/right fragments. A smaller motion over two beats keeps
    # the stereo image stable, including when a whole section folds to mono.
    for j, at in enumerate(range(delay, size-length+1, distance)):
        position = at/size
        center = first+(last-first)*position
        speed = 2.**(rng.uniform(-7.,7.)/1200.)
        if octave and (phase+j)%7 == 3:
            speed *= 2.
        start = np.clip(center+rng.uniform(-.047,.047)*sr-length*.24, 0, size-2-speed*(length-1))
        read = x*np.float32(speed)+np.float32(start)
        i = read.astype(np.intp)
        grain = source[i]+(source[i+1]-source[i])*(read-i.astype("f"))
        grain *= shape
        pan = (.55 if (phase+j)%2 else -.55)+.23*np.sin(4*np.pi*position+.8*phase)
        gain = .75+.25*np.cos(2*np.pi*(at/(step*4)+.25*phase))
        wet[at:at+length,0] += grain*(gain*np.sqrt(1.-pan))
        wet[at:at+length,1] += grain*(gain*np.sqrt(1.+pan))
    return wet


def process(audio, sr, plan, fx, score=None):
    # One bar at a time: keep individual harmonies and intentional stops
    # separate. The source is the actual band, with no additional samples.
    result = audio.copy()
    if not len(audio) or not fx["depth"]:
        return result
    route = sends.route(plan, "chords")
    step = sr*15./plan["bpm"]
    offset = plan.get("_audition", {}).get("start", 0)//16
    filt = signal.butter(5, (235.,min(.185*sr,3460.)), "bandpass", fs=sr, output="sos").astype("f")
    for role, local, bar, start, stop in studio_depth.chord_windows(plan,sr,len(audio),score):
        direct = audio[start:stop]
        source = signal.sosfilt(filt, direct.mean(axis=1))
        phase = (fx["phase"]+local)%8
        rng = np.random.default_rng((int(plan["seed"]) ^ 0x7CEB ^ (offset+bar)*8191) % 2**32)
        wet = _spray(source,sr,step,phase,rng,route.octave)
        if wet is None:
            continue
        # Keep the dry attack in front. More of the texture comes through
        # in the intro and at the close of each pair of hook phrases.
        level = {"Verse":.12, "Intro":.29, "Bridge":.27, "Outro":.32}.get(role, .24 if local%2 else .19)
        if plan.get("density") == "open":
            level *= .76
        energy = np.einsum("ij,ij->", direct, direct)
        cloud = np.einsum("ij,ij->", wet, wet)
        trim = min(1.65, np.sqrt(energy/max(1.e-14,cloud)),
                   1.2*np.max(np.abs(direct))/max(.0001, np.max(np.abs(wet))))
        if route.duck:
            sends.duck_return(wet, direct, sr, plan["bpm"], .46)
        result[start:stop] += wet*(level*trim*min(1.2,fx["depth"]))
    return result
