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
    packs = {}
    with ZipFile(OUT/"engine.zip", "w", ZIP_DEFLATED) as engine:
        core = ROOT/"sib_studio/core"
        paths = [core/(name+".py") for name in ("__init__", "render_dsp", "analysis", "audio_io",
                 "native_quiet", "dsp", "paths", "beat_arrange")]
        for src in [ROOT/"sib_studio/__init__.py", *paths, *sorted((core/"beatgen").glob("*.py")),
                    DATA/"Greenback.wav", DATA/"vocal-phrases.zip"]:
            engine.write(src, src.relative_to(ROOT).as_posix())
        for name in ("session-v1.zip", "session-players.zip"):
            path = DATA/name
            index = OUT/name
            with ZipFile(path) as source, ZipFile(index,"w",ZIP_DEFLATED) as mini:
                for item in source.namelist():
                    if not item.endswith(".flac"):
                        mini.writestr(item,source.read(item))
                for group, rows in json.loads(source.read("index.json")).items():
                    key = ("p-" if name=="session-players.zip" else "s-")+group
                    if not all(c.isalnum() or c in "_-" for c in key):
                        raise ValueError(key)
                    files = sorted({f for _,_,f in rows})
                    with ZipFile(OUT/"packs"/(key+".zip"),"w") as pack:
                        for f in files:
                            packs[f] = key
                            pack.writestr(f,source.read(f))
            engine.write(index,"sib_studio/data/"+name)
            index.unlink()
        engine.writestr("samples.json",json.dumps(packs))
        engine.write(MOBILE/"studio.py","studio.py")
    print(len(packs), "recorded samples")


def catalog():
    sys.path.insert(0, str(ROOT))
    from sib_studio.core.beatgen import engine as E, theory, rhythm, voices, session, ambience, production, synth_palette
    from sib_studio import __version__
    info = dict(version=__version__, presets=E.BEAT_PRESETS,
                styles={k:v["name"] for k,v in E.D.STYLES.items()},
                sounds={"live:"+k:v[0] for k,v in session.INSTRUMENTS.items()},
                kits={"kit:"+k:v.name for k,v in session.KITS.items()},
                scales=list(theory.SCALES), forms={k:v[0] for k,v in E.SONG_FORMS.items()},
                flows=E.song_flow.CHOICES, fills=rhythm.FILL_MODES, bass=rhythm.BASS_MODES,
                density=E.balance.DENSITY, ambience=ambience.SCENES,
                ambienceLevels=ambience.LEVELS, vocals=voices.MODES,
                credit=voices.CREDIT, moods=list(theory.MOODS),
                directions={k:v.name for k,v in production.DIRECTIONS.items()},
                progressions=theory.NAMED_PROGRESSIONS, qualities=theory.QUALITY_LABELS,
                synths=list(synth_palette.PATCHES))
    (OUT/"catalog.json").write_text(json.dumps(info,ensure_ascii=False),encoding="utf8")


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
        for mod in ("__init__", "lyrics", "writing", "flow"):
            src = ROOT/"sib_studio/core"/(mod+".py")
            z.write(src, src.relative_to(ROOT).as_posix())
        for name in ("cmudict.dict.gz", "word_freq.txt.gz"):
            z.write(DATA/name, "sib_studio/data/"+name)
        z.write(MOBILE/"notebook.py", "notebook.py")
    for f in MOBILE.iterdir():
        if f.is_file() and f.suffix in (".html",".js",".css",".webmanifest",".png",".svg",".txt"):
            shutil.copyfile(f,OUT/f.name)
    for f in ("Session-credits.txt","Cabinet-credits.txt","CMUDICT_LICENSE.txt","WORD_FREQ_LICENSE.txt"):
        shutil.copyfile(DATA/f,OUT/f)
    (OUT/".nojekyll").touch()
    manifest = {p.relative_to(OUT).as_posix():p.stat().st_size for p in sorted(OUT.rglob("*"))
                if p.is_file() and p.name not in ("files.json","sw.js",".nojekyll")}
    (OUT/"files.json").write_text(json.dumps(manifest),encoding="utf8")
    if (MOBILE/"sw.js").exists():
        version=hashlib.sha256((MOBILE/"sw.js").read_bytes())
        for name in manifest:
            version.update(name.encode())
            version.update(hashlib.sha256((OUT/name).read_bytes()).digest())
        (OUT/"sw.js").write_text((MOBILE/"sw.js").read_text(encoding="utf8").replace("__BUILD__",version.hexdigest()[:16]),encoding="utf8")
    print(OUT)


if __name__=="__main__":
    main()
