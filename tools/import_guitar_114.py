"""Append the 1.14 hollowbody samples to a 1.13 bank from the repository root."""
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.request import urlopen
from zipfile import ZipFile, ZipInfo

import numpy as np
from scipy import signal
import soundfile as sf

from build_session_bank import CACHE, DEST, RATE


SOURCE = "sfzinstruments/karoryfer.black-and-green-guitars"
REVISION = "b3b3249d37dc977a1a297bd2dc053e6d9b6b805c"
# Hash the original WAVs concatenated in selection order before decoding.
DIGEST = "a49e95b3e24aa0c6577d9e92d6227e4fc2db3dedac6b203271ca274d6e8620dd"
SECONDS = {"twang": 4.2, "twang_soft": 3.8, "twang_short": .65,
           "twang_hammer": 3.2, "twang_release": .34}


def selections():
    groups = {name: [] for name in SECONDS}
    for key in range(40, 86, 3):
        # Upstream uses written guitar pitch, one octave above concert pitch.
        note = "c db d eb e f gb g ab a bb b".split()[key % 12] + str(key // 12)
        for group, stem, layer, repeats in (
            ("twang", f"ord/twang_{note}_mf", 0, 4 if key <= 76 else 2),
            ("twang", f"ord/twang_{note}_f", 1, 4 if key <= 76 else 2),
            ("twang_soft", f"ord/twang_{note}_p", 0, 2),
            ("twang_short", f"stac/staccato_{note}", 0, 4),
            ("twang_hammer", f"hammer/hammer_{note}", 0, 2),
            ("twang_release", f"rel/release_{note}", 0, 2),
        ):
            groups[group].extend([f"Samples/green/{stem}_rr{i}.wav", key, layer]
                                 for i in range(1, repeats + 1))
    return groups


def fetch(path):
    file = CACHE / "extras" / REVISION / path
    if file.exists():
        return file
    file.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://raw.githubusercontent.com/{SOURCE}/{REVISION}/{path}"
    for attempt in range(4):
        try:
            with urlopen(url, timeout=45) as response:
                data = response.read()
            file.write_bytes(data)
            return file
        except OSError:
            if attempt == 3:
                raise
            sleep(2**attempt)


def tune(x, key, short):
    # The staccato pitches are clear only at the front of each note.
    y = x[:round(.17 * RATE)] if short else x[round(.04 * RATE):round(.44 * RATE)]
    n = 131072
    spectrum = np.abs(np.fft.rfft(y * np.hanning(len(y)), n))
    ratios = 2 ** (np.arange(-35, 36) / 1200)
    bins = 440 * 2 ** ((key - 69) / 12) * n / RATE * np.arange(1, 6)[:, None] * ratios
    scores = np.interp(bins, np.arange(len(spectrum)), spectrum).sum(axis=0)
    correction = Fraction(float(ratios[scores.argmax()])).limit_denominator(1200)
    return signal.resample_poly(x, correction.numerator, correction.denominator)


def prepare(file, group, key):
    stop = round(SECONDS[group] * RATE)
    x, rate = sf.read(file, frames=stop + round(.1 * RATE))
    if rate != RATE or x.ndim != 1 or not np.isfinite(x).all() or np.abs(x).max() < 1e-5:
        raise ValueError(file)
    x = signal.sosfilt(signal.butter(2, 38, fs=RATE, btype="highpass", output="sos"), x)
    # Keep the pick noise but bound its lead over the actual string attack.
    envelope = np.abs(x) / np.abs(x).max()
    pick = np.flatnonzero(envelope > .05)[0]
    stroke = np.flatnonzero(envelope > .13)[0]
    x = x[max(0, pick - round(.003 * RATE), stroke - round(.006 * RATE)):]
    # Release noises follow the string they came from. Preserve their pitch drift.
    if group != "twang_release":
        x = tune(x, key, group == "twang_short")
    x = x[:stop]
    # Level-match the initial stroke, preserving the much shorter natural decay
    # of a stopped note. Velocity gain and hand-noise level are set by the player.
    short = group in ("twang_short", "twang_release")
    attack = x[:round((.095 if short else .30) * RATE)]
    x *= min(.89 / np.abs(x).max(), .175 / np.sqrt(np.mean(attack ** 2)))
    x[:16] *= np.linspace(0, 1, 16)
    fade = min(len(x) // 4, round((.06 if short else .26) * RATE))
    x[-fade:] *= np.linspace(1, 0, fade) ** 2
    buf = BytesIO()
    sf.write(buf, x, RATE, format="FLAC", subtype="PCM_16")
    return buf.getvalue()


def main():
    groups = selections()
    paths = [row[0] for takes in groups.values() for row in takes]
    with ThreadPoolExecutor(4) as pool:
        files = dict(zip(paths, pool.map(fetch, paths)))
    digest = hashlib.sha256()
    for file in files.values():
        digest.update(file.read_bytes())
    if digest.hexdigest() != DIGEST:
        raise ValueError(f"Unexpected guitar recordings in {CACHE / 'extras' / REVISION}")

    with TemporaryDirectory(dir=DEST.parent) as temp:
        new = Path(temp) / DEST.name
        with ZipFile(DEST) as old, ZipFile(new, "w") as bank:
            index = json.loads(old.read("index.json"))
            sources = json.loads(old.read("sources.json"))
            if not {"banjo", "steelgtr", "stage73"}.issubset(index):
                raise ValueError("First run tools/import_instruments_113.py")
            sources["revisions"][SOURCE] = REVISION
            for name in old.namelist():
                if name in ("index.json", "sources.json") or name.partition("/")[0] in groups:
                    continue
                bank.writestr(ZipInfo(name), old.read(name))
            for group, takes in groups.items():
                index[group] = []
                sources["recordings"][group] = dict(
                    source=SOURCE, artist="Brian Wood", title="Black And Green Guitars",
                    instrument="Gretsch Anniversary", license="CC0-1.0", takes=takes)
                for i, (path, key, layer) in enumerate(takes):
                    member = f"{group}/{i}.flac"
                    bank.writestr(ZipInfo(member), prepare(files[path], group, key))
                    index[group].append([key, layer, member])
                print(group, len(takes), "recordings")
            bank.writestr(ZipInfo("index.json"), json.dumps(index))
            bank.writestr(ZipInfo("sources.json"), json.dumps(sources))
        new.replace(DEST)
    print(DEST, DEST.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
