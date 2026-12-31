"""Seat a performance on the beat clock without stretching a single sung sample."""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass

import numpy as np

from . import dsp
from .project import Clip


@dataclass(frozen=True)
class Clock:
    bpm: float
    pad: float                  # seconds from beat zero to source frame zero
    project: bool              # does bar one come from the original SIB grid?

    @property
    def bar(self):
        return 240. / self.bpm


def _pulse(analysis, bpm):
    """Find a strong beat phase, preserving pickups and intentional syncopation."""
    beat = 60. / bpm
    first = analysis.phrases[0].start
    events = [(o.time, .25 + o.strength**2) for o in analysis.onsets]
    entry = next((o for o in analysis.onsets if first-.055 <= o.time <= first+.16), None)
    opening = entry.time if entry else first
    if not events:
        return opening
    # The loudest syllable need not be the first one. Reward a downbeat
    # supported by the rest of the performance, then place it near the entry.
    events.extend((p.start, .45 + .55*p.energy) for p in analysis.phrases)
    times, weights = np.array(events).T
    times = (times - opening) / beat
    def cost(i):
        off = np.abs((times - i/96 + .5) % 1 - .5)
        return float(np.average(np.minimum(off, .16) + .65*np.minimum(.5-off, off) ** 2,
                                weights=weights)) + abs(i/96)*.041
    phase = min(range(-48, 49), key=cost)
    # An eighth-note pickup is equally close to the beat on either side.
    # A few ms of onset jitter could put the same refrain on beat two.
    # Choose the following downbeat only when a stronger accent recurs
    # at that position in another bar. Preserve the complete pickup.
    if phase <= -38 and entry:
        downbeat = opening + beat*(1 + phase/96)
        accents = set()
        for onset in analysis.onsets:
            bar = (onset.time-downbeat)/(4*beat)
            if onset.strength >= max(.68, 1.4*entry.strength) and abs(bar-round(bar)) <= .025:
                accents.add(round(bar))
        if 0 in accents and len(accents) >= 2:
            phase += 96
    return opening + beat * phase/96


def beat_clock(take, analysis, *, bpm=None, use_project=True, intro=0):
    if not analysis.phrases:
        raise ValueError("No vocal phrases found. Pick a dry vocal recording with a clear signal.")
    project = bool(use_project and take.bpm and 40 <= take.bpm <= 220 and take.time_sig == 4)
    rate = float(bpm if bpm is not None else take.bpm if project else analysis.bpm)
    if not 40 <= rate <= 220 or intro not in (0, 1, 2, 4, 8):
        raise ValueError("Choose 40–220 BPM and a supported lead-in.")
    bar = 240. / rate
    first = take.beat_offset_s if project else _pulse(analysis, rate)
    # Single clips from bar 33 can have a negative source downbeat.
    # Work modulo the bar, keeping ALL the recorded audio including pickups.
    pad = (-first) % bar
    if min(pad, bar-pad) < .5 / take.sr:
        pad = 0.
    return Clock(rate, pad + intro*bar, project)


@dataclass(frozen=True)
class Piece:
    src: int
    length: int
    start: int
    fade_in: int = 0
    fade_out: int = 0

    def clip(self, fid, name):
        return Clip(fid, self.start, self.length, self.src, fade_in=self.fade_in,
                    fade_out=self.fade_out, name=name)


@dataclass(frozen=True)
class Timing:
    pieces: tuple[Piece, ...]
    shifts_ms: tuple[float, ...]   # changes at phrase entries, excluding the global nudge
    nudge_ms: float

    @property
    def end(self):
        return self.pieces[-1].start + self.pieces[-1].length

    def render(self, audio, frames=None):
        out = np.zeros((self.end if frames is None else frames, 2), np.float32)
        for piece in self.pieces:
            n = min(piece.length, len(out)-piece.start)
            if n <= 0:
                continue
            section = audio[piece.src:piece.src+piece.length]
            dest = out[piece.start:piece.start+n]
            if piece.fade_in + piece.fade_out > piece.length:
                dest[:] = dsp.apply_fade(section, piece.fade_in, piece.fade_out, "log")[:n]
                continue
            dest[:] = section[:n]
            # Only copy the short fades, never a whole long vocal phrase.
            # Apply them at the original clip edges even for a cropped preview.
            if piece.fade_in:
                fade = piece.fade_in
                dest[:fade] = dsp.apply_fade(section[:fade], fade_in=fade)[:n]
            start = piece.length - piece.fade_out
            if start < n:
                dest[start:] = dsp.apply_fade(section[start:], fade_out=piece.fade_out)[:n-start]
        return out


