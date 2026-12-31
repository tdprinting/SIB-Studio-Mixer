"""Reproducible synthetic playback load: python -m sib_studio.core.rt_benchmark."""
from __future__ import annotations

import argparse
from importlib.metadata import PackageNotFoundError, version
import json
import os
import platform
import time

import numpy as np

from .effects import new_instance, process_chain
from .realtime import LiveRack, live_budget
from ..gui.audio_engine import AudioEngine, TrackRunner


CHAIN = ("eq", "compressor", "deesser", "saturation", "delay", "reverb", "limiter")
CONTEXT = dict(bpm=92.0, key_root=9, key_scale="Minor", a4=440.0)


class TimedRunner(TrackRunner):
    def __init__(self, engine):
        super().__init__(engine)
        self.times = []

    def _produce(self, queue):
        start = time.perf_counter_ns()
        super()._produce(queue)
        self.times.append((time.perf_counter_ns() - start) / 1e6)


def _summary(times):
    if not times:
        return {}
    p50, p95, p99 = np.percentile(times, [50, 95, 99])
    return dict(count=len(times), p50_ms=round(float(p50), 3), p95_ms=round(float(p95), 3),
                p99_ms=round(float(p99), 3), max_ms=round(max(times), 3))


def _versions():
    out = {}
    for package in ("numpy", "scipy", "numba", "sounddevice"):
        try:
            out[package] = version(package)
        except PackageNotFoundError:
            out[package] = None
    return out


