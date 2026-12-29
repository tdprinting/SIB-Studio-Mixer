"""Read dry vocal performances without opening another studio session or its effects."""
from __future__ import annotations

import json
from dataclasses import dataclass
from math import gcd, isfinite
from pathlib import Path, PureWindowsPath
import stat
import subprocess
import tempfile

import numpy as np
import soundfile as sf

from . import audio_io
from .project import Clip, Project, PROJECT_EXT

MAX_SECONDS = 600
_MAX_JSON = 16 * 1024**2
_EXTRA_FORMATS = {".m4a": "mov", ".aac": "aac", ".wma": "asf"}
_TOO_LONG = "This vocal exceeds 10 minutes including its lead-in. Choose an individual clip or a shorter recording."
_MISSING = "Vocal media unavailable. Restore the project's Audio folder or select another take."
_SHORT = "Part of the selected take is missing. Restore its complete recording or choose another take."


@dataclass(frozen=True)
class TakeInfo:
    id: str
    label: str
    name: str
    kind: str                      # track, clip or file
    track_id: str | None
    clip_id: str | None
    duration_s: float | None
    start_s: float                 # original timeline position of frame zero
    muted: bool
    bpm: float | None


@dataclass(frozen=True)
class VocalTake(TakeInfo):
    audio: np.ndarray              # independent, stereo float32
    sr: int
    beat_offset_s: float           # original bar one, relative to frame zero (can be negative)
    time_sig: int
    key_root: int | None
    key_scale: str | None
    markers: tuple[tuple[float, str, str], ...]  # relative seconds, caption, kind


def _text(value, default):
    return (" ".join(value.split())[:100] if isinstance(value, str) else "") or default


def _integer(n, low=0, high=2**53):
    if not isinstance(n, (int, np.integer)) or isinstance(n, bool) or not low <= n <= high:
        raise ValueError("Invalid sample position or rate in the selected recording.")
    return int(n)


def _number(n):
    if not isinstance(n, (int, float, np.number)) or not isfinite(n):
        raise ValueError("Invalid level or timing in the selected project.")
    return float(n)


def _resample(audio, source_rate, output_rate):
    # The polyphase kernel scales with the reduced ratio. Reject pathological file
    # headers before they can turn a short clip into a very large filter allocation.
    if max(source_rate, output_rate) // gcd(source_rate, output_rate) > 8192:
        raise ValueError("Choose a recording at a standard sample rate such as 44.1 or 48 kHz.")
    return audio_io.resample(audio, source_rate, output_rate)


def _source(source):
    """Snapshot just the fields we read. Never call Project.open, render effects, or populate its cache."""
    if isinstance(source, Project):
        tracks = [dict(vars(t), clips=[vars(c).copy() for c in t.clips]) for t in source.tracks if t.kind == "vocal"]
        return (Path(source.folder), dict(vars(source), tracks=tracks, files=source.pool.files.copy(),
                                           markers=[vars(m).copy() for m in source.markers]),
                source.pool.cache.copy())
    path = Path(source)
    if not path.is_file():
        raise ValueError("Select an existing SIB project or vocal recording.")
    if path.suffix.lower() != PROJECT_EXT:
        if path.suffix.lower() not in audio_io.AUDIO_EXTENSIONS:
            raise ValueError("Choose a SIB project or a supported audio recording.")
        return path, None, {}
    with path.open("rb") as f:
        raw = f.read(_MAX_JSON + 1)
    if len(raw) > _MAX_JSON:
        raise ValueError("Project manifest is too large. Export an individual dry vocal instead.")
    try:
        song = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError("This SIB project could not be read.") from exc
    if not isinstance(song, dict) or not isinstance(song.get("tracks"), list) or not isinstance(song.get("files"), dict):
        raise ValueError("Choose a SIB project with its audio index.")
    return path.resolve().parent, song, {}


def _choices(path, song):
    if song is None:
        seconds = None
        if path.suffix.lower() not in _EXTRA_FORMATS:
            with sf.SoundFile(path) as f:
                seconds = f.frames / f.samplerate
        yield TakeInfo("file", path.name, path.stem, "file", None, None, seconds, 0., False, None), ()
        return
    rate = _integer(song.get("sr", 44100), 4000, 384000)
    bpm = _number(song["bpm"]) if song.get("bpm") else None
    for i, track in enumerate(song["tracks"]):
        if track.get("kind", "vocal") != "vocal":
            continue
        tid = str(track.get("id", i))
        name = _text(track.get("name"), f"Vocal {i+1}")
        role = _text(track.get("role"), "Vocal")
        muted = bool(track.get("mute"))
        clips = []
        for j, data in enumerate(track.get("clips", ())):
            length = _integer(data["length"])
            if length:
                clip = Clip.from_dict(dict(data, id=str(data.get("id", j)), start=_integer(data["start"]),
                                           length=length))
                clips.append(clip)
        audible = [c for c in clips if not c.muted]
        if audible:
            seconds = max(c.end for c in audible) / rate
            label = f"{name} · {role} · full track · {seconds:.1f} s" + (" · muted" if muted else "")
            yield TakeInfo("track:"+tid, label, name, "track", tid, None, seconds, 0., muted, bpm), audible
        for c in clips:
            off = muted or bool(c.muted)
            title = _text(c.name, "Clip")
            take = "Comp" if c.is_comp else f"Take {_integer(c.take)}"
            label = f"{name} · {take} · {title} at {c.start/rate:.2f} s" + (" · muted" if off else "")
            yield (TakeInfo(f"clip:{tid}:{c.id}", label, title, "clip", tid, c.id, c.length/rate,
                            c.start/rate, off, bpm), [c])


