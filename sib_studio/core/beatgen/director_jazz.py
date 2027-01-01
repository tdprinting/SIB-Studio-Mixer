"""A spare right hand for piano features, with an optional answering horn.

Work from the score after the section's entrances, arrangement and written
fills. Keep each answer inside one bar. The normal score still owns the
clock, the harmony, the players, and every note the user has entered.
"""
from __future__ import annotations

import re

from . import director_band, director_reply, drums, song_bed, theory

_KEYS = (*song_bed._PIANO, "synth:tapekeys")
_STYLE = r"(?:jazz(?:y)?|neo ?soul|gospel (?:piano|keys)|soulful (?:keys|rhodes|(?:electric )?piano))"
_LANES = ("chords", "melody", "counter")


def _free(plan):
    d = plan.get("director") or {}
    cfg = plan.get("design") or {}
    return (plan.get("length") == "auto_song" and plan.get("density") != "original"
            and not d.get("preserve") and (not plan.get("fixed_harmony") or d.get("vamp"))
            and not set((*_LANES, "bass")).intersection(plan.get("edited_parts", ()))
            and not any(plan.get(k) for k in ("custom_sections", "vocal_hook", "vocal_fit",
                                              "sketch", "instrument_clip", "songbook"))
            and cfg.get("chord_request") in (None, "rich")
            and not any(cfg.get(k) for k in ("manual_comp", "keyboard_ranges", "player_edits",
                                             "section_parts", "omit_parts", "omit_colors"))
            and any(plan["sounds"].get(k) in _KEYS for k in ("chords", "melody")))


def requested(plan, *, prefer=False):
    """The text decides at composition time. Loading a plan never reinterprets it."""
    text = re.sub(r"[\s‐‑–-]+", " ", (plan.get("idea") or "").casefold().replace("’", "'"))
    return bool((prefer or re.search(rf"\b{_STYLE}\b", text)) and _free(plan)
                and not re.search(rf"\b(?:no|avoid|skip|without|not|don't (?:use|want)) "
                                  rf"(?:(?:a|any|the|more|too|new|extra) ){{0,2}}{_STYLE}\b", text)
                and not re.search(r"\b(?:no (?:new )?(?:melody|fills?|runs?|chord changes?)|"
                                  r"keep the (?:hook|melody)|(?:same|fixed) (?:chords?|melody|harmony))\b", text)
                and not director_band.pace_for(text, None)
                and director_reply.request(text) != "off")


# A pair of connected gestures in sixteenths. An answering bar holds
# back the first note or compresses the turn before a longer landing.
_TURNS = (
    ((6.08, 1.63, 79), (9.12, .78, 64), (10.04, 1.30, 71), (12.14, 2.20, 84)),
    ((9.08, .81, 73), (10.03, .77, 61), (11.09, 1.25, 68), (13.06, 2.06, 82)),
)
_FRAGMENTS = (
    ((9.08, 1.38, 70), (11.04, .79, 59), (12.11, 1.93, 77)),
    ((6.13, 1.81, 72), (9.06, 1.35, 61), (11.12, 2.20, 76)),
)


