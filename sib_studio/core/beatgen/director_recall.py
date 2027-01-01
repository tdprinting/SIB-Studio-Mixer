"""Bring a two-bar idea back in the song's own key, register and rhythm."""
from __future__ import annotations

import re
from collections import Counter

from . import director_band, director_intro, director_score, drums, registers, theory

_ASK = re.compile(r"\b(?:(?:bring|call) (?:back (?:the )?(?:opening|intro)|(?:the )?(?:opening|intro) back)"
                  r"|(?:repeat|recall|reprise|return to) (?:the )?(?:opening|intro)"
                  r"|(?:recurring|returning|repeating) (?:theme|motif|intro|figure|melody))\b")
_SKIP = re.compile(r"\b(?:(?:avoid|no|without|skip|never|don't|do not) (?:a |the )?(?:repeats?|repetition|"
                   r"reprises?|recall|return|recurring|returning|repeating|bring|repeat the intro|repeat the opening)"
                   r"|(?:intro|opening) (?:only once|just once)|through composed)\b")
_ROLES = ("Intro", "Verse", "Hook", "Bridge", "Outro")


def request(idea):
    text = " ".join((idea or "").casefold().replace("’", "'").split())
    if _SKIP.search(text):
        return False
    if _ASK.search(text):
        return True


def choose(plan, ask, source):
    d = plan["director"]
    requested = request(plan.get("idea"))
    script = d.get("staging")
    if (not script or not d.get("layout") or d["layout"][0][0] != "Intro" or d["layout"][0][1] < 2
            or not director_intro.free(plan) or ask.get("keep") or ask.get("story") or ask.get("figure") == "off"
            or ask.get("hold_first") or requested is False):
        return
    measured = (source or {}).get("recall")
    # When adapting only the playing style, borrow the role rather than
    # the absolute location of the return in the other song.
    roles = Counter()
    if measured and not d.get("form"):
        for start, n, code, _ in source["shape"]["sections"]:
            if any(start <= i < start+n for i in measured):
                roles[_ROLES[code]] += 1
    if not requested and not measured and (source or not d.get("prelude")):
        return
    # An accompaniment can carry its rhythm through a verse where the
    # singer has asked for room. Don't bring a lead back over the singer.
    backing = any(i == 0 and k == "keys" for i, _, k in script["cues"])
    if not requested and d.get("riff") and not backing:
        return
    chosen = []
    start = 0
    for role, n in d["layout"]:
        end = start+n
        if role != "Intro" and not (role == "Verse" and ask.get("room") and not backing):
            if measured and d.get("form") and not requested:
                slots = [i for i in measured if start <= i < end-1]
            elif ((roles[role] and not requested) or
                  ((requested or not measured) and role in ("Hook", "Bridge", "Outro"))):
                slots = range(start, end-1, 8)
            else:
                slots = ()
            # The tag takes at most the first half of a four-bar exchange.
            # Let the band develop its answer on the other half.
            for i in slots:
                if not chosen or i-chosen[-1] >= 4:
                    chosen.append(i)
        start = end
    if chosen:
        d["recall"] = chosen


def _fit(line, area, source, target, other, i, lane, bounds, swing, weight, end):
    """Keep the contour and articulation. Fit a changed chord as a unit."""
    root = source.root_pc
    bar, chord, _ = target
    lo, hi = bounds
    shift = (bar.root_pc-root+5) % 12-5
    allowed = set(chord).union(bar.guides)
    result = []
    for t, length, midi, v in line:
        at = i*16+t % 16
        audible = drums.apply_swing(at, swing)
        span = min(length, i*16+end-audible-.19)
        if span < .15:
            continue
        # Preserve a passing tone on the original harmony. Don't move
        # dissonant extensions up to the next chord with a fixed interval.
        goal = midi+shift
        extension = (not shift and midi % 12 in area and
                     (lane == "melody" or length <= 3. or midi % 12 in bar.guides))
        limit = 5 if lane == "chords" else 3
        near = []
        for s, duration, p, *_ in other+result:
            start = drums.apply_swing(s, swing)
            if min(audible+span, start+duration)-max(audible, start) > .12:
                near.append(p)
        choices = [p for p in range(max(lo, goal-limit), min(hi, goal+limit)+1)
                   if (p % 12 in allowed or (extension and p == goal))
                   and all(abs(p-k) > 1 and (p-k) % 12 not in (1, 11) for k in near)]
        if not choices:
            continue
        pitch = min(choices, key=lambda p: (abs(p-goal), abs(p-midi)))
        result.append((at, round(span, 3), pitch, min(110, max(27, round(v*weight)))))
    return result


