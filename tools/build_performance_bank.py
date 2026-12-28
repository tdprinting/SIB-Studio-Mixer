"""Build the optional offline player articulations using the v1 source pins and mastering."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from time import sleep
from zipfile import ZipFile, ZipInfo

from build_session_bank import CACHE, DEST, SOURCES, original, prepare


def encode(item):
    for attempt in range(4):
        try:
            return prepare(item)
        except OSError:
            if attempt == 3:
                raise
            sleep(2**attempt)


def main():
    rows = json.loads(Path(__file__).with_name("performances.json").read_bytes())
    items = [(name, group["source"], file, key, layer, i)
             for name, group in rows.items()
             for i, (file, key, layer) in enumerate(group["takes"])]
    index = {}
    dest = CACHE / "session-players.zip"
    CACHE.mkdir(parents=True, exist_ok=True)
    with ZipFile(dest, "w") as bank, ThreadPoolExecutor(4) as workers:
        for name, key, layer, path, data in workers.map(encode, items):
            member = "players/" + path
            bank.writestr(ZipInfo(member), data)
            index.setdefault(name, []).append([key, layer, member])
        pins = {d["source"]: SOURCES["revisions"][d["source"]] for d in rows.values()}
        bank.writestr(ZipInfo("index.json"), json.dumps(index))
        bank.writestr(ZipInfo("sources.json"), json.dumps(dict(revisions=pins, recordings=rows)))
        bank.writestr(ZipInfo("CC0.txt"), original("sgossner/VCSL", "LICENSE").read_bytes())
    final = DEST.with_name(dest.name)
    dest.replace(final)
    print(len(items), "performances in", final, final.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
