"""Place instrumental phrases where their players can connect the notes."""
from __future__ import annotations

from itertools import groupby

from . import drums, voices


# Singing glasses are recorded from Eb5 up. A banjo loses the attack of
# the wound strings when its highest sample is pitched up another octave.
# The cello speaks most clearly under the lead, above the bass player's hand.
_RANGES = {
    "live:glass": (70, 89),
    "live:ocarina": (66, 86),
    "live:cello": (48, 68),
    "live:banjo": (54, 75),
    "live:mando": (55, 88),
    "live:harmonica": (60, 84),
    "live:flute": (60, 86),
    "live:solo": (55, 86),
    "live:clarinet": (54, 79),
    "live:horn": (48, 77),
    "live:trumpet": (57, 82),
}


def bounds(sound, default=(52, 87)):
    return _RANGES.get(sound, default)


def lead_bounds(sound):
    """Allow a connected pickup to reach the next lower sample by a few semitones."""
    low, high = bounds(sound, (52, 85))
    return low - {"live:glass": 3, "live:ocarina": 2}.get(sound, 0), high


def pickup(plan, line, following):
    """Fold a last pickup toward the next sung line's instrumental answer."""
    if not line or not following:
        return
    start, length, pitch, level = line[-1]
    t, _, goal, _ = following[0]
    sw = drums.swing_for(plan)
    gap = 16+drums.apply_swing(t, sw)-drums.apply_swing(start, sw)-length
    if gap*15/plan["bpm"] >= .24 or abs(goal-pitch) <= 7:
        return
    low, high = bounds(plan["sounds"]["melody"], (55, 81))
    # A fill of two or more notes can move together. Preserve the
    # contour, the original attacks and the notes of the written chord.
    shift = 12 if goal > pitch else -12
    if abs(goal-pitch-shift) > 7 or not all(low <= m+shift <= high for _,_,m,_ in line):
        return
    line[:] = [(s, d, m+shift, v) for s,d,m,v in line]


def _place(line, start, end, low, high, ringing=None, *, player=None, left=None, right=None):
    """Choose octaves for one connected figure, keeping every note and attack."""
    # Keep the original shape whenever the whole figure can move together.
    # Only fold within a figure when that avoids a sudden register break.
    leap = 24 if player else 2.5
    bottom = lead_bounds(player)[0] if player else low
    paths = {None: (0, ())}
    for i in range(start, end):
        t, _, key, _ = line[i]
        held = (ringing or {}).get(t, ())
        choices = {}
        for note in range(bottom+(key-bottom) % 12, high+1, 12):
            move = abs(note-key)/12
            if bottom < low:
                # The top recorded zone blooms much louder. Stay in the
                # middle when two octaves fit, with a little room below
                # the normal range for a pickup that would otherwise jump.
                move += 6*max(0, low-note) + 9*max(0, low-2-note) + .75*max(0, note-high+4)
            if any(abs(m-note) in (1, 13) for m in held):
                move += 8
            if i == start and left is not None:
                move += leap*max(0, abs(note-left)-7)
            if i == end-1 and right is not None:
                move += leap*max(0, abs(note-right)-7)
            def cost(previous):
                if previous is None:
                    return move
                jump = abs(note-previous)
                change = (note-key) != (previous-line[i-1][2])
                return move + 1.5*change + leap*max(0, jump-7) + 4*max(0, jump-9)
            choices[note] = min((price+cost(k), (*path,note)) for k, (price,path) in paths.items())
        paths = choices
    _, best = min(paths.values())
    for i, key in enumerate(best, start):
        t,d,_,v = line[i]
        line[i] = t,d,key,v


