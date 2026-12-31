"""Short instrumental hooks and space for a country singer between them."""
from __future__ import annotations

import re

from . import country, drums, phrases, registers, theory


def enabled(plan):
    cfg = plan.get("design") or {}
    return (cfg.get("country_performance") == 1 and cfg.get("song_pocket") == 1
            and bool(country.enabled(plan)) and plan.get("density") in ("open", "balanced")
            and (not plan.get("custom_sections") or plan.get("_audition", {}).get("generated_form", False))
            and not any(plan.get(k) for k in ("reference", "songbook", "instrument_clip",
                                               "sketch", "vocal_fit")))


def place_hook(plan, line):
    """Keep a long, bright fiddle or electric phrase in its middle register."""
    if (len(line) < 3 or plan["sounds"]["melody"] not in (
            "live:solo", "live:twang", "live:pedalsteel", "live:clean")
            or "melody" in plan.get("edited_parts", ()) or (plan.get("octaves") or {}).get("melody")
            or re.search(r"\b(?:soaring|high(?:er)? (?:register|lead|melody|fiddle|violin|steel|guitar)|"
                         r"upper register|octave (?:up|higher))\b", plan.get("idea") or "", re.I)):
        return line
    # A brief reach on the E string is part of the sound. Only move
    # the complete call and answer if most of its playing time is up
    # there and every pitch will still sit above the low guitar strings.
    if min(m for _, _, m, _ in line) < 69 or max(m for _, _, m, _ in line) < 79:
        return line
    upper = sum(d for _, d, m, _ in line if m >= 76)
    if 2*upper <= sum(d for _, d, _, _ in line):
        return line
    return [(t, d, m-12, v) for t, d, m, v in line]


