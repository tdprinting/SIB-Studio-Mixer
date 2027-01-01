"""Recognizable playing choices for locally pinned studies, without notes or audio."""
from __future__ import annotations

import re

from . import director_memory, director_theme, sounds, voices

_PARTS = ("melody", "chords", "counter", "bass", "drums")
_STYLES = ("finger", "palm", "jazz", "brass", "riff")
_BASS = frozenset(("synth:finger", "synth:808", "synth:round", "synth:sub", "surge:bass",
                   "dexed:14", "dexed:15", *("live:"+n for n in sounds.session.BASSES),
                   *("sf:0:"+str(n) for n in range(32, 40))))
_KITS = frozenset("kit:"+n for n in sounds.KITS if n != "ref")
_MUSIC = frozenset((*("live:"+n for n in sounds.session.PATCHES),
                    *("synth:"+n for n in sounds.SYNTH_NAMES), *sounds.SYNTH_PROGRAMS,
                    *("sf:0:"+str(n) for n in range(128)))) - voices.VOCAL_SOUNDS - _BASS
_TOUCHES = {"finger": "picked guitar", "palm": "palm mute", "jazz": "jazz comping",
            "brass": "horn stabs", "riff": "one-bar riff"}


def clean(raw):
    """Only built-in instrument IDs and a small fixed musical vocabulary travel."""
    if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1:
        return
    source = raw.get("players")
    if not isinstance(source, dict):
        return
    players = {}
    for part in _PARTS:
        value = source.get(part)
        choices = _KITS if part == "drums" else _BASS if part == "bass" else _MUSIC
        if isinstance(value, str) and value in choices:
            players[part] = value
    if not players:
        return
    result = dict(version=1, players=players)
    if raw.get("focus") in director_memory.MODES:
        result["focus"] = raw["focus"]
    if raw.get("touch") in _STYLES and ("melody" in players or "chords" in players):
        result["touch"] = raw["touch"]
    call = raw.get("call")
    if ("melody" in players and isinstance(call, (list, tuple)) and len(call) == 2
            and isinstance(call[0], str) and call[0] in director_theme.SHAPES
            and type(call[1]) is int and call[1] in director_theme.SELECT):
        result["call"] = list(call)
    return result


def learn(plan, rows):
    """Take players from the audible score, including local edits."""
    active = {part for part in _PARTS if any(bar[part] for bar in rows)}
    if plan.get("kit_source") or plan.get("embedded_kit"):
        active.discard("drums")
    if (plan.get("instrument_clip") or {}).get("enabled"):
        active.discard("melody")
    d = plan.get("director") or {}
    data = dict(version=1, players={k: plan["sounds"].get(k) for k in active}, focus=d.get("mode"))
    written = plan.get("edited_parts", ())
    if "melody" not in written and "melody" in active:
        theme = d.get("theme")
        if isinstance(theme, (list, tuple)) and len(theme) == 3:
            data["call"] = theme[1:]
        if d.get("riff"):
            data["touch"] = "riff"
        elif d.get("string_touch"):
            data["touch"] = d["string_touch"]
        elif d.get("signature") in ("jazz", "brass"):
            data["touch"] = d["signature"]
    return clean(data)


def describe(band):
    players = band["players"]
    labels = [sounds.label(players[k]) for k in ("melody", "chords", "counter") if k in players]
    if not labels:
        labels = [sounds.label(s) for s in players.values()]
    if band.get("touch") in _TOUCHES:
        labels.append(_TOUCHES[band["touch"]])
    return " · ".join(labels)


def follow(options, guide, parsed):
    """An explicit request, locked part, acoustic band or different genre wins."""
    band = guide.get("ensemble")
    style = options.get("style") or parsed.get("style")
    if (not band or options.get("palette", "session") != "session"
            or options.get("country_feel") not in (None, "", "auto")
            or options.get("direction") or options.get("theme_id")
            or options.get("length") not in (None, "", "auto_song")
            or style != guide["style"] and {style, guide["style"]} - {"trap", "melodic_trap", "drill"}):
        return
    from . import ensemble
    t = (options.get("idea") or "").casefold()
    if re.search(r"\b(?:new|different|change|replace|switch) (?:the )?(?:instruments?|sounds?|band|players?)\b", t):
        return
    fixed = dict(options.get("sounds") or {})
    jobs = parsed.get("players", {})
    unavailable = set(parsed.get("omit_parts", ())) | set(jobs)
    if set(parsed.get("roles", ())) - set(jobs.values()):
        # A list with unassigned players needs the usual casting pass.
        unavailable.update(("chords", "melody", "counter"))
    incoming = [sid for k, sid in fixed.items() if k in ("chords", "melody", "counter")]
    incoming.extend("live:"+sounds.session.ROLE[r] for r in jobs.values() if r in sounds.session.ROLE)
    banned = parsed.get("excluded_sounds", ())
    by_part = parsed.get("excluded_players", {})
    for part, sound in band["players"].items():
        if (sound in banned or sound in by_part.get(part, ())
                or any(ensemble.same_family(sound, sid) for sid in incoming)):
            unavailable.add(part)
    if options.get("beat_vocals"):
        unavailable.add("counter")
    if re.search(r"\b(?:808s?|upright|bass(?:line)?s?|sub|bass guitar|sliding lows?)\b", t):
        unavailable.add("bass")
    if ensemble.kit_request(t) or re.search(r"\b(?:kits?|drum machine|drum set|breakbeat|brushes|brushed drums)\b", t):
        unavailable.add("drums")
    unavailable.update(fixed)
    for part, sound in band["players"].items():
        if part not in unavailable and sounds.portable_sound(sound, part) == sound:
            fixed[part] = sound
    if fixed:
        options["sounds"] = fixed
    return band


def mark(plan, band, request):
    """Reapply a gesture only when its original player still has that role."""
    if (not band or request.get("keep") or plan.get("vocal_hook")
            or plan.get("style") == "country" or plan.get("density") == "original"
            or plan.get("humanize", .2) <= 0):
        return
    same = {part for part, sid in band["players"].items() if plan["sounds"].get(part) == sid}
    if "melody" not in same:
        return
    words = (plan.get("idea") or "").lower()
    if re.search(r"\b(?:no|without|skip|avoid|different|new|change|leave out|keep the)\b"
                 r"(?: (?:any|a|the|more|extra|piano|guitar|new|same|one[ -]bar)){0,2}"
                 r" (?:riff|melody|lead|hook|motif|stabs?|jazz|chords?|palm|muted|fingerpicking|fills?)\b", words):
        return
    if band.get("call") and not any(k in request for k in ("count", "shape", "hold_first", "syncopate", "gate")):
        request["shape"], request["count"] = band["call"]
    return band.get("touch")
