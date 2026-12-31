"""Build the optional Country upright from individual CC0 Meatbass plucks."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import urllib.request
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
from scipy import signal
import soundfile as sf


RATE = 44100
REV = 'ac9e859564bda286ab5ec672d00ff1aa2fef2895'
SOURCE = f"https://github.com/sfzinstruments/karoryfer.meatbass/tree/{REV}"
BASE = f"https://raw.githubusercontent.com/sfzinstruments/karoryfer.meatbass/{REV}/"
NOTICE = f"""SIB Studio Mixer · Country upright
Isolated pizzicato recordings from Meatbass, Karoryfer Samples
Drogomir Smolken played the 1958 Otto Rubner double bass.
Recorded by Ludwik Zamenhof. Released under CC0 1.0 Universal.
{SOURCE}
https://creativecommons.org/publicdomain/zero/1.0/

SIB selected individual plucks, adjusted pitch and dynamics, filtered
low rumble, faded the tails and encoded each recording as mono FLAC.
See sources.json for each sample and CC0.txt for the original notice.
"""


def pluck(source, key, level, cents):
    x, sr = sf.read(BytesIO(source))
    if sr != RATE or x.ndim != 1 or len(x) < sr or not np.isfinite(x).all():
        raise ValueError("Expected a single 44.1 kHz pizzicato note")
    # Preserve the finger leaving the string. Settle the pitch of the body,
    # retaining the small natural fall in pitch after the initial attack.
    length = round(sr * (3.15 if key <= 36 else 2.35 if key <= 48 else 1.7))
    x = x[:length+round(.2*sr)]
    if cents:
        x = signal.resample(x, round(len(x)*2.**(-cents/1200.)))
    corner = min(27., 13.*2**((key-21)/16.))
    x = signal.sosfilt(signal.butter(2, corner, "highpass", fs=sr, output="sos"), x)
    x = x[:length]
    # A very low C can disappear on a small speaker, particularly behind
    # the kick. Bring up the recorded string tone above the fundamental.
    if key <= 38:
        highs = signal.sosfilt(signal.butter(1, 280, "highpass", fs=sr, output="sos"), x)
        x += highs*(.47 if key >= 32 else .76)
    start = round(sr*.001)
    x[:start] *= np.linspace(0, 1, start)
    fade = round(sr*.27)
    x[-fade:] *= np.linspace(1., 0., fade)**2
    # Match the body and attack together. Performance velocity supplies
    # most of the volume difference between the recorded dynamics.
    early = np.mean(x[:round(sr*.12)]**2)
    body = np.mean(x[round(sr*.12):round(sr*.47)]**2)
    target = (.114, .119, .124)[level]
    x *= min(.81/max(abs(x)), target/np.sqrt(.57*early + .43*body))
    out = BytesIO()
    sf.write(out, x, sr, format="FLAC", subtype="PCM_16")
    return out.getvalue()


def build(cache, dest):
    manifest = json.loads(Path(__file__).with_name("country-upright-sources.json").read_text(encoding="utf8"))
    cache.mkdir(exist_ok=True, parents=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    index, outputs = [], {}

    def source(path, digest):
        file = cache / Path(path).name
        if file.is_file():
            data = file.read_bytes()
        else:
            with urllib.request.urlopen(BASE+path, timeout=45) as r:
                data = r.read()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected source {path}")
        if not file.is_file():
            file.write_bytes(data)
        return data

    def put(name, content):
        item = ZipInfo(name)
        item.create_system = 3
        item.external_attr = 0o644 << 16
        if not name.endswith(".flac"):
            item.compress_type = ZIP_DEFLATED
        z.writestr(item, content)

    license_text = source("LICENSE", manifest["license_sha256"])
    if b"CC0 1.0 Universal" not in license_text:
        raise ValueError("Expected CC0 license")
    # Assemble off disk so a failed download leaves the installed bank intact.
    bank = BytesIO()
    with ZipFile(bank, "w") as z:
        for key, level, take, cents, original, digest in manifest["notes"]:
            name = f"plucks/{key}-{level}-{take}.flac"
            path = f"Samples/pizz/{original}"
            put(name, pluck(source(path, digest), key, level, cents))
            outputs[name] = dict(path=path, sha256=digest, cents=cents)
            index.append([key, level, name])
        put("index.json", json.dumps({"upright_pluck": index}, separators=(",", ":")))
        put("sources.json", json.dumps(dict(url=SOURCE, license="CC0-1.0", outputs=outputs)))
        put("CC0.txt", license_text)
        put("Country-Upright-credits.txt", NOTICE)
    if len(outputs) != 105 or len(index) != len(outputs):
        raise ValueError("Expected 105 distinct upright plucks")
    dest.write_bytes(bank.getbuffer())
    print(f"{len(index)} plucks, {dest.stat().st_size:,} bytes, SHA256 {sha256(dest.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("build/country-upright"))
    parser.add_argument("--dest", type=Path, default=Path("sib_studio/data/country-upright.zip"))
    args = parser.parse_args()
    build(args.cache, args.dest)
