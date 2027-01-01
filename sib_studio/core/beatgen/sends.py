"""Independent room, echo and reverse sends for Beat Maker's printed stems."""
from __future__ import annotations

from dataclasses import dataclass
import re

import numpy as np

from .. import dsp
from . import prompt


ROOMS = {"off": "Reverb off", "close": "Close room", "auto": "As arranged", "hall": "Wide hall"}
SWITCHES = {"echo": "Tempo echoes", "reverse": "Reverse pickups", "octave": "Octave layers",
            "duck": "Duck reverb and echo"}
PARTS = ("drums", "chords", "melody", "counter")
MASKS = {"dry": "Keep dry", "no_room": "No reverb on", "no_echo": "No echo on"}
_PART = {
    "counter": r"counter(?:[ -]melody)?|(?:lead |backing |wordless )?(?:vocals?|singers?|voices?)|replies",
    "chords": rf"(?:{prompt.PLAYER} )?chords?|keys|accompaniment|rhythm guitar",
    "melody": rf"(?:{prompt.PLAYER} )?melod(?:y|ies)|lead(?: {prompt.PLAYER}| instrument)?",
    "drums": r"drum kit|drums?|kit|percussion",
}
_PLAYER = "(?:" + "|".join((*_PART.values(), prompt.PLAYER)) + r")\b"
_JOIN = r"(?:, *(?:(?:and|or) )?| (?:or|and|&) )"
_RETURN = (r"(?:(?:big |long |wide |lush |hall |room |plate )?reverb|delays?|echo(?:es)?|"
           r"reverse(?:d)?(?: pickups?| swells?)?|half[ -]speed|octave layers?|(?:instrument )?(?:effects?|fx))\b")
_PREFIXED = re.compile(
    rf"\b(?:no|without|avoid|skip|remove|don't use|do not use) (?:any |the )?"
    rf"(?P<target>{_PLAYER}) (?P<effects>{_RETURN}(?:{_JOIN}{_RETURN})*)", re.I)
_NEGATIVE = re.compile(
    rf"\b(?:(?:no|without|avoid|skip|remove|don't use|do not use) (?:(?:any|the|a) )?"
    rf"{_RETURN}(?:{_JOIN}{_RETURN})*|{_RETURN} (?:turned )?off)\b"
    rf"(?: (?:on|for|from) (?:the )?(?P<target>{_PLAYER}(?:{_JOIN}(?:the )?{_PLAYER})*))?")
_DRY = re.compile(rf"\b(?:dry (?P<after>{_PLAYER}(?: (?:and|&) (?:the )?{_PLAYER})*)|"
                  rf"(?P<before>{_PLAYER}(?: (?:and|&) (?:the )?{_PLAYER})*) (?:kept )?dry)\b")
_PLACES = re.compile(_PLAYER)


def _parts(words, players):
    for match in _PLACES.finditer(words):
        for part, pattern in _PART.items():
            if re.fullmatch(pattern, match[0]):
                yield part
                break
        else:
            ids = prompt.player_sounds(match[0])
            yield from (part for part in PARTS if players.get(part) in ids)


def global_effects(text):
    """A dry singer can still perform over a shimmering chord player."""
    return _NEGATIVE.sub(lambda m: " " if m["target"] else m[0], " ".join(player_text(text).lower().split()))


def player_text(text):
    """'No drum reverb' is a mix direction. It leaves the drummer in the band."""
    return _PREFIXED.sub(" ", text or "")


def configure(text, *, duck=False, players=None):
    """Interpret the brief once. Saved takes and rerolls use the stored choices."""
    text = " ".join((text or "").lower().split())
    text = _PREFIXED.sub(r"no \g<effects> on \g<target>", text)
    settings = {}
    if duck:
        settings["duck"] = True
    if re.search(r"\b(?:small|close|tight|short|intimate) (?:room|reverb)\b", text):
        settings["room"] = "close"
    elif re.search(r"\b(?:wide|large|big|long|huge|lush|cathedral|spacious) (?:hall|reverb)\b", text):
        settings["room"] = "hall"
    masks = {key: set() for key in MASKS}
    for match in _NEGATIVE.finditer(text):
        target = match["target"]
        clause = match[0] if not target else match[0][:-len(target)]
        if "effect" in clause or "fx" in clause:
            masks["dry"].update(_parts(target, players or {}) if target else PARTS)
        if "reverb" in clause:
            if target:
                masks["no_room"].update(_parts(target, players or {}))
            else:
                settings["room"] = "off"
        if "delay" in clause or "echo" in clause:
            if target:
                masks["no_echo"].update(_parts(target, players or {}))
            else:
                settings["echo"] = False
        if "reverse" in clause:
            settings["reverse"] = False
        if "half" in clause or "octave" in clause:
            settings["octave"] = False
    if re.search(r"\bdry (?:mix|beat|production|instruments?)\b", text):
        masks["dry"].update(PARTS)
    for match in _DRY.finditer(text):
        masks["dry"].update(_parts(match["before"] or match["after"], players or {}))
    settings.update((name, sorted(parts)) for name, parts in masks.items() if parts)
    return settings


