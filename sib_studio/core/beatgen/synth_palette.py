"""Velocity-sensitive instruments for atmospheric arrangements."""
from __future__ import annotations

import numpy as np


# Stable IDs live in the plan. MIDI files use the nearest General MIDI patch.
PATCHES = {"tapekeys": ("SIB Tape Keys", 4), "drift": ("SIB Drift Pad", 94),
           "prism": ("SIB Prism Pluck", 10), "silk": ("SIB Silk Lead", 80),
           "velvet": ("SIB Velvet Brass", 62), "halo": ("SIB Halo Pad", 91),
           "alloy": ("SIB Alloy Bell", 14), "vapor": ("SIB Vapor Lead", 83)}
WORDS = {"tape keys": "tapekeys", "tape piano": "tapekeys", "muted keys": "tapekeys",
         "drift pad": "drift", "analog pad": "drift", "analogue pad": "drift",
         "hazy pad": "drift", "ambient pad": "drift", "synth pad": "drift",
         "prism pluck": "prism", "glass pluck": "prism", "bell pluck": "prism",
         "silk lead": "silk", "silk synth": "silk", "analog lead": "silk",
         "analogue lead": "silk", "soft synth lead": "silk", "analog synth lead": "silk",
         "analogue synth lead": "silk", "velvet brass": "velvet", "synth brass": "velvet",
         "analog brass": "velvet", "analogue brass": "velvet", "brass pad": "velvet",
         "detuned brass": "velvet", "halo pad": "halo", "choir pad": "halo",
         "vowel pad": "halo", "airy pad": "halo", "ethereal pad": "halo",
         "alloy bell": "alloy", "bronze bell": "alloy", "muted metal bell": "alloy",
         "vapor lead": "vapor", "vapour lead": "vapor", "smoky lead": "vapor",
         "smoky synth lead": "vapor"}


def silk_line(plan, score, swing, strength):
    """Connect close notes with a short glide. Let the next phrase start clean."""
    from . import drums, guitar
    step = 15./plan["bpm"]
    out = []
    last_slide = -16.
    for t, d, m, v, *_ in score:
        start = drums.apply_swing(t, swing)
        length = d*step
        offset = speed = 0.
        if out and length >= .135:
            at, gate, previous = out[-1][:3]
            gap = (start-drums.apply_swing(at, swing)-gate)*step
            if (at//16 == t//16 and t-last_slide >= 5 and -.085 <= gap <= .074
                    and 1 <= abs(previous-m) <= 5 and gate*step >= .085):
                offset = previous-m
                speed = min(.44*length, (.038+.009*abs(offset))*(.68+.65*strength))
                last_slide = t
        # Vibrato starts well after the glide and only on held notes.
        depth = (.055+.028*v/127.)*strength if length > .31 else 0.
        rate = 4.45+.13*((m+int(t)) % 6)
        touch = guitar.Touch(-1, "portamento", offset, speed, depth, rate, expressive=True)
        out.append((t, d, m, v, touch))
    return out, swing, True


def _rise(t, length):
    # Raised cosine with zero slope at both ends.
    return .5 - .5*np.cos(np.pi*np.clip(t/length, 0., 1.))


def _alloy(t, phase, frequency, bright, offset, ceiling):
    """A damped metal tongue. The strike position excites two sides of the rim."""
    f = frequency
    center = np.sin(phase)*min(1., (f/118.)**.55)
    side = np.zeros_like(t)
    spot = .14*np.cos(offset)
    rim = .24+.24*bright
    # The mallet still speaks when the higher modes are out of band.
    tip = 1780.+min(.82*f, 1180.)+115.*spot
    # A split resonance beats at a few Hz even on high notes. The fourth
    # harmonic sings on after the two rim modes and the hard tip have died.
    # Frequency, amplitude, extra damping, pan. All modes share one impulse.
    modes = ((2.71*f,     rim*(.53+spot), 5.4,  .78),
             (2.71*f+5.6, rim*(.47-spot), 5.8, -.78),
             (3.997*f,    .17+.19*bright, 1.9, -.38),
             (5.43*f,     .08+.19*bright, 12.,  .45),
             (8.86*f,     .04+.21*bright, 22., -.32),
             (12.64*f,    .14*bright,     33.,  .24),
             (tip,        .06+.19*bright, 62.,  .22+spot))
    for hz, level, decay, pan in modes:
        if hz > ceiling:
            continue
        level *= np.exp(-(hz/5700.)**2)
        mode = level*np.sin((2*np.pi*hz)*t)*np.exp(-decay*t)
        center += mode
        side += mode*pan*min(1., hz/210.)
    return center, side, .39*np.exp(-(2.45+.00065*f)*t)


