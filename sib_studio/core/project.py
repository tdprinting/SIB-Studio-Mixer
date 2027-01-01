"""Multitrack project model, render engine, save/load, undo and editing operations."""
from __future__ import annotations

import copy
import filecmp
import hashlib
import json
import ntpath
import os
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
import numpy as np

from . import dsp
from .automation import SEND_OFF_DB, control_curve, send_gain
from .audio_io import load_audio, load_import, portable_basename, save_audio, to_stereo
from .effects import detector_source, process_chain, sanitize_instance, REGISTRY, new_instance
from . import presets, vocal_throws

PROJECT_EXT = ".sibproj"
SEND_NAMES = ("reverb", "delay")


def default_sends():
    return {
        "reverb": dict(fx=[new_instance("reverb", mix=100.0, wet_only=True, decay_s=1.6, predelay_ms=30.0,
                                        width=1.2)], volume_db=-4.0, mute=False),
        "delay": dict(fx=[new_instance("delay", mix=100.0, wet_only=True, feedback=30.0, division="1/4")],
                      volume_db=-6.0, mute=False),
    }


def default_lyrics():
    return dict(text="", start_bar=1.0, bars_per_line=1.0, timings={}, section_bars={}, rhyme_mode="end",
                title="", artist="", font_size=34)
FX_TAIL_S = 3.0
LIVE_CHECKPOINTS = 2       # per track: the audio just before the effect(s) being tweaked (see _fx_input)
LIVE_CHECKPOINT_TRACKS = 2 # at most this many tracks keep checkpoints (each ~65 MB for a 3-min song)
# scribble-strip colours: a little muted so clips sit on the graphite theme without glaring
TRACK_COLORS = ["#e5372e", "#3d7bff", "#e3a23b", "#4fb07a", "#9a7ad0", "#e0708f", "#7fae5a", "#d9833a"]