def rhythm(plan, lean):
    """Take two or three accents from the band's pattern, then answer it."""
    seed = plan["seed"]
    steel = plan["sounds"]["melody"] == "live:pedalsteel"
    mode = country.enabled(plan)
    call, reply = country._steel_rhythm(seed) if steel else country._theme_rhythm(mode, seed)
    # The singer's window removes late notes. Keep both pitches of the
    # opening cue inside it, even before automatic options are applied.
    from . import voices
    overdub = plan["design"].get("open_hook") or voices.backing(plan.get("idea"))
    if lean or overdub:
        second = call[2 if len(call) > 3 else 1]
        if overdub and second-call[0] > 6:
            second = call[1] if call[1]-call[0] <= 6 else call[0]+4
        head = [call[0], second]
        if lean:
            return head, [reply[0]]
    elif not steel and seed % 4 == 0:
        head = [call[0], call[-2]]
    else:
        if mode in ("train", "shuffle") and not steel:
            # Let a short bow stroke lead into a longer stroke.
            middle = next((i for i in range(1, len(call)-1) if call[i]-call[i-1] == 2), 1)
        else:
            middle = 1 + (seed//17) % (len(call)-2)
        end = call[-1]
        if end-call[middle] > 8 and middle < len(call)-2:
            end = call[-2]
        head = [call[0], call[middle], end]
    tail = [reply[0]]
    if steel or mode in ("shuffle", "radio", "highway", "train") or seed % 3 != 1:
        tail.append(reply[-1])
    return head, tail


def roll(plan):
    """Keep the order of the banjo player's strings, pausing for an answer."""
    low, high = registers.lead_bounds("live:banjo")
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    source = country.banjo_roll(plan)
    short = plan.get("density") == "open" or plan["design"].get("lean")
    notes = []
    for i in range(plan["loop_bars"]):
        bar = [n for n in source if 16*i <= n[0] < 16*(i+1)]
        if i % 2:
            cell = bar[:3:2] if i % 4 == 1 and not short else bar[:1]
        else:
            cell = bar[:3 if short else 4]
        for j, (t, d, m, v) in enumerate(cell):
            m = phrases.nearest(m, {m % 12} if m % 12 in scale else scale, low, high)
            if j+1 == len(cell):
                d = min(3.4, 15.75-t % 16)
            notes.append((t, d, m, v-5))
    return phrases.swing_releases(notes, drums.swing_for(plan))


def verse(plan, bar, target, previous, lean):
    """Answer the singer in a lower register using the hook's first interval."""
    section = bar.phrase + bar.visit
    motif = plan["design"]["motif"]
    side = bar.i % 4
    mode = country.enabled(plan)
    sparse = lean or mode == "trap"
    opened = sparse or (section+motif) % 3 == 0
    # Give the rhythm section a whole bar every four. In an open
    # arrangement, play only the responses on bars two and four.
    if side == (0 if opened else 2) or sparse and side == 2:
        return []
    cell = country.verse(plan, bar, target, previous)
    if side == 3:
        cell = cell[:1] if bar.last or sparse or (section+motif//5) % 2 else cell[-2:]
    elif side == 1:
        cell = cell[-2:] if opened else cell[:1]
    else:
        cell = cell[:3 if (section+motif//3) % 2 else 2]
    player = plan["sounds"]["melody"]
    low, high = registers.lead_bounds(player)
    swing = drums.swing_for(plan)
    last = min(bar.cut, 10.75 if side % 2 else 13.5)
    tail = 5.1 if mode == "brushes" else 4.2
    if player == "live:banjo":
        last = min(last, 10.5)
        tail = 3.4
    # A stop in the arrangement may remove the original destination.
    # Settle the last remaining note on a tone of the sounding chord.
    cell = [n for n in cell if drums.apply_swing(n[0], swing) < last-.5]
    notes = []
    for j, (t, d, m, v) in enumerate(cell):
        if j == len(cell)-1:
            m = phrases.nearest(m, target, low, high)
            d = min(last-drums.apply_swing(t, swing)-.15, max(d, tail))
        else:
            m = phrases.nearest(m, {m % 12}, low, high)
        notes.append((t, round(d, 4), m, max(40, round(v*(.82 if side % 2 else .88)))))
    return notes


def reprise(plan, bar, line, target):
    """Vary the response to the opening pair without adding a second tune."""
    if (not line or not target or bar.cut < 16 or bar.size < 4 or not enabled(plan)
            or plan.get("take") == "Space" or plan["design"].get("open_hook")
            or plan["design"].get("hook_harmony")
            or {"melody", "counter", "chords"}.intersection(plan.get("edited_parts", ()))):
        return line
    from . import songcraft
    outro = bar.role == "Outro"
    if outro:
        if bar.i not in (bar.size-3, bar.size-2) or not songcraft.active(plan, "outro_theme"):
            return line
    elif (bar.role != "Hook" or not bar.visit or bar.i not in (2, 6)
          or not songcraft.active(plan) or bar.i == 6 and not bar.final_hook):
        return line

    player = plan["sounds"]["melody"]
    plucked = player in ("live:banjo", "live:mando", "live:pizz", "live:chimes", "live:glass")
    first, last = line[0], line[-1]
    t, d, m, v = first
    swing = drums.swing_for(plan)
    if outro and bar.i == bar.size-3:
        # Let the bow, steel or fretted note ring over the second chord.
        if plucked or len(line) != 1:
            return line
        return songcraft._release([(t, max(d, 8.5), m, v)], 15, swing, plan["bpm"])
    if len(line) < 2:
        return line

    # On the middle return, play the two outside notes of the call.
    # A two-note call becomes a single held note. Save the highest
    # string of a banjo roll for the final answer.
    if not bar.final_hook and not outro:
        if len(line) == 2 or last[2] == m:
            held = 3.6 if plucked else 7.5
            response = [(t, max(d, held), m, v)]
        else:
            response = [(t, max(d, 3.4 if plucked else 6.), m, v), last]
        return songcraft._release(response, 15, swing, plan["bpm"])

    # Open the last chorus by turning the middle note the other way.
    # Keep a small step on either side and the original landing.
    lo, hi = registers.lead_bounds(player)
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    if bar.final_hook and bar.i == 2 and len(line) >= 3:
        s, gate, original, velocity = line[1]
        following = line[2][2]
        options = [k for k in range(max(lo, m-5), min(hi, m+5)+1)
                   if k % 12 in scale and k not in (original, m) and 0 < abs(k-following) <= 5]
        if options:
            direction = -1 if original > m else 1
            goal = m+direction*2
            pitch = min(options, key=lambda k: (abs(k-goal), k % 12 not in target, abs(k-m)))
            return [first, (s, gate, pitch, min(110, velocity+4)), *line[2:]]

    # Slow the last answer down. Let the bass lead into the downbeat
    # rather than replaying another full roll just before the cadence.
    chord = set(target) & scale
    if not chord:
        return line
    center = m-3 if outro or m >= hi-4 else m+3
    options = [k for k in range(max(lo, m-5), min(hi, m+5)+1)
               if k != m and k % 12 in chord]
    land = min(options, key=lambda k: (k == last[2], abs(k-center))) if options else last[2]
    answer = 8 if t < 5 else 10
    if not outro and answer == last[0]:
        answer += 2
    if t+2 > answer or abs(m-land) > 6:
        return line
    response = [(t, 3.4 if plucked else answer-t-.3, m, v)]
    if land != m:
        response.append((answer, 3.2 if plucked else 5.4, land, max(36, last[3]-3)))
    return songcraft._release(response, 14.75, swing, plan["bpm"])
