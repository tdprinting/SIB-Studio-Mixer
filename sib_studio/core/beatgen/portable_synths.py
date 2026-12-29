"""Offline instruments for the existing dexed:0..31 and surge:* sound IDs.

The names and order are catalog compatibility, independent of any cartridge.
FM voices are original, synthesized at playback. Surge voices are isolated
performances of SIB's oscillator recipes (see tools/build_portable_synths.py).
"""
from __future__ import annotations

from fractions import Fraction
from functools import lru_cache
from io import BytesIO
import json
from numbers import Real
from pathlib import Path
from typing import NamedTuple
from zipfile import BadZipFile, ZipFile

import numpy as np
from scipy import signal
import soundfile as sf


class _Patch(NamedTuple):
    name: str
    # Attack, decay time constant, sustain level, release (times in seconds).
    envelope: tuple
    # Modulator ratio, initial index, settled index, time constant.
    body: tuple
    # Two more operator pairs: carrier, modulator, index, gain, decay, pan.
    # Zero decay holds the operator. Negative indices invert the modulator.
    upper: tuple
    color: str = ""


FM_PATCHES = (
    _Patch("Brass 1", (.036, .30, .78, .17), (1, 1.45, .78, .19),
           ((2, 1, .95, .28, 0, -.32), (4, 2, .84, .17, .33, .45)), "lip"),
    _Patch("Brass 2", (.078, .45, .84, .27), (1, .28, .92, .17),
           ((3, 2, -.72, .32, 0, .38), (2.006, 1, .42, .20, 0, -.52)), "ensemble"),
    _Patch("Brass 3", (.014, .16, .59, .12), (2, -.96, -.22, .12),
           ((2, 3, 1.31, .44, .35, .26), (5, 1, 1.68, .28, .14, -.46)), "lip"),
    _Patch("Strings 1", (.108, .88, .86, .41), (1, .91, .62, .32),
           ((2.004, 2.004, .81, .27, 0, .48), (3.991, 1, 1.24, .16, 0, -.49)), "ensemble"),
    _Patch("Strings 2", (.215, .85, .92, .62), (2, -.18, -.47, .45),
           ((1.996, 3, .34, .26, 0, -.46), (3.008, 2, .57, .13, 0, .48)), "ensemble"),
    _Patch("Strings 3", (.042, .28, .73, .24), (3, 1.04, .67, .26),
           ((2.005, 3, .96, .29, 0, -.46), (5.01, 2, 1.72, .26, .53, .53)), "bow"),
    _Patch("Orchestra", (.028, .37, .67, .45), (1, 1.34, .63, .28),
           ((1.998, 1.998, 1.17, .36, 0, .42), (3.006, 2, 1.32, .32, .6, -.53)), "ensemble"),
    _Patch("Piano 1", (.003, .65, .045, .30), (1, .84, .22, .31),
           ((2.001, 1, .52, .28, .62, -.34), (3.008, 2, .93, .21, .31, .49)), "hammer"),
    _Patch("Piano 2", (.002, .48, .035, .23), (1, 1.22, .33, .18),
           ((3.004, 1, 1.24, .33, .41, .34), (5.012, 3, .87, .21, .16, -.48)), "hammer"),
    _Patch("Piano 3", (.005, .83, .025, .34), (2, -.41, -.12, .22),
           ((1.994, 1.994, .68, .34, .72, -.48), (3.016, 1, .71, .17, .37, .51)), "ensemble"),
    _Patch("E.Piano 1", (.004, .88, .13, .28), (2, -.98, -.09, .23),
           ((2.001, 3, .37, .18, .46, -.36), (6.74, 2, 1.34, .38, .089, .42)), "tremolo"),
    _Patch("Guitar 1", (.003, .46, .012, .16), (1, .72, .14, .21),
           ((2.002, 1, .43, .33, .32, -.22), (4.003, 3, 1.15, .14, .064, .54)), "pick"),
    _Patch("Guitar 2", (.002, .71, .018, .22), (3, .86, .15, .28),
           ((2.006, 3, .71, .36, .38, .34), (5.014, 2, 1.63, .28, .19, -.53)), "pick"),
    _Patch("Syn-Lead 1", (.009, .26, .79, .14), (2, -1.36, -.72, .19),
           ((3, 2, -1.16, .25, 0, -.46), (2.006, 1, .87, .23, 0, .51)), "pulse"),
    _Patch("Bass 1", (.003, .37, .53, .074), (1, 1.21, .22, .081),
           ((2, 1, .62, .23, .17, 0), (3, 2, .83, .15, .084, .18))),
    _Patch("Bass 2", (.0018, .23, .39, .086), (2, -1.46, -.36, .099),
           ((2, 3, 1.34, .32, .13, 0), (5, 3, 1.78, .22, .043, -.27)), "pick"),
    _Patch("E.Organ 1", (.005, .12, .84, .073), (2, -.74, -.52, .085),
           ((2, 2, .42, .41, 0, -.36), (3, 3, .21, .26, .176, .39)), "rotor"),
    _Patch("Pipes 1", (.047, .27, .92, .41), (2, -.16, -.27, .18),
           ((2, 2, .28, .24, 0, -.43), (3.002, 3.002, .18, .34, 0, .39)), "wind"),
    _Patch("Harpsichord", (.0017, .32, .028, .096), (1, 1.41, .78, .21),
           ((3.002, 2, 1.37, .42, .41, -.36), (6.008, 1, 1.56, .27, .175, .48)), "pick"),
    _Patch("Clav", (.0016, .16, .04, .073), (2, -1.31, -.54, .12),
           ((2, 3, 1.59, .42, .071, .38), (5, 2, 1.16, .31, .073, -.41)), "pick"),
    _Patch("Vibes", (.003, 1.15, .04, .55), (3, .46, .04, .135),
           ((3.998, 3, .27, .21, .46, -.48), (9.92, 2, .91, .12, .062, .43)), "tremolo"),
    _Patch("Marimba", (.002, .171, .002, .13), (3, .73, .036, .053),
           ((4.01, 3, .72, .37, .083, -.37), (9.96, 4, .86, .19, .028, .39)), "hammer"),
    _Patch("Koto", (.002, .47, .008, .21), (1, 1.17, .21, .13),
           ((2.015, 3, .92, .36, .21, -.48), (4.037, 2, 1.72, .38, .19, .39)), "koto"),
    _Patch("Flute 1", (.031, .38, .83, .19), (1, .46, .19, .18),
           ((3, 2, .52, .11, 0, .41), (4.01, 2, .45, .19, .061, -.53)), "wind"),
    _Patch("Orch Chime", (.004, 1.06, .028, .88), (3.52, .83, .06, .52),
           ((2.42, 1.41, .63, .32, .71, -.49), (5.93, 2.36, 1.04, .31, .27, .53))),
    _Patch("Tubular Bells", (.003, 1.48, .02, .94), (2.76, .97, .17, .57),
           ((2.707, 1.7, .75, .41, .98, .42), (4.07, 3, 1.29, .29, .34, -.51))),
    _Patch("Steel Drum", (.0028, .35, .008, .18), (1, 1.22, .12, .078),
           ((2.012, 2.012, .76, .48, .28, -.39), (3.032, 1.54, 1.45, .24, .092, .44))),
    _Patch("Timpani", (.003, .31, .002, .31), (1.49, .88, .12, .082),
           ((1.504, 1, .32, .36, .20, -.28), (2.08, 1.41, 1.32, .24, .083, .37)), "drum"),
    _Patch("Whistle", (.017, .19, .91, .11), (2, -.21, -.08, .081),
           ((2, 2, .13, .071, 0, .52), (3, 2, .21, .054, .087, -.48)), "whistle"),
    _Patch("Voice 1", (.093, .46, .83, .34), (1, .35, .49, .37),
           ((2, 1, .31, .14, 0, -.31), (3.004, 2, .34, .14, 0, .47)), "voice"),
    _Patch("Train", (.067, .55, .81, .43), (2, -.54, -.23, .19),
           ((1.194, 1, .37, .43, 0, .44), (1.493, 1, .24, .34, 0, -.51)), "steam"),
    _Patch("Take Off", (.144, .85, .92, .52), (3.29, .34, 1.63, .51),
           ((1.037, 1.73, .94, .39, 0, -.53), (3.87, 1.28, 1.97, .36, 0, .56)), "jet"),
)

