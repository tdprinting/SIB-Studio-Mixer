"""Build the offline GM bank from the published MuseScore General 0.2 SF3.

Usage: python tools/build_gm_bank.py build/qa129
The directory must contain the two original files named below. Nothing is
fetched, decoded, resampled or re-encoded. Desktop and mobile use the same data.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import struct
import sys
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sib_studio.core.beatgen.sf_cache import _read_layout


SOURCE = "MuseScore_General.sf3"
NOTICE = "MuseScore_General_License.md"
HASH = "5b85b6c2c61d10b2b91cddd41efcce7b25cd31c8271d511c73afafbef20b6fa3"
LICENSE_HASH = "5ad8d737e13c7f01f5b9674872a82a92b4ba253603e8ed14b9db12293550b4b9"
KITS = (0, 8, 16, 24, 25)
TARGET = "MuseScore-General"
CREDITS = """SIB Studio Mixer / General MIDI instruments and drums

MuseScore_General v0.2 (MIT)
FluidR3 by Frank Wen; mono conversion by Michael Cowgill;
MuseScore General adaptation by S. Christian Collins.
Temple Blocks by Ethan Winer; Drumline Cymbals by Michael Schorsch.
Source: https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/

SIB repackages the original Ogg recordings for 128 melodic programs and
five drum kits with a new zone index and a portable playback engine.
The full upstream acknowledgements, copyright and MIT permission notice
follow, unmodified.

