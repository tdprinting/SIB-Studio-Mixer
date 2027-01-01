"""Hand the last beat to an instrument already on the score.

Decide after rehearsal, when we know which player actually has room. Store
only the bar and gesture. Resolve the notes against the performed harmony on
each take, including after a key change. Old scores retain their FX track.
"""
from __future__ import annotations

import re

from . import director_score as score, sends

_PLUCK = ("live:vibes", "live:handpan", "live:glass", "live:chimes", "live:dantranh",
          "live:kalimba", "live:harp", "live:marimba", "synth:pluck", "synth:bell")
_STRINGS = ("live:clean", "live:bridgegtr", "live:jazzgtr", "live:nylon", "live:steelgtr", "live:guitar")
_HOLD = ("live:grand", "live:piano", "live:felt", "live:c5grand", "live:stage73",
         "live:wurli", "live:fmkeys", "live:organ", "live:strings", "live:viola", "synth:tapekeys",
         "synth:piano", "synth:epiano", "synth:pad")
_KINDS = ("cut", "ring", "dive", "rise", "hold")


def _ends(layout):
    cursor = 0
    for i, (role, size) in enumerate(layout):
        if i and role == "Hook" and layout[i-1][0] in ("Intro", "Verse", "Bridge", "Pre-Hook"):
            yield cursor-1, i-1
        cursor += size


def valid(cues, layout):
    """An empty cue list means let the band play through with no riser."""
    if not isinstance(cues, list) or len(cues) > 64:
        return False
    ends = dict(_ends(layout))
    last = -1
    for row in cues:
        if (not isinstance(row, list) or len(row) != 2 or type(row[0]) is not int or
                row[0] <= last or row[0] not in ends or row[1] not in _KINDS):
            return False
        last = row[0]
    return True


def active(plan, sections):
    d = score.read(plan)
    return ("handoffs" in d and not d.get("preserve") and
            (bool((plan.get("_audition") or {}).get("handoff_form")) or
             bool(score.cues(plan, sections))))


def request(text):
    text = " ".join((text or "").casefold().replace("-", " ").replace("’", "'").split())
    neg = r"\b(?:skip|no|avoid|remove|without|never|do not|don't|dont)(?: add| use| any| the| a| more){0,4} "
    fx = r"(?:(?:white )?noise |cymbal |synthetic )?(?:risers?|swoosh(?:es)?|whoosh(?:es)?|sweeps?|reverse(?:d)? (?:pickup|swell|cymbal)s?)\b"
    if re.search(neg + r"(?:effects?|fx|transitions?|pickups?)\b|\bdry mix\b", text):
        return "clean"
    dry = re.search(neg + fx, text)
    if dry:
        text = re.sub(neg + fx, " ", text)
    elif re.search(r"\b(?:noise |cymbal |white noise )?(?:risers?|swoosh(?:es)?|whoosh(?:es)?|reverse(?:d)? "
                   r"(?:pickup|swell|cymbal)s?)\b", text):
        return "fx"
    where = r" (?:right )?(?:into|before|to|up to) (?:the )?(?:first )?(?:hook|chorus|drop|refrain)\b"
    for kind, term in (
            ("hold", r"(?:hold|sustain|let) (?:the )?(?:last |final )?chords?(?: ring)?"),
            ("ring", r"(?:let (?:the )?(?:lead|melody|bell|guitar|last note) ring|(?:echo|ring) out|echo the lead)"),
            ("rise", r"(?:ascending|rising|upward) (?:guitar |melody |horn )?pickup|(?:climb|rise|slide up)"),
            ("dive", r"(?:falling|descending|downward) (?:guitar |melody )?pickup|(?:guitar )?(?:dive|slide down)"),
            ("cut", r"(?:short |little |quick )?(?:gap|break|cut|stop|pause)")):
        if re.search(neg + r"(?:" + term + r")\b", text):
            return "clean"
        if re.search(r"\b(?:" + term + r")" + where, text):
            return kind
    return "clean" if dry else ""


