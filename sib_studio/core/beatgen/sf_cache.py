"""Unpack a compressed SoundFont (.sf3) into a plain .sf2 once, so the Beat Maker loads fast.

Why: an .sf3 stores every sample as Ogg Vorbis. tinysoundfont decodes all of them inside one C call that
holds Python's lock (the GIL) for about 14 s, which freezes the whole window even from a helper thread.
A plain .sf2 needs no decoding, so loading it takes about a second.

Here the decoding is done by libsndfile (through `soundfile`), one sample at a time. Its C calls release
the lock, so the window keeps running while this works. The result is cached next to the user's
instruments, named after the source file's size and date, so a new .sf3 makes a new cache.

SF3 layout (MuseScore's sftools): the `smpl` chunk is a row of Ogg streams; in `shdr` each sample's
start/end are BYTE offsets of its stream, its loop points count decoded samples from the sample's own
start, and sampleType has the 0x10 "compressed" flag. ifil is version 3.
"""
from __future__ import annotations

import io
import os
import struct
import threading

import numpy as np

_LOCK = threading.Lock()          # one conversion at a time
PAD = 46                          # SF2 spec: at least 46 zero sample points after every sample


def is_compressed(path):
    return path.lower().endswith(".sf3")


def cache_dir():
    from ..paths import app_dir
    return app_dir("Instruments", "cache", local=True, make=False)


def cache_path(src):
    st = os.stat(src)
    stem = os.path.splitext(os.path.basename(src))[0]
    return os.path.join(cache_dir(), f"{stem}.{st.st_size}.{int(st.st_mtime)}.sf2")


def cached(src):
    """Path of a finished .sf2 for this .sf3, or None."""
    try:
        p = cache_path(src)
    except OSError:
        return None
    return p if os.path.isfile(p) else None


def _chunks(f, start, end):
    off = start
    while off + 8 <= end:
        f.seek(off)
        cid = f.read(4)
        size = struct.unpack("<I", f.read(4))[0]
        yield cid, off + 8, size
        off += 8 + size + (size & 1)


def _read_layout(f, total):
    """-> (info bytes, smpl offset, smpl size, {pdta chunk id: bytes} in file order)."""
    f.seek(0)
    if f.read(4) != b"RIFF" or (f.seek(8), f.read(4))[1] != b"sfbk":
        raise ValueError("not a SoundFont")
    info = smpl = None
    pdta = []
    for cid, off, size in _chunks(f, 12, total):
        if cid != b"LIST":
            continue
        f.seek(off)
        kind = f.read(4)
        if kind == b"INFO":
            f.seek(off + 4)
            info = f.read(size - 4)
        elif kind == b"sdta":
            for c2, o2, s2 in _chunks(f, off + 4, off + size):
                if c2 == b"smpl":
                    smpl = (o2, s2)
        elif kind == b"pdta":
            for c2, o2, s2 in _chunks(f, off + 4, off + size):
                f.seek(o2)
                pdta.append([c2, f.read(s2)])
    if info is None or smpl is None or not pdta:
        raise ValueError("SoundFont is missing a section")
    return info, smpl[0], smpl[1], pdta


def _set_version_2(info):
    """Rewrite the ifil sub-chunk in INFO to 2.01 (it says 3.x in an .sf3)."""
    out, off = bytearray(info), 0
    while off + 8 <= len(out):
        cid, size = bytes(out[off:off + 4]), struct.unpack("<I", out[off + 4:off + 8])[0]
        if cid == b"ifil" and size == 4:
            out[off + 8:off + 12] = struct.pack("<HH", 2, 1)
        off += 8 + size + (size & 1)
    return bytes(out)


def _decode(blob):
    import soundfile as sf
    a, _ = sf.read(io.BytesIO(blob), dtype="int16", always_2d=True)
    return np.ascontiguousarray(a[:, 0])


