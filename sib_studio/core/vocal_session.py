"""Desktop audition and non-destructive transfer of a vocal-led SIB beat."""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import tempfile
import time

import numpy as np

from . import vocal_analysis, vocal_fit, vocal_source, vocal_timing
from .analysis import integrated_lufs
from .audio_io import portable_basename
from .automatch import lock_beat
from .beatgen import credits, engine as E, session
from .project import Clip, Marker, Project, PROJECT_EXT


@dataclass(frozen=True)
class Guide:
    take: vocal_source.VocalTake
    analysis: vocal_analysis.VocalAnalysis
    lufs: float
    peak: float

    @property
    def gain(self):
        return self.match(-20.)

    def match(self, target):
        return min(10.**((target-self.lufs)/20.), .50/max(self.peak, 1e-6), 64.)


@dataclass(frozen=True)
class Backing:
    song: vocal_fit.Song
    audio: np.ndarray
    rate: int
    lufs: float
    peak: float


@dataclass(frozen=True)
class Monitor:
    audio: np.ndarray
    timing: vocal_timing.Timing
    beat_gain: float
    voice_gain: float


def _report(progress, text, fraction):
    if progress:
        progress(text, fraction)


def _peak(audio):
    return max(abs(float(np.min(audio))), abs(float(np.max(audio))))


def prepare(source, take_id, *, sr=44100, progress=None):
    _report(progress, "Reading the dry vocal", 0.)
    take = vocal_source.load_take(source, take_id, sr)
    hint = take.bpm if take.bpm and 40 <= take.bpm <= 220 else None
    analysis = vocal_analysis.analyze(take.audio, sr, hint,
                                      lambda text, f: _report(progress, text, .08+f*.91))
    return Guide(take, analysis, integrated_lufs(take.audio, sr), _peak(take.audio))


def generate(guide, options=vocal_fit.Options(), *, seed=None, progress=None, recent=()):
    song = vocal_fit.compose(guide.take, guide.analysis, options, seed=seed, progress=progress, recent=recent)
    return render(guide, song, progress=progress)


def render(guide, song, *, progress=None):
    sr = guide.take.sr
    with session.read_banks():
        audio = E.render_mix(song.plan, sr, lambda text,f: _report(progress, text, .11+.86*f), recording=True)
    peak = _peak(audio) if len(audio) else 0.
    if not np.isfinite(peak) or peak < 1e-6:
        raise ValueError("This arrangement was silent. Try a different style or check the sound banks.")
    _report(progress, "Fitting the vocal to the beat", .98)
    return Backing(song, audio, sr, integrated_lufs(audio, sr), peak)


def monitor(guide, backing, *, mode="original", nudge_ms=0., level_db=0., listen="mix"):
    """Switch the listening balance or phrase feel without generating another beat."""
    if not -18 <= level_db <= 18 or listen not in ("mix", "original", "beat", "voice"):
        raise ValueError("Choose a listening balance and a vocal level within ±18 dB.")
    take = guide.take
    if take.sr != backing.rate:
        raise ValueError("The vocal and beat must share the same sample rate.")
    clock = backing.song.clock
    timing = vocal_timing.place(guide.analysis, clock, take.sr, len(take.audio),
                                mode=mode, nudge_ms=nudge_ms)
    original = (timing if mode == "original" and not nudge_ms else
                vocal_timing.place(guide.analysis, clock, take.sr, len(take.audio)))
    which = original if listen == "original" else timing
    frames = max(len(backing.audio), timing.end, original.end)
    gain = guide.match(max(-29., min(-18., backing.lufs-1.5)))*10.**(level_db/20.)
    # Keep the A/B gain fixed, even when the two versions peak at different times.
    trim = min(1., .975/max(.001, backing.peak+guide.peak*gain))
    n = len(backing.audio)
    if listen == "beat":
        audio = np.empty((frames, 2), np.float32)
        np.multiply(backing.audio, trim, out=audio[:n])
        audio[n:] = 0.
    else:
        audio = which.render(take.audio, frames)
        # An eight-bar guide may accompany a much longer beat. Avoid
        # running gain passes over the silent remainder of the vocal.
        audio[:which.end] *= gain
        if listen != "voice":
            audio[:n] += backing.audio
        if trim != 1.:
            audio[:which.end if listen == "voice" else frames] *= trim
    return Monitor(audio, timing, trim, gain*trim)


