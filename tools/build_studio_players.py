"""Build the studio session extension from three pinned local archives, one take at a time."""
from __future__ import annotations

import argparse
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile
from zipfile import ZipFile, ZipInfo

import numpy as np
from scipy import signal
import soundfile as sf


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "sib_studio/data/studio-players.zip"
RATE = 24000
REV = "8c3e581acda3594b553948ff0222d4f84a698376"
PINS = {
    "mandolin.crate": (
        "https://static.crates.io/crates/ferrosintesis-samples-mandolin/ferrosintesis-samples-mandolin-0.2.1.crate",
        "52afa2bb273fdbd457f0412e03164f6eb34c5556fe908b92a73c189ef9344820"),
    "organ.tar.xz": (
        "https://freepats.zenvoid.org/Organ/DrawbarOrganEmulation/DrawbarOrganEmulation-SFZ-20190712.tar.xz",
        "e2da18b0a4d13be7020037e18e4a719387433357e7603d0773990e794dcf5d0f"),
    "electric.zip": (
        "https://codeload.github.com/sfzinstruments/GregSullivan.E-Pianos/zip/"+REV,
        "c36a5c9092688b9419d7d3ab330d9b317856c3752c3696bdc7e0b65dd4d79bdf"),
}
MANDO = "ferrosintesis-samples-mandolin-0.2.1/"
ORGAN = "DrawbarOrganEmulation-SFZ-20190712/"
PIANOS = {"CP80": "cp80", "Pianet T": "pianet", "Wurlitzer EP200": "wurli"}


def verify(folder):
    for name, (url, digest) in PINS.items():
        h = sha256()
        path = folder/name
        if not path.is_file():
            raise FileNotFoundError(f"Save {url} as {path}")
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(262144), b""):
                h.update(chunk)
        if h.hexdigest() != digest:
            raise ValueError(f"Wrong SHA-256 for {path}: expected {digest}")


def correction(x, rate, key, organ):
    """Fit the played pitch, including the CP80's stretched upper strings."""
    start = round(rate*.055)
    stop = round(rate*(2.1 if organ else .75 if key < 88 else .30))
    excerpt = x[start:stop]
    size = 131072
    spectrum = abs(np.fft.rfft(excerpt*np.hanning(len(excerpt)), n=size))
    cents = np.arange(-55, 56)
    bins = 440*2**((key-69+cents/100)/12)*size/rate
    # The drawbars include a 16' stop and its harmonics. The loudest
    # individual spectral peak can be an octave below the played key.
    partials = (.5, 1, 1.5, 2, 3, 4, 5, 6, 8) if organ else (1, 2, 3, 4)
    axis = np.arange(len(spectrum))
    scores = sum(np.interp(bins*i, axis, spectrum, right=0.) for i in partials)
    best = int(cents[scores.argmax()])
    if abs(best) == 55:
        raise ValueError(f"Check tuning of root {key}")
    return -best


