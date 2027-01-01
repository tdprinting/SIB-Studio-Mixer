"""A bounded musical vocabulary for editing an existing SIB performance.

There is no executable content in a direction. The canonical representation
is a list of bar ranges, a musical action and its numeric argument.
"""
from __future__ import annotations

import re

LANES = ("drums", "bass", "chords", "melody", "counter")
VOICES = ("kick", "hand", "clap", "hat", "openhat", "snare", "shaker", "rim",
          "cowbell", "snap", "perc", "ride", "cabasa", "htom", "ltom")
ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "last": -1, "final": -1,
           "one": 1, "two": 2, "three": 3, "four": 4, "opening": 1}
ROLE = {"chorus": "Hook", "hook": "Hook", "refrain": "Hook", "verse": "Verse", "bridge": "Bridge",
        "breakdown": "Bridge", "prehook": "Pre-Hook", "intro": "Intro", "outro": "Outro", "loop": "Loop"}
_ALIAS = {
    "808": "bass", "808s": "bass", "sub": "bass", "low end": "bass", "bassline": "bass",
    "rhythm section": "rhythm", "kit": "drums", "drum": "drums", "kick drum": "kick",
    "kicks": "kick", "claps": "clap", "snares": "snare", "backbeat": "hand", "hands": "hand",
    "hats": "hat", "open hats": "openhat", "open hat": "openhat", "shakers": "shaker",
    "cow bell": "cowbell", "cowbells": "cowbell", "snaps": "snap", "rims": "rim",
    "rimshot": "rim", "percussion": "perc", "high tom": "htom", "low tom": "ltom",
    "lead": "melody", "main melody": "melody", "riff": "melody", "lead melody": "melody",
    "reply": "counter", "replies": "counter", "counter melody": "counter", "countermelody": "counter",
    "answer": "counter", "answers": "counter", "chord": "chords", "harmony": "chords",
    "band": "all", "everything": "all", "beat": "all", "mix": "all",
}
_SOUNDS = {
    "piano": ("piano", "grand", "felt", "upright", "stage73"),
    "keys": ("piano", "grand", "felt", "stage73", "tape", "wurl", "organ", "keys", "upright"),
    "guitar": ("guitar", "gtr", "clean", "nylon", "pedalsteel", "acoustic", "steel"),
    "strings": ("violin", "string", "cello", "pizz", "viola", "solo"),
    "glass": ("live:glass",), "singing glass": ("live:glass",), "singing glasses": ("live:glass",),
}
_SUBJECT = r"(?:(?:the |my |a |an )?)([a-z0-9]+(?: [a-z0-9]+){0,2}?)"
_TITLE = {"counter": "replies", "hat": "hats", "hand": "backbeat", "rhythm": "kick and bass",
          "openhat": "open hats", "all": "band", "htom": "high tom", "ltom": "low tom"}
_LEVEL = r"(?:(?:by )?(\d{1,2}(?:\.\d)?) ?(?:db|decibels?) ?)?"
_SCOPE = (r"(?:(?:(?:first|second|third|fourth|opening|final|last|every|each|both|all) )?"
          r"(?:prehook|verse|hook|chorus|refrain|bridge|intro|outro|breakdown|loop)(?:es|s)?"
          r"(?: (?:\d{1,2}|one|two|three|four))?|bars? \d{1,3}(?:(?:-| to | through | thru )(?:\d{1,3}|end))?"
          r"|(?:whole |entire |full |all )?(?:song|track)|everywhere|all bars)")
_IN = r"(?:(?:only|just) )?(?:in|on|at|for|during|over|throughout|across) "
_TARGET = r"(?:"+_IN+r"|(?:from|to|before) )?(?:the |my )?(?P<scope>"+_SCOPE+r")(?: only)?"
_HELP = "Try “leave room in verse 2”, “lower bass 2 dB” or “thin hats in bars 5–8”."