_FM = {f"dexed:{i}": patch for i, patch in enumerate(FM_PATCHES)}
_RELEASE = {"pad": 1.2, "lead": .25, "pluck": .30, "whine": .20, "bass": .12}
BANK = Path(__file__).resolve().parents[2]/"data"/"Studio-Synths-v1.zip"


@lru_cache(maxsize=1)
def _index():
    try:
        with ZipFile(BANK) as bank:
            return json.loads(bank.read("index.json")), json.loads(bank.read("loops.json"))
    except (OSError, BadZipFile, KeyError, ValueError):
        return {}, {}


def can_play(sound_id):
    """Check a canonical catalog ID. Reading the index never fetches audio."""
    if not isinstance(sound_id, str):
        return False
    if sound_id in _FM:
        return True
    if not sound_id.startswith("surge:"):
        return False
    return sound_id[6:] in _RELEASE and bool(_index()[0].get(sound_id[6:]))


def _rise(t, length):
    return .5-.5*np.cos(np.pi*np.clip(t/length, 0., 1.))


def _bend(t, gate, delta):
    span = min(.117, gate*.42)
    return delta*_rise(t-gate+span+.014, max(.001, span))


def _pair(phase, limit, carrier, modulator, index):
    # A sine modulator spreads the carrier into a ladder of sidebands.
    # Reduce the index as fewer orders fit, down to a clean carrier.
    orders = int((limit-carrier)/modulator)
    if orders < 1:
        return np.sin(phase*carrier)
    if orders <= 5:
        cap = (.08, .30, .68, 1.13, 1.67)[orders-1]
        index = np.clip(index, -cap, cap)
    return np.sin(phase*carrier+index*np.sin(phase*modulator))