def _fit(notes, past, swing, lane):
    """Check sounding time, including a tie from the previous bar and the player's swing."""
    for j, (t, length, m, v) in enumerate(notes):
        start = drums.apply_swing(t, swing)
        stop = 16*(1+int(t//16))-.24
        if j+1 < len(notes):
            stop = min(stop, drums.apply_swing(notes[j+1][0], swing)-.13)
        length = round(min(length, stop-start), 3)
        if length < .43:
            return False
        notes[j] = (t, length, m, v)
        for k, other in past.items():
            for at, span, pitch, *_ in other:
                pos = drums.apply_swing(at, swing)
                shared = min(start+length, pos+span)-max(start, pos)
                if shared <= -.09:
                    continue
                if k in ("melody", "counter") and lane != "chords":
                    return False
                if k == "bass":
                    if (m-pitch) % 12 == 1:
                        return False
                elif abs(m-pitch) < 2 or abs(m-pitch) % 12 == 1:
                    return False
                elif lane == "chords" and k == "chords" and abs(at-t) < .16:
                    return False
    return True


def _color(past, hand, root, scale, swing, variant, quiet, pickup):
    """Roll a seventh over a thin attack, then lead into a later chord from the offbeat."""
    if pickup:
        later = [n for n in hand if 4 <= n[0] % 16 <= 12]
        if not later:
            return []
        at, _, goal, v = min(later, key=lambda n: abs(n[0] % 16-8))
        t = round(at-(1.81 if variant else 1.49), 3)
        span = drums.apply_swing(at, swing)-drums.apply_swing(t, swing)-.18
        pitches = (goal+i for i in (2, 3, -2, -3, 4, -4))
    else:
        at, length, _, v = hand[0]
        attack = [n for n in hand if n[0]-at < .5]
        if at % 16 > 2 or len(attack) > 2 or length < .9:
            return []
        high = max(n[2] for n in attack)
        t, span = round(at+.22, 3), min(2.52, length-.26)
        order = (10, 11, 9, 2) if not variant else (2, 9, 10, 11)
        pitches = (m for interval in order for m in range(max(63, high+2), min(75, high+12))
                   if (m-root) % 12 == interval)
    for pitch in pitches:
        if not (59 <= pitch <= 75 and pitch % 12 in scale and (pitch-root) % 12 in (2, 9, 10, 11)):
            continue
        notes = [(t, round(span, 3), pitch, max(43, min(79, v-(9 if quiet else 3))))]
        if _fit(notes, past, swing, "chords"):
            return notes
    return []


def _answer(past, lane, root, scale, chord, swing, at, variant, aim, short, quiet, rising):
    """Take the hook's register into a different chord. Resolve every passing tone."""
    third = next((x for x in (3, 4) if (root+x) % 12 in chord), None)
    if third is None:
        return []
    # Sing the other side of the call. Approach the third from the ninth
    # or sigh down to the root, with a lift to the fifth on the way back.
    if rising:
        shapes = ((0, 2, third, 7), (third, 2, third, 7))
    elif short:
        shapes = ((7, 2, third), (third, 2, 0))
    else:
        shapes = ((7, 5, 2, third), (7, third, 2, 0))
    rhythms = _FRAGMENTS if short else _TURNS
    release = ((11.09, 1.32, 66), (13.03, 2.04, 76))
    for times in (rhythms[variant], rhythms[1-variant], release):
        for index in (variant, 1-variant):
            shape = shapes[index][-len(times):]
            for octave in sorted((48, 60, 72), key=lambda x: abs(x+root+shape[0]-aim)):
                pitches = [root+octave+x for x in shape]
                if (min(pitches) < 60 or max(pitches) > 80 or abs(pitches[0]-aim) > 8
                        or not all(m % 12 in scale for m in pitches)
                        or pitches[-1] % 12 not in chord):
                    continue
                notes = [(at+t, d, m, v-(7 if quiet else 0)) for (t, d, v), m in zip(times, pitches)]
                if _fit(notes, past, swing, lane):
                    return notes
    return []


def _sax(past, reply, chord, root, scale, swing, at, variant):
    """Pick up into one tenor note, or leave a short sigh in a completely open bar."""
    if len(reply) > 1:
        return []
    if not reply or reply[0][0]-at < 5.5:
        late = reply or variant or past["melody"] and past["melody"][-1][0] >= at
        times = ((9.10, 1.86, 68), (11.45, 3.1, 75)) if late else ((6.13, 2.32, 74), (9.06, 3.6, 64))
        for offset, fall in ((7, 2), (0, 2), (3, -1), (4, -2)):
            goal = 60+root+offset
            if goal > 73:
                goal -= 12
            if goal % 12 not in chord or any(m % 12 not in scale for m in (goal, goal+fall)):
                continue
            notes = [(at+t, d, m, v) for (t, d, v), m in zip(times, (goal+fall, goal))]
            if _fit(notes, past, swing, "counter"):
                return notes
        return []
    return _pickup(past, reply[0], "counter", chord, scale, swing, at, variant)


def _pickup(past, landing, lane, chord, scale, swing, at, variant):
    """Play up to a note that's already there. The keyboard can skip over a key."""
    t, _, goal, v = landing
    ladder = [m for m in range(54, 79) if m % 12 in scale]
    if t-at > 12 or goal not in ladder or goal % 12 not in chord:
        return []
    target = ladder.index(goal)
    distance = 3 if lane == "chords" else 2
    for direction in (1, -1):
        if not 0 <= target+distance*direction < len(ladder):
            continue
        start, step = (4.65, 2.07) if variant else (3.65, 1.54)
        notes = [(round(t-start, 3), 1.54, ladder[target+distance*direction], min(83, v+6)),
                 (round(t-step, 3), step-.30, ladder[target+direction], max(46, v-9))]
        if _fit(notes, past, swing, lane):
            return notes
    return []


def apply(plan, out, chart, rows):
    """Score one keyboard answer per four bars. Let a tenor finish an open phrase."""
    d = plan.get("director") or {}
    if d.get("signature") != "jazz" or not rows or not chart or not _free(plan):
        return
    sounds = plan["sounds"]
    piano = sounds["chords"] in _KEYS
    scale = theory.scale_notes(plan["root"], plan["scale"])
    swing = drums.swing_for(plan)
    actions = {i: action for start, count, action in d.get("staging", {}).get("cues", ())
               for i in range(start, start+count)}
    voices = {k: director_band._by_bar(out[k], len(chart)) for k in (*_LANES, "bass")}
    solos = {i for k in voices for i in getattr(out[k], "solos", ())}
    additions = {k: [] for k in _LANES}
    call = [n[2] for n in plan.get("melody", ()) if n[0] < 32]
    aim = min(78, max(68, max(call, default=73)))
    answered = False
    for i, (bar, chord, seats) in enumerate(chart):
        role, place = bar.role, bar.i % 4
        if place == 0:
            answered = False
        action = actions.get(i)
        if (role not in ("Hook", "Verse", "Intro") or bar.root_pc is None or not chord
                or i in solos or min(rows[i][-1], bar.cut) < 16 or len(seats) < 2
                or action in ("bare", "floor", "tail", "fade")):
            continue
        bed, lead, reply = (voices[k][i] for k in _LANES)
        if ("chords" not in seats or not rows[i][2] or not bed or len(bed) > 5
                or len(lead)+len(reply) > 3 or len(bed)+len(lead)+len(reply) > 7):
            continue
        past = {k: (voice[i-1] if i else []) + voice[i] for k, voice in voices.items()}
        variant = (bar.visit+bar.phrase+plan["seed"]) % 2
        root, quiet = bar.root_pc, role != "Hook"
        can_color = piano and all((m-root) % 12 in (3, 4) for m in bar.guides)
        if not place:
            if can_color:
                additions["chords"].extend(_color(past, bed, root, scale, swing, 1-variant, quiet, False))
            continue
        if place == 3:
            tenor = (reply or plan["design"].get("manual_answer") and len(lead) <= 1
                     and not any(voices["counter"][i-j] for j in (1, 2)))
            if (role == "Hook" and sounds["counter"] == "live:sax" and tenor
                    and rows[i][4] and "counter" in seats and action not in ("wait", "keys", "expose")):
                additions["counter"].extend(_sax(past, reply, chord, root, scale, swing, 16*i, variant))
            continue
        # In a vocal section, the other player's written fill takes
        # priority. A single late accent still leaves room two bars away.
        end = min(len(chart), i+4-place, i+bar.size-bar.i)
        busy = sum(len(notes) for k in ("melody", "counter") for notes in voices[k][i:end])
        if role == "Intro" and place == 1 and not busy and piano and not bar.last:
            for note in bed:
                if 8 <= note[0]-16*i <= 12 and note[2] >= 60:
                    approach = _pickup(past, note, "chords", chord, scale, swing, 16*i, 1-variant)
                    if approach:
                        additions["chords"].extend(approach)
                        answered = True
                        break
        if (answered or reply or len(lead) > 1 or bar.last or len(bed) > 4
                or quiet and (lead or busy >= 2 or place == 2 and busy)):
            if place == 2 and can_color and not (lead or reply):
                additions["chords"].extend(_color(past, bed, root, scale, swing, variant, quiet, True))
            continue
        # The pulse and notes of a numbered call stay untouched. Chords can still
        # answer when a verse deliberately reserves both high lanes for a vocal.
        front = (sounds["melody"] in _KEYS and rows[i][3] and action not in ("keys", "answer")
                 and (role == "Hook" and not (d.get("opening") or d.get("riff")) and "melody" in seats
                      or role == "Verse" and not piano and place == 2 and "melody_soft" in seats))
        if front or piano:
            lane = "melody" if front else "chords"
            short = quiet or plan["bpm"] >= 142 or len(bed)+len(lead) >= 5
            soft = quiet or rows[i][3 if front else 2] == 1
            rising = bool(call and call[-1] < call[0]) != bar.final_hook
            phrase = _answer(past, lane, root, scale, chord, swing, 16*i,
                             variant, aim, short, soft, rising)
            answered = bool(phrase)
            additions[lane].extend(phrase)
    for lane, added in additions.items():
        if added:
            out[lane].extend(added)
            out[lane].sort(key=lambda n: n[0])
