"""Render word-level vocal throws against absolute song time."""
from __future__ import annotations

import math

import numpy as np

from . import dsp

NAMES = {"delay": "Delay throw", "reverb": "Reverb throw", "reverse": "Reverse swell"}
DIVISIONS = {"1/1": "Whole", "1/2": "Half", "1/4": "Quarter", "1/4D": "Dotted quarter", "1/4T": "Quarter triplet",
             "1/8": "Eighth", "1/8D": "Dotted eighth", "1/8T": "Eighth triplet", "1/16": "Sixteenth",
             "1/2D": "Dotted half", "1/16D": "Dotted sixteenth", "1/32": "Thirty-second"}


def _number(event, key, default, lo, hi):
    try:
        value = float(event.get(key, default))
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, value)) if math.isfinite(value) else default


def settings(event):
    """Read saved throw settings with the original defaults for older projects."""
    kind = event.get("kind", "delay")
    division = event.get("division", "1/4")
    return dict(kind=kind, amount_db=_number(event, "amount_db", 0.0, -48, 12),
                division=division if division in DIVISIONS else "1/4",
                feedback=_number(event, "feedback", 0.45, 0, 0.95),
                repeats=int(_number(event, "repeats", 10, 1, 10)), ping_pong=bool(event.get("ping_pong", True)),
                decay_s=_number(event, "decay_s", 2.2 if kind == "reverse" else 2.8, 0.15, 6.0))


def new_throw(start, end, kind="delay"):
    return dict(start=int(start), end=int(end), kind=kind, amount_db=-9.0)


def _tail(config, sr, bpm):
    if config["kind"] == "delay":
        interval = max(1, int(dsp.note_to_seconds(max(20.0, bpm or 90), config["division"]) * sr))
        feedback = config["feedback"]
        count = sum(feedback ** index >= 1e-3 for index in range(config["repeats"]))
        return interval * count + sr // 5
    return math.ceil(sr * (min(config["decay_s"] * 1.5 + 0.1, 8.0) + 0.03))


def forward_end(events, earliest, dry_end, sr, bpm):
    end = dry_end
    for event in events:
        config = settings(event)
        if config["kind"] in ("delay", "reverb") and event["end"] > earliest and event["start"] < dry_end:
            end = max(end, min(dry_end, event["end"]) + _tail(config, sr, bpm))
    return end


def render(events, off, dry, sr, bpm, cancel=None):
    if not len(dry):
        return off, dry
    start, end = off, off + len(dry)
    jobs = []
    for event in events:
        a, b = max(off, int(event["start"])), min(off + len(dry), int(event["end"]))
        config = settings(event)
        if b - a < 2 or config["kind"] not in NAMES:
            continue
        tail = _tail(config, sr, bpm)
        if config["kind"] == "reverse":
            start = min(start, max(0, a - tail))
        else:
            end = max(end, b + tail)
        jobs.append((a, b, tail, config))
    if not jobs:
        return off, dry
    out = np.zeros((end - start, 2), np.float32)
    out[off - start:off - start + len(dry)] = dry
    for a, b, tail, config in jobs:
        if cancel and cancel():
            raise InterruptedError()
        source = dry[a - off:b - off]
        fade_in, fade_out = min(round(0.005 * sr), len(source) // 4), min(round(0.02 * sr), len(source) // 4)
        source = dsp.apply_fade(source, fade_in, fade_out)
        gain = float(dsp.db_to_lin(config["amount_db"]))
        if config["kind"] == "delay":
            seg = np.pad(source, ((0, tail), (0, 0)))
            wet = dsp.delay(seg, sr, None, max(20.0, bpm or 90), config["division"], config["feedback"],
                            1.0, config["ping_pong"], 300, 7000, config["repeats"], wet_only=True)
            out[a - start:a - start + len(wet)] += wet * gain
        elif config["kind"] == "reverb":
            seg = np.pad(source, ((0, tail), (0, 0)))
            wet = dsp.reverb(seg, sr, config["decay_s"], 20, 0.4, 0.9, 1.3, 1.0, 300, 9000, wet_only=True)
            out[a - start:a - start + len(wet)] += wet * (2 * gain)
        else:
            seg = np.pad(source[::-1], ((0, tail), (0, 0)))
            wet = dsp.reverb(seg, sr, config["decay_s"], 0, 0.4, 0.9, 1.2, 1.0, 300, 9000, wet_only=True)[::-1]
            length = min(tail, a - start)
            if length:
                out[a - start - length:a - start] += wet[tail - length:tail] * (2 * gain)
    active = np.flatnonzero(np.max(np.abs(out), axis=1) > 1e-5)
    last = max(off - start + len(dry), int(active[-1]) + 1 if len(active) else 0)
    return start, out if last == len(out) else out[:last].copy()


def auto_detect_throws(project, track, kind="delay", min_gap_ms=420.0, tail_word_ms=320.0, amount_db=-10.0,
                       *, before_apply=None):
    """Find phrase endings followed by a breathing gap and return non-destructive throws for those tail words."""
    from .vocal_edit import detect_phrases

    if track is None or track.kind != "vocal" or not track.clips:
        return []
    off, dry = project.render_track_dry(track)
    if not len(dry):
        return []
    sr = project.sr
    phrases = detect_phrases(dry, sr, threshold_db=-40.0, min_silence_ms=min(min_gap_ms * 0.65, 250.0),
                             min_phrase_ms=140.0, pad_ms=25.0)
    if not phrases:
        return []

    min_gap = int(min_gap_ms / 1000.0 * sr)
    tail_n = int(tail_word_ms / 1000.0 * sr)
    existing = [(int(e["start"]), int(e["end"]), e.get("kind", "delay")) for e in track.throws]
    added = []

    for idx, (p0, p1) in enumerate(phrases):
        has_gap = (idx + 1 == len(phrases)) or ((phrases[idx + 1][0] - p1) >= min_gap)
        if not has_gap:
            continue
        w_end = off + p1
        w_start = off + max(p0, p1 - tail_n)
        if w_end - w_start < int(0.08 * sr):
            continue
        # Avoid duplicating an overlapping throw of the same kind
        if any(k == kind and a < w_end and b > w_start for a, b, k in existing):
            continue
        ev = new_throw(w_start, w_end, kind)
        ev["amount_db"] = float(amount_db)
        existing.append((w_start, w_end, kind))
        added.append(ev)

    if added:
        if before_apply is not None:
            before_apply()
        track.throws.extend(added)
        project.invalidate(track)
        project.dirty = True
    return added
