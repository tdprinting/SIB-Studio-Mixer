"""Rebuild the original studio kits, or --room for acoustic and rap players.

Run from the repository with Python 3.12 and the SIB requirements.
No performances or loops are used. Cache files are verified even on repeat runs.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import time
from urllib.parse import quote
from urllib.request import urlopen
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import numpy as np
from scipy import signal
import soundfile as sf

RATE = 44100
INFO = Path(__file__).with_name("studio-kit-sources.json")
SOURCES = json.loads(INFO.read_bytes())
KIT_NAMES = ("flashpop", "dustcut", "nightwire")
PADS = ("Kick", "Snare", "Hat", "Openhat", "Clap", "Rim", "Perc")
TAKES = (3, 5, 7)         # Corresponding strikes on multiple close microphones
CYMBALS = (1, 4, 5)
# SIB additionally applies a kit envelope, gain and saturation at playback.
# The following targets refer to the first 80 ms before that stage.
TARGET = {
    "brushroom": (.134, .115, .129, .126),
    "livesticks": (.193, .131, .139, .111, None, .115),
    "crossstick": (.178, .162, .129, .142),
    "flashpop": (.176, .165, .144, .160, .138, .115, .135),
    "dustcut": (.175, .157, .155, .158, .125, .108, .143),
    "nightwire": (.179, .154, .115, .149, .127, .103, .131),
}
SECONDS = {
    "brushroom": (.35, .58, .36, .84),
    "livesticks": (.47, .64, .29, .91, None, .49),
    "crossstick": (.31, .36, .22, .65),
    "flashpop": (.40, .58, .35, .94, .42, .34, .43),
    "dustcut": (.34, .42, .34, .65, .30, .27, .37),
    "nightwire": (.29, .35, .16, .53, .33, .19, .33),
}
MAXLEN = RATE


def obtain(entry, cache, sources=SOURCES):
    name, (source, path, digest) = entry
    target = cache / source / path
    if not target.exists():
        spec = sources["sources"][source]
        url = f"https://raw.githubusercontent.com/{spec['repo']}/{spec['commit']}/{quote(path)}"
        for i in range(4):
            try:
                with urlopen(url, timeout=40) as handle:
                    data = handle.read()
            except OSError:
                if i == 3:
                    raise
                time.sleep(2 ** i)
            else:
                break
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected source data for {path}")
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(data)
    elif sha256(target.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected cache data for {target}")
    return name, target


def filtered(y, frequency, kind, order=2):
    sections = signal.butter(order, frequency, btype=kind, fs=RATE, output="sos")
    return signal.sosfilt(sections, y)


def rms(y):
    return np.sqrt(np.mean(np.square(y)) + 1e-16)


class Strikes:
    """Voices share a common strike and calibrated level before layering."""

    def __init__(self, files, sticks=None):
        self.files = files
        self.sticks = sticks
        self.used = set()
        self.trace = []

    @lru_cache(maxsize=112)
    def source(self, name, pitch):
        wave, sr = sf.read(self.files[name], always_2d=True)
        wave = wave[:round(1.75 * sr)].mean(axis=1)
        ratio = Fraction(RATE / (sr * 2 ** (pitch / 12.))).limit_denominator(512)
        if ratio.numerator != ratio.denominator:
            wave = signal.resample_poly(wave, ratio.numerator, ratio.denominator)
        wave = filtered(wave, 23, "highpass")
        # Include a small lead-in when the original has one. Some direct
        # microphones have a near-full-scale transient on sample one.
        start = np.flatnonzero(np.abs(wave) > .045 * np.max(abs(wave)))[0]
        wave = wave[max(0, start - round(.0006 * RATE)):][:MAXLEN].copy()
        wave[-min(128, len(wave)):] *= np.linspace(1., 0., min(128, len(wave)))
        if len(wave) < MAXLEN:
            wave = np.pad(wave, (0, MAXLEN - len(wave)))
        return wave

    def tap(self, name, pitch=0., hp=0, lp=0, ms=0., tail=0., punch=0.):
        self.used.add(name)
        self.trace.append(name)
        wave = self.source(name, pitch).copy()
        if hp:
            wave = filtered(wave, hp, "highpass")
        if lp:
            wave = filtered(wave, lp, "lowpass")
        if tail or punch:
            t = np.arange(MAXLEN) / RATE
            if tail:
                wave *= np.exp(-np.maximum(0., t - .012) / tail)
            if punch:
                wave *= 1 + punch * np.exp(-t / .006)
        wave *= .175 / rms(wave[:round(.08 * RATE)])
        if ms:
            delay = round(.001 * RATE * ms)
            wave[delay:] = wave[:-delay]
            wave[:delay] = 0.
        return wave


def design(pool, kit, pad, layer, rr):
    """Two velocity layers, each with three performances per pad."""
    pool.trace.clear()
    n, i = 3 * layer + rr, TAKES[rr]
    loud = bool(layer)
    tap = pool.tap
    j = CYMBALS[rr]
    def hands(idx, **kw):
        return tap(f"HandClap.{idx % 9}", **kw)
    def wood(idx, **kw):
        return tap(f"Castanets.{idx % 9}", **kw)

    if kit == "flashpop":
        # Preserve the kick's punch at a higher register than the dry kit.
        # Separate high-passed beater and sub sound avoids combing the lows.
        if pad == "Kick":
            v = 5 if loud else 4
            shell = tap(f"sub.{v}.{i}", 1.45, hp=38, tail=.156)
            beater = tap(f"kick.{v}.{i}", 1.45, hp=250, lp=10000, tail=.043)
            y = shell + (.23 if loud else .175)*beater
        elif pad == "Snare":
            v = 5 if loud else 3
            head = tap(f"one.{v}.{i}", 1.2, hp=102, tail=.16)
            wires = tap(f"onewire.{v}.{i}", 1.2, hp=1350, lp=12600, tail=.23)
            y = head + (.56 if loud else .42)*wires + (.23 if loud else .13)*hands(n, ms=6+rr)
        elif pad == "Hat":
            y = tap(f"tight.{2+layer}.{j}", 0, hp=800, lp=15800, punch=.68)
            y += (.48 if loud else .28)*tap(f"closed.{1+layer}.{j}", hp=1400, tail=.081)
        elif pad == "Openhat":
            y = tap(f"open.{2+layer}.{j}", hp=820, lp=15700, punch=.8)
            y += .48*tap(f"tight.{2+layer}.{j}", hp=1300, tail=.038)
        elif pad == "Clap":
            y = (hands(n, hp=390) + .81*hands(n+3, pitch=-1, ms=3.8 + .4*rr)
                 + .61*hands(n+5, pitch=1, ms=8.1 + .36*rr))
            if loud:
                y += .28*hands(n+1, ms=14.7)
        elif pad == "Rim":
            y = tap(f"side.1.{n+1}", hp=150, lp=14700) + .16*wood(n, pitch=1, ms=1.2)
        else:
            # A muted wood attack lets the tambourine speak on small phones.
            tambourine = (4,5,6,7,8,9)[n]
            y = tap(f"Tambourine.{tambourine}", -3, hp=3500, lp=12700, punch=.38)
            y += .29*wood(n, pitch=-1.3)

    elif kit == "dustcut":
        # A low, dry kit with a little cabinet-like drive and a later wire.
        if pad == "Kick":
            v = 4 if loud else 3
            y = tap(f"sub.{v}.{i}", -2.6, hp=32, tail=.076)
            y += (.2 if loud else .14)*tap(f"kick.{v}.{i}", -1, hp=185, lp=4300, tail=.043)
            y += .083*tap(f"CajonFlamenco.{n}", -2.5, hp=440, lp=3300, tail=.032)
        elif pad == "Snare":
            v = 4 if loud else 3
            y = tap(f"two.{v}.{i}", -.8, hp=104, lp=7200, tail=.121)
            y += (.4 if loud else .32)*tap(f"twowire.{v}.{i}", -.8, hp=1150, lp=6950, ms=1.4, tail=.111)
            y += .14*tap(f"side.1.{7+rr}", -4, hp=600, lp=5500, ms=.84)
        elif pad == "Hat":
            y = tap(f"closed.{2+layer}.{j}", -2.6, hp=880, lp=10000, punch=1.3, tail=.097)
            y += .43*tap(f"tight.{1+layer}.{j}", -3.1, hp=1150, lp=8000, tail=.038)
        elif pad == "Openhat":
            y = tap(f"half.{2+layer}.{j}", -2.7, hp=650, lp=9650, punch=.65)
            y += .33*tap(f"closed.2.{j}", -1.1, hp=1040, lp=7100, tail=.07)
        elif pad == "Clap":
            y = hands(n+3, pitch=-2.1, lp=7530) + .61*hands(n, pitch=-1.1, ms=2.4 + .34*rr)
            y += (.39 if loud else .24)*tap(f"side.1.{n+1}", -3.4, hp=220, lp=7440, ms=5.1)
        elif pad == "Rim":
            y = tap(f"side.1.{9-n}", -4, hp=225, lp=6600)
            y += (.21 if loud else .13)*tap(f"CajonFlamenco.{n}", 1.8, hp=350, ms=.62)
        else:
            y = tap(f"CajonFlamenco.{n}", .7, hp=280, lp=7200, tail=.082)
            # The two softer off-center strikes have a slower head attack.
            amount = .33 if n in (1, 2) else .24 if loud else .16
            y += amount*wood(n+2, pitch=-5, hp=630, lp=5500, ms=1.2)
            if n in (1, 2):
                y *= 1 + .76*np.exp(-np.arange(MAXLEN) / (.008*RATE))
        # Gentle soft clipping adds upper harmonics to the lower register.
        y = np.tanh((1.65 if pad in ("Kick", "Snare") else 1.2) * y)
    else:
        # A compact trap kit. The low end of the vintage electronic one-shot
        # owns the body. A different live beater/hat/hand supplies each attack.
        if pad == "Kick":
            v = 5 if loud else 4
            y = tap("Kick04", -8.4, hp=36, tail=.054)
            y += (.24 if loud else .17)*tap(f"kick.{v}.{i}", .35, hp=230, lp=5600, tail=.028)
            y += (.092 if loud else .061)*tap(f"kick.{v}.{i}", .35, hp=1650, lp=6500, tail=.016)
            y = np.tanh(2.*y)
        elif pad == "Snare":
            y = tap("Snare09", 3.2, hp=142, lp=9800, tail=.069)
            y += (.37 if loud else .25)*hands(n+2, pitch=2.4, hp=650, ms=1.2)
            y += .31*tap("Clap01", 1.2, hp=1900, lp=8700, tail=.062)
        elif pad == "Hat":
            y = tap(f"tight.{1+layer}.{j}", 2., hp=1700, lp=13000, tail=.029, punch=.92)
            y += (.65 if loud else .37)*tap("ClosedHiHat01-01", -1.8, hp=2200, lp=14500, tail=.024)
        elif pad == "Openhat":
            y = tap("OpenHiHat02-01", -.8, hp=1800, lp=14500, tail=.156, punch=.38)
            y += .61*tap(f"half.{1+layer}.{j}", 1.7, hp=1000, lp=10500, tail=.12)
        elif pad == "Clap":
            y = hands(n+1, pitch=2.35, hp=585)
            y += .71*hands(n+7, pitch=.65, hp=545, ms=3.1 + rr*.57)
            y += (.67 if loud else .46)*tap("Clap01", 1.7, hp=1200, lp=9500, tail=.084)
        elif pad == "Rim":
            y = wood(n+3, pitch=2, hp=660, lp=13500) + (.5 if loud else .3)*tap("Claves01", -2.1, tail=.03)
        else:
            y = tap(f"Darbuka.{n}", 3.2, hp=247, lp=7800, tail=.105)
            y += (.34 if loud else .20)*wood(n, pitch=-2, hp=1120)

    return finish(y, kit, pad, layer, rr)


def live_sticks(pool, pad, layer, rr):
    """Blend matched mics from the same take. Keep the travel time to the room."""
    tracks = []
    for key in pool.sticks[pad][layer*3+rr]:
        pool.used.add(key)
        pool.trace.append(key)
        x, sr = sf.read(pool.files[key], frames=57600, always_2d=True)
        if sr != 48000:
            raise ValueError(f"Check {key} microphone rate")
        tracks.append(x.mean(axis=1))
    if len({len(track) for track in tracks}) != 1:
        raise ValueError(f"Check {pad} microphone alignment")
    wave = signal.resample_poly(np.array(tracks), 147, 160, axis=1)
    front = abs(wave[0])
    start = max(0, np.flatnonzero(front > .04*np.max(front))[0] - round(.0008*RATE))
    wave = wave[:, start:start+MAXLEN]
    main, other = wave[:2]
    if pad == "Kick":
        # Protect the close low cycles. Use the other microphones for
        # beater and snare-wire sound above the bass notes.
        y = filtered(main, 39, "highpass")
        y += .72*filtered(other, 165, "highpass") + 1.4*filtered(wave[2], 190, "highpass")
        beater = filtered(main+.65*wave[2], 1320, "highpass")
        # A little stick definition above the sustained low string. Only
        # the initial beater contact needs the parallel microphone.
        edge = np.exp(-np.arange(len(y))/(RATE*.022))
        boost = min(12., .093*rms(y[:2600])/rms((beater*edge)[:2600]))
        y += beater*(.58+boost*edge)
    elif pad in ("Rim", "Snare"):
        room = filtered(wave[2], 210, "highpass")
        y = main + .48*other + (.22 if pad == "Rim" else .46)*room
        y = filtered(y, 145 if pad == "Rim" else 118, "highpass")
    else:
        y = filtered(main+.37*other, 1130 if pad == "Hat" else 735, "highpass")
    return y


def room_voice(pool, kit, pad, layer, rr):
    """Each pad has three different performances at each dynamic."""
    pool.trace.clear()
    tap = pool.tap
    i = rr + 1
    if kit == "livesticks":
        return finish(live_sticks(pool, pad, layer, rr), kit, pad, layer, rr)
    if kit == "brushroom":
        if pad == "Kick":
            # A lightly struck head, with the top of the room microphone
            # carrying the beater. Leave the long low note to the upright.
            v = 1 + layer
            y = tap(f"kickmic.kick.{v}.{i}", hp=46, tail=.062)
            y += .29*tap(f"mid.kick.{v}.{i}", hp=260, lp=4800, tail=.044, ms=1.6)
        elif pad == "Snare":
            # Keep the head under the wire. The center mic comes forward
            # on a firmer backbeat. The soft stroke leaves a longer swish.
            y = tap(f"brush.btm.{layer}.{i}", hp=380, lp=10400, tail=.080)
            y += (.61 if layer else .44)*tap(f"brush.top.{layer}.{i}", hp=169, lp=5900, tail=.065)
            y += (.245 if layer else .115)*tap(f"center.{layer}.{i}", hp=134, lp=2800, tail=.062)
            flutter = tap(f"flutter.{i}", hp=1050, lp=9050)
            t = np.arange(MAXLEN)/RATE
            y *= 1.-.48*np.exp(-t/.010)
            y += (.32 if layer else .39)*flutter*np.minimum(1., t/.018)*np.exp(-t/.198)
        elif pad in ("Edge", "Sweep"):
            # A short edge tap leaves room between the strokes of a roll.
            # On the backbeat the other hand stirs the head under the dig.
            edge = pad == "Edge"
            stroke = "edge" if edge else "dig"
            y = tap(f"{stroke}.top.{layer}.{i}", hp=174, lp=6800, tail=.118)
            y += (.40 if edge else .52)*tap(f"{stroke}.btm.{layer}.{i}", hp=560, lp=9700, tail=.112)
            brush = tap(f"sweep.{layer}.{i}", hp=670, lp=8700)
            brush *= .17 / rms(brush[:round(.32*RATE)])
            t = np.arange(MAXLEN)/RATE
            y *= 1.-.45*np.exp(-t/.009)
            y += (.13 if edge else .38)*brush*np.minimum(1., t/.03)*np.exp(-t/(.115 if edge else .28))
            return finish(y, kit, "Snare", layer, rr) * (.86 if edge else .96)
        elif pad == "Hat":
            y = tap(f"brush.closed.{layer}.{i}", hp=1400, lp=15400, tail=.135)
        else:
            y = tap(f"brush.quarter.{layer}.{i}", hp=1450, lp=13800, tail=.34)
            y += .26*tap(f"brush.closed.{layer}.{i}", hp=2050, tail=.034)
    else:
        # Shorten the low cycles, then put the beater and side stick in
        # the gap between the low strings and the hat.
        if pad == "Kick":
            v = 3 + layer
            y = tap(f"kickmic.kick.{v}.{i}", .95, hp=52, tail=.046, punch=.68)
            y += .45*tap(f"mid.kick.{v}.{i}", 1.5, hp=375, tail=.034, punch=.5)
            y = np.tanh(1.72*y)
        elif pad == "Snare":
            y = tap(f"muted.{layer}.{i}", -1.1, hp=130, tail=.068)
            y += (.6 if layer else .43)*tap(f"crossstick.{layer}.{i}", -1.65,
                                             hp=480, lp=11500, ms=1.7+.54*rr, tail=.053)
            y = np.tanh(1.35*y)
        elif pad == "Hat":
            y = tap(f"mid.closed.{layer}.{i}", .75, hp=1710, tail=.058, punch=.36)
        else:
            y = tap(f"mid.half.{layer}.{i}", 1., hp=1170, lp=12800, tail=.24, punch=.6)
    return finish(y, kit, pad, layer, rr)


def finish(y, kit, pad, layer, rr):
    seconds = SECONDS[kit][PADS.index(pad)]
    y = y[:round(seconds * RATE)].copy()
    # Make the final onset click-free but keep a fast beater edge. The last
    # 24 ms receives a smooth taper regardless of the source's decay.
    y[:9] *= np.sin(np.linspace(0., np.pi/2, 9))**2
    tail = round(.024 * RATE)
    y[-tail:] *= np.cos(np.linspace(0., np.pi/2, tail))**2
    soft = .80 if kit == "brushroom" and pad == "Snare" else .957
    target = TARGET[kit][PADS.index(pad)] * (1. if layer else soft)
    # Match power between alternate takes. Compress only high outliers, so
    # sticks do not lurch in level when a particularly sharp attack is chosen.
    front = round(.08 * RATE)
    y *= target / rms(y[:front])
    if np.max(abs(y)) > .86:
        # Smooth knee above -6 dB. Two small trims avoid a second hard clip.
        for _ in range(2):
            y = np.sign(y) * (np.minimum(abs(y), .5) + .37 * np.tanh(np.maximum(abs(y)-.5, 0.)/.37))
            y *= min(target / rms(y[:front]), .93 / np.max(abs(y)))
    if abs(rms(y[:front]) - target) > .017 or not np.isfinite(y).all() or np.max(abs(y)) > .94:
        raise ValueError(f"Recheck {kit} {pad} layer {layer} take {rr}")
    return y


def build(cache, dest, credits, *, sources=SOURCES, kits=KIT_NAMES, pads=PADS, voice=design, folder="kits"):
    entries = {**sources["samples"], **sources["notices"]}
    with ThreadPoolExecutor(4) as pool:
        files = dict(pool.map(lambda item: obtain(item, cache, sources), entries.items()))
    strikes = Strikes(files, sources.get("sticks"))
    index, trace = {}, {}
    def put(name, data, metadata=True):
        entry = ZipInfo(name)
        entry.create_system = 3
        entry.external_attr = 0o644 << 16
        if metadata:
            entry.compress_type = ZIP_DEFLATED
        z.writestr(entry, data)

    dest.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(dest, 'w') as z:
        for kit in kits:
            extras = {"brushroom": ("Edge", "Sweep"), "livesticks": ("Rim",)}
            for pad in (*pads, *extras.get(kit, ())):
                group = kit + pad
                rows = index[group] = []
                for layer in range(2):
                    for rr in range(3):
                        name = f"{folder}/{group}/{3*layer+rr}.flac"
                        y = voice(strikes, kit, pad, layer, rr)
                        out = BytesIO()
                        sf.write(out, y, RATE, format="FLAC", subtype="PCM_16")
                        put(name, out.getvalue(), False)
                        rows.append([0, layer, name])
                        trace[name] = strikes.trace.copy()
        unused = set(sources["samples"]) - strikes.used
        if unused:
            raise ValueError(f"Unused source recordings: {sorted(unused)}")
        put("index.json", json.dumps(index, separators=(",", ":")))
        put("sources.json", json.dumps(dict(**sources, outputs=trace), separators=(",", ":")))
        put(credits.name, credits.read_text(encoding="utf8").encode("utf8"))
        for key in sources["notices"]:
            put(key, files[key].read_bytes())
    print(f"Built {len(index)} voices from {len(strikes.used)} unique single-hit recordings")
    print(f"{dest} ({dest.stat().st_size:,} bytes, SHA256 {sha256(dest.read_bytes()).hexdigest()})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("build/studio-kit-samples"))
    parser.add_argument("--dest", type=Path)
    parser.add_argument("--credits", type=Path)
    parser.add_argument("--room", action="store_true", help="Build Brush room, Live sticks and Cross stick.")
    args = parser.parse_args()
    data = Path("sib_studio/data")
    if args.room:
        src = json.loads(INFO.with_name("room-kit-sources.json").read_bytes())
        build(args.cache, args.dest or data/"room-kits.zip", args.credits or data/"Room-Kits-credits.txt",
              sources=src, kits=("brushroom", "crossstick", "livesticks"), pads=PADS[:4], voice=room_voice, folder="room")
    else:
        build(args.cache, args.dest or data/"studio-kits.zip", args.credits or data/"Studio-Kits-credits.txt")
