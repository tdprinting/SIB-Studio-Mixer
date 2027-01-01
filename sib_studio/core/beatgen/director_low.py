"""Articulation for automatic Director bass performances. No score edits."""
from __future__ import annotations

import numpy as np


def player(plan):
    from . import director_rhythm, studio_depth, sub_bass

    d = plan.get("director")
    design = plan.get("design") or {}
    if (not isinstance(d, dict) or d.get("version") != 1 or d.get("mode") == "classic"
            or not isinstance(d.get("staging"), dict) or d["staging"].get("version") != 1
            or design.get("session_mix") != 1 or "bass" in plan.get("edited_parts", ())
            or plan.get("humanize", .2) <= 0 or (plan.get("rhythm") or {}).get("bass") != "auto"
            or not director_rhythm.color(plan)):
        return
    if plan["sounds"]["bass"] == "live:bass":
        return "finger"
    if not studio_depth.sub_profile(plan) or design.get("sub_harmonics") != 1:
        return
    if sub_bass.harmonics(plan):
        return sub_bass.voice(plan)
    # Only the automatic assignment can colour a Classic bass. Keep
    # explicitly requested Classic, Driven and extracted samples intact.
    if (design.get("sub_voice") == "classic" and sub_bass.supported(plan)
            and not sub_bass.request(plan.get("idea"))[0] and sub_bass.defaults(plan)["sub_voice"] == "classic"):
        return "automatic"


