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
    round_pickup = picked and plan["design"].get("country_performance") == 1
    step = 15./plan["bpm"]
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    touch_at = performance.expression(plan, part, config["seed"] ^ (0x6F77 if part == "melody" else 0x189A))
    take = []
    last_slide = -16.
    last_wide = -64.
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
            wait = spacing if seconds > .5 else 9.
            glide = seconds > .18
            if round_pickup and len(take) > 1:
                # Pick a repeated short figure cleanly. Keep a long bar
                # move for a held destination, never two wide sweeps on
                # consecutive bars. A small step can connect more often.
                wide = abs(distance) >= 3
                wait = 12. if wide else 7.75
                glide = (seconds >= .36 and (not wide or
                         (seconds >= .61 and length*step > .35 and start-last_wide >= 28.)))
            if linked and config["slides"] and glide and start-last_slide >= wait:
                mode = "gliss"
                if abs(distance) >= 3:
                    last_wide = start
                approach = float(distance)
                speed = min(seconds*.47, .072+.027*abs(distance))
                length = max(length, start-previous)
            # One vibrating string, one MIDI pitch wheel. Finish the last
            # gesture before starting another, even at the heaviest swing.
            length = min(length, max(.02, start-previous-.007/step))
            take[-1] = previous, length, pitch, level, touch
        # Let an exposed opening note take a pedal bend. Save later bends
        # for longer replies with a full bar of space since the last slide.
        patient = round_pickup and bool(take)
        if (not linked and config["bends"] and seconds > (.55 if patient else .40)
                and start-last_slide > (15.75 if patient else 9.)
                and (not take or rng.random() < (.30 if patient else .57))):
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
        if round_pickup:
            # Let longer notes sing. Keep the small vibrato on a quick
            # answer from sounding like a second bend.
            depth *= .38 + .32*min(1., max(0., (seconds-.42)/.65))
            if mode == "gliss":
                if abs(approach) >= 3:
                    speed *= .85
            else:
                # Pick the entrance and ease up to full volume behind it.
                # A bar slide continues the same string without a new pick.
                accent = min(1., max(0., (velocity-50)/52.))
                contact = .59+.18*accent if mode == "pedal" else .78+.20*accent
                if linked:
                    contact *= .62
                swell = min(swell, .135 if mode == "pedal" else .055)
        touch = guitar.Touch(-1, mode, approach, speed, depth, rng.uniform(4.35, 5.12),
                             soft=soft, expressive=True, swell=swell, contact=contact,
                             round_pickup=round_pickup)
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


def _pickup(wave, pitch, sr, frames):
    """Warm the lower strings and keep the recorded pick audible through the pedal."""
    from .. import dsp
    # The second and third harmonics dominate the middle register. The
    # high strings already have a strong fundamental and a bright attack.
    root = 440.*2**((pitch-69)/12.)
    high = min(1., max(0., (pitch-65)/7.))
    sos = np.vstack((
        dsp.biquad_sos("peak", 2.35*root, sr, q=.88, gain_db=-4.8+2.8*high),
        dsp.biquad_sos("peak", root, sr, q=1.75, gain_db=2.2-2.*high),
        dsp.biquad_sos("highshelf", 2600, sr, q=.7, gain_db=6.-3.8*high),
    ))
    # Match the front of each take, independent of the length of a preview.
    # Leave enough source for the fastest downward slide (five semitones).
    front = max(1, round(.22*sr))
    source = wave[:max(front, int(1.5*frames)+2)]
    shaped = dsp.sosfilt(sos, source)
    before = np.mean(source[:front]**2)
    after = np.mean(shaped[:front]**2)
    shaped *= np.clip(np.sqrt(before/max(after, 1.e-14)), .76, 1.52)
    return shaped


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
        if (touch.round_pickup and index.get("clean")) or group not in index:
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
        if touch.round_pickup:
            wave = _pickup(wave, pitch, sr, n)
            sustain = 1.+1.04*(1.-np.exp(-age*1.2))
        else:
            sustain = 1.+1.36*(1.-np.exp(-age*1.45))
        amp = level*(velocity/112.)**1.19 * _volume(age, attack, touch.contact)*sustain
        fade = min(n//2, max(2, round((.05 if slide else .026)*sr), n-round(duration*sr)))
        amp[-fade:] *= _swell(np.linspace(1, 0, fade, dtype=np.float32), 1.)
        played = guitar._warp(wave, touch, n, sr, cents)
        out[at:end] += played*amp[:, None]
    return out
