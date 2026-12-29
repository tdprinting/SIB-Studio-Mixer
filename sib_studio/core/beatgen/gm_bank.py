"""Offline MuseScore General player. All times in the public API are seconds.

Native: read individual Ogg streams from the installed ZIP. Mobile: put the
small ZIP returned to engine by split_packs() in the same location, and call
set_reader(_read) after installing the worker's file-to-pack map. The renderer
has no synth, plugin, filesystem cache or network service to initialize.
"""
from __future__ import annotations

from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
import json
import math
from pathlib import Path
from threading import RLock
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

import numpy as np
from scipy import signal
import soundfile as sf


BANK = Path(__file__).resolve().parents[2] / "data" / "MuseScore-General.zip"
LICENSE = BANK.with_name("MuseScore-General-License.md")
CREDITS = BANK.with_name("MuseScore-General-credits.txt")
_NOTICES = (LICENSE.name, CREDITS.name)
_BLOCK = 16384
_CACHE_LIMIT = 8 * 1024 * 1024


def split_packs(engine, pack_dir):
    """Write mobile GM metadata into an open engine ZipFile; return samples.json entries.

    Example: packs.update(gm_bank.split_packs(engine, OUT / "packs")).
    Both the small bank and each independently distributable group include
    the original license. The public credits file also includes it in full.
    """
    pack_dir = Path(pack_dir)
    pack_dir.mkdir(parents=True, exist_ok=True)
    groups = defaultdict(list)
    with ZipFile(BANK) as src:
        files = json.loads(src.read("packs.json"))
        for file, key in files.items():
            if not key.startswith("gm-") or not key.replace("-", "").isalnum():
                raise ValueError(f"Invalid GM group: {key}")
            groups[key].append(file)
        notices = {name: src.read(name) for name in _NOTICES}
        for name, data in notices.items():
            (pack_dir.parent / name).write_bytes(data)
            engine.writestr("sib_studio/data/"+name, data)
        small = BytesIO()
        with ZipFile(small, "w", ZIP_DEFLATED) as index:
            for name in src.namelist():
                if name not in files:
                    index.writestr(name, src.read(name))
        engine.writestr("sib_studio/data/"+BANK.name, small.getvalue())
        for key, members in groups.items():
            with ZipFile(pack_dir / (key+".zip"), "w") as pack:
                for name, data in notices.items():
                    pack.writestr(name, data, compress_type=ZIP_DEFLATED)
                for file in members:
                    pack.writestr(file, src.read(file))
    return files


def _names():
    try:
        with ZipFile(BANK) as z:
            index = json.loads(z.read("index.json"))
        if index["version"] == 1:
            names = index["names"]
            return ({i: names[f"0-{i}"] for i in range(128)},
                    {i: names[f"128-{i}"] for i in (0, 8, 16, 24, 25)})
    except (OSError, BadZipFile, KeyError, ValueError):
        pass
    return {}, {}


GM_NAMES, KIT_NAMES = _names()
_reader = None
_archive = None
_cache = OrderedDict()
_lock = RLock()
_cache_bytes = 0


def installed():
    return bool(GM_NAMES and KIT_NAMES)


def preset_name(bank, preset):
    return {0: GM_NAMES, 128: KIT_NAMES}.get(bank, {}).get(preset)


def available(bank=0, preset=0):
    return preset_name(bank, preset) is not None


def _local(file):
    # Keep only the ZIP directory open between auditions. In Pyodide this
    # is the tiny metadata ZIP; the worker owns the actual sample packs.
    global _archive
    with _lock:
        if _archive is None:
            _archive = ZipFile(BANK)
        return _archive.read(file)


@dataclass(frozen=True)
class _Zone:
    low: int
    high: int
    soft: int
    loud: int
    sample: int
    rate: int
    root: int
    tune: int
    loop: int
    end: int
    velocity: int
    generators: dict
    mods: list


