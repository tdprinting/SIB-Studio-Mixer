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
from .audio_io import AUDIO_EXTENSIONS, load_audio, read_window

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
             modified=0, error="")
    try:
        s["modified"] = os.path.getmtime(path)
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return _details(s.copy(), d, folder, with_size)
    except Exception as e:
        # One damaged session or a folder moved during the scan should
        # never prevent the user from opening the other songs.
        s["error"] = f"Can't read project. {e}"
        return s


def _details(s, d, folder, with_size):
    if not isinstance(d, dict) or not isinstance(d.get("tracks", []), list):
        raise ValueError("Expected a SIB session with tracks.")
    sr = int(d.get("sr", 44100))
    if sr <= 0:
        raise ValueError("Invalid sample rate.")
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
               if not os.path.isfile(os.path.join(folder, f.get("path", "")))]
    shared = sum(name.lower().endswith(PROJECT_EXT) for name in os.listdir(folder)) > 1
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
        exports=exports_of(folder), shared_folder=shared,
        has_audition=os.path.isdir(os.path.join(folder, "Audition")) and bool(os.listdir(os.path.join(folder, "Audition"))),
    )
    if (not all(np.isfinite(s[k]) for k in ("length_s", "bpm", "a4"))
            or not isinstance(s["title"], str) or not isinstance(s["artist"], str)):
        raise ValueError("Invalid song information.")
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
    """Preview the same dry takes, faders and fades as the editor, without caching whole recordings."""
    from . import dsp
    from .project import Project

    song = Project.open(path)
    ratio = sr / song.sr
    tracks = song.audible_tracks()
    end = 0
    for track in tracks:
        # This private preview is never saved. Round adjacent edit boundaries
        # together, retaining the original end of a fade beyond the preview.
        usable = []
        for clip in track.clips:
            if clip.muted or clip.length <= 0 or clip.file_id not in song.pool.files:
                continue
            stop = round(clip.end * ratio)
            if stop <= 0 or max_seconds is not None and clip.start >= max_seconds * song.sr:
                continue
            if not os.path.isfile(song.pool.path(clip.file_id)):
                continue
            # Shared absolute boundaries keep adjoining pieces of a split
            # crossfade on the same ramp, including non-integer preview rates.
            front, fade_in = clip.fade_curve("fade_in")
            back, fade_out = clip.fade_curve("fade_out")
            origin = round((clip.start - front) * ratio)
            finish = round((clip.end + back) * ratio)
            # A split changes both absolute positions, but never their
            # difference. Round that once to avoid skipping/repeating a frame.
            source_shift = round((clip.src_in - clip.start) * ratio)
            clip.start = round(clip.start * ratio)
            clip.length = stop - clip.start
            clip.src_in = max(0, clip.start + source_shift)
            clip.set_fade_window("fade_in", clip.start - origin, round(fade_in * ratio))
            clip.set_fade_window("fade_out", finish - stop, round(fade_out * ratio))
            usable.append(clip)
            end = max(end, stop)
        track.clips = usable
    if max_seconds is not None:
        end = min(end, round(max_seconds * sr))
    mix = np.zeros((max(1, end), 2), np.float32)

    def read(fid, start, length):
        return read_window(song.pool.path(fid), start, length, sr)

    for track in tracks:
        if not track.clips:
            continue
        start = max(0, min(c.start for c in track.clips))
        off, data = song.render_track_dry(track, start, min(track.end, end), reader=read)
        if not len(data):
            continue
        if track.automation:
            points = [(t*ratio, db) for t, db in track.automation]
            data *= song.automation_gain(points, off, len(data))[:, None]
        gain = dsp.db_to_lin(track.volume_db + song.master_volume_db)
        data *= np.asarray(dsp.pan_gains(track.pan), np.float32) * gain
        mix[off:off+len(data)] += data
        del data
    peak = float(np.max(np.abs(mix)))
    if peak > .98:
        mix *= .98 / peak
    return mix, sr


def preview_audio(summary, max_seconds=60):
    """Use an unambiguous exported master or preview this session's dry mix."""
    ex = summary.get("exports") or []
    if ex and not summary.get("shared_folder"):
        try:
            source = ex[0]["path"]
            if max_seconds is None:  # Project Manager plays the complete export.
                a, _ = load_audio(source, target_sr=PREVIEW_SR)
            else:
                a = read_window(source, 0, int(max_seconds * PREVIEW_SR), PREVIEW_SR)
            if len(a):
                return a, PREVIEW_SR, f"export: {ex[0]['name']}"
        except (OSError, ValueError, RuntimeError):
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