def _json_default(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


def uid():
    return uuid.uuid4().hex[:12]


def default_projects_dir():
    if os.environ.get("SIB_SMOKE_TEST") and (ini := os.environ.get("SIB_SETTINGS_INI")):
        d = os.path.join(os.path.dirname(os.path.abspath(ini)), "Smoke Projects")
        os.makedirs(d, exist_ok=True)
        return d
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    d = os.path.join(docs if os.path.isdir(docs) else os.path.expanduser("~"), "SIB Studio Projects")
    os.makedirs(d, exist_ok=True)
    return d


@dataclass
class Clip:
    file_id: str
    start: int            # timeline position (samples)
    length: int           # samples
    src_in: int = 0       # offset into the source file
    gain_db: float = 0.0
    fade_in: int = 0
    fade_out: int = 0
    muted: bool = False
    name: str = "Clip"
    id: str = field(default_factory=uid)
    take: int = 1
    is_comp: bool = False
    # Only a cut through a fade needs its offset and original duration. Both
    # are in samples, measured from the corresponding outer edge inward.
    fade_in_curve: tuple[int, int] | None = None
    fade_out_curve: tuple[int, int] | None = None

    def __post_init__(self):
        for edge in ("fade_in", "fade_out"):
            curve = getattr(self, edge + "_curve")
            if curve is None:
                continue
            valid = (isinstance(curve, (list, tuple)) and len(curve) == 2
                     and all(type(x) is int for x in curve) and 0 <= curve[0] < curve[1] < 2**63
                     and 0 < getattr(self, edge) == min(self.length, curve[1] - curve[0]) < curve[1])
            setattr(self, edge + "_curve", tuple(curve) if valid else None)

    def __setattr__(self, name, value):
        if name in ("fade_in", "fade_out") and self.__dict__.get(name) != value:
            object.__setattr__(self, name + "_curve", None)
        object.__setattr__(self, name, value)

    @property
    def end(self):
        return self.start + self.length

    def audio_key(self):
        return (self.file_id, self.start, self.length, self.src_in, self.gain_db, self.fade_in,
                self.fade_out, self.muted, self.fade_in_curve, self.fade_out_curve)

    def fade_curve(self, edge):
        return getattr(self, edge + "_curve") or (0, min(int(getattr(self, edge)), self.length))

    def fade_bounds(self, edge):
        """Samples from the edge until this take is audible and until it covers the take below."""
        offset, total = self.fade_curve(edge)
        return int(total > 0 and offset == 0), min(self.length, max(1, total - 1) - offset) if total else 0

    def set_fade_window(self, edge, offset, total):
        visible = max(0, min(self.length, total - offset))
        setattr(self, edge, visible)
        setattr(self, edge + "_curve", (int(offset), int(total)) if 0 < visible < total else None)

    def crop(self, first, last):
        """Keep [first, last) on the source, including its original crossfade weights."""
        if not 0 <= first < last <= self.length:
            raise ValueError("The clip range must be inside its source.")
        left, right = self.fade_curve("fade_in"), self.fade_curve("fade_out")
        tail = self.length - last
        self.start += first
        self.src_in += first
        self.length = last - first
        self.set_fade_window("fade_in", left[0] + first, left[1])
        self.set_fade_window("fade_out", right[0] + tail, right[1])

    def fade_weights(self, first, last):
        """Return blend weights for just the requested samples, or None at unity."""
        if first >= int(self.fade_in) and last <= self.length - int(self.fade_out):
            return None
        weights = np.ones(last - first, np.float32)
        for edge, skip, ramp in (("fade_in", first, weights), ("fade_out", self.length - last, weights[::-1])):
            count = min(len(ramp), int(getattr(self, edge)) - skip)
            if count > 0:
                offset, total = self.fade_curve(edge)
                index = np.arange(offset + skip, offset + skip + count)
                ramp[:count] *= np.sqrt((index / max(1, total - 1)).astype(np.float32))
        return weights

    def to_dict(self):
        data = asdict(self)
        for key in ("fade_in_curve", "fade_out_curve"):
            if data[key] is None:
                del data[key]
        return data

    @staticmethod
    def from_dict(d):
        c = Clip(**{k: v for k, v in d.items() if k in Clip.__dataclass_fields__})
        return c


@dataclass
class Track:
    name: str
    kind: str = "vocal"            # vocal | beat
    role: str = "Lead"
    volume_db: float = 0.0
    pan: float = 0.0
    mute: bool = False
    solo: bool = False
    armed: bool = False
    monitor: bool = False
    input_channel: int = 0          # 0-based input channel (mono recording)
    color: str = "#3f8cff"
    fx: list = field(default_factory=list)
    fx_bypass: bool = False
    frozen: bool = False             # use a rendered rack for playback; edits and export keep the original inserts
    clips: list = field(default_factory=list)
    id: str = field(default_factory=uid)
    height: int = 96
    breath_regions: list = field(default_factory=list)   # reviewed breaths [(start,end,enabled)]
    sends: dict = field(default_factory=lambda: {"reverb": -60.0, "delay": -60.0})  # dB, <= -59.5 = off
    automation: list = field(default_factory=list)        # volume envelope [[sample, dB], ...]
    show_automation: bool = False
    send_automation: dict = field(default_factory=dict)  # per-send absolute dB, at project sample positions
    automation_lane: str = "volume"
    throws: list = field(default_factory=list)            # [{start,end,kind,amount_db,division}]
    # The booth input belongs to one recording lane, never a copied double.
    recording_person: str = ""
    input_printed: bool = False

    def to_dict(self):
        d = asdict(self)
        d["clips"] = [c.to_dict() for c in self.clips]
        return d

    @staticmethod
    def from_dict(d):
        clips = [Clip.from_dict(c) for c in d.get("clips", [])]
        t = Track(**{k: v for k, v in d.items() if k in Track.__dataclass_fields__ and k != "clips"})
        t.clips = clips
        t.fx = [sanitize_instance(e) for e in t.fx]
        t.send_automation = {name: points for name, points in (t.send_automation or {}).items()
                             if name in SEND_NAMES and points}
        if t.automation_lane not in ("volume", *SEND_NAMES):
            t.automation_lane = "volume"
        return t

    def envelope_points(self, lane):
        return self.automation if lane == "volume" else self.send_automation.get(lane, [])

    def set_envelope(self, lane, points):
        if lane == "volume":
            self.automation = points
        elif points:
            self.send_automation[lane] = points
        else:
            self.send_automation.pop(lane, None)

    def send_active(self, name):
        points = self.send_automation.get(name)
        if points:
            return any(db > SEND_OFF_DB for _, db in points)
        return self.sends.get(name, -60.0) > SEND_OFF_DB

    @property
    def end(self):
        return max((c.end for c in self.clips), default=0)


@dataclass
class Marker:
    pos: int
    name: str = "Marker"
    kind: str = "cue"   # cue | section
    id: str = field(default_factory=uid)


class AudioPool:
    """Owns all source audio. Files live in <project>/Audio and are never modified in place
    (destructive edits write a new file), which is what makes undo cheap and safe."""

    def __init__(self, project):
        self.project = project
        self.files: dict[str, dict] = {}
        self.cache: dict[str, np.ndarray] = {}

    def audio_dir(self):
        d = os.path.join(self.project.folder, "Audio")
        os.makedirs(d, exist_ok=True)
        return d

    def add_array(self, data: np.ndarray, name: str) -> str:
        return self.add_arrays(((data, name),))[0]

    def add_arrays(self, items):
        """Publish new clips together. A failed stem must leave the project untouched."""
        folder, sr = self.project.folder, self.project.sr
        directory = self.audio_dir()
        paths, info, buffers = [], {}, {}
        try:
            for data, name in items:
                fid = uid()
                safe = "".join(ch if ch.isalnum() or ch in "-_ " else "_" for ch in name)[:40].strip() or "audio"
                # Reserve each new filename exclusively, even if another take
                # with this name is being saved on a background thread.
                fd, path = tempfile.mkstemp(prefix=safe+"_", suffix=".wav", dir=directory)
                paths.append(path)
                os.close(fd)
                rel = os.path.join("Audio", os.path.basename(path))
                data = np.asarray(data, np.float32)
                data = to_stereo(data) if data.ndim == 2 and data.shape[1] > 1 else dsp.as2d(data)
                save_audio(path, data, sr, "float")
                info[fid] = {"path": rel, "name": name, "channels": int(data.shape[1])}
                buffers[fid] = data
            if self.project.folder != folder or self.project.sr != sr:
                raise ValueError("The project location or sample rate changed. Please import again.")
        except Exception:
            for path in paths:
                try:
                    os.remove(path)
                except OSError:
                    pass
            raise
        self.files.update(info)
        self.cache.update(buffers)
        return list(info)

    def import_file(self, path: str, name: str | None = None) -> str:
        rate = self.project.sr
        data, _ = load_import(path, target_sr=rate)
        if not len(data):
            raise ValueError(f"{os.path.basename(path)} contains no audio.")
        if self.project.sr != rate:
            raise ValueError("The sample rate changed while loading the recording. Please import again.")
        return self.add_array(data, name or os.path.splitext(os.path.basename(path))[0])

    def import_files(self, paths):
        """Decode the entire selection before publishing any files to the song's audio pool."""
        pending = []
        rate = self.project.sr
        for path in paths:
            data, _ = load_import(path, target_sr=rate)
            if self.project.sr != rate:
                raise ValueError("The sample rate changed while loading the recordings. Please import again.")
            if not len(data):
                raise ValueError(f"{os.path.basename(path)} contains no audio.")
            pending.append((data, os.path.splitext(os.path.basename(path))[0]))
        return self.add_arrays(pending)

    def get(self, fid: str) -> np.ndarray:
        a = self.cache.get(fid)
        if a is None:
            info = self.files[fid]
            a, _ = load_audio(os.path.join(self.project.folder, info["path"]), target_sr=self.project.sr)
            self.cache[fid] = a
        return a

    def path(self, fid):
        return os.path.join(self.project.folder, self.files[fid]["path"])

    def owns_path(self, path):
        """Include audio still reachable through undo history."""
        dest = os.path.normcase(os.path.realpath(path))
        return any(os.path.normcase(os.path.realpath(self.path(fid))) == dest for fid in self.files)

    def relocated_files(self, folder):
        """Plan Save As without changing source references until the project is published."""
        def inside(base, path):
            try:
                return os.path.commonpath((base, os.path.normcase(os.path.realpath(path)))) == base
            except ValueError:  # different drives
                return False

        source_root = os.path.normcase(os.path.realpath(self.project.folder))
        target_root = os.path.normcase(os.path.realpath(folder))
        files, linked, reserved = {}, [], set()
        for fid, info in self.files.items():
            rel = info["path"]
            if (ntpath.splitdrive(rel)[0] or ntpath.isabs(rel) or ".." in rel.replace("\\", "/").split("/")
                    or not inside(source_root, self.path(fid))):
                linked.append(fid)
            else:
                files[fid] = info
                reserved.add(os.path.normcase(os.path.normpath(rel)))
        for fid in linked:
            info = self.files[fid]
            original = ntpath.basename(info["path"])
            stem, ext = ntpath.splitext(portable_basename(original, "Recording.wav", 140))
            if fid in self.cache and not os.path.isfile(self.path(fid)):
                ext = ".wav"
            rel = os.path.join("Audio", stem + ext)
            number = 1
            while os.path.normcase(rel) in reserved or os.path.lexists(os.path.join(folder, rel)):
                number += 1
                rel = os.path.join("Audio", f"{stem} ({number}){ext}")
            reserved.add(os.path.normcase(rel))
            files[fid] = dict(info, path=rel)
        # A pre-existing Audio directory might itself point outside the chosen folder.
        for info in files.values():
            if not inside(target_root, os.path.join(folder, info["path"])):
                raise ValueError("The destination audio folder links outside the project. Choose another folder.")
        return files


class Project:
    def __init__(self, name="Untitled", sr=44100, folder=None):
        self.name = name
        self.sr = int(sr)
        self.folder = folder or os.path.join(default_projects_dir(), f"{name}-{time.strftime('%Y%m%d-%H%M%S')}")
        os.makedirs(self.folder, exist_ok=True)
        self.tracks: list[Track] = []
        self.markers: list[Marker] = []
        self.master_fx: list = presets.chain_master()
        self.master_volume_db = 0.0
        self.bpm = 90.0
        self.beat_offset_s = 0.0
        self.time_sig = 4
        self.key_root = 9
        self.key_scale = "Minor"
        self.a4 = 440.0
        self.analysis: dict = {}
        self.loop = None            # (start, end) samples
        self.lyrics: dict = default_lyrics()
        self.beat_flow = None
        self.beat_plan = None
        self.checklist: dict = {}       # song checklist: manual ticks {step_id: True}
        self.sends: dict = default_sends()
        self._final_cache: dict = {}
        self._send_cache: dict = {}
        self.pool = AudioPool(self)
        self.saved_path = None
        self._recovery_path = None
        self._render_cache: dict = {}
        self._stage_cache: dict = {}    # track id -> [(prefix key, fx index, input to that effect)]
        self._last_chain: dict = {}     # track id -> prefix keys of the chain used for its last render
        self._live_cache: dict = {}     # track id -> (key, j, offset, audio going into the live effects)
        self._stage_lock = threading.Lock()
        self.dirty = False

    # ------------------------------------------------------------- tracks
    def add_track(self, name, kind="vocal", role="Lead", style=None, index=None) -> Track:
        color = "#e5372e" if kind == "beat" else TRACK_COLORS[(len(self.tracks) + 1) % len(TRACK_COLORS)]
        t = Track(name=name, kind=kind, role=role if kind == "vocal" else "Beat", color=color)
        rd = presets.ROLE_DEFAULTS.get(t.role, {})
        t.volume_db = rd.get("volume_db", 0.0)
        t.pan = rd.get("pan", 0.0)
        if kind == "beat":
            t.fx = presets.chain_beat()
        else:
            t.fx = presets.style_chain(style or presets.ROLE_STYLE.get(role, "Clean Rap Lead"))
        if index is None:
            self.tracks.append(t)
        else:
            self.tracks.insert(index, t)
        self.dirty = True
        return t

    def track(self, tid) -> Track | None:
        return next((t for t in self.tracks if t.id == tid), None)

    def beat_tracks(self):
        return [t for t in self.tracks if t.kind == "beat"]

    def vocal_tracks(self):
        return [t for t in self.tracks if t.kind == "vocal"]

    def reference_tracks(self):
        return [t for t in self.tracks if t.kind == "reference"]

    def mix_tracks(self):
        return [t for t in self.tracks if t.kind != "reference"]

    def route_generated_tracks(self, added, replaced):
        """Bring the new take into the current audition without opening other faders."""
        # A solo wins over Mute. Leaving a replaced beat soloed would play
        # the old take exclusively even though the mixer shows it muted.
        solo = any(t.solo for t in self.mix_tracks())
        for track in replaced:
            track.solo = False
            track.mute = True
        if solo:
            for track in added:
                track.solo = True
        return solo

    def find_clip(self, cid):
        for t in self.tracks:
            for c in t.clips:
                if c.id == cid:
                    return t, c
        return None, None

    def import_audio_to_track(self, path, track: Track, start=0, name=None) -> Clip:
        fid = self.pool.import_file(path, name)
        data = self.pool.get(fid)
        c = Clip(fid, int(start), len(data), 0, name=name or os.path.splitext(os.path.basename(path))[0])
        track.clips.append(c)
        self.dirty = True
        return c

    def add_clip_from_array(self, track, data, start, name="Take", take=1) -> Clip:
        fid = self.pool.add_array(data, name)
        c = Clip(fid, int(start), len(data), 0, name=name, take=take)
        track.clips.append(c)
        self.dirty = True
        return c

    @property
    def length(self):
        return max((t.end for t in self.tracks if t.kind != "reference"), default=0) or \
            max((t.end for t in self.tracks), default=0)

    # ------------------------------------------------------------- tempo grid
    def samples_per_beat(self):
        return self.sr * 60.0 / max(self.bpm, 1.0)

    def snap(self, pos, division=4):
        """Snap to 1/division of a beat (4 = sixteenth notes)."""
        step = self.samples_per_beat() / division
        off = self.beat_offset_s * self.sr
        return int(round((pos - off) / step) * step + off)

    def bar_beat(self, pos):
        b = (pos / self.sr - self.beat_offset_s) / (60.0 / self.bpm)
        bar = int(b // self.time_sig) + 1
        beat = b - (bar - 1) * self.time_sig + 1
        return bar, beat

    def ctx(self):
        return dict(bpm=self.bpm, key_root=self.key_root, key_scale=self.key_scale, a4=self.a4)

    def effect_tail(self, chain):
        """Upper bound for the built-in reverb and delay tails, in samples."""
        tail = 0.0
        for effect in chain:
            eid = effect["id"]
            if eid not in ("reverb", "delay") or not effect.get("enabled", True):
                continue
            p = {**REGISTRY[eid].defaults(), **effect.get("params", {})}
            if not p["mix"]:
                continue
            if eid == "reverb":
                pre = dsp.note_to_seconds(self.bpm, "1/16") * 0.25 if p["sync_predelay"] else p["predelay_ms"] / 1000
                tail += min(p["decay_s"] * 1.5 + 0.1, 8.0) + pre
            else:
                interval = dsp.note_to_seconds(self.bpm, p["division"]) if p["sync"] else p["time_ms"] / 1000
                repeats, gain = 0, 1.0
                while repeats < 8 and gain >= 0.001:
                    gain *= p["feedback"] / 100
                    repeats += 1
                tail += repeats * interval + 0.25
        return int(np.ceil(tail * self.sr))

    def track_tail(self, t):
        return max(int(FX_TAIL_S * self.sr), self.effect_tail(t.fx) if not t.fx_bypass else 0)

    def mix_end(self, master=False):
        end = self.length + int(FX_TAIL_S * self.sr)
        ends = {}
        for t in self.audible_tracks():
            if t.clips:
                dry_end = t.end + (self.effect_tail(t.fx) if not t.fx_bypass else 0)
                earliest = min(c.start for c in t.clips)
                ends[t.id] = vocal_throws.forward_end(t.throws, earliest, dry_end, self.sr, self.bpm)
        if ends:
            end = max(end, max(ends.values()))
        for name in SEND_NAMES:
            if not self.sends[name]["mute"]:
                tail = self.effect_tail(self.sends[name]["fx"])
                for t in self.send_contributors(name):
                    end = max(end, ends[t.id] + tail)
        return end + (self.effect_tail(self.master_fx) if master else 0)

    # ------------------------------------------------------------- rendering
    def _clip_slice(self, c: Clip, first, last, reader=None):
        """Read the requested frames and their blend weights on the original clip's fade curves."""
        n = last - first
        if reader is None:
            seg = self.pool.get(c.file_id)[c.src_in + first:c.src_in + last]
        else:
            seg = reader(c.file_id, c.src_in + first, n)
        if len(seg) < n:
            seg = np.vstack([seg, np.zeros((n - len(seg), seg.shape[1]), np.float32)])
        seg = to_stereo(seg)
        if c.gain_db:
            seg = seg * dsp.db_to_lin(c.gain_db)
        weights = c.fade_weights(first, last)
        if weights is not None:
            seg = seg * weights[:, None]
        return seg, weights

    def render_clip(self, c: Clip) -> np.ndarray:
        seg, _ = self._clip_slice(c, 0, c.length)
        return seg.astype(np.float32)

    def render_track_dry(self, t: Track, start=None, end=None, *, reader=None):
        """-> (offset, stereo array) covering the track's clips."""
        clips = [c for c in t.clips if not c.muted and c.length > 0]
        if not clips:
            return 0, np.zeros((0, 2), np.float32)
        a = min(c.start for c in clips) if start is None else start
        b = max(c.end for c in clips) if end is None else end
        out = np.zeros((max(0, b - a), 2), np.float32)
        # list order is z-order: later clips sit on top of earlier ones (takes / comping),
        # like Audition with "play overlapping clips" off. Fades blend into what is below.
        for c in clips:
            s0, s1 = max(c.start, a), min(c.end, b)
            if s1 <= s0:
                continue
            seg, w = self._clip_slice(c, s0 - c.start, s1 - c.start, reader=reader)
            dst = out[s0 - a: s0 - a + len(seg)]
            if w is not None:
                dst *= (1 - w)[:, None]
                dst += seg
            else:
                dst[:] = seg
        return a, out

    def _track_key(self, t: Track, extra=""):
        clips = [c.audio_key() for c in t.clips]
        fx = [] if t.fx_bypass else t.fx
        blob = json.dumps([clips, fx, self.ctx() if (any(e.get("enabled") for e in fx) or t.throws) else None,
                           t.throws, extra],
                          sort_keys=True, default=str)
        return hashlib.sha1(blob.encode()).hexdigest()

    @staticmethod
    def _detector_routes(chain):
        return sorted({detector_source(e) for e in chain if e.get("enabled", True) and REGISTRY.get(e["id"])
                       and REGISTRY[e["id"]].needs_sidechain})

    def detector_tracks(self, source, exclude_track=None):
        tracks = [t for t in self.mix_tracks() if t.id != exclude_track and not t.mute and t.clips]
        if source == "vocals":
            return [t for t in tracks if t.kind == "vocal"]
        if source == "lead":
            return [t for t in tracks if t.kind == "vocal" and t.role == "Lead"]
        return [t for t in tracks if source == f"track:{t.id}"]

    def _detector_mix(self, tracks, start, end, progress=None, cancel=None):
        bus = np.zeros((max(0, end - start), 2), np.float32)
        for t in tracks:
            if cancel and cancel():
                raise InterruptedError()
            # Keyed sources provide their dry signal so a detector cannot depend on itself.
            if self.can_preview(t):
                off, audio = self.track_audio(t, progress, cancel)
            else:
                off, audio = self.render_track_dry(t, start, end)
                if len(audio) and t.automation:
                    audio *= self.automation_gain(t.automation, off, len(audio))[:, None]
            a, b = max(start, off), min(end, off + len(audio))
            if a < b:
                bus[a - start:b - start] += audio[a - off:b - off]
        return bus

    def vocal_bus(self, progress=None, cancel=None, exclude_track=None):
        return self._detector_mix(self.detector_tracks("vocals", exclude_track), 0, self.mix_end(), progress, cancel)

    def effect_context(self, chain, start, end, *, exclude_track=None, cancel=None):
        ctx = self.ctx()
        routes = self._detector_routes(chain)
        if routes:
            mixes = {}
            audio = {}
            for route in routes:
                tracks = self.detector_tracks(route, exclude_track)
                key = tuple(t.id for t in tracks)
                if key not in mixes:
                    mixes[key] = self._detector_mix(tracks, start, end, cancel=cancel) if tracks else None
                audio[route] = mixes[key]
            ctx["detector_sources"] = audio
        return ctx

    def _detector_key(self, chain, exclude_track=None):
        return [(source, [(t.id, self._track_key(t), t.automation)
                          for t in self.detector_tracks(source, exclude_track)])
                for source in self._detector_routes(chain)] or ""

    def _track_render_key(self, t):
        return self._track_key(t, self._detector_key(t.fx, t.id) if not t.fx_bypass else "")

    def render_track(self, t: Track, progress=None, cancel=None):
        """Processed track (FX applied) -> (offset, stereo array). Cached."""
        extra = self._detector_key(t.fx, t.id) if not t.fx_bypass else ""
        key = self._track_key(t, extra)
        hit = self._render_cache.get(t.id)
        if hit and hit[0] == key:
            return hit[1], hit[2]
        off, dry = self.render_track_dry(t)
        if t.fx_bypass or not t.fx or not len(dry):
            res = (off, dry)
        else:
            padded = np.vstack([dry, np.zeros((self.track_tail(t), 2), np.float32)])
            ctx = self.effect_context(t.fx, off, off + len(padded), exclude_track=t.id, cancel=cancel)
            prog = (lambda f, n: progress(t.name, f, n)) if progress else None
            keys = self._fx_prefix_keys(t, self._fx_base_key(t, extra))
            last = self._last_chain.get(t.id)
            # effects before the first one that changed since the last render produce the same audio as
            # last time, so start from a saved copy of their output instead of re-running them
            k = 0
            if last:                     # (also works when an effect was added or removed further down)
                while k + 1 < min(len(keys), len(last)) and keys[k + 1] == last[k + 1]:
                    k += 1
                if keys[0] != last[0]:
                    k = 0
            if k > 0:
                x = self._fx_input(t, padded, ctx, keys, k, off, cancel)
                y = process_chain(x.copy(), self.sr, t.fx[k:], ctx, prog, cancel, start=off)
            else:
                y = process_chain(padded, self.sr, t.fx, ctx, prog, cancel, start=off)
            self._last_chain[t.id] = keys
            # trim silent tail
            nz = np.flatnonzero(np.max(np.abs(y), axis=1) > 1e-5)
            end = (nz[-1] + 1) if len(nz) else len(dry)
            res = (off, to_stereo(y[: max(end, len(dry))]))
        if t.throws and len(res[1]):
            res = vocal_throws.render(t.throws, *res, self.sr, self.bpm, cancel)
        self._render_cache[t.id] = (key, res[0], res[1])
        return res

    # ------------------------------------------------------------- live effect edits
    def _fx_base_key(self, t: Track, extra=""):
        """Everything the effect chain's input depends on (clips, tempo/key, sidechain)."""
        clips = [c.audio_key() for c in t.clips]
        return hashlib.sha1(json.dumps([clips, self.ctx(), extra], sort_keys=True, default=str).encode()).hexdigest()

    @staticmethod
    def _fx_prefix_keys(t: Track, base):
        """keys[i] identifies the audio going INTO t.fx[i] (base + the first i effects and their settings)."""
        h = hashlib.sha1(base.encode())
        keys = [h.hexdigest()]
        for e in t.fx:
            h.update(json.dumps([e.get("id"), bool(e.get("enabled", True)), e.get("params", {}), e.get("automation")],
                                sort_keys=True, default=str).encode())
            keys.append(h.hexdigest())
        return keys

    def _best_checkpoint(self, t: Track, keys, upto, n):
        best_k, arr = 0, None
        for key, kk, a in self._stage_cache.get(t.id, ()):
            if best_k < kk <= upto and keys[kk] == key and len(a) == n:
                best_k, arr = kk, a
        return best_k, arr

    def _fx_input(self, t: Track, padded, ctx, keys, k, start, cancel=None):
        """Audio going into t.fx[k], from the newest matching checkpoint (computing and saving it if needed).
        While someone turns one knob, every render after the first starts right at that effect."""
        best_k, x = self._best_checkpoint(t, keys, k, len(padded))
        if x is None:
            best_k, x = 0, padded
        if best_k < k:
            x = process_chain(x.copy() if best_k else x, self.sr, t.fx[best_k:k], ctx, None, cancel, start=start)
            with self._stage_lock:
                lst = [c for c in self._stage_cache.pop(t.id, []) if c[1] != k][-(LIVE_CHECKPOINTS - 1):]
                self._stage_cache[t.id] = lst + [(keys[k], k, x)]     # re-inserted = newest track
                while len(self._stage_cache) > LIVE_CHECKPOINT_TRACKS:
                    self._stage_cache.pop(next(iter(self._stage_cache)))
        return x

    def previous_render(self, t: Track):
        """(offset, stereo) from t's last render if only its effect settings changed since (its clips, tempo
        and key are the same), with volume automation applied; else None. Something to play right away
        while the new render is made."""
        hit, last = self._render_cache.get(t.id), self._last_chain.get(t.id)
        if not hit or not last:
            return None
        extra = self._detector_key(t.fx, t.id) if not t.fx_bypass else ""
        if hashlib.sha1(self._fx_base_key(t, extra).encode()).hexdigest() != last[0]:
            return None
        off, a = hit[1], hit[2]
        if t.automation and len(a):
            a = a * self.automation_gain(t.automation, off, len(a))[:, None]
        return off, a

    def can_preview(self, t: Track):
        """False for chains with a sidechain effect (they need every vocal rendered first)."""
        return t.fx_bypass or not self._detector_routes(t.fx)

    def prefers_live(self, t: Track):
        """Throws use the fully processed source, including all inserts and their tails."""
        return not t.frozen and not t.throws and self.can_preview(t)

    # ------------------------------------------------------------- real-time effects
    def live_input(self, t: Track, cancel=None, compute=True):
        """For real-time playback: (offset, audio going into the live part of t's chain, j) where t.fx[j:]
        all run live (see realtime.split_chain) and t.fx[:j] are rendered here. None when the track can't
        play live (sidechain effects, no clips) or, with compute=False, when that audio isn't ready yet."""
        from .realtime import split_chain
        if not t.clips or not self.prefers_live(t):
            return None
        j = 0 if t.fx_bypass else split_chain(t.fx)
        base = self._fx_base_key(t, "")
        tail = self.track_tail(t)
        prefix = self._fx_prefix_keys(t, base)[j] if j else hashlib.sha1(base.encode()).hexdigest()
        key = (prefix, tail)
        hit = self._live_cache.get(t.id)
        if hit and hit[0] == key and hit[1] == j:
            return hit[2], hit[3], j
        if not compute:
            return None
        off, dry = self.render_track_dry(t)
        if not len(dry):
            return None
        padded = np.vstack([dry, np.zeros((tail, 2), np.float32)])
        if j:
            keys = self._fx_prefix_keys(t, base)
            x = self._fx_input(t, padded, self.ctx(), keys, j, off, cancel)
            x = to_stereo(x)
        else:
            x = padded
        self._live_cache[t.id] = (key, j, off, x)
        return off, x, j

    def live_ready(self, t: Track):
        return self.live_input(t, compute=False) is not None

    def render_track_window(self, t: Track, start, end, preroll_s=2.0, cancel=None, upto=None):
        """Quick, close-to-final audio of track t for absolute samples [start, end) -> (abs start, stereo), or
        None. Only this short stretch goes through the chain (with a pre-roll so compressors, delays and
        reverbs are already running), starting from the newest checkpoint. Used to hear an effect change
        within about a second during playback, while the exact full render catches up behind it."""
        if not self.can_preview(t):
            return None
        if t.throws and upto is None:
            # A window can contain a tail or a swell whose source lies outside it.
            off, audio = self.track_audio(t, cancel=cancel)
            first, last = max(start, off), min(end, off + len(audio))
            return (first, audio[first - off:last - off]) if first < last else None
        clips = [c for c in t.clips if not c.muted and c.length > 0]
        if not clips:
            return None
        off = min(c.start for c in clips)
        n_tail = self.track_tail(t)
        total = max(c.end for c in clips) - off + n_tail
        a_rel, b_rel = max(0, start - off), min(total, end - off)
        if b_rel <= a_rel:
            return None
        if t.fx_bypass or not any(e.get("enabled", True) for e in t.fx):
            _, y = self.render_track_dry(t, off + a_rel, off + b_rel)
        else:
            keys = self._fx_prefix_keys(t, self._fx_base_key(t, ""))
            stop = len(t.fx) if upto is None else int(upto)
            k, src = self._best_checkpoint(t, keys, stop, total)
            pre = int(preroll_s * self.sr)
            s0 = max(0, a_rel - pre)
            if src is None:
                _, seg = self.render_track_dry(t, off + s0, off + b_rel)
            else:
                seg = src[s0:b_rel].copy()
            y = process_chain(seg, self.sr, t.fx[k:stop], self.ctx(), None, cancel, start=off + s0)
            y = to_stereo(y[a_rel - s0:])
        abs0 = off + a_rel
        if upto is not None:
            return abs0, np.ascontiguousarray(y, dtype=np.float32)
        if t.automation:
            y = y * self.automation_gain(t.automation, abs0, len(y))[:, None]
        return abs0, np.ascontiguousarray(y, dtype=np.float32)

    @staticmethod
    def automation_gain(points, start, n):
        """Volume envelope (dB points) as linear gain for samples [start, start+n)."""
        pts = sorted(points)
        if not pts:
            return None
        xs = np.array([p[0] for p in pts], float)
        ys = np.array([p[1] for p in pts], float)
        idx = np.arange(start, start + n)
        return dsp.db_to_lin(np.interp(idx, xs, ys)).astype(np.float32)

    def track_audio(self, t: Track, progress=None, cancel=None):
        """Final track audio = FX render + volume automation. -> (offset, stereo)"""
        off, a = self.render_track(t, progress, cancel)
        if not t.automation or not len(a):
            return off, a
        key = (self._render_cache.get(t.id, ("",))[0], json.dumps(sorted(t.automation)))
        hit = self._final_cache.get(t.id)
        if hit and hit[0] == key:
            return off, hit[1]
        g = self.automation_gain(t.automation, off, len(a))
        out = a * g[:, None]
        self._final_cache[t.id] = (key, out)
        return off, out

    # ------------------------------------------------------------- send buses
    def send_contributors(self, name):
        return [t for t in self.audible_tracks() if t.clips and t.send_active(name)]

    def _send_key(self, name):
        contrib = [(t.id, self._track_render_key(t), t.sends.get(name), t.volume_db, sorted(t.automation),
                    control_curve(t.send_automation.get(name)))
                   for t in self.send_contributors(name)]
        chain = self.sends[name]["fx"]
        return hashlib.sha1(json.dumps([contrib, chain, self.ctx(), self._detector_key(chain)], sort_keys=True,
                                       default=str).encode()).hexdigest()

    def is_send_fresh(self, name):
        hit = self._send_cache.get(name)
        return bool(hit) and hit[0] == self._send_key(name)

    def render_send_input(self, name, start=0, end=None, progress=None, cancel=None, *, contributors=None):
        """Collect the post-fader, pre-pan signal entering a shared send."""
        contributors = self.send_contributors(name) if contributors is None else [
            t for t in contributors if t.clips and t.send_active(name)
        ]
        if not contributors:
            return np.zeros((0, 2), np.float32)
        end = self.mix_end() if end is None else end
        bus = np.zeros((max(0, end - start), 2), np.float32)
        for t in contributors:
            if cancel and cancel():
                raise InterruptedError()
            off, audio = self.track_audio(t, progress, cancel)
            a, b = max(start, off), min(end, off + len(audio))
            if a < b:
                gain = send_gain(t.sends.get(name, -60.0), control_curve(t.send_automation.get(name)), a, b - a)
                bus[a - start:b - start] += audio[a - off:b - off] * (float(dsp.db_to_lin(t.volume_db)) * gain)
        return bus

    def render_send(self, name, progress=None, cancel=None, *, contributors=None):
        """Shared reverb / delay bus fed by every track's send level. -> (offset, stereo)"""
        if contributors is None:
            key = self._send_key(name)
            hit = self._send_cache.get(name)
            if hit and hit[0] == key:
                return 0, hit[1]
        bus = self.render_send_input(name, progress=progress, cancel=cancel, contributors=contributors)
        chain = self.sends[name]["fx"]
        ctx = self.effect_context(chain, 0, len(bus), cancel=cancel) if len(bus) else None
        res = process_chain(bus, self.sr, chain, ctx, None, cancel) if len(bus) else bus
        if contributors is None:
            self._send_cache[name] = (key, res)
        return 0, res

    def send_strips(self):
        return [dict(id=f"__send_{n}__", name=f"{n.title()} bus", volume_db=self.sends[n]["volume_db"],
                     mute=self.sends[n]["mute"], send=n) for n in SEND_NAMES]

    def is_render_fresh(self, t: Track) -> bool:
        hit = self._render_cache.get(t.id)
        if not hit:
            return False
        return hit[0] == self._track_render_key(t)

    def invalidate(self, t: Track | None = None):
        if t is None:
            self._render_cache.clear()
            self._final_cache.clear()
            self._send_cache.clear()
            self._stage_cache.clear()
            self._last_chain.clear()
            self._live_cache.clear()
        else:
            self._render_cache.pop(t.id, None)
            self._final_cache.pop(t.id, None)

    def audible_tracks(self):
        mix = self.mix_tracks()
        solo = any(t.solo for t in mix)
        return [t for t in mix if (t.solo if solo else not t.mute)]

    def render_tracks(self, tracks, progress=None, cancel=None, workers=4):
        """Render several tracks at once (about 2x faster on a multi-core PC: most of the DSP is numpy/scipy,
        which lets other threads run). Sidechain chains go last because they listen to the other vocals."""
        todo = [t for t in tracks if t.clips and not self.is_render_fresh(t)]
        plain = [t for t in todo if self.can_preview(t)]
        side = [t for t in todo if not self.can_preview(t)]
        if len(plain) > 1 and workers > 1:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(workers, len(plain))) as ex:
                for f in [ex.submit(self.render_track, t, progress, cancel) for t in plain]:
                    f.result()                     # re-raises errors / InterruptedError here
        else:
            for t in plain:
                self.render_track(t, progress, cancel)
        for t in side:
            self.render_track(t, progress, cancel)

    def mixdown(self, start=0, end=None, master=True, progress=None, cancel=None, tracks=None, *, master_fx=None,
                dry=False, exclude_roles=None):
        end = end or self.mix_end(master)
        n = max(0, end - start)
        mix = np.zeros((n, 2), np.float32)
        items = []
        selected = tracks if tracks is not None else self.audible_tracks()
        if exclude_roles:
            excluded = set(exclude_roles)
            selected = [t for t in selected if not (t.kind == "vocal" and t.role in excluded)]
        if not dry:
            self.render_tracks(selected, progress, cancel)
        for t in selected:
            if cancel and cancel():
                raise InterruptedError()
            off, a = self.render_track_dry(t, start, end) if dry else self.track_audio(t, progress, cancel)
            items.append((off, a, t.volume_db, t.pan))
        if tracks is None and not dry:
            send_tracks = selected if exclude_roles else None
            for st in self.send_strips():
                if not st["mute"]:
                    off, a = self.render_send(st["send"], progress, cancel, contributors=send_tracks)
                    items.append((off, a, st["volume_db"], 0.0))
        for off, a, vol, pan in items:
            gl, gr = dsp.pan_gains(pan)
            g = dsp.db_to_lin(vol)
            s0, s1 = max(off, start), min(off + len(a), end)
            if s1 <= s0:
                continue
            seg = a[s0 - off: s1 - off]
            mix[s0 - start: s1 - start, 0] += seg[:, 0] * g * gl
            mix[s0 - start: s1 - start, 1] += seg[:, 1] * g * gr
        mix *= dsp.db_to_lin(self.master_volume_db)
        chain = self.master_fx if master_fx is None else master_fx
        if master and chain and not dry:
            mix = process_chain(mix, self.sr, chain, self.effect_context(chain, start, end, cancel=cancel),
                                (lambda f, nm: progress("Master", f, nm)) if progress else None, cancel,
                                start=start)
        return mix

    def stems(self, start=0, end=None, dry=False, cancel=None, *, dry_pre_fader=False, include_empty=True):
        """Yield (name, stereo) per audible track (fader + pan applied) and, for wet stems, each send bus.

        Wet stems add up to mixdown(master=False) before master volume. Set dry_pre_fader to
        keep the original panning and level of the arranged clips for a new mix.
        """
        end = end or self.mix_end()
        n = max(0, end - start)
        if not dry:
            self.render_tracks(self.audible_tracks(), cancel=cancel)

        def place(off, a, gains):
            full = np.zeros((n, 2), np.float32)
            s0, s1 = max(off, start), min(off + len(a), end)
            if s1 > s0:
                full[s0 - start:s1 - start] = a[s0 - off:s1 - off] * np.asarray(gains, np.float32)
            return full

        for t in self.audible_tracks():
            if cancel and cancel():
                raise InterruptedError()
            if not include_empty and not any(not c.muted and c.length > 0 for c in t.clips):
                continue
            off, a = self.render_track_dry(t) if dry else self.track_audio(t, None, cancel)
            if dry and dry_pre_fader:
                yield t.name, place(off, a, [1.0, 1.0])
            else:
                gl, gr = dsp.pan_gains(t.pan)
                g = float(dsp.db_to_lin(t.volume_db))
                yield (f"{t.name} (dry)" if dry else t.name), place(off, a, [gl * g, gr * g])
        if not dry:
            for st in self.send_strips():
                if st["mute"] or not self.send_contributors(st["send"]):
                    continue
                if cancel and cancel():
                    raise InterruptedError()
                off, a = self.render_send(st["send"], None, cancel)
                g = float(dsp.db_to_lin(st["volume_db"]))
                yield st["name"], place(off, a, [g, g])

    # ------------------------------------------------------------- persistence
    def to_dict(self):
        return dict(
            app="SIB Studio Mixer", version=1, name=self.name, sr=self.sr,
            tracks=[t.to_dict() for t in self.tracks],
            markers=[asdict(m) for m in self.markers], master_fx=self.master_fx,
            master_volume_db=self.master_volume_db, bpm=self.bpm, beat_offset_s=self.beat_offset_s,
            time_sig=self.time_sig, key_root=self.key_root, key_scale=self.key_scale, a4=self.a4,
            analysis=self.analysis, loop=self.loop, files=self.pool.files,
            **({"beat_flow": self.beat_flow} if self.beat_flow else {}),
            **({"beat_plan": self.beat_plan} if self.beat_plan else {}),
            lyrics=self.lyrics, sends=self.sends, checklist=self.checklist,
        )

    def load_state(self, d):
        self.name = d.get("name", self.name)
        self.tracks = [Track.from_dict(t) for t in d.get("tracks", [])]
        self.markers = [Marker(**m) for m in d.get("markers", [])]
        self.master_fx = [sanitize_instance(e) for e in d.get("master_fx", [])]
        for k in ("master_volume_db", "bpm", "beat_offset_s", "time_sig", "key_root", "key_scale", "a4"):
            if k in d:
                setattr(self, k, d[k])
        self.analysis = d.get("analysis", {})
        self.lyrics = {**default_lyrics(), **d.get("lyrics", {})}
        self.beat_plan = None
        if isinstance(d.get("beat_plan"), dict):
            from .beatgen import project_beat
            self.beat_plan = project_beat.stored(d["beat_plan"])
        self.beat_flow = None
        if isinstance(d.get("beat_flow"), dict) or "flow" in self.lyrics:
            from .beatgen import flow_coach
            stored = d.get("beat_flow")
            if isinstance(stored, dict):
                self.beat_flow = flow_coach.bind(stored, stored.get("files"))
            if chart := flow_coach.clean_snapshot(self.lyrics.pop("flow", None)):
                self.lyrics["flow"] = chart
        self.checklist = dict(d.get("checklist") or {})
        sends = default_sends()
        for n, v in (d.get("sends") or {}).items():
            if n in sends:
                sends[n].update({k: v[k] for k in ("volume_db", "mute") if k in v})
                if v.get("fx") is not None:
                    sends[n]["fx"] = [sanitize_instance(e) for e in v["fx"]]
        self.sends = sends
        lp = d.get("loop")
        self.loop = tuple(lp) if lp else None
        self.pool.files.update(d.get("files", {}))

    def save(self, path=None):
        new_file = path is not None and (not self.saved_path or os.path.normcase(os.path.abspath(path))
                                         != os.path.normcase(os.path.abspath(self.saved_path)))
        path = path or self.saved_path or os.path.join(self.folder, f"{self.name}{PROJECT_EXT}")
        new_folder = os.path.dirname(os.path.abspath(path))
        new_name = os.path.splitext(os.path.basename(path))[0]
        snapshot = self.to_dict()
        snapshot["name"] = new_name
        copied = []
        try:
            if new_file or os.path.normcase(new_folder) != os.path.normcase(os.path.abspath(self.folder)):
                snapshot["files"] = self.pool.relocated_files(new_folder)
                for fid, info in self.pool.files.items():
                    src = os.path.join(self.folder, info["path"])
                    rel = snapshot["files"][fid]["path"]
                    dst = os.path.join(new_folder, rel)
                    if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
                        continue
                    if not os.path.isfile(src):
                        if os.path.exists(dst):
                            # Even an offline clip must not silently acquire a
                            # different recording when the project is reopened.
                            raise FileExistsError(f"The original '{src}' is missing and '{dst}' already exists. "
                                                  "Choose a different folder or restore the original audio.")
                        # Save As can still rescue a missing pool WAV that
                        # has been played in this session. Leave unresolved
                        # references intact if there is no decoded recording.
                        data = self.pool.cache.get(fid)
                        if data is None and rel != info["path"]:
                            raise FileNotFoundError(f"The linked recording '{src}' is missing. "
                                                    "Restore it before saving a copy.")
                        if (data is not None and os.path.dirname(rel) == "Audio"
                                and dst.lower().endswith(".wav")):
                            os.makedirs(os.path.dirname(dst), exist_ok=True)
                            with open(dst, "xb"):
                                copied.append(dst)
                            save_audio(dst, data, self.sr, "float")
                        continue
                    if os.path.exists(dst):
                        if not filecmp.cmp(src, dst, shallow=False):
                            raise FileExistsError(f"Different audio already exists at '{dst}'. Choose a different folder.")
                        continue
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with open(src, "rb") as source, open(dst, "xb") as target:
                        copied.append(dst)
                        shutil.copyfileobj(source, target)
            self._write_snapshot(path, snapshot)
        except Exception:
            for file in copied:
                try:
                    os.unlink(file)
                except OSError:
                    pass
            raise
        self.folder = new_folder
        self.pool.files = snapshot["files"]
        self.name = new_name
        self.saved_path = path
        self.dirty = False
        recovery, self._recovery_path = self._recovery_path, None
        if recovery and os.path.normcase(os.path.abspath(recovery)) != os.path.normcase(os.path.abspath(path)):
            try:
                os.unlink(recovery)
            except OSError:
                pass
        return path

    @staticmethod
    def _write_snapshot(path, snapshot):
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile("w", dir=folder, suffix=".tmp", encoding="utf-8", delete=False) as fh:
                temp = fh.name
                json.dump(snapshot, fh, indent=1, default=_json_default)
            os.replace(temp, path)
            temp = None
        finally:
            if temp is not None:
                try:
                    os.unlink(temp)
                except OSError:
                    pass

    def save_recovery(self):
        """Publish an untitled project's media references without changing its working identity."""
        path = self._recovery_path or os.path.join(self.folder, "Recovered Song" + PROJECT_EXT)
        if self._recovery_path is None and os.path.exists(path):
            path = os.path.join(self.folder, f"Recovered Song {uid()[:6]}{PROJECT_EXT}")
        snapshot = self.to_dict()
        snapshot["name"] = "Recovered Song"
        self._write_snapshot(path, snapshot)
        self._recovery_path = path
        return path

    def remove_folder_if_unused(self):
        """A never-saved project's folder that holds no files is clutter: delete it (empty dirs only)."""
        if self.saved_path or not os.path.isdir(self.folder):
            return False
        for root, _dirs, files in os.walk(self.folder):
            if files:
                return False
        for root, dirs, _files in os.walk(self.folder, topdown=False):
            for d in dirs:
                try:
                    os.rmdir(os.path.join(root, d))
                except OSError:
                    return False
        try:
            os.rmdir(self.folder)
        except OSError:
            return False
        return True

    @staticmethod
    def open(path) -> "Project":
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        p = Project(d.get("name", "Project"), d.get("sr", 44100), folder=os.path.dirname(os.path.abspath(path)))
        p.load_state(d)
        p.saved_path = path
        p.dirty = False
        return p


# ============================================================================ undo
class UndoStack:
    def __init__(self, project: Project, limit=60):
        self.project = project
        self.undo: list = []
        self.redo: list = []
        self.limit = limit
        self.restored_version = False

    def _snap(self, full_project=False):
        d = self.project.to_dict()
        d.pop("files", None)
        d.pop("name", None)  # Save As changes the working identity, even across earlier undo points.
        # Only version restores replace writing. Ordinary edits never rewind
        # the live lyric draft or the song checklist.
        if not full_project:
            d.pop("lyrics", None)
            d.pop("checklist", None)
        return json.loads(json.dumps(d, default=_json_default))

    def push(self, label="Edit", *, full_project=False):
        self.undo.append((label, self._snap(full_project)))
        if len(self.undo) > self.limit:
            self.undo.pop(0)
        self.redo.clear()
        self.project.dirty = True

    def _restore(self, state):
        files = self.project.pool.files
        lyrics = self.project.lyrics
        ticks = self.project.checklist
        self.project.load_state(state)
        self.project.pool.files = files
        self.restored_version = "lyrics" in state
        if not self.restored_version:
            self.project.lyrics = lyrics
            self.project.checklist = ticks
        # A mixer undo does not change the source feeding a live rack. Keep
        # verified input buffers so the worker can finish its queued audio.
        live = {t.id: self.project._live_cache[t.id] for t in self.project.mix_tracks()
                if t.id in self.project._live_cache and self.project.live_ready(t)}
        self.project.invalidate()
        self.project._live_cache.update(live)
        self.project.dirty = True

    def do_undo(self):
        if not self.undo:
            return None
        label, st = self.undo.pop()
        self.redo.append((label, self._snap(full_project="lyrics" in st)))
        self._restore(st)
        return label

    def do_redo(self):
        if not self.redo:
            return None
        label, st = self.redo.pop()
        self.undo.append((label, self._snap(full_project="lyrics" in st)))
        self._restore(st)
        return label

    def can_undo(self):
        return bool(self.undo)

    def can_redo(self):
        return bool(self.redo)


# ============================================================================ editing ops
def split_clip(project: Project, track: Track, clip: Clip, pos: int):
    if not (clip.start < pos < clip.end):
        return None
    cut = pos - clip.start
    right = copy.copy(clip)
    right.id = uid()
    right.crop(cut, clip.length)
    clip.crop(0, cut)
    # Clip order decides which take is heard wherever clips overlap.
    track.clips.insert(track.clips.index(clip) + 1, right)
    return right


def split_at(project, tracks, pos):
    out = []
    for t in tracks:
        for c in list(t.clips):
            r = split_clip(project, t, c, pos)
            if r:
                out.append(r)
    return out


def delete_range(project: Project, tracks, start, end, ripple=False):
    for t in tracks:
        for c in list(t.clips):
            split_clip(project, t, c, start)
        for c in list(t.clips):
            split_clip(project, t, c, end)
        t.clips = [c for c in t.clips if not (c.start >= start and c.end <= end)]
        if ripple:
            for c in t.clips:
                if c.start >= end:
                    c.start -= (end - start)


def copy_range(project: Project, track: Track, start, end):
    """Copy the overlapping clip pieces with starts relative to the selected range."""
    out = []
    for c in track.clips:
        s0, s1 = max(c.start, start), min(c.end, end)
        if s1 <= s0:
            continue
        nc = copy.copy(c)
        nc.id = uid()
        nc.crop(s0 - c.start, s1 - c.start)
        nc.start -= start
        out.append(nc)
    return out


def paste(project: Project, track: Track, clips, pos, overwrite=True):
    if not clips:
        return []
    span = max(c.start + c.length for c in clips)
    if overwrite:
        delete_range(project, [track], pos, pos + span)
    added = []
    for c in clips:
        nc = copy.deepcopy(c)
        nc.id = uid()
        nc.start = pos + c.start
        track.clips.append(nc)
        added.append(nc)
    return added


def trim_to_range(project, tracks, start, end):
    for t in tracks:
        delete_range(project, [t], 0, start)
        delete_range(project, [t], end, max(end, t.end) + 1)


def process_range(project: Project, track: Track, start, end, fn, label="Process", xfade_ms=5.0, pass_pos=False,
                  *, clip_ids=None):
    """Apply fn(audio)->audio to [start, end), optionally limited to specific takes.

    A new source file is written per affected clip, so the original stays for undo.
    """
    sr = project.sr
    xf = int(xfade_ms / 1000 * sr)
    changed = 0
    for c in list(track.clips):
        if clip_ids is not None and c.id not in clip_ids:
            continue
        s0, s1 = max(c.start, start), min(c.end, end)
        if s1 <= s0:
            continue
        src = project.pool.get(c.file_id)
        a = c.src_in + (s0 - c.start)
        b = c.src_in + (s1 - c.start)
        new_src = src.copy()
        seg = src[a:b]
        out = dsp.as2d(fn(seg, s0) if pass_pos else fn(seg))
        if out.shape[1] != new_src.shape[1]:
            if new_src.shape[1] == 1:
                new_src = np.repeat(new_src, 2, axis=1)
                seg = np.repeat(seg, 2, axis=1)
            else:
                out = np.repeat(out, 2, axis=1) if out.shape[1] == 1 else out[:, :new_src.shape[1]]
        out = out[: len(seg)] if len(out) >= len(seg) else np.vstack(
            [out, np.zeros((len(seg) - len(out), out.shape[1]), np.float32)])
        # crossfade the edges so edits never click (only where the range is inside the clip)
        f = min(xf, len(seg) // 4)
        if f > 0:
            ramp = np.linspace(0, 1, f, dtype=np.float32)[:, None]
            if a > c.src_in:
                out[:f] = seg[:f] * (1 - ramp) + out[:f] * ramp
            if b < c.src_in + c.length:
                out[-f:] = out[-f:] * (1 - ramp) + seg[-f:] * ramp
        new_src[a:b] = out
        c.file_id = project.pool.add_array(new_src, f"{c.name}_{label}")
        changed += 1
    project.invalidate(track)
    return changed


def bounce_track(project: Project, track: Track, name=None):
    """Print the track's FX into a new audio clip (like Audition's Bounce to New Track)."""
    off, a = project.track_audio(track)
    t = project.add_track(name or f"{track.name} (bounced)", "vocal", track.role, style="Raw (no effects)",
                          index=project.tracks.index(track) + 1)
    t.volume_db, t.pan = track.volume_db, track.pan
    if len(a):
        project.add_clip_from_array(t, a, off, t.name)
    return t
