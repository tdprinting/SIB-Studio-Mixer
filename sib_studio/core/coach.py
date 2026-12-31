"""Take Coach: scores each vocal take and explains how to make the next one better.

Looks at what engineers listen for when picking takes: level and clipping, background noise,
timing against the beat grid, pitch steadiness (for sung parts), pops, harsh esses,
breath count and how even the performance is.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from . import dsp, analysis
from .pitch import detect_pitch, melodic_score
from .breath import detect_breaths


def analyze_take(x, sr, bpm=None, beat_offset_s=0.0, a4=440.0, abs_start=0):
    x = dsp.as2d(x)
    dur = len(x) / sr
    out = dict(duration_s=dur)
    tips = []
    score = 100.0
    if dur < 0.5:
        return dict(score=0, rated=False, metrics=out, tips=["Select at least half a second for a score. You can still audition this take."])
    peak = float(np.max(np.abs(x)))
    out["peak_db"] = float(dsp.lin_to_db(peak))
    if peak <= 1e-5:
        return dict(score=0, rated=False, metrics=out, tips=["No audible input. Check the mic and input level."])
    mono = x.mean(axis=1)
    clipped = int(np.sum(np.abs(x) >= 0.995))
    out["clipped_samples"] = clipped
    if clipped > max(3, len(x) * 1e-5):
        pen = min(30, 10 + clipped / len(x) * 1e5)
        score -= pen
        tips.append(f"Clipping ({clipped} samples) - turn the mic gain down 3-6 dB or step back from the mic.")
    elif out["peak_db"] < -20:
        score -= 8
        tips.append("Recorded quietly - raise the input gain so peaks land around -12 dBFS.")
    lv = dsp.block_level_db(mono, 1024, "rms")
    act = lv[lv > np.percentile(lv, 30)] if len(lv) > 10 else lv
    floor = float(np.percentile(lv, 5)) if len(lv) else -90
    speech = float(np.percentile(act, 90)) if len(act) else -20
    snr = speech - floor
    out.update(noise_floor_db=floor, snr_db=snr, lufs=analysis.integrated_lufs(x, sr))
    if snr < 35:
        score -= min(20, (35 - snr) * 0.8)
        tips.append(f"Background noise is high (only {snr:.0f} dB under your voice) - kill fans/AC, use a closer mic position.")
    dyn = float(np.percentile(act, 95) - np.percentile(act, 20)) if len(act) else 0
    out["dynamics_db"] = dyn
    if dyn > 24:
        score -= 6
        tips.append("Volume jumps a lot between words - keep a steady distance from the mic.")
    # timing against the grid
    env, fps = analysis.onset_envelope(x, sr)
    if bpm and len(env) > fps:
        thr = np.percentile(env, 90)
        peaks = [i for i in range(1, len(env) - 1) if env[i] > thr and env[i] >= env[i - 1] and env[i] >= env[i + 1]]
        if len(peaks) >= 4:
            times = np.array(peaks) / fps + abs_start / sr
            step = 60.0 / bpm / 4
            ph = ((times - beat_offset_s) / step) % 1.0
            dev = np.minimum(ph, 1 - ph) * step * 1000
            out["timing_ms"] = float(np.median(dev))
            out["syllables_per_sec"] = len(peaks) / dur
            if out["timing_ms"] > 28:
                score -= min(18, (out["timing_ms"] - 28) * 0.6)
                tips.append(f"Timing drifts ~{out['timing_ms']:.0f} ms off the beat - try recording this part in shorter punches, "
                            "or use Vocal > Quantize phrases to the beat.")
    # pitch
    tr = detect_pitch(x[: sr * 120], sr)
    mel = melodic_score(tr, a4)
    out["melodic"] = mel
    m = tr.midi(a4)
    v = ~np.isnan(m)
    if v.sum() > 20:
        drift = float(np.mean(np.abs(m[v] - np.round(m[v]))) * 100)
        out["pitch_drift_cents"] = drift
        if mel > 0.5 and drift > 22:
            score -= min(15, (drift - 22) * 0.5)
            tips.append(f"Sung notes wander ~{drift:.0f} cents - SIB Tune will fix it, but a tighter take sounds more natural.")
    # pops & esses
    low = dsp.lowpass(x, sr, 120, order=4).mean(axis=1)
    lv_low = dsp.block_level_db(low, 512, "peak")
    lv_all = dsp.block_level_db(mono, 512, "peak")
    pops = int(np.sum((lv_low - lv_all > -3) & (lv_low > speech - 6)))
    out["pops"] = pops
    if pops > dur / 6:
        score -= 6
        tips.append("Lots of P/B pops - use a pop filter or angle the mic slightly off-axis.")
    hi = dsp.highpass(x, sr, 5500, order=4).mean(axis=1)
    sib = float(np.percentile(dsp.block_level_db(hi, 512, "peak"), 98) - speech)
    out["sibilance_db"] = sib
    if sib > -2:
        score -= 5
        tips.append("Esses are sharp - the De-Esser will handle it; for the next take, turn slightly off the mic on S words.")
    br = detect_breaths(x, sr, 0.5, track=tr)
    out["breaths"] = len(br)
    out["breaths_per_min"] = len(br) / (dur / 60)
    if out["breaths_per_min"] > 18:
        tips.append("Loud breathing between bars - Breath Control will tame it; plan breath spots in your lyrics.")
    if not tips:
        tips.append("Clean, steady take.")
    out["score"] = float(np.clip(score, 0, 100))
    return dict(score=out["score"], rated=True, metrics=out, tips=tips)


def rank_takes(project, track, cancel=None, span=None):
    """Rank source takes over the same phrase when a timeline range is given."""
    res = []
    takes = [replace(c) for c in track.clips if not c.is_comp and c.length > 0
             and (span is None or c.start <= span[0] < span[1] <= c.end)]
    sr, bpm, beat_offset, a4 = project.sr, project.bpm, project.beat_offset_s, project.a4
    for c in takes:
        if cancel and cancel():
            raise InterruptedError()
        a = phrase_audio(project, c, span) if span is not None else project.render_clip(c)
        rep = analyze_take(a, sr, bpm, beat_offset, a4, span[0] if span is not None else c.start)
        res.append((c, rep))
    res.sort(key=lambda r: (not r[1]["rated"], -r[1]["score"]))
    return res


def overlapping(c1, c2):
    return c1.start < c2.end and c2.start < c1.end


def shared_phrase(a, b, selection=None):
    """Use the selected range when both takes cover it, or their shared time."""
    if a is None or b is None or a.id == b.id:
        return None
    first, last = max(0, a.start, b.start), min(a.end, b.end)
    if selection is not None:
        start, end = selection
        return selection if first <= start < end <= last else None
    return (first, last) if first < last else None


def _phrase_slice(clip, span):
    start, end = span
    if not clip.start <= start < end <= clip.end:
        raise ValueError("The take no longer covers this phrase.")
    touches_fade = start - clip.start < clip.fade_in or clip.end - end < clip.fade_out
    piece = replace(clip, start=start, length=end - start, src_in=clip.src_in + start - clip.start,
                    fade_in=0, fade_out=0)
    return piece, touches_fade


def phrase_audio(project, clip, span):
    piece, touches_fade = _phrase_slice(clip, span)
    if not touches_fade:
        return project.render_clip(piece)
    start = piece.start - clip.start
    return project.render_clip(clip)[start:start + piece.length].copy()


def compare_audio(project, takes, span, cancel=None):
    """Prepare two same-length dry excerpts with shared loudness and peak headroom."""
    def preview(clip):
        audio = phrase_audio(project, clip, span)
        fade = min(round(project.sr * 0.004), len(audio) // 4)
        return dsp.apply_fade(audio, fade, fade, "linear") if fade else audio

    audio = []
    for clip in takes:
        if cancel and cancel():
            raise InterruptedError()
        audio.append(preview(clip))
    return analysis.match_preview_levels(audio, project.sr)


def make_phrase_comp(project, clip, span):
    """Make an editable top-layer reference, retaining any pre-existing source fade."""
    from .project import uid
    piece, touches_fade = _phrase_slice(clip, span)
    piece.id = uid()
    piece.name = f"Comp · {clip.name}"
    piece.is_comp = True
    piece.muted = False
    fade = min(round(project.sr * 0.005), piece.length // 4)
    piece.fade_in = piece.fade_out = fade
    if touches_fade:
        # A fractional source fade cannot be represented by a clip's two edge lengths.
        piece.file_id = project.pool.add_array(phrase_audio(project, clip, span), piece.name)
        piece.src_in = 0
        piece.gain_db = 0.0
    return piece


def auto_comp_takes(project, track, min_gap_ms=260.0, cancel=None, *, before_apply=None):
    """Automatically comp overlapping vocal takes phrase-by-phrase using Take Coach scoring.

    Leaves all original source takes intact underneath and returns
    dict(clips=[new comp clips], phrases=[(start, end, best_clip_name, best_score)], summary=str).
    """
    from .vocal_edit import detect_phrases

    sources = [c for c in track.clips if not c.is_comp and not c.muted and c.length > 0]
    if len(sources) < 2:
        return dict(clips=[], phrases=[], summary="Need at least 2 overlapping takes on this track to auto-comp.")

    sr = project.sr
    start = min(c.start for c in sources)
    end = max(c.end for c in sources)
    if end - start < int(sr * 0.6):
        return dict(clips=[], phrases=[], summary="Takes are too short to auto-comp.")

    # Build combined envelope of all source takes to locate phrase boundaries
    mix = np.zeros((end - start, 2), np.float32)
    for c in sources:
        if cancel and cancel():
            raise InterruptedError()
        a = project.render_clip(c)
        s0 = c.start - start
        mix[s0:s0 + len(a)] += a / max(len(sources), 1)

    raw_phrases = detect_phrases(mix, sr, threshold_db=-42.0, min_silence_ms=min_gap_ms,
                                 min_phrase_ms=450.0, pad_ms=35.0)
    spans = [(start + a, start + b) for a, b in raw_phrases if (b - a) >= int(sr * 0.55)]

    # Fallback: if the vocal is one continuous pass with no silence gaps, slice into 2-bar blocks
    if not spans:
        step = int(max(sr * 1.5, round(project.samples_per_beat() * project.time_sig * 2)))
        pos = start
        while pos + int(sr * 0.6) < end:
            nxt = min(end, pos + step)
            spans.append((pos, nxt))
            pos = nxt

    bpm, beat_offset, a4 = project.bpm, project.beat_offset_s, project.a4
    chosen_clips = []
    report_phrases = []
    for sp0, sp1 in spans:
        if cancel and cancel():
            raise InterruptedError()
        covering = [c for c in sources if c.start <= sp0 and sp1 <= c.end]
        if len(covering) < 2:
            continue
        best_c, best_score = None, -1.0
        for c in covering:
            if cancel and cancel():
                raise InterruptedError()
            a = phrase_audio(project, c, (sp0, sp1))
            rep = analyze_take(a, sr, bpm, beat_offset, a4, sp0)
            sc = float(rep["score"]) if rep.get("rated") else -1.0
            if sc > best_score:
                best_score, best_c = sc, c
        if best_c is not None and best_score >= 0:
            comp = make_phrase_comp(project, best_c, (sp0, sp1))
            chosen_clips.append(comp)
            report_phrases.append((sp0, sp1, best_c.name, best_score))

    if not chosen_clips:
        return dict(clips=[], phrases=[], summary="No shared phrases covered by 2+ takes were found.")

    # A previous comp can cover an unscored verse or extend past the new
    # phrase. Leave those clips underneath so their uncovered audio survives.
    if before_apply is not None:
        before_apply()
    track.clips = [c for c in track.clips if not c.is_comp or c.muted or not any(
        chosen.start <= c.start and c.end <= chosen.end for chosen in chosen_clips)] + chosen_clips
    project.invalidate(track)
    project.dirty = True
    avg = sum(p[3] for p in report_phrases) / len(report_phrases)
    summary = f"Auto-comped {len(chosen_clips)} phrase{'s' if len(chosen_clips) != 1 else ''} (avg score {avg:.0f}/100)"
    return dict(clips=chosen_clips, phrases=report_phrases, summary=summary)
