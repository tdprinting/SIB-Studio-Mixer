"""Drum contacts, low octave harmonics and short stereo returns.

All values are internal to an automatic Director performance. The drum
samples still go through their usual velocity layers, choke and mic trim.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from .. import dsp
from . import director_rhythm, session
from .texture import _filter


def _tone(plan):
    if (plan.get("_audition") or {}).get("generated_form"):
        plan = dict(plan, custom_sections=None)
    return director_rhythm.color(plan)


def stage(plan, part):
    """Use only on new Director band prints with the automatic studio mix."""
    director = plan.get("director")
    if (not isinstance(director, dict) or not (director.get("band") or director.get("staging"))
            or director.get("mode") == "classic"
            or (plan.get("design") or {}).get("session_mix") != 1
            or part in plan.get("edited_parts", ()) or plan.get("humanize", .2) <= 0):
        return
    tone = _tone(plan)
    if tone and tone[1]:
        return "soft" if plan.get("style") in ("melodic_trap", "pluggnb") else "punch"


def kit(plan):
    tone = _tone(plan)
    shape = stage(plan, "drums")
    if (tone and plan["director"].get("pocket") == 2
            and "drums" not in plan.get("edited_parts", ())
            and plan.get("humanize", .2) > 0):
        from . import director_print
        return (*tone, shape, director_print.settings(plan))
    return tone + (shape,) if tone and shape else tone


def _shell(t, seed, soft, raw):
    # Let the beater carry the very first contact. An upper drum mode
    # falls into 65–85 Hz while the 808 returns underneath it.
    hz = (58 if soft else 65) + (seed % 4)*2.1
    phase = 2*np.pi*(hz*t + .65*(1.-np.exp(-t*122)) + 1.03*(1.-np.exp(-t*37)))
    core = np.sin(phase) + .63*np.sin(2*phase+.57)*np.exp(-t*21)
    core += .24*np.sin(3*phase+.28)*np.exp(-t*39)
    core *= np.minimum(1., t*366)*np.exp(-t*(15. if soft else 17.))
    body = np.tanh(2.12*core)
    if np.dot(body, raw) < 0.:
        body *= -1.
    return body


def _hands(t, sr, rng, seed, rr, rim):
    # Separate skin contacts around the original rim. Roll the recorded
    # palm independently of the kit so pad previews never consume a take.
    gap = .0048 + .00073*((seed + rr) % 5)
    grain = rng.standard_normal(len(t)).astype(np.float32)
    grain = _filter(_filter(grain, sr, 980, 'highpass'), sr, 7400, 'lowpass')
    body = _filter(_filter(grain, sr, 1470, 'highpass'), sr, 2980, 'lowpass')
    grain += 2.45*body
    cloud = np.zeros_like(t)
    for i, amp in enumerate((.82, .67, .76)):
        dt = t-(.0006+i*gap)
        rise = np.clip(dt*2800., 0., 1.)
        cloud += amp*rise*np.exp(-np.maximum(0., dt)*(172 if i < 2 else 27))
    sound = grain*cloud
    if session.installed():
        files = session._zones().get("clap", {}).get(0, {}).get(0, ())
        if files:
            offset = min(len(t), round((gap+.001)*sr))
            take = files[(rr+seed) % len(files)]
            hand = session._wave(take, (rr-2)*.55 - 1.1, sr)[:len(t)-offset, 0]
            if len(hand):
                hand = _filter(hand, sr, 640., 'highpass')
                sound[offset:offset+len(hand)] += hand*1.9
    # The short hollow contact sits between the shell and the wire.
    # A second mode falls away before it can become a pitched note.
    hz = (520 if rim else 314) + 14*(seed%5)
    phase = 2*np.pi*(hz*t+.79*(1.-np.exp(-t*135)))
    ring = np.sin(phase) + .79*np.sin(1.63*phase)*np.exp(-t*31)
    sound += (1.86 if rim else 1.64)*ring*np.minimum(1., t*810)*np.exp(-t*63)
    return sound


def contact(x, voice, sr, rr, cache, color):
    seed, _, hands, top, shape = color
    if (x.ndim != 1 or sr < 8000 or len(x) < 8 or
            not (voice == "kick" or (hands and voice in ("rim", "clap", "snap", "snare"))
                 or (top and voice == "hat"))):
        return x
    key = ("contact", id(x), voice, rr, color)
    if key in cache:
        return cache[key]
    n = min(len(x), round(sr*(.11 if voice == "hat" else .23)))
    check = min(n, round(sr*.04))
    dry = np.asarray(x[:n], dtype=np.float32)
    power = float(np.dot(dry[:check], dry[:check]))
    if power < 1.e-7:
        return x
    t = np.arange(n, dtype=np.float32)/sr
    soft = shape == "soft"
    if voice == "kick":
        layer = _shell(t, seed, soft, dry)
        weight, direct = 1.19, .25
    else:
        salt = {"rim": 7, "snare": 31, "snap": 97, "clap": 167, "hat": 719}[voice]
        rng = np.random.default_rng((seed+rr*6977+salt*103) % 2**32)
        if voice == "hat":
            from .director_kit import _air
            layer = _air(t, sr, seed, rr, rng)
            weight, direct = 1.28, .50
        else:
            layer = _hands(t, sr, rng, seed, rr, voice == "rim")
            weight, direct = {"rim": (1.95, .57), "clap": (1.35, .66),
                              "snap": (.91, .83), "snare": (.90, .82)}[voice]
            if soft and voice == "rim":
                layer = _filter(layer, sr, 1900., 'lowpass')
                weight, direct = 1.17, .38
    ratio = (power/max(1.e-8, float(np.dot(layer[:check], layer[:check]))))**.5
    layer *= min(1.46, ratio*weight)
    fade = min(n, round(sr*.008))
    layer[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)
    mixed = np.asarray(x, dtype=np.float32)*direct
    if voice == "kick":
        # Keep the sampled beater's lower knock, without the needle-like
        # first millisecond fighting a sharp hat on the same beat.
        mixed = _filter(mixed, sr, 1150. if soft else 1350., "lowpass")
        length = min(len(mixed), round(.0035*sr))
        mixed[:length] *= np.linspace(0., 1., length, dtype=np.float32)
    mixed[:n] += layer
    cache[key] = mixed
    return mixed


def _send(room_send, audio, gain):
    for i in range(0, len(audio), 65536):
        room_send[i:i+65536] += audio[i:i+65536]*gain


def direct(tone, voice, g, a, send, room_send, *, hand_room=1.):
    """Place the contact after mic calibration. Reuse the kit's one send."""
    _, _, hands, top, shape = tone[:5]
    soft = shape == "soft"
    if voice == "kick":
        return g*1.28
    if hands and voice in ("rim", "clap", "snare", "snap"):
        if voice == "rim" and send.room == "auto":
            _send(room_send, a, (.49 if soft else .57)*hand_room)
        gains = {"rim": .77 if soft else 2.43, "clap": 1.83 if soft else 1.75,
                 "snare": 1.07, "snap": 1.05}
        return g*gains[voice]
    if top and voice in ("hat", "openhat"):
        if send.room == "auto":
            _send(room_send, a, g*.46)
        return g*(1.19 if voice == "hat" else 1.31)
    return g


@lru_cache(maxsize=4)
def room(sr, shape):
    """Early wall reflections ahead of a diffuse release. Leave the kick dry."""
    soft = shape == "soft"
    ir = dsp.make_reverb_ir(sr, decay_s=1.28 if soft else .78, predelay_ms=22.,
                            damping=.32, size=.39, width=1.23, seed=78)
    for left, right, gain in ((.009, .013, .65), (.017, .023, -.46),
                              (.031, .027, .39), (.043, .052, .26), (.072, .067, -.23)):
        ir[round(sr*left), 0] += gain
        ir[round(sr*right), 1] += gain*.96
    # dsp.reverb has a -12 dB wet calibration in addition to the drum
    # bus return. Compensate here, before the single shared compressor.
    ir *= 3.65 if soft else 6.9
    ir.setflags(write=False)
    return ir
