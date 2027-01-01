"""Choose a hand position and release for a struck lead before writing its answers."""
from __future__ import annotations

import re
from statistics import median

from . import registers


_METAL = ("live:vibes", "live:kalimba", "live:marimba", "live:handpan", "live:chimes",
          "live:dantranh", "live:balafon", "live:pizz", "live:harp", "synth:bell", "synth:pluck")
_KEYS = ("live:grand", "live:piano", "live:felt", "live:c5grand", "live:stage73",
         "live:fmkeys", "live:clavi", "live:wurli", "synth:epiano", "synth:piano")
_SOUND = (r"(?:piano|keys|bells?|mallets?|vibes|vibraphone|harp|zither|plucks?|pizzicato|chimes?|dan tranh|đàn tranh|"
            r"marimba|kalimba|handpan|balafon|clavinet|rhodes|electric piano)")
_LEAD = r"(?:lead|theme|melody|riff|hook|figure|motif|ostinato)"


def _bare(text):
    """An opening instrument idea can omit 'lead'. Leave named parts alone."""
    t = " ".join((text or "").casefold().replace("’", "'").replace("-", " ").split())
    m = re.match(r"^(?:please )?(?:(?:give me|make me|i want|i'd like) )?(?:a |some )?"
                 r"(high|higher|low|lower)(?: (?:register|octave|pitched))? "
                 r"(bells?|vibes|vibraphone|chimes?)(?: idea)?"
                 r"(?=$|[.,;!?]| (?:over|with|and)\b)", t)
    if m and not re.search(r"\b" + _LEAD + r"\b", t[m.end():]):
        return m


def request(text):
    """Don't mistake a high hat, bass instruction or keyboard split for a lead cue."""
    t = " ".join((text or "").casefold().replace("’", "'").replace("-", " ").split())
    target = (r"\b(high|higher|low|lower)(?: (?:register|octave|pitched))?(?: "
              + _SOUND + r")? " + _LEAD + r"\b|\b" + _LEAD
              + r"(?: played)? in (?:the |a )?(high|higher|low|lower) (?:register|octave)\b")
    if m := re.search(target, t):
        if re.search(r"\b(?:without|no|avoid|skip|don't|not) (?:a |the |any )?$", t[:m.start()]):
            return "native"
        return "high" if (m[1] or m[2]).startswith("high") else "low"
    if m := _bare(t):
        return "high" if m[1].startswith("high") else "low"


def eligible(plan):
    return (plan.get("sounds", {}).get("melody") in (*_METAL, *_KEYS)
            and not (plan.get("design") or {}).get("keyboard_ranges")
            and plan.get("style") != "country" and plan.get("density") != "original"
            and "melody" not in plan.get("edited_parts", ())
            and not any(plan.get(k) for k in ("instrument_clip", "vocal_fit", "vocal_hook", "sketch",
                                             "songbook", "custom_sections", "reference")))


def place(plan, line, ask):
    """Change octaves as a unit so the first interval and the loop seam stay intact."""
    hand = ask.get("register")
    upper = bool(ask.get("upper_touch") and hand in (None, "high"))
    if (not line or ask.get("keep") or not eligible(plan)
            or not upper and hand not in ("high", "low")):
        return line
    pitches = [n[2] for n in line]
    sound = plan["sounds"]["melody"]
    if hand and (m := _bare(plan.get("idea"))):
        from . import prompt
        if sound not in prompt.player_sounds(m[2]):
            return line
    lo, hi = registers.lead_bounds(sound)
    # The upper end of a vibraphone or harp is quite exposed. Avoid
    # crossing it just because a reference has a few high piano notes.
    target = 59 if hand == "low" else 76
    center = median(pitches)
    choices = [0]
    delta = -12 if hand == "low" else 12
    if min(pitches)+delta >= max(53, lo) and max(pitches)+delta <= min(hi, 83 if sound in _METAL else 85):
        choices.append(delta)
    shift = min(choices, key=lambda d: abs(center+d-target))
    damp = upper and ask.get("gate") != "ring" and not ask.get("hold_first")
    if not shift and not damp:
        return line
    result = []
    for t, length, m, v in line:
        if damp:
            # Longer on the main beat. Damp an offbeat sooner. Leave
            # the acoustic tail and the timing of every attack intact.
            gate = 1.85 if round(t) % 4 == 0 else 1.18
            length = min(length, gate + (.5 if sound in _KEYS else 0.))
        result.append((t, length, m+shift, v))
    return result
