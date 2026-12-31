"""Bounded handoff from the audio callback to a recording worker."""
from __future__ import annotations

from collections import deque
import os
import tempfile
import threading

import numpy as np


def usable_takes(takes, sr, punch=False):
    minimum = 1 if punch else round(0.2 * sr)
    return [(start, data) for start, data in takes if len(data) >= minimum]


def add_takes(project, track, takes, punch=False):
    """Add captured audio as new takes, blending punch edges into the previous take."""
    _add_batch(project, [(track, takes)], punch)


def _add_batch(project, lanes, punch, before_attach=None):
    """Write every singer and loop pass together, then attach the clips as one edit."""
    from .project import Clip

    planned = []
    for track, takes in lanes:
        first = max((clip.take for clip in track.clips), default=0) + 1
        for number, (start, data) in enumerate(takes, first):
            name = f"{track.name} {'punch' if punch else 'take'} {number}"
            clip = Clip("", int(start), len(data), name=name, take=number)
            if punch:
                clip.fade_in = clip.fade_out = min(round(0.006 * project.sr), clip.length // 4)
            planned.append((track, clip, data))
    if not planned:
        return
    ids = project.pool.add_arrays((data, clip.name) for _, clip, data in planned)
    if before_attach is not None:
        before_attach()
    for (track, clip, _), fid in zip(planned, ids):
        clip.file_id = fid
        track.clips.append(clip)
    project.dirty = True


class PendingRecording:
    """Keep the worker's finished buffers independent of later transport activity."""

    def __init__(self, project, lanes, punch=False, gaps=False):
        self.project = project
        self.sr = project.sr
        self.punch = punch
        self.gaps = gaps
        self.lanes = []
        for track, takes in lanes:
            takes = usable_takes(takes, self.sr, punch)
            if takes:
                self.lanes.append((track.id, track.name, takes))

    def publish(self, project, before_attach):
        if project is not self.project or project.sr != self.sr:
            raise ValueError("The song or sample rate changed. Save the recording in a separate folder.")
        lanes = []
        for tid, name, takes in self.lanes:
            track = project.track(tid)
            if track is None or track.kind != "vocal":
                raise ValueError(f"The recording lane '{name}' is missing. Undo its deletion or save separately.")
            lanes.append((track, takes))
        _add_batch(project, lanes, self.punch, before_attach)

    def rescue(self, destination):
        """Save only these takes in a fresh project with independent float WAVs."""
        from .project import Project, Track

        folder = tempfile.mkdtemp(prefix="SIB Recovered Vocals ", dir=destination)
        recovered = Project("Recovered Vocals", self.sr, folder=folder)
        recovered.master_fx = []
        recovered.bpm = self.project.bpm
        recovered.time_sig = self.project.time_sig
        recovered.beat_offset_s = self.project.beat_offset_s
        recovered.tracks = [Track(name) for _, name, _ in self.lanes]
        lanes = [(track, takes) for track, (_, _, takes) in zip(recovered.tracks, self.lanes)]
        _add_batch(recovered, lanes, self.punch)
        return recovered.save(os.path.join(folder, "Recovered Vocals.sibproj"))


class CaptureLane:
    def __init__(self, capacity: int, start: int):
        self.buffer = np.empty(capacity, np.float32)
        self.capacity = capacity
        self.received = self.written = self.freed = 0
        self.pending = deque()
        self.chunks = []
        self.gaps = []
        self.collected = 0
        self.takes = []
        self.take_start = start
        self.take_input = self.take_length = 0

    def push(self, mono, frames: int):
        """Single device writer. Accept a block as a unit and keep its absolute stream offset."""
        source = self.received
        self.received += frames
        if mono is None or frames > self.capacity - (self.written - self.freed):
            return
        w = self.written
        first = min(frames, self.capacity - w % self.capacity)
        self.buffer[w % self.capacity:w % self.capacity + first] = mono[:first]
        self.buffer[:frames - first] = mono[first:]
        self.written = w + frames
        self.pending.append((source, w, frames))

    def select(self, first: int, frames: int):
        if not self.take_length:
            self.take_input = first
        self.take_length += frames

    def end_take(self, next_start: int):
        if self.take_length:
            self.takes.append((self.take_start, self.take_input, self.take_length))
            self.take_length = 0
        self.take_start = next_start

    def _gap(self, end):
        if end > self.collected:
            self.gaps.append((self.collected, end))
            self.chunks.append(np.zeros(end - self.collected, np.float32))
            self.collected = end

    def drain(self):
        """Single worker reader. Keep a gap as silence so later audio retains its position."""
        while self.pending:
            source, w, frames = self.pending.popleft()
            self._gap(source)
            start = w % self.capacity
            first = min(frames, self.capacity - start)
            self.chunks.append(self.buffer[start:start + first].copy())
            if first < frames:
                self.chunks.append(self.buffer[:frames - first].copy())
            self.collected = source + frames
            self.freed = w + frames

    def finish(self, latency: int):
        self.drain()
        self._gap(self.received)
        self.end_take(self.take_start)
        if not self.takes or not self.chunks:
            return []
        source = np.concatenate(self.chunks)
        takes = []
        for start, selected, frames in self.takes:
            lo = selected + latency
            a, b = max(0, lo), min(len(source), lo + frames)
            if b > a:
                takes.append((max(0, start + a - lo), source[a:b]))
        return takes


class CaptureWorker:
    def __init__(self, lanes):
        self.lanes = lanes
        self.done = threading.Event()
        self.thread = threading.Thread(target=self._run, name="SIB-capture", daemon=True)
        self.thread.start()

    def _run(self):
        while not self.done.is_set():
            for lane in self.lanes.values():
                lane.drain()
            self.done.wait(0.004)

    def finish(self, latencies):
        self.done.set()
        self.thread.join()
        return {pid: lane.finish(latencies.get(pid, 0)) for pid, lane in self.lanes.items()}