def _normalize(request):
    if not isinstance(request, str) or len(request) > 180:
        raise ValueError("Keep the directions under 181 characters.")
    s = " ".join(request.lower().replace("–", "-").replace("—", "-").split()).strip(" .!?")
    s = s.replace("’", "'")
    s = re.sub(r"^(?:please,? |(?:can|could|would) (?:you|we) |i want (?:you to )?|i'd like )+", "", s)
    for ordinal, name in (("1st", "first"), ("2nd", "second"), ("3rd", "third"), ("4th", "fourth")):
        s = re.sub(r"\b"+ordinal+r"\b", name, s)
    s = re.sub(r"\bhi[ -]?hat", "hat", s)
    s = re.sub(r"\bpre[ -]?(?:hook|chorus)", "prehook", s)
    s = re.sub(r"\bcounter-melody", "counter melody", s)
    s = re.sub(r"(?<=\d) *- *(?=\d)", "-", s)
    # Keep open ranges open through compound-command parsing. Resolve the
    # final bar only after the editor has supplied the actual song form.
    s = re.sub(r"\b(?:from )?bars? (\d{1,3}) (?:to|through|thru) (?:the )?(?:bar )?(\d{1,3}|end)\b",
               r"bars \1-\2", s)
    s = re.sub(r"\b(?:from )?bar (\d{1,3}) (?:onwards?|on)\b", r"bars \1-end", s)
    s = re.sub(r"\bfrom (?:the )?bar (\d{1,3})\b(?!-| (?:only|to|through|thru)\b)", r"bars \1-end", s)
    s = s.replace(" of bar ", " in bar ").replace(" of bars ", " in bars ")
    s = s.replace(" in my ", " in the ").replace(" on my ", " on the ")
    return s.removesuffix(", please").removesuffix(" please")


def _locate(text):
    # A scope may precede the operation ("last hook hit harder") or follow it.
    if m := re.search(r"(?:^| )("+_TARGET+r")$", text):
        scope, op = m["scope"], text[:m.start()].rstrip(" ,")
        if op:
            return scope, op, m[1].startswith("before ")
    if m := re.match(r"(?:make |let |give )?("+_TARGET+r")(?:, | )(.+)$", text):
        return m["scope"], m[3], m[1].startswith("before ")
    # "The hats in verse two are too busy" or "leave room in verse two for vocals".
    if m := re.fullmatch(r"(.+?) "+_IN+r"(?:the |my )?("+_SCOPE+r") (.+)", text):
        return m[2], m[1]+" "+m[3], False
    return "", text, False


# Keep compound instrument names, "call and response" and numbered beats
# intact. A conjunction may introduce an action, feedback or a new scope.
_START = (r"(?:mute|drop|remove|lose|skip|cut|stop|silence|no|simplify|thin|lower|turn|raise|"
          r"make|give|lift|open|filter|echo|chop|scratch|pitch drop|clear|soften|boost|reduce|tuck|vary|trade|pass|"
          r"put|add|place|leave|tighten|lock|align|darken|muffle|change|end|finish|let|"
          r"bring|push|pull|move|less|fewer|simpler|bigger|stronger|more|widen|narrow|wider|narrower|restore|reset|"
          r"(?:the |my )?[a-z0-9]+(?: [a-z0-9]+){0,2} (?:is|are|sounds?|feels?|needs?)|"
          r"(?:"+_IN+r"|before )?(?:the |my )?"+_SCOPE+r")")
_JOIN = re.compile(r"\s*(?:;|\. |,? (?:and )?then |(?:,? (?:and|but|&) |, )(?="+_START+r"\b))\s*")


def clauses(text):
    """Share an unambiguous section across related instructions."""
    if not text:
        raise ValueError(_HELP)
    # A comma can follow a leading scope, which belongs to the same edit.
    text = re.sub(r"(^|; ?|[.,] | (?:and|but|then|&) )("+_TARGET+r"), ", r"\1\2 ", text)
    parts = _JOIN.split(text)
    if len(parts) == 1:
        return parts
    if len(parts) > 3 or not all(parts):
        raise ValueError("Give up to three complete edits together.")
    if any(p in ("undo", "undo direction", "undo last direction", "reset", "clear directions") for p in parts):
        raise ValueError("Undo or clear directions separately.")
    scopes = [_locate(p) for p in parts]
    bounds = {(scope, before) for scope, _, before in scopes if scope}
    if not bounds or all(s for s, _, _ in scopes):
        return parts
    if len(bounds) != 1 or next(iter(bounds))[1]:
        raise ValueError("Name the bars or section for each edit, or use “whole song”.")
    scope = next(iter(bounds))[0]
    return [p if s else p+" in "+scope for p, (s, _, _) in zip(parts, scopes)]