def stroke(index):
    """Count the complete phrase history, including inaudible crop history."""
    return (index*3 + index//4) % 5


def _classic(midi, duration, velocity, sr, glide, drive, config, take):
    """Keep the Classic oscillator and timing. Bring out its own harmonics."""
    from scipy import signal
    from . import texture

    source = texture.sub(midi, duration, velocity, sr, glide, drive, config)
    x = source[:, 0]
    root = 440.*2.**((midi-69.)/12.)
    t = np.arange(len(x), dtype=np.float32)/sr
    # Separate the edge of the oscillator from the clean body.
    pole = float(np.exp(-2.*np.pi*max(145., 3.7*root)/sr))
    edge = signal.lfilter(np.array([pole, -pole], np.float32),
                          np.array([1., -pole], np.float32), x)
    pressure = (.22, .82, .34, 1., .56)[take]
    shape = np.exp(-t*(2.2+6.*pressure))
    y = .83*(x*(1.-.12*shape) + edge*(.47+.96*pressure*shape))
    fade = min(len(y), max(2, round(.012*sr)))
    y[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)
    return np.broadcast_to(y[:, None], (len(y), 2))


def render(midi, duration, velocity, sr, glide, drive, config, take):
    """A linked attack, moving overtone balance and damped body on one pitch clock."""
    from .studio_depth import glide_window

    voice = config["bass_touch"]
    punch = voice == "punch"
    if voice == "automatic":
        return _classic(midi, duration, velocity, sr, glide, drive, config, take)
    length = max(8, round((duration+.028)*sr))
    t = np.arange(length, dtype=np.float64)/sr
    weight = min(1., max(0., (velocity-60.)/52.))
    touch = (.44, .94, .24, .68, .09)[take]
    bite = float(np.clip(.35 if drive is None else drive, 0., 1.))
    force = .52*weight + .48*touch
    lengthen = min(1., duration/.74)
    tone = (.91, 1.06, .96, 1.11)[config["tone"]]

    # A harder release of the string starts sharper, then settles. The
    # destination and window of an authored slide are shared with MIDI.
    if punch:
        attack, fall, settle = .008-.004*force, 4.2+4.9*force, 17.+12.*force
    else:
        attack, fall, settle = .019-.008*force, .50+1.48*force, 13.+9.*force
    pitch = fall*np.exp(-settle*t)
    # Let the initial tension relax into tune. Keep all subsequent
    # movement in the timbre, never a second oscillator or detuned sub.
    pitch *= np.minimum(1., np.maximum(0., (.23-t)/.09))
    if glide is not None:
        start, end = glide_window(duration)
        pos = np.clip((t-start)/max(.0001, end-start), 0., 1.)
        pitch += (glide-midi)*(.5-.5*np.cos(np.pi*pos))
    freq = 440.*2.**((midi-69.+pitch)/12.)
    phase = np.cumsum(freq)*(2.*np.pi/sr)

    # Keep the sub fundamental. The contact fades before the body,
    # letting a different group of partials carry the pitch on a phone.
    pluck = np.exp(-t*((7.2 if punch else 4.5)+4.6*(1.-touch)))
    bloom = (1.-np.exp(-t*(7.+9.*force)))*np.exp(-t*(1.65-.91*lengthen))
    colour = tone*(.65+.96*bite)*(.68+.58*force)
    low = np.clip((100.-freq)/54., .08, 1.)
    body = np.sin(phase)
    # The audible top of a plucked string closes toward the body.
    # Sweep the emphasis through integer partials of the same note.
    depth = (.18, .94, .07, .70, .035)[take]
    pluck_rate = (2.63, 4.7, 3.8, 2.3)[config["tone"]]
    sweep = np.exp(-t*(pluck_rate + 3.1*(1.-touch)))
    if punch:
        center = 3.34 + 1.58*(1.-depth) + (1.+8.8*depth)*sweep
        presence = (.12+.32*depth)*low*(.48+.77*sweep)
        sustained = (.27, .151, .053, .031, .031, .022, .020, .011, .008)
        contact = (.11, .21, .12, .10, .09, .085, .064, .055, .035)
    else:
        center = 4.33+.63*touch+(1.06+2.84*depth)*bloom
        presence = (.08+.16*depth)*low*(.22+.85*bloom)
        sustained = (.33, .102, .056, .048, .040, .024, .020, .013, .007)
        contact = (.005, .068, .039, .067, .045, .037, .032, .023, .016)
    rise = (.093, .135, .047, .056, .058, .030, .020, .012, .005) if punch else (
            .18, .084, .034, .054, .067, .032, .020, .015, .007)
    cap = .47*sr
    high = float(freq.max())
    for partial, (steady, edge, swell) in enumerate(zip(sustained, contact, rise), 2):
        amplitude = steady + edge*pluck + swell*bloom*(.53+.80*touch)
        if partial >= 4:
            amplitude *= low
        if partial >= 3:
            amplitude += presence/(1.+((center-partial)*1.18)**2)
        if high*partial > .38*sr:
            amplitude *= np.clip((cap-partial*freq)/(.09*sr), 0., 1.)
        angle = (partial % 4)*(1.37 if punch else .67) + (.5-touch)*.152*partial
        body += np.sin(phase*partial+angle)*(amplitude*colour)

    # Keep the assigned gate, but let sustained notes breathe after the
    # kick. A short pickup damps sooner than the end of a held pedal.
    fade = min(.077+(.057 if punch else .128)*lengthen, .027+.28*duration)
    front = np.minimum(t/max(.0001, min(attack, duration*.20)), 1.)
    back = np.clip((duration+.027-t)/fade, 0., 1.)
    if glide is not None:
        # Keep the destination audible. Ease the damper off during the
        # bend, preserving every sample before the shared glide window.
        late = np.clip((duration+.027-t)/.042, 0., 1.)
        back += (late-back)*pos*pos*(3.-2.*pos)
    env = .25*(1.-np.cos(np.pi*front))*(1.-np.cos(np.pi*back))
    rate = 1.72-.87*lengthen if punch else .56-.34*lengthen
    env *= np.exp(-t*rate*(1.21-.36*touch))
    env *= .72 + (.28 if punch else .07)*pluck + (.09 if punch else .22)*bloom
    # Ease a connected pitch bend back out of the envelope decay.
    if glide is not None:
        env *= 1.+.28*pos*lengthen
    # Keep headroom comparable to the original oscillator before the
    # common stem trim. Never peak-normalize individual accents.
    y = ((.43 if punch else .51)*body*env*(velocity/127.)**1.19).astype(np.float32)
    return np.broadcast_to(y[:, None], (len(y), 2))


def finger(audio, events, sr, first, skip):
    """Keep the actual string recording. Dampen the upper pick separately."""
    from scipy import signal
    for i in range(first, len(events)):
        at, key, velocity, duration, _ = events[i]
        if i in skip or velocity <= 0:
            continue
        start = max(0, int(at*sr))
        n = min(len(audio)-start, int(duration*sr))
        if i+1 < len(events):
            n = min(n, int(events[i+1][0]*sr)-start)
        if n < 8:
            continue
        x = audio[start:start+n]
        pressure = .6*min(1., max(0., (velocity-57.)/59.))+.1*stroke(i)
        pitch = 440.*2.**((key-69)/12.)
        pole = float(np.exp(-2.*np.pi*(1.14*pitch+29.)/sr))
        body = signal.lfilter(np.array([1.-pole], np.float32), np.array([1., -pole], np.float32), x, axis=0)
        t = np.arange(n, dtype=np.float32)/sr
        mix = (.98-.51*pressure)*(1.-np.exp(-t*(67.-38.*pressure)))
        tail = np.minimum(1., np.maximum(0., ((n-1)/sr-t)/.054))
        mix *= tail
        # Pluck and the settled string do not decay together.
        x += (1.76*body-x)*mix[:, None]
        touch = np.exp(-t*(7.-3.*pressure))
        level = (1.24-.29*touch)*(.53+.59*pressure+.50*(1.-pressure)*touch)
        x *= (1.+(level-1.)*tail*np.minimum(1., t/.006))[:, None]
