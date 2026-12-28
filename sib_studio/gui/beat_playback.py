"""Sample-clocked playback of completed Beat Maker mixes. No Qt or input stream."""
from __future__ import annotations

import threading
import time

import numpy as np

from ..core.beatgen.compare import section_loop


class _Region:
    def __init__(self, mix, sr, loop):
        if mix.ndim != 2 or mix.shape[1] != 2 or not len(mix):
            raise ValueError("Choose a nonempty stereo beat.")
        self.source = mix
        self.loop = loop
        self.lo, self.hi = loop or (0, len(mix))
        # Prepare the true join off the audio thread. A seek then only moves
        # a cursor, even in a section that spans many bars.
        self.audio = section_loop(mix, sr, self.lo, self.hi, self.lo) if loop else mix

    def start(self, frame):
        return frame if self.lo <= frame < self.hi else self.lo

    def read(self, out, frame):
        n = len(out)
        written = 0
        while written < n:
            count = min(n-written, self.hi-frame)
            offset = frame-self.lo
            out[written:written+count] = self.audio[offset:offset+count]
            written += count
            frame += count
            if frame == self.hi:
                if not self.loop:
                    out[written:] = 0.
                    break
                frame = self.lo
        return frame


class BeatPlayback:
    """One output cursor; publish mixes and seeks atomically between audio blocks."""

    def __init__(self, mix, sr, frame=0, loop=None):
        self.sr = sr
        self._region = _Region(mix, sr, loop)
        self.position = self._region.start(frame)
        self._selected = self._request = (self._region, 0, self.position)
        self._since_seek = 0
        self._clock = None
        self.ended = False
        self._stopping = False
        self.stopped = threading.Event()
        width = max(2, round(.006*sr))
        self._ramp = (.5-.5*np.cos(np.linspace(0., np.pi, width, dtype="f")))[:, None]
        self._linear = np.arange(width, dtype="f")[:, None]
        self._tail = np.empty((width, 2), "f")
        self._fade = width
        # A paused position is usually not a zero crossing. Do this only on
        # initial playback, never on each trip around a resumed section.
        self._attack = np.linspace(0., 1., max(2, round(.0012*sr)), dtype="f")[:, None]
        self._entry = 0 if self.position != self._region.lo else len(self._attack)

    def replace(self, mix, loop=None, *, seek=None):
        """Changing the balance follows the next sample; a deliberate seek wins."""
        region, serial, frame = self._request
        if mix is not region.source or loop != region.loop:
            region = _Region(mix, self.sr, loop)
        if seek is not None:
            serial += 1
            frame = seek
        self._request = (region, serial, frame)

    def audible_frame(self):
        """Estimate the sample at the speakers, bounded by frames actually sent."""
        clock = self._clock
        if clock is None:
            return self.position
        frame, lo, hi, loop, when, count = clock
        behind = min(count, max(0, round((when-time.monotonic())*self.sr)))
        return lo + (frame-lo-behind) % (hi-lo) if loop else frame-behind

    def release(self):
        self._stopping = True

    def write(self, out, latency=0.):
        """Fill one device block. Return False after the final or release block."""
        if self.ended or not len(out):
            out.fill(0.)
            return not self.ended
        request = self._request
        region, serial, frame = request
        width = len(self._ramp)
        if request is not self._selected and self._fade == width:
            seeking = serial != self._selected[1]
            next_frame = region.start(frame if seeking else self.position)
            if region is not self._region or seeking:
                self._region.read(self._tail, self.position)
                self._tail *= self._ramp[::-1]
                self._fade = 0
                if seeking or next_frame != self.position or self._region.loop != region.loop:
                    self._since_seek = 0
                self.position = next_frame
                self._region = region
            self._selected = request
        region = self._region
        count = len(out) if region.loop else min(len(out), region.hi-self.position)
        self.position = region.read(out, self.position)
        if self._fade < width:
            n = min(count, width-self._fade)
            part = slice(self._fade, self._fade+n)
            out[:n] *= self._ramp[part]
            out[:n] += self._tail[part]
            self._fade += n
        if self._entry < len(self._attack):
            n = min(count, len(self._attack)-self._entry)
            out[:n] *= self._attack[self._entry:self._entry+n]
            self._entry += n
        self._since_seek += count
        when = time.monotonic()+latency+count/self.sr
        self._clock = self.position, region.lo, region.hi, region.loop, when, self._since_seek
        if self._stopping:
            n = min(count, width)
            # Even a 32-frame output buffer must end on zero.
            out[:n] *= self._linear[:n][::-1] / max(1, n-1)
            out[n:] = 0.
        self.ended = self._stopping or self.position == region.hi
        if self.ended:
            self.stopped.set()
        return not self.ended