def _windows(sections, scope):
    size = sum(row[1] for row in sections)
    if scope.startswith(("bar ", "bars ")):
        bounds = [int(t) for t in re.findall(r"\d+", scope)]
        if scope.endswith("-end"):
            bounds.append(size)
        if not 1 <= bounds[0] <= bounds[-1] <= size:
            raise ValueError(f"Choose bars 1–{size}, in order.")
        return [[bounds[0]-1, bounds[-1]]]
    if scope in ("", "everywhere", "all bars") or scope.endswith(("song", "track")):
        return [[0, size]]
    parts = scope.split()
    which = next((ORDINAL[t] if t in ORDINAL else int(t) for t in parts if t in ORDINAL or t.isdecimal()), None)
    role = next((label for word, label in ROLE.items() if word in parts or
                 word+"s" in parts or word+"es" in parts), None)
    if not role or sum(t in ORDINAL or t.isdecimal() or t in ("every", "each", "both", "all")
                       for t in parts) > 1:
        raise ValueError("Name a section or give a range of bars.")
    offset, windows = 0, []
    for name, n, *_ in sections:
        if name == role or role == "Loop" and name.startswith("Loop "):
            windows.append([offset, offset+n])
        offset += n
    if (not windows or ("both" in parts and len(windows) != 2)
            or (which is not None and which != -1 and not 1 <= which <= len(windows))):
        raise ValueError(f"This song has {len(windows)} {role.lower()} section(s). Choose a visit or use bar numbers.")
    if which is None:
        return windows
    return [windows[-1 if which == -1 else which-1]]


def _lane(plan, word):
    key = _ALIAS.get(word, word)
    if key in LANES+VOICES+("rhythm", "all"):
        return key
    # Use the same player names as the writer. A bell is often a vibraphone.
    # Substring matching "bell" also caught unrelated cowbell leads.
    from . import prompt
    named = prompt.player_sounds(word)
    if named or word in _SOUNDS:
        sounds = plan.get("sounds") or {}
        choices = [k for k in ("chords", "melody", "counter")
                   if sounds.get(k) in named or any(
                       term in sounds.get(k, "").lower() for term in _SOUNDS.get(word, ()))]
        if len(choices) == 1:
            return choices[0]
        if choices:
            raise ValueError("Which "+word+"? Name the part, such as "+" or ".join(choices)+".")
        raise ValueError("I couldn't identify that instrument. Name a part such as chords or melody.")
    raise ValueError("Use a part name such as drums, bass, chords, melody, replies, kick, snare or hats.")


_DENSE = r"(?:busy|crowded|cluttered|dense)"
_SIMPLER = r"(?:(?:less|not as|not so) "+_DENSE+r"|simpler|sparser)"
_FEEDBACK = (r"(?:(?:is |are |feels? |sounds? )?(?:(?:a bit|a little|way) )?too "+_DENSE+
             r"|(?:is|are|feels?|sounds?) (?:crowded|cluttered)"
             r"|(?:(?:a bit|a little|to be) )?"+_SIMPLER+r")")
_VOCAL = r"(?:(?:my|the|a) )?(?:rap|vocal|voice|vocals|singer|lyrics|flow)"
_ROOM = r"(?:(?:some|more|extra|a little|a bit more|a little more) )?(?:breathing )?(?:room|space)"


