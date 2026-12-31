"""Seeded stereo environments for the FX stem. No recordings or external files."""
from __future__ import annotations

import re
import numpy as np
from scipy import signal


SCENES = {"auto": "Auto", "off": "Off", "rain": "Window rain", "surf": "Shoreline",
          "night": "Night insects", "city": "Passing traffic", "wind": "Hill wind",
          "fire": "Wood fire", "vinyl": "Vinyl surface"}
LEVELS = {"low": "Subtle", "normal": "Present", "high": "Featured"}
WORDS = {
    "off": r"no (?:ambience|atmosphere|environmental sounds|rain)",
    "rain": r"rain(?:y|ing|fall)?|drizzle|downpour",
    "surf": r"surf|shore(?:line)?|ocean|beach|sea waves",
    "night": r"crickets?|night insects|summer night|cicadas?",
    "city": r"traffic|city lights|passing cars|city street",
    "wind": r"wind(?:y)?|breeze|gusts?",
    "fire": r"campfire|wood fire|fireplace|bonfire",
    "vinyl": r"vinyl|record crackle|record noise",
}


def configure(plan, scene="auto", level="normal", variation=0):
    if scene not in SCENES or level not in LEVELS:
        raise ValueError("Unknown environment or level")
    seed = plan.get("arrangement_seed", plan["seed"])
    if scene == "auto":
        text = (plan.get("idea") or "").lower()
        scene = next((s for s, words in WORDS.items() if re.search(r"\b(?:"+words+r")\b", text)), None)
        if not scene:
            # Keep loops, references and most songs clean unless explicitly asked.
            allow = (plan.get("length") not in ("loop", "loop8") and not plan.get("reference")
                     and not plan.get("custom_sections"))
            requested = re.search(r"\b(atmospheric|ambience|ambient|soundscape)\b", text)
            palette = {"country": ("night", "wind", "fire"), "rnb": ("rain", "surf", "city"),
                       "lofi": ("rain", "fire", "surf"), "boombap": ("city", "rain", "fire"),
                       "westcoast": ("surf", "city", "wind")}.get(plan["style"], ("city", "wind", "rain"))
            from . import sends
            reduced = ((plan.get("design") or {}).get("reduced_band") == 1
                       or set(sends.PARTS) <= set(sends.controls(plan).get("dry", ())))
            scene = palette[(seed//19) % len(palette)] if not reduced and (requested or allow and seed % 5 == 0) else "off"
            if not requested and scene != "off":
                level = "low"
    config = {"scene": scene, "level": level, "seed": (seed + int(variation)*18041) % 2**32}
    if plan.get("lofi"):
        # Older mixes printed surface noise on the transition stem. New
        # mixes keep the tape color while the listener controls the noise.
        config["surface_control"] = 1
    return config


def change(plan, scene=None, level=None, shuffle=False):
    old = plan.get("ambience") or configure(plan, "off")
    config = configure(plan, scene or old["scene"], level or old["level"])
    config["seed"] = (old["seed"] + 18041 * int(shuffle)) % 2**32
    if not scene and not old.get("surface_control"):
        config.pop("surface_control", None)
    return dict(plan, ambience=config)


def _noise(rng, n, rate, low, high):
    sos = signal.butter(2, [low, high], fs=rate, btype="bandpass", output="sos")
    y = signal.sosfilt(sos.astype(np.float32), rng.standard_normal(n, dtype=np.float32))
    return y / max(1.e-5, float(np.std(y)))


def _sweep(rng, n, rate, period):
    """Independent, slowly moving gusts with no looped samples."""
    stride = round(rate*period)
    knots = rng.uniform(.14, 1., n//stride+2)
    return np.interp(np.arange(n), np.arange(len(knots))*stride, knots).astype(np.float32)


def _detail(y, rate, rng, scene):
    # Droplets have a dull attack and a tiny ringing trail. A fire has a
    # denser, drier fizz. Spread the events in time, pitch and stereo position.
    rain = scene == "rain"
    for f in ((950, 1620, 2470, 3030) if rain else (410, 880, 1790)):
        count = round(len(y)/rate * rng.uniform(7, 16 if rain else 23))
        idx = rng.integers(0, len(y), count)
        x = np.zeros(len(y), np.float32)
        x[idx] = rng.uniform(.04, 1, count)**2
        b, a = signal.iirpeak(f*rng.uniform(.89, 1.11), 32 if rain else 4, rate)
        ring = signal.lfilter(b.astype(np.float32), a.astype(np.float32), x)
        y += (84 if rain else 12) * ring


def _insects(y, rate, rng):
    for _ in range(3):
        freq = rng.uniform(3150, 4820)
        length = round(rate*rng.uniform(.018, .038))
        t = np.arange(length)/rate
        voice = (.35 + rng.random())*np.hanning(length)*np.sin(2*np.pi*(freq*t - 3400*t*t))
        pos = int(rate*rng.random())
        spacing = rng.uniform(.32, .82)
        while pos < len(y):
            gain = rng.uniform(.2, 1.)
            for i in range(rng.integers(2, 6)):
                if pos + length >= len(y):
                    return
                y[pos:pos+length] += voice * (gain * .9**i)
                pos += round(length * 1.5)
            pos += round(rate * spacing * rng.uniform(.77, 1.24))


def _field(scene, n, rng):
    rate = 12000
    buf = np.empty((n, 2), np.float32)
    for y in buf.T:
        slow = _sweep(rng, n, rate, 2.4)
        if scene in ("rain", "fire"):
            rain = scene == "rain"
            y[:] = _noise(rng, n, rate, 380 if rain else 170, 4400 if rain else 970) * (.26 + .29*slow)
            _detail(y, rate, rng, scene)
        elif scene == "vinyl":
            # Band-limit the needle transients at the field's fixed sample
            # rate, so an export doesn't have twice the clicks of a preview.
            y[:] = _noise(rng, n, rate, 270, 3650) * (.063 + .032*slow)
            dust = np.zeros(n, np.float32)
            count = round(11*n/rate)
            dust[rng.integers(0, n, count)] = rng.uniform(-1., 1., count)**3
            sos = signal.butter(2, (520, 3950), fs=rate, btype="bandpass", output="sos")
            y += 5 * signal.sosfilt(sos.astype(np.float32), dust)
        elif scene == "surf":
            cycle = rng.uniform(6., 10.)
            phase = np.arange(n, dtype=np.float32) * (2*np.pi / (cycle*rate))
            wave = np.maximum(0, np.sin(phase + slow))**2
            y[:] = _noise(rng, n, rate, 130, 750)*(.24 + .8*wave)
            y += _noise(rng, n, rate, 680, 4700)*(.09+.38*np.maximum(0, np.sin(phase+slow-.84)))
        elif scene == "night":
            y[:] = _noise(rng, n, rate, 320, 2100)*(.047+.047*slow)
            _insects(y, rate, rng)
        elif scene == "city":
            y[:] = _noise(rng, n, rate, 130, 680)*(.12+.27*slow)
        else:
            y[:] = _noise(rng, n, rate, 120, 590) * (.15 + slow**2)
            y += _noise(rng, n, rate, 510, 1620) * (.22*_sweep(rng, n, rate, .72)*slow)
    if scene == "city":
        pos = 0
        while pos < n:
            length = min(n-pos, round(rate*rng.uniform(3.5, 8.)))
            t = np.linspace(-1, 1, length, dtype=np.float32)
            pan = .76*t*rng.choice((-1., 1.))
            tyres = _noise(rng, length, rate, 470, 3400) * np.exp(-8*t*t)
            # A distant engine drops in pitch as it passes the listener.
            hz = rng.uniform(117, 168) * (1 - .115*np.tanh(5*t))
            phase = np.cumsum(hz, dtype=np.float64) * (2*np.pi / rate)
            tyres += (.48*np.sin(phase) + .19*np.sin(2*phase)) * np.exp(-5*t*t)
            buf[pos:pos+length,0] += tyres * (1-pan)
            buf[pos:pos+length,1] += tyres * (1+pan)
            pos += length + round(rate*rng.uniform(2., 7.))
    # Limit occasional bright droplets before setting the scene level.
    buf /= max(1.e-5, float(np.std(buf))*3.5)
    np.tanh(buf, out=buf)
    return buf


def add(out, plan, sections, sps, sr):
    """Mix under the music. Ease forward between phrases and fade before the tail."""
    cfg = plan.get("ambience") or {}
    scene = cfg.get("scene", "off")
    if scene not in WORDS or scene == "off" or not sections:
        return out
    seconds = 16*sps*sum(row[1] for row in sections)
    n = min(len(out), round(seconds * sr))
    if n < 4:
        return out
    rng = np.random.default_rng(cfg["seed"])
    field = _field(scene, max(8, round(n*12000/sr)), rng)
    gain = {"low": .014, "normal": .028, "high": .052}.get(cfg.get("level"), .028)
    if scene == "night":
        gain *= .55
    elif scene == "vinyl":
        gain *= .42
    points, values, elapsed = [0], [0.], 0.
    for role, bars, _, parts in sections:
        length = bars*16*sps
        edge = min(.7, 3*sps, length*.32)
        amount = {"Intro": 1., "Outro": .89, "Bridge": .73, "Verse": .39,
                  "Pre-Hook": .62, "Hook": .24}.get(role, .45)
        if not parts:
            points.extend((elapsed, elapsed+length))
            values.extend((0., 0.))
        else:
            points.extend((elapsed+edge, elapsed+length-edge))
            values.extend((amount, amount))
        elapsed += length
    points.append(seconds)
    values.append(0.)
    # A short polyphase conversion per block, including filter overlap,
    # avoids allocating a second full-resolution stereo song.
    from math import gcd
    div = gcd(sr, 12000)
    for start in range(0, len(field), 120000):
        first = max(0, start-12000)
        block = field[first:start+132000]
        y = signal.resample_poly(block, sr//div, 12000//div, axis=0)
        i = start*sr//12000
        j = (start-first)*sr//12000
        chunk = y[j:j+min(n-i, 10*sr)]
        env = np.interp(np.arange(i, i+len(chunk))/sr, points, values).astype(np.float32)
        out[i:i+len(chunk)] += chunk * (gain*env[:, None])
    return out
