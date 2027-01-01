"""Recorded touch and room for the Director's instrumental band."""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy import signal

from .. import dsp

PIANOS = ("grand", "piano", "felt", "c5grand", "cp80")
BARS = ("vibes", "handpan")
GUITARS = ("clean", "bridgegtr", "jazzgtr", "nylon")
PLAYERS = PIANOS + BARS + GUITARS + ("stage73", "tapekeys")
TEXTURED = ("glass", "flute", "stage73")


def texture(plan, name):
    director = plan.get("director")
    if not isinstance(director, dict) or director.get("version") != 1 or name not in TEXTURED:
        return False
    stage = director.get("staging")
    return isinstance(stage, dict) and stage.get("version") == 1


def player(plan, part):
    director = plan.get("director")
    if (not isinstance(director, dict) or not (director.get("band") or director.get("staging"))
            or director.get("mode") == "classic"
            or part not in ("melody", "chords") or part in (plan.get("edited_parts") or ())
            or plan.get("humanize", .2) <= 0
            or (part == "melody" and (plan.get("instrument_clip") or {}).get("enabled"))):
        return
    engine, _, name = plan["sounds"].get(part, "").partition(":")
    if texture(plan, name) and engine == "live":
        return name
    if name in PLAYERS and engine == ("synth" if name == "tapekeys" else "live"):
        return name


def _zone(index, name, key, layer, take, sr, read):
    """Select by layer first. Borrow a neighbouring recording for returning notes."""
    roots = [k for k in index.get(name, ()) if index[name][k].get(layer)]
    if not roots:
        return
    ordered = sorted(roots, key=lambda k: (abs(k-key), k))
    root = ordered[0]
    files = index[name][root][layer]
    if len(files) == 1 and take % 4 in (1, 2) and len(ordered) > 1 and abs(ordered[1]-key) <= 2:
        root = ordered[1]
        files = index[name][root][layer]
    file = files[take % len(files)]
    return read(file, max(-48, min(48, key-root)), sr)


@lru_cache(maxsize=128)
def _band(sr, lo, hi):
    return signal.butter(2, [min(sr*.28, lo), min(sr*.45, hi)], btype="bandpass",
                         fs=sr, output="sos").astype(np.float32)


def _pressure(x, sr):
    y = x[:round(.31*sr)]
    return max(.001, float(np.mean(y*y))**.5) if len(y) else .001


def _partials(x, take, key, sr, force, soft, bar):
    """Only the upper partials of a second recorded strike. Keep one fundamental."""
    pitch = 440.*2**((key-69)/12.)
    low = round(max(530., pitch*1.66))
    high = round(max(2850. if soft else 4250., pitch*3.2))
    upper = signal.sosfilt(_band(sr, low, high), take[:len(x)], axis=0)
    target = (.018 if soft else .020) + .023*force
    if bar:
        target = .018 + .012*force
    weight = min(.81, target/_pressure(upper, sr))
    m = min(len(x), len(upper))
    shape = np.interp(np.arange(m), (0., .022*sr, .14*sr, .64*sr, 1.5*sr),
                      (.23, 1.02, 1., .57, .31)).astype(np.float32)
    x[:m] += upper[:m] * (shape*weight)[:, None]


