"""Build the offline instrument bank from pinned CC0 performances. Run from the repo root."""
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from io import BytesIO
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from urllib.parse import quote
from urllib.request import urlopen
from zipfile import ZipFile, ZipInfo

import numpy as np
from scipy import signal
import soundfile as sf

SOURCES = json.loads(Path(__file__).with_name("recordings.json").read_text(encoding="utf8"))
CACHE = Path("build/samples")
DEST = Path("sib_studio/data/session-v1.zip")
RATE = 44100
CLASSICAL = "https://freepats.zenvoid.org/Guitar/SpanishClassicalGuitar/SpanishClassicalGuitar-SFZ+FLAC-20190618.7z"


def classical_guitar():
    """Fetch the FreePats CC0 release once, before starting sample workers."""
    archive = CACHE / "SpanishClassicalGuitar.7z"
    if not archive.exists():
        with urlopen(CLASSICAL, timeout=60) as response:
            archive.write_bytes(response.read())
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SOURCES["revisions"][CLASSICAL]:
        raise ValueError("Unexpected FreePats guitar archive")
    directory = CACHE / str(list(SOURCES["revisions"]).index(CLASSICAL))
    directory.mkdir(parents=True, exist_ok=True)
    # bsdtar (included with Windows) supports this 7z format.
    subprocess.run([shutil.which("bsdtar") or "tar", "-xf", str(archive), "-C", str(directory)],
                   check=True)


def original(source, path):
    revisions = SOURCES["revisions"]
    local = CACHE / str(list(revisions).index(source)) / path
    if source == CLASSICAL and not local.exists():
        raise FileNotFoundError(local)
    if not local.exists():
        url = f"https://raw.githubusercontent.com/{source}/{revisions[source]}/{quote(path)}"
        local.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(url, timeout=45) as response:
            local.write_bytes(response.read())
    return local


def fine_tune(x, rate, key):
    """Estimate slow bass detuning from the strongest partial close to the fundamental or octave."""
    y = x[int(.10 * rate):int(1.25 * rate)].mean(axis=1)
    fft_size = 262144
    spectrum = abs(np.fft.rfft(y * np.hanning(len(y)), n=fft_size))
    expected = 440 * 2 ** ((key - 69) / 12) * fft_size / rate
    estimates = []
    for partial in (1, 2, 3):
        center = expected * partial
        start, end = round(center * .96), round(center * 1.04)
        i = start + np.argmax(spectrum[start:end])
        estimates.append((float(spectrum[i]), i / center))
    return max(estimates)[1]


def prepare(item):
    name, source, path, key, layer, idx = item
    seconds = 2.7 if name == "crash" else .95 if not key else 4.6
    if name in ("gtr_release","gtr_fingers","gtr_mute","gtr_pickrest","gtr_brush"):
        seconds = .46
    elif name in ("gtr_soft","gtr_lead","gtr_pickup"):
        seconds = 3.35
    elif name.endswith("Ride"):
        seconds = 2.15
    elif name in ("pizz", "kalimba", "balafon"):
        seconds = 1.75
    elif name in ("dantranh", "clavi", "stickgtr", "jazzgtr"):
        seconds = 2.8
    elif name in ("fmkeys","solo","cello","organ","ocarina","glass","clarinet",
                  "harmonica","brass","horn","nylon"):
        seconds = 3.6
    with sf.SoundFile(original(source, path)) as f:
        sr = f.samplerate
        x = f.read(int(sr * (seconds + .3)), dtype="float32", always_2d=True)
    if not key or name in ("bass", "softbass", "upright"):
        x = x.mean(axis=1, keepdims=True)
    x = signal.sosfilt(signal.butter(2, 20, fs=sr, btype="highpass", output="sos"), x, axis=0)
    tuning = fine_tune(x, sr, key) if name in ("bass", "softbass", "upright") else 1.
    if name in ("dantranh", "glass", "ocarina", "stickgtr", "nylon", "harmonica"):
        tuning = fine_tune(x, sr, key)
    if name in ("kalimba", "balafon"):
        # Tune each tine independently without changing the transient shape.
        y = x[:round(sr*.52)].mean(axis=1)
        spectrum = abs(np.fft.rfft(y*np.hanning(len(y)), n=131072))
        center = 440 * 2 ** ((key-69)/12) * 131072 / sr
        a,b = round(center*.945), round(center*1.055)
        tuning = (a + np.argmax(spectrum[a:b])) / center
        assert .95 < tuning < 1.05, path
    peak = np.max(abs(x))
    assert peak > 1e-5 and np.isfinite(x).all(), path
    onset = np.flatnonzero(np.max(abs(x), axis=1) > peak * (.028 if key else .05))[0]
    x = x[max(0, onset - round(sr * (.004 if key else .0015))):]
    ratio = Fraction(RATE * tuning / sr).limit_denominator(1200)
    x = signal.resample_poly(x, ratio.numerator, ratio.denominator, axis=0)[:round(RATE * seconds)]
    # Preserve the attack and the instrument's own decay. Calibrate per stroke, then
    # the player maps velocities to acoustic timbre and level independently.
    front = x[:round(RATE * (.45 if key else .08))]
    x *= min(.89 / np.max(abs(x)), (.19 if key else .175) / np.sqrt(np.mean(front**2)))
    x[:10] *= np.linspace(0, 1, 10)[:, None]
    fade = min(len(x) // 3, int(RATE * (.19 if key else .06)))
    x[-fade:] *= np.linspace(1, 0, fade)[:, None] ** 2
    buf = BytesIO()
    sf.write(buf, x, RATE, format="FLAC", subtype="PCM_16")
    return name, key, layer, f"{name}/{idx}.flac", buf.getvalue()


def main():
    items = [(name, data["source"], path, key, layer, i)
             for name, data in SOURCES["recordings"].items()
             for i, (path, key, layer) in enumerate(data["takes"])]
    index = {}
    dest = CACHE / "session-v1.zip"
    CACHE.mkdir(parents=True, exist_ok=True)
    if CLASSICAL in SOURCES["revisions"]:
        classical_guitar()
    with ZipFile(dest, "w") as bank, ThreadPoolExecutor(4) as workers:
        for name, key, layer, path, encoded in workers.map(prepare, items):
            bank.writestr(ZipInfo(path), encoded)
            index.setdefault(name, []).append([key, layer, path])
        bank.writestr(ZipInfo("index.json"), json.dumps(index))
        bank.writestr(ZipInfo("sources.json"), json.dumps(SOURCES))
        bank.writestr(ZipInfo("CC0.txt"), original("sgossner/VCSL", "LICENSE").read_bytes())
    dest.replace(DEST)
    print(len(items), "performances in", DEST, DEST.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
