"""Explicit performance directions for a newly generated beat."""
from __future__ import annotations

import re

from . import synth_palette


_PATCH = "|".join(re.escape(s) for s in sorted(synth_palette.WORDS, key=len, reverse=True))
_LEADS = ("synth:lead", "synth:silk", "synth:rage", "synth:whine", "surge:lead", "surge:whine",
          "sf:0:80", "sf:0:81")

_INTRO = re.compile(
    r"\b(?:(?P<omit>no|without|skip|remove|cut)(?: an?| the| any)?|"
    r"(?P<length>one|two|four|eight|[1248])[ -]bars?|"
    r"(?P<feel>quick|short|brief|long|extended))\s+intro(?:duction)?\b", re.I)


def intro(text):
    """A count attached to an intro specifies the opening, not the song length."""
    match = _INTRO.search(text or "")
    if not match:
        return None
    if match["omit"]:
        return 0
    word = (match["length"] or match["feel"]).lower()
    return int(word) if word.isdigit() else {
        "one": 1, "two": 2, "four": 4, "eight": 8, "quick": 1,
        "short": 2, "brief": 2, "long": 8, "extended": 8,
    }[word]


def length_text(text):
    return _INTRO.sub("intro", text or "").lower()


_JOB = (r"(?P<counter>counter[ -]?melody|answering (?:line|part)|repl(?:y|ies)|answers?|response)|"
        r"(?P<chords>chords?|chord part|accompaniment|comping|rhythm part)|"
        r"(?P<melody>(?:main |lead )?melody|lead(?: line)?)")
_AFTER = re.compile(r"\s+(?:(?:on|for|as|playing|plays) (?:the )?)?(?:" + _JOB + r")\b"
                    r"(?! (?:singer|vocals?|progression|chart)\b)", re.I)
_BEFORE = re.compile(r"\b(?:" + _JOB + r")\s+(?:played |taken )?(?:on|by|with|from) (?:an? |the )?$", re.I)
_PREFIX = re.compile(r"\b(?:(?P<counter>counter[ -]?melody|answering|responding)|"
                     r"(?P<melody>lead|(?:main |lead )?melody)|(?P<chords>rhythm|comping))\s+$", re.I)


def named_players(text, hits):
    """Read the job next to an instrument, separately from the order players are named."""
    jobs = {}
    descriptors = set()
    for start, end, role in hits:
        if role in ("bass_only", "choir") or text[start:end] == "lead":
            continue
        left, right = text[:start], text[end:]
        after = _AFTER.match(right)
        before = _BEFORE.search(left) or _PREFIX.search(left)
        job = after or before
        if job:
            part = job.lastgroup
            # "Piano lead" and "lead on piano" both refer to the pianist.
            # Leave a standalone "lead" available as a synthesizer request.
            if part == "melody" and job[part].startswith("lead"):
                descriptors.add((end if after else 0) + job.start(part))
        else:
            continue
        jobs.setdefault(part, role)
    return jobs, descriptors


_FELT = r"(?:(?:soft )?felt (?:piano|grand|keys)|muted grand)"
_CHORD_PLAYER = (rf"(?:{_PATCH}|{_FELT}|(?:electric |acoustic |nylon |steel[ -]string |jazz |clean )?guitar|"
                 r"(?:upright |grand |electric |tape |fm )?piano|stage ?73|rhodes|strings?|keys|organ|harp|pad)")
_PART = (r"(?:(?:a|an|the) )?(?:drums?(?: kit)?|(?:(?:electric|upright|sub) )?bass(?: guitar)?|"
         r"(?:(?:deep|sliding|round|punchy|driven) ){0,3}808s?(?: bass)?|"
         rf"chords? (?:played )?(?:on|with|by|from) (?:an? |the )?{_CHORD_PLAYER}|"
         rf"(?:{_CHORD_PLAYER} )?chords?)")
