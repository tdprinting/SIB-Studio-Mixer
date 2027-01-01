"""Read a mono analysis guide with bounded decoding and no persistent audio."""
from __future__ import annotations

import os
import subprocess

import numpy as np

from ..core import audio_io
from ..core.beatgen import reference


def _stream(frames, source_rate, rate, read):
    """Whole-second overlap keeps a resampler transient outside every join."""
    n = min(rate*reference.MAX_SECONDS, (frames*rate+source_rate-1)//source_rate)
    mono = np.empty(n, np.float32)
    truncated = frames > source_rate*reference.MAX_SECONDS
    for start in range(0, (n+rate-1)//rate, 6):
        first = max(0, start-1)
        a, b = first*source_rate, min(frames, (start+7)*source_rate)
        part = read(a,b)
        if len(part) != b-a:
            raise ValueError("The recording ended unexpectedly. Choose a complete audio file.")
        x = audio_io.to_mono(part)
        if rate != source_rate:
            x = audio_io.resample(x, source_rate, rate)[:,0]
        dest = mono[start*rate:(start+6)*rate]
        offset = (start-first)*rate
        dest[:] = x[offset:offset+len(dest)]
    return mono, truncated


def _mpeg(handle, rate):
    """MP3 duration can be a bitrate estimate. Use the actual decoded end.

    Keep one second on each side of a six-second block for resampling.
    Reading forward also avoids restarting the bit reservoir at every seek.
    The extra sample distinguishes an exact-length song from a clipped one.
    """
    source = handle.samplerate
    limit = reference.MAX_SECONDS*source
    out = []
    carry = np.empty(0, np.float32)
    consumed = 0
    for start in range(0, limit, 6*source):
        begin = max(0, start-source)
        count = min(start+7*source, limit+1) - consumed
        raw = handle.read(count, dtype="float32", always_2d=True)
        n = len(raw)
        consumed += n
        block = np.concatenate((carry, audio_io.to_mono(raw[:, :2]))) if n else carry
        end = min(consumed, start+6*source, limit)
        if end <= start:
            break
        carry = block[start+5*source-begin:].copy()
        if rate != source:
            block = audio_io.resample(block, source, rate)[:, 0]
        first = (start-begin)*rate//source
        frames = (end-start)*rate//source
        out.append(block[first:first+frames].copy())
        if consumed <= end:
            break
    return (np.concatenate(out) if out else np.empty(0, np.float32)), consumed > limit


def file_mono(path, rate):
    sf = audio_io.sf
    if sf is not None:
        try:
            handle = sf.SoundFile(path)
        except (OSError, RuntimeError):
            handle = None
        if handle is not None:
            with handle:
                if handle.channels > 8 or not 4000 <= handle.samplerate <= 384000:
                    raise ValueError("Choose a mono or stereo recording at a standard sample rate.")
                if getattr(handle, "format", "") == "MP3":
                    return _mpeg(handle, rate)
                def read(a,b):
                    handle.seek(a)
                    return handle.read(b-a, dtype="float32", always_2d=True)[:, :2]
                return _stream(handle.frames, handle.samplerate, rate, read)
    limit = reference.MAX_SECONDS
    exe = audio_io.find_ffmpeg()
    if exe:
        # Local input with network protocols disabled. Request just
        # enough additional audio to detect a shortened ending.
        cmd = [exe, "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
               "-threads", "1", "-i", os.path.abspath(path), "-t", str(limit+1),
               "-vn", "-sn", "-dn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "pipe:1"]
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            raise ValueError("Could not decode the selected audio.")
        data = np.frombuffer(result.stdout, dtype="<f4")
        return data[:rate*limit], len(data) > rate*limit
    data, limited = audio_io.decode_memo(path, rate, 1, limit+1)
    return audio_io.to_mono(data[:rate*limit]), limited or len(data) > rate*limit


def song_mono(project, rate):
    from ..core import automatch, dsp
    tracks = automatch.active_beats(project)
    clips = [c for track in tracks for c in track.clips if not c.muted and c.length]
    if not clips:
        raise ValueError("Load a beat before using the current song.")
    start = min(c.start for c in clips)
    frames = max(c.end for c in clips)-start

    def read(a,b):
        part = np.zeros((b-a,2), np.float32)
        for track in tracks:
            _, x = project.render_track_dry(track,start+a,start+b)
            gain = np.asarray(dsp.pan_gains(track.pan),np.float32)*dsp.db_to_lin(track.volume_db)
            part += x*gain
        return part
    return _stream(frames, project.sr, rate, read)


def measure(data, rate, truncated=False, progress=None, *, kit=False):
    features, hits = reference.analyse(data, rate, progress, kit=kit)
    if truncated:
        features.pop("shape", None)
        features["truncated"] = True
    return features, hits


def collection(items, previous, *, resolve=None, progress=None, cancelled=None):
    """Stage complete, audio-free guides. A cancelled batch has no result."""
    from ..core.beatgen import director_memory, study_book

    fresh = []
    counts = {"duplicate": 0, "skipped": 0, "remaining": 0}
    total = len(items)
    for i, item in enumerate(items):
        if cancelled and cancelled():
            return None
        if len(previous)+len(fresh) >= director_memory.LIMIT:
            counts["remaining"] = total-i
            break
        def report(text, fraction):
            if progress:
                progress(f"{i+1} of {total} · {text}", (i+fraction)/total)
        report("Reading song…", 0.)
        try:
            path = resolve(item) if resolve else item
            audio, truncated = file_mono(path, reference.TSR)
            try:
                if truncated:
                    counts["skipped"] += 1
                    continue
                if cancelled and cancelled():
                    return None
                features, _ = measure(audio, reference.TSR, progress=report, kit=False)
            finally:
                del audio
            row = study_book.one(features)
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError):
            counts["skipped"] += 1
            continue
        if study_book.known(previous, row) or study_book.known(fresh, row):
            counts["duplicate"] += 1
        else:
            fresh.append(row)
    if cancelled and cancelled():
        return None
    return fresh, counts
