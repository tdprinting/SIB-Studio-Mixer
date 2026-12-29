"""Build the C5 and bridge pickup session pack from pinned recordings."""
from __future__ import annotations

import argparse
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import numpy as np
from scipy import signal
import soundfile as sf


ROOT = Path(__file__).resolve().parents[1]
RATE = 24000
NAME = "session-colors.zip"
DEST = ROOT / "sib_studio/data" / NAME
PINS = {
    "piano": ("sfzinstruments/SalamanderGrandPiano", "3382bf9496bba2486f5ab0de55a264d1dfc38404",
              "59eff86b7d9d4a2340ca9281fd6d4afe3defad384145125f303453439b4fe20a"),
    "guitar": ("freepats/electric-guitar-FSBS-clean", "192cf0d9bf2c4ba6ead8e3524ba3f78818e4fe91",
               "2ce9e5ea9cb6c9d6d9d9a8acf585efdc1837da64f4fe73e03d1997c35653c02e"),
}
NOTICES = {"piano": ("LICENSE", "README.md"), "guitar": ("LICENSE.txt", "README.txt")}
GROUPS = {"piano": "c5grand", "guitar": "bridgegtr"}
# Original SFZ pitch centers with the string that produced each note.
FRETS = ((36, 1), (40, 1), (41, 1), (45, 2), (48, 2), (50, 3), (52, 3),
         (55, 4), (59, 5), (61, 5), (64, 6), (67, 6), (71, 6), (72, 6),
         (74, 6), (77, 6), (80, 6), (82, 6), (85, 6))