_LIST = rf"{_PART}(?:(?:\s*,\s*(?:and )?|\s*(?:&|\+)\s*|\s+and\s+){_PART})*"
_ONLY = re.compile(
    rf"\b(?:(?:only|just) (?P<after>{_LIST})|(?P<before>{_LIST})[ -]only)\b"
    r"(?=\s*(?:$|[;.!?]|\b(?:beat|loop|instrumental|song|at \d+|in [a-g](?:#|b)?(?:m| major| minor)?|"
    r"with (?:an? )?(?:(?:one|two|four|eight|[1248])[ -]bars?|short|long|quick) intro)\b|"
    r",\s*(?!(?:with |and )?(?:a |an )?(?:vocal|singer|guitar|piano|keys|strings|lead|fiddle))))", re.I)

_NEGATIVE = re.compile(r"\b(?:no|without|skip|avoid|leave out|remove|mute)\s+", re.I)
_NEXT = re.compile(r"(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or|&)\s+)", re.I)
_LOCAL = re.compile(r"\s+(?:in|during|for|on|throughout) (?:the )?(?:first |last |second |final )?"
                    r"(?:intro|verses?|pre[ -]?hooks?|hooks?|chorus(?:es)?|bridge|outro)\b", re.I)
PLAYER = (rf"(?:{_PATCH}|{_FELT}|(?:electric |acoustic |clean |nylon |jazz |steel[ -]string )?guitars?|"
          r"(?:pedal|lap)[ -]steel(?: guitar)?|steel guitar|grand piano|electric piano|pianos?|"
          r"keys|rhodes|stage ?73|fiddles?|banjos?|harmonicas?|strings|flutes?|pads?|organs?|"
          r"harps?|cellos?|sax(?:ophones?)?|brass|trumpets?|bells?)")
LEAD_PLAYER = re.compile(rf"\blead (?={PLAYER}\b|synths?\b)", re.I)
_JOB_WORD = r"(?:lead(?: melody| line)?|melody|counter[ -]?melody|repl(?:y|ies)|answers?|rhythm|chords?|chord part)"
_OMIT_ITEM = re.compile(
    r"(?:(?:a|an|the|any)\s+)?(?:"
    r"(?P<solo>(?:(?:lead |acoustic |electric |pedal steel )?guitar |(?:pedal|lap)[ -]steel )?solos?)|"
    r"(?P<voice>(?:lead |female |male |wordless )*(?:vocals?|voices?|singers?|singing|duet))|"
    r"(?P<hats>(?:hi(?:gh)?[ -]?)?hats?)|(?P<backbeat>back[ -]?beat)|"
    r"(?P<synth>synth[ -]leads?|lead synths?|synth bass)|"
    r"(?P<low>808s?(?: bass)?|sub[ -]?bass)|"
    rf"(?P<job>{_JOB_WORD})\s+(?:(?:on|by|played on) (?:the |an? )?)?(?P<by>{PLAYER})|"
    rf"(?P<sound>{PLAYER})(?:\s+(?:(?:on|as|playing) (?:the )?)?(?P<part>{_JOB_WORD}))?|"
    r"(?P<all_synths>synth(?:esi[sz]er)?s?)|"
    r"(?P<mute>drums?(?: kit)?|bass(?: line|line| guitar)?|lead(?: melody| line)?|melody|"
    r"counter[ -]?melody|chords|chord part))\b"
    r"(?!\s+(?:solo\w*|singer\w*|vocal\w*|break\w*|fill\w*|guitar\w*|synth\w*|"
    r"chops?|rolls?|slides?|glides?|sliding|gliding|portamento)\b)", re.I)

_EXCLUDE = {
    "guitar": ("guitar", "clean", "jazzgtr", "steelgtr", "nylon", "twang", "stickgtr", "pedalsteel"),
    "electric guitar": ("clean", "jazzgtr", "twang", "pedalsteel"),
    "acoustic guitar": ("guitar", "nylon", "steelgtr", "stickgtr"),
    "clean guitar": ("clean",), "nylon guitar": ("nylon",), "jazz guitar": ("jazzgtr",),
    "steel-string guitar": ("steelgtr",), "steel string guitar": ("steelgtr",),
    "piano": ("grand", "piano", "felt", "stage73", "fmkeys"),
    "electric piano": ("stage73", "fmkeys"), "stage73": ("stage73",), "stage 73": ("stage73",),
    "fiddle": ("solo",), "flute": ("flute",), "harmonica": ("harmonica",),
    "banjo": ("banjo",), "strings": ("strings", "pizz", "cello", "solo"),
    "organ": ("organ",), "harp": ("harp",), "cello": ("cello",), "sax": ("sax",),
    "brass": ("brass", "trumpet", "horn"), "trumpet": ("brass", "trumpet"), "bell": ("vibes",),
}


