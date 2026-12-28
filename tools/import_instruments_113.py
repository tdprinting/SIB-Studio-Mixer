"""Add the 1.13 instruments to session-v1.zip. Run from the repository root."""
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.parse import quote
from urllib.request import urlopen
from zipfile import ZipFile, ZipInfo

import numpy as np
from scipy import signal
import soundfile as sf

from build_session_bank import CACHE, DEST, RATE

BANJO = "sfzinstruments/ganjo"
STEEL = "sfzinstruments/Discord-SFZ-GM-Bank"
STAGE = "sfzinstruments/jlearman.jRhodes3d"
REVISIONS = {
    BANJO: "ccff5cd5cd3b513873a48994c07724d9d3c39e1c",
    STEEL: "7a9c478fe331f94f246d33332f0adedb25bbbe27",
    STAGE: "4508215a0ec6613a2af19d6f4dc7b329e0e7bba0",
}
# SHA-256 of original audio bytes concatenated in filename order per instrument.
DIGESTS = {
    BANJO: "a0bab23bf24013bc78956b48c47744447d0ed0916223e4f82b8948a50c2b634c",
    STEEL: "c6655e12c361f30fabfda3fd31cd57d535d44c3cdd8518bebf496b16f7781455",
    STAGE: "95057c5d6617987f87275661e438cd77981ad1160dfc30e02bdaf8029edc4d04",
}
LICENSE = "jRhodes3d-LICENSE.txt"


def selections():
    # Follow the author's SFZ pitch centers (C5 = MIDI 60). Exclude duplicate
    # attacks and two unstable strokes. Preserve the take order within each key.
    banjo = []
    for note in (
        "D#3 E3 F3 F#3 G3 G#3 G#3_2 A3 A3_2 A#3 B3 C#4 D4 D#4 E4 F4 "
        "F#4_2 F#4_3 F#4_5 F#4_6 F#4_7 G4 G4_2 G#4 G#4_2 G#4_3 G#4_4 G#4_5 "
        "A4 A4_2 A4_3 A#4 A#4_2 A#4_3 A#4_4 A#4_5 A#4_6 A#4_7 A#4_9 A#4_10 "
        "B4 B4_3 B4_4 C5 C#5 D#5_2 G5 G#5 G#5_2 A#5 B5"
    ).split():
        key = int(note.split("_")[0][-1]) * 12 + "C D EF G A B".index(note[0]) + ("#" in note)
        banjo.append([f"Common/Banjo_Common - {note}.wav", key, 0])

    steel = [[f"Discord GM/Melodic/026-Acoustic Guitar (steel)/MartinGM2_{note}_1.wav",
              int(note[:3]), 0] for note in (
        "040__E2 043__G2 046_Bb2 049_Db3 052__E3 055__G3 058_Bb3 061_Db4 "
        "064__E4 068_Ab4 071__B4 074__D5 077__F5 080_Ab5 083__B5").split()]
    # jRhodes3d numbers velocity layers from hardest to softest.
    stage = [[f"jRhodes3d-mono/A_{note}_{take}.flac", int(note[:3]), layer]
             for note in ("029__F1 035__B1 040__E2 045__A2 050__D3 055__G3 059__B3 062__D4 "
                          "065__F4 071__B4 076__E5 081__A5 086__D6 091__G6 096__C7").split()
             for layer, take in enumerate((4, 2))]
    return {
        "banjo": dict(source=BANJO, takes=banjo, license="CC0-1.0", artist="itsclipping"),
        "steelgtr": dict(source=STEEL, takes=steel, license="CC0-1.0", artist="Jeff Learman"),
        "stage73": dict(source=STAGE, takes=stage, license="CC-BY-4.0", artist="Jeffrey Learman",
                        title="jRhodes3d", notice=LICENSE,
                        changes="Selected and trimmed, filtered, tuned, leveled and faded by SIB."),
    }


def fetch(source, path):
    revision = REVISIONS[source]
    file = CACHE / "extras" / revision / path
    if file.exists():
        return file
    url = f"https://raw.githubusercontent.com/{source}/{revision}/{quote(path)}"
    file.parent.mkdir(parents=True, exist_ok=True)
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