def _browse(source):
    try:
        path, song, cache = _source(source)
        choices = sorted(_choices(path, song), key=lambda pair: pair[0].muted)
        if len({info.id for info, _ in choices}) != len(choices):
            raise ValueError("Duplicate track or clip identifiers. Export the vocal separately.")
        return path, song, cache, choices
    except (AttributeError, TypeError, KeyError, OverflowError, OSError, RuntimeError) as exc:
        raise ValueError("Could not read this source. Choose a valid SIB project or vocal file.") from exc


def list_takes(project_or_path) -> list[TakeInfo]:
    """List vocal tracks and individual takes. No project audio is read until selection."""
    return [info for info, clips in _browse(project_or_path)[3]]


def _media(folder, info):
    # SIB always imports a copy into Audio. Ignore any project-specified base directory.
    rel = info.get("path") if isinstance(info, dict) else None
    parts = rel.replace("\\", "/").split("/") if isinstance(rel, str) else []
    if (len(parts) < 2 or parts[0].lower() != "audio" or
            any(not p or ":" in p or "\0" in p or p.endswith((" ", ".")) or
                PureWindowsPath(p).is_reserved() for p in parts)):
        raise ValueError("Project recordings must be inside its Audio folder.")
    path = folder
    for part in parts:
        path = path / part
        meta = path.lstat()
        if stat.S_ISLNK(meta.st_mode) or getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Linked audio paths are not supported. Copy the recording into Audio.")
    if not stat.S_ISREG(meta.st_mode) or path.suffix.lower() not in audio_io.AUDIO_EXTENSIONS:
        raise ValueError(_MISSING)
    return path


