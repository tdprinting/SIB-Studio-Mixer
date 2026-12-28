"""Bounded handoff from the audio callback to a recording worker."""
from __future__ import annotations

from collections import deque
import threading

import numpy as np


def usable_takes(takes, sr, punch=False):
    minimum = 1 if punch else round(0.2 * sr)
    return [(start, data) for start, data in takes if len(data) >= minimum]


def add_takes(project, track, takes, punch=False):
    """Add captured audio as new takes, blending punch edges into the previous take."""
    first = max((clip.take for clip in track.clips), default=0) + 1
    for number, (start, data) in enumerate(takes, first):
        name = f"{track.name} {'punch' if punch else 'take'} {number}"
        clip = project.add_clip_from_array(track, data, start, name, number)
        if punch:
            clip.fade_in = clip.fade_out = min(round(0.006 * project.sr), clip.length // 4)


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
