"""Build the offline-capable iPhone site from this checkout, without user projects."""
from __future__ import annotations
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
MOBILE = ROOT / "mobile"
DATA = ROOT / "sib_studio/data"
RUNTIME = ROOT / "build/phone/runtime"
OUT = ROOT / "build/phone/site"
CDN = "https://cdn.jsdelivr.net/pyodide/v0.29.3/full/"
PIN = {
    "pyodide.js": "718d40f1c015dd25ec724cc8fc4e2325d6a45a92ae225121ff6953f224a16f72",
    "pyodide.asm.js": "1263f02b5b26099b96112378156f242dd98b39a8201ba7765e5fe3d455c5ce91",
    "pyodide.asm.wasm": "e2f4ee75b325e35eb31bfb8c613d4dd5098f5502c156a97847686875b5025480",
    "python_stdlib.zip": "4298b6ee445cb724c3973437da47789752b9e6ff4e26619026b283ec801fc46b",
    "pyodide-lock.json": "3256ffc76388de0e37f4b34d42ab484268d1afc675179ff97b2a5bb14f84ccac",
    "fflate.js": "c3b34f2e9f5e74d4d7d64e01cac7a0c01954c6c406414d42185c7b53d6875ddf",
}


def fetch(name):
    dest = RUNTIME/name
    if not dest.is_file() or hashlib.sha256(dest.read_bytes()).hexdigest() != PIN[name]:
        url = "https://cdn.jsdelivr.net/npm/fflate@0.8.2/umd/index.js" if name == "fflate.js" else CDN+name
        subprocess.run(["curl", "--retry", "3", "--max-time", "180", "-fsSL", url, "-o", str(dest)], check=True)
    if hashlib.sha256(dest.read_bytes()).hexdigest() != PIN[name]:
        raise ValueError(f"Unexpected runtime file {name}")
    shutil.copyfile(dest, OUT/"runtime"/name)


def engine_bundle():
    """Keep the original sample zones. A phone only downloads the groups it plays."""
    from sib_studio.core.beatgen import gm_bank, session
    packs = {}
    with ZipFile(OUT/"engine.zip", "w", ZIP_DEFLATED) as engine:
        core = ROOT/"sib_studio/core"
        paths = [core/(name+".py") for name in ("__init__", "render_dsp", "analysis", "audio_io",
                 "native_quiet", "dsp", "paths", "beat_arrange")]
        for src in [ROOT/"sib_studio/__init__.py", *paths, *sorted((core/"beatgen").glob("*.py")),
                    DATA/"Greenback.wav", DATA/"vocal-phrases.zip"]:
            engine.write(src, src.relative_to(ROOT).as_posix())
        for name, prefix in (("session-v1.zip", "s-"), ("session-players.zip", "p-"),
                             ("studio-players.zip", "studio-"), ("Studio-Synths-v1.zip", "synth-"),
                             ("accent-players.zip", "accent-"), ("session-colors.zip", "colors-"),
                             ("studio-kits.zip", "kit-"), ("room-kits.zip", "kit-"),
                             ("country-bows.zip", "country-"), ("country-strings.zip", "country-"),
                             ("country-upright.zip", "country-")):
            path = DATA/name
            index = OUT/name
            with ZipFile(path) as source, ZipFile(index,"w",ZIP_DEFLATED) as mini:
                for item in source.namelist():
                    if not item.endswith(".flac"):
                        mini.writestr(item,source.read(item))
                groups = json.loads(source.read("index.json"))
                if name == "country-strings.zip":
                    # Six strings need one request and one place in the five-pack cache.
                    groups = {"steel": [row for rows in groups.values() for row in rows]}
                if name in ("studio-kits.zip", "room-kits.zip"):
                    # One request per kit, including alternate takes, velocity
                    # layers and credits. Keep the original groups in the index.
                    lookup = session.STUDIO_KIT_GROUPS if name == "studio-kits.zip" else session.ROOM_KIT_GROUPS
                    if groups.keys() != lookup.keys():
                        raise ValueError("The mobile drum groups and Windows kit definitions differ.")
                    kits = {}
                    for group, rows in groups.items():
                        kit = lookup[group]
                        kits.setdefault(kit, []).extend(rows)
                    groups = kits
                for group, rows in groups.items():
                    key = prefix+group
                    if not all(c.isalnum() or c in "_-" for c in key):
                        raise ValueError(key)
                    files = sorted({f for _,_,f in rows})
                    with ZipFile(OUT/"packs"/(key+".zip"),"w") as pack:
                        if name == "studio-players.zip":
                            for notice in ("STUDIO_PLAYERS.md", "CC0.txt", "CC-BY-3.0.txt"):
                                pack.writestr(notice, source.read(notice), compress_type=ZIP_DEFLATED)
                        if name == "Studio-Synths-v1.zip":
                            pack.writestr("sources.json", source.read("sources.json"), compress_type=ZIP_DEFLATED)
                        if name in ("studio-kits.zip", "room-kits.zip", "accent-players.zip",
                                    "session-colors.zip", "country-bows.zip", "country-strings.zip",
                                    "country-upright.zip"):
                            for notice in source.namelist():
                                if not notice.endswith(".flac") and notice != "index.json":
                                    pack.writestr(notice, source.read(notice), compress_type=ZIP_DEFLATED)
                        for f in files:
                            if f in packs:
                                raise ValueError(f"Ambiguous sample: {f}")
                            packs[f] = key
                            pack.writestr(f,source.read(f))
            engine.write(index,"sib_studio/data/"+name)
            index.unlink()
        packs.update(gm_bank.split_packs(engine, OUT/"packs"))
        engine.writestr("samples.json",json.dumps(packs))
        engine.write(MOBILE/"studio.py","studio.py")
    keep = set(packs.values())
    for old in (OUT/"packs").glob("*.zip"):
        if old.stem not in keep:
            old.unlink()
    print(len(packs), "recorded samples")


