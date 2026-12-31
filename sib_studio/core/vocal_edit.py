"""Vocal editing tools: strip silence, align doubles to the lead, phrase quantize, beat tools."""
from __future__ import annotations

import copy
from dataclasses import dataclass, replace

import numpy as np
from scipy.ndimage import uniform_filter1d, binary_closing
from scipy.signal import correlate

from . import dsp
from .project import Project, Track, Clip, uid, delete_range


def detect_phrases(x, sr, threshold_db=-42.0, min_silence_ms=220.0, min_phrase_ms=100.0, pad_ms=40.0):
    """-> list of (start, end) sample ranges where someone is actually rapping/singing."""
    x = dsp.as2d(x)
    if not len(x):
        return []
    hop = max(1, int(0.005 * sr))
    mono = np.max(np.abs(x), axis=1)
    n = int(np.ceil(len(mono) / hop))
    env = np.pad(mono, (0, n * hop - len(mono))).reshape(n, hop).max(axis=1)
    env_db = dsp.lin_to_db(uniform_filter1d(env, 4))
    peak = np.percentile(env_db, 99) if len(env_db) else 0
    thr = max(threshold_db, peak - 50)
    on = env_db > thr
    gap = max(1, int(min_silence_ms / 5))
    if gap > 1 and len(on) > gap:
        on = binary_closing(np.pad(on, gap, mode="edge"), structure=np.ones(gap))[gap:-gap]
    edges = np.flatnonzero(np.diff(np.concatenate([[0], on.astype(int), [0]])))
    pad = int(pad_ms / 1000 * sr)
    out = []
    for a, b in zip(edges[::2], edges[1::2]):
        if (b - a) * 5 < min_phrase_ms:
            continue
        out.append((int(max(0, a * hop - pad)), int(min(len(x), b * hop + pad))))
    # merge overlaps created by padding
    merged = []
    for a, b in out:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


def strip_silence(project: Project, track: Track, threshold_db=-42.0, min_silence_ms=220.0, pad_ms=40.0,
                  fade_ms=8.0):
    """Split every clip on the track into phrase clips and drop the silence between them
    (Audition: Delete Silence / Strip Silence). Non-destructive. -> number of phrases."""
    sr = project.sr
    new = []
    for c in list(track.clips):
        if c.muted:
            new.append(c)
            continue
        audio = project.render_clip(c)
        ph = detect_phrases(audio, sr, threshold_db, min_silence_ms, 100.0, pad_ms)
        if not ph:
            continue
        for a, b in ph:
            nc = copy.deepcopy(c)
            nc.id = uid()
            nc.start = c.start + a
            nc.src_in = c.src_in + a
            nc.length = b - a
            nc.fade_in = nc.fade_out = int(fade_ms / 1000 * sr)
            new.append(nc)
    count = len(new)
    track.clips = new
    project.invalidate(track)
    return count


def _envelope(x, sr, hop):
    filtered = dsp.highpass(x, sr, 150)
    n = len(filtered) // hop
    if not n:
        return np.zeros(0)
    e = np.sqrt(np.mean(filtered[: n * hop].reshape(n, hop, -1) ** 2, axis=(1, 2), dtype=np.float64))
    e = np.log1p(e * 50)
    # emphasise onsets (consonants are what the ear hears as timing)
    on = np.maximum(np.diff(e, prepend=e[0]), 0)
    return e + 2 * on


@dataclass(frozen=True)
class AlignmentMove:
    name: str
    start: int
    shift: int
    cue: int


@dataclass
class AlignmentPlan:
    clips: list[Clip]
    moves: list[AlignmentMove]
    protected: int = 0


