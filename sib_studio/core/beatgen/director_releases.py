"""Give the last beat of a bar to a different player, on the written clock."""
from __future__ import annotations

from collections import Counter
import re

from . import director_rhythm, director_score, drums

_SCRATCH = r"(?:dj|record|turntable|vinyl) (?:scratch(?:es|ing)?|cuts?|chirps?)"
_FOUR = r"(?:beat (?:4|four)|(?:the )?(?:last|fourth|4th) beat)"


def _requests(text):
    """The record effect always needs an affirmative request."""
    text = " ".join((text or "").casefold().replace("-", " ").split())
    no = r"\b(?:no|not|don't|don’t|dont|do not|without|skip|avoid|remove|never)(?: use| add| play| any| the| a| more| extra){0,4} "
    if re.search(no+r"(?:bass (?:rests?|cuts?|gaps?)|drops?|dropouts?|cuts?|beat four rests?|"
                     r"stops?|breaks?|gaps?|pauses?|cut|drop|release)\b|"
                     r"\b(?:continuous|unbroken|constant|nonstop|uninterrupted) (?:bass|808s?|drums?|beat)\b|"
                     r"\b(?:bass|808s?) (?:all the way )?through(?:out)?\b", text):
        return "through"
    if (re.search(r"\b"+_SCRATCH+r"\b", text) and
            not re.search(no+r"(?:"+_SCRATCH+r"|scratch(?:es|ing)?|effects?|fx)\b|\bdry mix\b", text)):
        return "scratch"
    if re.search(r"\b(?:cut|drop|rest|release|stop|leave out) (?:the )?(?:low end|bass|808s?) "
                 r"(?:for |on |at )?"+_FOUR+r"\b|\b(?:bass|808s?) (?:rests?|stops?|drops? out) on "+_FOUR+r"\b", text):
        return "bass"
    if re.search(r"\b(?:drop|cut|stop) (?:the )?(?:band|music) (?:on |at )?"+_FOUR+r"\b", text):
        return "kit"


def _suggest(study, sections):
    """Use only a recurring gesture in a like section of an unpinned study."""
    roles = ("Intro", "Verse", "Hook", "Bridge", "Outro")
    votes, visits = Counter(), Counter()
    key = dict(study["releases"])
    for offset, width, kind, _ in study["shape"]["sections"]:
        role = roles[kind]
        for j in range(width):
            visits[role, j % 4] += 1
            if offset+j in key:
                votes[role, j % 4] += 1
    offset = 0
    for role, width, *_ in sections:
        # At most one quarter-note release per four bars in a new form.
        slot = max(range(4), key=lambda j: votes[role, j])
        if (role in ("Verse", "Hook") and votes[role, slot] >= 2 and
                votes[role, slot] >= .6*visits[role, slot]):
            for b in range(offset+slot, offset+width-1, 4):
                yield b, "bass"
        offset += width


def write(plan, sections, source, ask, *, pinned):
    """A studied bass release never forces a scratch or changes an explicit groove."""
    d = plan["director"]
    rows = d.get("parts")
    if (not rows or pinned or ask.get("through") or ask.get("keep") or not director_rhythm._enabled(plan)
            or (plan.get("design") or {}).get("manual_comp")):
        return
    request = _requests(plan.get("idea"))
    if request == "through" or not (request or source and source.get("releases")):
        return
    kit = d.get("drum_brief", {})
    if not request and ("feet" in kit or "push" in kit or
                        re.search(r"\b(?:long|sustained|held|sliding) (?:808s?|sub|bass)\b",
                                  plan.get("idea") or "", re.I)):
        return
    if request in ("bass", "kit"):
        candidates = {i: request for i in range(len(rows)-1)}
    elif source and source.get("releases"):
        candidates = dict(source["releases"] if d.get("form") else _suggest(source, sections))
    else:
        candidates = {}
    selected = {}
    after = 0
    for role, size, energy, parts in sections:
        start, after = after, after+size
        if role not in ("Hook", "Verse", "Bridge") or "drums" not in parts:
            continue
        viable = [i for i in range(start, min(after, len(rows)-1))
                  if rows[i][0] not in (director_score.REST, director_score.COUNT_IN)
                  and rows[i][-1] == 16 and rows[i][1]]
        for i in viable:
            if i in candidates:
                selected[i] = candidates[i]
        if request == "scratch" and role == "Hook":
            for a in range(start, after, 4):
                choices = [i for i in viable if a <= i < a+4]
                if not choices:
                    continue
                measured = [i for i in choices if selected.get(i) == "hand"]
                b = measured[0] if measured else next((i for i in reversed(choices) if i in selected), choices[-1])
                selected[b] = "scratch"
    if selected:
        from .reference_releases import MAX
        # Choose the requested scratch on its original backbeat first. Only
        # inferred stops can give way to a measured hold or pickup.
        if source and d.get("form") and request not in ("bass", "kit"):
            for i in source.get("ring_through", ()):
                if selected.get(i) in ("hand", "kit"):
                    selected[i] = "bass"
        d["releases"] = [[i, kind] for i, kind in sorted(selected.items())[:MAX]]


