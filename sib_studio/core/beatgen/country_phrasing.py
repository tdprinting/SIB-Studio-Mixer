"""Country lead phrasing for the singer, fiddle and harmonica."""
from __future__ import annotations

from . import songcraft


def answer(plan, bar, chord, line, earlier):
    """Leave room for the thumb pattern and answer a repeated two-bar call."""
    if (len(line) < 3 or bar.last or not chord or bar.role not in ("Verse", "Hook")
            or (plan.get("design") or {}).get("country_lines") != 1
            or plan.get("fixed_harmony") or plan.get("custom_sections") or plan.get("songbook")
            or plan.get("vocal_fit") or "chords" in plan.get("edited_parts", ())
            or plan["sounds"]["melody"] not in ("live:solo", "live:harmonica")
            or songcraft.profile(plan) not in ("brushes", "porch")):
        return line
    from . import drums, phrases
    t, d, m, v = line[0]
    end, length, goal, level = line[-1]
    if m % 12 not in chord or end+length > bar.cut+.001:
        return line
    if bar.role == "Verse":
        # Let the player carry one long tone under the lyric before
        # answering it. Preserve both anchors and the entire next bar.
        if (bar.i % 4 != 2*((plan["arrangement_seed"]+bar.phrase+bar.visit) % 2)
                or end-t < 5 or end-t > 11 or abs(goal-m) > 7):
            return line
        hold = min(end-t-.4, 6.75)
        if goal == m:
            # Keep an inside step, avoiding two identical long notes.
            if len(line) < 4 or line[-2][2] == goal:
                return line
            hold = min(hold, line[-2][0]-t-.12)
        if hold < 2.4:
            return line
        reply = line[-2:] if goal == m else line[-1:]
        shaped = [(t, hold, m, max(1, v-8)), *reply]
    else:
        if (bar.i not in (2, 4) or bar.i == 2 and not bar.visit
                or len(earlier) < 2 or d < 3.5 or end-t < 6
                or any((s, k) != (a, b) for (s, _, k, _), (a, _, b, _)
                       in zip(line[:2], earlier[:2]))):
            return line
        # A second bow stroke or breath takes the place of the second
        # high leap. Save a scale approach for the closing chorus.
        if bar.final_hook and bar.i == 4 and 2 <= abs(goal-m) <= 5:
            scale = phrases.pitches(plan["root"], plan["scale"])
            steps = [n for n in scale if min(m,goal) < n < max(m,goal)]
            if not steps:
                return line
            near = min(steps, key=lambda n: abs(n-goal))
            shaped = [(t, end-t-2.12, m, v), (end-2, 1.88, near, max(1,v-12)), line[-1]]
        elif (bar.visit+bar.i//2+plan["arrangement_seed"]) % 2:
            shaped = [(t+2, d-2, m, max(1,v-5)), *line[1:]]
        elif goal != m and abs(m-goal) <= 7:
            shaped = [(t, min(end-t-.45, 7.5), m, v), (end, length, goal, max(1,level-4))]
        else:
            return line
    return songcraft._release(shaped, bar.cut, drums.swing_for(plan), plan["bpm"])


def cadence(plan, bar, source, chord, vocal, feature=False):
    """Keep one vowel when the final country resolution supersedes a turn.

    vocal_phrasing.ending splits the last source note into A–B–A. On the
    last chorus country.refrain lands early, replacing B–A with A. A second
    attack on that pitch starts a new syllable in singing._phrases. Tie only
    the two pieces of that one source note, after harmony has been written.
    """
    if ((plan.get("design") or {}).get("country_phrasing") != 1
            or bar.role != "Hook" or not bar.final_hook or not bar.last or bar.i % 8 != 7
            or feature or not source or not chord or not (plan.get("vocal_hook") or {}).get("vary")
            or plan.get("fixed_harmony") or plan.get("custom_sections")
            or {"counter", "melody", "chords"}.intersection(plan.get("edited_parts", ()))
            or not songcraft.sung_country(plan)):
        return vocal
    leads = [i for i, n in enumerate(vocal) if n[4] == "lead"]
    if len(leads) < 2:
        return vocal
    i, j = leads[-2:]
    t, d, m, v, role = vocal[i]
    u, length, pitch, level, _ = vocal[j]
    # Separate source attacks, breaths, accented repeats and passing notes
    # keep their articulation. Neither the chart nor a soloist follows us.
    start, duration, _, _ = source[-1]
    if (t != start or not start < u < start+duration or pitch != m or m % 12 not in chord or level > v
            or abs(t+d-u) > .00001 or u+length > bar.cut+.00001):
        return vocal
    held = (t, round(u+length-t, 5), m, v, role)
    return [*vocal[:i], held, *vocal[i+1:j], *vocal[j+1:]]