""".encode("utf-8")

# Absolute instrument defaults; preset generators add relative values.
# Both preset and instrument local zones override their own global zone.
DEFAULT = {8: 13500, 56: 100, **dict.fromkeys((21, 23, 25, 26, 27, 28, 30, 33, 34, 35, 36, 38), -12000)}


def _zones(headers, bags, generators, mods, link):
    grouped = []
    for head, following in zip(headers, headers[1:]):
        start, stop = head[-1], following[-1]
        global_gen, global_mod = {}, {}
        zones = []
        for i in range(start, stop):
            (a, b), (c, d) = bags[i:i+2]
            gen = dict(generators[a:c])
            mod = {(src, dst, aux, transform): amount
                   for src, dst, amount, aux, transform in mods[b:d]}
            if link not in gen:
                if i != start:
                    raise ValueError("Unexpected global zone")
                global_gen, global_mod = gen, mod
            else:
                zones.append(({**global_gen, **gen}, {**global_mod, **mod}))
        grouped.append(zones)
    return grouped


def _range(op, preset, instrument):
    a = preset.get(op, 0x7f00)
    b = instrument.get(op, 0x7f00)
    return max(a & 255, b & 255), min(a >> 8, b >> 8)


def _compile(pdta):
    def rows(key, fmt):
        return list(struct.iter_unpack("<"+fmt, pdta[key.encode()]))

    presets = [r[:4] for r in rows("phdr", "20sHHHIII")]
    instruments = rows("inst", "20sH")
    samples = rows("shdr", "20sIIIIIBbHH")[:-1]
    def groups(headers, prefix, link):
        return _zones(headers, rows(prefix+"bag", "HH"), rows(prefix+"gen", "Hh"),
                      rows(prefix+"mod", "HHhHH"), link)
    patches = groups(presets, "p", 41)
    players = groups(instruments, "i", 53)
    names, programs, owners = {}, {}, defaultdict(set)
    for (name, program, bank, _), preset in zip(presets, patches):
        if bank != 0 and not (bank == 128 and program in KITS):
            continue
        slot = f"{bank}-{program}"
        names[slot] = name.split(b"\0")[0].decode("latin1")
        zones = programs[slot] = []
        for pg, pm in preset:
            for ig, im in players[pg[41]]:
                lo, hi = _range(43, pg, ig)
                soft, loud = _range(44, pg, ig)
                if lo > hi or soft > loud:
                    continue
                sid = ig[53]
                _, _, _, a, b, rate, root, correction, _, kind = samples[sid]
                if not kind & 16:
                    raise ValueError("Expected compressed SF3 samples")
                gen = {**DEFAULT, **ig}
                for op, x in pg.items():
                    gen[op] = gen.get(op, 0) + x
                for op in (41, 43, 44, 53, 15, 16):  # SIB applies sends separately
                    gen.pop(op, None)
                # The TR-808 omits the hi-hat exclusive class used by the other kits.
                if bank == 128 and lo == hi and lo in (42, 44, 46):
                    gen.setdefault(57, 1)
                # Resolve address offsets in decoded PCM frames, never Ogg bytes.
                for fine, coarse in ((0, 4), (1, 12), (2, 45), (3, 50)):
                    gen[fine] = gen.get(fine, 0) + 32768*gen.pop(coarse, 0)
                if gen.pop(54, 0) & 1:
                    a += gen[2]
                    b += gen[3]
                else:
                    a = b = 0
                del gen[2], gen[3]
                root = gen.pop(58, root)
                tune = 100*gen.pop(51, 0) + gen.pop(52, 0) + correction
                # Override instrument mods first, then add the preset's mods.
                mods = {(1282, 48, 0, 0): 960, **im}
                for k, amount in pm.items():
                    mods[k] = mods.get(k, 0) + amount
                velocity = mods.pop((1282, 48, 0, 0))
                control = [(src, dst, value, aux) for (src, dst, aux, transform), value in mods.items()
                           if value and not transform and src & 0xff in (2, 3)]
                zones.append([lo, hi, soft, loud, sid, rate, root, tune, a, b, velocity, gen, control])
                owners[sid].add((bank, program, lo))
    if set(names) != {f"0-{i}" for i in range(128)} | {f"128-{i}" for i in KITS} or not all(programs.values()):
        raise ValueError("Incomplete GM preset list")
    return names, programs, owners, samples


def _write(z, path, data, compressed=True):
    entry = ZipInfo(path, (2020, 5, 13, 0, 0, 0))
    entry.create_system = 3
    entry.external_attr = 0o644 << 16
    z.writestr(entry, data, compress_type=ZIP_DEFLATED if compressed else ZIP_STORED)


def build(source_dir, output):
    path = source_dir / SOURCE
    notice = (source_dir / NOTICE).read_bytes()
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(262144), b""):
            digest.update(block)
        if digest.hexdigest() != HASH or hashlib.sha256(notice).hexdigest() != LICENSE_HASH:
            raise ValueError("Expected the official MuseScore_General v0.2 SF3 and license")
        _, offset, length, data = _read_layout(f, path.stat().st_size)
        names, programs, owners, samples = _compile(dict(data))
        # A recording shared by several presets has one owner. Group by GM
        # family and key so adjacent notes and stereo pairs tend to load together.
        packs, family, size, number = {}, None, 0, 0
        for sid in sorted(owners, key=lambda s: (*min(owners[s]), s)):
            bank, program, _ = min(owners[sid])
            group = "drums" if bank else str(program // 8)
            start, end = samples[sid][1:3]
            if not 0 <= start < end <= length:
                raise ValueError("Invalid sample address")
            if family != group or size + end-start > 1024*1024:
                family, size, number = group, 0, number+1
            packs[f"gm/{sid}.ogg"] = f"gm-{group}-{number}"
            size += end-start
        output.mkdir(parents=True, exist_ok=True)
        target = output / (TARGET+".zip")
        license_file = output / (TARGET+"-License.md")
        credits = output / (TARGET+"-credits.txt")
        license_file.write_bytes(notice)
        credits.write_bytes(CREDITS + notice)
        def encode(obj):
            return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()
        with ZipFile(target, "w") as archive:
            _write(archive, license_file.name, notice)
            _write(archive, credits.name, CREDITS + notice)
            _write(archive, "index.json", encode(dict(names=names, version=1, source=HASH)))
            _write(archive, "packs.json", encode(packs))
            for slot, rows in sorted(programs.items()):
                _write(archive, slot+".json", encode(rows))
            for sid in sorted(owners):
                start, end = samples[sid][1:3]
                f.seek(offset+start)
                blob = f.read(end-start)
                if not blob.startswith(b"OggS") or len(blob) != end-start:
                    raise ValueError(f"Invalid Ogg stream {sid}")
                _write(archive, f"gm/{sid}.ogg", blob, False)
    print(f"{target}: {target.stat().st_size:,} bytes, {len(names)} presets, "
          f"{len(owners)} recordings, {len(set(packs.values()))} mobile packs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT/"sib_studio/data")
    args = parser.parse_args()
    build(args.source, args.output)