def active(plan, part, *, printing=False):
    d = director_score.read(plan)
    audition = plan.get("_audition") or {}
    design = plan.get("design") or {}
    if (not d.get("releases") or d.get("preserve") or part in plan.get("edited_parts", ())
            or plan.get("custom_sections") and not audition.get("generated_form")
            or plan.get("vocal_hook") or plan.get("instrument_clip") or plan.get("vocal_fit")
            or plan.get("reference") or plan.get("sketch") or plan.get("songbook")
            or design.get("section_parts") or design.get("omit_parts") or design.get("omit_hits")
            or design.get("manual_comp") or plan.get("density") == "original"
            or plan.get("direction") == "switch" or plan["style"] not in director_rhythm._STYLES):
        return {}
    if part in ("melody", "counter") and (plan.get("guitar") or {}).get("solo") == "on":
        return {}
    if printing and not audition:
        from . import engine
        if not director_score.cues(plan, engine.sections(plan)):
            return {}
    found = {i: mode for i, mode in d["releases"] if mode != "bass" or part in ("bass", "drums")}
    if edits := design.get("player_edits"):
        visits = Counter()
        start = 0
        for role, size in d["layout"]:
            if f"{role}/{visits[role]}" in edits:
                for i in range(start, start+size):
                    found.pop(i, None)
            start += size
            visits[role] += 1
    return found


def kit(plan, hits):
    """Leave the drummer's hands on 2 and 4. Never add a missing stroke."""
    gaps = active(plan, "drums")
    settings = plan.get("rhythm") or {}
    if not gaps:
        return
    fixed = (settings.get("fills") not in (None, "auto") or plan["design"].get("hat_request"))
    result = []
    for t, k, v in hits:
        bar, _, step = drums._slot(t, k)
        mode = gaps.get(bar)
        if mode and step >= 12:
            if k == "kick":
                continue
            if mode in ("hand", "scratch") and not fixed and k not in director_score._HAND:
                continue
        result.append((t, k, v))
    hits[:] = result


def players(plan, out):
    """End the written note at the stop, including a tied 808 from the previous bar."""
    from bisect import bisect_right
    from .director_moves import _cut
    swing = drums.swing_for(plan)
    for part in ("bass", "chords", "melody", "counter"):
        gaps = active(plan, part)
        line = out[part]
        if not gaps or getattr(line, "solos", ()):
            continue
        ends = [16*(i+1) for i in gaps]
        keep = []
        for note in line:
            t, length, pitch, velocity, *tail = note
            start = drums.apply_swing(t, swing) if part == "bass" else t
            idx = bisect_right(ends, start)
            if idx < len(ends) and start+length > ends[idx]-4:
                remaining = round(ends[idx]-4-start, 4)
                if remaining < .12:
                    continue
                if part == "bass" and tail:
                    tail = [None]
                note = (t, remaining, pitch, velocity, *tail)
            keep.append(note)
        _cut(line, keep)