def play(plan, out, chart, rows):
    """Perform the return on one existing part, with the rhythm section intact."""
    d = director_score.read(plan)
    places = d.get("recall")
    if (not places or len(chart) < 4 or not director_intro.free(plan)
            or (plan.get("design") or {}).get("player_edits") or not d.get("staging")):
        return
    actions = {i: a for start, n, a in d["staging"]["cues"] for i in range(start, start+n)}
    voices = {k: director_band._by_bar(out[k], len(chart)) for k in ("chords", "melody", "counter")}
    if any(voices["counter"][:2]) or any(bar.role != "Intro" for bar, *_ in chart[:2]):
        return
    lane = "chords" if actions.get(0) == "keys" or not any(voices["melody"][:2]) else "melody"
    keys = lane == "chords"
    if keys and not director_band.supports_score(plan):
        return
    notes = out[lane]
    solos = {i for k in voices for i in getattr(out[k], "solos", ())}
    if solos.intersection((0, 1)):
        return
    # The comparison player can select a later hook. Keep the written
    # opening on every pass unless a return was explicitly requested.
    keep_call = d.get("opening") or d.get("riff") or d.get("theme") and not request(plan.get("idea"))
    model = voices[lane][:2]
    if not keys and d.get("string_touch") == "finger":
        # The bass player is in now. The guitar only needs its upper
        # strings. Leave the picked thumb and inner string in the intro.
        fingers = getattr(notes, "fingers", {})
        model = [[n for n in hand if (n[0], n[2]) not in fingers] for hand in model]
    if (not all(model) or any(len(n) != 4 for line in model for n in line) or
            any(len(line) > (9 if keys else 7) for line in model)):
        return
    bounds = (registers.bounds(plan["sounds"][lane], (46, 80)) if keys
              else registers.lead_bounds(plan["sounds"][lane]))
    swing = drums.swing_for(plan)
    area = theory.scale_notes(plan["root"], plan["scale"])
    changed = False
    for place in places:
        if place+1 >= len(chart):
            continue
        for j, phrase in enumerate(model):
            i = place+j
            bar, chord, seats = chart[i]
            tag = actions.get(i)
            end = min(bar.cut, rows[i][-1])
            strength = rows[i][2 if keys else 3]
            if (i in solos or not strength or end < 12 or not chord or bar.root_pc is None
                    or chart[j][0].root_pc is None or bar.last or bar.role in ("Intro", "Pre-Hook")
                    or not director_score._open_lane(plan, bar, lane, seats)
                    or tag in ("bare", "floor", "tail", "fade")
                    or any(a <= i < b for a, b in d.get("breaks", ()))
                    or not keys and (tag in ("answer", "keys", "distant")
                       or bar.role == "Hook" and bar.i < 2 and keep_call)):
                continue
            front = voices[lane][i]
            if keys and (not front or tag == "expose"):
                continue
            support = voices["melody" if keys else "chords"][i]+voices["counter"][i]
            if not keys and (voices["counter"][i] or len(support) > 7):
                continue
            sparse = bar.role == "Verse"
            keep_time = (not support and d.get("prelude") and d["prelude"][3] == 2
                         and d["prelude"][1] >= 3 and len({round(t) for t, *_ in phrase}) <= 4)
            if keys and sparse and not keep_time and len(phrase) > 3 and phrase[-1][0] % 16 >= 8:
                phrase = [n for n in phrase if n[0] % 16 < 8]
                if not phrase:
                    continue
            if not keys and sparse:
                # Leave the rest of the bar to the singer. A two-note
                # answer is enough to call the opening to mind.
                if len(phrase) >= 3 and phrase[0][2] == phrase[1][2] != phrase[-1][2]:
                    phrase = [phrase[0], phrase[-1]]
                else:
                    phrase = phrase[:2]
            if not front and len(phrase) > (2 if sparse else 3):
                continue
            if not phrase or len({round(t) for t, *_ in support+front}) >= 8:
                continue
            weight = .82 if sparse else .98
            if front:
                desired = max(n[3] for n in front)/max(n[3] for n in phrase)
                weight = min(1.38, max(.77, desired))
            elif strength == 1:
                weight = .78
            turn = _fit(phrase, area, chart[j][0], chart[i], support, i, lane, bounds, swing, weight, end)
            if not turn or len(turn)*2 < len(phrase):
                continue
            if keys and bar.guides:
                old = {p % 12 for _, _, p, *_ in front}.intersection(bar.guides)
                if old and not old.intersection(p % 12 for _, _, p, _ in turn):
                    continue
            if len({round(t) for t, *_ in support+turn}) > (6 if sparse else 8):
                continue
            voices[lane][i] = turn
            if not keys and tag == "expose" and not any(rows[i][:2]) and not bar.guides:
                voices["chords"][i].clear()
            changed = True
    if changed:
        for part in (("chords",) if keys else ("chords", "melody")):
            _replace(out[part], voices[part])


def _replace(notes, bars):
    notes[:] = [n for line in bars for n in line]
    for attr in ("roles", "fingers"):
        if hasattr(notes, attr):
            keep = {(n[0], n[2]) for n in notes}
            mapping = getattr(notes, attr)
            setattr(notes, attr, {key: v for key, v in mapping.items() if key in keep})
