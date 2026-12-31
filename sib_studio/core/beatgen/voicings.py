"""Instrument-specific chord voicings and smooth voice leading.

Each acoustic and electronic instrument family has its own physical range,
harmonic density tolerance, and low-register clarity threshold:
  - Piano: wide intervals below C3 (MIDI 48), clear 4-part shells in C3–C5.
  - Electric piano (Rhodes / Wurli / Pianet): sparse bottom (avoid tubbiness
    below D3), welcomes warm close 2nd/7th/9th color clusters above G#3.
  - Guitar: Drop-2 / open-string spread within playable fretboard span, no
    muddy semitone/whole-tone clusters below A3.
  - Strings / Brass choir: SATB spread rule — wide gap (>= 7 semitones)
    between the lowest two voices below A3, tighter upper voices.
  - Pad / Organ / Choir: sparse transparent high-mid cushion (3–4 voices),
    sits above the vocal low-mid bottleneck.
  - Plucked / Mallet / Bell: shimmering open 5th/9th/10th voicings above E3.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

from . import theory as T


@dataclass(frozen=True)
class VoicingProfile:
    floor: int
    ceiling: int
    center: int
    max_span: int
    mud_cutoff: int
    min_low_gap: int
    max_voices: int
    likes_clusters: bool = False
    satb_spread: bool = False


PROFILES: dict[str, VoicingProfile] = {
    "piano": VoicingProfile(
        floor=48, ceiling=76, center=60, max_span=19,
        mud_cutoff=52, min_low_gap=5, max_voices=4,
    ),
    "epiano": VoicingProfile(
        floor=50, ceiling=76, center=62, max_span=16,
        mud_cutoff=50, min_low_gap=5, max_voices=4, likes_clusters=True,
    ),
    "guitar": VoicingProfile(
        floor=46, ceiling=74, center=59, max_span=19,
        mud_cutoff=57, min_low_gap=4, max_voices=4,
    ),
    "strings": VoicingProfile(
        floor=48, ceiling=81, center=64, max_span=24,
        mud_cutoff=57, min_low_gap=7, max_voices=4, satb_spread=True,
    ),
    "pad": VoicingProfile(
        floor=52, ceiling=78, center=65, max_span=21,
        mud_cutoff=57, min_low_gap=5, max_voices=3,
    ),
    "plucked": VoicingProfile(
        floor=52, ceiling=81, center=66, max_span=21,
        mud_cutoff=55, min_low_gap=5, max_voices=4,
    ),
}

_FAMILY_MAP = {
    # live:* and bare names
    "grand": "piano", "piano": "piano", "felt": "piano", "c5grand": "piano", "cp80": "piano",
    "stage73": "epiano", "wurli": "epiano", "pianet": "epiano", "fmkeys": "epiano", "clavi": "epiano",
    "steelgtr": "guitar", "nylon": "guitar", "clean": "guitar", "bridgegtr": "guitar",
    "guitar": "guitar", "jazzgtr": "guitar", "twang": "guitar", "stickgtr": "guitar",
    "banjo": "guitar", "mando": "guitar", "pedalsteel": "guitar",
    "strings": "strings", "cello": "strings", "solo": "strings", "pizz": "strings",
    "horn": "strings", "brass": "strings", "trumpet": "strings",
    "organ": "pad", "drawbar": "pad", "voxair": "pad",
    "harp": "plucked", "vibes": "plucked", "marimba": "plucked", "kalimba": "plucked",
    "balafon": "plucked", "glass": "plucked", "dantranh": "plucked", "handpan": "plucked",
    "chimes": "plucked",
    # synth:* names
    "synth:piano": "piano",
    "synth:epiano": "epiano", "synth:rhodes": "epiano", "synth:tapekeys": "epiano",
    "synth:nylon": "guitar",
    "synth:pad": "pad", "synth:drift": "pad", "synth:halo": "pad",
    "synth:velvet": "pad", "synth:choir": "pad",
    "synth:bell": "plucked", "synth:pluck": "plucked", "synth:prism": "plucked",
    "synth:alloy": "plucked", "synth:arp": "plucked",
}


def family(sound: str) -> str:
    """Classify a sound ID into one of the six voicing families."""
    if not sound:
        return "piano"
    if sound in _FAMILY_MAP:
        return _FAMILY_MAP[sound]
    prefix, _, name = sound.partition(":")
    if prefix == "live" and name in _FAMILY_MAP:
        return _FAMILY_MAP[name]
    if prefix == "sf":
        try:
            gm = int(sound.rsplit(":", 1)[-1])
        except ValueError:
            return "piano"
        if gm in (0, 1, 2, 3, 6):
            return "piano"
        if gm in (4, 5, 7):
            return "epiano"
        if 16 <= gm <= 23 or 88 <= gm <= 95 or 52 <= gm <= 54:
            return "pad"
        if 24 <= gm <= 31:
            return "guitar"
        if 40 <= gm <= 45 or 48 <= gm <= 51 or 56 <= gm <= 63:
            return "strings"
        if 8 <= gm <= 15 or gm in (46, 105, 107, 108, 114):
            return "plucked"
    if prefix == "dexed":
        try:
            prog = int(name)
        except ValueError:
            return "epiano"
        if prog in (7, 8, 9):
            return "piano"
        if prog in (10, 19):
            return "epiano"
        if prog in (11, 12):
            return "guitar"
        if prog in (0, 1, 2, 3, 4, 5, 6):
            return "strings"
        if prog in (16, 17, 29):
            return "pad"
        if prog in (20, 21, 22, 24, 25, 26):
            return "plucked"
    if prefix == "surge":
        return {"pad": "pad", "pluck": "plucked"}.get(name, "piano")
    return "piano"


def profile_for(sound: str, *, has808: bool = False) -> VoicingProfile:
    prof = PROFILES[family(sound)]
    if has808 and prof.floor < 54:
        return VoicingProfile(
            floor=prof.floor + 2,
            ceiling=prof.ceiling,
            center=prof.center + 1,
            max_span=prof.max_span,
            mud_cutoff=max(prof.mud_cutoff, 52),
            min_low_gap=prof.min_low_gap,
            max_voices=prof.max_voices,
            likes_clusters=prof.likes_clusters,
            satb_spread=prof.satb_spread,
        )
    return prof


def _spacing_penalty(notes: list[int], prof: VoicingProfile) -> float:
    penalty = 0.0
    span = notes[-1] - notes[0]
    if span > prof.max_span:
        penalty += 3.5 * (span - prof.max_span)
    elif prof.satb_spread and span < 12 and len(notes) >= 3:
        penalty += 1.4 * (12 - span)
    if notes[0] < prof.floor:
        penalty += 6.0 * (prof.floor - notes[0])
    if notes[-1] > prof.ceiling:
        penalty += 2.6 * (notes[-1] - prof.ceiling)

    for idx, (a, b) in enumerate(pairwise(notes)):
        gap = b - a
        # Low-register acoustic mud rule: tight intervals below mud_cutoff beat heavily.
        if a < prof.mud_cutoff and gap < prof.min_low_gap:
            penalty += (14.0 if gap <= 2 else 7.0) * (prof.min_low_gap - gap)
        if prof.satb_spread and idx == 0 and a < 57 and gap < 7:
            penalty += 5.5 * (7 - gap)
        if gap == 1:
            if prof.likes_clusters and a >= 56:
                penalty += 0.8  # Rhodes/Wurli upper clusters sing warmly.
            else:
                penalty += 18.0 if a < 60 else 8.0
        elif gap == 2:
            if prof.likes_clusters and a >= 56:
                penalty += 0.2
            elif a < prof.mud_cutoff:
                penalty += 8.0
            else:
                penalty += 1.2
        elif gap > 12 and not (prof.satb_spread and idx == 0):
            penalty += 0.8 * (gap - 12)
    return penalty


def _trim_for_profile(raw_notes: list[int], prof: VoicingProfile) -> list[int]:
    """Preserve all distinct pitch classes so beat-aligned melodies always agree with chords."""
    seen: set[int] = set()
    ordered: list[int] = []
    for n in sorted(set(raw_notes)):
        if n % 12 not in seen:
            seen.add(n % 12)
            ordered.append(n)
    return ordered


def _drop2_candidates(base: list[int]) -> list[list[int]]:
    """Generate Drop-2 and open-spread inversions in addition to close inversions."""
    candidates: list[list[int]] = []
    n = len(base)
    for inv in range(n):
        close = sorted(base[inv:] + [p + 12 for p in base[:inv]])
        candidates.append(close)
        if n >= 3:
            # Drop the second voice from top by an octave (classic guitar / Rhodes Drop-2).
            drop2 = sorted(close[:-2] + [close[-2] - 12, close[-1]])
            if len(set(drop2)) == n:
                candidates.append(drop2)
        if n >= 4:
            # Drop-2&4 / open SATB spread for strings and grand piano.
            open_spread = sorted([close[0] - 12, close[1], close[2] - 12, close[3]])
            if len(set(open_spread)) == n:
                candidates.append(open_spread)
    return candidates


def voice_lead_for_instrument(prev: list[int] | None, raw_notes: list[int], sound: str,
                              *, has808: bool = False) -> list[int]:
    """Choose an idiomatic inversion & octave placement closest to `prev`."""
    prof = profile_for(sound, has808=has808)
    base = _trim_for_profile(raw_notes, prof)
    if not base:
        return []
    if len(base) == 1:
        pitch = base[0]
        shift = 12 * round((prof.center - pitch) / 12)
        p = max(prof.floor, min(prof.ceiling, pitch + shift))
        return [p]

    prev_pcs = {p % 12 for p in prev} if prev else set()
    prev_center = (sum(prev) / len(prev)) if prev else float(prof.center)
    best: list[int] | None = None
    best_cost = 1e9

    seen: set[tuple[int, ...]] = set()
    for shape in _drop2_candidates(base):
        shape_mid = sum(shape) / len(shape)
        base_shift = 12 * round((prof.center - shape_mid) / 12)
        for oct_off in (-12, 0, 12):
            shift = base_shift + oct_off
            voicing = [p + shift for p in shape]
            key = tuple(voicing)
            if key in seen:
                continue
            seen.add(key)
            if voicing[0] < 36 or voicing[-1] > 96:
                continue
            mid = sum(voicing) / len(voicing)
            cost = _spacing_penalty(voicing, prof)
            cost += 0.35 * abs(mid - prof.center)
            if prev:
                common = len(prev_pcs & {p % 12 for p in voicing})
                # L1 voice-leading distance using sorted outer/inner voice motion.
                if len(voicing) == len(prev):
                    move = sum(abs(a - b) for a, b in zip(voicing, prev))
                    top_step = abs(voicing[-1] - prev[-1])
                else:
                    move = sum(min(abs(a - b) for b in prev) for a in voicing)
                    top_step = abs(voicing[-1] - prev[-1])
                # Reward common-tone retention & smooth guide-tone / top-voice motion.
                cost += 0.42 * move + 0.35 * top_step + 0.25 * abs(mid - prev_center) - 1.1 * common
                if prev[-1] - voicing[-1] == 0 and prev[0] != voicing[0]:
                    cost -= 0.4  # Oblique pedal voice on top feels glued.
            if cost < best_cost:
                best = voicing
                best_cost = cost

    if best is not None:
        return best
    # Guaranteed non-empty fallback inside register bounds.
    shift = 12 * round((prof.center - sum(base) / len(base)) / 12)
    return sorted(max(prof.floor, min(prof.ceiling, p + shift)) for p in base)


def _is_block_bar(bar_notes: list[tuple]) -> bool:
    """True if notes are stacked chords; False for single-note broken/arp figures."""
    if len(bar_notes) < 2:
        return False
    onsets = sorted(round(n[0] * 2) / 2 for n in bar_notes)
    same_onset = sum(1 for a, b in pairwise(onsets) if abs(b - a) <= 0.5)
    return same_onset >= 1


def _remap_broken_note(pitch: int, pc_map: dict[int, int], prof: VoicingProfile,
                       voicing: list[int], is_bass_anchor: bool) -> int:
    """Remap an arpeggiated / broken chord tone to its voice-led octave."""
    if is_bass_anchor:
        # Keep the broken left-hand bass root anchored below the upper chord, out of the sub mud.
        anchor = max(prof.floor - 5 if prof.floor >= 50 else 43, min(pitch, voicing[0] - 5))
        while anchor < 43:
            anchor += 12
        while anchor >= voicing[0]:
            anchor -= 12
        return max(36, anchor)
    target = pc_map.get(pitch % 12)
    if target is not None:
        return target
    return min(voicing, key=lambda v: abs(v - pitch))


def has_mud(chords: list[tuple], sound: str) -> bool:
    """Return True if a chord track violates low-register mud thresholds."""
    if not chords:
        return False
    prof = PROFILES[family(sound)]
    bars: dict[int, list[int]] = {}
    for t, _, m, _ in chords:
        if m < min(46, prof.floor):
            return True
        bars.setdefault(int(t // 16), []).append(int(m))
    for pitches in bars.values():
        s = sorted(set(pitches))
        if len(s) >= 2 and s[0] < 48 and (s[1] - s[0]) < 4:
            return True
    return False


def revoice_chords(chords: list[tuple], progression: list[int], root: int, scale: str,
                   qualities: list[str] | None, sound: str, style: str,
                   *, has808: bool = False) -> list[tuple]:
    """Revoice a chord track for `sound` with smooth voice leading while preserving rhythm."""
    if not chords or not progression:
        return chords
    prof = profile_for(sound, has808=has808)
    bars = max(int(n[0] // 16) for n in chords) + 1
    out: list[tuple] = []
    prev: list[int] | None = None

    for b in range(bars):
        bar_notes = [n for n in chords if int(n[0] // 16) == b]
        deg = progression[b % len(progression)]
        qual = qualities[b % len(qualities)] if qualities else "auto"
        size = 4 if (style in ("rnb", "lofi", "pluggnb", "boombap") or qual in ("7th", "9th", "add9", "6th", "6/9")) else 3
        raw = T.voice_chord(root, scale, deg, style=style, size=size, octave=4, quality=qual)
        voicing = voice_lead_for_instrument(prev, raw, sound, has808=has808)
        prev = voicing
        if not bar_notes:
            continue
        pc_map = {p % 12: p for p in voicing}
        root_pc = T.degree_pitch(root, scale, deg) % 12

        if _is_block_bar(bar_notes):
            # Group simultaneous chord strikes and preserve exact onset, duration, and velocity envelope.
            groups: dict[int, list[tuple]] = {}
            for nt in sorted(bar_notes, key=lambda x: (x[0], x[2])):
                slot = round(nt[0] * 2)
                groups.setdefault(slot, []).append(nt)
            for slot in sorted(groups):
                grp = groups[slot]
                if len(grp) == 1:
                    t, d, m, v = grp[0]
                    target = pc_map.get(m % 12, min(voicing, key=lambda x: abs(x - m)))
                    out.append((t, d, target, v))
                    continue
                # Preserve exact attack timing/spread & average velocity curve across the new voicing.
                base_t = grp[0][0]
                strum_step = (grp[-1][0] - base_t) / max(1, len(grp) - 1) if len(grp) > 1 else 0.0
                base_d = grp[0][1]
                base_v = round(sum(n[3] for n in grp) / len(grp))
                for idx, pitch in enumerate(voicing):
                    t = round(base_t + idx * strum_step, 3)
                    d = base_d
                    accent = 4 if idx in (0, len(voicing) - 1) else -2
                    v = max(1, min(127, base_v + accent))
                    out.append((t, d, pitch, v))
        else:
            # Broken / arpeggiated bar: keep exact note timing, move pitches into voice-led octave.
            for nt in sorted(bar_notes, key=lambda x: (x[0], x[2])):
                t, d, m, v = nt
                is_bass = (d >= 6.0 and m % 12 == root_pc and m < min(voicing))
                pitch = _remap_broken_note(m, pc_map, prof, voicing, is_bass)
                out.append((t, d, pitch, v))

    return sorted(out, key=lambda x: (x[0], x[2]))