def _feedback(plan, op):
    """Match complete musical descriptions without discarding qualifiers or negations."""
    if re.fullmatch(r"(?:(?:give(?: me)?|leave(?: me)?|open up|free up|create|clear|make|i need|needs?) )?"
                    +_ROOM+r"(?: (?:for "+_VOCAL+r"|(?:for me )?to (?:sing|rap)))?"
                    r"|(?:give |leave )?"+_VOCAL+r" (?:needs? )?"+_ROOM+r"(?: to breathe)?"
                    r"|(?:make )?(?:it |this |(?:the |my )?beat )?"+_FEEDBACK+
                    r"|(?:needs? |give it )?(?:room|space) to breathe|(?:needs? to )?breathe"
                    r"|sparse|quieter for vocals|strip (?:it )?back|let it breathe", op):
        return "space", "all", 0
    if re.fullmatch(r"(?:give me |make (?:it )?|needs? (?:to )?|should |to )?"
                    r"(?:(?:a |an )?(?:big |bigger )?lift|(?:hit|punch) harder|(?:a |feel )?bigger|"
                    r"more (?:energy|impact|punch)|stronger|more powerful|open (?:it )?up)"
                    r"|bring up the energy|(?:doesn't|does not) hit hard enough"
                    r"|(?:needs? to be|to be) (?:bigger|stronger)|(?:isn't|is not) big enough", op):
        return "lift", "all", 0
    if m := (re.fullmatch(r"(?:make )?"+_SUBJECT+r"(?: pattern| hits)? "+_FEEDBACK, op)
             or re.fullmatch(r"(?:give me )?(?:"+_SIMPLER+r"|too many) "+_SUBJECT+r"(?: pattern| hits)?", op)):
        lane = _lane(plan, m[1])
        if lane == "all":
            raise ValueError("Name one busy part, or ask for room for vocals.")
        return "thin", lane, 0
    if m := (re.fullmatch(r"(?:i )?(?:can't|cannot|can barely) hear "+_SUBJECT+r"(?: in the mix)?", op)
             or re.fullmatch(_SUBJECT+r" (?:isn't|aren't) loud enough", op)
             or re.fullmatch(r"(?:make |let )?"+_SUBJECT+r" (?:to )?stand out(?: more)?", op)):
        return "level", _lane(plan, m[1]), 2
    if m := re.fullmatch(_SUBJECT+r" (?:is|are|feels?|sounds?) (?:a bit |a little )?"
                         r"(too loud|too quiet|too soft|buried|getting lost|not loud enough)(?: in the mix)?", op):
        return "level", _lane(plan, m[1]), -2 if m[2] == "too loud" else 2


def _width(plan, op):
    if m := re.fullmatch(r"(widen|narrow)(?: "+_SUBJECT+r")?", op):
        subject, amount = m[2], 1 if m[1] == "widen" else -1
    elif m := re.fullmatch(r"(?:make )?(?:(?!(?:sound|feel) )"+_SUBJECT+r" )?(?:(?:sound|feel) )?(wider|narrower)", op):
        subject, amount = m[1], 1 if m[2] == "wider" else -1
    elif m := re.fullmatch(r"(?:restore|reset)(?: the)?(?: natural| original| stereo)? width"
                           r"(?:(?: on| of| for) "+_SUBJECT+r")?", op):
        subject, amount = m[1], 0
    else:
        return
    lane = "all" if subject in (None, "it", "instruments", "music") else _lane(plan, subject)
    if lane not in ("all", "chords", "melody", "counter"):
        raise ValueError("Choose stereo instruments such as chords, melody or replies. Bass and drums stay fixed.")
    return "width", lane, amount