def _fm(patch, t, f, velocity, gate, sr, glide):
    a, decay, sustain, release = patch.envelope
    color = patch.color
    phase = (2*np.pi*f)*t
    high = f
    if glide:
        phase += (2*np.pi*f/sr)*np.cumsum(2**(_bend(t, gate, glide)/12.)-1.)
        high *= max(1., 2**(glide/12.))
    if color == "jet":
        # Integrated engine spin-up: a smooth, rising roar across a held key.
        top = min(2.5, .45*sr/f)
        phase = (2*np.pi*f)*(top*t-(top-.46)*.75*(1.-np.exp(-t/.75)))
        high = top*f
    elif color in ("drum", "koto"):
        depth = min(.0024 if color == "drum" else .00062, (.455*sr/high-1.)/38.)
        phase += (2*np.pi*f*depth)*(1.-np.exp(-38.*t))
        high *= 1.+38.*depth
    limit = .455*sr/high
    mod, start, end, tau = patch.body
    strike = np.exp(-t/tau)
    pressure = .32+.68*velocity**1.4
    index = (end+(start-end)*strike)*pressure
    if color == "lip":
        index *= .48+.74*_rise(t, .065)
    if color in ("wind", "whistle", "voice"):
        phase += .14*_rise(t-.11, .22)*np.sin(2*np.pi*5.1*t)
    # A parallel clean operator anchors even the inharmonic bells.
    mid = .42*np.sin(phase)+.58*_pair(phase, limit, 1., mod, index)
    side = np.zeros_like(mid)
    for carrier, ratio, depth, level, fall, pan in patch.upper:
        if carrier > limit:
            continue
        amount = depth*pressure*(.29+.71*strike)
        wave = _pair(phase, limit, carrier, ratio, amount)
        wave *= level*(.44+.56*velocity)*np.exp(-(carrier*f/6900.)**2)
        if fall:
            wave *= np.exp(-t/fall)
        mid += wave
        side += wave*pan*min(1., carrier*f/190.)

    if color in ("ensemble", "voice", "bow"):
        drift = np.sin(2*np.pi*.47*t)
        left = np.sin(phase*.9971-.46+.23*drift)
        right = np.sin(phase*1.0033+.43-.19*drift)
        mid = .83*mid+.091*(left+right)
        side += .17*(left-right)*min(1., f/170.)
    if color == "voice":
        # Formants stay in place as the singer moves through the scale.
        for k in range(2, min(int(limit), 14)+1):
            weight = .26*np.exp(-((k*f-705.)/218.)**2)+.19*np.exp(-((k*f-1180.)/230.)**2)
            if weight > .01:
                mid += weight*np.sin(phase*k+.57*k*k)
    if color in ("rotor", "tremolo", "pulse"):
        rate = {"rotor": 5.8, "tremolo": 3.9, "pulse": 1.7}[color]
        spin = np.sin((2*np.pi*rate)*t)
        side += .14*mid*spin
        mid *= .94+.06*spin
    if color in ("hammer", "pick", "drum", "wind", "whistle", "bow", "steam", "jet"):
        # A narrow band of turbulence follows the breath or beater envelope.
        rng = np.random.default_rng(round(17*f))
        knots = np.arange(int(t[-1]*1300.)+2)/1300.
        air = np.interp(t, knots, rng.uniform(-1., 1., len(knots)))
        if color == "steam":
            air *= .22+.92*(.5+.5*np.sin(2*np.pi*(3.2*t+.47*t*t)))**5
        elif color == "jet":
            air *= .48+.52*_rise(t, .65)
        elif color in ("wind", "whistle", "bow"):
            air *= .23*np.exp(-22*t)+(.09 if color == "wind" else .05)
        else:
            air *= (.6 if color == "drum" else .43)*np.exp(-80*t)
        hz = 780. if color in ("drum", "jet") else 1840.
        mid += pressure*air*np.sin((2*np.pi*hz)*t)
        side += .38*pressure*air*np.cos((2*np.pi*hz)*t)
    body = sustain+(1.-sustain)*np.exp(-np.maximum(t-a, 0.)/decay)
    # Leave headroom for uncorrelated steam and turbine peaks.
    gain = .28 if color in ("steam", "jet") else .36
    env = gain*body*_rise(t, min(a, max(.002, gate*.63)))*(1.-_rise(t-gate, release))
    return np.column_stack(((mid+side)*env, (mid-side)*env)).astype(np.float32)