def prepare(raw, name, key, *, cents=None, offset=0, end=None, volume=0.):
    release = name == "pianet_release"
    seconds = {"mando": .91, "drawbar": 6., "pianet_release": .19}.get(name, 5.2)
    with sf.SoundFile(BytesIO(raw)) as src:
        rate = src.samplerate
        if src.channels != 1:
            raise ValueError("Expected a mono recording")
        src.seek(offset)
        stop = min(offset+round((seconds+.30)*rate), end+1 if end is not None else len(src))
        x = src.read(stop-offset)
    x = signal.sosfilt(signal.butter(2, 18, fs=rate, btype="highpass", output="sos"), x)
    peak = np.max(abs(x))
    if not np.isfinite(peak) or peak < 1.e-5:
        raise ValueError(f"Empty recording: {name} {key}")
    # Keep the first contact, including pick noise. Avoid aligning to the
    # later, louder crest of a low string or a rotating organ stop.
    start = max(0, int(np.argmax(abs(x) >= .075*peak))-round(.00045*rate))
    if name in ("cp80", "pianet", "wurli"):
        # Some keybeds move several milliseconds before the reed sounds.
        # Keep up to 2 ms of this quieter mechanical motion.
        start = max(start, int(np.argmax(abs(x) >= .17*peak))-round(.002*rate))
    x = x[start:]
    if cents is None:
        cents = correction(x, rate, key, name == "drawbar")
    ratio = Fraction(RATE/rate*2**(-cents/1200)).limit_denominator(2000)
    x = signal.resample_poly(x, ratio.numerator, ratio.denominator)[:round(seconds*RATE)]
    attack = round(.00035*RATE)
    x[:attack] *= np.linspace(0., 1., attack)
    tail = min(len(x)//4, round(RATE*(.012 if release else .055 if name in ("drawbar", "mando") else .15)))
    x[-tail:] *= np.linspace(1., 0., tail)**2
    if release:
        # Key returns share the input level of Pianet strikes. Retain the
        # SFZ's individual attenuation, with a ceiling on mechanical clicks.
        x *= min(.1/np.max(abs(x)), .58*10**(volume/20))
    else:
        front = x[:round(.45*RATE)]
        x *= min(.89/np.max(abs(x)), .19/np.sqrt(np.mean(front**2)))
    buf = BytesIO()
    sf.write(buf, x, RATE, format="FLAC", subtype="PCM_16")
    return buf.getvalue(), [offset+start, round(float(cents), 3)]


def mandolin(path, add, write):
    with tarfile.open(path) as src:
        text = src.extractfile(MANDO+"PROVENANCE.md").read()
        write("mandolin/PROVENANCE.md", text)
        write("CC0.txt", src.extractfile(MANDO+"LICENSE-CC0").read())
        for line in text.decode("utf8").splitlines():
            if not re.match(r"^\| [A-G][3-6] \|", line):
                continue
            note, _, nominal, *takes = (v.strip() for v in line.strip("|").split("|"))
            key = round(69+12*np.log2(float(nominal)/440))
            for i, measured in enumerate(takes, 1):
                # rr1 through rr4 alternate pick direction, in playing order.
                file = MANDO+f"samples/mandolin_{note}_rr{i}.flac"
                cents = (key-69)*100 - 1200*np.log2(float(measured)/440)
                add("mandolin.crate", "mando", key, 0, file, src.extractfile(file).read(), cents=cents)


def organ(path, add, write):
    with tarfile.open(path) as src:
        write("drawbar/readme.txt", src.extractfile(ORGAN+"readme.txt").read())
        sfz = src.extractfile(ORGAN+"DrawbarOrganEmulation-20190712.sfz").read().decode("utf8")
        keys = {ORGAN+f: int(k) for k, f in re.findall(r"pitch_keycenter=(\d+)[^<]*sample=(\S+)", sfz)}
    # The SFZ is at the end of the archive. Stream the audio in archive order.
    with tarfile.open(path, "r|xz") as src:
        for member in src:
            if member.name in keys:
                add("organ.tar.xz", "drawbar", keys[member.name], 0, member.name, src.extractfile(member).read())


def electric(path, add, write):
    base = f"GregSullivan.E-Pianos-{REV}/"
    with ZipFile(path) as src:
        write("CC-BY-3.0.txt", src.read(base+"LICENSE"))
        write("electric/README.md", src.read(base+"README.md"))
        for folder, name in PIANOS.items():
            prefix = base+folder+"/"
            sfz = src.read(prefix+folder+".sfz").decode("utf-8-sig")
            layer = -1
            seen = set()
            for line in sfz.splitlines():
                if line.startswith("<group>"):
                    layer += 1
                if not line.startswith("<region>"):
                    continue
                fields = dict(re.findall(r"(\w+)=(\S+)", line))
                file = prefix+"Samples/"+fields["sample"].replace("$EXT", "flac")
                is_release = "_release." in file
                root = int(fields["pitch_keycenter"]) if not is_release else int(Path(file).name[:2])
                group, level = ("pianet_release", 0) if is_release else (name, layer)
                if (file, level) in seen:
                    continue  # Two adjacent Wurlitzer regions use the same A1.
                seen.add((file, level))
                add("electric.zip", group, root, level, file, src.read(file),
                    cents=None if name == "cp80" else int(fields.get("tune", 0)),
                    offset=int(fields.get("offset", 0)), end=int(fields["end"]) if "end" in fields else None,
                    volume=float(fields.get("volume", 0)))


def build(folder, write):
    """The writer also supports checking an existing build without making a second bank."""
    verify(folder)
    index, recordings, encoded = {}, {}, {}
    write("STUDIO_PLAYERS.md", (ROOT/"docs/STUDIO_PLAYERS.md").read_bytes().replace(b"\r\n", b"\n"))

    def add(archive, name, key, layer, file, raw, **kwargs):
        records = recordings.setdefault(name, dict(source=PINS[archive][0], takes=[], preparation=[],
            license="CC-BY-3.0" if archive == "electric.zip" else "CC0-1.0", notice="STUDIO_PLAYERS.md"))
        rows = index.setdefault(name, [])
        if file not in encoded:
            data, prep = prepare(raw, name, key, **kwargs)
            member = f"studio/{name}/{len(rows)}.flac"
            write(member, data)
            encoded[file] = member, prep
        member, prep = encoded[file]
        rows.append([key, layer, member])
        records["takes"].append([file, key, layer])
        records["preparation"].append(prep)

    mandolin(folder/"mandolin.crate", add, write)
    organ(folder/"organ.tar.xz", add, write)
    electric(folder/"electric.zip", add, write)
    expected = dict(mando=40, drawbar=16, cp80=81, pianet=33, pianet_release=16, wurli=47)
    if {k: len(v) for k, v in index.items()} != expected or len(encoded) != 228:
        raise ValueError("Unexpected sample map")
    sources = dict(revisions=dict(PINS.values()), recordings=recordings,
                   preparation_fields=["start_frame_at_source_rate", "pitch_change_cents"])
    write("sources.json", json.dumps(sources, separators=(",", ":")).encode())
    write("index.json", json.dumps(index, separators=(",", ":")).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=ROOT/"build/qa129")
    parser.add_argument("--check", action="store_true", help="Compare each encoded member to the installed bank")
    args = parser.parse_args()
    if args.check:
        with ZipFile(DEST) as bank:
            remaining = set(bank.namelist())

            def compare(name, data):
                if bank.read(name) != data:
                    raise ValueError(f"Rebuild differs for {name}")
                remaining.remove(name)

            build(args.inputs, compare)
            if remaining:
                raise ValueError(f"Unexpected files: {remaining}")
    else:
        temp = DEST.with_suffix(".zip.part")
        try:
            with ZipFile(temp, "w") as bank:
                build(args.inputs, lambda name, data: bank.writestr(ZipInfo(name), data))
            if temp.stat().st_size >= 30_000_000:
                raise ValueError("Studio bank exceeds its 30 MB budget")
            temp.replace(DEST)
        finally:
            temp.unlink(missing_ok=True)
    print(DEST, DEST.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
