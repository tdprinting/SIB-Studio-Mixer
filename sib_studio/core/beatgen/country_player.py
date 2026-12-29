"""Bowed and blown leads, and a second acoustic take for the chorus."""
from __future__ import annotations

from dataclasses import replace
import random

import numpy as np
from scipy import signal

from . import guitar, recorded_tone, songcraft


def active(plan, part):
    return (plan.get("style") == "country" and songcraft.active(plan, "studio_depth")
            and part not in plan.get("edited_parts", ()))


def kit(plan):
    """The drummer keeps the same kit and velocity layers after a grid edit."""
    if (plan.get("style") == "country" and plan["sounds"].get("drums") == "kit:country"
            and songcraft.active(plan, "studio_depth")):
        return (plan.get("playing") or {}).get("country")


def inflect(plan, part, notes, strength):
    """Use the same slow scoop, slur and vibrato curves in MIDI and audio."""
    from . import performance
    name = plan["sounds"][part]
    if (name not in ("live:solo", "live:harmonica") or part not in ("melody", "counter")
            or not active(plan, part)):
        return notes
    fiddle = name == "live:solo"
    step = 15./plan["bpm"]
    touch_at = performance.expression(plan, part, plan["arrangement_seed"] ^ (0x1D78 if fiddle else 0xA67))
    played = []
    for i, (t, d, m, v, *_) in enumerate(notes):
        # The bow can arrive just ahead of the written downbeat.
        rng = touch_at(round(t))
        # The sampler plays these instruments monophonically. Match that
        # on a pitch-bending MIDI channel before sending the next gesture.
        if i+1 < len(notes):
            d = min(d, max(.025, notes[i+1][0]-t-.008/step))
        seconds = d*step
        linked = False
        bend = speed = depth = 0.
        if played:
            s, length, old, *_ = played[-1]
            linked = (t-s-length)*step < .09 and 0 < abs(m-old) <= 5
            if linked and seconds > .145:
                # A bow change or a harmonica draw begins close to the
                # previous pitch, then settles quickly on the new note.
                bend = max(-.84, min(.84, (old-m)*(.26 if fiddle else .19))) * strength
                speed = min(seconds*.32, (.047 if fiddle else .066) + .008*abs(old-m))
        if not linked and seconds > .35:
            bend = (-.31 if fiddle else -.55)*strength*rng.uniform(.63, 1.15)
            speed = min(seconds*.28, .079 if fiddle else .117)
        if seconds > .39:
            depth = (.075 if fiddle else .055)*strength*rng.uniform(.78, 1.21)
        touch = guitar.Touch(-1, "slur" if linked else "bow" if fiddle else "draw",
                             bend, speed, depth, rng.uniform(4.65, 5.68), expressive=True)
        played.append((t, d, m, v, touch))
    return played