def _sample_bytes(file):
    """Mobile replaces this one function with the on-demand pack reader."""
    with ZipFile(BANK) as bank:
        return bank.read(file)


@lru_cache(maxsize=12)
def _wave(file, semitones, sr):
    samples, rate = sf.read(BytesIO(_sample_bytes(file)), dtype="float32", always_2d=True)
    ratio = Fraction(sr/rate*2**(-semitones/12.)).limit_denominator(512)
    if ratio != 1:
        samples = signal.resample_poly(samples, ratio.numerator, ratio.denominator, axis=0)
    loop = round(_index()[1][file]*ratio)
    if loop:
        # Crossfade only the sustain, in output samples. Doing this before
        # resampling would leave a filter edge and a fractional frame jump.
        fade = min(loop//2, len(samples)-loop, round(.09*sr))
        mix = _rise(np.arange(fade), fade-1)[:, None]
        samples[-fade:] += mix*(samples[-fade-loop:-loop]-samples[-fade:])
    samples.setflags(write=False)
    return samples, loop


def _surge(name, t, key, velocity, gate, sr, glide, previous):
    rows = _index()[0][name]
    root, _, file = min(rows, key=lambda r: (abs(r[0]-key), abs(r[1]-velocity)))
    wave, loop = _wave(file, key-root, sr)
    if glide or previous:
        # Pitch gestures move through the sample continuously; gates remain
        # in score time. Mono whine glides only between connected notes.
        bend = _bend(t, gate, glide) if glide else 0.
        if previous:
            bend = bend+previous*(1.-_rise(t, min(.12, gate*.46)))
        pos = np.cumsum(2**(bend/12.))
        pos -= pos[0]
        if loop:
            pos = np.where(pos < len(wave), pos, len(wave)-loop+(pos-len(wave)) % loop)
        else:
            pos = np.minimum(pos, len(wave)-1.)
        start = pos.astype(np.intp)
        end = np.where(start+1 < len(wave), start+1, len(wave)-max(1, loop))
        x = wave[start]+(wave[end]-wave[start])*(pos-start)[:, None]
    elif len(t) <= len(wave):
        x = wave[:len(t)]
    elif loop:
        x = np.concatenate((wave, np.resize(wave[-loop:], (len(t)-len(wave), wave.shape[1]))))
    else:
        x = wave
    clock = t[:len(x)]
    env = _rise(clock, .0015)*(1.-_rise(clock-gate, _RELEASE[name]))
    return (x*env[:, None]).astype(np.float32)


def render(sound_id, events, sr, frames):
    """Mix (start_s, midi, velocity, gate_s[, glide_target]) into stereo float32."""
    if not can_play(sound_id):
        raise ValueError(f"Unavailable portable instrument: {sound_id}")
    patch = _FM.get(sound_id)
    name = sound_id[6:]
    release = patch.envelope[3] if patch else _RELEASE[name]
    mono = name in ("whine", "bass")
    out = np.zeros((frames, 2), np.float32)
    prior_key = prior_end = prior_gate = None
    notes = {}
    for start, key, velocity, duration, *rest in sorted(events, key=lambda e: e[0]):
        at = int(max(0., start)*sr)
        if at >= frames:
            break
        f = 440.*2**((key-69)/12.)
        if velocity <= 0 or duration <= 0 or f > sr*.455:
            continue
        gate = float(duration)
        v = min(127., velocity)/127.
        glide = rest[0]-key if rest and isinstance(rest[0], Real) else 0.
        if glide:
            glide = min(glide, 12.*np.log2(.455*sr/f))
        n = min(frames-at, round((gate+release)*sr)+2)
        if patch:
            # Limit the in-render cache to 4 MiB of short, repeated notes.
            cache_key = (key, v, gate, glide, n)
            x = notes.get(cache_key)
            if x is None:
                x = _fm(patch, np.arange(n)/sr, f, v, gate, sr, glide)
                if n <= 32768 and len(notes) < 16:
                    notes[cache_key] = x
        else:
            previous = 0
            if mono and prior_end is not None and at < prior_end:
                fade = min(prior_end-at, round(.004*sr))
                out[at:at+fade] *= (1.-_rise(np.arange(fade), fade))[:, None]
                out[at+fade:prior_end] = 0.
                if name == "whine" and at <= prior_gate+.015*sr:
                    previous = prior_key-key
            x = _surge(name, np.arange(n)/sr, key, velocity, gate, sr, glide, previous)
            prior_key, prior_gate, prior_end = key, at+gate*sr, at+len(x)
        out[at:at+len(x)] += x*v**1.22
    return out
