"""Project Manager engine: find songs and summarise them WITHOUT opening them in the studio.

Reads only the .sibproj JSON (fast) for the details card. Audio is touched only when a preview is
asked for: the newest file in Exports/ if there is one, otherwise a rough dry mix of the clips
(no effects) made at a low sample rate.
"""
from __future__ import annotations

import json
import os
import time
import numpy as np

from .analysis import key_name
from .audio_io import AUDIO_EXTENSIONS, load_audio, to_stereo

PROJECT_EXT = ".sibproj"
PREVIEW_SR = 22050


def find_projects(folders, extra_files=()):
    """All .sibproj files under the given folders (2 levels deep) plus extra paths (recent list)."""
    seen, out = set(), []

    def add(p):
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen and os.path.isfile(p):
            seen.add(k)
            out.append(os.path.abspath(p))

    for f in folders:
        if not f or not os.path.isdir(f):
            continue
        for root, dirs, files in os.walk(f):
            depth = os.path.relpath(root, f).count(os.sep)
            if depth >= 2:
                dirs[:] = []
            dirs[:] = [d for d in dirs if d not in ("Audio", "Exports", "Audition")]
            for fn in files:
                if fn.lower().endswith(PROJECT_EXT):
                    add(os.path.join(root, fn))
    for p in extra_files:
        if p and p.lower().endswith(PROJECT_EXT):
            add(p)
    return out


def _folder_size(folder):
    total = 0
    for root, _d, files in os.walk(folder):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total


def fmt_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def exports_of(folder):
    d = os.path.join(folder, "Exports")
    if not os.path.isdir(d):
        return []
    out = []
    for fn in os.listdir(d):
        p = os.path.join(d, fn)
        if os.path.isfile(p) and os.path.splitext(fn)[1].lower() in AUDIO_EXTENSIONS:
            out.append(dict(path=p, name=fn, modified=os.path.getmtime(p), size=os.path.getsize(p)))
    out.sort(key=lambda e: -e["modified"])
    return out


def summarize(path, with_size=True):
    """Everything the Project Manager card shows. Never raises: problems go in 'error'."""
    folder = os.path.dirname(os.path.abspath(path))
    s = dict(path=path, folder=folder, name=os.path.splitext(os.path.basename(path))[0],
             modified=os.path.getmtime(path) if os.path.exists(path) else 0, error="")
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception as e:
        s["error"] = f"Can't read project: {e}"
        return s
    sr = d.get("sr", 44100) or 44100
    tracks = d.get("tracks", [])
    files = d.get("files", {})
    clips = [c for t in tracks for c in t.get("clips", [])]
    end = max((c.get("start", 0) + c.get("length", 0) for c in clips), default=0)
    lyr = d.get("lyrics", {}) or {}
    text = lyr.get("text", "") or ""
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("[")]
    sections = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("[")]
    ana = d.get("analysis") or {}
    missing = [f.get("name", fid) for fid, f in files.items()
               if not os.path.exists(os.path.join(folder, f.get("path", "")))]
    used = {c.get("file_id") for c in clips}
    s.update(
        title=lyr.get("title") or d.get("name") or s["name"],
        artist=lyr.get("artist", ""),
        sr=sr,
        length_s=end / sr,
        bpm=round(float(d.get("bpm", 0) or 0), 1),
        key=key_name(d.get("key_root", 0), d.get("key_scale", "Minor")) if ana or d.get("key_scale") else "",
        analysed=bool(ana),
        a4=float(d.get("a4", 440.0) or 440.0),
        beat_lufs=ana.get("lufs"),
        tracks=[dict(name=t.get("name", ""), kind=t.get("kind", "vocal"), role=t.get("role", ""),
                     clips=len(t.get("clips", [])), mute=t.get("mute", False), color=t.get("color", "#3f8cff"),
                     fx=len([e for e in t.get("fx", []) if e.get("enabled", True)]))
                for t in tracks],
        n_vocal=sum(1 for t in tracks if t.get("kind") == "vocal" and t.get("clips")),
        n_beat=sum(1 for t in tracks if t.get("kind") == "beat" and t.get("clips")),
        n_clips=len(clips),
        n_takes=max((c.get("take", 1) for c in clips), default=0),
        markers=[m.get("name", "") for m in d.get("markers", [])],
        lyric_lines=len(lines),
        lyric_words=sum(len(ln.split()) for ln in lines),
        sections=sections,
        lyrics_preview="\n".join(text.strip().splitlines()[:16]),
        n_audio_files=len(files),
        unused_audio=len([fid for fid in files if fid not in used]),
        missing=missing,
        exports=exports_of(folder),
        has_audition=os.path.isdir(os.path.join(folder, "Audition")) and bool(os.listdir(os.path.join(folder, "Audition"))),
    )
    if with_size:
        s["size"] = _folder_size(folder)
    return s


