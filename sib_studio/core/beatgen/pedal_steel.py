"""Pedal-steel-style phrasing performed with the bank's electric guitar recordings."""
from __future__ import annotations

import numpy as np

from . import drums, guitar, studio_depth, theory


def _two_strings(plan):
    design = plan.get("design") or {}
    return (design.get("nashville_90s") == 1 or
            design.get("nashville_strum") == 1 and plan.get("style") == "country")


def mark_chords(plan, output, chart):
    """Attach the sounding chord before a preview cuts or moves any bars."""
    if not _two_strings(plan):
        return
    for part in ("melody", "counter"):
        track = output[part]
        guest = part == "melody" and (plan.get("vocal_hook") or {}).get("sound") == "live:pedalsteel"
        if plan["sounds"].get(part) != "live:pedalsteel" and not guest:
            continue
        if not isinstance(track, guitar.Notes):
            if guest and part not in plan.get("edited_parts", ()):
                output[part] = guitar.Notes()
                output[part].extend(track)
                track = output[part]
            else:
                continue
        for t, _, m, *_ in track:
            bar = int(t//16)
            if 0 <= bar < len(chart):
                pcs = chart[bar][1]
                # A full scale is a fallback for a missing chord, not a grip.
                track.steel_chords[t, m] = tuple(sorted(pcs)) if len(pcs) < 7 else ()


def _lower_string(m, pcs, bend, previous):
    """Prefer a third under the lead, keeping a common string when possible."""
    candidates = [m-d for d in (4, 3, 5, 7, 8, 9) if m-d >= 55 and (m-d) % 12 in pcs]
    # Give a moving string clearance from the stationary one. Drop out if
    # the only possible approach starts a half step above the lower string.
    return min((p for p in candidates if m+bend-p > 1),
               key=lambda p: abs(m-p-4) + (.62*abs(previous-p) if previous else 0.),
               default=0)


def perform(plan, part, score, feel, strength):
    """Pick, then bring the note up with the volume pedal as the bar settles."""
    from . import performance
    swing = drums.swing_for(plan)
    if (part not in ("melody", "counter") or not studio_depth.active(plan)
            or part in plan.get("edited_parts", ()) or not plan.get("guitar")):
        return score, swing, False
    config = plan["guitar"]
    from . import song_lead
    design = plan.get("design") or {}
    precise_tuning = design.get("mix_pass") == 1
    e9_chordal = _two_strings(plan)
    phrased = design.get("voice_leading") == 1
    harmony = getattr(score, "steel_chords", {})
    picked = song_lead.active(plan) and design.get("phrase_dynamics") == 1
    round_pickup = picked and design.get("country_performance") == 1
    step = 15./plan["bpm"]
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    bar_chords = {}
    if e9_chordal:
        for ct, _, cm, *_ in plan.get("chords") or ():
            bar_chords.setdefault(int(ct // 16), set()).add(int(cm) % 12)
        loop_bars = max(1, int(plan.get("loop_bars") or 8))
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
        if e9_chordal:
            # Keep the editable melody one note per gesture. Its stationary
            # string is attached to the touch, including in a hook excerpt.
            pcs = harmony.get((t, m), bar_chords.get(int(t//16) % loop_bars) or scale)
            do_bend = config["bends"] and seconds >= .42
            if phrased and not config.get("feature"):
                # Let the first arrival sing. Pick short replies and
                # repeated tones straight, then lean into a later cadence.
                do_bend = (do_bend and m % 12 in pcs and start-last_slide >= 7.75
                           and (not take or m != take[-1][2] or start-take[-1][0] >= 12))
            if do_bend:
                last_slide = start
            bend_from = (-2. if (m-2) % 12 in scale else -1.) if do_bend else 0.
            spd = min(.32, max(.16, seconds*.28)) if do_bend else 0.
            partner = 0
            if seconds >= .32:
                if phrased:
                    previous = take[-1][4].partner if take and start-take[-1][0] < 12 else 0
                    partner = _lower_string(m, pcs, bend_from, previous)
                else:
                    partners = [p for p in range(m-7, m-2) if p % 12 in pcs and p >= 55]
                    if partners:
                        partner = min(partners, key=lambda p: (abs((m-p)-4), abs((m-p)-5)))
            lead_touch = guitar.Touch(
                1, "pedal" if do_bend else "steel", bend_from, spd,
                0.042 if seconds >= 0.45 else 0.0, rng.uniform(4.4, 4.9),
                soft=False, expressive=True, swell=0.105 if do_bend else 0.075,
                contact=0.32, round_pickup=False, partner=partner, precise_tuning=precise_tuning,
            )
            vel = min(127, max(1, round(v * rng.uniform(0.96, 1.04))))
            take.append((start, d, m, vel, lead_touch))
            continue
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
            if phrased and max(pitch, m) >= 74 and abs(distance) >= 4 and not config.get("feature"):
                # A high fourth sounds like a siren if the whole bar slides
                # through it. Re-pick the destination and leave the run intact.
                glide = False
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
                if design.get("country_motion") == 1 and seconds >= .28:
                    # Turn the pedal up *through* the bend. Long ballad
                    # notes conceal most of the pluck. A short pickup still
                    # needs a clear edge and a linked slide has no new pick.
                    room = min(1., (seconds-.28)/.52)*min(1., 2.3*strength)
                    amount = .41+.08*accent if mode == "pedal" else .47+.14*accent
                    if linked:
                        amount *= .55
                    contact += (amount-contact)*room
                    rise = min(.27*seconds, .125+.11*room)
                    if mode == "pedal":
                        rise = max(rise, .83*speed)
                    swell += room*(rise-swell)
                    if mode == "steel":
                        # The thumb is marking time underneath. Ease the pick
                        # into sustained notes while preserving a quick answer.
                        contact *= 1.-.72*room
                        swell *= 1.+.36*room
        touch = guitar.Touch(-1, mode, approach, speed, depth, rng.uniform(4.35, 5.12),
                             soft=soft, expressive=True, swell=swell, contact=contact,
                             round_pickup=round_pickup, precise_tuning=precise_tuning)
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


_PICK_DELAY = .012


def _stationary(touch, velocity, duration):
    """Use the same softer second pick and shallow vibrato in audio and MIDI."""
    return (max(1, round(velocity*.84)),
            guitar.Touch(2, "steel", 0., 0., .022 if duration >= .5 else 0., touch.rate,
                         soft=True, expressive=True, swell=.115, contact=.24))


def partner_notes(notes, bpm):
    """Give the stationary string a channel independent of the pedal bend."""
    step = 15./bpm
    delay = _PICK_DELAY/step
    result = []
    for t, d, _, velocity, *marks in notes:
        if d <= delay or not marks or not isinstance(marks[0], guitar.Touch):
            continue
        touch = marks[0]
        if touch.partner:
            result.append((t+delay, d-delay, touch.partner, *_stationary(touch, velocity, d*step)))
    return result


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
        e9_string = touch.string >= 0 and touch.expressive
        group = "clean" if (e9_string and index.get("clean")) else (
            "twang_soft" if touch.soft and "twang_soft" in index else "twang")
        if (touch.round_pickup and index.get("clean")) or group not in index:
            group = "clean"
        root = min(index[group], key=lambda k: (abs(k-pitch), k))
        file = stroke(group, root, velocity >= 98, counts, index)
        p_root = p_file = None
        if e9_string and touch.partner > 0:
            p_root = min(index[group], key=lambda k: (abs(k - touch.partner), k))
            p_file = stroke(group, p_root, False, counts, index)
        if i < first:
            continue
        wave = sample(file, pitch-root, sr)
        key = file, pitch, touch.precise_tuning
        if key not in levels:
            levels[key] = guitar._calibrate(wave, pitch, sr, precise=touch.precise_tuning)
        trim, level, cents = levels[key]
        wave = wave[trim:]
        release = .32 if e9_string else (.245 if duration > .33 else .139)
        end = min(frames, at+len(wave), at+round((duration+release)*sr))
        slide = False
        if touch.string == -1 and i+1 < len(events):
            next_at, *_, following = events[i+1]
            slide = isinstance(following, guitar.Touch) and following.mode == "gliss"
            end = min(end, round((next_at+(.048 if slide else .016))*sr))
        elif e9_string:
            # Independent polyphonic strings: only choke the SAME string when it re-attacks.
            for j in range(i + 1, len(events)):
                next_at, *_, following = events[j]
                if isinstance(following, guitar.Touch) and following.string == touch.string:
                    end = min(end, round((next_at + 0.025) * sr))
                    break
        n = end-at
        if n < 4:
            continue
        attack = touch.swell or min(.105, duration*.46)
        age = np.arange(n, dtype=np.float32)/sr
        # Gently open the pedal through the recorded string's decay.
        # Keep the slow variation of the original pickup above that ride.
        if e9_string:
            # Natural electric guitar string resonance with gentle Ernie Ball volume pedal bloom
            # (no artificial organ/flute sustain boost!).
            sustain = 1.0 + 0.28 * (1.0 - np.exp(-age * 1.05))
        elif touch.round_pickup:
            wave = _pickup(wave, pitch, sr, n)
            sustain = 1.+1.04*(1.-np.exp(-age*1.2))
        else:
            sustain = 1.+1.36*(1.-np.exp(-age*1.45))
        amp = level*(velocity/112.)**1.19 * _volume(age, attack, touch.contact)*sustain
        fade = min(n//2, max(2, round((.05 if slide else .026)*sr), n-round(duration*sr)))
        amp[-fade:] *= _swell(np.linspace(1, 0, fade, dtype=np.float32), 1.)
        played = guitar._warp(wave, touch, n, sr, cents)
        out[at:end] += played*amp[:, None]
        if e9_string and touch.partner > 0 and p_file is not None:
            p_at = min(frames - 4, at + round(_PICK_DELAY * sr))
            p_wave = sample(p_file, touch.partner - p_root, sr)
            p_key = p_file, touch.partner, touch.precise_tuning
            if p_key not in levels:
                levels[p_key] = guitar._calibrate(p_wave, touch.partner, sr, precise=touch.precise_tuning)
            p_trim, p_level, p_cents = levels[p_key]
            p_wave = p_wave[p_trim:]
            p_end = min(end, p_at + len(p_wave))
            p_n = p_end - p_at
            if p_n >= 4:
                p_age = np.arange(p_n, dtype=np.float32) / sr
                p_sustain = 1.0 + 0.25 * (1.0 - np.exp(-p_age * 1.0))
                p_vel, p_touch = _stationary(touch, velocity, duration)
                p_amp = p_level * (p_vel / 112.) ** 1.19 * _volume(p_age, max(attack, 0.115), 0.24) * p_sustain
                p_fade = min(p_n // 2, max(2, round(0.03 * sr), p_n - round(duration * sr)))
                p_amp[-p_fade:] *= _swell(np.linspace(1, 0, p_fade, dtype=np.float32), 1.)
                out[p_at:p_end] += guitar._warp(p_wave, p_touch, p_n, sr, p_cents) * p_amp[:, None]
    return out