def player_sounds(item):
    """Sound IDs covered by a named performer, including portable alternatives."""
    if item in synth_palette.WORDS:
        return {"synth:"+synth_palette.WORDS[item]}
    if re.fullmatch(_FELT, item):
        return {"live:felt"}
    if item == "grand piano":
        return {"live:grand", "live:felt", "synth:piano", "sf:0:0"}
    if item.startswith(("pedal", "lap", "steel guitar")):
        return {"live:pedalsteel"}
    name = {"keys": "piano", "rhodes": "electric piano", "strings": "strings", "brass": "brass",
            "saxophone": "sax", "saxophones": "sax"}.get(item, item.removesuffix("s"))
    blocked = {"live:"+x for x in _EXCLUDE.get(name, ())}
    if name in ("guitar", "acoustic guitar", "nylon guitar"):
        blocked.add("synth:nylon")
    if name == "guitar":
        blocked.update("sf:0:"+str(n) for n in range(24,32))
    if name == "piano":
        blocked.update(("synth:tapekeys", "synth:epiano", "synth:piano", "dexed:7"))
        blocked.update("sf:0:"+str(n) for n in range(6))
    elif name == "electric piano":
        blocked.update(("synth:tapekeys", "synth:epiano", "sf:0:4", "sf:0:5"))
    elif name == "pad":
        blocked.update(("synth:pad", "synth:drift", "synth:halo", "surge:pad"))
    elif name == "brass":
        blocked.add("synth:velvet")
    elif name == "bell":
        blocked.update(("synth:bell", "synth:prism"))
    return blocked


def omissions(text, intent=None):
    """Take negatives out of the player list; keep solo and vocal cues intact."""
    blocked, parts = set(), set()
    if intent is None:
        intent = {}
    per_part = {}
    no_synths = False
    if re.search(r"\bdrumless\b", text, re.I):
        parts.add("drums")
    if re.search(r"\bbassless\b", text, re.I):
        parts.add("bass")

    clean = list(text)
    for prefix in _NEGATIVE.finditer(text):
        at = prefix.end()
        items = []
        while match := _OMIT_ITEM.match(text, at):
            items.append(match)
            link = _NEXT.match(text, match.end())
            if not link:
                break
            at = link.end()
        # A section qualifier applies to the entire list. Keep it out of
        # the global mutes and never cast a negated instrument as a request.
        if not items:
            continue
        stop = items[-1].end()
        clean[prefix.start():stop] = " " * (stop-prefix.start())
        if _LOCAL.match(text, stop):
            continue
        for match in items:
            item = match[match.lastgroup].lower()
            if match["sound"] or match["by"]:
                name = (match["sound"] or match["by"]).lower()
                job = (match["job"] or match["part"] or "").lower()
                if not job:
                    blocked.update(player_sounds(name))
                    continue
                part = ("chords" if job.startswith(("chord", "rhythm")) else
                        "melody" if job.startswith(("lead", "melody")) else "counter")
                per_part.setdefault(part, set()).update(player_sounds(name))
                if part == "melody" and "guitar" in name:
                    intent["no_solo"] = True
            elif match.lastgroup in ("voice", "solo", "hats", "backbeat"):
                intent["no_"+match.lastgroup] = True
            elif match["low"] or item == "synth bass":
                blocked.add("synth:808")
            elif match["synth"] or match["all_synths"]:
                blocked.update(_LEADS)
                if "lead" not in item:
                    no_synths = True
                    blocked.update("synth:"+name for name in synth_palette.PATCHES)
                    blocked.update(("synth:pad", "surge:pad", "synth:bell", "synth:arp",
                                    "synth:pluck", "synth:choir", "synth:cowbell"))
            elif item.startswith("drum"):
                parts.add("drums")
            elif item.startswith("bass"):
                parts.add("bass")
            elif item.startswith("chord"):
                parts.add("chords")
            elif item.startswith("counter"):
                parts.add("counter")
            elif item.startswith("lead") or item == "melody":
                parts.update(("melody", "melody_soft"))
    clean = "".join(clean)
    if per_part:
        intent["excluded_players"] = {k: sorted(v) for k, v in per_part.items()}
    # Keep these names in the remaining prompt: "only drums and a deep
    # 808" still specifies the sound the rhythm section should use.
    if match := _ONLY.search(clean):
        wanted = (match["before"] or match["after"]).lower()
        if "drum" not in wanted:
            parts.add("drums")
        if "bass" not in wanted and "808" not in wanted:
            parts.add("bass")
        if "chord" not in wanted:
            parts.add("chords")
        parts.update(("melody", "melody_soft", "counter"))
    if {"melody", "counter", "drums", "bass", "chords"} <= parts:
        raise ValueError("Leave at least one player in the beat: drums, bass, chords, melody or counter melody.")
    if no_synths and not re.search(r"\b(?:808s?|sub[ -]?bass)\b", clean, re.I):
        blocked.add("synth:808")
    return clean, blocked, parts


