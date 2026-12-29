"""Convert the three extracted FreePats SFZ releases in ASSETS to SIB's portable bank.

Run tools/build_accent_players.py ASSETS after extracting the named archives next
to their 7z files. See docs/ACCENT_PLAYERS.md for sources. No network required.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from zipfile import ZIP_STORED, ZipFile, ZipInfo

import numpy as np
import soundfile as sf
from scipy import signal


ROOT = Path(__file__).resolve().parents[1]
RATE = 24000
SOURCES = {
    "pickbass": ("picked", "PickedBassYR 20190930", "aa7650fc206a7ed83ecafa36a24572e1f4ea041938182b981bf111b99e1b8e85"),
    "handpan": ("hang", "Hang-D-minor 20220330", "dea56a898c88b838e37f92967fe0edfe41b1bd2aa16ed9a240e3f44efb525a5c"),
    "chimes": ("tubular-bells", "TubularBells 20241130", "222d0cd92320525d4e3baafccfb37aa194ff71d8501b7fb878d6910abb8a25ec"),
}


def takes(sfz):
    # These three instruments have one native dynamic and mapped pitch centres.
    key = None
    for line in sfz.read_text(encoding="utf-8-sig").splitlines():
        if match := re.search(r"\b(?:key|pitch_keycenter)=(\d+)", line):
            key = int(match[1])
        if line.strip().startswith("sample="):
            if key is None:
                raise ValueError("Missing key")
            yield key, sfz.parent / line.strip()[7:]


def tuning(audio, key, name):
    # A struck tube's perceived pitch isn't its lowest partial. Leave the
    # bell maker's inharmonic tuning intact. Use the steady part of the bass.
    if name == "chimes":
        return 0.
    f0 = 440 * 2 ** ((key-69)/12)
    body = audio[round(.09*RATE):round(.75*RATE)]
    spectrum = np.abs(np.fft.rfft(body*np.hanning(len(body)), 131072))
    estimates = []
    for harmonic in (1, 2, 3) if name == "pickbass" else (1, 2):
        centre = f0*harmonic*131072/RATE
        lo, hi = round(centre*.96), round(centre*1.04)
        peak = lo+int(np.argmax(spectrum[lo:hi]))
        cents = 1200*np.log2(peak/centre)
        if abs(cents) < 55 and spectrum[peak] > .08*spectrum.max():
            estimates.append(cents)
    return float(np.median(estimates)) if estimates else 0.


def prepare(path, name, key):
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    x = signal.sosfilt(signal.butter(2, 24 if name=="pickbass" else 80,
                                     fs=sr, btype="highpass", output="sos"), x)
    if sr != RATE:
        x = signal.resample_poly(x, RATE, sr)
    onset = np.flatnonzero(np.abs(x) > .045*np.max(np.abs(x)))[0]
    x = x[max(0,onset-48):][:int(RATE*(3.3 if name=="pickbass" else 2.7))]
    cents = tuning(x, key, name)
    if abs(cents) >= 2:
        x = signal.resample(x, round(len(x)*2**(cents/1200)))
    x[:24] *= np.linspace(0,1,24)
    x[-1440:] *= np.linspace(1,0,1440)**2
    # Loudness using the body of the note. Cap each strike separately to
    # retain the different stick and finger attacks on successive hits.
    body = x[:round(.32*RATE)]
    target = {"pickbass": .19, "chimes": .105, "handpan": .13}[name]
    x *= min(.89/np.max(abs(x)), target/np.sqrt(np.mean(body*body)))
    output = io.BytesIO()
    sf.write(output, x, RATE, format="FLAC", subtype="PCM_16")
    return output.getvalue(), round(cents, 2)


def build(folder, dest):
    index, provenance = {}, {}
    with ZipFile(dest, "w", compression=ZIP_STORED) as bank:
        for name, (alias, title, digest) in SOURCES.items():
            if sha256((folder/(alias+".7z")).read_bytes()).hexdigest() != digest:
                raise ValueError("Unexpected source archive for "+name)
            sfz, = folder.rglob(title+".sfz")
            layers = {}
            index[name] = []
            for key, path in takes(sfz):
                rr = layers.get(key, 0)
                if rr >= 3:
                    continue
                layers[key] = rr+1
                out = f"accents/{name}/{key}-{rr}.flac"
                data, cents = prepare(path, name, key)
                bank.writestr(ZipInfo(out), data)
                index[name].append([key, 0, out])
                provenance[out] = [title, path.name, cents]
            print(name, len(index[name]), "takes", min(layers), max(layers))
        bank.writestr(ZipInfo("index.json"), json.dumps(index))
        bank.writestr(ZipInfo("sources.json"), json.dumps(provenance))
        bank.writestr(ZipInfo("ACCENT_PLAYERS.md"), (ROOT/"docs/ACCENT_PLAYERS.md").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--dest", type=Path, default=ROOT/"sib_studio/data/accent-players.zip")
    args = parser.parse_args()
    build(args.folder, args.dest)
