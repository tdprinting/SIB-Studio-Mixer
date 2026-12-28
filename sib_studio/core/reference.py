"""Prepare the selected reference for the playback monitor."""
from __future__ import annotations

from copy import copy, deepcopy
from dataclasses import dataclass

import numpy as np

from . import analysis


@dataclass(frozen=True, eq=False)
class ReferenceAudio:
    offset: int
    samples: np.ndarray
    peak_db: float

    @property
    def end(self):
        return self.offset + len(self.samples)


@dataclass(frozen=True, eq=False)
class ReferenceMonitor:
    audio: ReferenceAudio
    gain_db: float
    mix_lufs: float | None = None
    reference_lufs: float | None = None

    @property
    def gain(self):
        return 10.0 ** (self.gain_db / 20.0)


def snapshot(project):
    """Copy mutable mix state and cache indexes. Source and rendered arrays are shared."""
    view = copy(project)
    view.tracks, view.master_fx, view.sends = deepcopy((project.tracks, project.master_fx, project.sends))
    view.pool = copy(project.pool)
    view.pool.project = view
    view.pool.files = project.pool.files.copy()
    view.pool.cache = project.pool.cache.copy()
    for key in ("_render_cache", "_final_cache", "_send_cache", "_stage_cache", "_last_chain", "_live_cache"):
        setattr(view, key, getattr(project, key).copy())
    return view


def render_audio(project, track, cancel=None):
    offset, audio = project.render_track_dry(track)
    if not len(audio):
        raise ValueError("The selected reference has no active audio clips.")
    peak = analysis.true_peak_db(audio, project.sr, cancel=cancel)
    if peak < -100:
        raise ValueError("The selected reference is silent.")
    return ReferenceAudio(offset, audio, peak)


def _shared_excerpt(project, media, span, playhead):
    """Measure no more than 12 seconds at matching timeline positions."""
    mix_end = max((c.end for t in project.audible_tracks() for c in t.clips if not c.muted), default=0)
    low, high = max(0, media.offset), min(media.end, mix_end)
    if span:
        a, b = max(low, span[0]), min(high, span[1])
    else:
        a = min(max(low, playhead), max(low, high - 4 * project.sr))
        b = high
    b = min(b, a + 12 * project.sr)
    return (a, b) if b > a else None


def prepare_monitor(project, media, span, playhead, mode, master_buffer=None, cancel=None):
    """Match reference gain to the current mix mode, with output headroom for the whole reference."""
    limit = -1.02 - media.peak_db
    excerpt = _shared_excerpt(project, media, span, playhead) if mode != "original" else None
    if excerpt is None:
        return ReferenceMonitor(media, min(0.0, limit))
    a, b = excerpt
    ref_lufs = analysis.integrated_lufs(media.samples[a - media.offset:b - media.offset], project.sr)
    if cancel and cancel():
        raise InterruptedError()
    if ref_lufs <= -69.0:
        return ReferenceMonitor(media, min(0.0, limit))
    if master_buffer is not None:
        mix = master_buffer[a:b]
    else:
        # Give the master chain time to settle before the measured part of an excerpt.
        first = max(0, a - 2 * project.sr) if mode == "master" else a
        mix = project.mixdown(first, b, master=mode == "master", dry=mode == "dry", cancel=cancel)[a - first:]
    mix_lufs = analysis.integrated_lufs(mix, project.sr)
    if mix_lufs <= -69.0:
        return ReferenceMonitor(media, min(0.0, limit))
    gain = min(12.0, mix_lufs - ref_lufs, limit)
    return ReferenceMonitor(media, gain, mix_lufs, ref_lufs + gain)
