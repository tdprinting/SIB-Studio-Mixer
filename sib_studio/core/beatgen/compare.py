"""Four-bar, loudness-matched auditions of Auto Producer's actual arrangements."""
from __future__ import annotations

import numpy as np

from .. import analysis
from . import engine, mixing, sounds


MONITORS = {"stereo": "Stereo", "mono": "Mono", "speaker": "Small speaker"}


def section_loop(audio, sr, lo, hi, first):
    """Repeat an exact section from the playhead, including mid-bar resumes."""
    if not 0 <= lo < hi <= len(audio):
        raise ValueError("Choose a section inside the beat.")
    first = lo + (first-lo) % (hi-lo)
    clip = np.concatenate((audio[first:hi], audio[lo:first]))
    if lo == 0 and hi == len(audio):
        # A complete printed loop has already had its ends dressed.
        return clip
    return mixing.smooth_loop(clip, sr, start=(hi-first) % len(clip), release=.005)


def solo_bar(audio, bpm, sr, position=0.):
    """Audition the actual part at the cursor, skipping silent bars and long tails."""
    if audio is None or not len(audio):
        return None
    frames = 240.*sr/bpm
    first = max(0, int(position*sr/frames+1.e-8))
    count = int(np.ceil(len(audio)/frames))
    peak = max(float(np.max(audio)), -float(np.min(audio)))
    if peak < 1.e-5:
        return None
    for offset in range(count):
        bar = (first+offset) % count
        segment = audio[round(bar*frames):round((bar+1)*frames)]
        active = np.flatnonzero(np.max(abs(segment), axis=1) >= .10*peak)
        if not len(active):
            continue
        # A reply can wait several seconds for the lead. Keep a little
        # pre-roll so its initial consonant or string noise comes through.
        start = max(0, active[0]-round(.045*sr))
        clip = segment[start:].copy()
        # Bound the gain once across the take, retaining the difference
        # between a picked verse and a strummed chorus.
        clip *= min(4., .78/peak)
        attack = min(len(clip), max(1, round(.001*sr)))
        release = min(len(clip), max(1, round(.016*sr)))
        clip[:attack] *= np.linspace(0., 1., attack, dtype="f")[:, None]
        clip[-release:] *= np.linspace(1., 0., release, dtype="f")[:, None]
        return clip


def monitor(clips, sr, mode):
    """Check the matched mix in mono or through a limited-band mono speaker.

    Keep the stereo masters untouched. A level or bass loss on a smaller
    system is part of the comparison, so don't normalize each take again.
    """
    if mode == "stereo":
        return clips
    if mode not in MONITORS:
        raise ValueError("Choose a playback monitor.")
    if mode == "speaker":
        from scipy import signal
        sos = np.vstack((signal.butter(3, 190, "highpass", fs=sr, output="sos"),
                         signal.butter(2, min(7800, .44*sr), "lowpass", fs=sr, output="sos")))
    mono = []
    for clip in clips:
        mid = (clip[:, 0] + clip[:, 1]) * .5
        if mode == "speaker":
            # Start the filter on the previous loop's tail, avoiding a
            # spurious kick at frame zero. Never filter in the audio callback.
            _, state = signal.sosfilt(sos, mid[-round(.1*sr):], zi=np.zeros((len(sos), 2)))
            mid = signal.sosfilt(sos, mid, zi=state)[0].astype(np.float32)
        mono.append(mid)
    if mode == "speaker":
        peak = max(float(np.max(np.abs(x))) for x in mono)
        if peak > .89:
            for x in mono:
                x *= .89 / peak
    # The audio thread only reads these frames. Share the two channels.
    return tuple(np.broadcast_to(x[:, None], (len(x), 2)) for x in mono)