def _breath(t, seed):
    """Smooth seeded pressure with a quadratic B-spline, even at 8 kHz."""
    clock = t*640.
    i = clock.astype(np.intp)
    u = clock-i
    pressure = np.random.default_rng(seed).uniform(-1., 1., i[-1]+3)
    middle = pressure[i+1]
    return middle+.5*((1.-u)**2*(pressure[i]-middle)+u**2*(pressure[i+2]-middle))


def _vapor(t, phase, frequency, bright, offset, ceiling, seed):
    """A tongued reed opening from a short breath into a hollow, moving tone."""
    puff = np.exp(-t*26.)
    pulse = np.sin((2*np.pi*.83)*t+offset+.21*np.sin((2*np.pi*3.1)*t))
    opening = _rise(t, .32)*(.73+.27*pulse)
    edge = (.23+.77*bright)*puff
    center = np.sin(phase)*min(1., (frequency/132.)**.6)
    side = np.zeros_like(t)
    # The even harmonic speaks first. As the column fills, the third and
    # fifth take over. Only these upper bands move across the stereo field.
    odd = (.55+.45*bright)*(.26+.74*opening)
    for k, strength, angle, pan in (
            (2, .06+.36*edge+.06*(1.-opening), .56, -.29),
            (3, .115+.54*odd, .34+.36*pulse, .45*pulse),
            (5, .265*odd+.15*edge, -.94, -.54),
            (7, .11*odd+.12*edge, .76, .42),
            (9, .065*odd+.095*edge, -.62, -.33)):
        hz = k*frequency
        if hz > ceiling:
            break
        tone = strength*np.exp(-(hz/4900.)**2)*np.sin(k*phase+angle)
        center += tone
        side += tone*pan*min(1., hz/210.)

    # Keep breath in the midrange and off the pitch control.
    air = _breath(t, seed)*(.065+.06*bright+.45*edge)
    carrier = (2*np.pi*min(2140., 1270.+frequency))*t
    center += air*np.sin(carrier)
    side += .55*air*np.cos(carrier)
    return center, side, .43*(.72+.28*np.exp(-3.9*t))*(.97+.03*pulse)


def _halo(t, phase, frequency, drift, bright, ceiling):
    """Move between two vowel shapes over a centered, sustained fundamental."""
    # Formants have fixed frequencies: the strongest harmonic above the
    # fundamental can change as a chord moves through its inversions.
    # Blend two spectra instead of sweeping a resonant filter across a note.
    bloom = _rise(t, .58)
    color = (.23+.57*bloom+.2*drift)*(.72+.24*bright)
    lip = np.sin(phase)
    air = np.zeros_like(t)
    for i in range(2, min(18, int(ceiling/frequency))+1):
        hz = frequency*i
        oo = .47*np.exp(-((hz-440)/225)**2) + .17*np.exp(-((hz-930)/250)**2)
        ah = .41*np.exp(-((hz-720)/245)**2) + .31*np.exp(-((hz-1170)/258)**2)
        breath = .082*np.exp(-((hz-2580)/375)**2)*bright
        if max(oo, ah, breath) < .006:
            continue
        # Nearby odd and even harmonics start out of phase. Diffuse the
        # third formant into the sides, keeping both vowels audible in mono.
        weight = (oo+(ah-oo)*color+breath)*min(1., (2.6/i)**.6)
        tone = np.sin(phase*i+.48*i*i+drift*(.13 if i % 2 else -.17))
        lip += weight*tone
        air += (-.39 if i % 2 else .39)*weight*tone
    high = np.sin(phase*1.0041+.62+drift*.26)
    low = np.sin(phase*.9968-.68+drift*.36)
    center = .78*lip+.113*(high+low)
    side = .135*(high-low)+air*(.39+.27*bloom)
    return center, side, (.395+.032*drift)*(.92+.08*bloom)