@lru_cache(maxsize=6)
def _zones(bank, preset):
    if not available(bank, preset):
        raise ValueError(f"Unavailable MuseScore General bank/program {bank}:{preset}")
    rows = json.loads(_local(f"{bank}-{preset}.json"))
    return tuple(_Zone(*row[:-2], {int(k): v for k, v in row[-2].items()}, row[-1]) for row in rows)


def _select(zones, key, velocity, drums):
    match = [z for z in zones if z.low <= key <= z.high and z.soft <= velocity <= z.loud]
    if match:
        return match
    if drums:
        # The original TR-808 omits a few GM percussion keys.
        return [z for z in _zones(128, 0) if z.low <= key <= z.high and z.soft <= velocity <= z.loud]
    # Preserve the requested pitch just outside the instrument's recorded
    # range. For very soft pianos the first recorded layer begins at 3.
    def distance(z):
        return max(z.low-key, key-z.high, 0), max(z.soft-velocity, velocity-z.loud, 0)
    closest = min(map(distance, zones))
    return [z for z in zones if distance(z) == closest]


def clear_cache():
    """Release the ZIP, PCM and parsed zones, retaining the installed pack reader."""
    global _archive, _cache_bytes
    with _lock:
        if _archive is not None:
            _archive.close()
            _archive = None
        _cache.clear()
        _cache_bytes = 0
        _zones.cache_clear()


def set_reader(reader=None):
    """Supply a worker reader(file) -> bytes. None restores native ZIP access."""
    global _reader
    with _lock:
        _reader = reader
        clear_cache()


@lru_cache(maxsize=64)
def _antialias(bucket):
    return signal.butter(6, .94 / 2**(bucket/12), output="sos").astype(np.float32)