def _read(folder, files, cache, fid, start, n, rate):
    """Read only the chosen clip span, at the project sample clock."""
    if fid in cache:
        data = np.array(cache[fid][start:start+n], dtype=np.float32, copy=True)
        if data.ndim == 1:
            data = data[:, None]
    else:
        path = _media(folder, files.get(fid))
        # Decoder selection for a saved project is always local libsndfile.
        with sf.SoundFile(path) as f:
            src = _integer(f.samplerate, 4000, 384000)
            _integer(f.channels, 1, 2)
            if src == rate:
                if start + n > f.frames:
                    raise ValueError(_SHORT)
                f.seek(start)
                data = f.read(n, dtype="float32", always_2d=True)
            else:
                # Whole-second boundaries align both resampling grids, even for a nonzero src_in.
                second = max(0, start // rate - 1)
                first = second * src
                last = min(f.frames, ((start+n-1)//rate + 2) * src)
                if first >= last:
                    raise ValueError(_SHORT)
                f.seek(first)
                block = f.read(last-first, dtype="float32", always_2d=True)
                pos = start - second * rate
                data = _resample(block, src, rate)[pos:pos+n]
    if len(data) != n or data.ndim != 2 or data.shape[1] not in (1, 2):
        raise ValueError(_SHORT)
    return data


def _mix(folder, song, cache, clips, rate, start, end):
    """Project.render_track_dry overlap and log fades, calculated only for this window."""
    out = np.zeros((end - start, 2), np.float32)
    for c in clips:  # later takes sit above earlier takes, including a chosen comp
        a, b = max(start, c.start), min(end, c.end)
        if a >= b:
            continue
        lo, hi = a - c.start, b - c.start
        seg = _read(folder, song["files"], cache, c.file_id, _integer(c.src_in) + lo, b-a, rate)
        gain = _number(c.gain_db)
        if abs(gain) > 300:
            raise ValueError("Invalid clip gain in this vocal track.")
        if gain:
            seg *= 10 ** (gain / 20)
        dst = out[a-start:b-start]
        if not (c.fade_in or c.fade_out):
            dst[:] = seg
            continue
        w = np.ones((b-a, 1), np.float32)
        for fade, offset, ramp in ((c.fade_in, lo, w), (c.fade_out, c.length-hi, w[::-1])):
            m = min(_integer(fade), c.length)
            count = min(len(w), m-offset)
            if count > 0:
                x = np.arange(offset, offset+count) / max(1, m-1)
                ramp[:count, 0] *= np.sqrt(x.astype(np.float32))
        dst *= 1 - w
        dst += seg * w
    return out


def _render(read, frames, rate, sr):
    """Process in bounded windows so the only song-sized allocation is the result."""
    if frames > MAX_SECONDS * rate:
        raise ValueError(_TOO_LONG)
    size = (frames * sr + rate - 1) // rate
    out = np.empty((size, 2), np.float32)
    pad = 0 if rate == sr else rate
    for i in range(0, frames, 8 * rate):
        a, b = max(0, i-pad), min(frames, i+8*rate+pad)
        data = read(a, b)
        if len(data) != b - a:
            raise ValueError(_SHORT)
        if pad:
            data = _resample(data, rate, sr)
        pos, trim = i // rate * sr, (i-a) // rate * sr
        window = out[pos:pos+8*sr]
        window[:] = data[trim:trim+len(window)]
    return out


def _file(path, sr):
    fmt = _EXTRA_FORMATS.get(path.suffix.lower())
    if not fmt:
        with sf.SoundFile(path) as f:
            if f.channels not in (1, 2):
                raise ValueError("Choose a mono or stereo vocal recording.")
            def read(a, b):
                f.seek(a)
                return f.read(b-a, dtype="float32", always_2d=True)
            return _render(read, f.frames, _integer(f.samplerate, 4000, 384000), sr)

    # Only for an explicitly selected standalone recording. Never hand project references
    # to a subprocess. Force the input format, disable network protocols and cap both
    # decode time and output size, with an extra second to detect excess audio.
    exe = audio_io.find_ffmpeg()
    if not exe:
        from .phone_audio import decode
        data, limited = decode(path, sr, 2, MAX_SECONDS)
        if limited:
            raise ValueError(_TOO_LONG)
        return data
    args = [exe, "-nostdin", "-v", "error", "-xerror", "-threads", "1", "-filter_threads", "1",
            "-protocol_whitelist", "file",
            "-f", fmt, "-i", str(path.resolve()), "-map", "0:a:0", "-t", str(MAX_SECONDS+1),
            "-ac", "2", "-ar", str(sr), "-f", "f32le", "-"]
    with tempfile.TemporaryFile() as f:
        try:
            subprocess.run(args, check=True, stdout=f, stderr=subprocess.DEVNULL, timeout=90,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.SubprocessError as exc:
            raise ValueError("Could not decode the whole recording. Choose a WAV file instead.") from exc
        if f.tell() > MAX_SECONDS * sr * 8:
            raise ValueError(_TOO_LONG)
        f.seek(0)
        return np.fromfile(f, dtype="<f4").reshape(-1, 2)


def load_take(project_or_path, take_id, sr=44100) -> VocalTake:
    """Return one dry take with its project clock. An explicit clip bypasses mute and overlaps.

    A full track retains leading silence and excludes muted clips. Mixer mute is shown
    to the chooser but does not suppress a track the user explicitly selects.
    """
    sr = _integer(sr, 4000, 96000)
    path, song, cache, choices = _browse(project_or_path)
    selected = next((pair for pair in choices if pair[0].id == take_id), None)
    if not selected:
        raise ValueError("This vocal take is no longer available. Select a take again.")
    info, clips = selected
    try:
        offset, meter, root, scale, markers = 0., 4, None, None, []
        if song is None:
            audio = _file(path, sr)
        else:
            rate = _integer(song.get("sr", 44100), 4000, 384000)
            start = clips[0].start if info.kind == "clip" else 0
            end = max(c.end for c in clips)
            audio = _render(lambda a, b: _mix(path, song, cache, clips, rate, start+a, start+b),
                            end-start, rate, sr)
            offset = _number(song.get("beat_offset_s", 0)) - info.start_s
            meter = _integer(song.get("time_sig", 4), 1, 64)
            if song.get("key_root") is not None:
                root = _integer(song["key_root"], 0, 11)
                scale = _text(song.get("key_scale"), None)
            for marker in song.get("markers", ()):
                pos = _integer(marker["pos"])
                if start <= pos <= end:
                    markers.append(((pos-start)/rate, _text(marker.get("name"), "Marker"),
                                    _text(marker.get("kind"), "cue")))
    except (AttributeError, IndexError, KeyError, TypeError, OverflowError, OSError, RuntimeError) as exc:
        raise ValueError(_MISSING if song else "Unable to read this vocal file. Try a WAV recording.") from exc
    peak = max(audio.max(), -audio.min()) if len(audio) else 0.
    if not np.isfinite(peak):
        raise ValueError("The vocal contains invalid samples. Choose a different recording.")
    if peak < 1e-6:
        raise ValueError("This vocal is silent. Choose a take with audible singing or speech.")
    return VocalTake(**dict(vars(info), duration_s=len(audio)/sr), audio=audio, sr=sr,
                     beat_offset_s=offset, time_sig=meter, key_root=root, key_scale=scale,
                     markers=tuple(sorted(markers)))