def _colour(x, wave, sr, key, level, start, gate):
    """Ease the recorded partials in behind the attack, never a new pitch."""
    if wave is None:
        return
    n = min(len(x), len(wave))
    if n < 8:
        return
    pitch = 440.*2**((key-69)/12.)
    y = signal.sosfilt(_band(sr, round(max(380., pitch*1.77)), 3300), wave[:n], axis=0)
    level = min(1.32, level*_pressure(x, sr)/_pressure(y, sr))
    attack = min(round(sr*start), n//2)
    fade = min(n//2, max(round(.015*sr), n-gate))
    y[:attack] *= np.linspace(0., 1., attack, dtype=np.float32)[:, None]
    y[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)[:, None]
    x[:n] += y*level


def electric(x, key, sr, length, take, index, read):
    """Let an electric tine ring under the Tape Keys oscillator."""
    zone = "cp80" if take == 2 else "stage73"
    wave = _zone(index, zone, key, 2 if zone == "cp80" else 1, take, sr, read)
    if wave is None:
        return x
    gate = round(sr*length)
    n = min(len(wave), len(x))
    if n < 8:
        return x
    # Keep some oscillator behind the actual lower tine. Masking the
    # fundamental of the recorded note leaves a buzzy synthetic chord.
    tine = wave[:n].copy()
    level = min(3., .86*_pressure(x, sr)/_pressure(tine, sr))
    attack = min(round(sr*(.014+.003*take)), n//2)
    fade = min(n//2, max(round(.03*sr), n-gate))
    tine[:attack] *= np.linspace(.13, 1., attack, dtype=np.float32)[:, None]
    tine[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)[:, None]
    y = x*(.33 if key <= 67 else .48)
    y[:n] += tine*level
    _colour(y, wave, sr, key, .23, .036+.012*take, gate)
    return y


def pickup(out, events, sr, first, skip, index, read):
    """A quieter bridge pickup with the player's pitch and release."""
    from . import guitar

    calibrated = {}
    for i in range(first, len(events)):
        start, key, velocity, length, touch = events[i]
        if i in skip or velocity <= 0 or not touch.picked_lead or touch.mode == "mute":
            continue
        j = round(start*sr)
        if j < 0 or j >= len(out):
            continue
        limit = min(len(out)-j, round(sr*(length+.37)))
        if i+1 < len(events):
            limit = min(limit, round((events[i+1][0]-start+.017)*sr))
        if limit < 3:
            continue
        wave = _zone(index, "bridgegtr", key, 0, touch.pick_take, sr, read)
        if wave is None:
            continue
        ident = key, touch.pick_take % 4
        if ident not in calibrated:
            calibrated[ident] = guitar._calibrate(wave, key, sr, precise=True)
        trim, gain, cents = calibrated[ident]
        m = min(limit, len(wave)-trim)
        if m < 3:
            continue
        x = guitar._warp(wave[trim:], touch, m, sr, cents)
        x = signal.sosfilt(_band(sr, 640, 5350), x, axis=0)
        shape = np.interp(np.arange(m), (0., .025*sr, .1*sr, .32*sr), (.03, .38, .97, 1.22)).astype(np.float32)
        fade = min(m//2, max(round(.035*sr), m-round(sr*length)))
        shape[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)
        pressure = min(1., max(0., touch.pick_pressure or (velocity-36.)/65.))
        x *= (shape*gain*(.16+.34*pressure)*(velocity/112.)**1.23)[:, None]
        y = out[j:j+m]
        y *= np.interp(np.arange(m), (0., .02*sr, .15*sr), (.73, .67, .98)).astype(np.float32)[:, None]
        y += x * np.array((1.12, .79), np.float32)
        if touch.mode == "plain":
            from . import session
            # A light pick gives the neck pickup more of the sound. Let the
            # brassy bridge harmonics return on deliberate accents.
            pitch = 440.*2**((key-69)/12.)
            cutoff = min(.43*sr, 790.+.78*pitch + 2600.*pressure**2)
            b, a = session._hammer_filter(sr, round(cutoff))
            body = signal.lfilter(b, a, y, axis=0)
            blend = np.interp(np.arange(m), (0., .025*sr, .13*sr),
                              (.52, .81, .93)).astype(np.float32)
            blend[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)
            y += (body*1.24-y)*blend[:, None]
        # The first string projects much more than the lower strings.
        y *= float(np.interp(key, (62, 67, 71, 76, 84), (1., 1., .92, .71, .68)))
    return out


def _transfer(x, sr, seed, force, bar):
    # A small linked speed drift around the attack. Keep the same phase in
    # both microphone channels. No note-on moves earlier than written.
    n = len(x)
    t = np.arange(n, dtype=np.float32)
    phase = seed * .0017
    lag = (.00059*np.sin(t*(4.4/sr)+phase) + .00008*np.sin(t*(23./sr)+phase*3.1))
    lag += .0008 + .001*((seed//23) % 8)*(1.-force*.65)
    clock = t - sr*lag
    rise = min(n, max(2, round(sr*.0015)))
    x[:rise] *= np.linspace(0., 1., rise, dtype=np.float32)[:, None]
    for ch in range(x.shape[1]):
        x[:, ch] = np.interp(clock, t, x[:, ch], left=0.)
    # Keep the key noise on a loud strike, make a returning note lean in
    # more gently and let the soundboard bloom into its release.
    front = (.008 if bar else .014) - .0035*force + (seed % 7)*.0007
    gain = np.interp(t, (0., front*sr, .055*sr, .21*sr, .56*sr, 1.35*sr),
                     (0., .41+.17*force, .79, 1.05, 1.23, 1.32)).astype(np.float32)
    if bar:
        motion = np.sin(t*(20.3/sr)+phase)
        gain *= 1.+.14*motion
        x[:, 0] *= 1.+.115*motion
        x[:, 1] *= 1.-.115*motion
    x *= gain[:, None]


def _hammer(phrase, wave, sr, key, velocity, seed, soft):
    """A single recorded stroke from the hammer through the string decay."""
    from . import session

    # The two original piano layers differ by roughly 20 dB in upper
    # harmonics. Voice one bright take continuously to avoid a sudden
    # jump on accents or beating between two tuned recordings.
    force = min(1., max(0., (velocity-35.+(seed % 9)-4.)/65.))
    pressure = 31.+55.*force if soft else 37.+68.*force
    y = session._piano_touch(phrase, sr, key, pressure, hammer=not soft)
    front = (.014 if soft else .002) + (1.-force)*.007
    # Leave the acoustic attack ahead of the sustain. Through felt the
    # hammer is gentler, but its brightness still follows playing force.
    shape = ((0., .55+.13*force, .73+.14*force, 1., 1.16, 1.22) if soft else
             (0., .84+.15*force, .85+.14*force, 1.05, 1.17, 1.20))
    arc = np.interp(np.arange(len(y)), (0., front*sr, .055*sr, .18*sr, .49*sr, 1.10*sr), shape)
    arc[:2] = 0.
    seat = float(np.interp(key, (48, 56, 64, 72, 84), (1.10, 1.05, 1., .98, .91)))
    gain = (.126 if soft else .110)/_pressure(wave, sr)
    y *= (arc.astype(np.float32)*(seat*min(1.40, max(.37, gain))))[:, None]
    return y


def perform(name, events, sr, frames, first, skip, index, read, damp, image):
    """Keep the normal key gates, restrikes, crop history and bank cache."""
    base = "grand" if name == "felt" else name
    bar = name in BARS
    soft = name == "felt"
    acoustic = base in ("grand", "piano")
    out = np.zeros((frames, 2), np.float32)
    strikes, following = {}, {}
    for i in reversed(range(first, len(events))):
        at, key = events[i][:2]
        if key in following:
            strikes[i] = following[key]
        following[key] = int(at*sr)
    counts = {}
    for i, (at, key, velocity, length, _) in enumerate(events):
        start = max(0, int(at*sr))
        if start >= frames or velocity <= 0:
            continue
        take = counts.get(key, 0)
        counts[key] = take+1
        if i < first or i in skip:
            continue
        seed = (key*401 + i*277 + take*523) % 4093
        force = min(1., max(0., (velocity-36.+(seed % 13)-6.)/58.))
        layer = int(acoustic or (name in ("c5grand", "cp80") and force > .39))
        wave = _zone(index, base, key, layer, take, sr, read)
        if wave is None:
            wave = _zone(index, base, key, 0, take, sr, read)
        if wave is None:
            continue
        gate = max(1, int(length*sr))
        # A vibraphone damper catches short figures. Leave the tail of
        # a written long note to the sampled bar and the room microphones.
        decay = (.32 + min(.36, length*.46) if name == "vibes" else 1.44 if bar else .59) + .19*force
        tail = damp(events, i, round(sr*decay), sr)
        limit = strikes.get(i, frames)+round(.016*sr)
        n = min(len(wave), frames-start, gate+tail, limit-start)
        if n < 3:
            continue
        x = np.array(wave[:n], dtype=np.float32, copy=True)
        if x.shape[1] == 1:
            x = np.repeat(x, 2, axis=1)
        else:
            center, width = image(wave, sr)
            width *= .95 if acoustic else (.91 if bar else .77)
            x = x*width + x.sum(axis=1, keepdims=True)*(.5*(center-width))
        if acoustic:
            x = _hammer(x, wave, sr, key, velocity, seed, soft)
        else:
            x *= min(1.54, max(.57, .131/_pressure(wave, sr)))
            # Retain the struck metal and additional electric piano partials.
            if name == "vibes":
                source, hard = "chimes", 0
            else:
                source, hard = "c5grand", 2
            extra = _zone(index, source, key, hard, take, sr, read)
            if extra is None and base == "vibes":
                extra = _zone(index, base, key, 1, take, sr, read)
            if extra is not None:
                colour = force*(.61+.76*((seed//17) % 13)/12.)
                _partials(x, extra, key, sr, colour, soft, bar)
            if name == "vibes":
                # Preserve the mallet contact. A long swell on top of the
                # attack can mask the tune when neighboring notes ring.
                pos = np.arange(n, dtype=np.float32)/sr
                x *= np.interp(pos, (0., .014, .072, .17, .34, .65, 1.17),
                               (1.63, 1.67, 1.37, .98, .71, .46, .32)).astype(np.float32)[:, None]
            elif not bar:
                x *= float(np.interp(key, (48, 56, 64, 72, 84), (1.19, 1.14, 1., .91, .84)))
                # Ease some attacks into the previous resonance. Keep the
                # written velocity in the body and never add another note.
                contact = (.92, .74, .79, .64, .85)[(i+3*take+key) % 5]
                front = min(n, round(.15*sr))
                x[:front] *= np.linspace(contact, 1., front, dtype=np.float32)[:, None]
            _transfer(x, sr, seed, force, bar)
        fade = min(n, max(round(.009*sr), n-gate))
        x[-fade:] *= np.cos(np.linspace(0., .5*np.pi, fade, dtype=np.float32))[:, None]**2
        pan = float(np.clip((key-62)*.015, -.19, .20))
        x *= np.asarray(dsp.pan_gains(pan), np.float32) * ((min(127., velocity)/115.)**1.28)
        out[start:start+n] += x
    return out


@lru_cache(maxsize=8)
def _chamber(sr, sustained, bed):
    """Short common early reflections feeding the existing ducked return."""
    ir = dsp.make_reverb_ir(sr, decay_s=2.2 if sustained else 1.48, predelay_ms=29.,
                            damping=.69, size=.59, width=1.08, seed=253)
    for left, right, gain in ((.014, .020, .52), (.022, .013, -.37),
                              (.037, .046, .32), (.054, .042, .24), (.069, .075, -.16)):
        ir[round(sr*left), 0] += gain
        ir[round(sr*right), 1] += gain*.94
    ir *= 5.85 if bed else (6.9 if sustained else 5.3)
    ir.setflags(write=False)
    return ir


def print_bus(audio, sr, name, *, distant=False):
    """Tuck the hard pick, enrich the sustain and keep the low mids clear."""
    guitar = name in GUITARS
    keys = name in PIANOS
    bands = [dict(type="peak", freq=405, gain=-1.2 if keys else -1.7, q=.87),
             dict(type="highshelf", freq=1340, gain=2.7 if keys else 2.9, q=.7)]
    if guitar:
        bands[0].update(freq=1110, gain=-3.7, q=.95)
        bands[1].update(freq=2850, gain=2.4)
    if distant:
        bands[0].update(freq=265, gain=-4., q=.76)
        bands[1].update(freq=1310, gain=-2.8)
    y = dsp.eq_bands(audio, sr, bands)
    drive = 3.7 if guitar else 2.85 if name == "tapekeys" and not distant else 1.32
    for i in range(0, len(y), 65536):
        x = y[i:i+65536]
        # Mild asymmetric transfer adds even harmonics to electric
        # pickups and mallets. Silence always maps to silence.
        bias = np.float32(.25 if guitar else .16)
        x[:] = (np.tanh(x*drive+bias) - np.tanh(bias)) / drive
    return y

def mix(audio, plan, part, sr, send):
    """Use the desk and shared room only on the automatic stem path."""
    name = player(plan, part)
    if not name or send.dry:
        return audio, None
    ir = _chamber(sr, name in BARS + GUITARS, part == "chords") if send.room == "auto" else None
    if name in ("glass", "flute"):
        ir = _chamber(sr, True, part == "chords")*1.48 if ir is not None else None
    if name == "tapekeys" and ir is not None:
        from . import director_depth
        if director_depth.stage(plan, part) == "soft":
            # Pull the electric pickup back into the existing ducked room.
            return print_bus(audio, sr, name, distant=True), _chamber(sr, True, True)*2.35
    return print_bus(audio, sr, name), ir
