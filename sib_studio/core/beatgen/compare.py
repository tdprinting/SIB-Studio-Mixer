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
    verses = hooks = lifts = 0
    sections = engine.sections(plan)
    hook_count = sum(name == "Hook" for name, *_ in sections)
    rests = engine.arrangement.kit_rests(plan, sections)
    for name, bars, level, parts in sections:
        # A short pickup or a silent section still takes its own visit number.
        verses += name == "Verse"
        hooks += name == "Hook"
        lifts += name == "Pre-Hook"
        if bars >= 4 and parts:
            section = (name, 4, level, parts)
            if name == "Hook":
                # The editor still targets the fullest hook. A breakdown or
                # teaser can also be compared by its position in the song.
                if hook_count > 1:
                    label = "Opening hook" if hooks == 1 else "Final hook" if hooks == hook_count else f"Hook {hooks}"
                    choices[label] = offset, section
                    if bars >= 8:
                        choices[label+" ending"] = offset+16*(bars-4), section
                rank = 4*("melody" in parts) + 2*("counter" in parts) + (bars >= 8)
                design = plan.get("design") or {}
                if (design.get("section_parts") or design.get("section_lengths")) and not plan.get("custom_sections"):
                    # Keep the editor and auditions on a full-length hook.
                    # Prefer the complete band over a requested breakdown.
                    # A counted four-bar chorus can be the only full band
                    # performance. Don't open a long, drumless breakdown in
                    # its place. An uncounted teaser still defers to eight bars.
                    if design.get("section_lengths"):
                        rank += 8*(bars >= 8) + 16*len(parts) + 8*("drums" in parts)
                    else:
                        rank += 64*(bars >= 8) + 8*len(parts)
                    if rests and "drums" in parts:
                        # Prefer an unrestricted hook for the shared drum grid.
                        muted = rests[offset//16]
                        rank -= 4*("kick" in muted) + min(3, len(muted))
                if rank > best:
                    best = rank
                    choices["Hook"] = offset, section
                    choices.pop("Hook ending", None)
                    if bars >= 8:
                        choices["Hook ending"] = offset+16*(bars-4), section
            elif name in ("Intro", "Loop", "Loop A", "Loop B", "Bridge", "Pre-Hook", "Outro"):
                label = f"Pre-Hook {lifts}" if name == "Pre-Hook" and lifts > 1 else name
                choices.setdefault(label, (offset, section))
                if name in ("Intro", "Bridge", "Pre-Hook", "Outro") and bars >= 8:
                    choices.setdefault(label+" ending", (offset+16*(bars-4), section))
            elif name == "Verse" and verses <= 3:
                label = "Verse" if verses == 1 else f"Verse {verses}"
                switched = (verses == 2 and plan.get("direction") == "switch"
                            and "drums" in parts and "drums" not in plan.get("edited_parts", ()))
                choices["Beat switch" if switched else label] = offset, section
                # Compare the reply as well as the opening line. Eight-bar
                # verses already end on that reply, so offer it only once.
                middle = bars >= 12 or switched and bars >= 8 and engine.beat_switch.span(plan)
                if middle:
                    choices[label+" · bars 5–8"] = offset+64, section
                if bars >= 12 or bars == 8 and not middle:
                    choices[label+" ending"] = offset+16*(bars-4), section
        offset += 16*bars
    return choices


def shared(plans):
    choices = [passages(p) for p in plans]
    result = []
    heard = set()
    for label in ("Hook", "Hook ending", "Verse", "Verse · bars 5–8", "Verse ending",
                  "Beat switch", "Verse 2", "Verse 2 · bars 5–8", "Verse 2 ending",
                  "Verse 3", "Verse 3 · bars 5–8", "Verse 3 ending", "Bridge", "Bridge ending",
                  "Intro", "Intro ending", "Opening hook", "Opening hook ending",
                  "Pre-Hook", "Pre-Hook ending", "Pre-Hook 2", "Pre-Hook 2 ending",
                  "Pre-Hook 3", "Pre-Hook 3 ending", "Hook 2", "Hook 2 ending",
                  "Hook 3", "Hook 3 ending", "Final hook", "Final hook ending",
                  "Outro", "Outro ending", "Loop", "Loop B", "Loop A"):
        if choices and all(label in options for options in choices):
            # A final hook can be the main hook in one take but a different
            # passage in another. Only remove a duplicate across the whole set.
            starts = tuple(options[label][0] for options in choices)
            if starts not in heard:
                result.append(label)
                heard.add(starts)
    return result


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
            # The temporary excerpt below is not an arrangement edit.
            # Keep the same automatic player and mix decisions in previews.
            if not plan.get("custom_sections"):
                clock["generated_form"] = True
                if "handoffs" in (plan.get("director") or {}):
                    from . import director_score
                    clock["handoff_form"] = bool(director_score.cues(plan, sections))
            fx = plan.get("effect") or {}
            if fx.get("placement", "all") != "all":
                clock["effect_spans"] = engine.motion.spans(fx, sections)
            if leads_to_hook:
                clock["drop_steps"] = engine.studio_depth.breaks(plan, sections)[i]
            if (section[0] in ("Intro", "Bridge", "Outro")
                    and (plan.get("design") or {}).get("smooth_sweeps") == 1
                    and plan.get("length") not in ("loop", "loop8")):
                clock.update(sweep_bars=bars, after=sections[i+1][0] if i+1 < len(sections) else None)
            # A four-bar bridge excerpt has no hook of its own to establish
            # the handover. Carry that decision from the full arrangement.
            if section[0] == "Bridge" and engine.production_mix.bridge_lead(plan):
                clock["bridge_lead"] = True
            if plan.get("directions"):
                from . import director_moves
                if not director_moves.active(plan, sections):
                    plan = dict(plan, _skip_directions=True)
            return dict(plan, length="loop", custom_sections=[section], _audition=clock)
        cursor = end
    raise ValueError("Choose a passage inside one section.")


def runs(sections):
    """Up to four bars per phrase, including short stops and pickups.

    When a section ends with a partial phrase, the last window ends on
    that boundary. Never audition it with the following part's players.
    """
    first = 0
    result = {}
    for role, size, energy, parts in sections:
        if size > 0 and parts:
            count = min(4, size)
            for at in range(0, size, 4):
                i = first + min(at, size-count)
                label = f"{role} · {i+1}" + (f"–{i+count}" if count > 1 else "")
                result[label] = 16*i, (role, count, energy, parts)
        first += size
    return result


def _region_at(plan, bar):
    """Four bars around an edit without borrowing the next section's players."""
    offset = 0
    for role, size, level, parts in engine.sections(plan):
        if offset <= bar < offset+size:
            count = min(4, size)
            start = offset+min(size-count, ((bar-offset)//4)*4)
            return start*16, (role, count, level, parts)
        offset += size
    raise ValueError("Choose a bar inside the current arrangement.")


def render(plans, passage, sr, *, samples=None, mutes=None, progress=None, cancel=None, moves=None):
    """Play the same phrase from each take, without changing the saved faders.

    Use the full performance's sample choices, section timing and filter
    movement. The room starts fresh and the loop omits neighboring sections'
    risers. A reference kit uses its import rate.
    """
    directed = type(passage) is int
    if (len(plans) < (1 if directed else 2) or len({p["bpm"] for p in plans}) != 1
            or not directed and passage not in shared(plans)):
        raise ValueError("Choose takes with the same tempo and a shared four-bar section.")
    if all(set(engine.PARTS) <= engine.mix_mutes(p, mutes) for p in plans):
        raise ValueError("Unmute an instrument before comparing takes.")
    rate = 44100 if samples is not None else 24000
    sps = 15./plans[0]["bpm"]
    count = _region_at(plans[0], passage)[1][1] if directed else 4
    frames = round(16*count*sps*sr)
    clips = []
    for i, plan in enumerate(plans):
        def update(text, fraction):
            if cancel and cancel():
                raise InterruptedError
            if progress:
                progress(f"{plan.get('take') or 'Take '+str(i+1)} · {text}", (i+fraction)/len(plans))

        update("Preparing the score…", 0.)
        region = _region_at(plan, passage) if directed else passages(plan)[passage]
        if region[1][1] != count:
            raise ValueError("Choose passages of equal length.")
        raw, events = engine.render_raw(plan, rate, update, samples, region=region)
        excerpt = excerpt_plan(plan, region)
        unit = engine.process_stems(excerpt, raw, events, rate, sps, False, progress=update)
        del raw
        update("Balancing the loop…", .93)
        n = max(map(len, unit.values()))
        fx = mixing.transition_track(excerpt, [region[1]], sps, n, rate)
        # Use the workstation's loop master so release tails wrap to the
        # next downbeat and all three buffers share an exact sample count.
        loop = dict(excerpt, loop_bars=count, custom_sections=None,
                    _audition=dict(excerpt["_audition"], role=region[1][0]))
        rides = [] if moves is not None else None
        y = engine.master_from_processed(loop, unit, fx, rate, sps, mutes=mutes, moves=rides)
        if moves is not None:
            moves.append(rides)
        del unit, fx
        out = sounds._fit(sounds._resample(y, rate, sr), frames)
        if not np.isfinite(out).all():
            raise ValueError("A preview produced invalid audio. Try a different instrument.")
        clips.append(out)
        update("Matching playback levels…", .98)
    if not any(np.max(np.abs(clip)) > .001 for clip in clips):
        raise ValueError("These parts are silent here. Try a different section or unmute an instrument.")
    # Preserve a requested dB difference when auditioning a mix change.
    return clips if directed else analysis.match_preview_levels(clips, sr)
