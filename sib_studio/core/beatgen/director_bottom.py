"""Give the generated sub a repeated answer inside the current harmony.

The analysis offers a *rate* of movement and length. The section, chord,
actual kick, bass entry and next anchor decide whether it is playable.
Never substitute a downbeat, an approach into a slide or a written tie.
"""
from __future__ import annotations

import re

from . import director_score, drums, sub_bass, theory


def plan_line(plan, study):
    d = plan["director"]
    d.pop("bass_touch", None)
    design = plan["design"]
    r = plan.get("rhythm") or {}
    if (not d.get("staging") or not r.get("sub") or r.get("bass") != "auto"
            or plan["sounds"].get("bass") != "synth:808"
            or plan.get("fixed_harmony") and not d.get("vamp")
            or plan.get("density") != "balanced" or design.get("slide_request")):
        return
    text = plan.get("idea", "")
    pickup = sub_bass.pickup_request(text)
    if pickup is False or sub_bass.glide_amount(text) is not None:
        return
    observed = (study or {}).get("music", {}).get("low")
    seed = r.get("bass_seed", r.get("seed", plan["seed"]))
    if observed:
        movement, length, stay = observed
    else:
        # Not every draft needs a moving part.
        movement = (2, 0, 1, 2, 1, 3)[seed//11 % 6]
        length = (1, 2, 2, 1, 0)[seed//19 % 5]
        stay = 2 if d.get("vamp") == "pedal" else 1
    if pickup:
        movement = max(2, movement)
    if re.search(r"\b(?:short|tight|staccato|clipped) (?:808s?|bass|sub)\b", text, re.I):
        length = 0
    elif re.search(r"\b(?:long|sustained|ringing|legato) (?:808s?|bass|sub)\b", text, re.I):
        length = 2
    elif pickup is None and (study or {}).get("bass_touch") is not None:
        from . import director_memory
        touch = study["bass_touch"]
        # Preserve stacked requests such as "long deep 808". Tone alone leaves the gate open.
        timed = any(re.search(r"\b(?:short|tight|long|sustained)\b", match[1])
                    for match in sub_bass._REQUEST.finditer(sub_bass._bass_words(text)))
        if director_memory._row(touch, (2, 2)) and not timed:
            d["bass_touch"] = list(touch)
    if sub_bass.can_phrase(plan):
        if movement:
            design["sub_pickups"] = 1
        else:
            design.pop("sub_pickups", None)
    d["bottom"] = [movement, length, stay]
    if length == 2:
        d["sustain"] = 1
    else:
        d.pop("sustain", None)


def _voice(root, target, chord, key, seed):
    # Make a small inversion which holds together in both low settings.
    def gap(a, b):
        return max(abs(a-b), abs(sub_bass._lower(a)-sub_bass._lower(b)))
    choices = [m for m in range(29, 42) if m%12 in chord and m%12 in key
               and (m-root)%12 in (3, 4, 7) and gap(m, root) <= 7 and gap(m, target) <= 7]
    if choices:
        return min(choices, key=lambda m: (gap(m, target)+.53*gap(m, root)
                                          -1.4*((m-root)%12 == (7 if seed%2 else 3)), m))


def _rate(rate, stay, bar, seed):
    if not rate or bar.role not in ("Hook", "Verse") or bar.size < 3:
        return False
    # A recurring short response in bars two or four. Keep the downbeat
    # of every statement still, and leave more verse space for the writer.
    slot = bar.i%4
    if slot == 0 or bar.last and bar.next_hook:
        return False
    accent = 1 if (seed//5+bar.visit+stay)%2 else 3
    if bar.role == "Verse":
        return slot == accent and (rate >= 2 or bar.phrase%2 == 1)
    return slot == accent or (rate == 3 and slot%2 or
                              rate >= 2 and slot == 2 and (bar.final_hook or bar.phrase%2))


def _release(notes, indices, bar, root, start, stop, swing):
    """Let the low string ring towards the next attack in a sustained part.

    The interval between attacks is measured on the swung clock. Keep
    the holes in the pattern at the end of a phrase and before stops.
    """
    if stop < 16 or bar.last or bar.i % 4 == 3 or root is None:
        return
    for j in indices:
        if len(notes[j]) != 5 or j+1 >= len(notes):
            continue
        t, span, pitch, v, dest = notes[j]
        if dest is not None or span < 2.0 or pitch % 12 != root or pitch > 41:
            continue
        at = drums.apply_swing(t, swing)
        after = drums.apply_swing(notes[j+1][0], swing)
        if at < start or at >= start+13 or after > start+19:
            continue
        # Keep a small breath ahead of the next kick. An actual rest
        # still has no new attack, even when the next bar opens late.
        room = min(start+stop, after)-at
        length = min(span+4.4, room-.3, room*(.95 if bar.role == "Hook" else .89))
        if length > span+.15:
            notes[j] = (t, round(length, 4), pitch, v, dest)


def perform(plan, notes, kit, chart, rows):
    d = plan["director"]
    cfg = plan["design"]
    r = plan.get("rhythm") or {}
    if (not rows or not d.get("bottom") or plan.get("custom_sections") or not notes
            or plan.get("density") != "balanced" or r.get("bass") != "auto" or not r.get("sub")
            or plan.get("vocal_fit") or plan.get("vocal_hook") or plan.get("instrument_clip")
            or plan.get("reference") or plan.get("sketch") or plan.get("songbook")
            or {"bass", "drums", "chords"}.intersection(plan.get("edited_parts", ()))
            or cfg.get("player_edits") or cfg.get("slide_request") or cfg.get("bass_cues")):
        return
    rate, length, stay = d["bottom"]
    if sub_bass.can_phrase(plan) and not sub_bass.melodic(plan):
        rate = 0
    seed = r.get("bass_seed", r.get("seed", plan["seed"]))
    swing = drums.swing_for(plan)
    key = set(theory.scale_notes(plan["root"], plan["scale"]))
    low = [[] for _ in chart]
    feet = [[] for _ in chart]
    for j, note in enumerate(notes):
        low[min(len(chart)-1, max(0, int(note[0]//16)))].append(j)
    for t, voice, v in kit:
        if voice == "kick" and v >= 60:
            feet[min(len(chart)-1, drums._slot(t, voice)[0])].append(round(t))
    extras = []
    for i, (bar, chord, active) in enumerate(chart):
        group = low[i]
        if (not group or not chord or not rows[i][1] or bar.role not in ("Verse", "Hook")
                or i in getattr(notes, "solos", ()) or len(group) > 3 or
                not director_score._open_lane(plan, bar, "bass", active)):
            continue
        if d.get("sustain") and length == 2:
            _release(notes, group, bar, bar.root_pc, 16*i, min(rows[i][-1], bar.cut), swing)
        j = group[-1]
        if any(len(notes[k]) != 5 for k in group) or j+1 == len(notes) or len(notes[j+1]) != 5:
            continue
        t, span, pitch, v, _ = notes[j]
        first = notes[group[0]]
        if (any(notes[k][-1] is not None or notes[k][2] != pitch for k in group)
                or first[0] > 16*i+3.1 or pitch%12 != bar.root_pc):
            continue
        next_t, _, target, _, slide = notes[j+1]
        if slide is not None or not 26 <= pitch <= 41:
            continue
        stop = min(rows[i][-1], bar.cut)
        start = 16*i
        end = min(start+stop, drums.apply_swing(next_t, swing))
        hit = drums.apply_swing(t, swing)
        room = end-hit-.19
        if room < .8 or span > room+.18:
            continue
        # Vary the last release, not every note. A long bass can carry
        # through a kick, but a short hit never erases a measured rest.
        if length == 2 and stop == 16 and not bar.last and span >= 2 and room >= 4:
            span = min(room, span + min(3.25, max(0., room*.88-span)))
        elif length == 0 and bar.i%2 == 0 and span > 6:
            span = max(5.8, span*.79)
        notes[j] = (t, round(span, 4), pitch, v, None)
        if (not _rate(rate, stay, bar, seed) or next_t > start+19 or stop < 13
                or next_t < start+16 or not feet[i]):
            continue
        voice = _voice(pitch, target, chord, key, seed+bar.phrase)
        if voice is None or voice%12 == pitch%12:
            continue
        if len(group) > 1 and t-start >= 5.5:
            # An existing offbeat changes pitch, never its place in the pocket.
            if span >= .9:
                notes[j] = (t, round(min(span, 5.6), 4), voice, max(1, round(v*.94)), None)
            continue
        if len(group) > 1 or hit-start > .2:
            continue
        late = [p for p in feet[i] if 7 <= p-start <= 14 and p-start < stop-1]
        if not late:
            continue
        at = max(late)
        arrival = drums.apply_swing(at, swing)
        size = min(4.8, end-arrival-.22)
        if size < 1.:
            continue
        hold = min(span, arrival-hit-.18)
        notes[j] = (t, round(hold, 4), pitch, v, None)
        extras.append((at, round(size, 4), voice, max(1, round(v*.85)), None))
    if extras:
        notes.extend(extras)
        notes.sort(key=lambda note: note[0])
    if d.get("bass_touch") and plan["sounds"].get("bass") == "synth:808":
        from . import director_bass_touch
        director_bass_touch.play(plan, notes, feet, chart, rows, swing)