def _locked(plan, bar):
    d = plan["director"]
    design = plan["design"]
    return (any(plan.get(k) for k in ("edited_parts", "reference", "songbook", "sketch",
                                       "vocal_hook", "vocal_fit", "instrument_clip"))
            or any(design.get(k) for k in ("player_edits", "section_parts", "keyboard_ranges",
                                            "omit_parts", "omit_hits"))
            or bar in dict(d.get("releases", ())) or d["parts"][bar][-1] != 16
            or (plan.get("guitar") or {}).get("solo") == "on")


def _pickup(plan, i, kind, last, first, chart):
    """One chord tone leading by step to the opening note. No added doubles."""
    from . import registers
    bar, chord, mask = chart[i]
    if (not plan["director"]["parts"][i][3] or not score._open_lane(plan, bar, "melody", mask)
            or not first["melody"] or not last["chords"] or
            (plan.get("guitar") or {}).get("mode") == "written"):
        return
    target = min(first["melody"], key=lambda n: (n[0], -n[2]))
    end = (i+1)*16
    length = 4 if plan["bpm"] <= 116 else 6
    at = end-length
    if (target[0]-end > 2.1 or any(t+d > at-.5 for lane in ("melody", "counter")
                                   for t, d, *_ in last[lane])):
        return
    sid = plan["sounds"]["melody"]
    if sid not in (*_STRINGS, *_PLUCK, *_HOLD, "live:brass", "live:trumpet", "live:sax", "live:flute"):
        return
    lo, hi = registers.bounds(sid, (52, 79))
    free = not any(t+d > end-8.5 for lane in ("melody", "counter") for t, d, *_ in last[lane])
    guitar = plan.get("guitar") or {}
    if (kind == "dive" and free and sid in ("live:clean", "live:bridgegtr", "live:jazzgtr")
            and guitar.get("slides") and guitar.get("version") == 3 and plan.get("humanize", .2)
            and not any(t >= end-8 for t, *_ in last["drums"])):
        # A two-beat opening is long enough to hear the starting fret.
        # Resolve into the lower octave of a neighbouring chord tone, then
        # return the upper register to the hook. Leave the bass alone.
        for offset in (-1, 2, -2, 1, -3, 3):
            tone = target[2]-12+offset
            if not max(lo, 50) <= tone <= min(hi, 62) or tone % 12 not in chord:
                continue
            if any(abs(m-tone) < 2 and t+d > end-7.75 for t, d, m, _ in last["chords"]):
                continue
            for slide in (7, 5, 8, 4):
                if tone+slide <= hi and (tone+slide) % 12 in chord:
                    note = end-8, 6.85, tone, min(96, max(46, round(target[3]*.94)))
                    return note, ("fall", slide)
    for distance in (2, 1, 3):
        midi = target[2] + (distance if kind == "dive" else -distance)
        if not lo <= midi <= hi or midi % 12 not in chord:
            continue
        if any(abs(m-midi) < 2 and t+d > at+.25 for t, d, m, _ in last["chords"]):
            continue
        note = at, length-.65, midi, min(88, max(36, round(.82*target[3])))
        return note, ("slide", 1 if kind == "dive" else -1)


def _held(plan, i, chords):
    if not chords or plan["sounds"]["chords"] not in _HOLD:
        return
    # Sustain the last voicing. A separate bass note keeps its release.
    end = 16*(i+1)
    start = max(note[0] for note in chords)
    if not 4 <= end-start <= 13:
        return
    result = {}
    for t, span, midi, v in chords:
        length = min(11.8, end-t-.64)
        if start-t < .32 and 2.1 <= span <= length-.85 and midi >= 53:
            result[t, midi] = (t, round(length, 3), midi, v)
    return result


def _ring(plan, i, bar):
    lead = bar["melody"]
    end = (i+1)*16
    if (not 1 <= len(lead) <= 4 or not sends.route(plan, "melody").echo
            or max(t+d for t, d, *_ in lead) > end-4 or
            any(t+d > end-6 for t, d, *_ in bar["counter"])):
        return False
    return True