def controls(plan):
    return (plan.get("design") or {}).get("sends") or {}


def change(plan, **choices):
    """Change returns without recasting players, touching notes or changing a chosen effect."""
    settings = dict(controls(plan))
    for name, value in choices.items():
        if name == "room" and isinstance(value, str) and value in ROOMS:
            settings[name] = value
        elif name in SWITCHES and isinstance(value, bool):
            settings[name] = value
        elif name in MASKS and isinstance(value, (list, tuple, set, frozenset)) and all(p in PARTS for p in value):
            settings[name] = sorted(set(value))
        else:
            raise ValueError("Choose a room, a return switch or a dry instrument.")
    return dict(plan, design=dict(plan.get("design") or {}, sends=settings))


@dataclass(frozen=True)
class Route:
    room: str = "auto"
    echo: bool = True
    reverse: bool = True
    octave: bool = True
    duck: bool = False
    dry: bool = False

    @property
    def level(self):
        return {"off": 0., "close": .56, "hall": 1.36}.get(self.room, 1.)

    def reverb(self, audio, sr, plan, *, decay_s, predelay_ms, mix, partitioned, ir=None):
        if not self.level:
            return audio
        if self.room == "close":
            decay_s = min(1.12, .53*decay_s)
            predelay_ms = min(18., .64*predelay_ms)
        elif self.room == "hall":
            decay_s = min(5.2, decay_s*1.42)
            predelay_ms = max(37., predelay_ms)
        args = dict(decay_s=decay_s, predelay_ms=predelay_ms, mix=mix*self.level,
                    partitioned=partitioned)
        if ir is not None and self.room == "auto":
            args.update(ir=ir, low_cut=195., high_cut=6550.)
        if not self.duck:
            return dsp.reverb(audio, sr, **args)
        wet = dsp.reverb(audio, sr, wet_only=True, **args)
        duck_return(wet, audio, sr, plan["bpm"], .48)
        wet += audio*(1.-args["mix"]*.5)
        return wet

    def delay(self, audio, sr, **args):
        if not self.echo:
            return audio
        if not self.duck:
            return dsp.delay(audio, sr, **args)
        wet = dsp.delay(audio, sr, wet_only=True, **args)
        duck_return(wet, audio, sr, args["bpm"], .62)
        wet += audio
        return wet


def route(plan, part):
    """The sub stays dry. The kit has a short room and a percussion send."""
    config = controls(plan)
    if part == "bass" or part in config.get("dry", ()):
        return Route("off", False, False, False, False, True)
    room = "off" if part in config.get("no_room", ()) else config.get("room", "auto")
    echo = config.get("echo", True) and part not in config.get("no_echo", ())
    if part == "drums":
        return Route(room, echo, False, False)
    return Route(room, echo, config.get("reverse", True), config.get("octave", True),
                 config.get("duck", False) and (room != "off" or echo))


def duck_return(wet, direct, sr, bpm, depth):
    """Lower only the stereo return during a note. Recover on the song's clock.

    Use short linked RMS readings relative to the player, so even a quiet
    live take keeps its phrasing. Allow one block of lookahead, then let
    the tail rise progressively as the player stops. No song-length gain
    or sidechain audio is needed.
    """
    hop = max(1, round(.008*sr))
    count = len(direct)//hop
    if not count:
        return
    def measure(start, stop):
        line = direct[start*hop:stop*hop].reshape(stop-start, -1)
        return np.einsum("ij,ij->i", line, line)/line.shape[1]
    # A filtered track can have planar stereo storage. Interleaving the
    # entire song for one RMS reading per hop would copy the whole file.
    if direct.flags.c_contiguous or count <= 512:
        energy = measure(0, count)
    else:
        energy = np.concatenate([measure(i, min(i+512, count))
                                 for i in range(0, count, 512)])
    peak = float(energy.max())
    if peak < 1.e-12:
        return
    ref = np.percentile(energy[energy > peak*.001], 80)
    energy[:-1] = np.maximum(energy[:-1], energy[1:])
    gain = 1.-depth*energy/(energy+.12*ref)
    release = np.exp(-hop/(sr*min(.17, max(.065, 12./bpm))))
    for i in range(1, count):
        gain[i] = min(gain[i], 1.-(1.-gain[i-1])*release)
    frames = np.arange(count)*hop
    for i in range(0, len(wet), 65536):
        block = wet[i:i+65536]
        g = np.interp(np.arange(i, i+len(block)), frames, gain)
        block *= g.astype(np.float32)[:, None]