def _brass(t, phase, frequency, drift, bright, ceiling):
    """A pair of gently detuned saw waves opening into a rounded brass attack."""
    # Charge the higher modes later than the low ones, as a player would
    # open the note. Soften them again as the chord settles under a verse.
    puff = _rise(t, .095)*np.exp(-t*4.1)
    edge = (.25+.28*bright)+(.69+.34*bright)*puff
    a = phase*.9965+.45+.24*drift
    b = phase*1.0032-.37-.18*drift
    left, right = np.sin(a), np.sin(b)
    center = .80*np.sin(phase)+.117*(left+right)
    side = .145*(left-right)
    for i in range(2, min(12, int(ceiling/frequency))+1):
        # Rounded saw, with the very highest partials present on a strong
        # stab only. Offset the reed a little independently on each side.
        harmonic = (.89/i)*np.exp(-((i*frequency)/4250.)**2)
        shape = edge if i <= 4 else edge**2*(.43+.56*bright)
        strength = harmonic*shape
        center += np.sin(i*phase-.11*i)*strength
        if i <= 4:
            side += .24*(np.sin(i*a)-np.sin(i*b))*strength
    # Low stabs can line up all twelve partials at the top of the swell.
    return center, side, .35*(.86+.14*np.exp(-t*2.2))


def _voice(name, t, phase, frequency, velocity, phase_offset, sr, seed=0):
    """The fundamental stays centered. Only upper partials and doubles move."""
    bright = velocity**1.5
    nyquist = sr*.455
    if name in ("alloy", "vapor"):
        if frequency > nyquist:
            return 0., 0., 0.
        if name == "alloy":
            return _alloy(t, phase, frequency, bright, phase_offset, nyquist)
        return _vapor(t, phase, frequency, bright, phase_offset, nyquist, seed)

    def partial(ratio, angle=0.):
        if ratio*frequency > nyquist:
            return 0.
        return np.sin(phase*ratio+angle)

    fundamental = partial(1.)
    # Two detuned resonances exchange energy between the sides; retain a
    # little of each in the center so the texture survives mono playback.
    drift = np.sin(2*np.pi*.39*t+phase_offset)
    if name in ("halo", "velvet"):
        if frequency*1.005 > nyquist:
            return 0., 0., 0.
        render = _halo if name == "halo" else _brass
        return render(t, phase, frequency, drift, bright, nyquist)
    if name == "tapekeys":
        # Muted electric piano. The contact and the tine die away before
        # the body; the tremolo accelerates neither the meter nor the pitch.
        body = fundamental*(.83+.17*np.exp(-t*4.5))
        body += partial(2.001, .13)*(.17+.17*bright)*np.exp(-t*2.8)
        body += partial(3.008, -.25)*(.08+.22*bright)*np.exp(-t*6.5)
        body += partial(4.012, .18)*.095*bright*np.exp(-t*9.1)
        body += partial(6.72, .21)*.27*bright*np.exp(-t*31)
        pulse = np.sin(t*(2*np.pi*3.6)+phase_offset)
        wobble = partial(1.0016, .55+.18*drift)
        center = (body+.155*wobble)*(.96+.04*pulse)
        side = .115*body*pulse + .15*partial(2.004, .76)*np.exp(-1.6*t)
        env = (.24+.76*np.exp(-1.34*t))*.465
    elif name == "prism":
        # The short strike has slightly stretched upper modes. A soft pair
        # of octaves rings after it without another fundamental in the bass.
        center = .85*fundamental + (.38+.27*bright)*partial(2.002)*np.exp(-t*4.2)
        center += .29*partial(3.008, .43)*np.exp(-t*6.1)
        center += .23*bright*partial(5.074, -.31)*np.exp(-t*9.7)
        center += .16*bright*partial(7.19, .79)*np.exp(-t*28)
        a = partial(1.996, -.54-.11*drift)
        b = partial(2.006, .51+.12*drift)
        bloom = _rise(t, .083)
        center += .145*bloom*(a+b)
        side = .235*bloom*(a-b)+.092*partial(3.015, .61)*np.exp(-t*5.4)
        env = (.12+.88*np.exp(-3.8*t))*.48
    elif name == "silk":
        # A rounded pulse. Open the upper partials briefly at the start
        # of a note, then let the second harmonic move under the sustain.
        edge = (.23+.77*bright)*(.29+.71*np.exp(-6.2*t))
        center = .91*fundamental
        center += (.11+.085*drift+.16*edge)*partial(2., .37)
        center += (.165+.19*edge)*partial(3., .24)
        center += (.115*partial(4., -.62)+.13*partial(5., .32)+.065*partial(7.))*edge
        side_a = partial(.9972, .48+.18*drift)
        side_b = partial(1.0021, -.36-.21*drift)
        center += .075*(side_a+side_b)
        side = .177*(side_a-side_b)+.084*partial(2.006, .4)
        env = (.72+.28*np.exp(-3.6*t))*.455
    else:
        # Move the overtone balance slowly across a held chord. Short
        # pickups still have a clear front even when the swell is clipped.
        color = (.55+.45*drift)*(.65+.35*bright)
        a = partial(.9974, .38+.32*drift)
        b = partial(1.0032, -.38-.23*drift)
        center = .83*fundamental+.12*(a+b)
        center += (.19+.16*color)*partial(2., .26)
        center += .14*partial(3., .51)*(.6+color)
        center += (.096*partial(4.002, .32)+.074*partial(5.)+.047*partial(7., .36))*color
        side = .21*(a-b)+.14*partial(2.006, .4+drift)+.075*partial(3.009, -.5)*color
        env = (.84+.16*np.exp(-2.2*t))*.47
    return center, side, env


