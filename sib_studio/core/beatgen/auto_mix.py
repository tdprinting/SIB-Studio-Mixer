"""Timing-aware gain automation for new SIB performances.

Run after each player has been recorded and treated, before user faders
and the master chain. Keep neutral buses for later edits and comparison.
The streaming path retains only small level measurements between players.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np


DESCRIPTION = ("Listen for overlapping instruments, steady the lead and ease the backing "
               "under the kick and melody. Your faders stay in control.")


def supported(plan):
    return (plan.get("design") or {}).get("mix_pass") == 1


def enabled(plan):
    from . import finisher
    return supported(plan) and finisher.active(plan) and finisher.config(plan)["unmask"]


def _db(power):
    return 10. * np.log10(np.maximum(1.e-12, power))


@dataclass
class Meter:
    step: int
    spectrum: np.ndarray

    def bands(self, bottom, top):
        return _db(self.spectrum[:, bottom:top].sum(axis=1))

    def active(self):
        return self.bands(0, 10)


def measure(audio, sr):
    """Short-time power in the centre of the stereo field, in bounded blocks.

    The raised-cosine windows overlap by half. Short FFTs retain the kick's
    transient and distinguish it from a hat landing between bass notes.
    """
    width = 1 << max(7, round(np.log2(sr*.09)))
    hop = width//2
    bins = np.searchsorted(np.fft.rfftfreq(width, 1./sr),
                           (26, 68, 110, 180, 310, 510, 810, 1280, 2030, 3250, 5200))
    count = (len(audio)+hop-1)//hop
    spectrum = np.zeros((count, len(bins)-1), np.float32)
    window = np.hanning(width).astype(np.float32)
    window *= np.sqrt(2./(width*np.dot(window, window)))
    for first in range(0, count, 64):
        rows = min(64, count-first)
        a, b = first*hop, (first+rows+1)*hop
        mono = (audio[a:b, 0] + audio[a:b, 1])*.5
        if len(mono) < b-a:
            mono = np.pad(mono, (0, b-a-len(mono)))
        frames = np.lib.stride_tricks.sliding_window_view(mono, width)[::hop]
        power = np.abs(np.fft.rfft(frames*window, axis=1))**2
        for i, (lo, hi) in enumerate(zip(bins, bins[1:])):
            spectrum[first:first+rows, i] = np.sum(power[:, lo:hi], axis=1)
    return Meter(hop, spectrum)


def _typical(levels):
    above = levels[levels > -62.]
    if not len(above):
        return -120.
    return float(np.percentile(above, 82))


def _match(left, right, lo, hi):
    """Fraction of shared energy after normalizing each player's level."""
    a, b = left.spectrum[:, lo:hi], right.spectrum[:, lo:hi]
    def norm(x):
        return x / np.maximum(1.e-12, x.sum(axis=1, keepdims=True))
    return np.minimum(norm(a), norm(b)).sum(axis=1)


def _gate(levels, depth=21):
    top = _typical(levels)
    if top < -58.:
        return np.zeros_like(levels)
    return np.clip((levels - max(-64., top-depth)) / 8., 0., 1.)


def _smooth(values, radius):
    if not len(values):
        return values
    weight = np.hanning(radius*2+3)[1:-1]
    return np.convolve(np.pad(values, radius, mode="edge"), weight/weight.sum(), mode="valid")


def _bass(drum, bass, acoustic):
    """Let the kick speak. Sustained low end has a slower, smaller ride."""
    kick, low = drum.bands(0, 3), bass.bands(0, 3)
    audible = _gate(kick, 18)*_gate(low)
    overlap = _match(drum, bass, 0, 3)
    # A bass-heavy note may cover the kick even after the written duck.
    # Do not double-duck a bass that already made room for this drum.
    compete = np.clip((low-kick+8.)/11., 0., 1.)
    transient = _smooth(audible*overlap*compete, 1)
    beat, body = drum.active(), bass.active()
    offset = _typical(body)-_typical(beat)-(3.5 if acoustic else 1.5)
    busy = _smooth(_gate(beat)*_gate(kick), 7)*_gate(body)
    trim = np.clip((offset-.5)*.46, 0., 1.75)
    ride = _smooth(busy, 5)*trim
    return -np.minimum(2.65, ride + (1.15 if acoustic else 1.9)*transient)


def _lead(drum, lead):
    """Steady only unusually hot or buried lines against the rhythm section."""
    beat, top = drum.active(), lead.bands(3, 10)
    busy = _smooth(_gate(beat), 6)*_gate(top)
    offset = _typical(top) - _typical(beat)
    # A slow ride leaves the initial pick and the player's natural motion.
    # Don't lift a deliberately sparse part to fill up the rests.
    change = np.clip((-5.-offset)*.34, 0., 1.2) - np.clip((offset+.75)*.46, 0., 1.8)
    return _smooth(busy, 5)*change


def _reserve_voice(plan, sr, step, curve):
    """Preserve the vocal backing ride through sung phrases and short breaths."""
    if not plan.get("vocal_fit") or not plan.get("vocal_pocket", True) or not np.any(curve > 0):
        return curve
    from . import vocal_backing
    busy = [float(bool(row[0] & (1 << i))) for row in vocal_backing.rows(plan) for i in range(16)]
    if not busy:
        return curve
    # Use the same sixteenth clock as vocal_backing.ride, even when a
    # four-bar audition starts in the middle of the original performance.
    guard = np.minimum(1., np.convolve(busy, (1., 1., 1.), mode="same"))
    start = (plan.get("_audition") or {}).get("start", 0)
    time = start+np.arange(1, len(curve)+1)*step*plan["bpm"]/(15.*sr)
    blocked = np.interp(time, np.arange(len(guard))+.30, guard, right=0.)
    # Allow the rhythm section to tuck a loud instrumental phrase down.
    # Only lift a quiet answer when there is room for it.
    return curve-np.maximum(0., curve)*blocked.astype(curve.dtype)