def _action(plan, op):
    if m := re.fullmatch(r"(chop(?: up)?|stutter|scratch|(?:add )?(?:a )?pitch drop on|"
                         r"(?:clear|remove) (?:the )?(?:sample cuts?|chops?|scratch|pitch drop) (?:on|from)) "
                         +_SUBJECT, op):
        lane = _lane(plan, m[2])
        if lane not in ("chords", "melody", "counter"):
            raise ValueError("Choose melody, chords or replies for a sample cut.")
        mode = (0 if m[1].startswith(("clear", "remove")) else 3 if m[1] == "scratch"
                else 2 if "pitch drop" in m[1] else 1)
        return "chop", lane, mode
    if result := _width(plan, op):
        return result
    if re.fullmatch(r"(?:(?:add|use|give me) )?(?:call (?:and|&) (?:response|answer)|"
                    r"trade (?:the )?(?:lead|melody|phrases|lines)|pass (?:the )?(?:melody|lead|riff)|"
                    r"let (?:the )?(?:reply|second (?:player|voice)) (?:answer|take over))", op):
        return "trade", "melody", 0
    if re.fullmatch(r"(?:make (?:it |(?:the |my )?(?:melody|lead|riff) )?)?(?:feel )?less repetitive|"
                    r"(?:it(?:'s| is) |(?:the )?(?:melody|lead|riff) (?:is |sounds )?)?(?:too )?repetitive|"
                    r"(?:add |give me )?(?:some )?(?:more )?(?:melodic )?variation|"
                    r"(?:change|vary|rewrite) (?:the )?(?:ending|last note|resolution)", op):
        return "turn", "melody", 0
    if m := re.fullmatch(r"(?:change up|change|vary|reshape|switch up) "+_SUBJECT+
                         r"(?: ending| at the end)?", op):
        part = _lane(plan, m[1])
        if part not in ("melody", "counter"):
            raise ValueError("Vary a lead or a reply. For drums, try a fill or simplify the hats.")
        return "turn", part, 0
    if m := re.fullmatch(r"(?:(?:make|let) (?:it |(?:the )?(?:melody|lead) )?)?"
                         r"(?:resolve|finish|end|land|fall|go) (higher|lower|up|down)", op):
        return "turn", "melody", 1 if m[1] in ("higher", "up") else -1
    if match := re.fullmatch(r"(?:(remove|clear|turn off) (?:the )?|(?:add|put|give me|use) (?:an? )?)?"
                             r"(?:(short|single|tape|dotted|ping[ -]?pong|bounce|bouncing) )?(echo|delay)"
                             r"(?: on| to| from| for)? "+_SUBJECT, op):
        if match[3] == "delay" and not match[1] and op.startswith("delay "):
            raise ValueError("For an echo, try “add tape delay to melody”.")
        lane = _lane(plan, match[4])
        if lane not in ("chords", "melody", "counter"):
            raise ValueError("Add echo to chords, melody or replies.")
        modes = {"short": 1, "single": 1, "bounce": 3, "bouncing": 3}
        return "echo", lane, 0 if match[1] else modes.get(match[2], 2)
    if match := re.fullmatch(r"(?:(remove|clear|open)(?: the)? filter(?: on| from)?|"
                             r"(?:add (?:a )?)?(?:low[ -]?pass|filter|muffle|darken|underwater|filtered)(?: filter)?(?: on)?)"
                             r"(?: "+_SUBJECT+r")?", op):
        lane = _lane(plan, match[2]) if match[2] else "all"
        if lane not in LANES+("all",):
            raise ValueError("Filter a whole part such as drums, bass, chords, melody or replies.")
        return "filter", lane, 0 if match[1] else 2
    if result := _feedback(plan, op):
        return result
    if re.fullmatch(r"(?:(?:give me|leave|put|add|make) )?(?:a )?(?:(?:one|1)[ -]beat )?"
                    r"(?:break|pause|stop|cut|rest|gap)(?: right)?", op):
        return "stop", "all", 4
    if re.fullmatch(r"(?:(?:play|add|do|put|give me) )?(?:a )?(?:(?:short|little|small) )?"
                    r"(?:(?:snare|drum) )?(?:roll|fill)", op):
        return "fill", "drums", 0
    if re.fullmatch(r"(?:lock|tighten|sync|align|connect)(?: up)? (?:the )?(?:kick|drums|bass|808)"
                    r"(?: (?:and|to|with) (?:the )?(?:bass|808|kick|drums))?(?: together)?", op):
        return "lock", "rhythm", 0
    if m := re.fullmatch(r"(?:put|place|add|play) "+_SUBJECT+r" (?:on|at) (?:the )?"
                         r"(?:(off[ -]?beats)|(?:(and of |& of )?(?:beats? )?"
                         r"([1-4])(&?)(?: and ([1-4])(&?))?))", op):
        key = _lane(plan, m[1])
        if key not in VOICES or key == "hand":
            raise ValueError("Place a drum such as a kick, clap, cowbell or shaker on beats 1–4 or the offbeats.")
        if m[2]:
            return "offhit", key, 15
        # One four-bit mask per placement. Never interpret a mixed instruction
        # such as "1 and 2&" as two downbeats.
        if m[3] and (m[5] or m[7]) or m[6] and bool(m[5]) != bool(m[7]):
            raise ValueError("Ask for the beats and the offbeats in separate edits.")
        action = "offhit" if m[3] or m[5] else "hit"
        return action, key, sum(1 << (int(t)-1) for t in {m[4], m[6]} if t)
    if m := re.fullmatch(r"(?:mute|drop(?: out)?|remove|lose|cut out|take out|no|without|stop|skip|silence) "+_SUBJECT, op):
        return "mute", _lane(plan, m[1]), 0
    if m := re.fullmatch(r"(?:simplify|thin(?: out)?|fewer|less|sparser) "+_SUBJECT, op):
        return "thin", _lane(plan, m[1]), 0
    for sign, verb, word in ((-1, r"lower|turn down|tuck|soften|reduce|quiet|less of", r"softer|quieter|lower|down"),
                             (1, r"boost|turn up|raise|lift|more of", r"louder|stronger|up")):
        m = re.fullmatch("(?:"+verb+") "+_SUBJECT+" ?"+_LEVEL, op)
        if not m:
            m = re.fullmatch(r"(?:turn |make )?"+_SUBJECT+" (?:"+word+") ?"+_LEVEL, op)
        if not m:
            # "Pull the drums out" and "bring the drums back" are ambiguous.
            if sign > 0:
                placement = r"(?:bring|move|push) "+_SUBJECT+r" (?:forward|up front|to the front|up)"
            else:
                placement = r"(?:pull|push|move) "+_SUBJECT+r" (?:further )?back(?: a (?:bit|little))?"
            m = re.fullmatch(placement+r"(?: in the mix)? ?"+_LEVEL, op)
        if m:
            value = float(m[2]) if m[2] else 2
            if not .1 <= value <= (6 if sign == 1 else 12):
                raise ValueError("Choose a cut up to 12 dB or a boost up to 6 dB.")
            return "level", _lane(plan, m[1]), round(value*sign, 1)
    raise ValueError(_HELP)