def note(name, midi, seconds, velocity, sr, take=0, touch=None):
    """Render one stereo note, including its release."""
    attack, tail = {"tapekeys": (.008, .27), "prism": (.0045, .43),
                    "halo": (.145, .62), "velvet": (.049, .275),
                    "alloy": (.0048-.0026*velocity, .36), "vapor": (.015-.009*velocity, .18),
                    "drift": (.21, .58), "silk": (.026, .16)}[name]
    attack = min(attack, max(.002, seconds*.59))
    # Keep each note's relative phase and strike repeatable on a partial
    # render. Adjacent keys in a chord should not all wobble in unison.
    seed = (int(midi)*17 + int(take)*29) % 61
    phase_offset = seed * (2*np.pi/61)
    frequency = 440.*2**((midi-69)/12.)
    n = max(16, round(sr*(seconds+tail))+2)
    t = np.arange(n, dtype=np.float64)/sr
    if name in ("alloy", "vapor"):
        phase = 2*np.pi*frequency*t
    else:
        wow = np.sin((2*np.pi*.61)*t+phase_offset)
        # Integrate the pitch variation analytically. Phase starts at zero
        # and wow stays below two cents, independent of the sample rate.
        phase = 2*np.pi*frequency*(t+.00022*(wow-np.sin(phase_offset)))
    if name in ("silk", "vapor") and touch is not None:
        from . import guitar
        if isinstance(touch, guitar.Touch) and (touch.speed or touch.depth):
            # Integrate the same pitch curve printed in MIDI. Use the
            # highest frequency reached to keep upper harmonics in band.
            ratio = 2.**(guitar.pitch(touch, t)/12.)
            phase += (2*np.pi*frequency/sr)*np.cumsum(ratio-1.)
            frequency *= max(1., float(ratio.max()))
            if touch.speed:
                attack = .007
    center, side, body = _voice(name, t, phase, frequency, velocity, phase_offset, sr, seed)
    env = body*_rise(t, attack)*(1.-_rise(t-seconds, tail))**1.55 * velocity**1.3
    out = np.empty((n, 2), np.float32)
    out[:, 0] = (center+side)*env
    out[:, 1] = (center-side)*env
    return out
