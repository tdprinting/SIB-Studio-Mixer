"""Write through the ends of phrases on new performed instrumental takes.

A four-bar question can return intact. Develop the answer on later passes.
The harmony player can connect a thin verse without filling the vocal lane.
All times are written sixteenths. Gates are measured on the swung clock.
"""
from __future__ import annotations

import re

from . import drums, phrases, songcraft, theory, vocal_backing, voices


def active(plan):
    return ((plan.get("design") or {}).get("phrase_development") == 1
            and not (plan.get("custom_sections") or plan.get("reference") or plan.get("sketch")
                     or plan.get("instrument_clip") or plan.get("vocal_fit") or plan.get("songbook"))
            and plan.get("take") != "Space" and not plan.get("vocal_hook")
            and not voices.vocal_parts(plan) and plan.get("density") in ("balanced", "full")
            and not set(plan.get("edited_parts", ())) & {"chords", "melody", "counter"}
            # The open hook is cut from the finished guide. The same
            # musicians must accompany both versions of the guide.
            and (songcraft.active(plan) or plan.get("style") == "pop"))


def _lane(notes):
    result = {}
    for t, d, m, v in notes:
        result.setdefault(int(t//16), []).append((t % 16, d, m, v))
    return result


def _print(notes, lane):
    # Keep the player's list subclass, fret positions and feature bars.
    notes[:] = [(16*i+t, d, m, v) for i in sorted(lane)
                for t, d, m, v in sorted(lane[i], key=lambda n: n[0])]


def _gate(t, stop, swing):
    return round(drums.apply_swing(stop, swing)-drums.apply_swing(t, swing)-.16, 4)


def _clash(t, end, m, others):
    return any(when < end and when+length > t and abs(other-m) in (1, 11, 13)
               for when, length, other, _ in others)


def _resolve(line, bar, chord, scale, other, keys, motif, swing, register, *, allow_turn=True):
    """Keep the call and land at a new chord tone via a step or a suspension."""
    if not 2 <= len(line) <= 5 or not chord:
        return line
    # Preserve existing runs, rolls, double stops and the reply player's cue.
    if any(d < 1. or t % 1 for t, d, *_ in line):
        return line
    stop = min([bar.cut]+[t for t, *_ in other])
    t, d, m, v = line[-1]
    prev_t, prev_d, prev, prev_v = line[-2]
    if len(line) == 3 and line[0][2] == m and 0 < abs(prev-m) <= 3:
        # A neighbour figure needs both outer notes. Its inner pitch can
        # be adjusted later to clear the bassist's third or fifth.
        return line
    if len(line) == 2 and abs(prev-m) == 1 and prev_d < d:
        # A short semitone pickup into a held tone is a resolution
        # already. Reversing it can leave the leading note suspended.
        return line
    if stop-t < 2 or prev_t >= t or t < 3:
        return line
    # On the return, anticipate the landing. The last pass holds back
    # instead. Use a subdivision heard in the question as a pickup.
    final = bar.final_hook and bar.last
    late = final or (motif + bar.phrase + bar.visit) % 3 == 1
    arrive = min(stop-2, max(t, 8 if late else 6))
    if not late and arrive >= 8 and arrive-2 >= prev_t+3:
        arrive -= 2
    if arrive <= prev_t+1 or arrive % 1:
        return line
    low, high = register
    pitches = sorted(p for p in range(max(low, prev-7), min(high, prev+7)+1)
                     if p % 12 in chord and p != prev and not _clash(arrive, stop, p, keys))
    if not pitches:
        return line
    # Resolve to a nearby root on the last answer. Otherwise follow the
    # contour back down after a high call, or lift a low, static answer.
    up = (line[0][2] <= prev if len(line) == 2 else line[0][2] > prev)
    if (motif//5 + bar.visit + bar.phrase) % 2:
        up = not up
    def cost(p):
        return (abs(abs(p-prev)-3) + .65*abs(p-line[0][2]) + 3*(p == m)
                + (4*(p % 12 != bar.root_pc) if final else 2*((p > prev) != up)))
    target = min(pitches, key=cost)
    step = 2 if (motif+bar.visit) % 2 or bar.last else 1
    pickup = arrive-step
    # A soft passing note must resolve by step, never by another leap.
    choices = [p for p in scale if min(prev,target) < p < max(prev,target)
               and abs(target-p) <= 2 and abs(prev-p) <= 3
               and not _clash(pickup, arrive, p, keys)]
    turn = allow_turn and choices and pickup >= prev_t+2 and len(line) < 5 and (late or bar.visit)
    release = pickup if turn else arrive
    gate = _gate(prev_t, release, swing)
    if gate < .55:
        return line
    result = line[:-2]+[(prev_t, min(gate, max(prev_d, .85*gate)), prev, prev_v)]
    if turn:
        result.append((pickup, _gate(pickup, arrive, swing), min(choices, key=lambda p: abs(target-p)),
                       max(44, min(v, prev_v)-16)))
    end = min(stop, arrive + (6 if final or late else 4))
    result.append((arrive, _gate(arrive, end, swing), target, max(45, v-(6 if late else 2))))
    return result


def _reprise(notes, call, bar, chord, keys, gaps, swing):
    """Turn a repeated four-bar call round without rewriting its opening."""
    if (not chord or not 3 <= len(notes) <= 5 or len(notes) != len(call)
            or any(t != old or t % 1 or d < 1 for (t, d, *_), (old, *_) in zip(notes, call))):
        return notes
    at, held, pitch, velocity = notes[-1]
    pick, length, before, strength = notes[-2]
    if (pitch % 12 not in chord or at < 6 or at - pick < 2
            or at + held > bar.cut or pick + length > at):
        return notes
    # Return the last *rhythm* the player heard in the verse. On the
    # opening hook it comes from the answer or the cue's own syncopation.
    # Keep the last note on the chord and the previous two attacks intact.
    limit = drums.apply_swing(bar.cut, swing)
    for gap in gaps:
        if gap == at-pick or not 2 <= gap <= 6:
            continue
        if bar.final_hook or len(notes) == 3:
            # Let the last answer come in across a different subdivision.
            landing = pick + gap
            start = drums.apply_swing(landing, swing)
            duration = min(held, round(limit-start-.25, 4))
            if (abs(landing - at) > 2 or duration < 1.1
                    or _gate(pick, landing, swing) < length
                    or _clash(landing, landing+duration, pitch, keys)):
                continue
            return notes[:-1] + [(landing, duration, pitch, min(116, velocity+4))]
        # A softer pickup can anticipate beat four. Never move a passing
        # tone onto the strong beat or spill it into the next downstroke.
        pickup = at - gap
        previous, dur, *_ = notes[-3]
        if (abs(pickup - pick) > 2 or pickup-previous < 2 or _gate(previous, pickup, swing) < dur
                or pickup % 4 == 0 and before % 12 not in chord):
            continue
        gate = min(length, _gate(pickup, at, swing))
        if gate >= .9 and not _clash(pickup, pickup+gate, before, keys):
            return notes[:-2] + [(pickup, gate, before, max(1, strength-8)), notes[-1]]
    # With no safe new rhythm, leave one breath before the destination
    # rather than fill the gap or displace a chord tone.
    if len(notes) >= 4 and not bar.final_hook and notes[-3][2] != pitch:
        return notes[:-2] + [notes[-1]]
    return notes


def _verse_pickup(note, call, chord, keys, bar, swing):
    """Approach one repeated single using the tail of the refrain, in the verse chord."""
    from .verse_theme import safe_tones
    t, held, pitch, strength = note
    if not chord or t % 1 or held < 2 or t+held > bar.cut:
        return
    # Never start another phrase on the downbeat. A brief lead-in, played
    # more softly than the established accent, leaves the original release.
    a, b = call[-2:]
    gap = b[0]-a[0]
    if gap % 1 or not 2 <= gap <= 4 or t-gap < 2:
        return
    rise = b[2]-a[2]
    if not 1 <= abs(rise) <= 7:
        return
    start = t-gap
    held_keys = {m for u,d,m,_ in keys if u < t and u+d > start}
    tones = safe_tones(chord, held_keys, max(49, pitch-5), min(84, pitch+5))
    # On the second verse approach from the other side when possible.
    direction = rise if bar.visit % 2 else -rise
    steps = [m for m in tones if (m-pitch)*direction > 0 and m not in held_keys]
    if not steps:
        return
    target = min(steps, key=lambda m: abs(m-pitch-direction))
    duration = min(_gate(start, t, swing), max(.95, min(a[1], 2.25)))
    if duration >= .9:
        return start, duration, target, max(1, strength-12)


def _returns(plan, chart, line, replies, keys, solos, swing):
    """Link earlier verse fragments and the B half of a full instrumental hook."""
    design = plan["design"]
    rhythm = plan.get("rhythm") or {}
    if (design.get("hook_returns") != 1 or plan.get("fixed_harmony")
            or design.get("section_parts") or design.get("omit_parts")
            or voices.backing(plan.get("idea")) or songcraft.active(plan, "trade_leads")
            or (rhythm.get("hook_edits") and rhythm.get("hook_touch") != 1)):
        return
    open_hook = songcraft.active(plan, "open_hook")
    gaps, hook, singles = [], [], set()
    answered = None
    for i in sorted(line):
        bar, chord, parts = chart[i]
        if i in solos or bar.cut < 12:
            continue
        notes = line[i]
        if bar.role == "Hook" and bar.i == 0:
            hook = notes
            singles.clear()
        if bar.role == "Verse" and len(notes) == 1 and len(hook) >= 3:
            pitch = notes[0][2]
            if (pitch in singles and 4 <= bar.i < bar.size-2 and bar.visit != answered
                    and "melody_soft" in parts and not replies.get(i)
                    and not design.get("verse_theme") and not design.get("verse_lead")
                    and not any(t+d > 16 for t,d,*_ in line.get(i-1, [])+replies.get(i-1, []))):
                pickup = _verse_pickup(notes[0], hook, chord, keys.get(i, ()), bar, swing)
                if pickup:
                    line[i] = [pickup, notes[0]]
                    answered = bar.visit
            singles.add(pitch)
        if bar.role == "Verse" and len(notes) == 2:
            space = notes[1][0]-notes[0][0]
            if 2 <= space <= 6 and not space % 1:
                gaps = [space, *gaps[:2]]
        if (open_hook or bar.role != "Hook" or bar.i != 4 or bar.size < 8 or "melody" not in parts
                or i-4 in solos or replies.get(i) or any(t+d > 16 for t,d,*_ in replies.get(i-1, ()))):
            continue
        call = line.get(i-4, ())
        if not call:
            continue
        # The cue's last interval is the one being varied. Borrow the
        # spacing immediately before it or the distance in the answer.
        rhythm = list(gaps)
        for phrase in (line.get(i-3, ()), call[:-1]):
            rhythm.extend(b[0]-a[0] for a,b in zip(phrase, phrase[1:]) if not (b[0]-a[0]) % 1)
        line[i] = _reprise(notes, call, bar, chord, keys.get(i, ()), rhythm, swing)


def hooks(plan, score, chart):
    """Finish the written lead before the harmony player chooses parallel notes."""
    if not score["melody"]:
        return
    tail = vocal_backing.after_take(plan)
    if tail is None:
        if not active(plan):
            return
    elif (plan.get("density") == "original" or plan.get("songbook")
          or {"melody", "counter", "chords"}.intersection(plan.get("edited_parts", ()))):
        return
    line = _lane(score["melody"])
    replies, keys = _lane(score["counter"]), _lane(score["chords"])
    solos = set(getattr(score["melody"], "solos", ())) | set(getattr(score["counter"], "solos", ()))
    pcs = theory.scale_notes(plan["root"], plan["scale"])
    scale = [m for m in range(49, 87) if m % 12 in pcs]
    swing = drums.swing_for(plan)
    motif = (plan.get("design") or {}).get("motif", plan["seed"])
    # A fitted singer gets to state the idea first. The first instrumental
    # return establishes its complete answer. Develop only later returns.
    first = None
    if tail is not None:
        first = next((i for i, (b, _, _) in enumerate(chart)
                      if i >= tail and b.role == "Hook" and b.i == 0), len(chart))
    register = {}
    for i, notes in line.items():
        bar = chart[i][0]
        if bar.role == "Hook" and i not in solos:
            register.setdefault(bar.visit, []).extend(m for _, _, m, _ in notes)
    for i, notes in line.items():
        bar, chord, parts = chart[i]
        if (bar.role != "Hook" or "melody" not in parts
                or i in solos or bar.i % 4 not in (2, 3)):
            continue
        third = bar.i % 4 == 2
        if first is not None:
            if i - bar.i <= first:
                continue
            # The voice's two-bar call keeps every accent. If the fourth
            # bar belongs to the answering instrument, land in bar three.
            fourth = i + int(third)
            prefer_third = (len(line.get(fourth, ())) < 2 or fourth in solos
                            or bar.i < 4 and not bar.final_hook)
        else:
            if not (bar.visit or bar.phrase) or bar.final_hook and not bar.phrase and bar.size >= 8:
                continue
            # Reserve the last bar for a named exchange, independent of the
            # timing of this particular performance of the other player's part.
            prefer_third = ((motif + bar.phrase + bar.visit) % 2 == 0 and not bar.final_hook
                            or "counter" in parts)
        if third != prefer_third:
            continue
        # Keep a low guitar below the high harmony player's register.
        pitches = register[bar.visit]
        bounds = (max(48, min(pitches)-2), min(84, max(pitches)+(2 if max(pitches) > 61 else 0)))
        # With a narrow sung range the same passing tone may be the only
        # way to reach the last chord. Sustain the final approach instead
        # of playing the previous return's little run twice.
        hold = first is not None and bar.final_hook and bar.last
        line[i] = _resolve(notes, bar, chord, scale, replies.get(i, ()), keys.get(i, ()),
                           motif, swing, bounds, allow_turn=not hold)
    if tail is None:
        _returns(plan, chart, line, replies, keys, solos, swing)
    _print(score["melody"], line)


def connect(plan):
    return (active(plan) and not plan.get("fixed_harmony") and not plan["design"].get("omit_parts")
            and plan.get("chord_rhythm") != "arp" and not (plan.get("playing") or {}).get("train")
            and not re.search(r"\b(?:staccato|stop[ -]time|sparse|choppy|very short|bass only|"
                              r"drums only|just drums|no chords|no keys)\b", plan.get("idea") or "", re.I))


def _empty_bar(bar, chord, last_note, future, swing, motif):
    """One quiet note, or lean from a common tone into a new chord tone."""
    common = chord & future
    pcs = set(bar.guides) or common or chord
    high = phrases.nearest(last_note, pcs, 55, 69)
    if bar.last:
        # Leave the downbeat to the bass. A quiet pickup with a short
        # release heads into the refrain without concealing a written cut.
        return [(4, _gate(4, 13, swing), high, 53)] if bar.cut == 16 else []
    close = bar.cut < 16 or bar.i % 4 == 3
    t = (0, 2, 0, 6)[(bar.phrase + bar.visit + motif) % 4]
    if bar.cut-t < 4:
        return []
    answer = chord-{high % 12}
    if close and answer and t <= 2 and bar.cut >= 13 and (bar.phrase + bar.visit) % 2:
        landing = phrases.nearest(high + (2 if high <= 60 else -2), answer, 53, 70)
        return [(t, _gate(t, 8, swing), high, 57),
                (8, _gate(8, min(bar.cut, 14), swing), landing, 51)]
    return [(t, _gate(t, min(bar.cut, t+10), swing), high, 56)]


def _hold_inner(strokes, bar, swing, motif, fingers, solo):
    """Keep a string or inside voice sounding through an otherwise empty beat."""
    if not strokes or bar.cut < 8:
        return strokes
    late = (bar.i + bar.visit + motif) % 3 == 1
    groups = sorted({t for t, *_ in strokes})
    if len(groups) > 4:
        return strokes
    if not solo and len(groups) > 2:
        return strokes
    # Choose from the actual chord grip. Other fingers can continue the
    # short strum. Release before striking the same string again.
    held = list(strokes)
    for j, start in enumerate(groups):
        end = groups[j+1] if j+1 < len(groups) else bar.cut
        if end-start < 4.5:
            continue
        row = [(idx, m) for idx, (t, _, m, _) in enumerate(strokes) if t == start and 50 <= m <= 74]
        if not row:
            continue
        k, pitch = min(row, key=lambda n: (n[1] % 12 not in bar.guides, abs(n[1]-(63 if late else 58))))
        t, d, m, v = strokes[k]
        if d >= end-start-1:
            continue
        string = fingers.get((16*bar.absolute+t, pitch))
        if string is not None:
            # A different string may answer over the sounding one.
            end = min([bar.cut]+[s for s, _, p, _ in strokes if s > t
                                and fingers.get((16*bar.absolute+s, p)) == string])
        length = _gate(t, min(end, t+(10 if solo or late else 6)), swing)
        if length > d+.5:
            held[k] = t, length, m, max(44, v-5)
    return held


def _piano_echo(plan, chart, keys, lines, replies, swing):
    """Recall a hook interval in a long verse rest, on the backing keyboard."""
    from . import key_answers, verse_theme
    # This is part of the written verse. The later "Phrase intro and verse
    # chords" player can change its articulation without rewriting pitches.
    if (plan["design"].get("player_replies") != 1 or not plan.get("melody")
            or not songcraft.available(plan, "key_answers") or plan["design"].get("section_parts")
            or not key_answers.requested(plan.get("idea"))
            or plan["sounds"]["chords"] not in ("live:piano", "live:grand", "live:felt",
                                                  "live:c5grand", "live:stage73", "live:fmkeys")):
        return
    first, interval, gap, strength = verse_theme._gesture(plan)
    if not any(m != first for _, _, m, _ in plan["melody"]):
        return
    motif = plan["design"]["motif"]
    occupied = set(lines) | set(replies)
    last = -8
    for i, (bar, chord, parts) in enumerate(chart):
        # One short statement per half verse, with a full bar of vocal
        # space on either side. Never play into a break or a player edit.
        if (bar.role != "Verse" or bar.size < 8 or bar.i < 3 or bar.i >= bar.size-2
                or bar.cut < 16 or i-last < 7 or not chord or not {"chords", "drums", "bass"} <= set(parts)
                or occupied.intersection((i-1, i, i+1)) or any(
                    t+d > 16 for lane in (lines, replies) for t,d,*_ in lane.get(i-2, ()))):
            continue
        bed = keys.get(i, ())
        if not 1 <= len(bed) <= 2 or any(t > .2 for t, *_ in bed):
            continue
        # Keep the opening gesture's internal rhythm. On another pass,
        # change its direction and move the landing to an answering beat.
        returning = (bar.i//8 + bar.visit) % 2
        stop = (12, 10, 12, 11)[(motif+returning) % 4]
        start = stop - max(2, gap)
        if start < 4:
            continue
        # A released finger can take the same key again. Keep a small gap
        # after the damper closes, on the same swung clock as the player.
        held = {m for t,d,m,_ in bed if drums.apply_swing(t, swing)+d+.35 > drums.apply_swing(start, swing)}
        pool = [m for m in range(55, 72) if m % 12 in chord and m not in held]
        future = chart[i+1][1] or ()
        shape = -interval if returning else interval
        moves = [(abs(b-a-shape) + .5*abs(a-min(68, max(58, first))) + (b % 12 not in future), a, b)
                 for a in pool for b in pool if 2 <= abs(a-b) <= 5 and (b-a)*shape > 0
                 and not _clash(start, stop, a, bed) and not _clash(stop, 15, b, bed)]
        if not moves:
            continue
        _, a, b = min(moves)
        accent = min(68, max(52, round(strength*.68)))
        bed.extend(((start, _gate(start, min(start+3, stop), swing), a, accent-7),
                    (stop, _gate(stop, 15.5, swing), b, accent)))
        last = i


def verses(plan, score, chart):
    """Connect the rhythm section without adding a second lead to the verse."""
    if not connect(plan) or not score["chords"]:
        return
    track = score["chords"]
    fingers = getattr(track, "fingers", {})
    keys, lines, replies = map(_lane, (track, score["melody"], score["counter"]))
    swing = drums.swing_for(plan)
    motif = plan["design"]["motif"]
    for i, (bar, chord, parts) in enumerate(chart):
        if (bar.role != "Verse" or not chord or not {"drums", "chords", "bass"} <= set(parts)
                or bar.cut < 6 or i in replies):
            continue
        strokes = keys.get(i)
        future = chart[i+1][1] if i+1 < len(chart) else set()
        if strokes:
            keys[i] = _hold_inner(strokes, bar, swing, motif, fingers, i not in lines)
            if (not fingers and i not in lines and not bar.last and len(strokes) <= 2
                    and all(t == 0 for t, *_ in strokes) and bar.cut >= 14
                    and (bar.i % 2 == 1 or bar.phrase % 2 == 1 and bar.i % 4 == 2)):
                # On a stationary two-note bed, let a free finger answer
                # on the upbeat with a note the next harmony can keep.
                free = chord-{m % 12 for _,_,m,_ in strokes}
                if free:
                    t = (10, 7, 11, 6)[(bar.phrase + bar.visit + motif) % 4]
                    aim = min(68, max(57, max(m for _,_,m,_ in strokes)+3))
                    pitch = phrases.nearest(aim, (free & future) or free, 54, 70)
                    keys[i].append((t, _gate(t, min(15, t+5), swing), pitch, 53+3*(bar.i%4 == 3)))
        elif not fingers and i not in lines and bar.i:
            previous = keys.get(i-1) or ()
            near = min((m for _, _, m, _ in previous), key=lambda m: abs(m-61), default=61)
            keys[i] = _empty_bar(bar, chord, near, future, swing, motif)
    if not fingers:
        _piano_echo(plan, chart, keys, lines, replies, swing)
    _print(track, keys)


def contrast(plan, excerpt, width):
    """Rank an exchange on the existing audition, without rendering more bars.

    Keep an identifiable call. Listen for a changed rhythmic answer, not
    just a different pitch over the exact same set of onsets. Ignore small
    variations in velocity and microtiming. One short rest is welcome.
    """
    if (not active(plan) or width < 64 or plan["design"].get("omit_parts")
            or plan["design"].get("section_parts") or plan.get("fixed_harmony")
            or (plan.get("rhythm") or {}).get("hook_edits")):
        return 0.
    phrases = [[] for _ in range(width//32)]
    for s, d, note, _ in excerpt["melody"]:
        if 0 <= s < width:
            phrases[int(s//32)].append((round((s%32)*2), note))
    score = 0.
    if len(phrases) == 4 and all(phrases):
        a, b, c, d = phrases
        def timing(line):
            return tuple(t for t, _ in line)
        def contour(line):
            return tuple((p > q)-(p < q) for (_,q),(_,p) in zip(line,line[1:]))
        if (a,b) == (c,d):
            score -= .52
        elif timing(a) == timing(c) or len(a) >= 3 and contour(a) == contour(c):
            score += .19*(b != d) + .12*(timing(b) != timing(d))
        if len(set(map(timing,phrases))) == 1:
            score -= .24
        # A short response every two bars is a hook. Four exact repeats
        # including the answering player leave no sense of development.
        if len(set(map(tuple,phrases))) == 1:
            score -= .25
    if getattr(excerpt, "verse", None) is not None:
        # Estimate the holes in the pitched bed, ignoring release tails.
        # Only the first three bars count. The fourth can be a pickup or
        # an intentional stop before the next section.
        end = width + 48
        spans = sorted((t, min(end,t+d)) for part in ("bass", "chords", "melody", "counter")
                       for t,d,*_ in excerpt[part] if width <= t < end)
        stop = width
        silence = 0.
        for t, release in spans:
            silence += max(0., t-stop-6)
            stop = max(stop,release)
        silence += max(0., end-stop-6)
        score -= min(.58, .055*silence)
    return score
