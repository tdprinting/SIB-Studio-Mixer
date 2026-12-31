"""Make the Country steel-string bank from the official Meta Steel Guitar WAV archive."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
from scipy import signal
import soundfile as sf

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sib_studio.core import dsp

SOURCE = ("https://github.com/facebookincubator/Meta-open-sound/releases/download/"
          "meta-steel-guitar-v1.0.1/meta-open-sound-meta-steel-guitar-wav.zip")
DIGEST = "c48be95e9caf6eea324e6f60022b118b5097537765243b243dbd7af0a4952928"
STRINGS = {"LowE": 40, "A": 45, "D": 50, "G": 55, "B": 59, "HighE": 64}
FRETS = (0, 2, 5, 8, 11, 14)
RATE = 44100
CREDITS = f"""SIB Studio Mixer | Country steel-string acoustic

Meta Steel Guitar 1.0.1, Meta Creative Audio, CC0 1.0 Universal.
{SOURCE}
SIB selected six positions on each string at three strengths, aligned
their attacks, mixed to mono, filtered, levelled, faded and encoded
the individual notes as FLAC. See sources.json and CC0.txt.
"""


def note(data, string, pitch, velocity):
    x, sr = sf.read(BytesIO(data), dtype="float64", always_2d=True)
    if sr != 48000 or x.shape[1] != 2:
        raise ValueError("Expected stereo 48 kHz guitar recordings")
    # Keep the pick and the natural decay. Each sounding string has its
    # own damping envelope in the player. Remove rumble below that string.
    hz = 440*2**((pitch-69)/12)
    x = x[:int(3.65*sr)].mean(axis=1)
    hp = signal.butter(2, min(220., .60*hz), fs=sr, btype="highpass", output="sos")
    x = signal.sosfilt(hp, x)
    attack = abs(x[:sr//6])
    start = max(0, int(np.argmax(attack > .15*attack.max()))-int(.004*sr))
    x = signal.resample_poly(x[start:start+round(3.5*sr)], 147, 160)
    # The wound strings' quieter takes have a much stronger fundamental.
    # Leave the bright, hard strokes on B and high E alone.
    lift = (7.2, 5.5, 1.55)[velocity] if string < 3 else (5.2, 2.2, 0.)[velocity]
    x = signal.sosfilt(dsp.biquad_sos("peak", 320, RATE, .73, -1.6 if string < 4 else -.65), x)
    if lift:
        x = signal.sosfilt(dsp.biquad_sos("highshelf", 1830, RATE, .7, lift), x)
    n = round(.08*RATE)
    x[:n] *= 1+.07*np.linspace(1., 0., n)**2
    front, tail = round(.0015*RATE), round(.35*RATE)
    x[:front] *= np.linspace(0., 1., front)
    x[-tail:] *= np.cos(np.linspace(0., np.pi/2, tail))**2
    rms = np.std(x[round(.035*RATE):round(.255*RATE)])
    x *= min((.143, .163, .18)[velocity]/max(1e-8, rms), .89/np.max(abs(x)))
    if not np.isfinite(x).all() or np.max(abs(x)) < .15 or len(x) < 2*RATE:
        raise ValueError((pitch, velocity))
    out = BytesIO()
    sf.write(out, x, RATE, subtype="PCM_16", format="FLAC")
    return out.getvalue()


def build(source, dest):
    checksum = sha256()
    with source.open("rb") as stream:
        for block in iter(lambda: stream.read(2**20), b""):
            checksum.update(block)
    if checksum.hexdigest() != DIGEST:
        raise ValueError(f"Use the pinned WAV archive from {SOURCE}")
    index, outputs = {}, {}
    dest.parent.mkdir(parents=True, exist_ok=True)

    def put(name, content):
        item = ZipInfo(name)
        item.create_system = 3
        item.external_attr = 0o644 << 16
        if not name.endswith(".flac"):
            item.compress_type = ZIP_DEFLATED
        z.writestr(item, content)

    with ZipFile(source) as raw, ZipFile(dest, "w") as z:
        for i, (string, low) in enumerate(STRINGS.items()):
            group = index[f"steel_string_{i}"] = []
            for fret in FRETS:
                pitch = low+fret
                name = "C Cs D Ds E F Fs G Gs A As B".split()[pitch % 12]+str(pitch//12-1)
                for layer in range(3):
                    original = f"INSGuitarSteel_String{string}_Vel0{layer+1}_{name}_01.wav"
                    path = f"frets/{i}-{pitch}-{layer}.flac"
                    put(path, note(raw.read(original), i, pitch, layer))
                    group.append([pitch, layer, path])
                    outputs[path] = original
        put("index.json", json.dumps(index, separators=(",", ":")))
        put("sources.json", json.dumps(dict(url=SOURCE, sha256=DIGEST, license="CC0-1.0", outputs=outputs)))
        put("CC0.txt", raw.read("LICENSE"))
        put("Country-Strings-credits.txt", CREDITS)
    print(f"{len(outputs)} recorded notes, {dest.stat().st_size:,} bytes, SHA256 {sha256(dest.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help=SOURCE)
    parser.add_argument("--dest", type=Path, default=Path("sib_studio/data/country-strings.zip"))
    args = parser.parse_args()
    build(args.source, args.dest)
