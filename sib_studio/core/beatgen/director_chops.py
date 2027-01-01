"""Re-cut an instrument the band actually played.

An edit stores only bar numbers and pairs of sixteenth-note positions. The
sampler reads the current, processed player at print time. A mute, new take
or different instrument can never bring back an earlier recording.
"""
from __future__ import annotations

import re

from . import drums

LANES = ("melody", "chords", "counter")
NAMES = ("Clear sample cuts on ", "Chop ", "Pitch drop on ", "Scratch ")
CUES = ("Chop the lead in the last hook", "Pitch drop on the lead in hooks",
        "Scratch the lead in the first hook")


def request(text):
    """Only a separate instruction can opt in on a new song."""
    text = (text or "").lower().replace("’", "'")
    if re.search(r"\b(?:no|not|avoid|skip|without|never|don't|dont|do not)"
                 r"(?: use| add| any| the| a| more){0,4} "
                 r"(?:effects?|fx|chops?|chopped|scratches|scratch|pitch drops?|samples?|cuts?)\b"
                 r"|\bdry mix\b", text):
        return
    cues = []
    for sentence in re.split(r"[,.!?;\n]", text):
        if re.fullmatch(r"(?:chop(?: up)?|scratch|(?:add )?(?:a )?pitch drop on) "
                        r"(?:the )?(?:lead|melody|chords|replies)"
                        r"(?: (?:in|during|before) (?:the )?(?:(?:first|last|second) )?"
                        r"(?:hooks?|verses?|chorus(?:es)?|intro|outro|bridge|bar \d{1,3}))?", sentence.strip()):
            cues.append(sentence.strip())
    return "; ".join(dict.fromkeys(cues)) or None


def valid(move):
    mode = move["amount"]
    cuts = move.get("slices")
    if (type(mode) is not int or not 0 <= mode < len(NAMES) or move["lane"] not in LANES
            or not isinstance(cuts, list) or len(cuts) > 256 or bool(mode) != bool(cuts)):
        return False
    allowed = {i for a, b in move["windows"] for i in range(a, b)}
    previous = -1
    for row in cuts:
        if (not isinstance(row, list) or len(row) != 3 or any(type(v) is not int for v in row)
                or row[0] <= previous or row[0] not in allowed or not 0 <= row[1] <= row[2]-2
                or row[2] > 16-_length(mode)):
            return False
        previous = row[0]
    return True


def _length(mode):
    return 3 if mode == 2 else 2


def enabled(plan, lane):
    from . import voices
    if lane not in LANES or lane in plan.get("edited_parts", ()) or lane in voices.vocal_parts(plan):
        return False
    if lane == "counter" and plan.get("vocal_hook"):
        return False
    if lane == "melody" and (plan.get("sketch") or (plan.get("instrument_clip") or {}).get("enabled")):
        return False
    return not plan.get("vocal_fit")


def changes_attacks(move, lane):
    """Does the edit change the player's timing or remove the source note?"""
    action = move["action"]
    if action in ("space", "trade"):
        return lane in ("melody", "counter")
    # A pitch change keeps its attack. Sample the note the player now plays.
    return action in ("thin", "mute") and move["lane"] in ("all", lane)


def curve(moves, lane):
    result = {}
    for move in moves:
        action = move["action"]
        if action == "chop" and move["lane"] == lane:
            if move["amount"]:
                for i, source, at in move["slices"]:
                    result[i] = (source, at, move["amount"])
            else:
                for a, b in move["windows"]:
                    for i in range(a, b):
                        result.pop(i, None)
        elif result and (action == "stop" or changes_attacks(move, lane)):
            # A later edit can remove the attack or fill its rest. Don't
            # replay a slice of a held tail in place of a deleted note.
            for a, b in move["windows"]:
                for i in range(a, b):
                    if i in result:
                        _, at, mode = result[i]
                        if action != "stop" or at+_length(mode) > 12:
                            result.pop(i)
    return result


