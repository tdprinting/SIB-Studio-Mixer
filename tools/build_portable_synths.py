"""Capture SIB's five oscillator recipes using an installed Surge XT.

This is a developer tool. The phone and the desktop player need only the
generated FLACs. No preset, plug-in state or third-party sound bank is read.
"""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

import numpy as np
from scipy import signal
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sib_studio.core.beatgen import sounds as S

DEST = ROOT/"sib_studio/data/Studio-Synths-v1.zip"
RATE = 32000
CAPTURE = 48000
SECONDS = {"pad": 2.40, "lead": 1.52, "pluck": .54, "whine": 1.45, "bass": 1.48}


def recipe(name, soft):
    """Translate the normalized SIB envelope controls to VST units."""
    controls = dict(S.SURGE_DEFAULTS, **S.SURGE_RECIPES[name][1])
    # The installed VST reports LP 12 dB but still prints a bypassed saw.
    # Record its oscillators and envelope; apply the filter in prepare().
    controls["a_filter_1_type"] = "Off"
    for key in ("a_amp_eg_sustain", "a_filter_eg_sustain"):
        controls[key] *= 100.  # Surge reports numeric percent, not a 0..1 fraction
    controls["a_filter_1_feg_mod_amount"] *= 48.
    # One isolated root per stroke. Portamento belongs to connected keys at playback.
    controls["a_portamento"] = 0.
    if soft:
        controls["a_filter_1_cutoff"] *= .62
        controls["a_filter_1_feg_mod_amount"] *= .72
        controls["a_amp_eg_attack"] = controls["a_amp_eg_attack"]*1.12+.002
    return controls


def record(pl, name, key, velocity, tail):
    # Let the release finish before playing the next isolated note: a host
    # reset alone can leave a few blocks of the last voice in Surge.
    length = SECONDS[name]+.035
    msgs = [(bytes((0x90, key, velocity)), .05), (bytes((0x80, key, 0)), .05+length)]
    with S.quiet_native_stdout():
        x = pl(msgs, duration=.25+length+tail, sample_rate=CAPTURE, num_channels=2, reset=True)
    start = round(.05*CAPTURE)
    return signal.resample_poly(x.T[start:start+round(length*CAPTURE)], 2, 3, axis=0)


def prepare(x, name, key, controls):
    hz = 440*2**((key-69)/12)
    n = round(RATE*SECONDS[name])
    if name in ("whine", "bass"):
        x = x[:n].mean(axis=1, keepdims=True)
    else:
        # Spread quiet copies of the same attack. Preserve the stronger
        # center so the unison never cancels the note on a phone speaker.
        mid = x.mean(axis=1)
        amount = {"lead": .24, "pad": .22, "pluck": .12}[name]
        cents = {"lead": 6., "pad": 3.7, "pluck": 2.5}[name]
        stereo = np.column_stack([np.interp(np.arange(n)*2**(detune/1200.), np.arange(len(x)), mid)
                                  for detune in (-cents, cents)])
        x = .26*mid[:n, None]+(.74-amount)*x[:n]+amount*stereo

    def lowpass(cutoff):
        sos = signal.butter(2, min(.44*RATE, max(hz*1.1, cutoff)), fs=RATE, output="sos")
        return signal.sosfilt(sos, x, axis=0)

    base = controls["a_filter_1_cutoff"]
    modulation = controls["a_filter_1_feg_mod_amount"]
    if modulation:
        opened = lowpass(base*2**(modulation/12.))
        env = np.maximum(0., 1.-np.arange(n)/(RATE*controls["a_filter_eg_decay"]))**2
        x = lowpass(base)*(1.-env[:, None])+opened*env[:, None]
    else:
        x = lowpass(base)
    # Taper the first 1.5 ms, preserving the recipe's attack. The player
    # controls velocity gain independently of the filter and timbre layer.
    x[:48] *= np.sin(np.linspace(0., np.pi/2, 48))[:, None]**2
    ref = x[:round(RATE*.14)] if name == "pluck" else x[round(RATE*.15):round(RATE*.72)]
    peak = np.max(abs(x))
    if not np.isfinite(peak) or peak < .001:
        raise ValueError((name, key, "missing recording"))
    x *= min(.80/peak, .246/np.sqrt(np.mean(ref**2)))
    mono = x.mean(axis=1)
    spectrum = abs(np.fft.rfft(mono*np.hanning(len(mono)), n=4*RATE))
    if abs(spectrum.argmax()*.25-hz) > max(.6, .003*hz):
        raise ValueError((name, key, "off-pitch recording"))
    loop = 0
    if name == "pluck":
        x[-640:] *= np.linspace(1., 0., 640)[:, None]
    else:
        # The player crossfades the repeat after rate conversion.
        loop = round(round(hz*.78)*RATE/hz)
    buf = BytesIO()
    sf.write(buf, x, RATE, format="FLAC", subtype="PCM_16")
    return buf.getvalue(), loop


def main():
    pl = S._vst("Surge XT")
    pl.a_osc_1_retrigger = True
    index, loops, settings = {}, {}, {}
    with BytesIO() as out:
        with ZipFile(out, "w") as z:
            for name in S.SURGE_RECIPES:
                rows = index[name] = []
                for velocity in (54, 114):
                    controls = recipe(name, velocity == 54)
                    for key, value in controls.items():
                        S._set_param(pl, key, value)
                    settings[f"{name}-{velocity}"] = {k: str(getattr(pl, k)) for k in controls}
                    for key in range(24 if name == "bass" else 36, 97, 5):
                        x = record(pl, name, key, velocity, controls["a_amp_eg_release"])
                        data, loop = prepare(x, name, key, controls)
                        member = f"studio-synths/{name}/{key}-{velocity}.flac"
                        z.writestr(ZipInfo(member), data)
                        rows.append([key, velocity, member])
                        loops[member] = loop
                    print(name, velocity, out.tell(), flush=True)
            sources = dict(credit="SIB recipes performed with Surge XT by the Surge Synth Team.",
                           processing="SIB low-pass filter envelope, unison spread and velocity layers.",
                           sample_rate=RATE, capture_rate=CAPTURE, settings=settings)
            for key, data in (("index", index), ("loops", loops), ("sources", sources)):
                z.writestr(ZipInfo(key+".json"), json.dumps(data, separators=(",", ":")))
        if out.tell() > 40*1024*1024:
            raise ValueError("Oversized bank")
        DEST.write_bytes(out.getvalue())
        print(DEST, out.tell())


if __name__ == "__main__":
    main()