def benchmark(tracks, frames, sr, seconds, dsp_frames=None, tracking=False, prepared_tracks=0, balance=False):
    e = AudioEngine()
    e.configure(sr=sr, blocksize=frames)
    e.runner = TimedRunner(e)
    if dsp_frames is not None:
        e.runner.MIN_CHUNK = dsp_frames
        e.runner.fixed_dsp_frames = dsp_frames
    held = set(range(prepared_tracks))
    monitor_fx = [new_instance(fx) for fx in ("eq", "compressor", "deesser", "reverb")] if tracking else []
    sends = {name: [new_instance(name, mix=100.0, wet_only=True)] for name in ("reverb", "delay")} if tracking else {}
    if balance:
        demo = [new_instance(fx) for fx in CHAIN]
        held = live_budget(((i, demo) for i in range(tracks)), focus=tracks-1, sr=sr,
                           shared=[monitor_fx, *sends.values()])
    prepare_s = 0.
    sample_count = int((seconds + 1.0) * sr)
    t = np.arange(sample_count, dtype=np.float64) / sr
    rng = np.random.default_rng(53319)
    entries = []
    for index in range(tracks):
        f0 = 110.0 + 11.5 * index
        phase = 2 * np.pi * f0 * (t + 0.00019 * np.sin(2 * np.pi * 3 * t))
        env = (0.3 + 0.7 * np.abs(np.sin(2 * np.pi * 2.4 * t + index))) * (np.sin(2 * np.pi * 0.7 * t) > -0.65)
        voice = env * (sum(np.sin(n * phase) / n for n in range(1, 10)) * 0.19
                       + 0.02 * rng.standard_normal(sample_count))
        stereo = np.stack((voice, np.roll(voice, 41) * 0.92), axis=1).astype(np.float32)
        chain = [new_instance(fx) for fx in CHAIN]
        if index in held:
            start = time.perf_counter()
            stereo = process_chain(stereo, sr, chain, CONTEXT)
            prepare_s += time.perf_counter()-start
            rack = None
        else:
            rack = LiveRack(sr, chain, CONTEXT)
        entries.append(dict(id=f"vocal-{index}", off=0, data=stereo, volume_db=-12.0, pan=0,
                            audible=True, rack=rack))
        if tracking:
            entries[-1]["sends"] = {"reverb": -12.0, "delay": -18.0}
            entries[-1]["auto"] = [[0, 0.0], [sample_count // 2, -6.0], [sample_count - 1, -1.0]]

    if tracking:
        beat = (np.sin(2 * np.pi * 56.0 * t) * np.exp(-12.0 * np.mod(t, 60.0 / CONTEXT["bpm"]))).astype(np.float32)
        entries.append(dict(id="beat", off=0, data=np.repeat(beat[:, None], 2, axis=1), volume_db=-18.0,
                            pan=0, audible=True))
        for name, chain in sends.items():
            bus = LiveRack(sr, chain, CONTEXT)
            entries.append(dict(id=f"__send_{name}__", off=0, data=np.empty((0, 2), np.float32),
                                volume_db=-5.0, pan=0, audible=True, bus_rack=bus))
        monitor = LiveRack(sr, monitor_fx, CONTEXT, mode="input")
        mic = (0.15 * np.sin(2 * np.pi * 201.0 * t)).astype(np.float32)[:, None]
        monitor.process(np.repeat(mic[:frames], 2, axis=1))
        monitor.reset()
        person = dict(id="producer", _in=None, _out=None, in_ch=0, _needs_in=True, _monitor=True,
                      _mon_g=1.0, _rec=True, print_fx=False, rack_obj=monitor)
        e._graph = dict(people=[person], duplex=-1, outs=[-1], main=-1, in_bufs={}, out_bufs={},
                        in_lat={}, out_lat={})
        e._begin_capture()
        e.recording = True

    e.set_tracks(entries)
    e._start_runner()
    e.playing = True
    callback, late = [], []
    out = np.empty((frames, 2), np.float32)
    period = frames / sr
    num_blocks = int(seconds / period)
    first_callback = time.perf_counter()
    start_cpu = time.process_time()
    try:
        for i in range(num_blocks):
            deadline = first_callback + i * period
            remaining = deadline - time.perf_counter()
            if remaining > 0:
                time.sleep(remaining)
            before = time.perf_counter()
            if tracking:
                e._duplex_cb(mic[i * frames:(i + 1) * frames], out, frames, None, None)
            else:
                e._out_cb(out, frames, None, None)
            callback.append((time.perf_counter() - before) * 1000)
            late.append(max(0, before - deadline) * 1000)
    finally:
        cpu = time.process_time() - start_cpu
        e.stop()

    r = e.runner
    fallback = r.fallback_frames
    return dict(
        backend="paced synthetic callback", seconds=seconds, sample_rate=sr, device_frames=frames,
        dsp_frames=r.block, track_count=tracks, prepared_tracks=len(held), chain=CHAIN, input_monitoring=tracking,
        balance=balance, prepare_seconds=round(prepare_s,3), playback_cpu_seconds=round(cpu,3),
        platform=platform.platform(), processor=platform.processor(), logical_cpus=os.cpu_count(),
        python=platform.python_version(), libraries=_versions(),
        prefill_ms=round(r.prefill_ms, 3), first_dsp_ms=round(r.times[0], 3) if r.times else None,
        final_lookahead_ms=round(1000 * r.lead / sr, 3),
        steady_dsp=_summary(r.times[10:]), callback=_summary(callback), wake_lateness=_summary(late),
        fallback_frames=fallback, fallback_percent=round(100 * fallback / (num_blocks * frames), 3),
        longest_fallback_frames=r.longest_fallback, callback_errors=e.callback_errors, effect_errors=r.effect_errors,
        monitor_errors=e.monitor_errors,
        captured_frames=sum(len(samples) for _, samples in e.person_takes.get("producer", ())),
        capture_gap_frames=sum(b - a for intervals in e.capture_gaps.values() for a, b in intervals),
    )


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tracks", type=int, default=8)
    args.add_argument("--frames", type=int, default=256, choices=(64, 128, 256, 512, 1024, 2048))
    args.add_argument("--sample-rate", type=int, default=48000, choices=(44100, 48000, 88200, 96000))
    args.add_argument("--dsp-frames", type=int, choices=(256, 512, 1024, 2048))
    args.add_argument("--seconds", type=float, default=5)
    args.add_argument("--tracking", action="store_true", help="simulate a beat, shared sends, and one monitored mic")
    args.add_argument("--prepared-tracks", type=int, default=0, help="render this many vocal racks before playback")
    args.add_argument("--balance",action="store_true",help="use the mixer live insert budget")
    opts = args.parse_args()
    if opts.balance and opts.prepared_tracks:
        args.error("Choose automatic balancing or a fixed prepared track count.")
    if opts.tracks < 1 or not 1 <= opts.seconds <= 120:
        args.error("Use at least one track and a duration from 1 to 120 seconds.")
    if not 0 <= opts.prepared_tracks <= opts.tracks:
        args.error("Prepared tracks must be between zero and the total track count.")
    print(json.dumps(benchmark(opts.tracks, opts.frames, opts.sample_rate, opts.seconds, opts.dsp_frames,
                               tracking=opts.tracking, prepared_tracks=opts.prepared_tracks,
                               balance=opts.balance), indent=2))


if __name__ == "__main__":
    main()