def convert(src, dst, progress=None, cancel=None):
    """Write `src` (.sf3) as a plain .sf2 at `dst`. progress(fraction) is called as it goes."""
    total = os.path.getsize(src)
    tmp = dst + ".part"
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(src, "rb") as f:
        info, smpl_off, smpl_size, pdta = _read_layout(f, total)
        info = _set_version_2(info)
        hdr_i = next(i for i, (c, _) in enumerate(pdta) if c == b"shdr")
        shdr = bytearray(pdta[hdr_i][1])
        n = len(shdr) // 46
        with open(tmp, "wb") as out:
            # RIFF header, INFO list, then the sdta list with sizes patched at the end
            out.write(b"RIFF\0\0\0\0sfbk")
            out.write(b"LIST" + struct.pack("<I", len(info) + 4) + b"INFO" + info)
            sdta_at = out.tell()
            out.write(b"LIST\0\0\0\0sdta" + b"smpl\0\0\0\0")
            pos = 0                                  # in sample points
            zeros = np.zeros(PAD, np.int16).tobytes()
            for i in range(n - 1):                   # the last record is the end-of-list marker
                if cancel is not None and cancel():
                    raise InterruptedError
                r = 46 * i
                start, end, loop_s, loop_e = struct.unpack("<IIII", shdr[r + 20:r + 36])
                typ = struct.unpack("<H", shdr[r + 44:r + 46])[0]
                if typ & 0x8000:                      # ROM sample: nothing stored here, keep as is
                    continue
                if typ & 0x10:                        # compressed (Ogg Vorbis) sample
                    f.seek(smpl_off + start)
                    pcm = _decode(f.read(end - start)) if end > start else np.zeros(0, np.int16)
                    ls, le = loop_s, loop_e           # already relative to the sample start
                else:                                 # already plain 16-bit
                    f.seek(smpl_off + 2 * start)
                    pcm = np.frombuffer(f.read(2 * (end - start)), np.int16)
                    ls, le = loop_s - start, loop_e - start
                out.write(pcm.tobytes())
                out.write(zeros)
                s0 = pos
                shdr[r + 20:r + 36] = struct.pack("<IIII", s0, s0 + len(pcm), s0 + max(0, ls), s0 + max(0, le))
                shdr[r + 44:r + 46] = struct.pack("<H", typ & ~0x10)
                pos += len(pcm) + PAD
                if progress is not None and i % 25 == 0:
                    progress(i / (n - 1))
            smpl_bytes = pos * 2
            pdta[hdr_i][1] = bytes(shdr)
            pd = b"".join(c + struct.pack("<I", len(b)) + b + (b"\0" if len(b) & 1 else b"") for c, b in pdta)
            out.write(b"LIST" + struct.pack("<I", len(pd) + 4) + b"pdta" + pd)
            end_at = out.tell()
            out.seek(4)
            out.write(struct.pack("<I", end_at - 8))
            out.seek(sdta_at + 4)
            out.write(struct.pack("<I", smpl_bytes + 12))
            out.seek(sdta_at + 16)
            out.write(struct.pack("<I", smpl_bytes))
    os.replace(tmp, dst)
    if progress is not None:
        progress(1.0)
    return dst


def ensure(src, progress=None, cancel=None):
    """Return the fast .sf2 for `src`, making it first if needed. Plain .sf2 files are returned as they are.
    Falls back to `src` if the cache can't be written (no disk space, read-only folder…)."""
    if not is_compressed(src):
        return src
    hit = cached(src)
    if hit:
        return hit
    with _LOCK:
        hit = cached(src)                        # another thread may have just finished it
        if hit:
            return hit
        dst = cache_path(src)
        try:
            for old in os.listdir(cache_dir()) if os.path.isdir(cache_dir()) else ():
                stem = os.path.splitext(os.path.basename(src))[0] + "."
                if old.startswith(stem) and os.path.join(cache_dir(), old) != dst:
                    try:
                        os.remove(os.path.join(cache_dir(), old))   # cache of an older copy of this file
                    except OSError:
                        pass
            return convert(src, dst, progress, cancel)
        except InterruptedError:
            raise
        except Exception:
            try:
                os.remove(dst + ".part")
            except OSError:
                pass
            return src


def warm_up_in_background(src):
    """Start making the cache on a helper thread (no-op if it exists or is being made)."""
    if not is_compressed(src) or cached(src) or _LOCK.locked():
        return None
    th = threading.Thread(target=lambda: ensure(src), name="sib-sf2-cache", daemon=True)
    th.start()
    return th