def parse(plan, sections, request):
    text = _normalize(request)
    scope, op, before = _locate(text)
    action, lane, value = _action(plan, op)
    if not scope:
        if action == "space" and any(s[0] == "Verse" for s in sections):
            scope = "verses"
        elif (action in ("turn", "trade") or action == "chop" and value) and any(s[0] == "Hook" for s in sections):
            scope = "last hook"
        elif action in ("fill", "stop", "hit", "offhit"):
            raise ValueError("Give the target bar or section, such as “add a fill before the last hook”.")
    windows = _windows(sections, scope)
    if before:
        if action not in ("stop", "fill", "chop"):
            raise ValueError("Use “before” for a break, sample cut or fill. Otherwise give the bar range.")
        windows = [[i-1, i] for i, _ in windows if i]
        if not windows:
            raise ValueError("There’s no bar before the start of the song.")
    elif action in ("fill", "stop"):
        windows = [[j-1, j] for _, j in windows]
    if action == "mute" and lane == "all":
        raise ValueError("Select an instrument to mute, or ask for a one-beat break.")
    return dict(action=action, lane=lane, windows=windows, amount=value)


def label(move):
    key, lane, value = move["action"], move["lane"], move["amount"]
    part = _TITLE.get(lane, lane)
    names = {"space": "Leave room for vocals", "lift": "Lift drums, bass and lead", "stop": "One beat of air",
             "fill": "Short snare pickup", "lock": "Lock bass to nearby kicks", "thin": "Simplify "+part,
             "mute": "Mute "+part, "level": f"{part.title()} {value:+g} dB"}
    if key == "turn":
        names[key] = ("Vary the "+part+" ending" if not value else
                      "Finish the "+part+(" higher" if value > 0 else " lower"))
    if key == "trade":
        names[key] = "Trade the lead with the reply"
    if key == "echo":
        names[key] = ("Clear echo on ", "Short echo on ", "Tape echo on ", "Bounce echo on ")[value] + part
    if key == "chop":
        from . import director_chops
        names[key] = director_chops.NAMES[value] + part
    if key == "width":
        names[key] = {-1: "Narrow ", 1: "Widen ", 0: "Restore natural width on "}[value] + (
            "instruments" if lane == "all" else part)
    if key == "filter":
        names[key] = ("Filter " if value else "Clear filter on ") + part
    if key in ("hit", "offhit"):
        suffix = "&" if key == "offhit" else ""
        beats = " and ".join(str(i+1)+suffix for i in range(4) if value & (1 << i))
        names[key] = f"Place {part} on {beats}"
    spans = [str(a+1) if b == a+1 else f"{a+1}–{b}" for a,b in move["windows"]]
    return names[key]+" · "+("bar " if len(spans)==1 and "–" not in spans[0] else "bars ")+", ".join(spans)