def audition(plan, bars):
    """Choose the instrument that actually played before the reply."""
    d = plan["director"]
    for step in d.get("releases", ()):
        i, kind = step
        if kind != "scratch" or i >= len(bars):
            continue
        if not bars[i]["chords"]:
            step[1] = "scratch-lead" if bars[i]["melody"] else "hand"
    d.pop("return_cuts", None)
    if slots := _intro_marks(plan, bars):
        d["intro_cuts"] = slots
        # Only a written return of the same exposed gesture qualifies.
        # A study can mark a return but can never request this effect.
        if d.get("recall"):
            bridges = {i for i, name in enumerate(role for role, n in d["layout"] for _ in range(n))
                       if name == "Bridge"}
            cuts = []
            for i in d["recall"]:
                if i not in bridges:
                    continue
                for j, at in enumerate(_intro_marks(plan, bars, i)):
                    if j < len(slots) and at == slots[j] and i+j in bridges:
                        cuts.append([i+j, at])
            if cuts:
                d["return_cuts"] = cuts
    else:
        d.pop("intro_cuts", None)


def _scratch(source, sr, duration, variation):
    """Play a short piece of this bar back and forth under a moving fader."""
    import numpy as np
    from scipy import signal

    if duration < 48 or len(source) < duration or not np.any(source):
        return
    # Find a local attack. Keep enough samples on both sides for the needle.
    stride = max(1, round(sr*.005))
    peaks = np.maximum.reduceat(np.abs(source).max(axis=1), np.arange(0, len(source), stride))
    level = float(peaks.max())
    if level < 1.e-5:
        return
    at = max(0, min((int(np.argmax(peaks > level*.42))-1)*stride, len(source)-duration))
    sample = source[at:at+duration].astype(np.float32)
    # The filter before the changing read speed keeps the high partials below Nyquist.
    limit = min(6300, .20*sr)
    if limit < 500:
        return
    sos = signal.butter(2, (220., limit), "bandpass", fs=sr, output="sos")
    sample = signal.sosfilt(sos, sample, axis=0)
    x = np.linspace(0., 1., duration, endpoint=False)
    if variation % 2:
        turns, depths = (0, .29, .5, .77, 1), (0, .24, .01, .26, .03)
        gate = np.interp(x, (0, .04, .21, .28, .34, .39, .46, .52, .59, .73, .77, .82, .97, 1),
                         (0, 1, .81, 0, 0, .82, .78, .25, 1, .9, 0, .90, .65, 0))
    else:
        turns, depths = (0, .48, 1), (0, .52, .04)
        gate = np.interp(x, (0, .07, .36, .47, .53, .66, .95, 1), (0, .93, 1, 0, 0, .95, .60, 0))
    # The push accelerates earlier than the drag. Use a normalized
    # integral of u*(1-u)^2 so the needle stops at each reversal.
    j = np.searchsorted(turns, x, side="right")-1
    u = (x-np.take(turns, j))/np.take(np.diff(turns), j)
    forward = j % 2 == 0
    t = np.where(forward, u, 1.-u)
    curve = t*t*(6.-8.*t+3.*t*t)
    pos = (np.take(depths, j)+np.take(np.diff(depths), j)*np.where(forward, curve, 1.-curve))*duration
    out = np.column_stack([np.interp(pos, np.arange(duration), channel) for channel in sample.T])
    gate[-1] = 0.  # The next frame may be another track or a hard stop.
    out *= gate[:, None]
    peak = float(np.max(np.abs(out)))
    if peak < level*.025:
        return
    return (np.tanh(out*(1.25/peak))*level*.83).astype(np.float32)


