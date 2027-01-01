"""Snare, handclap and rim orchestration on the shared drum score."""
from __future__ import annotations

import re

from . import balance, hi_hats


STYLES = {
    "written": ("As arranged", "Use the drummer’s original choice of snare, clap and rim."),
    "snare": ("Snare", "Play the backbeat and its quieter answers on the snare."),
    "clap": ("Clap", "Replace the backbeat with handclaps on the same clock."),
    "rim": ("Rim", "Use a short rim sound throughout, including the hook."),
    "lift": ("Rim to clap", "Play the rim in verses, then open up to a clap for hooks and loops."),
    "stack": ("Snare + clap", "Layer a quieter clap behind the snare. Leave ghost notes on the snare."),
    "hooks": ("Layered hooks", "Keep the verse intact. Layer a snare and clap on each hook backbeat."),
    "off": ("Off", "Remove snares, claps, rims and snaps. Keep the kick and cymbals."),
}
_SOUNDS = r"(?P<snare>snares?(?: drums?)?)|(?P<clap>(?:hand[ -]?)?claps?)|(?P<rim>rim(?:[ -]?(?:shot|click))?s?|side[ -]?sticks?)"
_VOICE = re.compile(rf"\b(?:{_SOUNDS})\b", re.I)
_ADJECTIVES = r"(?:(?:classic|hard|aggressive|soft|light|bright|dark|fast|deep|punchy|tight|dry|wide|crisp) )+"
_LOCAL = re.compile(rf"\b{_ADJECTIVES}(?:{_SOUNDS})\b", re.I)
_NEGATIVE = re.compile(r"\b(?:no|without|skip|avoid|remove|leave out|mute) (?:a |the |any )?$")


def style_text(text):
    """A hard snare describes the drum, even in a very soft arrangement."""
    return _LOCAL.sub(" ", text or "")


def request(text, *, excluded=()):
    from . import prompt
    # A named kit chooses recordings. Its name must not replace a written snare.
    text = prompt.KIT_REQUEST.sub(" ", " ".join((text or "").lower().split()))
    if re.search(r"\b(?:(?:no|without|skip|mute|remove) (?:the |any )?back[ -]?beat|back[ -]?beat off)\b", text):
        return "off"
    if re.search(r"\b(?:original|classic|as arranged) back[ -]?beat\b", text):
        return "written"
    layered = re.search(r"\b(?:layer(?:ed)?|stack(?:ed)?) (?:the |a )?(?:(?:hook|chorus) )?"
                        r"(?:back[ -]?beat|snares?|claps?)\b", text)
    # Keep negative lists local: "no snare or rim, use a clap" still plays.
    # A list can start on another part of the kit ("no kick or snare").
    # The full prompt parser knows which hand strokes that list includes.
    chosen, omitted = set(), {"rim", "snare", "clap"}.intersection(excluded)
    end = 0
    negative = False
    for m in _VOICE.finditer(text):
        gap = text[end:m.start()]
        gap = re.sub(rf"\b{_ADJECTIVES}$", "", gap)
        negative = bool(_NEGATIVE.search(gap) or negative and re.fullmatch(r"[\s,]*(?:and|or)?\s*", gap))
        (omitted if negative else chosen).add(m.lastgroup)
        end = m.end()
    chosen -= omitted
    hook = bool(re.search(r"\b(?:hooks?|chorus(?:es)?)\b", text))
    if {"rim", "clap"} <= chosen and (hook or "verse" in text or " to " in text):
        return "lift"
    if (layered or {"snare", "clap"} <= chosen) and not {"snare", "clap"}.intersection(omitted):
        return "hooks" if hook else "stack"
    for key in ("clap", "snare", "rim"):
        if key in chosen:
            return key
    if omitted:
        if {"snare", "clap"} <= omitted:
            return "off"
        return "clap" if "snare" in omitted else "snare"


def available(plan):
    # The same performer owns both hands, including the hook-only editor.
    return hi_hats.available(plan)


def style(plan):
    mode = (plan.get("design") or {}).get("backbeat")
    if mode in STYLES and plan.get("density") != "original" and available(plan):
        return mode
    return "written"


def change(plan, mode):
    if mode not in STYLES or not available(plan) or plan.get("density") == "original":
        raise ValueError("Choose a generated trap or R&B drum part.")
    return dict(plan, design=dict(plan["design"], backbeat=mode))


def recording(plan):
    """Committing the grid freezes the strokes and the chosen microphone."""
    if "drums" in plan.get("edited_parts", ()):
        return (plan.get("design") or {}).get("hand_mic", "written")
    return style(plan)


def orchestrate(plan, bar, kit):
    """Choose which hand plays the existing accents. Never double a stroke."""
    design = plan["design"]
    if (design.get("auto_hands") != 1 or design.get("backbeat") != "written"
            or bar.role not in ("Loop", "Loop A", "Loop B", "Hook") or bar.cut < 16
            or plan.get("take") == "Space" or plan.get("density") != "balanced"
            or design.get("omit_hits") or design.get("section_parts")
            or plan.get("custom_sections") or plan.get("vocal_hook") or not available(plan)
            or plan.get("rhythm", {}).get("fills") != "auto"):
        return kit
    # The same stick pattern is recognizable on every visit, including
    # when the kit is recast. Keep verse cross-sticks, fills and ghosts.
    mode = (plan["rhythm"]["seed"]//19) % 6
    if not mode or plan["style"] != "rnb" and (mode > 2 or plan["rhythm"].get("soft_snare")):
        return kit
    played = []
    for t, name, level in kit:
        step = round(t)
        if level >= 70 and abs(t-step) <= .16:
            if plan["style"] == "rnb" and step in (4, 12) and name == "clap":
                # State the two and four. A short stick or muted shell on
                # two leaves the wider clap to lift the end of the measure.
                if mode in (1, 2) and step == 4:
                    name, level = "rim", round(.84*level)
                elif mode in (3, 4) and (step == 4 or bar.i % 4 != 3):
                    name, level = "snare", round(level*(.86 if step == 4 else .95))
                elif mode == 5 and step == 12:
                    name, level = "snare", round(.94*level)
            elif step == 8 and plan["style"] in ("trap", "melodic_trap"):
                # Reverse the shell/palm roles together, so the drummer's
                # fourth- or eighth-bar answer still sounds different.
                name = {"clap": "snare", "snare": "clap"}.get(name, name)
        played.append((t, name, level))
    return played


def play(mode, bar, kit):
    """Keep the written drummer's offsets, dynamics, breaks and hand rolls."""
    if mode == "written" or not kit:
        return kit
    chorus = bar.role in ("Hook", "Loop", "Loop A", "Loop B")
    if mode == "hooks" and not chorus:
        return kit
    if mode == "off":
        return [hit for hit in kit if hit[1] not in balance.BACK]
    if mode == "lift":
        mode = "clap" if chorus else "rim"
    result = []
    for t, name, v in kit:
        if name not in balance.BACK:
            result.append((t, name, v))
        elif mode in ("stack", "hooks"):
            # Keep one clear front edge. The clap recording supplies its own
            # spread. Never turn a soft pickup or a fill into a second accent.
            if round(t) in (4, 8, 12) and abs(t-round(t)) < .16 and v >= 65:
                result.extend(((t, "snare", round(v*.89)), (t, "clap", round(v*.63))))
            else:
                result.append((t, "snare" if mode == "stack" else name, v))
        else:
            result.append((t, mode, v))
    return result