def prepare(file, key):
    """Center the ringing partials without flattening the transient or pitch drift."""
    with sf.SoundFile(file) as audio:
        rate = audio.samplerate
        x = audio.read(round(4.7 * rate), always_2d=True)
    x = signal.sosfilt(signal.butter(2, 25, fs=rate, btype="highpass", output="sos"), x, axis=0)
    peak = np.abs(x).max()
    if not np.isfinite(peak) or peak < 1e-5:
        raise ValueError(file)
    onset = np.flatnonzero(np.abs(x).max(axis=1) > .035 * peak)[0]
    x = x[max(0, onset - round(.003 * rate)):]
    y = x[round(.018 * rate):round(.37 * rate)].mean(axis=1)
    n = 131072
    spectrum = np.abs(np.fft.rfft(y * np.hanning(len(y)), n))
    fundamental = 440 * 2 ** ((key - 69) / 12) * n / rate
    # A banjo's strongest partial can be substantially out of tune with its
    # other overtones. Find the best fit across the first five harmonics.
    ratios = 2 ** (np.arange(-70, 71) / 1200)
    bins = fundamental * np.arange(1, 6)[:, None] * ratios
    scores = np.interp(bins, np.arange(len(spectrum)), spectrum).sum(axis=0)
    tuning = ratios[scores.argmax()]
    ratio = Fraction(float(RATE * tuning / rate)).limit_denominator(1200)
    x = signal.resample_poly(x, ratio.numerator, ratio.denominator, axis=0)[:round(4.6 * RATE)]
    x *= min(.89 / np.abs(x).max(), .19 / np.sqrt(np.mean(x[:round(.45 * RATE)] ** 2)))
    x[:10] *= np.linspace(0, 1, 10)[:, None]
    tail = min(len(x) // 4, round(.19 * RATE))
    x[-tail:] *= np.linspace(1, 0, tail)[:, None] ** 2
    buf = BytesIO()
    sf.write(buf, x, RATE, format="FLAC", subtype="PCM_16")
    return buf.getvalue()


def main():
    selections_by_name = selections()
    license_text = fetch(STAGE, "LICENSE").read_bytes()
    if hashlib.sha256(license_text).hexdigest() != "1e17d56c235f74a26f62cbde4383b4d6fecc25dd6e7e52fc890b940482298517":
        raise ValueError("Unexpected jRhodes3d license")
    # Replace only our own members and the metadata. Keep every earlier sample
    # byte-for-byte, even if upstream recordings or the original builder change.
    with TemporaryDirectory(dir=DEST.parent) as temp:
        new = Path(temp) / DEST.name
        with ZipFile(DEST) as old, ZipFile(new, "w") as bank:
            index = json.loads(old.read("index.json"))
            sources = json.loads(old.read("sources.json"))
            for member in old.infolist():
                name = member.filename
                if name in ("index.json", "sources.json", LICENSE):
                    continue
                if name.split("/")[0] not in selections_by_name:
                    bank.writestr(ZipInfo(name), old.read(member))
            for group, spec in selections_by_name.items():
                source = spec["source"]
                with ThreadPoolExecutor(3) as pool:
                    files = list(pool.map(lambda take: fetch(source, take[0]), spec["takes"]))
                digest = hashlib.sha256()
                for file in sorted(files):
                    digest.update(file.read_bytes())
                if digest.hexdigest() != DIGESTS[source]:
                    raise ValueError(f"Unexpected recordings for {source} in {files[0].parent}")
                index[group] = []
                for i, (file, (_, key, layer)) in enumerate(zip(files, spec["takes"])):
                    member = f"{group}/{i}.flac"
                    bank.writestr(ZipInfo(member), prepare(file, key))
                    index[group].append([key, layer, member])
                print(group, len(files), "recordings")
            sources["recordings"].update(selections_by_name)
            sources["revisions"].update(REVISIONS)
            bank.writestr(ZipInfo(LICENSE), license_text)
            bank.writestr(ZipInfo("index.json"), json.dumps(index))
            bank.writestr(ZipInfo("sources.json"), json.dumps(sources))
        new.replace(DEST)
    print(DEST, DEST.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