def _foreground(bed, lead, *, reply=False):
    """Measure how much the backing is covering the lead at each instant."""
    keys, top = bed.bands(3, 10), lead.bands(3, 10)
    active = _gate(keys)*_gate(top)
    share = _match(bed, lead, 3, 10)
    # The ratio of the moving voices matters more than the average of
    # either file. Ignore an instrument's very quiet room and delay tails.
    competing = active*np.clip((share-.08)*1.65, 0., 1.)
    depth = np.clip((keys-top+7.)*.29, 0., 1.9 if reply else 2.35)
    return -_smooth(competing*depth, 2)


def _apply(audio, db, step, *, inplace):
    """Linear interpolation between adjacent gain points, linked stereo.

    Gain alone cannot ring through a rest, introduce a crossover phase
    shift or spread a centred bass. Never modify a cached performance.
    """
    if not len(db) or np.max(np.abs(db)) < .025:
        return audio
    out = audio if inplace and audio.flags.writeable else np.empty_like(audio)
    gain = np.power(10., db/20.)
    times = np.arange(1, len(db)+1)*step
    for a in range(0, len(audio), 65536):
        b = min(len(audio), a+65536)
        curve = np.interp(np.arange(a, b), times, gain).astype(np.float32)
        np.multiply(audio[a:b], curve[:, None], out=out[a:b])
    return out


ORDER = ("drums", "bass", "melody", "chords", "counter")


def has_rides(plan):
    """Direct stems and the automatic mix share the same performance edits."""
    d = plan.get("director") or {}
    return bool(plan.get("directions") or d.get("breaks") or d.get("releases") or d.get("handoffs"))


def refine(plan, sr, units, *, moves=None, consume=False, meters=None):
    measured = _refine(plan, sr, units, moves=moves, consume=consume, meters=meters)
    if not has_rides(plan):
        yield from measured
        return
    from . import director_moves
    for part, audio in measured:
        yield part, director_moves.ride(plan, sr, part, audio, consume=consume)


def _refine(plan, sr, units, *, moves=None, consume=False, meters=None):
    """Read drums, bass, lead, accompaniment, reply in canonical order.

    Disabled or muted players are excluded by the caller. The comparisons
    are pre-fader so a manual fader ride can't cause the mixer to undo it.
    """
    if not enabled(plan):
        yield from units
        return
    from . import voices

    def read(part, audio):
        # Only an immutable desktop take supplies a cache. Rate is explicit
        # because the UI can also render the same part for a short preview.
        if meters is None or consume:
            return measure(audio, sr)
        key = part, sr
        if key not in meters:
            meters[key] = measure(audio, sr)
        return meters[key]

    def apply(part, audio, curve, meter):
        if part in plan.get("edited_parts", ()):
            return audio
        width = stage.trim(part, audio, meter, curve) if stage else 0.
        if moves is not None and len(curve):
            extreme = float(curve[np.argmax(np.abs(curve))])
            if abs(extreme) >= .1:
                label = {"bass": "Bass", "chords": "Chords", "melody": "Lead", "counter": "Reply"}[part]
                moves.append(f"{label} {extreme:+.1f} dB")
        out = _apply(audio, curve, meter.step, inplace=consume)
        if width and np.max(np.abs(curve)) >= .025:
            stage.spread(out, width)
        return out

    drum = lead = stage = None
    for part, audio in units:
        if part == "drums":
            drum = read(part, audio)
        elif part == "bass" and drum is not None:
            bass = read(part, audio)
            if len(drum.spectrum) == len(bass.spectrum):
                curve = _bass(drum, bass, plan.get("style") == "country")
                if plan.get("director") and (plan.get("design") or {}).get("session_mix") == 1:
                    from . import director_weight
                    director_weight.release(plan, sr, drum, bass, curve)
                audio = apply(part, audio, curve, bass)
                if (plan.get("design") or {}).get("session_mix") == 1:
                    from . import session_mix
                    move = 0. if part in plan.get("edited_parts", ()) else curve
                    stage = session_mix.listen(plan, sr, drum, bass, move)
        elif part == "melody":
            lead = read(part, audio)
            if drum is not None and len(drum.spectrum) == len(lead.spectrum):
                curve = _reserve_voice(plan, sr, lead.step, _lead(drum, lead))
                audio = apply(part, audio, curve, lead)
                if part not in plan.get("edited_parts", ()) and len(curve):
                    lead = Meter(lead.step, lead.spectrum*np.power(10., curve[:, None]/10.))
            drum = None
        elif (lead is not None or stage) and (part == "chords" or part == "counter" and not voices.active(plan)):
            backing = read(part, audio)
            if lead is None or len(backing.spectrum) == len(lead.spectrum):
                curve = (np.zeros(len(backing.spectrum)) if lead is None else
                         _foreground(backing, lead, reply=part == "counter"))
                audio = apply(part, audio, curve, backing)
        yield part, audio
        del audio
