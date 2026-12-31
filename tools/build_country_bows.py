"""Build SIB's short solo violin strokes from the pinned VSCO 2 CE recordings."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
from scipy import signal
import soundfile as sf

if __package__:
    from .build_studio_kits import obtain
else:
    from build_studio_kits import obtain

MANIFEST = Path(__file__).with_name("country-bow-sources.json")
RATE = 44100
CREDITS = """SIB Studio Mixer | Short fiddle bows

Solo violin, spiccato, from Versilian Studios' VSCO 2 Community Edition.
https://github.com/sgossner/VSCO-2-CE
Creative Commons Zero 1.0 Universal. See CC0.txt.
SIB aligned the starts, narrowed the stereo image, filtered and levelled
each take, shortened the room tails and encoded the individual notes as FLAC.
"""


def stroke(path, layer):
    x, sr = sf.read(path, dtype="float64", always_2d=True)
    if sr != RATE or x.shape[1] != 2:
        raise ValueError(path)
    x = signal.sosfilt(signal.butter(2, 115., "highpass", fs=sr, output="sos"), x, axis=0)
    # Keep a solo fiddle near the centre, including on notes where the
    # two microphones have very different phase at the fundamental.
    mid = x.mean(axis=1, keepdims=True)
    x = mid+.35*(x-mid)
    hop = sr//100
    energy = np.sqrt(np.mean(x[:len(x)//hop*hop].reshape(-1, hop*2)**2, axis=1))
    start = max(0, int(np.argmax(energy > .25*max(energy)))-1)*hop
    x = x[start:start+round(.49*sr)].copy()
    head, end = round(.002*sr), round(.115*sr)
    x[:head] *= np.linspace(0., 1., head)[:, None]
    x[-end:] *= np.cos(np.linspace(0., np.pi/2, end))[:, None]**2
    level = np.sqrt(np.mean(x[:round(.15*sr)]**2))
    x *= min((.145 if layer else .128)/level, .89/np.max(abs(x)))
    if not np.isfinite(x).all() or len(x) < .32*sr or np.max(abs(x)) < .2:
        raise ValueError(f"Check the level of {path}")
    out = BytesIO()
    sf.write(out, x, sr, subtype="PCM_16", format="FLAC")
    return out.getvalue()


def build(cache, dest):
    sources = json.loads(MANIFEST.read_bytes())
    entries = {**sources["notices"], **sources["samples"]}
    with ThreadPoolExecutor(4) as pool:
        files = dict(pool.map(lambda entry: obtain(entry, cache, sources), entries.items()))
    index, outputs = [], {}
    dest.parent.mkdir(exist_ok=True, parents=True)

    def put(name, content, compressed=True):
        item = ZipInfo(name)
        item.create_system = 3
        item.external_attr = 0o644 << 16
        if compressed:
            item.compress_type = ZIP_DEFLATED
        z.writestr(item, content)

    with ZipFile(dest, "w") as z:
        for name in sources["samples"]:
            note, layer, rr = name.split(".")
            # VSCO's spiccato filenames use C3 for middle C.
            pitch = (int(note[1:])+2)*12 + {"G": 7, "A": 9, "C": 0, "E": 4}[note[0]]
            member = f"bows/{pitch}-{layer}-{rr}.flac"
            put(member, stroke(files[name], int(layer)), False)
            index.append([pitch, int(layer), member])
            outputs[member] = name
        put("index.json", json.dumps({"fiddle_short": index}, separators=(",", ":")))
        put("sources.json", json.dumps(dict(**sources, outputs=outputs), separators=(",", ":")))
        put("Country-Bows-credits.txt", CREDITS)
        for name in sources["notices"]:
            put(name, files[name].read_bytes())
    print(f"{len(index)} violin strokes, {dest.stat().st_size:,} bytes, SHA256 {sha256(dest.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("build/country-bow-samples"))
    parser.add_argument("--dest", type=Path, default=Path("sib_studio/data/country-bows.zip"))
    args = parser.parse_args()
    build(args.cache, args.dest)
