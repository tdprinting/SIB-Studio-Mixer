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
