"""Pedal-steel-style phrasing performed with the bank's electric guitar recordings."""
from __future__ import annotations

import numpy as np

from . import drums, guitar, studio_depth, theory


def perform(plan, part, score, feel, strength):
    """Pick, then bring the note up with the volume pedal as the bar settles."""
    from . import performance
    swing = drums.swing_for(plan)
    if (part not in ("melody", "counter") or not studio_depth.active(plan)
            or part in plan.get("edited_parts", ()) or not plan.get("guitar")):
        return score, swing, False
    config = plan["guitar"]
    from . import song_lead
    picked = song_lead.active(plan) and plan["design"].get("phrase_dynamics") == 1
    step = 15./plan["bpm"]
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    touch_at = performance.expression(plan, part, config["seed"] ^ (0x6F77 if part == "melody" else 0x189A))
    take = []
    last_slide = -16.
    for t, d, m, v, *_ in sorted(score, key=lambda n: n[0]):
        rng = touch_at(t)
        # Pick a little ahead of the intended swell. A generated passage is
        # monophonic; the row of ordinary MIDI notes stays editable.
        drift = (feel[0]*.44 + rng.uniform(-6., 9.))*strength*.001
        start = max(0., drums.apply_swing(t, swing)+drift/step)
        seconds = d*step
        approach = speed = depth = 0.
        mode = "steel"
        linked = False
        if take:
            previous, length, pitch, level, touch = take[-1]
            distance = pitch-m
            gap = (start-previous-length)*step
            linked = -.08 <= gap < .105 and 0 < abs(distance) <= 5
            # A long opening pedal bend can resolve with a connected slide
            # on the next quarter note. Keep quicker runs mostly unbent.
            spacing = 3.75 if touch.mode == "pedal" and length*step > .5 else 5.
            if (linked and config["slides"] and seconds > .18
                    and start-last_slide >= (spacing if seconds > .5 else 9.)):
                mode = "gliss"
                approach = float(distance)
                speed = min(seconds*.47, .072+.027*abs(distance))
                length = max(length, start-previous)
            # One vibrating string, one MIDI pitch wheel. Finish the last
            # gesture before starting another, even at the heaviest swing.
            length = min(length, max(.02, start-previous-.007/step))
            take[-1] = previous, length, pitch, level, touch
        if (not linked and config["bends"] and seconds > .40
                and start-last_slide > 9 and (not take or rng.random() < .57)):
            mode = "pedal"
            approach = -1. if (m-1) % 12 in scale else -2.
            speed = min(seconds*.44, rng.uniform(.18, .29))
        if speed:
            last_slide = start
        if seconds > .36 and config["bends"]:
            depth = rng.uniform(.074, .117)*min(1., strength*1.35)
        swell = min(seconds*.53, .046 if mode == "gliss" else
                    rng.uniform(.056, .098) if linked else rng.uniform(.119, .21))
        velocity = min(127, max(1, round(v*rng.uniform(.96, 1.045)*(.94 if linked else 1.))))
        # Let some of the pick through before the pedal brings up the
        # sustain. A slide continues the same string, without another pick.
        contact = 0.
        soft = linked or velocity < 93
        if picked and mode != "gliss":
            if not linked and t % 8 in (0, 2, 4) and velocity >= 73:
                soft = False
            contact = .24 if mode == "pedal" else .59
            if linked:
                contact *= .44
        touch = guitar.Touch(-1, mode, approach, speed, depth, rng.uniform(4.35, 5.12),
                             soft=soft, expressive=True, swell=swell, contact=contact)
        take.append((start, d, m, velocity, touch))
    return take, 0., True


def audition(root):
    return [(0, 3.92, root, 89, guitar.Touch(-1, "pedal", -2., .19, .07, swell=.123)),
            (4, 4.35, root+4, 84, guitar.Touch(-1, "gliss", -4., .158, .09, swell=.048))]


def _swell(age, attack):
    """Volume pedal position. A short first motion lets the slide be heard."""
    a = np.clip(age/max(.001, attack), 0., 1.)
    return a*a*(3.-2.*a)


def _volume(age, attack, contact):
    value = _swell(age, attack)
    if contact:
        value = (1.-contact)*value + contact*_swell(age, min(attack, .007))
    return value


def midi_swell(msgs, channel, first, duration, touch, rate):
    """Print the pedal as CC11, returning expression to full before note-off."""
    length = min(duration-1, round(touch.swell*rate))
    if length <= 1:
        return
    ticks = np.arange(0, length, max(1, round(.008*rate)))
    values = np.rint(127*_volume(ticks/rate, touch.swell, touch.contact)).astype(int)
    for tick, value in zip(ticks, values):
        msgs.append((first+int(tick), 0, bytes([0xB0 | channel, 11, value])))
    msgs.append((first+length, 0, bytes([0xB0 | channel, 11, 127])))


def play(events, sr, frames, index, stroke, sample, *, first=0):
    """Swell through the pick noise and crossfade two bar positions during a slide."""
    out = np.zeros((frames, 2), np.float32)
    counts, levels = {}, {}
    for i, (start, pitch, velocity, duration, gesture) in enumerate(events):
        at = max(0, round(start*sr))
        if at >= frames or duration <= 0 or velocity <= 0:
            continue
        # Unbent written chords and piano roll edits can ring independently.
        touch = gesture if isinstance(gesture, guitar.Touch) else guitar.Touch(pitch, "steel", soft=True)
        group = "twang_soft" if touch.soft and "twang_soft" in index else "twang"
        if group not in index:
            group = "clean"
        root = min(index[group], key=lambda k: (abs(k-pitch), k))
        file = stroke(group, root, velocity >= 98, counts, index)
        if i < first:
            continue
        wave = sample(file, pitch-root, sr)
        key = file, pitch
        if key not in levels:
            levels[key] = guitar._calibrate(wave, pitch, sr)
        trim, level, cents = levels[key]
        wave = wave[trim:]
        release = .245 if duration > .33 else .139
        end = min(frames, at+len(wave), at+round((duration+release)*sr))
        slide = False
        if touch.string == -1 and i+1 < len(events):
            next_at, *_, following = events[i+1]
            slide = isinstance(following, guitar.Touch) and following.mode == "gliss"
            end = min(end, round((next_at+(.048 if slide else .016))*sr))
        n = end-at
        if n < 4:
            continue
        attack = touch.swell or min(.105, duration*.46)
        age = np.arange(n, dtype=np.float32)/sr
        # Gently open the pedal through the recorded string's decay.
        # Keep the slow variation of the original pickup above that ride.
        sustain = 1.+1.36*(1.-np.exp(-age*1.45))
        amp = level*(velocity/112.)**1.19 * _volume(age, attack, touch.contact)*sustain
        fade = min(n//2, max(2, round((.05 if slide else .026)*sr), n-round(duration*sr)))
        amp[-fade:] *= _swell(np.linspace(1, 0, fade, dtype=np.float32), 1.)
        played = guitar._warp(wave, touch, n, sr, cents)
        out[at:end] += played*amp[:, None]
    return out