def zones(family):
    if family == "piano":
        for key in range(30, 100, 3):
            note = ("C", "D#", "F#", "A")[key%12//3] + str(key//12 - 1)
            for layer, velocity in enumerate((3, 9, 14)):
                yield key, layer, f"Samples/{note}v{velocity}.flac"
    else:
        for key, string in FRETS:
            note = "C C# D D# E F F# G G# A A# B".split()[key%12] + str(key//12 - 1)
            for layer, mark in enumerate(("_soft", "") if key <= 64 else ("",)):
                for rr in (1, 2, 3, 4):
                    # FreePats uses the soft D5 for take four of this group.
                    suffix = "_soft_01" if key == 74 and rr == 4 else f"{mark}_{rr:02d}"
                    yield key, layer, f"samples/bridge/{note}_s{string}{suffix}.flac"


def check_inputs(directory, family, fetch):
    """Check the complete set of source bytes before decoding or writing output."""
    repo, revision, expected = PINS[family]
    filenames = [*NOTICES[family], *(name for _, _, name in zones(family))]
    digest = sha256()
    for name in filenames:
        path = directory / family / name
        if not path.is_file():
            from urllib.parse import quote
            url = f"https://raw.githubusercontent.com/{repo}/{revision}/{quote(name)}"
            if not fetch:
                raise FileNotFoundError(f"Save {url} as {path} or pass --fetch")
            from urllib.request import urlopen
            path.parent.mkdir(exist_ok=True, parents=True)
            with urlopen(url, timeout=90) as response:
                path.write_bytes(response.read())
        digest.update(name.encode("utf8") + b"\0" + sha256(path.read_bytes()).digest())
    if digest.hexdigest() != expected:
        raise ValueError(f"Unexpected {family} source set. Expected {expected}, got {digest.hexdigest()}.")


def tuning(x, sr, note):
    """Align the stable speaking pitch without chasing hammer or pick transients."""
    segment = x[round(.06*sr):round((.98 if note < 54 else .65 if note < 80 else .34)*sr)]
    spectrum = abs(np.fft.rfft(segment*np.hanning(len(segment)), n=262144))
    cents = np.arange(-75., 75.25, .25)
    bins = 440*2**((note-69+cents/100)/12)*262144/sr
    axis = np.arange(len(spectrum))
    # Discount upper partials. Low piano strings can be inharmonic.
    values = sum(np.interp(k*bins, axis, spectrum, right=0.)/k for k in range(1, 6))
    best = float(cents[values.argmax()])
    if abs(best) >= 75 or not np.any(values):
        raise ValueError(f"Unresolved pitch at MIDI {note}")
    return -best


def prepare(path, key, piano):
    seconds = 5.2 if piano else 3.2
    with sf.SoundFile(path) as f:
        fs = f.samplerate
        audio = f.read(round((seconds+.5)*fs), always_2d=True)
    # The sessions place every key in the stereo field individually.
    x = audio.mean(axis=1)
    x = signal.sosfilt(signal.butter(2, 18, fs=fs, btype="highpass", output="sos"), x)
    peak = np.max(abs(x))
    if not np.isfinite(peak) or peak < 1.e-5:
        raise ValueError(f"Empty recording {path}")
    # Preserve contact noise. Avoid timing chords to the later level crest.
    start = max(0, int(np.argmax(abs(x) >= .068*peak))-round(.00055*fs))
    if piano:
        # Keep the hammer noise but shorten the quietest part of long
        # wind-ups on the lowest keys, whose periods exceed 20 ms.
        start = max(start, int(np.argmax(abs(x) >= .165*peak))-round(.0032*fs))
    else:
        # Some takes open with up to 27 ms of quiet amplifier noise.
        # Keep a short pick lead-in so four different takes feel in time.
        start = max(start, int(np.argmax(abs(x) >= .24*peak))-round(.0032*fs))
    x = x[start:]
    cents = tuning(x, fs, key)
    ratio = Fraction(RATE/fs*2**(-cents/1200)).limit_denominator(2000)
    y = signal.resample_poly(x, ratio.numerator, ratio.denominator)[:round(seconds*RATE)]
    attack = round((.00035 if piano else .0008)*RATE)
    y[:attack] *= np.linspace(0., 1., attack)
    tail = min(len(y)//4, round(RATE*(.23 if piano else .14)))
    y[-tail:] *= np.linspace(1., 0., tail)**2
    # Runtime velocity curves set the played level, including quiet touches.
    rms = np.sqrt(np.mean(y[:round(.45*RATE)]**2))
    y *= min(.89/np.max(abs(y)), .19/rms)
    out = BytesIO()
    sf.write(out, y, RATE, format="FLAC", subtype="PCM_16")
    return out.getvalue(), [start, cents]


def build(directory, docs, write):
    index, recordings, revisions = {}, {}, {}
    write("SESSION_COLORS.md", docs.read_bytes().replace(b"\r\n", b"\n"))
    for family, name in GROUPS.items():
        path = directory / family
        repo, rev, digest = PINS[family]
        source = f"https://github.com/{repo}/tree/{rev}"
        revisions[source] = digest
        for notice in NOTICES[family]:
            write(f"{family}/{notice}", (path / notice).read_bytes())
        rows = index[name] = []
        records = recordings[name] = dict(
            source=source, license="CC-BY-3.0" if family == "piano" else "CC0-1.0",
            notice="SESSION_COLORS.md", takes=[], preparation=[])
        for key, layer, file in zones(family):
            data, prep = prepare(path / file, key, family == "piano")
            member = f"colors/{name}/{len(rows)}.flac"
            write(member, data)
            rows.append([key, layer, member])
            records["takes"].append([file, key, layer])
            records["preparation"].append(prep)
    sources = dict(revisions=revisions, recordings=recordings,
                   preparation_fields=["start_frame_at_source_rate", "pitch_change_cents"])
    write("sources.json", json.dumps(sources, separators=(",", ":")).encode())
    write("index.json", json.dumps(index, separators=(",", ":")).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=ROOT / "build/qa130/colors")
    parser.add_argument("--dest", type=Path, default=DEST)
    parser.add_argument("--docs", type=Path, default=ROOT / "docs/SESSION_COLORS.md")
    parser.add_argument("--fetch", action="store_true", help="Download missing source files")
    parser.add_argument("--check", action="store_true", help="Compare the installed bank without writing")
    args = parser.parse_args()
    for family in PINS:
        check_inputs(args.inputs, family, args.fetch)
    if args.check:
        with ZipFile(args.dest) as bank:
            remaining = set(bank.namelist())

            def compare(name, data):
                if bank.read(name) != data:
                    raise ValueError(f"Rebuild differs for {name}")
                remaining.remove(name)

            build(args.inputs, args.docs, compare)
            if remaining or len(bank.namelist()) != len(set(bank.namelist())):
                raise ValueError("Extra or duplicate members")
        print("Session colors match")
    else:
        args.dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.dest.with_suffix(".tmp")
        with ZipFile(tmp, "w") as bank:
            def add(name, data):
                info = ZipInfo(name)
                info.create_system = 3
                bank.writestr(info, data)

            build(args.inputs, args.docs, add)
        tmp.replace(args.dest)
        print(f"Wrote {args.dest}")


if __name__ == "__main__":
    main()