def _match_shift(guide_env, voice_env, base, radius):
    """Return a lag in envelope frames when it clearly improves the match."""
    n = len(voice_env)
    if n < 30:
        return 0
    centered = voice_env - voice_env.mean()
    energy = float(np.dot(centered, centered))
    if energy < 1e-6:
        return 0
    left = base - radius
    window = np.zeros(n + 2 * radius, np.float64)
    a, b = max(0, left), min(len(guide_env), left + len(window))
    if b <= a:
        return 0
    window[a - left:b - left] = guide_env[a:b]
    prefix = np.r_[0.0, np.cumsum(window)]
    squares = np.r_[0.0, np.cumsum(window ** 2)]
    variance = squares[n:] - squares[:-n] - (prefix[n:] - prefix[:-n]) ** 2 / n
    scores = correlate(window, centered, mode="valid") / np.sqrt(np.maximum(variance, 1e-10) * energy)
    distances = np.abs(np.arange(len(scores)) - radius)
    best = int(np.argmax(scores - 1e-6 * distances))
    if scores[best] < 0.50 or scores[best] < scores[radius] + 0.04:
        return 0
    # Competing peaks far enough apart to sound different make the move ambiguous.
    competing = scores[np.abs(np.arange(len(scores)) - best) >= 9]
    if len(competing) and np.max(competing) > scores[best] - 0.025:
        return 0
    return best - radius