def write(plan, ask, entry, sections, bars, chart):
    """Keep a single characterful pickup, and a contrasting return when it fits."""
    from . import studio_depth
    d = plan["director"]
    if (not chart or not score.cues(plan, sections) or plan["style"] == "country" or
            d.get("preserve") or ask.get("keep") or plan.get("directions") or plan.get("edited_parts")):
        return
    text = plan.get("idea") or ""
    wanted = request(text)
    if wanted == "fx":
        return
    d["handoffs"] = changes = []
    if wanted == "clean" or entry == "clean":
        return
    gaps = studio_depth.breaks(plan, sections)
    lead = plan["sounds"]["melody"]
    placed = set()
    first_only = bool(re.search(r"\bfirst (?:hook|chorus|drop|refrain)\b", text, re.I))
    endings = list(_ends(d["layout"]))
    for visit, (i, sec) in enumerate(endings):
        if (gaps[sec] or _locked(plan, i) or sections[sec][0] == "Bridge" and
                (plan.get("transitions") or {}).get("bridge_tape_stop")):
            continue
        if len(changes) == 2:
            break
        last = bars[i]
        if visit and wanted and first_only:
            break
        pref = wanted or (entry if not visit else "")
        choices = []
        if pref:
            choices.append(pref)
        if not wanted:
            if lead in _STRINGS:
                choices.extend(("dive", "rise"))
            if lead in _PLUCK or ask.get("gate") == "ring":
                choices.append("ring")
            if d["mode"] == "lift" or lead in ("live:brass", "live:trumpet", "live:sax"):
                choices.append("rise")
            if d["mode"] != "pulse" or plan["seed"] % 3:
                choices.append("hold")
        for kind in choices:
            if kind in placed or kind not in _KINDS:
                continue
            if plan["design"].get("manual_comp") and (not wanted or kind in ("hold", "cut")):
                continue
            if kind in ("dive", "rise"):
                if (placed.intersection(("dive", "rise")) or ask.get("count")
                        or ask.get("gate") == "short" or
                        not _pickup(plan, i, kind, last, bars[i+1], chart)):
                    continue
            elif kind == "hold":
                if (ask.get("gate") == "short" or re.search(r"\b(?:stabs?|staccato|chops?)\b", text, re.I)
                        or not _held(plan, i, last["chords"])):
                    continue
            elif kind == "ring":
                if not _ring(plan, i, last):
                    continue
            elif kind == "cut":
                # Tighten tails in an existing rest, never move the snare.
                limit = (i+1)*16-2
                if (ask.get("through") or any(t >= limit-.1 for t, *_ in last["drums"])
                        or any(t+span > limit+.2 for k in score.LANES[1:] for t, span, *_ in last[k])):
                    continue
            changes.append([i, kind])
            placed.add(kind)
            break


def play(plan, out, chart):
    from . import director
    if not any(kind in ("rise", "dive", "hold") for _, kind in plan["director"]["handoffs"]):
        return
    bars = director._listen(out, len(chart))
    lead = out["melody"]
    stored, pickups = {}, []
    for i, kind in plan["director"]["handoffs"]:
        # Ranking can stop partway through the form, including exactly
        # before the target note. Do not infer it from a different section.
        if (i >= len(chart) or _locked(plan, i) or getattr(chart[i][0], "cut", 16) < 16
                or chart[i][0].role == "Bridge" and (plan.get("transitions") or {}).get("bridge_tape_stop")
                or kind == "hold" and plan["design"].get("manual_comp")):
            continue
        if kind == "hold":
            stored.update(_held(plan, i, bars[i]["chords"]) or {})
        elif i+1 < len(chart) and kind in ("rise", "dive") and i not in getattr(lead, "solos", ()):
            cue = _pickup(plan, i, kind, bars[i], bars[i+1], chart)
            if not cue:
                continue
            note, landing = cue
            pickups.append(note)
            if hasattr(lead, "landings"):
                lead.landings[note[0], note[2]] = landing
    if stored:
        out["chords"][:] = [stored.get((n[0], n[2]), n) for n in out["chords"]]
    if pickups:
        lead.extend(pickups)
        lead.sort(key=lambda n: n[0])


