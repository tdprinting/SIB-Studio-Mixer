"""Easy pitch correction: one-click Auto-Tune styles + note-by-note editing.

Two ways to tune, matching how studios work:

1. Auto (SIB Tune effect, non-destructive, re-rendered live): choose a STYLE. Each style is a
   set of the classic Auto-Tune controls -
   retune speed (how fast a note is pulled to pitch; 0 ms = the hard robotic snap),
   humanize (slower correction on held notes so they breathe),
   flex-tune (leave notes that are already close alone, keeps slides and expression),
   note stickiness (stops flipping between two notes on a wobble).

2. Graphical (Melodyne-style, applied to the clip with undo): the vocal is split into NOTES.
   Each note can be moved to any pitch (snapped to the key, a semitone, or free), and has
   - pitch centre: how far the whole note moves to its target (0-100 %),
   - drift: slow unintended sag/climb inside the note, straightened (0-100 %),
   - vibrato: fast wobble kept (100 %), reduced (<100 %) or exaggerated (>100 %),
   - transition: how smoothly it glides from the previous note (ms).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import numpy as np
from scipy.ndimage import uniform_filter1d, median_filter

from . import pitch as P
from .analysis import NOTE_NAMES

# ---------------------------------------------------------------------------- auto styles
# Values follow common Auto-Tune starting points: natural ~15-50 ms retune with some flex and
# humanize; melodic rap/trap ~5-15 ms; the hard "robot" effect is 0 ms with flex-tune off.
TUNE_STYLES = {
    "Natural": dict(retune_ms=40.0, humanize=15.0, flex_cents=25.0, amount=100.0, hysteresis=25.0,
                    desc="Transparent fix. Nobody should hear the tuning."),
    "Gentle fix": dict(retune_ms=60.0, humanize=25.0, flex_cents=40.0, amount=80.0, hysteresis=30.0,
                       desc="Only pulls in notes that are clearly off; keeps every slide and wobble."),
    "Polished": dict(retune_ms=25.0, humanize=12.0, flex_cents=15.0, amount=100.0, hysteresis=20.0,
                     desc="Modern clean pop/R&B vocal: tight but still human."),
    "Melodic rap": dict(retune_ms=12.0, humanize=5.0, flex_cents=5.0, amount=100.0, hysteresis=15.0,
                        desc="Sung hooks and melodic verses: audible tuning, smooth notes."),
    "Hard trap": dict(retune_ms=0.0, humanize=0.0, flex_cents=0.0, amount=100.0, hysteresis=12.0,
                      desc="The classic robotic snap. Notes jump instantly between pitches."),
    "Robot (extreme)": dict(retune_ms=0.0, humanize=0.0, flex_cents=0.0, amount=100.0, hysteresis=5.0,
                            desc="Snaps on every tiny movement for an obvious effect."),
}
STYLE_ORDER = ["Natural", "Gentle fix", "Polished", "Melodic rap", "Hard trap", "Robot (extreme)"]


def style_params(name):
    s = dict(TUNE_STYLES[name])
    s.pop("desc", None)
    return s


def matching_style(params):
    """Name of the style these SIB Tune params match, or 'Custom'."""
    for name in STYLE_ORDER:
        sp = style_params(name)
        if all(abs(float(params.get(k, -999)) - v) < 0.51 for k, v in sp.items()):
            return name
    return "Custom"


def strength_to_params(strength):
    """One-knob control 0..100: 0 = barely touch, 100 = hard tune. Interpolates the styles."""
    s = max(0.0, min(100.0, float(strength))) / 100.0
    return dict(retune_ms=round(80 * (1 - s) ** 1.6, 1), humanize=round(30 * (1 - s), 1),
                flex_cents=round(50 * (1 - s) ** 1.3, 1), amount=round(60 + 40 * min(1, s * 2), 1),
                hysteresis=round(30 - 20 * s, 1))


# ---------------------------------------------------------------------------- notes
@dataclass
class Note:
    i0: int                 # first frame (inclusive)
    i1: int                 # last frame (exclusive)
    t0: float
    t1: float
    center: float           # sung pitch (median MIDI, fractional)
    target: float           # where the note should end up (MIDI, fractional)
    center_amt: float = 1.0     # 0..1 how far towards target
    drift_fix: float = 0.0      # 0..1 straighten slow drift
    vibrato: float = 1.0        # 0..2 keep/reduce/boost fast wobble
    transition_ms: float = 40.0
    edited: bool = False

    @property
    def name(self):
        m = int(round(self.target))
        return f"{NOTE_NAMES[m % 12]}{m // 12 - 1}"

    @property
    def cents_off(self):
        return (self.center - round(self.center)) * 100

    def to_dict(self):
        return asdict(self)


def _fill_nans(m):
    m = m.copy()
    v = ~np.isnan(m)
    if v.any() and not v.all():
        idx = np.arange(len(m))
        m[~v] = np.interp(idx[~v], idx[v], m[v])
    return m


def segment_notes(track: P.PitchTrack, a4=440.0, min_note_s=0.06, split_semitones=0.7):
    """Split the voiced pitch into notes: a new note starts at a gap or when the (smoothed)
    pitch moves by more than split_semitones and stays there."""
    midi = track.midi(a4)
    v = ~np.isnan(midi)
    hop = track.hop_s
    min_len = max(2, int(min_note_s / hop))
    notes = []
    i, n = 0, len(midi)
    while i < n:
        if not v[i]:
            i += 1
            continue
        j = i
        while j < n and v[j]:
            j += 1
        seg = midi[i:j]
        # median kills octave blips; a ~one-vibrato-cycle average stops vibrato being read as note changes
        sm = median_filter(seg, size=min(len(seg), max(3, int(0.03 / hop) | 1)), mode="nearest")
        sm = uniform_filter1d(sm, max(1, min(len(sm), int(0.18 / hop))), mode="nearest")
        start = 0
        ref = np.median(sm[:min_len]) if len(sm) >= min_len else sm[0]
        k = 1
        while k < len(sm):
            if abs(sm[k] - ref) > split_semitones:
                # confirm it stays away for min_len frames
                look = sm[k:k + min_len]
                if len(look) >= min_len and np.all(np.abs(look - ref) > split_semitones * 0.7):
                    if k - start >= min_len:
                        notes.append((i + start, i + k))
                        start = k
                    ref = np.median(look)
                    k += 1
                    continue
            if k - start < min_len * 2:
                ref = np.median(sm[start:k + 1])
            k += 1
        if len(sm) - start >= min_len:
            notes.append((i + start, j))
        elif notes and notes[-1][1] == i + start:
            notes[-1] = (notes[-1][0], j)
        i = j
    # join touching pieces that are really one note (same pitch within half a semitone)
    merged = []
    for a, b in notes:
        if merged and merged[-1][1] >= a - 1:
            pa, pb = merged[-1]
            if abs(np.nanmedian(midi[pa:pb]) - np.nanmedian(midi[a:b])) < 0.5:
                merged[-1] = (pa, b)
                continue
        merged.append((a, b))
    notes = merged
    out = []
    for a, b in notes:
        c = float(np.median(midi[a:b]))
        out.append(Note(a, b, float(track.times[a]), float(track.times[min(b, n - 1)]), c, c))
    return out


def snap_targets(notes, root=0, scale="Chromatic", strength=1.0, only=None):
    """Move note targets to the nearest note in the key (strength 0..1 = pitch centre)."""
    allowed = P._allowed_mask(root, scale)
    for k, nt in enumerate(notes):
        if only is not None and k not in only:
            continue
        snapped = float(P._nearest_allowed(np.array([nt.center]), allowed)[0])
        nt.target = snapped
        nt.center_amt = float(strength)
        nt.edited = True
    return notes


def note_shift_curve(track: P.PitchTrack, notes, a4=440.0):
    """Per-frame pitch shift (semitones) that realises the note edits."""
    midi = track.midi(a4)
    n = len(midi)
    hop = track.hop_s
    step = np.zeros(n)          # note-level offset (smoothed into transitions below)
    detail = np.zeros(n)        # drift / vibrato changes (inside notes only)
    trans = np.full(n, 40.0)
    for nt in notes:
        a, b = nt.i0, min(nt.i1, n)
        if b <= a:
            continue
        m = _fill_nans(midi[a:b])
        off = (nt.target - nt.center) * nt.center_amt
        step[a:b] = off
        trans[a:b] = nt.transition_ms
        if nt.drift_fix > 0 or abs(nt.vibrato - 1.0) > 1e-3:
            win = max(3, int(0.18 / hop))
            slow = uniform_filter1d(m, win, mode="nearest")
            drift = slow - nt.center
            mod = m - slow
            d = -drift * nt.drift_fix + mod * (nt.vibrato - 1.0)
            f = min(len(d) // 4, max(1, int(0.015 / hop)))      # fade the detail in/out at the edges
            if f > 0:
                ramp = np.linspace(0, 1, f)
                d[:f] *= ramp
                d[-f:] *= ramp[::-1]
            detail[a:b] = d
    # smooth note-to-note steps over each note's transition time (keeps natural glides)
    out = step.copy()
    edges = np.flatnonzero(np.abs(np.diff(step)) > 1e-6) + 1
    for e in edges:
        w = max(1, int(trans[min(e, n - 1)] / 1000.0 / hop))
        a, b = max(0, e - w // 2), min(n, e + w - w // 2)
        if b - a < 2:
            continue
        x = np.linspace(0, 1, b - a)
        ramp = 0.5 - 0.5 * np.cos(np.pi * x)
        out[a:b] = step[a] + (step[b - 1] - step[a]) * ramp
    v = ~np.isnan(midi)
    return np.where(v, out + detail, 0.0)


def edited_midi(track, notes, a4=440.0):
    """The pitch curve after editing (for drawing)."""
    midi = track.midi(a4)
    return midi + note_shift_curve(track, notes, a4)


def render(x, sr, track, notes, a4=440.0, formant=0.0):
    """Apply note edits to audio (formant-preserving PSOLA)."""
    shift = note_shift_curve(track, notes, a4)
    if not np.any(np.abs(shift) > 1e-4) and formant == 0:
        return np.asarray(x, np.float32)
    return P.psola_shift(x, sr, track, shift, formant)


def summary(track, notes, a4=440.0, root=0, scale="Chromatic"):
    """Plain-language numbers for the info line."""
    if not notes:
        return dict(notes=0, avg_cents=0.0, off_key=0)
    allowed = P._allowed_mask(root, scale)
    cents = [abs(nt.cents_off) for nt in notes]
    off_key = sum(1 for nt in notes if not allowed[int(round(nt.center)) % 12])
    return dict(notes=len(notes), avg_cents=float(np.mean(cents)), off_key=off_key)