def recast(sounds, blocked, pinned, *, recorded, by_part=None):
    """Apply exclusions after automatic players, before fingering and phrasing."""
    if not blocked and not by_part:
        return
    for part in ("chords", "melody", "counter"):
        avoid = set(blocked).union((by_part or {}).get(part, ()))
        if part in pinned or sounds.get(part) not in avoid:
            continue
        if recorded:
            options = ("grand", "stage73", "strings", "organ", "harp", "clavi") if part == "chords" else (
                "solo", "grand", "harmonica", "vibes", "harp", "glass", "marimba")
            choices = ["live:"+name for name in options]
        else:
            choices = ["synth:"+name for name in ("epiano", "pad", "pluck", "bell", "arp")]
            if all(sid in avoid for sid in choices):
                # The portable fallback still needs a playable voice when
                # neither the recorded bank nor an external plugin is present.
                choices = ["synth:nylon", "synth:piano", "synth:bell"]
                if all(sid in avoid for sid in choices):
                    continue
        choices = [sid for sid in choices if sid not in avoid]
        sounds[part] = next((sid for sid in choices if sid not in sounds.values()), choices[0])


def groove(text):
    for name, words in (("late", "late[ -]entry"), ("float", "floating half[ -]?time"),
                        ("push", "driving syncopation"), ("swing", "loose[ -](?:pocket|swing)"),
                        ("classic", "classic (?:rap )?flow")):
        if re.search(r"\b"+words+r"\b", text or "", re.I):
            return name


def straight(text):
    return bool(re.search(r"\b(?:(?:no|without|avoid|zero) swing|unswung|"
                          r"straight (?:eighths?|8ths?|sixteenths?|16ths?|feel|groove|time))\b", text or "", re.I))


def key(text, *, default_mode="minor"):
    """Support spelled-out modes and accidentals, without treating 'I am' as A minor."""
    text = re.sub(r"(?<=\w)-(?=(?:sharp|flat|major|minor|dorian|phrygian)\b)", " ", text)
    note = r"\b([a-g])\s*(#|sharp|b|flat)?"
    quality = r"(harmonic[ -]minor|minor|min|major|maj|dorian|phrygian)"
    match = re.search(note+r"\s*"+quality+r"\b", text)
    if not match:
        match = re.search(r"\b([a-g])(#|b)(m)\b", text)
    if not match:
        for m in re.finditer(r"\b(?:key\s+(?:of\s+)?|in\s+)([a-g])"
                             r"(?:\s*(#|sharp|b|flat))?(?:\s*(m))?(?!\w)", text):
            if not (m[1] == "a" and not m[2] and not m[3] and m[0].startswith("in ")):
                match = m
                break
    if not match:
        mode = re.search(r"\b(harmonic[ -]minor|dorian|phrygian)\b", text)
        return None, mode[1].replace("-", " ") if mode else None
    pc = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}[match[1]]
    if match[2] in ("#", "sharp"):
        pc += 1
    elif match[2] in ("b", "flat"):
        pc -= 1
    if not match[3] and default_mode is None:
        return pc % 12, None
    mode = (match[3] or default_mode).replace("-", " ")
    return pc % 12, {"m":"minor", "min":"minor", "maj":"major"}.get(mode, mode)
