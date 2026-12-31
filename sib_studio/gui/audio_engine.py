"""Real-time playback, live effects and multi-person recording (sounddevice / PortAudio).

Playback: each track either plays a finished render, or (real-time effects) plays the audio that comes
before its live effects through a LiveRack. A look-ahead thread (TrackRunner) runs those racks a little
ahead of the playhead, so a knob change is heard ~0.1 s later and a busy GUI can't cause dropouts.

People: a producer and up to two singers, each with their own microphone (input device + channel) and
headphones (output device). The producer's output device is the clock; every other device runs on its
own clock and is bridged with a DriftBuffer, which resamples by a hair to stay in step - that is what
lets a laptop's 3.5 mm jack, a USB headset and Bluetooth headphones all play at the same time. Each
person's mic can go through an input rack (live auto-tune, EQ, reverb...) into everyone's headphones,
and every armed person records to their own take, lined up for their own devices' delay.
"""
from __future__ import annotations

import sys
import threading
import time
from collections import deque
from queue import Empty, SimpleQueue
from typing import NamedTuple

import numpy as np

try:
    import sounddevice as sd  # type: ignore
except Exception:  # pragma: no cover
    sd = None

from ..core import dsp, transport
from ..core.automation import SEND_OFF_DB, control_curve, send_gain
from ..core.capture import CaptureLane, CaptureWorker


# ----------------------------------------------------------------------------- devices
def list_devices():
    """-> (inputs, outputs) lists of (index, label, max_channels, default_sr)."""
    if sd is None:
        return [], []
    ins, outs = [], []
    try:
        apis = sd.query_hostapis()
        for i, d in enumerate(sd.query_devices()):
            api = apis[d["hostapi"]]["name"] if d["hostapi"] < len(apis) else ""
            label = f"{d['name']}  [{api}]"
            if d["max_input_channels"] > 0:
                ins.append((i, label, d["max_input_channels"], d["default_samplerate"]))
            if d["max_output_channels"] > 0:
                outs.append((i, label, d["max_output_channels"], d["default_samplerate"]))
    except Exception:
        pass
    return ins, outs


def default_devices():
    if sd is None:
        return None, None
    try:
        d = sd.default.device
        return (d[0] if d[0] is not None and d[0] >= 0 else None,
                d[1] if d[1] is not None and d[1] >= 0 else None)
    except Exception:
        return None, None


BT_WORDS = ("bluetooth", "hands-free", "handsfree", "airpods", "buds", "bt ", "wh-", "wf-", "jbl", "beats",
            "bose", "sony wh", "headset (", "hfp", "a2dp")
JACK_WORDS = ("realtek", "high definition audio", "conexant", "headphones (", "speakers (", "line in", "mic in",
              "microphone (realtek", "3.5")
USB_WORDS = ("usb", "focusrite", "scarlett", "audient", "presonus", "behringer", "motu", "steinberg",
             "blue yeti", "yeti", "at2020", "shure mv", "rode", "hyperx", "razer", "steelseries", "logitech",
             "corsair", "fifine", "maono", "tascam", "zoom")


def device_kind(label):
    """Best guess from the device name: 'bluetooth' | 'usb' | 'jack' (built-in 3.5 mm) | ''."""
    s = (label or "").lower()
    if any(w in s for w in BT_WORDS):
        return "bluetooth"
    if any(w in s for w in USB_WORDS):
        return "usb"
    if any(w in s for w in JACK_WORDS):
        return "jack"
    return ""


def resolve_device(label, want_input):
    """Saved device label -> current PortAudio index (indices change when devices are plugged in).
    None/'' = the system default."""
    if not label:
        return None
    if isinstance(label, int):
        return label
    ins, outs = list_devices()
    pool = ins if want_input else outs
    for i, lab, *_ in pool:
        if lab == label:
            return i
    name = label.split("  [")[0].strip().lower()
    for i, lab, *_ in pool:                 # same device on another driver
        if lab.split("  [")[0].strip().lower() == name:
            return i
    return None


def make_click(sr, accent=False):
    n = int(0.03 * sr)
    t = np.arange(n) / sr
    f = 1760.0 if accent else 1175.0
    return (np.sin(2 * np.pi * f * t) * np.exp(-t * 120) * (0.5 if accent else 0.35)).astype(np.float32)


# ----------------------------------------------------------------------------- clock bridge
class DriftBuffer:
    """FIFO between two audio devices that run on their own clocks. The reader resamples very slightly
    (at most 0.5 %) to keep the fill level steady, so neither side ever runs dry or overflows."""

    def __init__(self, ch, sr, seconds=2.0):
        self.ch = int(ch)
        self.cap = int(seconds * sr)
        self.buf = np.zeros((self.cap, self.ch), np.float32)
        self.w = 0                  # total samples written
        self.r = 0.0                # total samples read (fractional)
        self.max_w = 0
        self.max_r = 0
        self.ratio = 1.0
        self.started = False
        self.underruns = 0
        self.lock = threading.Lock()

    @property
    def target(self):
        return max(1.5 * (self.max_w + self.max_r), 128.0)

    def delay_samples(self):
        return int(self.target)

    def write(self, x):
        x = np.asarray(x, np.float32)
        if x.ndim == 1:
            x = x[:, None]
        n = len(x)
        if n == 0:
            return
        with self.lock:
            self.max_w = max(self.max_w, n)
            a = self.w % self.cap
            k = min(n, self.cap - a)
            self.buf[a:a + k] = x[:k, : self.ch]
            if k < n:
                self.buf[: n - k] = x[k:, : self.ch]
            self.w += n

    def read(self, n):
        out = np.zeros((n, self.ch), np.float32)
        with self.lock:
            self.max_r = max(self.max_r, n)
            tgt = self.target
            f = self.w - self.r
            if not self.started:
                if f < tgt + n:
                    return out
                self.started = True
            if f < n + 2:                       # ran dry: refill to the target before playing again
                self.started = False
                self.underruns += 1
                return out
            if f > self.cap - 2 * n:            # far behind: skip ahead
                self.r = self.w - tgt
                f = tgt
            err = (f - tgt) / tgt
            want = 1.0 + float(np.clip(err * 0.004, -0.005, 0.005))
            self.ratio += 0.05 * (want - self.ratio)
            pos = self.r + np.arange(n) * self.ratio
            i0 = np.floor(pos).astype(np.int64)
            fr = (pos - i0)[:, None].astype(np.float32)
            a = self.buf[i0 % self.cap]
            b = self.buf[(i0 + 1) % self.cap]
            out[:] = a + (b - a) * fr
            self.r += n * self.ratio
        return out


# ----------------------------------------------------------------------------- live track runner
def _mix_tracks(out, position, tracks, live, offset=0, use_render=False, sends=None):
    """Sum one contiguous timeline span using a single published view of the mixer."""
    frames = len(out)
    end = position + frames
    for t in tracks:
        if not t["on"]:
            continue
        if sends is not None and t["bus_rack"] is not None:
            continue
        cached = t["fallback"] if use_render else None
        rendered = cached is not None and cached[0] is t["rack"].revision
        wet = live.get(t["id"]) if live else None
        if wet is not None:
            segment = wet[offset:offset + frames]
            start = position
        else:
            track_start, data = (cached[1], cached[2]) if rendered else (t["off"], t["data"])
            start, stop = max(position, track_start), min(end, track_start + len(data))
            segment = data[start - track_start:stop - track_start] if stop > start else None
        extra = None if rendered else t["extra"]  # full track renders already contain the throws
        if extra is not None:
            extra_start, extra_data = extra
            a, b = max(position, extra_start), min(end, extra_start + len(extra_data))
            if b > a:
                combined = np.zeros((frames, 2), np.float32)
                if segment is not None:
                    combined[start - position:start - position + len(segment)] = segment
                combined[a - position:b - position] += extra_data[a - extra_start:b - extra_start]
                segment, start = combined, position
        if segment is None:
            continue
        n = len(segment)
        automation = t["auto"]
        if automation is not None:
            gain = dsp.db_to_lin(np.interp(np.arange(start, start + n), *automation)).astype(np.float32)
            segment = segment * gain[:, None]
        target = out[start - position:start - position + n]
        target[:, 0] += segment[:, 0] * t["gl"]
        target[:, 1] += segment[:, 1] * t["gr"]
        if sends is not None:
            for bus_id, level, curve in t["sends"]:
                if bus_id in sends:
                    gain = level if curve is None else send_gain(0.0, curve, start, n)
                    sends[bus_id][offset + start - position:offset + start - position + n] += segment * (t["fader"] * gain)