def play(name, events, sr, frames, index, stroke, sample, *, first=0):
    """Overlap only the ends of joined bows or breaths, with smooth releases."""
    out = np.zeros((frames, 2), np.float32)
    counts, sources = {}, {}
    fiddle = name == "solo"
    for i, (t, m, v, d, touch) in enumerate(events):
        start = round(t*sr)
        if start >= frames or d <= 0 or v <= 0:
            continue
        root = min(index[name], key=lambda k: (abs(k-m), k))
        file = stroke(name, root, v >= (99 if fiddle else 86), counts, index)
        if i < first:
            continue
        key = (file, recorded_tone.shift(file, m-root))
        wave = sample(*key, sr)
        if key not in sources:
            sources[key] = recorded_tone.prepare(wave, sr, name)
        trim, level, support = sources[key]
        wave = wave[trim:]
        linked = i+1 < len(events) and events[i+1][4].mode == "slur"
        tail = .17 if fiddle else .122
        stop = min(frames, start+round((d+tail)*sr))
        if i+1 < len(events):
            stop = min(stop, round((events[i+1][0]+(.041 if linked else .005))*sr))
        if stop-start > len(wave) and round((d+.05)*sr) > len(wave):
            wave = recorded_tone.sustain(wave, sr, stop-start)
        n = min(stop-start, len(wave))
        if n < 4:
            continue
        # _warp may share the cached recording when the gesture is flat.
        y = guitar._warp(wave, touch, n, sr) * (level*(v/112.)**1.19)
        ramp = min(n//3, max(2, round(sr*(.039 if touch.mode == "slur" else .013))))
        y[:ramp] *= np.linspace(0., 1., ramp, dtype=np.float32)[:, None]
        bloom = min(n, round(.47*sr))
        y[:bloom] *= np.linspace(support, 1., bloom, dtype=np.float32)[:, None]
        fade = min(n//2, max(round((.046 if linked else .022)*sr), n-round(d*sr)))
        y[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)[:, None]
        # The recording can cover the whole written note but end partway
        # through its release. Leave the rest of the tail silent.
        out[start:start+n] += y
    return out


def doubles(plan):
    return (active(plan, "chords") and guitar.accompany(plan)
            and plan["sounds"]["chords"] in ("live:guitar", "live:steelgtr", "live:nylon"))


def double(audio, notes, plan, sections, sr, *, window=None):
    """Double the played upper strings with a different recorded guitar.

    Both microphones belong to the chord stem and play the same MIDI notes.
    Use short section buffers to avoid keeping a second full song in memory.
    """
    from . import session
    if (not notes or not doubles(plan) or not session.installed()
            or len(notes[0]) < 5 or not isinstance(notes[0][4], guitar.Touch)):
        return
    other = "guitar" if plan["sounds"]["chords"] == "live:steelgtr" else "steelgtr"
    if other not in session._players():
        return
    step = 15./plan["bpm"]
    rng = random.Random(plan["arrangement_seed"] ^ 0x31B8)
    offset = visit = 0
    begin, stop = window if window is not None else (0., float("inf"))
    for role, bars, _, parts in sections:
        lo = offset
        offset += 16*bars
        if lo >= stop:
            break
        if role not in songcraft.CHORUS or "chords" not in parts:
            continue
        start = max(0, round((lo-begin)*step*sr))
        end = min(len(audio), round((min(stop, offset)-begin)*step*sr))
        second = []
        last = -10
        for t, d, m, v, touch in notes:
            # A downstroke may lead the beat by a few milliseconds.
            if not lo <= t+.05 < offset or m < 50 or touch.mode == "mute":
                continue
            if t-last > .5:
                delay = rng.uniform(.009, .026)
            last = t
            at = max(0., (t-lo)*step + delay + rng.uniform(-.003, .003))
            velocity = max(1, min(112, round(v*rng.uniform(.84, 1.09))))
            second.append((at, m, velocity, d*step*rng.uniform(.76, .98),
                           replace(touch, noise="", soft=velocity < 65)))
        if not second:
            continue
        if end-start < 4:
            # Earlier hooks still advance the player's delay and dynamics.
            visit += 1
            continue
        second.sort(key=lambda e: e[0])
        first = 0
        if window:
            shift = max(0., (round(begin*step*sr)-round(lo*step*sr))/sr)
            first = sum(at < shift for at, *_ in second)
            second = [(max(0., at-shift), *rest) for at, *rest in second if at < (stop-lo)*step]
        layer = session.play(other, second, sr, end-start, expressive=True, first=first)
        # Leave the thumb and bass centered. Blend the second player's pick
        # on the right, opening up on later choruses and the B half of loops.
        sos = signal.butter(2, min(.9, 2*173/sr), "highpass", output="sos").astype(np.float32)
        right = signal.sosfilt(sos, layer.mean(axis=1))
        original = audio[start:end]
        ref = np.sqrt(np.mean(original**2))
        level = np.sqrt(np.mean(right**2))
        if min(ref, level) < 1.e-6:
            continue
        amount = .54 if visit or role == "Loop B" else .46
        if plan.get("take") == "Space":
            amount *= .73
        right *= float(np.clip(ref/level, .55, 2.1))*amount
        fade = min(len(right)//2, round(.042*sr))
        edge = np.linspace(0., 1., fade, dtype=np.float32)
        right[:fade] *= edge
        right[-fade:] *= edge[::-1]
        original[:, 0] += right*.12
        original[:, 1] += right
        visit += 1