def status_line(s):
    """One-line label for the list."""
    if s.get("error"):
        return "⚠ can't read"
    bits = []
    if s.get("key"):
        bits.append(s["key"])
    if s.get("bpm"):
        bits.append(f"{s['bpm']:.0f} BPM")
    L = int(round(s.get("length_s", 0)))
    bits.append(f"{L // 60}:{L % 60:02d}")
    bits.append(f"{s.get('n_vocal', 0)} vocal trk")
    if s.get("exports"):
        bits.append("exported")
    if s.get("missing"):
        bits.append(f"⚠ {len(s['missing'])} missing")
    return "  ·  ".join(bits)


def fmt_when(ts):
    if not ts:
        return ""
    age = time.time() - ts
    if age < 3600:
        return f"{max(1, int(age // 60))} min ago"
    if age < 86400:
        return f"{int(age // 3600)} h ago"
    if age < 86400 * 7:
        return f"{int(age // 86400)} days ago"
    return time.strftime("%d %b %Y", time.localtime(ts))


def rough_mix(path, max_seconds=None, sr=PREVIEW_SR):
    """Dry sum of every unmuted clip (track volume, clip gain, fades), no effects. Returns (audio, sr)."""
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    folder = os.path.dirname(os.path.abspath(path))
    psr = d.get("sr", 44100) or 44100
    files = d.get("files", {})
    tracks = d.get("tracks", [])
    solo = any(t.get("solo") for t in tracks)
    clips = [(t, c) for t in tracks for c in t.get("clips", [])
             if not t.get("mute") and (not solo or t.get("solo")) and not c.get("muted")]
    end = max((c["start"] + c["length"] for _, c in clips), default=0)
    n = int(end / psr * sr)
    if max_seconds:
        n = min(n, int(max_seconds * sr))
    mix = np.zeros((max(n, 1), 2), np.float32)
    cache = {}
    for t, c in clips:
        fid = c.get("file_id")
        if fid not in files:
            continue
        if fid not in cache:
            p = os.path.join(folder, files[fid]["path"])
            if not os.path.exists(p):
                cache[fid] = None
                continue
            a, _ = load_audio(p, target_sr=sr)
            cache[fid] = to_stereo(a)
        src = cache[fid]
        if src is None:
            continue
        r = sr / psr
        s0, i0, ln = int(c["start"] * r), int(c.get("src_in", 0) * r), int(c["length"] * r)
        if s0 >= n:
            continue
        seg = src[i0: i0 + ln].copy()
        seg = seg[: max(0, n - s0)]
        if not len(seg):
            continue
        g = 10 ** ((t.get("volume_db", 0) + c.get("gain_db", 0)) / 20)
        fi, fo = int(c.get("fade_in", 0) * r), int(c.get("fade_out", 0) * r)
        if fi > 0:
            k = min(fi, len(seg))
            seg[:k] *= np.linspace(0, 1, k, dtype=np.float32)[:, None]
        if fo > 0:
            k = min(fo, len(seg))
            seg[-k:] *= np.linspace(1, 0, k, dtype=np.float32)[:, None]
        pan = float(t.get("pan", 0))
        seg[:, 0] *= g * min(1.0, 1 - pan)
        seg[:, 1] *= g * min(1.0, 1 + pan)
        mix[s0: s0 + len(seg)] += seg
    peak = float(np.max(np.abs(mix))) if len(mix) else 0
    if peak > 0.98:
        mix *= 0.98 / peak
    return mix, sr


def preview_audio(summary, max_seconds=60):
    """(audio, sr, label): newest export if there is one, else the rough dry mix."""
    ex = summary.get("exports") or []
    if ex:
        try:
            a, sr = load_audio(ex[0]["path"], target_sr=PREVIEW_SR)
            return a[: int(max_seconds * sr)], sr, f"export: {ex[0]['name']}"
        except Exception:
            pass
    a, sr = rough_mix(summary["path"], max_seconds)
    return a, sr, "rough mix (no effects)"


def peaks(audio, bins=400):
    mono = np.abs(audio).mean(axis=1) if audio.ndim == 2 else np.abs(audio)
    if not len(mono):
        return []
    spb = max(1, len(mono) // bins)
    n = (len(mono) // spb) * spb
    p = mono[:n].reshape(-1, spb).max(axis=1)
    top = float(p.max()) or 1.0
    return (p / top * 100).round().astype(int).tolist()