class _PreparedBlock(NamedTuple):
    start: int
    routes: tuple
    mix: np.ndarray
    wet: dict
    meter: tuple | None = None


class _RenderQueue:
    """The producer and callback share this queue for one uninterrupted timeline."""

    def __init__(self, position, loop, source_revision):
        self.position = position
        self.loop = loop
        self.source_revision = source_revision
        self.fifo = deque()
        # Keep references to recently consumed blocks for the UI's 2048-frame
        # channel meters. The device callback never scans their samples.
        self.heard = deque(maxlen=5)
        self.heard_start = 0
        self.produced = 0
        self.consumed = 0
        self.inputs = {}  # producer-owned cursors and latency alignment for each rack
        self.recovering = False
        self.resume_at = 0  # first frame expected from the producer after a recovery gap
        self.missed_deadline = False


class TrackRunner:
    """Prepare track inserts in fixed-size chunks, regardless of device callback size."""

    MIN_CHUNK = 512
    LEAD_S = 0.10
    MAX_LEAD_S = 0.40
    HISTORY_S = 0.06

    def __init__(self, engine):
        self.e = engine
        self.block = self.MIN_CHUNK
        self.thread = None
        self.running = False
        self.lead_s = self.LEAD_S
        self._stop = threading.Event()
        # One pending wake-up is enough. SimpleQueue.put never waits for
        # room, and the device callback never waits for a worker lock.
        self._wake = SimpleQueue()
        self._queue = _RenderQueue(0, None, engine._source_revision)
        self.misses = 0
        self.fallback_frames = 0
        self.longest_fallback = 0
        self._fallback_run = 0
        self.effect_errors = 0
        self.prefill_ms = 0.0
        self.meter_target = None
        self._meter_values = deque(maxlen=32)

    def watch_meter(self, target):
        if target != self.meter_target:
            self.meter_target = target
            self._meter_values.clear()

    def read_meter(self):
        """UI thread. Read the largest recent reduction from consumed DSP blocks."""
        result = None
        for _ in range(len(self._meter_values)):
            target, value = self._meter_values.popleft()
            if target == self.meter_target:
                result = value if result is None else max(result, value)
        return result

    def _publish_meter(self, piece):
        meter = piece.meter
        if meter is not None and meter[0] == self.meter_target:
            self._meter_values.append(meter)

    def meter_blocks(self, position, window):
        """Only expose wet samples the output has consumed, split at loop boundaries."""
        q = self._queue
        end = q.consumed
        if not self.running or not q.heard or transport.advance(q.position, end, q.loop) != position:
            return []
        blocks = []
        for piece in q.heard.copy():
            first = max(piece.start, end - window, q.heard_start)
            count = min(piece.start + self.block, end) - first
            if count <= 0:
                continue
            offset = first - piece.start
            start = transport.advance(q.position, first, q.loop)
            for pos, n, _ in transport.block(start, count, q.loop).spans:
                blocks.append((piece.wet, slice(offset, offset + n), pos))
                offset += n
        return blocks

    @property
    def lead(self):
        return max(int(self.lead_s * self.e.sr), 3 * self.block)

    @property
    def queued_frames(self):
        q = self._queue
        return max(0, q.produced - q.consumed)

    def has_work(self):
        return any(t["rack"] or t["bus_rack"] is not None for t in self.e.tracks)

    def start(self, pos):
        self.stop()
        if self.thread is not None and self.thread.is_alive():
            raise RuntimeError("The previous effects worker is still stopping. Try again in a moment.")
        if not self.has_work():
            return
        self.block = max(self.MIN_CHUNK, self.e.blocksize)
        # Batch playback DSP separately from the microphone / device callback.
        self.lead_s = self.LEAD_S
        if getattr(self, "fixed_dsp_frames", None) is None:
            inserts = sum(len(t["rack"]) for t in self.e.tracks
                          if t["rack"] and hasattr(t["rack"], "__len__"))
            if inserts >= 10:
                self.block = max(self.block, 2048)
                # At 128 frames the device can request sixteen slices during
                # one DSP block. Reserve a couple of extra playback blocks
                # for a dense mix. Live mic monitoring stays on the device
                # buffer and the worker releases this reserve when stable.
                if inserts >= 20 and self.e.blocksize <= 256:
                    self.lead_s = max(self.LEAD_S, min(.19, 5 * self.block / self.e.sr))
        self.reposition(int(pos), self.e.active_loop)
        self._stop = threading.Event()
        started = time.perf_counter()
        q = self._queue
        while q.produced < self.lead:
            self._produce(q)
        self.prefill_ms = 1000.0 * (time.perf_counter() - started)
        self.running = True
        self.thread = threading.Thread(target=self._run, args=(self._stop,), name="SIB-live-fx", daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        self._stop.set()
        self._notify()
        t = self.thread
        if t is not None and t.is_alive():
            t.join(timeout=0.5)
        if t is None or not t.is_alive():
            self.thread = None
        self.reposition(0, None)

    def reposition(self, position, loop):
        """Swap queues at a transport boundary. In-flight chunks stay with the old queue."""
        self._queue = _RenderQueue(position, loop, self.e._source_revision)
        self._notify()

    def _notify(self):
        if self._wake.empty():
            self._wake.put(None)

    def _consumed(self, q, end):
        # Publish the cursor before waking the producer. A short callback
        # can consume several slices of the same prepared block.
        q.consumed = end
        if q.produced - end < self.lead:
            self._notify()

    def sync(self, position, loop, seek=False):
        q = self._queue
        if seek or loop != q.loop or q.source_revision != self.e._source_revision:
            self.reposition(position, loop)

    def _read(self, data, off, position, loop):
        """Read one DSP chunk. Keep its size fixed even when the timeline wraps inside it."""
        if loop is None or position + self.block < loop[1]:
            first = position - off
            if first >= 0 and first + self.block <= len(data) and data.dtype == np.float32:
                return data[first:first + self.block], position + self.block
        segment = np.zeros((self.block, 2), np.float32)
        dest = 0
        ranges = transport.block(position, self.block, loop)
        for p, n, _ in ranges.spans:
            a, b = max(p, off), min(p + n, off + len(data))
            if a < b:
                segment[dest + a - p:dest + b - p] = data[a - off:b - off]
            dest += n
        return segment, ranges.next_position

    def _prime(self, rack, data, off, position, queue, latency, track_index):
        # Discard whole DSP chunks so convolution and other stateful effects never see an odd block.
        # After discarding, the input cursor is exactly latency frames ahead of the requested output.
        history = 0 if queue.recovering else min(int(self.HISTORY_S * self.e.sr), max(0, position - off))
        warm = ((history + latency + self.block - 1) // self.block) * self.block
        cursor = position + latency - warm
        rack.reset(cursor - off, track_index=track_index)
        for i in range(0, warm, self.block):
            segment, cursor = self._read(data, off, cursor, queue.loop)
            rack.process_prepared(segment, transport.advance(position - warm, i, queue.loop), queue.loop)
        return cursor

    def _produce(self, q):
        position = transport.advance(q.position, q.produced, q.loop)
        routes = self.e.tracks
        chunk = {}
        target, meter = self.meter_target, None
        for index, t in enumerate(routes):
            rack, data, off = t["rack"], t["data"], t["off"]
            if not rack:
                # The rack object survives bypass. Its input cursor does not
                # advance while dry, so re-prime it at the current song time.
                if rack is not None:
                    q.inputs.pop(t["id"], None)
                continue
            tid = t["id"]
            try:
                latency = rack.prepare_block()
                if q.loop is None and (position + latency + self.block <= off or position >= off + len(data)):
                    q.inputs.pop(tid, None)
                    continue
                previous = q.inputs.get(tid)
                alignment = rack.alignment
                if previous is None or previous[0] is not rack or previous[2] != alignment:
                    cursor = self._prime(rack, data, off, position, q, latency, index)
                else:
                    cursor = previous[1]
                segment, cursor = self._read(data, off, cursor, q.loop)
                if target is not None and target[0] == tid and t["on"]:
                    chunk[tid], value = rack.process_metered(segment, target[1], position, q.loop)
                    if value is not None:
                        meter = (target, value)
                else:
                    chunk[tid] = rack.process_prepared(segment, position, q.loop)
                q.inputs[tid] = rack, cursor, alignment
            except Exception as ex:
                if q is self._queue:
                    self.e.error = f"Live effects: {ex}"
                    self.effect_errors += 1
                q.inputs.pop(tid, None)
                chunk[tid], _ = self._read(data, off, position, q.loop)
        mix = np.zeros((self.block, 2), np.float32)
        buses = [t for t in routes if t["bus_rack"] is not None]
        sends = {t["id"]: np.zeros_like(mix) for t in buses} if buses else None
        offset = 0
        for start, frames, _ in transport.block(position, self.block, q.loop).spans:
            _mix_tracks(mix[offset:offset + frames], start, routes, chunk, offset, sends=sends)
            offset += frames
        for t in buses:
            bus_id, rack = t["id"], t["bus_rack"]
            try:
                rack.prepare_block()
                if q.inputs.get(bus_id) is not rack:
                    rack.reset(position)
                    q.inputs[bus_id] = rack
                if target is not None and target[0] == bus_id and t["on"]:
                    wet, value = rack.process_metered(sends[bus_id], target[1], position, q.loop)
                    if value is not None:
                        meter = (target, value)
                else:
                    wet = rack.process_prepared(sends[bus_id], position, q.loop)
            except Exception as ex:
                if q is self._queue:
                    self.e.error = f"Shared effects: {ex}"
                    self.effect_errors += 1
                wet, _ = self._read(t["data"], t["off"], position, q.loop)
                q.inputs.pop(bus_id, None)
            chunk[bus_id] = wet
            if t["on"]:
                mix[:, 0] += wet[:, 0] * t["gl"]
                mix[:, 1] += wet[:, 1] * t["gr"]
        q.fifo.append(_PreparedBlock(q.produced, routes, mix, chunk, meter))
        q.produced += self.block
        q.recovering = False

    def _run(self, stop):
        next_grow = time.monotonic()
        next_reduction = next_grow + 12.0
        while not stop.is_set():
            now = time.monotonic()
            q = self._queue
            lag = q.consumed - q.produced
            # A slow burst of inserts can consume most of the headroom
            # without underrunning yet. Give it room before the next burst.
            low = q.consumed > 0 and -lag <= self.lead // 3
            if q.missed_deadline or (low and now >= next_grow):
                q.missed_deadline = False
                self.lead_s = min(self.MAX_LEAD_S, self.lead_s * 1.4)
                next_reduction = now + 12.0
                next_grow = now + 1.0
            elif now >= next_reduction:
                self.lead_s = max(self.LEAD_S, self.lead_s / 1.2)
                next_reduction = now + 12.0
            # Catch up through a short scheduling slip with the same
            # reverb, delay and dynamics state. Jump only after a stall.
            if lag >= max(2 * self.block, int(.035 * self.e.sr)):
                # Reserve time for latency priming while the callback continues with the dry tracks.
                guard = max(3 * self.block, int(0.06 * self.e.sr))
                device_block = self.e.blocksize
                guard = ((guard + device_block - 1) // device_block) * device_block
                q.resume_at = q.consumed + guard
                q.produced = q.resume_at
                q.inputs.clear()
                q.recovering = True
            if q.produced - q.consumed < self.lead:
                self._produce(q)
            else:
                try:
                    self._wake.get(timeout=.1)
                except Empty:
                    pass

    def take(self, out, routes):
        """Copy the prepared mix, or return time-aligned wet tracks after a mixer edit."""
        q = self._queue
        frames = len(out)
        start, end = q.consumed, q.consumed + frames
        f = q.fifo
        while f and f[0].start + self.block <= start:
            f.popleft()
        if q.produced < end or not f or f[0].start > start:
            q.heard.clear()
            q.heard_start = end
            # Report every fallback. Only unexpected gaps should expand the
            # reserve, even if recovery spans many small device callbacks.
            if start >= q.resume_at or end > q.produced:
                q.missed_deadline = True
            self.misses += 1
            self.fallback_frames += frames
            self._fallback_run += frames
            self.longest_fallback = max(self.longest_fallback, self._fallback_run)
            self._consumed(q, end)
            return False, None
        self._fallback_run = 0
        first = f[0]
        offset = start - first.start
        if offset + frames <= self.block:
            if not q.heard or q.heard[-1] is not first:
                q.heard.append(first)
            self._consumed(q, end)
            if first.meter is not None:
                self._publish_meter(first)
            if first.routes is routes:
                out[:] = first.mix[offset:offset + frames]
                return True, None
            return False, {tid: data[offset:offset + frames] for tid, data in first.wet.items()}

        parts = []
        cursor = start
        while cursor < end:
            piece = f[0]
            if not q.heard or q.heard[-1] is not piece:
                q.heard.append(piece)
            if piece.meter is not None:
                self._publish_meter(piece)
            count = min(end, piece.start + self.block) - cursor
            parts.append((piece, slice(cursor - start, cursor - start + count),
                          slice(cursor - piece.start, cursor - piece.start + count)))
            cursor += count
            if cursor == piece.start + self.block:
                f.popleft()
        self._consumed(q, end)
        for piece, dest, source in parts:
            if piece.routes is routes:
                out[dest] = piece.mix[source]
                continue
            # A bypass can leave one piece wet and the next dry. Remix each
            # piece with its own wet tracks so missing entries read the source
            # instead of inserting silence into a callback-sized wet buffer.
            target = out[dest]
            target.fill(0)
            position = transport.advance(q.position, piece.start + source.start, q.loop)
            offset = 0
            for pos, n, _ in transport.block(position, len(target), q.loop).spans:
                _mix_tracks(target[offset:offset + n], pos, routes, piece.wet, source.start + offset)
                offset += n
        return True, None


# ----------------------------------------------------------------------------- the engine
class TakeAudition:
    """Loop aligned A/B buffers and switch at the current offset with a short ramp."""

    def __init__(self, buffers, sample_rate, side):
        if len(buffers) < 2 or not 0 <= side < len(buffers):
            raise ValueError("Choose a valid side to audition.")
        a = buffers[0]
        if any(b.shape != a.shape for b in buffers) or a.ndim != 2 or a.shape[1] != 2 or not len(a):
            raise ValueError("Audition needs aligned stereo excerpts of the same length.")
        self._selection = tuple(buffers), side
        self.position = 0
        self._target = buffers[side]
        self._weights = ((self._target, 1.0),)
        self._fade_frames = max(1, round(sample_rate * 0.006))
        self._fade_pos = self._fade_frames
        self._fade_from = self._weights
        self._ramp = np.arange(1, self._fade_frames + 1, dtype=np.float32)[:, None] / self._fade_frames

    @property
    def buffers(self):
        return self._selection[0]

    @property
    def side(self):
        return self._selection[1]

    @side.setter
    def side(self, side):
        buffers, _ = self._selection
        self._selection = buffers, side

    def replace_buffers(self, pair):
        """Publish edited versions and fade to the current choice at the same sample."""
        buffers, selected = self._selection
        if len(pair) != len(buffers) or any(audio.shape != buffers[0].shape for audio in pair):
            raise ValueError("The new excerpts must match the current loop.")
        self._selection = tuple(pair), selected

    def write(self, out):
        frames = len(out)
        if not frames:
            return
        buffers, side = self._selection
        target = buffers[side]
        length = len(target)
        start, end = self.position, self.position + frames
        indices = None if end <= length else np.arange(start, end) % length
        region = slice(start, end) if indices is None else indices
        out[:] = target[region]
        if target is not self._target:
            self._target = target
            self._fade_from = self._weights
            self._fade_pos = 0
        if self._fade_pos < self._fade_frames:
            count = min(frames, self._fade_frames - self._fade_pos)
            ramp = self._ramp[self._fade_pos:self._fade_pos + count]
            first = slice(start, start + count) if indices is None else indices[:count]
            out[:count] *= ramp
            remain = 1 - ramp
            for buf, weight in self._fade_from:
                out[:count] += buf[first] * (weight * remain)
            self._fade_pos += count
            current = float(ramp[-1, 0])
            if self._fade_pos == self._fade_frames:
                self._weights = ((target, 1.0),)
                self._fade_from = self._weights
            else:
                weight = sum(old_weight for buf, old_weight in self._fade_from if buf is target)
                others = ((buf, old_weight * (1 - current)) for buf, old_weight in self._fade_from
                          if buf is not target)
                self._weights = (*others, (target, weight * (1 - current) + current))
        self.position = end % length


class AudioEngine:
    def __init__(self):
        try:   # hand the interpreter between threads more often so the audio threads never wait long
            if sys.getswitchinterval() > 0.001:
                sys.setswitchinterval(0.001)
        except Exception:
            pass
        self.sr = 44100
        self.blocksize = 512
        self.in_device = None
        self.out_device = None
        self.input_channel = 0
        self.latency_comp_ms = 0.0
        self.stream = None
        self._streams = []
        self.take_audition = None
        self.playing = False
        self.recording = False
        self.pos = 0                       # current playhead (samples), may be negative in count-in
        self.loop = None                   # (start, end)
        self.loop_enabled = False
        self.metronome = False
        self.metronome_rec_only = True
        self.bpm = 90.0
        self.beat_offset = 0
        self.beats_per_bar = 4
        self.monitor = False               # the producer's mic in the headphones (toolbar Monitor button)
        self.monitor_gain = 1.0
        self.master_gain = 1.0
        self.tracks = ()                   # published mixer view, replaced together on changes
        self.master_buffer = None          # pre-rendered master (when previewing master FX)
        self.reference_monitor = None      # audition only, independent of the mix graph
        self._reference_active = None
        self._reference_samples = 0
        self.peak_out = np.zeros(2)
        self.peak_in = 0.0
        self.peak_people = {}
        self.rec_start = 0
        self.error = None
        self.talk = False                  # producer talkback into the singers' headphones
        self.live_fx = True
        self._lock = threading.Lock()
        self._source_revision = 0
        self._pending_seek = None
        self._block = None
        self._counting_in = False
        self.callback_errors = 0
        self.input_overflows = 0
        self.output_underflows = 0
        self._click_hi = make_click(self.sr, True)
        self._click_lo = make_click(self.sr, False)
        self._click_play = None
        self.preview_count_in_until = None
        self.stop_at = None
        self._punch_latencies = None
        self.rec_end = None
        self._ring = np.zeros((int(4 * self.sr), 2), np.float32)
        self._ring_pos = 0
        self.runner = TrackRunner(self)
        # people (producer + singers); see set_people
        self.people = []
        self.meter_all = False             # People window open: open every enabled person's mic for the meters
        self.record_people = None          # ids to record, None = the producer only (classic mode)
        self.person_takes = {}
        self._rec = {}
        self._capture_worker = None
        self.capture_gaps = {}
        self.monitor_errors = 0
        self._graph = None

    @property
    def available(self):
        return sd is not None

    # ------------------------------------------------------------ configuration
    def configure(self, sr=None, blocksize=None, in_device=None, out_device=None, input_channel=None,
                  latency_comp_ms=None):
        if sr:
            self.sr = int(sr)
            if self.people:
                self.set_people(self.people, self._people_ctx)
            self._ring = np.zeros((int(4 * self.sr), 2), np.float32)
            self._ring_pos = 0
            self._click_hi = make_click(self.sr, True)
            self._click_lo = make_click(self.sr, False)
        if blocksize:
            self.blocksize = int(blocksize)
        if in_device is not None:
            self.in_device = in_device if in_device >= 0 else None
        if out_device is not None:
            self.out_device = out_device if out_device >= 0 else None
        if input_channel is not None:
            self.input_channel = int(input_channel)
        if latency_comp_ms is not None:
            self.latency_comp_ms = float(latency_comp_ms)

    def set_people(self, people, ctx=None):
        """people: list of dicts {id, name, enabled, in_dev, in_ch, out_dev, monitor, monitor_db,
        headphone_db, latency_ms, armed, rack(list of effect dicts), print_fx}. The first is the producer.
        Device fields are saved labels (or None for the system default)."""
        from ..core.realtime import LiveRack
        self._people_ctx = dict(ctx or {})
        old = {p["id"]: p for p in self.people}
        out = []
        for p in people:
            q = dict(p)
            prev = old.get(q["id"])
            rack = prev.get("rack_obj") if prev else None
            chain = q.get("rack") or []
            if chain:
                if rack is None or rack.sr != self.sr or (self.recording and prev.get("print_fx")):
                    rack = LiveRack(self.sr, chain, ctx, mode="input")
                else:
                    rack.update(chain, ctx)
            else:
                rack = None
            q["rack_obj"] = rack
            out.append(q)
        self.people = out

    def update_person_rack(self, pid, chain, ctx=None):
        from ..core.realtime import LiveRack
        for p in self.people:
            if p["id"] == pid:
                p["rack"] = chain
                if not chain:
                    p["rack_obj"] = None
                elif p.get("rack_obj") is None or (self.recording and p.get("print_fx")):
                    p["rack_obj"] = LiveRack(self.sr, chain, ctx, mode="input")
                else:
                    p["rack_obj"].update(chain, ctx)

    def multi(self):
        """True when more than the producer is set up (or the producer uses a non-default setup)."""
        return sum(1 for p in self.people if p.get("enabled", True)) > 1

    def _ring_write(self, out):
        n = len(out)
        r = self._ring
        if n >= len(r):
            r[:] = out[-len(r):]
            self._ring_pos = 0
            return
        a = self._ring_pos
        b = a + n
        if b <= len(r):
            r[a:b] = out
        else:
            k = len(r) - a
            r[a:] = out[:k]
            r[: n - k] = out[k:]
        self._ring_pos = b % len(r)

    def recent_output(self, n):
        """Last n samples sent to the speakers (for the analyzer)."""
        r = self._ring
        n = min(n, len(r))
        a = (self._ring_pos - n) % len(r)
        if a + n <= len(r):
            return r[a:a + n].copy()
        return np.vstack([r[a:], r[: (a + n) % len(r)]])

    def track_levels(self, pos=None, window=2048):
        """Per-track stereo peaks around `pos` for the Mixer meters (runs on the UI thread, zero callback cost)."""
        tracks = self.tracks
        if not tracks:
            return {}
        p = int(self.pos if pos is None else pos)
        start = max(0, p - window)
        end = max(start + 1, p)
        blocks = self.runner.meter_blocks(p, window)
        out = {}
        for t in tracks:
            if not t.get("on"):
                out[t["id"]] = (0.0, 0.0)
                continue
            auto = t.get("auto")
            if blocks and (t.get("rack") is not None or t.get("bus_rack") is not None):
                peak = None
                for wet, span, at in blocks:
                    if t["id"] not in wet:
                        continue
                    audio = wet[t["id"]][span]
                    if auto is not None:
                        gain = dsp.db_to_lin(np.interp(np.arange(at, at + len(audio)), *auto))
                        audio = audio * gain[:, None]
                    values = np.max(np.abs(audio), axis=0)
                    peak = values if peak is None else np.maximum(peak, values)
                if peak is not None:
                    out[t["id"]] = (float(peak[0]) * t["gl"], float(peak[1]) * t["gr"])
                    continue
            cached = t.get("fallback")
            if cached is not None and t.get("rack") is not None and cached[0] is t["rack"].revision:
                t_off, data = cached[1], cached[2]
            else:
                t_off, data = t["off"], t["data"]
            a, b = max(start, t_off), min(end, t_off + len(data))
            if b <= a:
                out[t["id"]] = (0.0, 0.0)
                continue
            seg = data[a - t_off:b - t_off]
            gain = 1.0
            if auto is not None:
                gain = float(dsp.db_to_lin(float(np.interp((a + b) * 0.5, *auto))))
            pl = float(np.max(np.abs(seg[:, 0]))) * float(t["gl"]) * gain
            pr = float(np.max(np.abs(seg[:, 1]))) * float(t["gr"]) * gain
            out[t["id"]] = (pl, pr)
        return out

    def set_tracks(self, tracks):
        """tracks: list of dict(id, off, data(n,2), volume_db, pan, audible) plus, for real-time effects,
        rack (LiveRack: data is then the audio going into it), auto (volume automation points) and
        extra ((offset, array) added after the rack, e.g. delay throws)."""
        prepared = []
        for t in tracks:
            gl, gr = dsp.pan_gains(t["pan"])
            g = float(dsp.db_to_lin(t["volume_db"]))
            rack = t.get("rack")
            d = dict(id=t["id"], off=int(t["off"]), data=t["data"], gl=gl * g, gr=gr * g, fader=g,
                     on=bool(t["audible"]), rack=rack, auto=self._auto(t.get("auto")), extra=t.get("extra"),
                     fallback=t.get("fallback"), bus_rack=t.get("bus_rack"),
                     sends=self._send_gains(t.get("sends"), t.get("send_automation")))
            prepared.append(d)
        with self._lock:
            def sources(tracks):
                return {t["id"]: (id(t["bus_rack"]),) if t["bus_rack"] is not None else
                        (id(t["rack"]), id(t["data"]), t["off"])
                        for t in tracks if t["rack"] is not None or t["bus_rack"] is not None}

            if sources(self.tracks) != sources(prepared):
                self._source_revision += 1
            self.tracks = tuple(prepared)
        if self.playing and self.live_fx and self.runner.has_work() and not self.runner.running:
            self.runner.start(self.pos)
        elif self.runner.running and not self.runner.has_work():
            self.runner.stop()

    @staticmethod
    def _auto(points):
        if not points:
            return None
        pts = sorted(points)
        return np.array([p[0] for p in pts], float), np.array([p[1] for p in pts], float)

    @staticmethod
    def _send_gains(sends, automation=None):
        sends, automation = sends or {}, automation or {}
        result = []
        for name in dict.fromkeys((*sends, *automation)):
            db = sends.get(name, -60.0)
            curve = control_curve(automation.get(name))
            if curve is not None and min(curve[1]) == max(curve[1]):
                db, curve = curve[1][0], None
            if curve is not None:
                if max(curve[1]) > SEND_OFF_DB:
                    result.append((f"__send_{name}__", 0.0, curve))
            elif db > SEND_OFF_DB:
                result.append((f"__send_{name}__", float(dsp.db_to_lin(db)), None))
        return tuple(result)

    @staticmethod
    def _replace_route(tracks, index, updated):
        """Publish the change and drop only stale live bus fallback renders."""
        original = tracks[index]
        routes = tracks[:index] + (updated,) + tracks[index + 1:]
        if not original["sends"] and not updated["sends"]:
            return routes

        # A cached return already contains its contributors after the fader
        # and before pan. It can surface again on any later seek or underrun.
        def feeds(track):
            if not track["on"]:
                return {}
            return {bus: (id(track["data"]), track["off"], track["fader"], gain, curve)
                    for bus, gain, curve in track["sends"]}

        before, after = feeds(original), feeds(updated)
        if before == after:
            return routes
        return tuple(dict(t, data=t["data"][:0])
                     if t["bus_rack"] is not None and len(t["data"]) and before.get(t["id"]) != after.get(t["id"])
                     else t for t in routes)

    def update_track_params(self, tid, volume_db, pan, audible, sends=None, send_automation=None):
        gl, gr = dsp.pan_gains(pan)
        g = float(dsp.db_to_lin(volume_db))
        mix = gl * g, gr * g, bool(audible)
        with self._lock:
            tracks = self.tracks
            for i, t in enumerate(tracks):
                if t["id"] == tid:
                    send_gains = t["sends"] if sends is None else self._send_gains(sends, send_automation)
                    if mix != (t["gl"], t["gr"], t["on"]) or send_gains != t["sends"]:
                        updated = dict(t, gl=mix[0], gr=mix[1], on=mix[2], fader=g, sends=send_gains)
                        self.tracks = self._replace_route(tracks, i, updated)
                    break

    def set_reference_monitor(self, source):
        with self._lock:
            self.reference_monitor = source
            if not self.playing:
                self._reference_active = None
                self._reference_samples = 0

    def track_data(self, tid):
        """(offset, array) currently playing for a track, or None."""
        with self._lock:
            for t in self.tracks:
                if t["id"] == tid:
                    return t["off"], t["data"]
        return None

    def track_rack(self, tid):
        for t in self.tracks:
            if t["id"] == tid:
                return t.get("rack")
        return None

    def live_send_ids(self):
        return {t["id"] for t in self.tracks if t["bus_rack"] is not None}

    def replace_track_data(self, tid, off, data):
        with self._lock:
            tracks = self.tracks
            for i, t in enumerate(tracks):
                if t["id"] == tid:
                    updated = dict(t, off=int(off), data=data, fallback=None)
                    self.tracks = self._replace_route(tracks, i, updated)
                    if t["rack"] is not None:
                        self._source_revision += 1
                    break

    # ------------------------------------------------------------ stream graph
    def _make(self, cls, **kw):
        """Open or validate a stream; if the device runs at another sample rate (WASAPI shared mode),
        retry with automatic sample-rate conversion."""
        try:
            return cls(**kw)
        except Exception as first:
            try:
                ws = sd.WasapiSettings(auto_convert=True)
            except Exception:
                raise first
            try:
                return cls(extra_settings=ws, **kw)
            except Exception:
                try:
                    return cls(extra_settings=(ws, ws), **kw)
                except Exception:
                    raise first

    def _active_people(self, need_input):
        """-> list of person dicts with resolved devices. Classic single-person setups come from the
        Audio settings (in_device / out_device / input_channel)."""
        ppl = [p for p in self.people if p.get("enabled", True)]
        if not ppl:
            ppl = [dict(id="producer", name="Producer")]
        res = []
        for i, p in enumerate(ppl):
            q = dict(p)
            if i == 0:
                q["_in"] = resolve_device(p.get("in_dev"), True) if p.get("in_dev") else self.in_device
                q["_out"] = resolve_device(p.get("out_dev"), False) if p.get("out_dev") else self.out_device
                q["in_ch"] = (self.input_channel if not p.get("in_dev") and not p.get("in_ch")
                              else int(p.get("in_ch", 0)))
                q["_monitor"] = bool(self.monitor or p.get("monitor"))
            else:
                q["_in"] = resolve_device(p.get("in_dev"), True)
                q["_out"] = resolve_device(p.get("out_dev"), False) if p.get("out_dev") else ppl and res[0]["_out"]
                q["_monitor"] = bool(p.get("monitor"))
            q["_rec"] = self._wants_rec(q, i)
            q["_needs_in"] = need_input and (q["_monitor"] or q["_rec"] or self.meter_all or
                                             (i == 0 and self.talk_enabled()))
            q["_mon_g"] = float(dsp.db_to_lin(p.get("monitor_db", 0.0))) * (self.monitor_gain if i == 0 else 1.0)
            res.append(q)
        return res

    def talk_enabled(self):
        return len([p for p in self.people if p.get("enabled", True)]) > 1

    def _wants_rec(self, q, i):
        if not self.recording and not getattr(self, "_arming", False):
            return False
        if self.record_people is None:
            return i == 0
        return q["id"] in self.record_people

    def _dev_key(self, d):
        return -1 if d is None else int(d)

    def _open(self, need_input):
        from ..core.realtime import can_print_input
        if sd is None:
            raise RuntimeError("The 'sounddevice' package is not installed (pip install sounddevice).")
        self.close()
        self.error = None
        ppl = self._active_people(need_input)
        for p in ppl:
            if p.get("out_dev") and p["_out"] is None:
                raise ValueError(f"{p['name']}: reconnect or select the saved headphones.")
            if p["_needs_in"] and p.get("in_dev") and p["_in"] is None:
                raise ValueError(f"{p['name']}: reconnect or select the saved microphone.")
        main_out = ppl[0]["_out"]
        outs = []                                         # distinct output devices, main first
        for p in ppl:
            k = self._dev_key(p["_out"])
            if k not in outs:
                outs.append(k)
        ins = {}                                          # input device -> channels needed
        for p in ppl:
            if p["_needs_in"]:
                k = self._dev_key(p["_in"])
                ins[k] = max(ins.get(k, 1), int(p.get("in_ch", 0)) + 1)
        g = dict(people=ppl, outs=outs, main=self._dev_key(main_out), in_bufs={}, out_bufs={}, duplex=None,
                 in_lat={}, out_lat={}, in_ch={})
        for k, ch in list(ins.items()):
            dev = None if k < 0 else k
            try:
                info = sd.query_devices(dev, kind="input")
                if ch > info["max_input_channels"]:
                    raise ValueError(f"Channel {ch} is unavailable on {info['name']}.")
                self._make(sd.check_input_settings, device=dev, channels=ch, samplerate=self.sr, dtype="float32")
            except Exception as exc:
                raise ValueError(f"Microphone setup at {self.sr} Hz: {exc}") from exc
            g["in_ch"][k] = ch
        for k in outs:
            try:
                self._make(sd.check_output_settings, device=None if k < 0 else k, channels=2,
                           samplerate=self.sr, dtype="float32")
            except Exception as exc:
                raise ValueError(f"Headphone setup at {self.sr} Hz: {exc}") from exc
        for p in ppl:
            rack = p.get("rack_obj")
            if p["_rec"] and p.get("print_fx") and not can_print_input(p.get("rack", ())):
                raise ValueError(f"{p['name']}: turn off Print effects to capture a dry take with this rack.")
            if rack and (p["_monitor"] or (p["_rec"] and p.get("print_fx"))):
                warm = np.full((self.blocksize, 2), 0.004, np.float32)
                rack.reset()
                rack.process(warm)
                rack.reset()
            if p["_needs_in"]:
                p["_stereo"] = np.empty((self.blocksize, 2), np.float32)
        streams = []
        try:
            # 1) main output, duplex with the only input device when the driver allows it (lowest delay)
            if len(ins) == 1:
                k, ch = next(iter(ins.items()))
                try:
                    s = self._make(sd.Stream, samplerate=self.sr, blocksize=self.blocksize,
                                   device=(None if k < 0 else k, main_out), channels=(ch, 2), dtype="float32",
                                   latency="low", callback=self._duplex_cb)
                    g["duplex"] = k
                    li, lo = s.latency
                    g["in_lat"][k], g["out_lat"][g["main"]] = float(li), float(lo)
                    streams.append(s)
                except Exception:
                    pass
            if g["duplex"] is None:
                s = self._make(sd.OutputStream, samplerate=self.sr, blocksize=self.blocksize, device=main_out,
                               channels=2, dtype="float32", latency="low", callback=self._out_cb)
                g["out_lat"][g["main"]] = float(s.latency)
                streams.append(s)
            self.stream = streams[0]
            # 2) other inputs through clock bridges
            for k, ch in ins.items():
                if k == g["duplex"]:
                    continue
                buf = DriftBuffer(ch, self.sr)
                s = self._make(sd.InputStream, samplerate=self.sr, blocksize=self.blocksize,
                               device=None if k < 0 else k, channels=ch, dtype="float32", latency="low",
                                       callback=lambda indata, frames, ti, st, b=buf: b.write(indata))
                g["in_bufs"][k] = buf
                g["in_lat"][k] = float(s.latency)
                streams.append(s)
            # 3) other headphones through clock bridges
            for k in outs:
                if k == g["main"]:
                    continue
                buf = DriftBuffer(2, self.sr)
                s = self._make(sd.OutputStream, samplerate=self.sr, blocksize=self.blocksize,
                               device=None if k < 0 else k, channels=2, dtype="float32", latency="low",
                               callback=lambda outdata, frames, ti, st, b=buf: outdata.__setitem__(slice(None), b.read(frames)))
                g["out_bufs"][k] = buf
                g["out_lat"][k] = float(s.latency)
                streams.append(s)
        except Exception:
            for s in streams:
                try:
                    s.close()
                except Exception:
                    pass
            self.stream = None
            raise
        self._graph = g
        self._streams = streams
        for s in reversed(streams):            # bridges first, so the main clock finds them running
            s.start()

    def close(self):
        for s in self._streams:
            try:
                s.stop()
            except Exception:
                pass
            try:
                s.close()
            except Exception:
                pass
        self._streams = []
        self.stream = None
        self._graph = None
        self.take_audition = None

    def person_latency_samples(self, pid):
        """Delay between what a person hears and their voice reaching SIB (their headphones' output delay
        + their mic's input delay + clock bridges + their manual fix + the global fix)."""
        g = self._graph
        if g is None:
            return int(self.latency_comp_ms / 1000.0 * self.sr)
        p = next((q for q in g["people"] if q["id"] == pid), g["people"][0])
        ko, ki = self._dev_key(p["_out"]), self._dev_key(p["_in"])
        lat = g["out_lat"].get(ko, 0.0) + g["in_lat"].get(ki, 0.0)
        extra = 0
        if ko in g["out_bufs"]:
            extra += g["out_bufs"][ko].delay_samples()
        if ki in g["in_bufs"]:
            extra += g["in_bufs"][ki].delay_samples()
        return int((lat + (self.latency_comp_ms + float(p.get("latency_ms", 0.0))) / 1000.0) * self.sr) + extra

    def stream_latency_samples(self):
        g = self._graph
        if g is not None:
            return self.person_latency_samples(g["people"][0]["id"])
        return int(self.latency_comp_ms / 1000.0 * self.sr)

    # ------------------------------------------------------------ transport
    def preview_output(self, sr, callback):
        """Open the producer's output at the preview rate, without a microphone."""
        if sd is None:
            raise RuntimeError("Audio preview needs the sounddevice package.")
        if self.playing or self.recording or self.take_audition is not None:
            raise RuntimeError("Stop the session transport before previewing audio.")
        person = self._active_people(False)[0]
        device = person["_out"]
        if person.get("out_dev") and device is None:
            raise ValueError(f"{person['name']}: reconnect or select the saved headphones.")
        return self._make(sd.OutputStream, samplerate=sr, blocksize=self.blocksize,
                          device=device, channels=2, dtype="float32", latency="low", callback=callback)

    def start_take_audition(self, buffers, side):
        """Open only the configured main output. Audition has no capture or song transport."""
        if sd is None:
            raise RuntimeError("Audio audition needs the sounddevice package.")
        if self.playing or self.recording:
            raise RuntimeError("Stop the song transport before comparing takes.")
        audition = TakeAudition(buffers, self.sr, side)
        self.close()

        def output(outdata, frames, timing, status):
            audition.write(outdata)
            self.peak_out = np.max(np.abs(outdata), axis=0) if frames else np.zeros(2)

        stream = self.preview_output(self.sr, output)
        self.stream = stream
        self._streams = [stream]
        self.take_audition = audition
        try:
            stream.start()
        except Exception:
            self.close()
            raise

    def play(self, pos, click_until=None):
        self.pos = int(pos)
        self.rec_end = None
        self.recording = False
        self._reset_transport()
        if self.reference_monitor is not None:
            self._reference_active = self.reference_monitor
            self._reference_samples = self._reference_fade
        self.preview_count_in_until = click_until
        try:
            self._start_runner()
            self._open(need_input=self._any_monitor())
        except Exception:
            self.runner.stop()
            self.close()
            raise
        self.playing = True

    @property
    def active_loop(self):
        loop = self.loop
        if self.loop_enabled and self.rec_end is None and loop and loop[1] > loop[0]:
            return loop
        return None

    def set_loop(self, loop, enabled):
        with self._lock:
            self.loop = loop
            self.loop_enabled = bool(enabled and loop)

    def seek(self, pos):
        """Apply a seek at the next device boundary."""
        with self._lock:
            self._pending_seek = int(pos)

    @property
    def counting_in(self):
        return self.recording and self._counting_in

    @property
    def take_start(self):
        recording = next(iter(self._rec.values()), None)
        return recording.take_start if recording is not None else self.rec_start

    def _reset_transport(self):
        self._pending_seek = None
        self._block = None
        self._click_play = None
        self.preview_count_in_until = None
        self._reference_active = None
        self._reference_samples = 0
        self.callback_errors = self.input_overflows = self.output_underflows = 0
        self.monitor_errors = 0
        self.capture_gaps = {}
        self.runner.misses = self.runner.fallback_frames = self.runner.longest_fallback = 0
        self.runner._fallback_run = self.runner.effect_errors = 0

    def _any_monitor(self):
        return bool(self.monitor or any(p.get("monitor") for p in self.people if p.get("enabled", True)))

    def _start_runner(self):
        if self.live_fx and self.runner.has_work() and self.master_buffer is None:
            self.runner.start(self.pos)
        else:
            self.runner.stop()

    def record(self, pos, count_in_bars=0, punch_out=None, preroll=None):
        """Record from pos. punch_out = stop capturing there (auto punch). preroll = samples of
        playback before pos (used instead of a count-in for punch-ins)."""
        self.rec_start = int(pos)
        self.rec_end = int(punch_out) if punch_out is not None else None
        self.stop_at = None
        loop = self.active_loop
        if loop is not None and self.rec_start >= loop[1]:
            self.rec_start = loop[0]
        pre = int(preroll) if preroll is not None else 0
        if preroll is None and count_in_bars:
            # Round both endpoints on the click grid. A separately rounded
            # duration can start one frame late. Keep any off-grid offset.
            spb = self.sr * 60.0 / max(self.bpm, 1)
            beat = round((self.rec_start - self.beat_offset) / spb)
            first = beat - count_in_bars * self.beats_per_bar
            pre = round(beat * spb + self.beat_offset) - round(first * spb + self.beat_offset)
        self.pos = self.rec_start - pre
        self._reset_transport()
        self._counting_in = pre > 0
        self._arming = True
        try:
            self._start_runner()
            self._open(need_input=True)
        except Exception:
            self.runner.stop()
            self.close()
            raise
        finally:
            self._arming = False
        self._begin_capture()
        self._punch_latencies = self._capture_latencies() if self.rec_end is not None else None
        if self._punch_latencies is not None:
            tail = max(self._punch_latencies.values(), default=0)
            tail = max(round(0.5 * self.sr), tail)
            self.stop_at = self.rec_end + tail
        self.recording = True
        self.playing = True

    def _begin_capture(self):
        self._rec = {p["id"]: CaptureLane(self.sr, self.rec_start) for p in self._graph["people"] if p["_rec"]}
        self._capture_worker = CaptureWorker(self._rec)

    def _capture_latencies(self):
        if self._graph is None:
            return {}
        latencies = {}
        for person in self._graph["people"]:
            pid = person["id"]
            if pid in self._rec:
                rack = person.get("rack_obj")
                printed_latency = rack.latency if rack and person.get("print_fx") else 0
                latencies[pid] = self.person_latency_samples(pid) + printed_latency
        return latencies

    def stop(self):
        self.playing = False
        was_rec = self.recording
        self.recording = False
        self.runner.stop()
        lats = self._punch_latencies if self._punch_latencies is not None else (
            self._capture_latencies() if was_rec else {})
        self._punch_latencies = None
        self.rec_end = None
        self.close()
        self.person_takes = {}
        if self._capture_worker is not None:
            self.person_takes = self._capture_worker.finish(lats)
            self.capture_gaps = {pid: lane.gaps for pid, lane in self._rec.items() if lane.gaps}
            self._capture_worker = None
        self._rec = {}
        if not self.person_takes:
            return []
        first = next(iter(self.person_takes))
        return self.person_takes[first]

    # ------------------------------------------------------------ callbacks
    @property
    def _reference_fade(self):
        return max(1, round(self.sr * 0.012))

    def _blend_reference(self, out, position, requested):
        """Fade between output sources while leaving the mix and its DSP clocks running."""
        index, fade = 0, self._reference_fade
        while index < len(out):
            count_at_ref = self._reference_samples
            if not count_at_ref:
                self._reference_active = requested
            source = self._reference_active
            if source is None:
                return
            available = len(out) - index
            if source is requested and count_at_ref == fade:
                count, weight = available, 1.0
            else:
                rising = source is requested
                count = min(available, fade - count_at_ref if rising else count_at_ref)
                direction = 1 if rising else -1
                self._reference_samples += count * direction
                weight = (count_at_ref + np.arange(1, count + 1, dtype=np.float32) * direction)[:, None] / fade
            dest = out[index:index + count]
            dest *= 1.0 - weight
            pos = position + index
            media = source.audio
            first, end = max(pos, media.offset), min(pos + count, media.end)
            if end > first:
                lo, hi = first - pos, end - pos
                samples = media.samples[first - media.offset:end - media.offset]
                if isinstance(weight, float):
                    np.multiply(samples, source.gain, out=dest[lo:hi])
                else:
                    dest[lo:hi] += samples * (weight[lo:hi] * source.gain)
            index += count
        if not self._reference_samples:
            self._reference_active = None

    def _mix_block(self, frames, plan):
        out = np.zeros((frames, 2), np.float32)
        ready, live = False, None
        if plan.spans and self.runner.running and self.master_buffer is None:
            n_active = sum(span.frames for span in plan.spans)
            ready, live = self.runner.take(out[:n_active], self.tracks)
        offset = 0
        reference = self.reference_monitor if not self.recording else None
        compare = not self.recording and (reference is not None or self._reference_active is not None)
        click = self.metronome and (self.recording or not self.metronome_rec_only)
        cue_end = self.preview_count_in_until
        for p0, n, wraps in plan.spans:
            target = out[offset:offset + n]
            if not ready:
                if self.master_buffer is None:
                    _mix_tracks(target, p0, self.tracks, live, offset,
                                use_render=self.runner.running and live is None)
                else:
                    a, b = max(p0, 0), min(p0 + n, len(self.master_buffer))
                    if b > a:
                        target[a - p0:b - p0] = self.master_buffer[a:b]
            target *= self.master_gain
            count = n if click else (min(n, self.rec_start - p0) if self.counting_in else 0)
            if cue_end is not None:
                count = max(count, min(n, cue_end - p0))
                if p0 + n >= cue_end:
                    cue_end = self.preview_count_in_until = None
            if count > 0:
                self._add_clicks(target[:count], p0, count)
            if compare:
                self._blend_reference(target, p0, reference)
            if wraps:
                self._click_play = None
            if self.recording and p0 + n >= self.rec_start:
                self._counting_in = False
            offset += n
        return out

    def _add_clicks(self, out, p0, frames):
        spb = self.sr * 60.0 / max(self.bpm, 1)
        if self._click_play is not None:
            arr, i = self._click_play
            n = min(frames, len(arr) - i)
            out[:n] += arr[i:i + n, None]
            self._click_play = (arr, i + n) if i + n < len(arr) else None
        # The preceding fractional beat can round onto this block's first frame.
        k0 = int(np.floor((p0 - self.beat_offset) / spb))
        while True:
            bp = int(round(k0 * spb + self.beat_offset))
            if bp >= p0 + frames:
                break
            if bp >= p0:
                arr = self._click_hi if k0 % self.beats_per_bar == 0 else self._click_lo
                i = bp - p0
                n = min(frames - i, len(arr))
                out[i:i + n] += arr[:n, None]
                if n < len(arr):
                    self._click_play = (arr, n)
            k0 += 1

    def _capture(self, pid, mono, frames, plan, loop):
        r = self._rec.get(pid)
        if r is None:
            return
        offset = r.received
        r.push(mono, frames)
        if loop is not None and self.pos >= loop[1]:
            r.end_take(loop[0])
        for p0, count, wraps in plan.spans:
            cut = max(0, r.take_start - p0)
            stop = count if self.rec_end is None else min(count, self.rec_end - p0)
            if stop > cut:
                r.select(offset + cut, stop - cut)
            if wraps:
                r.end_take(loop[0])
            offset += count

    def _process(self, frames, duplex_in):
        """One block of the whole graph -> the main device's output."""
        g = self._graph
        song = None
        self._block = None
        loop = None
        if self.playing:
            with self._lock:
                seek = self._pending_seek is not None
                if seek:
                    self.pos = self._pending_seek
                    self._pending_seek = None
                    self._click_play = None
                loop = self.active_loop
                self.runner.sync(self.pos, loop, seek)
                stop = self.stop_at
                if not self.recording and not loop:
                    if self.reference_monitor is not None:
                        stop = self.reference_monitor.audio.end
                    elif stop is not None and self._reference_samples:
                        stop = max(stop, self.pos + self._reference_samples)
                self._block = transport.block(self.pos, frames, loop, None if loop else stop)
                song = self._mix_block(frames, self._block)
        if g is None:
            out = song if song is not None else np.zeros((frames, 2), np.float32)
            return out
        # inputs, per device
        blocks = {}
        if g["duplex"] is not None and duplex_in is not None:
            blocks[g["duplex"]] = duplex_in
        for k, buf in g["in_bufs"].items():
            blocks[k] = buf.read(frames)
        mon = np.zeros((frames, 2), np.float32)
        talk = None
        any_mon = False
        for i, p in enumerate(g["people"]):
            if not p["_needs_in"]:
                continue
            blk = blocks.get(self._dev_key(p["_in"]))
            if blk is None:
                if self.recording and self._block is not None and p["_rec"]:
                    self._capture(p["id"], None, frames, self._block, loop)
                continue
            ch = min(int(p.get("in_ch", 0)), blk.shape[1] - 1)
            mono = blk[:, ch]
            pk = float(np.max(np.abs(mono))) if frames else 0.0
            self.peak_people[p["id"]] = pk
            if i == 0:
                self.peak_in = pk
            rack = p.get("rack_obj")
            wet = None
            print_failed = False
            if p["_monitor"] or (p.get("print_fx") and p["_rec"]):
                scratch = p.get("_stereo")
                if scratch is None or len(scratch) < frames:
                    scratch = p["_stereo"] = np.empty((frames, 2), np.float32)
                st = scratch[:frames]
                st[:] = mono[:, None]
                try:
                    wet = rack.process(st) if rack else st
                except Exception as exc:
                    self.monitor_errors += 1
                    self.error = f"Monitoring {p.get('name', p['id'])}: {exc}"
                    wet = st
                    print_failed = bool(p.get("print_fx"))
            if self.recording and self._block is not None and p["_rec"]:
                source = (None if print_failed else wet.mean(axis=1)) if p.get("print_fx") else mono
                self._capture(p["id"], source,
                              frames, self._block, loop)
            if p["_monitor"] and wet is not None:
                mon += wet * p["_mon_g"]
                any_mon = True
            if i == 0 and self.talk and not p["_monitor"]:
                talk = np.repeat(mono[:, None], 2, axis=1)
        base = song if song is not None else np.zeros((frames, 2), np.float32)
        main_out = None
        for k in g["outs"]:
            bus = base + mon if any_mon else base.copy()
            hp = next((q for q in g["people"] if self._dev_key(q["_out"]) == k), None)
            if talk is not None and k != g["main"]:
                bus = bus + talk
            if hp is not None and hp.get("headphone_db"):
                bus = bus * float(dsp.db_to_lin(hp["headphone_db"]))
            np.clip(bus, -1, 1, out=bus)
            if k == g["main"]:
                main_out = bus
            else:
                g["out_bufs"][k].write(bus)
        return main_out if main_out is not None else np.zeros((frames, 2), np.float32)

    def _finish(self, out, outdata, frames):
        outdata[:] = out
        self.peak_out = np.max(np.abs(out), axis=0) if frames else np.zeros(2)
        if self.playing and self._block is not None:
            self._ring_write(out)
            self.pos = self._block.next_position
            if self._block.ended:
                self.playing = False

    def _stream_flags(self, status):
        if status:
            self.input_overflows += int(status.input_overflow)
            self.output_underflows += int(status.output_underflow)

    def _callback_failure(self, ex, outdata):
        self.error = f"Audio stream stopped: {ex}"
        self.callback_errors += 1
        self.playing = False
        outdata.fill(0)

    def _out_cb(self, outdata, frames, time_info, status):
        try:
            self._stream_flags(status)
            self._finish(self._process(frames, None), outdata, frames)
        except Exception as ex:
            self._callback_failure(ex, outdata)

    def _duplex_cb(self, indata, outdata, frames, time_info, status):
        try:
            self._stream_flags(status)
            self._finish(self._process(frames, indata), outdata, frames)
        except Exception as ex:
            self._callback_failure(ex, outdata)

    # ------------------------------------------------------------ meters / monitoring while stopped
    def start_input_meter(self):
        """While stopped: keep the mics open for the level meters, and, for anyone with Monitor on,
        their (processed) voice in their headphones."""
        if sd is None or self.playing or self.take_audition is not None:
            return
        try:
            self._open(need_input=True)
        except Exception as e:
            self.error = str(e)
            # meters only, on the producer's mic
            try:
                self.close()
                in_info = sd.query_devices(self.in_device if self.in_device is not None else sd.default.device[0])
                in_ch = max(1, min(int(in_info["max_input_channels"]), self.input_channel + 1))

                def cb(indata, frames, ti, st):
                    ch = min(self.input_channel, indata.shape[1] - 1)
                    self.peak_in = float(np.max(np.abs(indata[:, ch]))) if frames else 0.0
                s = self._make(sd.InputStream, samplerate=self.sr, blocksize=self.blocksize, device=self.in_device,
                               channels=in_ch, dtype="float32", callback=cb)
                s.start()
                self._streams = [s]
            except Exception as e2:
                self.error = str(e2)

    def _active_people_meter(self):
        return self._active_people(True)

    def stop_input_meter(self):
        if not self.playing and self.take_audition is None:
            self.close()

    # ------------------------------------------------------------ latency test (clap along)
    def measure_offset(self, recorded, click_positions, sr=None):
        """Given a recording of someone clapping along to clicks at click_positions (samples, relative to the
        recording start), -> median offset in ms of the claps after the clicks (None if unclear)."""
        sr = sr or self.sr
        x = np.abs(np.asarray(recorded, np.float32).reshape(-1))
        if not len(x):
            return None
        env = np.convolve(x, np.ones(64) / 64, mode="same")
        thr = max(np.percentile(env, 99) * 0.3, 1e-4)
        offs = []
        win = int(0.35 * sr)
        for c in click_positions:
            seg = env[max(0, c - win // 3): c + win]
            if not len(seg):
                continue
            above = np.flatnonzero(seg > thr)
            if len(above):
                offs.append((above[0] + max(0, c - win // 3) - c) / sr * 1000.0)
        if len(offs) < 3:
            return None
        return float(np.median(offs))