def place(analysis, clock, sr, frames, *, mode="original", nudge_ms=0.):
    """Adjust phrase starts at quiet seams. No syllable-by-syllable quantizing.

    The project and audition consume the same clip list. Neighbouring phrases
    share a move when there isn't enough quiet space to cut safely.
    """
    if mode not in ("original", "gentle", "tight") or not -250 <= nudge_ms <= 250:
        raise ValueError("Choose a timing feel and a nudge between −250 and +250 ms.")
    if frames < 1 or not analysis.phrases:
        raise ValueError("Choose a take containing a vocal phrase.")
    pad = round(clock.pad*sr)
    # An earlier nudge can use recorded silence too. Leave a safety margin
    # before the first detected sound and keep the full file in the pool.
    head = max(0, round(sr*(analysis.phrases[0].start-.080)))
    nudge = max(-pad-head, round(sr*nudge_ms/1000))
    base = pad + nudge
    if mode == "original":
        trim = max(0, -base)
        return Timing((Piece(trim, frames-trim, base+trim),), (0.,)*len(analysis.phrases), nudge*1000/sr)
    entries = [o.time for o in analysis.onsets]
    strength, limit = (.46, .042) if mode == "gentle" else (.84, .088)
    step = clock.bar / 8   # eighth notes, with a sixteenth escape for syncopation
    shifts, cuts = [], []
    for i, phrase in enumerate(analysis.phrases):
        prev = analysis.phrases[i-1] if i else None
        gap = phrase.start - prev.end if prev else 0
        point = bisect_left(entries, phrase.start-.035)
        t = phrase.start
        if point < len(entries) and entries[point] <= min(phrase.end, t+.135):
            t = entries[point]
        phase = (t + clock.pad) / step
        diff = round(phase) - phase
        if abs(diff) > .32:
            diff = round(phase*2)/2 - phase
        move = round(sr * max(-limit, min(limit, diff*step*strength)))
        if not prev:
            # Estimate the correction on the unnudged take. Otherwise moving
            # a near-zero entry later buys the quantizer the same amount of
            # extra room to pull it back, cancelling the user's adjustment.
            move = max(-pad-head, move)
        elif gap < .175:
            move = shifts[-1]
        else:
            room = max(0, round((gap-.095)*sr))
            move = max(shifts[-1]-room, min(shifts[-1]+room, move))
        if prev and move != shifts[-1]:
            # If the next phrase moves earlier, remove just the required
            # silence from the middle of the breath. Keep both edges intact.
            seam = round((prev.end+phrase.start)*.5*sr)
            trim = max(0, shifts[-1]-move)
            cuts.append((seam-trim//2, seam+trim-trim//2, move))
        shifts.append(move)

    nudge = max(nudge, -pad-head-shifts[0])
    base = pad + nudge
    pieces = []
    cursor, shift = max(0, -base-shifts[0]), shifts[0]
    fade = round(.006*sr)
    for left, right, next_shift in cuts + [(frames, frames, 0)]:
        length = left - cursor
        if length > 0:
            pieces.append(Piece(cursor, length, base+cursor+shift,
                                min(fade, length//2) if cursor else 0,
                                min(fade, length//2) if left < frames else 0))
        cursor, shift = right, next_shift
    return Timing(tuple(pieces), tuple(s*1000/sr for s in shifts), nudge*1000/sr)
