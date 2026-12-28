"""Add VocalSet's solo mezzo-soprano to the bank after import_guitar_114.py."""
from fractions import Fraction
import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile, ZipInfo

import numpy as np
from scipy import signal
import soundfile as sf

from build_session_bank import CACHE, DEST, RATE


SOURCE = "mblackman/vocalset-vowel-voicebanks"
REVISION = "c48ab544e94e9788fec11be52b365026bb4a017c"
ORIGIN = "https://zenodo.org/records/1442513"
# Use only uncut source WAVs. Each contains three separate sung tones.
# Windows in seconds exclude the count-in, breaths between notes and release
# scoops. Tune each whole take by its measured center, keeping pitch motion.
# Rows are MIDI key, start, end, cents above concert tuning.
TAKES = {
    "voxair": ("u", "d6cf7a184f0aaad8d964191f4a6bce2b8631f31a7da2b33943847ca5205cc69d",
               [(60, .86, 4.08, 31), (72, 6.52, 10.22, 26), (77, 12.48, 14.65, -5)]),
    "voxair_oh": ("o", "56cc70a14de45c3b2f30f6ccc740808c77a6e5c4338bb8db7f540720a3fc2da8",
                  [(60, .97, 3.84, 17), (72, 6.83, 10.4, 25), (77, 12.90, 15.5, -9)]),
    "voxair_ah": ("a", "90161b7728264d0141612025f39c4ee07e48bdf78469e8fda40ac290d1f0da11",
                  [(60, .49, 2.82, -18), (72, 4.40, 7.61, 20), (77, 9.36, 11.62, 22)]),
}


def fetch(path, digest):
    file = CACHE / "extras" / REVISION / path
    if file.exists():
        raw = file.read_bytes()
    else:
        url = f"https://raw.githubusercontent.com/{SOURCE}/{REVISION}/{path}"
        with urlopen(url, timeout=40) as response:
            raw = response.read()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected source recording at {file}")
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(raw)
    x, sr = sf.read(BytesIO(raw))
    if sr != RATE or x.ndim != 1 or not np.isfinite(x).all():
        raise ValueError(file)
    return x


def prepare(audio, start, end, cents):
    x = audio[round(start * RATE):round(end * RATE)]
    x = signal.sosfilt(signal.butter(2, 120, fs=RATE, btype="highpass", output="sos"), x)
    ratio = Fraction(2 ** (cents / 1200)).limit_denominator(1200)
    x = signal.resample_poly(x, ratio.numerator, ratio.denominator)
    # Retain a little air before the pitched attack. Match sustained levels
    # between registers without compressing each breath to constant volume.
    peak = np.max(np.abs(x))
    onset = np.flatnonzero(np.abs(x) > .1 * peak)[0]
    x = x[max(0, onset - round(.012 * RATE)):]
    x *= min(.84 / peak, .146 / np.sqrt(np.mean(x ** 2)))
    attack, tail = round(.035 * RATE), round(.15 * RATE)
    x[:attack] *= np.sin(np.linspace(0, np.pi / 2, attack)) ** 2
    x[-tail:] *= np.linspace(1, 0, tail) ** 2
    out = BytesIO()
    sf.write(out, x, RATE, format="FLAC", subtype="PCM_16")
    return out.getvalue()


def main():
    with TemporaryDirectory(dir=DEST.parent) as temp:
        new = Path(temp) / DEST.name
        with ZipFile(DEST) as old, ZipFile(new, "w") as bank:
            index = json.loads(old.read("index.json"))
            sources = json.loads(old.read("sources.json"))
            if "twang" not in index:
                raise ValueError("First run tools/import_guitar_114.py")
            sources["revisions"][SOURCE] = REVISION
            for name in old.namelist():
                if name in ("index.json", "sources.json") or name.partition("/")[0] in TAKES:
                    continue
                bank.writestr(ZipInfo(name), old.read(name))
            for group, (vowel, digest, regions) in TAKES.items():
                path = f"source/vocalset/f5_long_straight_{vowel}.wav"
                raw = fetch(path, digest)
                index[group] = []
                sources["recordings"][group] = dict(
                    source=SOURCE, artist="J. Wilkins, P. Seetharaman, A. Wahl and B. Pardo",
                    title="VocalSet: A Singing Voice Dataset (2018)", origin=ORIGIN,
                    performer="f5 (mezzo-soprano)", license="CC-BY-4.0",
                    license_url="https://creativecommons.org/licenses/by/4.0/",
                    edits="Excerpted, filtered, tuned, leveled, faded and encoded as FLAC.",
                    sha256=digest, takes=[[path, key, 0] for key, *_ in regions],
                    regions=regions)
                for key, start, end, cents in regions:
                    member = f"{group}/{key}.flac"
                    bank.writestr(ZipInfo(member), prepare(raw, start, end, cents))
                    index[group].append([key, 0, member])
            bank.writestr(ZipInfo("index.json"), json.dumps(index))
            bank.writestr(ZipInfo("sources.json"), json.dumps(sources))
        new.replace(DEST)
    print(DEST, DEST.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