def passages(plan):
    """Use the full hook, even if a four-bar teaser appears earlier in the song."""
    choices = {}
    offset = 0
    best = -1
    verses = 0
    first_hook = last_hook = None
    for name, bars, level, parts in engine.sections(plan):
        if name == "Verse":
            verses += 1
        if bars >= 4 and parts:
            section = (name, 4, level, parts)
            if name == "Hook":
                last_hook = offset, section
                if first_hook is None:
                    first_hook = last_hook
                rank = 4*("melody" in parts) + 2*("counter" in parts) + (bars >= 8)
                if rank > best:
                    best = rank
                    choices["Hook"] = offset, section
                    choices.pop("Hook ending", None)
                    if bars >= 8:
                        choices["Hook ending"] = offset+16*(bars-4), section
            elif name in ("Verse", "Loop", "Loop A", "Loop B", "Bridge"):
                choices.setdefault(name, (offset, section))
                if (name == "Verse" and verses == 2 and plan.get("direction") == "switch"
                        and "drums" in parts and "drums" not in plan.get("edited_parts", ())):
                    choices["Beat switch"] = offset, section
        offset += 16*bars
    if last_hook and last_hook != choices["Hook"]:
        choices["Final hook"] = last_hook
    if first_hook and first_hook != choices["Hook"]:
        choices["Opening hook"] = first_hook
    return choices


def shared(plans):
    choices = [passages(p) for p in plans]
    return [k for k in ("Hook", "Hook ending", "Verse", "Beat switch", "Bridge", "Opening hook", "Final hook",
                       "Loop", "Loop B", "Loop A")
            if choices and all(k in options for options in choices)]


def chart(plan, passage):
    start, section = passages(plan)[passage]
    return engine.arrangement.chord_names(plan, engine.sections(plan), start//16, section[1])


def excerpt_plan(plan, region):
    """Keep the song and section clocks for modulation, splices and pre-hook stops."""
    start, section = region
    sections = engine.sections(plan)
    cursor = 0
    for i, (_, bars, _, _) in enumerate(sections):
        end = cursor + bars*16
        if cursor <= start and start + section[1]*16 <= end:
            leads_to_hook = (start+section[1]*16 == end and i+1 < len(sections)
                             and sections[i+1][0] == "Hook")
            clock = dict(start=start, local=(start-cursor)//16, section=i, next_hook=leads_to_hook)
            return dict(plan, length="loop", custom_sections=[section], _audition=clock)
        cursor = end
    raise ValueError("Choose a passage inside one section.")


def render(plans, passage, sr, *, samples=None, mutes=None, progress=None, cancel=None):
    """Play the same four bars from each take, without changing the saved faders.

    Use the full performance's sample choices and section timing. The room
    starts fresh and the loop omits song transitions. A reference kit uses
    its import rate.
    """
    if len(plans) < 2 or len({p["bpm"] for p in plans}) != 1 or passage not in shared(plans):
        raise ValueError("Choose takes with the same tempo and a shared four-bar section.")
    if all(set(engine.PARTS) <= engine.mix_mutes(p, mutes) for p in plans):
        raise ValueError("Unmute an instrument before comparing takes.")
    rate = 44100 if samples is not None else 24000
    sps = 15./plans[0]["bpm"]
    frames = round(64*sps*sr)
    clips = []
    for i, plan in enumerate(plans):
        def update(text, fraction):
            if cancel and cancel():
                raise InterruptedError
            if progress:
                progress(f"{plan['take']} · {text}", (i+fraction)/len(plans))

        update("Preparing the score…", 0.)
        region = passages(plan)[passage]
        raw, events = engine.render_raw(plan, rate, update, samples, region=region)
        excerpt = excerpt_plan(plan, region)
        unit = engine.process_stems(excerpt, raw, events, rate, sps, False, progress=update)
        del raw
        update("Balancing the loop…", .93)
        n = max(map(len, unit.values()))
        fx = mixing.transition_track(excerpt, [region[1]], sps, n, rate)
        # Use the workstation's loop master so release tails wrap to the
        # next downbeat and all three buffers share an exact sample count.
        loop = dict(excerpt, loop_bars=4, custom_sections=None,
                    _audition=dict(excerpt["_audition"], role=region[1][0]))
        y = engine.master_from_processed(loop, unit, fx, rate, sps, mutes=mutes)
        del unit, fx
        out = sounds._fit(sounds._resample(y, rate, sr), frames)
        if not np.isfinite(out).all():
            raise ValueError("A preview produced invalid audio. Try a different instrument.")
        clips.append(out)
        update("Matching playback levels…", .98)
    if not any(np.max(np.abs(clip)) > .001 for clip in clips):
        raise ValueError("These parts are silent here. Try a different section or unmute an instrument.")
    return analysis.match_preview_levels(clips, sr)