def _ringing(plan, score, swing):
    """Keep a cross-bar octave change clear of a harp or piano still ringing."""
    if (plan["design"].get("line_spacing") != 1 or not plan.get("humanize")
            or plan.get("custom_sections") or "melody" in plan.get("edited_parts", ())):
        return {}
    from . import performance
    tails = {}
    for bar, group in groupby(score["melody"], key=lambda n: int(n[0]//16)):
        line = [(t % 16, d, m, v) for t,d,m,v in group]
        notes = performance.held_lead(plan, line, swing)
        if notes:
            tails[bar] = notes
    held = {}
    for t, *_ in score["counter"]:
        at = drums.apply_swing(t % 16, swing)
        for a, b, pitch in tails.get(int(t//16), ()):
            # Even a tenth of a second of a close minor second rings
            # against a flute attack. Ignore only the very short overlap
            # at the damper, where the humanized onset can clear it.
            if a <= at and b-at >= .075*plan["bpm"]/15:
                held.setdefault(t, []).append(pitch)
    return held


def lead(plan, score, chart):
    """Connect the opening and closing phrases and keep high soloists in range."""
    design = plan.get("design") or {}
    if (plan.get("density") == "original" or plan.get("reference") or plan.get("sketch")
            or plan.get("instrument_clip") or "melody" in plan.get("edited_parts", ())):
        return
    sound = plan["sounds"]["melody"]
    # The banjo crosses strings on purpose. Octave-folding a single pluck
    # would reverse the thumb and the high string of an alternating roll.
    if sound == "live:banjo":
        return
    high_voice = design.get("lead_register") == 1 and sound in ("live:glass", "live:ocarina")
    bookends = design.get("theme_register") == 1
    if not high_voice and not bookends:
        return
    line = score["melody"]
    solos = set(getattr(line, "solos", ())) | set(getattr(score["counter"], "solos", ()))
    low, high = bounds(sound, (52, 85))
    swing = drums.swing_for(plan)
    rest = (.28 if high_voice else .34)*plan["bpm"]/15
    singing = voices.active(plan)
    edges = []

    def breath(t, d, u):
        # A wind player sustains a connected note longer than the written
        # gate. Don't move the second note up an octave in that extra time.
        if (high_voice and sound == "live:ocarina" and plan.get("humanize")
                and u-t < max(5., d+2.)):
            from .performance import FEELS
            feel = plan.get("player_feel") or design.get("feel")
            if feel in FEELS:
                d *= 1. + plan["humanize"]**.5*max(0., FEELS[feel][1]*1.05-1.)
        return drums.apply_swing(u, swing)-drums.apply_swing(t, swing)-d

    def adjacent(i, j):
        if not 0 <= j < len(line) or line[j][0]//16 in solos:
            return
        t, d, *_ = line[min(i, j)]
        u = line[max(i, j)][0]
        # A sustained final hook note can ring past its written release.
        # A glass player with a short gate can have time to change octaves
        # here instead of halfway through the next connected figure.
        into_outro = (chart[int(line[i][0]//16)][0].role == "Outro"
                      and chart[int(line[j][0]//16)][0].role != "Outro")
        distance = .34*plan["bpm"]/15 if into_outro else rest
        if into_outro and sound == "live:glass" and plan.get("humanize"):
            from .performance import FEELS
            feel = plan.get("player_feel") or design.get("feel")
            if feel in FEELS:
                d *= 1. + plan["humanize"]**.5*(FEELS[feel][1]-1.)
                distance = rest
        if breath(t, d, u) < distance:
            return line[j][2]

    start = 0
    while start < len(line):
        t, d, key, _ = line[start]
        index = int(t//16)
        bar = chart[index][0]
        edge = bar.role in ("Intro", "Outro")
        if index in solos or not (bookends if edge else high_voice):
            start += 1
            continue
        # A sung answer can continue from a hook into the next verse.
        # An instrumental opening must stay the same when the hook returns.
        # Limit the lookahead to the phrase also available when ranking.
        limit = index+4
        if edge or not singing:
            limit = min(limit, index+bar.size-bar.i)
        if not singing and bar.role == "Hook" and bar.i < 2:
            limit = index+2-bar.i
        end = start+1
        adjust = not low <= key <= high
        while end < len(line):
            u, w, pitch, _ = line[end]
            if (u//16 >= limit or u//16 in solos
                    or not edge and chart[int(u//16)][0].role in ("Intro", "Outro")
                    or breath(t, d, u) >= rest):
                break
            adjust |= not low <= pitch <= high or abs(pitch-key) > 7
            t, d, key = u, w, pitch
            end += 1
        if edge:
            edges.append((start, end, adjust))
        else:
            left = adjacent(start, start-1) if bar.i else None
            if adjust or left is not None and abs(line[start][2]-left) > 7:
                _place(line, start, end, low, high, player=sound, left=left)
        start = end
    # Move the pickup towards the finished hook, never the hook towards a
    # pickup that the artist can mute independently in the structure editor.
    for start, end, adjust in edges:
        left = adjacent(start, start-1)
        right = adjacent(end-1, end)
        if (adjust or left is not None and abs(line[start][2]-left) > 7
                or right is not None and abs(line[end-1][2]-right) > 7):
            _place(line, start, end, low, high, player=sound, left=left, right=right)


def replies(plan, score):
    """A new reply may cross a bar line. A rest gives the player time to move."""
    if ((plan.get("design") or {}).get("reply_register") != 1 or voices.active(plan)
            or plan.get("density") == "original" or plan.get("sketch") or plan.get("reference")
            or plan.get("instrument_clip") or "counter" in plan.get("edited_parts", ())):
        return
    line = score["counter"]
    low, high = bounds(plan["sounds"]["counter"])
    solos = set(getattr(line, "solos", ())) | set(getattr(score["melody"], "solos", ()))
    swing = drums.swing_for(plan)
    rest = .26*plan["bpm"]/15
    start = 0
    ringing = None
    while start < len(line):
        t, d, key, _ = line[start]
        if t//16 in solos:
            start += 1
            continue
        end = start+1
        adjust = not low <= key <= high
        while end < len(line):
            u, w, following, _ = line[end]
            if u//16 in solos or drums.apply_swing(u, swing)-drums.apply_swing(t, swing)-d >= rest:
                break
            adjust |= not low <= following <= high or abs(following-key) > 9
            t, d, key = u, w, following
            end += 1
        if adjust:
            if ringing is None:
                ringing = _ringing(plan, score, swing)
            _place(line, start, end, low, high, ringing)
        start = end