def _intro_reply(track, sr, frames, step, variant):
    """Cut a short loop from the player already heard on this bar.

    A forward cut settles behind each returning eighth note.
    Only the last answer slows to a stop. Never read a
    neighboring bar, even on a one-bar audition.
    """
    import numpy as np
    from scipy import signal

    cell = frames/16
    start = round(cell*step)
    duration = round(cell*1.6)
    if start+3*duration >= len(track) or duration < 48 or sr < 8000:
        return
    sample = track[start:start+round(cell*2)].copy()
    peak = float(np.max(np.abs(sample)))
    if peak < 1.e-5:
        return
    sos = signal.butter(2, (1180., min(2350., .23*sr)), "bandpass", fs=sr, output="sos")
    body = signal.sosfilt(sos, sample, axis=0)
    if np.max(np.abs(body)) < peak*.03:
        return
    window = round(.008*sr)
    groups = np.maximum.reduceat(np.abs(body).max(axis=1), np.arange(0, len(body), window))
    contact = max(0, min((int(np.argmax(groups > groups.max()*.34))-1)*window, len(body)-duration))
    syllable = body[contact:contact+duration]
    # Start and end on a closed fader. Let the next cut in a hair slower.
    x = np.linspace(0., 1., duration, endpoint=False)
    gate = np.interp(x, (0., .05, .29, .83, .99), (0., 1., .86, .2, 0.))
    grid = np.arange(duration)
    for j, slot in enumerate((2, 4, 6, 8, 10, 12)):
        if slot < step+1.85:
            continue
        read = (1.-(1.-x)**1.01)*(.995-.004*(j % 3))*duration
        stroke = np.column_stack([np.interp(read, grid, stem) for stem in syllable.T])
        gain = 1.17*(.54, .46, .41, .38, .33, .29)[j]
        a = round(cell*slot)
        if a+duration <= len(track):
            track[a:a+duration] += stroke*(gate*gain)[:, None]
    tail = round(1.83*cell)
    reply = _scratch(sample, sr, tail, variant)
    if reply is not None:
        track[-tail:] += reply*.41


def _intro_marks(plan, bars, start=0):
    d = plan["director"]
    if (not d.get("prelude") or not any(k.startswith("scratch") for _, k in d.get("releases", ()))
            or d.get("signature") != "brass" or d["layout"][0][0] != "Intro"):
        return
    slots = []
    limit = 2 if start else min(4, d["layout"][0][1])
    for i, bar in enumerate(bars[start:start+limit], start):
        if (any(bar[p] for p in ("bass", "chords", "counter", "drums")) or len(bar["melody"]) != 1
                or d["parts"][i][-1] != 16):
            break
        t, duration, _, *_ = bar["melody"][0]
        if not 0 <= t-i*16 <= 4 or duration > 2.4:
            break
        slots.append(round(t-i*16))
    return slots


def release(plan, sr, part, audio, *, consume):
    """Short fader tapers suppress sustained keys, 808 tails and old delay taps."""
    if part not in ("bass", "chords", "melody", "counter"):
        return audio
    gaps = active(plan, part, printing=True)
    if not gaps:
        return audio
    import numpy as np
    start = int((plan.get("_audition") or {}).get("start", 0)//16)
    frames = sr*240./plan["bpm"]
    width = max(2, round(sr*(.022 if part == "bass" else .014)))
    out = audio
    d = director_score.read(plan)
    slots = d.get("intro_cuts")
    if (part == "melody" and slots and (start < len(slots) or d.get("return_cuts"))
            and any(mode.startswith("scratch") for mode in gaps.values())
            and not plan.get("design", {}).get("player_edits")):
        for i, slot in [*enumerate(slots), *d.get("return_cuts", ())]:
            if i < start:
                continue
            a, b = (round((i-start+j)*frames) for j in (0, 1))
            if b <= len(out):
                if out is audio and not (consume and audio.flags.writeable):
                    out = audio.copy()
                _intro_reply(out[a:b], sr, frames, slot, i+int(plan["seed"]))
    count = 0
    for i, mode in gaps.items():
        scratch = (mode == "scratch" and part == "chords" or mode == "scratch-lead" and part == "melody")
        count += int(scratch)
        if i < start:
            continue
        a, b, c = [round((i-start+x)*frames) for x in (0, .75, 1)]
        if b >= len(out) or b-a <= width or c-b < 3*width:
            continue
        if out is audio and not (consume and audio.flags.writeable):
            out = audio.copy()
        ramp = np.linspace(1, 0, width, dtype=np.float32)[:, None]
        out[b-width:b] *= ramp
        out[b:c-width] = 0.
        if c-width < len(out):
            out[c-width:c] *= 1.-ramp[:len(out[c-width:c])]
        if scratch:
            # Leave the backbeat to the drummer. Answer in the last eighth.
            n = round(frames*.119)
            if c-width > len(out):
                continue
            answer = _scratch(out[a:b-width], sr, n, count+int(plan["seed"]))
            if answer is not None:
                out[c-width-n:c-width] += answer
    return out