def _sample(zone, step):
    """Cache by source and anti-alias cutoff. Never cache a song-length voice."""
    global _cache_bytes
    bucket = max(0, math.ceil(12*math.log2(step)))
    key = zone.sample, zone.loop, zone.end, bucket
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
        read = _reader if _reader is not None else _local
        data = read(f"gm/{zone.sample}.ogg")
        x, _ = sf.read(BytesIO(data), dtype="float32")
        if x.ndim != 1 or len(x) < 2:
            raise ValueError(f"Invalid MuseScore General recording {zone.sample}")
        if bucket:
            x = signal.sosfilt(_antialias(bucket), x)
        a, b = zone.loop, zone.end
        if 0 < a < b <= len(x):
            # Match the last few decoded frames to the original pre-loop
            # waveform without shortening the loop (which would detune it).
            n = min(a, (b-a)//4, round(.001*zone.rate))
            if n >= 2:
                w = np.linspace(0., 1., n, dtype=np.float32)
                x[b-n:b] += w*(x[a-n:a]-x[b-n:b])
        x.flags.writeable = False
        if x.nbytes <= _CACHE_LIMIT:
            while _cache and _cache_bytes + x.nbytes > _CACHE_LIMIT:
                _cache_bytes -= _cache.popitem(last=False)[1].nbytes
            _cache[key] = x
            _cache_bytes += x.nbytes
        return x


def _control(src, note, velocity):
    """SF2 linear, concave and convex note-on sources used by this bank."""
    if not src:
        return 1.
    value = (note if src & 127 == 3 else velocity) / 127.
    if src & 256:
        value = 1. - value
    if src & 512:
        value = 2.*value - 1.
    curve = src >> 10
    if not curve:
        return value
    def concave(x):
        return min(1., -math.log10(max(1.e-6, 1.-x))/2.4)
    x = abs(value)
    return math.copysign(concave(x) if curve == 1 else 1.-concave(1.-x), value)


def _settings(zone, note, velocity):
    g = zone.generators.copy()
    for src, dst, value, aux in zone.mods:
        g[dst] = g.get(dst, 0) + value*_control(src, note, velocity)*_control(aux, note, velocity)
    return g


def _seconds(tc):
    return 2.**(min(8000, max(-12000, tc))/1200.)


def _envelope(g, key, base=33):
    """Timecents to seconds, with keyboard tracking on hold and decay."""
    delay = 0. if g[base] <= -12000 else _seconds(g[base])
    attack = _seconds(g[base+1])
    hold = _seconds(g[base+2] + (60-key)*g.get(base+6, 0))
    decay = _seconds(g[base+3] + (60-key)*g.get(base+7, 0))
    sustain = max(0, min(1000, g.get(base+4, 0)))
    release = max(.008, _seconds(g[base+5]))
    return delay, attack, hold, decay, sustain, release


def _shape(t, gate, env, modulation=False):
    delay, attack, hold, decay, sustain, release = env
    elapsed = np.minimum(t, gate) - delay
    rise = np.clip(elapsed/attack, 0., 1.)
    fall = np.maximum((elapsed-attack-hold)/decay, 0.)
    tail = np.maximum(t-gate, 0.)/release
    if modulation:
        return rise*(1.-np.minimum(fall, sustain*.001))*np.maximum(0., 1.-tail)
    # Volume envelope decay and release are linear in dB, including a
    # note-off during the attack. Sustain is attenuation in centibels.
    return rise*np.exp(-math.log(10.)*(np.minimum(fall*4.8, sustain*.005)+4.8*tail))


def _lfo(t, delay, freq):
    phase = np.maximum(0., t-_seconds(delay)) * (8.176*2.**(freq/1200.))
    return 1.-4.*np.abs((phase+.25) % 1.-.5)


def _interpolate(x, pos, a, b):
    """Linear interpolation, allowing the right neighbour to wrap the loop."""
    if b:
        wrap = pos >= b
        pos[wrap] = a + (pos[wrap]-a) % (b-a)
    i = pos.astype(np.intp)
    f = (pos-i).astype(np.float32)
    j = i + 1
    if b:
        j[j == b] = a
    left = x[i]
    return left + f*(x[j]-left)


def _filter(x, sr, cents, resonance, state):
    """Low-pass on a short control interval; carry input/output across changes."""
    fc = min(sr*.465, 8.176*2.**(max(1500, min(13500, cents))/1200.))
    w = 2.*math.pi*fc/sr
    q = .7071 * 10**(max(0., min(120., resonance))/200.)
    alpha = math.sin(w)/(2.*q)
    k = (1.-math.cos(w))*.5/(1.+alpha)
    a1, a2 = -2.*math.cos(w)/(1.+alpha), (1.-alpha)/(1.+alpha)
    x1, x2, y1, y2 = state
    zi = [2*k*x1 + k*x2 - a1*y1 - a2*y2, k*x1 - a2*y1]
    y, _ = signal.lfilter([k, 2*k, k], [1., a1, a2], x, zi=zi)
    return y, (x[-1], x[-2] if len(x)>1 else x1, y[-1], y[-2] if len(y)>1 else y1)


def _voice(out, starts, key, velocity, gate, choke, sr, zone):
    g = _settings(zone, key, velocity)
    cents = (key-zone.root)*g[56] + zone.tune + g.get(52, 0)
    step = zone.rate/sr * 2.**(cents/1200.)
    x = _sample(zone, step)
    first = min(len(x)-2, max(0, round(g[0])))
    last = min(len(x), len(x)+g[1])
    a, b = zone.loop, zone.end
    if not first <= a < b <= last:
        a = b = 0
    amp = _envelope(g, key)
    mod = _envelope(g, key, 25)
    frames = min(len(out)-min(starts), math.ceil((gate+amp[-1])*sr))
    if choke is not None:
        frames = min(frames, choke+round(.005*sr))
    # SF2 initial attenuation follows the legacy EMU 0.4 scale. The
    # instrument's velocity attenuator is a separate concave modulator.
    gain = .57 * 10.**(-max(0., g.get(48, 0))*.002)
    gain *= (velocity/127.)**(zone.velocity/480.)
    pan = min(1., max(0., .5+g.get(17, 0)*.001))
    levels = np.array([gain*math.cos(math.pi*.5*pan), gain*math.sin(math.pi*.5*pan)], np.float32)
    pitch_mod = any(g.get(k) for k in (5, 6, 7))
    cutoff = g[8]
    filtering = cutoff + min(0, g.get(11, 0)) - abs(g.get(10, 0)) < 13500
    state = (0., 0., 0., 0.)
    cursor = first
    for at in range(0, frames, _BLOCK):
        index = np.arange(at, min(at+_BLOCK, frames), dtype=np.float64)
        t = index/sr
        me = _shape(t, gate, mod, True) if g.get(7) or g.get(11) else 0.
        lfo = _lfo(t, g[21], g.get(22, 0)) if g.get(5) or g.get(10) or g.get(13) else 0.
        if pitch_mod:
            delta = g.get(5, 0)*lfo + g.get(7, 0)*me
            if g.get(6):
                delta = delta + g[6]*_lfo(t, g[23], g.get(24, 0))
            advance = step*np.exp2(delta/1200.)
            pos = cursor + np.cumsum(advance) - advance
            cursor = pos[-1]+advance[-1]
        else:
            pos = first + step*index
        hit_end = not b and pos[-1] >= last-1
        if hit_end:
            count = np.searchsorted(pos, last-1)
            if not count:
                break
            pos, t = pos[:count], t[:count]
        y = _interpolate(x, pos, a, b)
        if filtering:
            dynamic = g.get(11) or g.get(10)
            hop = max(1, sr//50) if dynamic else len(y)
            for i in range(0, len(y), hop):
                fc = cutoff
                if g.get(11):
                    fc += g[11]*me[min(i+hop//2, len(t)-1)]
                if g.get(10):
                    fc += g[10]*lfo[i]
                y[i:i+hop], state = _filter(y[i:i+hop], sr, fc, g.get(9, 0), state)
        y *= _shape(t, gate, amp)
        if g.get(13):
            y *= np.exp(-math.log(10.)*.005*g[13]*lfo[:len(t)])
        if hit_end:
            frames = at+len(t)
        stereo = y[:, None] * levels
        for start in starts:
            stop = min(frames, len(out)-start)
            if at >= stop:
                continue
            src = stereo[:stop-at]
            if stop-at < len(src) + sr*.005:
                fade = np.minimum(1., (stop-1-index[:len(src)]) / (.005*sr))
                src = src * fade[:, None]
            out[start+at:start+at+len(src)] += src
        if hit_end:
            break


def render(events, total_s, sr, bank=0, preset=0, drums=False, tail_s=2.5):
    """(start_s, MIDI note, velocity, duration_s) events -> stereo float32.

    Zones and samples are loaded only for the selected instrument and keys.
    Independent note gates allow overlapping notes and drum rolls; a later
    hit in an exclusive group (e.g. the hi-hat pedal) chokes the earlier one.
    """
    if sr <= 0 or total_s < 0 or tail_s < 0:
        raise ValueError("Invalid GM playback rate or duration")
    bank = 128 if drums else bank
    zones = _zones(bank, preset)
    out = np.zeros((int((total_s+tail_s)*sr), 2), np.float32)
    # A repeated note has identical DSP until its gate or choke changes.
    # Mix each block into all such positions before computing the next one.
    # Grouping by key also avoids repeatedly evicting long piano recordings.
    later, choices = {}, {}
    for t, note, v, duration in sorted(events, key=lambda e: e[0], reverse=True):
        start = int(max(0., t)*sr)
        if start >= len(out) or not 0 <= note <= 127:
            continue
        key, velocity = int(note), max(1, min(127, int(v)))
        pair = key, velocity
        if pair not in choices:
            choices[pair] = [(z, defaultdict(list)) for z in _select(zones, key, velocity, bank == 128)]
        selected = choices[pair]
        for z, hits in selected:
            end = later.get(z.generators.get(57))
            choke = None if end is None else end-start
            hits[max(.02, duration), choke].append(start)
        for z, _ in selected:
            if z.generators.get(57):
                later[z.generators[57]] = start
    for (key, velocity), selected in choices.items():
        for zone, hits in selected:
            for (gate, choke), starts in hits.items():
                _voice(out, starts, key, velocity, gate, choke, sr, zone)
    return out