def _alignment_pieces(clip, audio, sr, max_shift_ms):
    # Split inside long rests. Each rest needs room for both adjacent pieces to move.
    phrases = detect_phrases(audio, sr, min_silence_ms=max(220.0, 2 * max_shift_ms + 100.0))
    cuts = [(a[1] + b[0]) // 2 for a, b in zip(phrases, phrases[1:])]
    cuts = [cut for cut in cuts if clip.fade_in <= cut <= clip.length - clip.fade_out]
    if not cuts:
        return [clip]
    edges = [0, *cuts, clip.length]
    pieces = []
    for a, b in zip(edges, edges[1:]):
        fade = min(round(sr * 0.005), (b - a) // 4)
        pieces.append(replace(clip, id=uid() if a else clip.id, start=clip.start + a, src_in=clip.src_in + a,
                              length=b - a, fade_in=fade if a else clip.fade_in,
                              fade_out=fade if b < clip.length else clip.fade_out))
    return pieces


def plan_alignment(project: Project, guide: Track, target: Track, max_shift_ms=80.0, strength=1.0,
                   split_first=True, span=None, clip_ids=None, cancel=None):
    """Plan clip moves on snapshots. No project files, clip positions or render caches are changed."""
    sr = project.sr
    plan = AlignmentPlan(list(target.clips), [])
    if guide.id == target.id:
        return plan
    eligible = [c for c in target.clips if not c.muted and c.length > 0
                and (clip_ids is None or c.id in clip_ids)
                and (span is None or span[0] <= c.start < c.end <= span[1])]
    hop = max(1, round(sr * 0.002))
    radius = int(sr * max_shift_ms / 1000 / hop)
    if not eligible or radius < 1 or strength <= 0:
        return plan
    margin = (radius + 2) * hop
    first, last = min(c.start for c in eligible), max(c.end for c in eligible)
    goff, dry_guide = project.render_track_dry(guide, max(0, first - margin), last + margin)
    if not len(dry_guide) or np.max(np.abs(dry_guide)) < 0.001:
        return plan
    guide_env = _envelope(dry_guide, sr, hop)
    for clip in eligible:
        if cancel and cancel():
            raise InterruptedError()
        occupied = [c for c in plan.clips if c.id != clip.id and not c.muted and c.length > 0]
        if any(c.start < clip.end and clip.start < c.end for c in occupied):
            plan.protected += 1
            continue
        audio = project.render_clip(clip)
        pieces = _alignment_pieces(clip, audio, sr, max_shift_ms) if split_first else [clip]
        revised, moves = [], []
        for piece in pieces:
            if cancel and cancel():
                raise InterruptedError()
            offset = piece.start - clip.start
            excerpt = audio[offset:offset + piece.length]
            base = round((piece.start - goff) / hop)
            voice_env = _envelope(excerpt, sr, hop)
            lag = _match_shift(guide_env, voice_env, base, radius)
            shift = round(lag * hop * min(1.0, strength))
            start = piece.start + shift
            trim = max(0, -start)
            if trim and (trim >= piece.length or np.max(np.abs(excerpt[:trim])) > 0.004):
                shift = 0
            outside = span is not None and (max(0, start) < span[0] or piece.end + shift > span[1])
            if shift and (outside or any(c.start < piece.end + shift and max(0, start) < c.end for c in occupied)):
                shift = 0
                plan.protected += 1
            if shift:
                first_voice = int(np.argmax(voice_env >= voice_env.max() * 0.25)) * hop
                moves.append(AlignmentMove(piece.name, piece.start, shift, piece.start + first_voice))
                piece = replace(piece, start=max(0, start), length=piece.length - trim, src_in=piece.src_in + trim,
                                fade_in=max(0, piece.fade_in - trim))
            revised.append(piece)
        if moves:
            index = next(i for i, current in enumerate(plan.clips) if current.id == clip.id)
            plan.clips[index:index + 1] = revised
            plan.moves.extend(moves)
    return plan


def align_to_guide(project: Project, guide: Track, target: Track, max_shift_ms=80.0, split_first=True):
    """Apply a confirmed alignment directly for non-interactive callers. Return moves in ms."""
    plan = plan_alignment(project, guide, target, max_shift_ms=max_shift_ms, split_first=split_first)
    if plan.moves:
        target.clips = plan.clips
        project.invalidate(target)
    return [move.shift * 1000 / project.sr for move in plan.moves]


@dataclass
class PhraseTimingPlan(AlignmentPlan):
    scoped_clips: int = 0
    over_limit: int = 0


def _phrase_pieces(clip, audio, sr, split, limit):
    """Return clip-local (start, end, onset) tuples, with handles in measured quiet gaps."""
    phrases = detect_phrases(audio, sr, min_phrase_ms=45.0, pad_ms=0.0)
    if not phrases:
        return []
    envelope = np.max(np.abs(audio), axis=1)

    def onset(phrase):
        a, b = phrase
        attack = envelope[a:min(b, a + max(1, round(0.06 * sr)))]
        return a + int(np.argmax(attack >= max(0.008, 0.10 * attack.max())))

    first, cue = 0, onset(phrases[0])
    pieces = []
    if split:
        handle = round(0.025 * sr)
        for before, after in zip(phrases, phrases[1:]):
            a = max(before[1] + handle, clip.fade_in)
            b = min(after[0] - handle, clip.length - clip.fade_out)
            if b <= a:
                continue
            # Only yield room inside a quiet run. Keep breaths and the outer clip edges.
            quiet = envelope[a:b] <= 0.004
            edges = np.flatnonzero(np.diff(quiet, prepend=False, append=False)) + a
            starts, ends = edges[::2], edges[1::2]
            if not len(starts):
                continue
            i = int(np.argmax(ends - starts))
            width = min(ends[i] - starts[i], 2 * limit + round(0.012 * sr))
            if width < round(0.030 * sr):
                continue
            left = (starts[i] + ends[i] - width) // 2
            pieces.append((first, int(left), cue))
            first, cue = int(left + width), onset(after)
    pieces.append((first, clip.length, cue))
    return pieces


def plan_phrase_timing(project: Project, track: Track, division=4, strength=0.6, max_ms=120.0,
                       split_first=True, pocket_ms=0.0, span=None, clip_ids=None, cancel=None):
    """Propose onset moves towards the tempo grid without editing clips or source files."""
    sr = project.sr
    plan = PhraseTimingPlan(list(track.clips), [])
    active = [clip for clip in track.clips if not clip.muted and clip.length > 0]
    scoped = [clip for clip in active if (clip_ids is None or clip.id in clip_ids)
              and (span is None or span[0] <= clip.start < clip.end <= span[1])]
    plan.scoped_clips = len(scoped)
    limit = round(sr * max_ms / 1000)
    pocket = round(sr * pocket_ms / 1000)
    if division <= 0 or strength <= 0 or limit <= 0:
        return plan

    for clip in sorted(scoped, key=lambda item: item.start):
        if cancel and cancel():
            raise InterruptedError()
        # The original take stack stays protected even if another clip moves away.
        if any(other.id != clip.id and other.start < clip.end and clip.start < other.end for other in active):
            plan.protected += 1
            continue
        occupied = [other for other in plan.clips if other.id != clip.id and not other.muted and other.length > 0]
        pieces = _phrase_pieces(clip, project.render_clip(clip), sr, split_first, limit)
        shifts = [0] * len(pieces)
        for i, (a, b, cue) in enumerate(pieces):
            if cancel and cancel():
                raise InterruptedError()
            cue += clip.start
            target = project.snap(cue - pocket, division) + pocket
            shift = round((target - cue) * min(1.0, strength))
            if not shift:
                continue
            if abs(shift) > limit:
                plan.over_limit += 1
                continue
            start, end = clip.start + a + shift, clip.start + b + shift
            before = clip.start + pieces[i - 1][1] + shifts[i - 1] if i else 0
            after = clip.start + pieces[i + 1][0] if i + 1 < len(pieces) else float("inf")
            if (start < before or end > after or (span is not None and (start < span[0] or end > span[1]))
                    or any(other.start < end and start < other.end for other in occupied)):
                plan.protected += 1
                continue
            shifts[i] = shift
            plan.moves.append(AlignmentMove(clip.name, clip.start + a, shift, cue))
        if not any(shifts):
            continue

        # Adjacent phrases that move together keep their full gap and original clip fades.
        groups = []
        for (a, b, _), shift in zip(pieces, shifts):
            if groups and groups[-1][2] == shift:
                groups[-1] = (groups[-1][0], b, shift)
            else:
                groups.append((a, b, shift))
        # Restore the quiet material between groups except where their moves need room.
        for i in range(1, len(groups)):
            left_a, left_b, left_shift = groups[i - 1]
            right_a, right_b, right_shift = groups[i]
            trim = max(0, left_shift - right_shift)
            cut = (left_b + right_a - trim) // 2
            groups[i - 1] = (left_a, cut, left_shift)
            groups[i] = (cut + trim, right_b, right_shift)
        revised = []
        for a, b, shift in groups:
            fade = min(round(sr * 0.005), (b - a) // 4)
            revised.append(replace(clip, id=uid() if a else clip.id, start=clip.start + a + shift,
                                   src_in=clip.src_in + a, length=b - a, fade_in=fade if a else clip.fade_in,
                                   fade_out=fade if b < clip.length else clip.fade_out))
        index = next(i for i, current in enumerate(plan.clips) if current.id == clip.id)
        plan.clips[index:index + 1] = revised
    return plan


def quantize_phrases(project: Project, track: Track, division=4, strength=0.6, max_ms=120.0, split_first=True):
    """Apply phrase timing directly for non-interactive callers. Return actual shifts in ms."""
    plan = plan_phrase_timing(project, track, division, strength, max_ms, split_first)
    if plan.moves:
        track.clips = plan.clips
        project.invalidate(track)
    return [move.shift * 1000 / project.sr for move in plan.moves]


def change_beat_tempo(project: Project, track: Track, new_bpm: float):
    """Time-stretch the beat clips so the song runs at new_bpm (key stays the same)."""
    ratio = new_bpm / max(project.bpm, 1e-6)
    for c in track.clips:
        seg = project.pool.get(c.file_id)[c.src_in: c.src_in + c.length]
        y = dsp.time_stretch(seg, project.sr, ratio)
        c.file_id = project.pool.add_array(y, f"{c.name}_{new_bpm:.0f}bpm")
        c.src_in, c.length = 0, len(y)
        c.start = int(c.start / ratio)
        c.fade_in = min(c.fade_in, c.length // 2)
        c.fade_out = min(c.fade_out, c.length // 2)
    project.beat_offset_s /= ratio
    project.bpm = float(new_bpm)
    project.invalidate()


def transpose_beat(project: Project, track: Track, semitones: float):
    """Pitch-shift the beat (keeps tempo) and move the project key with it."""
    for c in track.clips:
        seg = project.pool.get(c.file_id)[c.src_in: c.src_in + c.length]
        y = dsp.pitch_shift_general(seg, project.sr, semitones)
        c.file_id = project.pool.add_array(y, f"{c.name}_{semitones:+.0f}st")
        c.src_in, c.length = 0, len(y)
    project.key_root = int(round(project.key_root + semitones)) % 12
    project.invalidate()


def beat_drop(project: Project, beat_tracks, start, end):
    """Cut the beat out for the selected range (vocals keep going) - the classic drop."""
    sr = project.sr
    for t in beat_tracks:
        delete_range(project, [t], start, end)
        for c in t.clips:
            if c.end == start:
                c.fade_out = max(c.fade_out, int(0.01 * sr))
            if c.start == end:
                c.fade_in = max(c.fade_in, int(0.005 * sr))
        project.invalidate(t)