def stage(guide, backing, audition, folder):
    """Build independent tracks for either a new project or one-step insertion."""
    plan = backing.song.plan
    p = Project(name=plan["title"], sr=backing.rate, folder=str(folder))
    p.bpm, p.key_root, p.key_scale = plan["bpm"], plan["root"], plan["scale"].title()
    beat = p.add_track(plan["title"][:40], "beat")
    beat.volume_db = 0.
    take = guide.take
    name = ("Lead · "+take.name)[:40]
    track = p.add_track(name, "vocal", role="Lead")
    track.volume_db = 0.
    track.fx_bypass = True
    beat_gain = 20*math.log10(audition.beat_gain)
    vocal_gain = 20*math.log10(audition.voice_gain)
    beat_id, fid = p.pool.add_arrays(((backing.audio, plan["title"]), (take.audio, "Original vocal")))
    beat.clips.append(Clip(beat_id, 0, len(backing.audio), name=plan["title"], gain_db=beat_gain))
    for piece in audition.timing.pieces:
        clip = piece.clip(fid, take.name)
        clip.gain_db = vocal_gain
        track.clips.append(clip)
    p.markers = [Marker(round(t*p.sr), name, kind="section") for t,name in E.section_markers(plan)]
    lock_beat(p, "Beat Maker")
    from .beatgen import flow_coach, project_beat
    p.beat_flow = flow_coach.bind(flow_coach.snapshot(plan), [beat_id])
    p.beat_plan = project_beat.capture(plan)
    return p


def install(project, staged, *, mute_source=None):
    """Install a staged pair on the UI thread after the caller takes an undo snapshot."""
    if project.sr != staged.sr or Path(project.folder).resolve() != Path(staged.folder).resolve():
        raise ValueError("The destination changed. Open the vocal tool again.")
    if set(project.pool.files).intersection(staged.pool.files):
        raise ValueError("This beat has already been added.")
    project.route_generated_tracks(staged.tracks, (t for t in project.tracks
                                   if t.kind == "beat" or t.id == mute_source))
    project.pool.files.update(staged.pool.files)
    project.pool.cache.update(staged.pool.cache)
    project.tracks[:0] = staged.tracks
    project.bpm, project.beat_offset_s, project.time_sig = staged.bpm, 0., 4
    project.key_root, project.key_scale, project.a4 = staged.key_root, staged.key_scale, 440.
    project.markers = sorted([m for m in project.markers if m.kind != "section"] + staged.markers,
                             key=lambda m: m.pos)
    project.dirty = True
    project.invalidate()
    lock_beat(project, "Beat Maker")
    project.beat_flow = staged.beat_flow
    project.beat_plan = staged.beat_plan


def _publish_song(work, folder):
    """Windows can briefly hold a freshly written WAV open during a scan."""
    for delay in (.025, .050, .100, .200, None):
        try:
            work.rename(folder)
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33) or delay is None:
                raise
            if folder.exists():
                raise FileExistsError(str(folder)) from exc
            time.sleep(delay)


def save_new(guide, backing, audition, parent):
    """Use a fresh subfolder on every save. Never overwrite the source project or audio."""
    plan = backing.song.plan
    name = portable_basename(plan["title"], "New song", 54)
    with tempfile.TemporaryDirectory(prefix=".sib-vocal-", dir=parent) as root:
        work = Path(root)/"song"
        p = stage(guide, backing, audition, work)
        attribution = credits.for_plan(plan)
        if attribution:
            (work/"Instrument credits.txt").write_text(attribution+"\n", encoding="utf-8")
        for index in range(1, 10000):
            title = name if index == 1 else f"{name} {index}"
            folder = Path(parent)/title
            if folder.exists():
                continue
            score = work/(title+".sibbeat.json")
            path = work/(title+PROJECT_EXT)
            E.save_plan_json(plan, score)
            p.save(str(path))
            try:
                _publish_song(work, folder)
            except FileExistsError:
                score.unlink()
                path.unlink()
                continue
            return str(folder/path.name)
    raise FileExistsError("Choose another folder for this song.")