def live(plan, sections, kind):
    """Only keep decisions that still fit the full song's section clock."""
    from . import studio_depth
    d = score.read(plan)
    if not d.get("handoffs") or not active(plan, sections):
        return
    layout = d["layout"]
    spans = studio_depth.breaks(dict(plan, _audition={}), layout)
    endings = dict(_ends(layout))
    for i, chosen in d["handoffs"]:
        if chosen != kind or _locked(plan, i) or i not in endings:
            continue
        index = endings[i]
        if (spans[index] or kind in ("cut", "hold") and plan["design"].get("manual_comp")
                or layout[index][0] == "Bridge" and (plan.get("transitions") or {}).get("bridge_tape_stop")):
            continue
        yield i


def _replaced(moves, i):
    return any(m["action"] not in ("level", "lift", "width", "chop") and
               any(a <= i < b for a, b in m["windows"]) for m in moves)


def release(plan, sr, part, audio, *, consume):
    from . import director_moves, engine
    sections = engine.sections(plan)
    moves = director_moves.active(plan, sections)
    offset = int((plan.get("_audition") or {}).get("start", 0)//16)
    stop = offset + sum(n for _, n, *_ in sections)
    out = audio
    for i in live(plan, sections, "cut"):
        if not offset <= i < stop or _replaced(moves, i):
            continue
        import numpy as np
        bar = 240.*sr/plan["bpm"]
        a = round((i-offset+.86)*bar)
        b = min(len(out), round((i-offset+1)*bar))
        if b <= a+4:
            continue
        if out is audio and not (consume and audio.flags.writeable):
            out = audio.copy()
        # Reopen before the grid line so the next attack stays intact.
        fade = min(round(.045*sr), (b-a)//3)
        back = max(1, min(round(.009*sr), fade))
        segment = out[a:b] if out.ndim == 1 else out[a:b, :]
        segment[:fade] *= np.linspace(1., 0., fade, dtype=np.float32).reshape(
            (-1,) + (1,)*(out.ndim-1))
        segment[fade:-back] = 0.
        segment[-back:] *= np.linspace(0., 1., back, dtype=np.float32).reshape(
            (-1,) + (1,)*(out.ndim-1))
    return out


def note(plan, sections):
    """Describe the first audible handoff, respecting later user edits."""
    from . import director_echo, director_moves
    d = plan["director"]
    moves = director_moves.active(plan, sections)
    for i, kind in d.get("handoffs", ()):
        if i not in live(plan, sections, kind):
            continue
        if kind == "ring":
            if not director_echo.curve(moves, "melody", len(d["parts"]), plan=plan, sections=sections)[i]:
                continue
        if kind == "cut":
            if _replaced(moves, i):
                continue
        else:
            lane = "chords" if kind == "hold" else "melody"
            if (not director_moves._audible(plan, lane) or
                    any(m["action"] in ("mute", "stop", "space", "turn", "trade", "thin")
                        and director_moves._lane(m["lane"], lane)
                        and any(a <= i < b for a, b in m["windows"]) for m in moves)):
                continue
        what = {"dive": "A falling pickup leads into the hook.", "rise": "A rising pickup leads into the hook.",
                "cut": "A short rest separates the band from the next hook.",
                "ring": "The lead echoes into a gap before the hook.",
                "hold": "The last chord rings into the hook."}
        return f"Bar {i+1} · {what[kind]}"
    if not d.get("handoffs") and "handoffs" in d:
        wanted = request(plan.get("idea"))
        what = {"dive": "a falling pickup", "rise": "a rising pickup", "ring": "a lead echo",
                "hold": "a held chord", "cut": "a short rest"}
        if wanted in what:
            return f"No opening for {what[wanted]} before the hook. Kept the original phrasing."