def _openings(plan, sections, events, moves, lane, mode, windows):
    """Sample a real attack, then look for a rest near a drum accent.

    Never extend through a stop or insert the effect between fast notes.
    In a long selection choose at most one reply per two bars.
    """
    from . import director_score, studio_depth
    length = _length(mode)
    d = director_score.read(plan)
    count = sum(s[1] for s in sections)
    parts = director_score.cues(plan, sections)
    ends = [16]*count
    if parts:
        ends = [row[-1] for row in parts]
        for i, kind in d.get("releases", ()):
            if kind != "bass":
                ends[i] = min(12, ends[i])
        for i, kind in d.get("handoffs", ()):
            if kind == "cut" or kind == "ring" and lane == "melody":
                ends[i] = min(12, ends[i])
    end = 0
    for section, gap in zip(sections, studio_depth.breaks(plan, sections)):
        end += section[1]
        if gap:
            ends[end-1] = min(ends[end-1], max(0, 16-gap))
    for move in moves:
        if move["action"] == "stop":
            for a, b in move["windows"]:
                for i in range(a, b):
                    ends[i] = min(ends[i], 12)
    played = [[] for _ in ends]
    busy = [[] for _ in ends]
    hits = [set() for _ in ends]
    swing = drums.swing_for(plan)
    clock = [drums.apply_swing(t, swing) for t in range(17)]
    line = events[lane]
    for t, key, v in events["drums"]:
        if key in ("snare", "clap", "rim", "kick", "snap") and v >= 48:
            i, local = divmod(round(t), 16)
            if 0 <= i < count:
                hits[i].add(local)
    for key in dict.fromkeys(("melody", "counter", lane)):
        for t, span, _, v, *_ in events[key]:
            i = int(t//16)
            if key == lane and 0 <= i < count and v >= 38 and span >= .55:
                played[i].append((t-16*i, v))
            # Audio swings the start and retains the performed note length.
            onset = drums.apply_swing(t, swing)
            for j in range(max(0, i), min(count, 1+int((onset+span)//16))):
                busy[j].append((onset-16*j, onset+span-16*j))
    for begin, end in windows:
        last = begin-2
        for i in range(begin, end):
            if i-last < 2 or not played[i] or i in getattr(line, "solos", ()):
                continue
            options = []
            for at in range(2, ends[i]-length+1):
                if any(t < clock[at+length]-.12 and tail > clock[at]-.12 for t, tail in busy[i]):
                    continue
                past = [(t, v) for t, v in played[i] if t <= at-1.85]
                if not past:
                    continue
                source, velocity = max(past, key=lambda p: (p[0], p[1]))
                first = max(0, round(source))
                if at-first < 2:
                    continue
                weight = (4*(at+length in hits[i]) + 2*(at % 4 == 2)
                          + (at % 2 == 0) + (at >= 8) - 2*(at in hits[i]) - .12*(at-source))
                options.append((weight, velocity, first, at))
            if options:
                _, _, first, at = max(options)
                last = i
                yield [i, first, at]


def write(plan, sections, events, moves, move):
    lane = move["lane"]
    if not enabled(plan, lane):
        raise ValueError("Choose an instrumental part. Voices, source clips and hand-edited parts stay dry.")
    mode = move["amount"]
    cuts = list(_openings(plan, sections, events, moves, lane, mode, move["windows"])) if mode else []
    if mode and not cuts:
        raise ValueError("No gap after a clear note. Try a more open bar or a different instrument.")
    result = dict(move, slices=cuts)
    before = curve(moves, lane)
    after = curve([*moves, result], lane)
    changed = sorted(i for i in before.keys() | after.keys() if before.get(i) != after.get(i))
    if not changed:
        raise ValueError("That sample edit would sound the same. Try a different bar or effect.")
    return result, changed


def _shape(sample, sr, size, mode, pivot, i):
    import numpy as np
    from scipy import signal

    if mode == 3:
        from . import director_releases
        return director_releases._scratch(sample, sr, size, i//4)
    # Filter before changing the read speed. Take one short slice of the
    # current instrument, keeping both channels on the same read head.
    sos = signal.butter(2, (175., min(.31*sr, 5400.)), fs=sr, output="sos", btype="bandpass")
    filtered = signal.sosfilt(sos, sample, axis=0)
    if mode == 2:
        u = np.arange(size)/size
        # Continuous fall from near concert pitch down by a little over an octave.
        pos = size*(u-.285*u**2)
        gain = np.interp(u, (0., .04, .3, .74, 1.), (0., 1., .89, .57, 0.))
    else:
        # A short cut followed by a softer, longer one on the player's swing.
        u = np.r_[np.arange(pivot)/pivot, np.arange(size-pivot)/(size-pivot)]
        pos = np.r_[np.arange(pivot), np.arange(size-pivot)]
        gain = np.interp(u, (0., .048, .37, .57, .7, 1.), (0., .95, .78, .48, 0., 0.))
        gain[pivot:] = np.interp(u[pivot:], (0., .05, .48, .94, 1.), (0., .78, .58, 0., 0.))
    axis = np.arange(len(filtered))
    wet = np.column_stack([np.interp(pos, axis, y) for y in filtered.T])
    gain[-1] = 0.
    return (wet*gain[:, None]).astype(np.float32)


def apply(plan, moves, lane, sr, audio, start, *, consume):
    import numpy as np
    slots = curve(moves, lane)
    if not slots or sr < 8000 or not enabled(plan, lane):
        return audio
    swing = drums.swing_for(plan)
    step = 15.*sr/plan["bpm"]
    result = audio
    for i, (source, at, mode) in sorted(slots.items()):
        if i < start:
            continue
        def frame(pos):
            return round(((i-start)*16+drums.apply_swing(pos, swing))*step)
        a, b = frame(at), frame(at+_length(mode))-round(sr*.014)
        if a < 0 or b > len(audio) or b-a < 48:
            continue
        # Include a slightly early attack. Find it locally in case the player
        # leaned behind the beat. No sample reads from a neighbouring bar.
        channels = audio if audio.ndim == 2 else audio[:, None]
        first = max(frame(0), frame(source)-round(step*.45))
        last = min(a, frame(source)+round(step*.65))
        if last <= first:
            continue
        level = np.max(np.abs(channels[first:last]), axis=1)
        peak = float(level.max())
        if peak < 1.e-5:
            continue
        edge = max(first, first+int(np.argmax(level >= peak*.28))-round(sr*.003))
        sample = channels[edge:min(a, edge+b-a)]
        if len(sample) < b-a:
            # A swung drop can have a short pickup and a long destination.
            # Taper the captured attack into silence. Never read past the
            # start of the reply or reject it based on the unswung duration.
            captured = len(sample)
            sample = np.pad(sample, ((0, b-a-captured), (0, 0)))
            fade = min(captured//3, max(2, round(.006*sr)))
            if fade:
                sample[captured-fade:captured] *= np.linspace(1., 0., fade)[:, None]
        pivot = max(1, min(b-a-1, frame(at+1)-a))
        wet = _shape(sample, sr, b-a, mode, pivot, i)
        if wet is None:
            continue
        top = float(np.max(np.abs(wet)))
        if top <= .012*peak:
            continue
        # Preserve the impact of the dry hit. Trim the cut if the player
        # or a room tail is already filling the opening.
        here = float(np.sqrt(np.mean(np.square(channels[a:b]))))
        trim = min(1.3, .64*peak/top)/(1.+3.*here/peak)
        edge = max(1, min(round(.004*sr), len(wet)//3))
        wet[:edge] *= np.linspace(0., 1., edge, dtype=np.float32)[:, None]
        wet[-edge:] *= np.linspace(1., 0., edge, dtype=np.float32)[:, None]
        if result is audio and not (consume and audio.flags.writeable):
            result = audio.copy()
        out = result if result.ndim == 2 else result[:, None]
        out[a:b] += np.float32(trim)*wet
    return result
