"""Beat library: keep all your beats in one place and drop them into any song.

The library lives in %APPDATA%/SIB Studio Mixer/beats. Adding a beat copies the file in
(original format, untouched) and writes a JSON card next to it with the beat's key, BPM,
tuning, loudness, length and a small waveform, so the list can be searched, filtered by
"fits my key" / BPM range, and previewed without re-analysing anything.
"""
from __future__ import annotations

import json
import os
import shutil
import time
import uuid
import numpy as np

from . import analysis
from .audio_io import AUDIO_EXTENSIONS, load_audio, to_mono

ANALYSIS_SR = 22050          # key / tempo detection doesn't need more, and it's 2x faster
PEAK_BINS = 300              # points in the mini waveform stored on each card


def library_dir():
    from .paths import app_dir
    return app_dir("beats")


def _meta_path(bid):
    return os.path.join(library_dir(), f"{bid}.json")


def audio_path(meta):
    return os.path.join(library_dir(), meta["file"])


def is_library_file(path):
    try:
        return os.path.commonpath([os.path.abspath(path), library_dir()]) == library_dir()
    except ValueError:      # different drives on Windows
        return False


def meta_for_file(path):
    """The card for a file that lives in the library (used when a beat is dragged out)."""
    base = os.path.basename(path)
    return next((m for m in list_beats() if m["file"] == base), None)


def _analyse(path):
    x, sr = load_audio(path, target_sr=ANALYSIS_SR)
    mono = to_mono(x)
    r = analysis.analyze_beat(x, sr)
    spb = max(1, len(mono) // PEAK_BINS)
    n = (len(mono) // spb) * spb
    peaks = np.abs(mono[:n]).reshape(-1, spb).max(axis=1) if n else np.zeros(0)
    top = float(peaks.max()) if len(peaks) else 1.0
    peaks = (peaks / (top or 1.0) * 100).round().astype(int).tolist()
    return dict(bpm=round(float(r.bpm), 1), key_root=int(r.key.get("root", 0)), key_scale=r.key.get("scale", "Minor"),
                key=r.key.get("name", ""), key_confidence=round(float(r.key.get("confidence", 0)), 2),
                a4=float(r.a4_hz), lufs=round(float(r.lufs), 1), length_s=round(r.duration_s, 2), peaks=peaks)


def add_beat(path, name=None, producer="", tags="", analyse=True):
    """Copy an audio file into the library and write its card. Returns the card (dict)."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in AUDIO_EXTENSIONS:
        raise ValueError(f"Not an audio file: {os.path.basename(path)}")
    bid = uuid.uuid4().hex[:12]
    fname = f"{bid}{ext}"
    dst = os.path.join(library_dir(), fname)
    shutil.copy2(path, dst)
    meta = dict(id=bid, file=fname, name=name or os.path.splitext(os.path.basename(path))[0],
                producer=producer, tags=tags, source=os.path.abspath(path),
                added=time.strftime("%Y-%m-%d %H:%M"), favorite=False, uses=0, last_used="",
                bpm=0.0, key="", key_root=0, key_scale="", key_confidence=0.0, a4=440.0, lufs=0.0,
                length_s=0.0, peaks=[])
    if analyse:
        try:
            meta.update(_analyse(dst))
        except Exception as e:  # keep the beat even if analysis fails (e.g. MP3 without FFmpeg)
            meta["analysis_error"] = str(e)
    _write(meta)
    return meta


def find_audio_files(folder):
    out = []
    for root, _dirs, files in os.walk(folder):
        out += [os.path.join(root, f) for f in sorted(files) if os.path.splitext(f)[1].lower() in AUDIO_EXTENSIONS]
    return out


def already_added(path):
    src = os.path.abspath(path)
    return any(m.get("source") == src for m in list_beats())


def _write(meta):
    tmp = _meta_path(meta["id"]) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=1)
    os.replace(tmp, _meta_path(meta["id"]))


def key_fit(root, scale, proj_root, proj_scale):
    """How well a beat's key sits with the song's key: 'same', 'relative', 'close' or ''."""
    if not scale or not proj_scale:
        return ""
    if root == proj_root and scale == proj_scale:
        return "same"
    # compare on the circle of fifths using each key's relative major
    a = (root + 3) % 12 if scale == "Minor" else root
    b = (proj_root + 3) % 12 if proj_scale == "Minor" else proj_root
    if a == b:
        return "relative"
    d = (a - b) * 7 % 12
    return "close" if min(d, 12 - d) == 1 else ""


def list_beats(search="", favorites_only=False, bpm_min=0, bpm_max=0, fits_key=None, sort="name"):
    """fits_key: (root, scale) of the song to keep only beats in the same/relative/neighbouring key."""
    out = []
    d = library_dir()
    for fn in os.listdir(d):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, fn), encoding="utf-8") as fh:
                m = json.load(fh)
        except Exception:
            continue
        if not os.path.exists(os.path.join(d, m.get("file", ""))):
            continue
        if favorites_only and not m.get("favorite"):
            continue
        bpm = m.get("bpm") or 0
        if bpm_min and bpm and bpm < bpm_min:
            continue
        if bpm_max and bpm and bpm > bpm_max:
            continue
        if fits_key and not key_fit(m.get("key_root", 0), m.get("key_scale", ""), *fits_key):
            continue
        hay = f"{m.get('name', '')} {m.get('producer', '')} {m.get('tags', '')} {m.get('key', '')}".lower()
        if search and not all(w in hay for w in search.lower().split()):
            continue
        out.append(m)
    keys = {
        "name": lambda m: m.get("name", "").lower(),
        "bpm": lambda m: m.get("bpm") or 999,
        "key": lambda m: (m.get("key_root", 0), m.get("key_scale", "")),
        "newest": lambda m: m.get("added", ""),
        "most used": lambda m: -m.get("uses", 0),
    }
    rev = sort == "newest"
    out.sort(key=keys.get(sort, keys["name"]), reverse=rev)
    out.sort(key=lambda m: not m.get("favorite"))          # favourites always on top (stable sort)
    return out


def get(bid):
    with open(_meta_path(bid), encoding="utf-8") as fh:
        return json.load(fh)


def update_meta(bid, **kw):
    m = get(bid)
    m.update(kw)
    _write(m)
    return m


def mark_used(bid):
    m = get(bid)
    return update_meta(bid, uses=m.get("uses", 0) + 1, last_used=time.strftime("%Y-%m-%d %H:%M"))


def reanalyse(bid):
    m = get(bid)
    m.pop("analysis_error", None)
    m.update(_analyse(audio_path(m)))
    _write(m)
    return m


def delete_beat(bid):
    m = get(bid)
    for p in (audio_path(m), _meta_path(bid)):
        if os.path.exists(p):
            os.remove(p)


def load_preview(meta, sr, seconds=None):
    a, _ = load_audio(audio_path(meta), target_sr=sr)
    return a[: int(seconds * sr)] if seconds else a