def catalog():
    sys.path.insert(0, str(ROOT))
    from sib_studio.core.beatgen import workstation
    from sib_studio import __version__, CREATORS, DEDICATION
    info = dict(workstation.catalog(), version=__version__, creators=CREATORS, dedication=DEDICATION)
    (OUT/"catalog.json").write_text(json.dumps(info,ensure_ascii=False),encoding="utf8")


def pack_revision(path):
    """Keep unchanged recordings available offline across app rebuilds.

    ZIP creation times change even when every player, layer and license
    is identical. Identify the contents, including the names of the files.
    """
    result = hashlib.sha256()
    with ZipFile(path) as pack:
        for name in sorted(pack.namelist()):
            result.update(name.encode("utf8") + b"\0")
            result.update(hashlib.sha256(pack.read(name)).digest())
    return result.hexdigest()[:24]


def main():
    for folder in (RUNTIME,OUT/"runtime",OUT/"packs"):
        folder.mkdir(parents=True,exist_ok=True)
    if "--ui" not in sys.argv:
        fetch("pyodide-lock.json")
        packages=json.loads((RUNTIME/"pyodide-lock.json").read_bytes())["packages"]
        for name in ("numpy","scipy","soundfile","cffi","pycparser","libopenblas"):
            row=packages[name]
            PIN[row["file_name"]]=row["sha256"]
        with ThreadPoolExecutor(4) as workers:
            list(workers.map(fetch, PIN))
        catalog()
        engine_bundle()
    # The lyric notebook needs only standard Python and its own small word bank.
    with ZipFile(OUT/"writing.zip", "w", ZIP_DEFLATED) as z:
        for mod in ("__init__", "lyrics", "writing", "flow",
                    "beatgen/__init__", "beatgen/verse_book", "beatgen/flow_coach", "beatgen/line_edit",
                    "beatgen/personal_phrase", "beatgen/section_coach"):
            src = ROOT/"sib_studio/core"/(mod+".py")
            z.write(src, src.relative_to(ROOT).as_posix())
        for name in ("cmudict.dict.gz", "word_freq.txt.gz"):
            z.write(DATA/name, "sib_studio/data/"+name)
        z.write(MOBILE/"notebook.py", "notebook.py")
    for f in MOBILE.iterdir():
        if f.is_file() and f.suffix in (".html",".js",".css",".webmanifest",".png",".webp",".svg",".txt"):
            shutil.copyfile(f,OUT/f.name)
    for name in ("cd.png", "tape.png", "haze.webp"):
        shutil.copyfile(ROOT/"assets/brand/booth"/name, OUT/name)
    for f in ("Session-credits.txt","Cabinet-credits.txt","CMUDICT_LICENSE.txt","WORD_FREQ_LICENSE.txt"):
        shutil.copyfile(DATA/f,OUT/f)
    credits = [ROOT/"docs"/f for f in ("STUDIO_PLAYERS.md", "SESSION_COLORS.md", "ACCENT_PLAYERS.md")]
    credits.extend((DATA/"Studio-Kits-credits.txt", DATA/"Room-Kits-credits.txt"))
    with ZipFile(DATA/"country-bows.zip") as bows:
        notes = bows.read("Country-Bows-credits.txt").decode("utf-8")
    with ZipFile(DATA/"country-strings.zip") as strings:
        notes += "\n\n"+strings.read("Country-Strings-credits.txt").decode("utf-8")
    with ZipFile(DATA/"country-upright.zip") as upright:
        notes += "\n\n"+upright.read("Country-Upright-credits.txt").decode("utf-8")
    (OUT/"Studio-players-credits.txt").write_text(
        "\n\n".join([path.read_text(encoding="utf-8") for path in credits] + [notes]), encoding="utf-8")
    (OUT/".nojekyll").touch()
    manifest = {p.relative_to(OUT).as_posix():p.stat().st_size for p in sorted(OUT.rglob("*"))
                if p.is_file() and p.name not in ("files.json","sw.js",".nojekyll")}
    (OUT/"files.json").write_text(json.dumps(manifest),encoding="utf8")
    if (MOBILE/"sw.js").exists():
        version=hashlib.sha256((MOBILE/"sw.js").read_bytes())
        library = {}
        for name in manifest:
            version.update(name.encode())
            digest = hashlib.sha256((OUT/name).read_bytes()).digest()
            version.update(digest)
            if name.startswith("packs/") and name.endswith(".zip"):
                library[name] = pack_revision(OUT/name)
            elif name.startswith("runtime/") and name != "runtime/fflate.js":
                library[name] = digest.hex()[:24]
        worker = (MOBILE/"sw.js").read_text(encoding="utf8").replace("__BUILD__",version.hexdigest()[:16])
        worker = worker.replace("/*__LIBRARY__*/{}", json.dumps(library, separators=(",", ":")))
        (OUT/"sw.js").write_text(worker, encoding="utf8")
    print(OUT)


if __name__=="__main__":
    main()
