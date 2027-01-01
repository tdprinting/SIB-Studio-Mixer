"""Explicit performance directions for a newly generated beat."""
from __future__ import annotations

import re

from . import studio_players, synth_palette


# A name in a brief and the same name in an exclusion must address the
# same installed player. In particular a clavinet request uses the TX81Z.
CAST_NAMES = {
    "clav": "clavi", "clavinet": "clavi", "clavi": "clavi", "clavisynth": "clavi",
    "tx81z clavisynth": "clavi", "studio grand": "piano", "studio grand piano": "piano",
    "acoustic archtop": "guitar", "acoustic archtop guitar": "guitar",
    "clean electric": "electric", "clean electric guitar": "electric",
    "muted electric guitar": "electric", "picked nylon": "nylon", "picked nylon guitar": "nylon",
    "tenor sax": "sax", "tenor saxophone": "sax", "alto sax": "sax", "alto saxophone": "sax",
    "plucked string": "pizz", "plucked strings": "pizz", "pizzicato": "pizz",
    "pizzicato string": "pizz", "pizzicato strings": "pizz",
    "vibes": "vibes", "vibraphone": "vibes", "orchestral stabs": "strings",
    "chime": "chimes", "chimes": "chimes", "church bells": "chimes",
}


def player_pattern(word):
    if word == "clean electric":
        return r"clean electric(?! (?:bass|piano|keys)\b)"
    return re.escape(word)


_PATCH = "|".join(player_pattern(s) for s in sorted((*synth_palette.WORDS, *studio_players.WORDS, *CAST_NAMES),
                                               key=len, reverse=True))
_LEADS = ("synth:lead", "synth:silk", "synth:vapor", "synth:rage", "synth:whine", "surge:lead", "surge:whine",
          "sf:0:80", "sf:0:81")

_INTRO_COUNT = r"(?:one|two|four|eight|[1248])[ -]bars?"
_COUNT_AFTER_INTRO = re.compile(
    rf"\bintro(?:duction)?(?: (?:for|of|lasting|is|lasts|at|to) |\s*[:=]\s*| )(?P<count>{_INTRO_COUNT})\b"
    r"(?! (?:loop|beat[ -]switch|verses?|hooks?|chorus(?:es)?|bridge|outro)\b)", re.I)
_INTRO = re.compile(
    r"\b(?:(?P<omit>no|without|skip|remove|cut)(?: an?| the| any)?|"
    r"(?P<length>one|two|four|eight|[1248])[ -]bars?|"
    r"(?P<feel>quick|short|brief|long|extended))\s+intro(?:duction)?\b", re.I)


def intro(text):
    """A count attached to an intro specifies the opening, not the song length."""
    text = _COUNT_AFTER_INTRO.sub(r"\g<count> intro", text or "")
    match = _INTRO.search(_COUNTED_PLAYER.sub(r"\g<count> intro", text))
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
    from . import beat_switch
    text = _COUNT_AFTER_INTRO.sub(r"\g<count> intro", text or "")
    text = _COUNTED_PLAYER.sub(r"\g<player> intro", text)
    return beat_switch.form_text(_INTRO.sub("intro", text)).lower()


_HOOK_BREAK = re.compile(
    r"\b(?:(?P<off>no|without|skip|remove)(?: the| a| any)? |"
    r"(?:(?:leave|put|add) )?(?:a )?(?P<count>half(?: a)?|1/2|0\.5|one and a half|1\.5|1½|one|two|1|2|a)[ -]beats?(?: of)? )"
    r"(?:pause|break|rest|gap|silence|space|drop(?:out)?|stop)"
    r"(?: (?P<only>only))? (?:before|going into|into|ahead of) (?:the |each |every |any )?"
    r"(?:(?P<last>last|final) )?(?:hooks?|chorus(?:es)?)\b", re.I)


def hook_breaks(text):
    """Read a rest before an entrance separately from the instruments and groove."""
    settings = {}

    def read(match):
        word = (match["count"] or "").lower()
        beats = (0. if match["off"] else .5 if word.startswith("half") or word in ("1/2", "0.5")
                 else 1.5 if word in ("one and a half", "1.5", "1½") else 2. if word in ("two", "2") else 1.)
        if match["last"]:
            settings["final_hook_drop_beats"] = beats
            if match["only"]:
                settings.setdefault("hook_drop_beats", 0.)
        else:
            settings["hook_drop_beats"] = beats
        return " "

    return _HOOK_BREAK.sub(read, text or ""), settings


_JOB = (r"(?P<counter>counter(?:[ -]?(?:melody|line|part))?|answering(?: (?:line|part))?|"
        r"repl(?:y|ies)|answers?|responses?|responding|fills?)|"
        r"(?P<chords>chords?|chord part|accompaniment|comping|rhythm part|underneath)|"
        r"(?P<melody>(?:main |lead )?melody|lead(?: line)?|(?:main )?(?:hook|riff|motif)|on top)")
_AFTER = re.compile(r"\s+(?:(?:on|for|as|playing|plays) (?:the )?)?(?:" + _JOB + r")\b"
                    r"(?! (?:singer|vocals?|progression|chart)\b)", re.I)
_BEFORE = re.compile(r"\b(?:" + _JOB + r")\s+(?:played |taken )?(?:on|by|with|from) (?:an? |the )?$", re.I)
_PREFIX = re.compile(r"\b(?:(?P<counter>counter[ -]?melody|answering|responding)|"
                     r"(?P<melody>lead|(?:main |lead )?melody)|(?P<chords>rhythm|comping))\s+$", re.I)


_PIANO = (r"(?:(?:soft felt|felt|upright|grand|electric|tape|fm|rhodes|c5|suitcase|tine) )?piano|"
          r"(?:electric |felt |fm )?keys|stage ?73|rhodes|felt grand|muted grand")
_RANGE = re.compile(
    rf"\b(?:(?P<low>(?:deep )?(?:low(?:er)?(?:[ -](?:register|octave|pitched))?|down[ -]?tuned)|deep)"
    rf"|(?P<high>high(?:er)?(?:[ -](?:register|octave|pitched))?))[ -]+(?P<name>{_PIANO})\b"
    rf"|\b(?P<player>{_PIANO}) (?:an? |one )?octave (?P<where>down|up|higher|lower)\b", re.I)


def keyboard_text(text):
    """Keep 'lead on low piano' and 'without low piano' in the player grammar.

    Index each register cue by its position in the cleaned prompt.
    The omissions pass blanks excluded players without changing those offsets.
    """
    cues, result, last, removed = {}, [], 0, 0
    for match in _RANGE.finditer(text):
        name = match["name"] or match["player"]
        low = match["low"] or (match["where"] or "").lower() in ("down", "lower")
        cues[match.start()-removed] = name, -1 if low else 1
        result.extend((text[last:match.start()], name))
        last = match.end()
        removed += len(match[0])-len(name)
    return "".join(result) + text[last:], cues


def keyboard_parts(requests, sounds):
    """Address only the requested keyboard, even if a second one is playing."""
    parts = {}
    keys = player_sounds("piano")
    for name, job, direction in requests:
        specific = player_sounds(name)
        order = (job,) if job else ("melody", "chords", "counter")
        candidates = [k for k in order if sounds.get(k) in keys and k not in parts]
        if candidates:
            part = next((k for k in candidates if sounds[k] in specific), candidates[0])
            parts[part] = direction
    return parts


def named_players(text, hits):
    """Read the job next to an instrument, separately from the order players are named."""
    jobs = {}
    implied = {}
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
        elif text[start:end] == "orchestral stabs":
            implied.setdefault("chords", role)
            continue
        else:
            continue
        # An explicit lead or melody outranks a passing mention of a hook.
        target = implied if job[part].endswith(("hook", "riff", "motif")) else jobs
        target.setdefault(part, role)
    return {**implied, **jobs}, descriptors


_FELT = r"(?:(?:soft )?felt (?:piano|grand|keys)|muted grand)"
_CHORD_PLAYER = (rf"(?:{_PATCH}|{_FELT}|(?:electric |acoustic |nylon |steel[ -]string |jazz |clean )?guitar|"
                 r"(?:upright |grand |electric |tape |fm )?piano|stage ?73|rhodes|strings?|(?:electric )?keys|organ|harp|pad)")
_PART = (r"(?:(?:a|an|the) )?(?:drums?(?: kit)?|(?:(?:electric|upright|sub) )?bass(?: guitar)?|"
         r"(?:(?:deep|sliding|round|punchy|driven|melodic|moving) ){0,4}808s?(?: bass)?|"
         rf"chords? (?:played )?(?:on|with|by|from) (?:an? |the )?{_CHORD_PLAYER}|"
         rf"(?:{_CHORD_PLAYER} )?chords?)")
_LIST = rf"{_PART}(?:(?:\s*,\s*(?:and )?|\s*(?:&|\+)\s*|\s+and\s+){_PART})*"
_ONLY = re.compile(
    rf"\b(?:(?:only|just) (?P<after>{_LIST})|(?P<before>{_LIST})[ -]only)\b"
    r"(?=\s*(?:$|[;.!?]|\b(?:beat|loop|instrumental|song|at \d+|in [a-g](?:#|b)?(?:m| major| minor)?|"
    r"with (?:an? )?(?:(?:one|two|four|eight|[1248])[ -]bars?|short|long|quick) intro)\b|"
    r",\s*(?!(?:with |and )?(?:a |an )?(?:vocal|singer|guitar|piano|keys|strings|lead|fiddle))))", re.I)

_NEGATIVE = re.compile(r"\b(?:no|without|skip|avoid|leave out|remove|mute|"
                       r"(?:don['’]t|do not) (?:add|use|include|play))\s+", re.I)
_NEXT = re.compile(r"(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or|&)\s+)", re.I)
_ORDINAL = r"first|last|second|third|final|1st|2nd|3rd"
_TOGETHER = r"(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+|\s*&\s*)"
_RUN = r"(?:first|last|final) (?:two|three|[23])"
# In "hook first, third pre-hook: 8 bars", first belongs to the opening order.
_VISITS = (rf"(?<!hook[ -])(?<!chorus[ -])(?<!verse[ -])"
           rf"(?:{_RUN}|(?:{_ORDINAL})(?:{_TOGETHER}(?:{_ORDINAL})){{0,2}})")
_NUMBER = r"(?:[123]|one|two|three)\b(?![ -](?:bars?|beats?|verses?|hooks?|chorus(?:es)?)\b)"
_SECTION = (rf"(?:the )?(?:(?P<visit>{_VISITS}) )?"
            r"(?P<section>intro|verses?|pre[ -]?(?:hooks?|chorus(?:es)?)|hooks?|chorus(?:es)?|bridge|outro)\b"
            rf"(?: (?P<number>{_NUMBER}(?:{_TOGETHER}{_NUMBER}){{0,2}}))?")
_MENTION = re.compile(rf"\b{_SECTION}", re.I)
_BAR_COUNT = r"four|eight|twelve|sixteen|4|8|12|16"
_BARS = rf"(?P<bars>{_BAR_COUNT})[ -]bars?"
_SECTION_FEEL = r"sung|vocal|open|drumless|bassless|melodic|rap|instrumental"
_AFTER_SECTION = r"(?: (?:for|of|with|lasting|is|are|lasts?|at|to) |\s*[:=]\s*| )"
_COUNT_LAST = re.compile(
    rf"\b(?<!pre-)(?<!pre )(?P<description>{_SECTION})"
    rf"(?:{_AFTER_SECTION}|,\s*(?=(?:{_BAR_COUNT})[ -]bars? each\b))"
    rf"{_BARS}\b(?: each)?(?! (?:loop|beat[ -]switch)\b)", re.I)
_GUITAR_SOLO = (r"(?P<solo>(?:(?:electric|acoustic|clean|jazz|nylon|steel[ -]string|"
                r"(?:pedal|lap)[ -]steel) )?guitar solo|(?:pedal|lap)[ -]steel solo)")
_COUNT_SOLO = re.compile(rf"\b{_BARS}(?: of)? {_GUITAR_SOLO}\b(?! loop\b)", re.I)
_SOLO_COUNT = re.compile(rf"\b{_GUITAR_SOLO}{_AFTER_SECTION}{_BARS}\b(?! loop\b)", re.I)


def _addresses(where, early=None):
    """Expand a shared instruction; negative visits follow the end of the song."""
    section = where["section"].lower()
    role = ("Pre-Hook" if section.startswith("pre") else "Verse" if section.startswith("verse")
            else "Hook" if section.startswith(("chorus", "hook")) else section.title())
    visit = (early or where["visit"] or where["number"] or "").lower()
    if not visit:
        return role, (0,)
    numbers = {"one": 1, "first": 1, "1": 1, "1st": 1, "two": 2, "second": 2, "2": 2, "2nd": 2,
               "three": 3, "third": 3, "3": 3, "3rd": 3, "last": -1, "final": -1}
    if re.fullmatch(_RUN, visit):
        first, count = visit.split()
        size = numbers[count]
        return role, tuple(range(1, size+1) if first == "first" else range(-size, 0))
    return role, tuple(dict.fromkeys(numbers[word] for word in re.split(_TOGETHER, visit)))


def verse_count(text):
    """Read the number of verses after separating bar counts, before local rests."""
    text = (text or "").lower()
    if "verse" not in text:
        return
    # "Verse one" identifies a visit. "One verse" asks for a shorter form.
    text = re.sub(r"\b(?:no|without|skip|avoid|remove) (?:the |a )?"
                  r"(?:(?:third|3rd) verse|verse (?:three|3))\b(?! (?:tune|melody|lead)\b)", "", text)
    feel = rf"(?:(?:{_SECTION_FEEL}) )?"
    if re.search(rf"\b(?:(?:3|three)(?:\s*[x×])?[ -]{feel}verses?|"
                 rf"(?:third|3rd) {feel}verse|verse (?:three|3)(?![ -]bars?))\b", text):
        return 3
    for match in _MENTION.finditer(text):
        if match["section"].startswith("verse") and 3 in _addresses(match)[1]:
            return 3
    if re.search(rf"\b(?:1|one|single)[ -]{feel}verse\b", text):
        return 1
    if re.search(rf"\b(?:two|2)[ -]{feel}verses?\b", text):
        return 2


def section_lengths(text):
    """Separate section counts from loop lengths, preserving local playing directions."""
    if "bar" not in (text or "").lower():
        return text, []
    text = re.sub(r"\b([123])\s*[x×]\s*(?=(?:4|8|12|16)[ -]bars? verses?\b)", r"\1 ", text, flags=re.I)
    requests = []
    words = {"four": 4, "eight": 8, "twelve": 12, "sixteen": 16}
    # A requested guitar break belongs on the bridge of the automatic form.
    # Retain the original instrument name for the band and the solo writer.
    def solo(match):
        if re.search(r"\b(?:no|without|skip|avoid|remove)(?: an?| the| any)? $",
                     match.string[:match.start()], re.I):
            return match["solo"]
        return match["bars"]+"-bar bridge with "+match["solo"]

    if "solo" in text.lower():
        text = _SOLO_COUNT.sub(solo, _COUNT_SOLO.sub(solo, text))
    # Resolve the count before a section first: "verse 1 8 bars" and
    # "8 bar verse 1" specify the same visit.
    def read(match):
        prefix = match.groupdict()
        early = prefix.get("early") or prefix.get("ordinal")
        kind, visits = _addresses(match, early)
        if kind == "Intro" or re.search(r"\bbeat[ -]switch (?:for|over|lasting) $",
                                       match.string[:match.start()], re.I):
            return match[0]
        description = match["description"]
        if early:
            description = early+" "+description
        if player := prefix.get("players"):
            if prefix.get("only") or kind in ("Bridge", "Outro"):
                description = player+" only in the "+description
            else:
                description = player+" "+description
        elif feel := prefix.get("feel"):
            if feel.lower() in ("drumless", "bassless"):
                description = feel+" "+description
            else:
                # Keep the performance cue intact: "first sung hook".
                start = len(description) - (match.end()-match.start("section"))
                description = description[:start]+feel+" "+description[start:]
        count = match["bars"].lower()
        bars = int(count) if count.isdigit() else words[count]
        requests.extend(dict(role=kind, visit=visit, bars=bars) for visit in visits)
        # "No hats in verse 1, 8-bar chorus" starts a new instruction.
        # Without the count, the chorus could inherit the verse's rest.
        if re.search(r",\s*(?:and\s+)?(?:an?\s+|the\s+)?$", match.string[:match.start()], re.I):
            description = "; "+description
        return description

    clean = _COUNT_FIRST.sub(read, text)
    clean = _COUNT_LAST.sub(read, clean)
    return re.sub(r",\s*;", ";", clean), requests


_PREP = r"(?:in|during|for|on|throughout)"
_LOCAL = re.compile(rf"\s+{_PREP} "+_SECTION, re.I)
_MORE_SECTIONS = re.compile(
    rf"(?:\s*,\s*(?:(?:and|or) )?|\s+(?:and|or|&) )(?:(?:{_PREP}) )?{_SECTION}"
    r"(?! (?:melody|lead|guitar|vocals?|singer|bass|drums?|chords?|solo)\b)", re.I)
_HATS = r"(?:hi(?:gh)?[ -]?)?hats?"
PICKED_BASS = re.compile(r"\b(?:pick|picked|plectrum)[ -](?:electric )?bass\b", re.I)
DRUM_KITS = {"flash pop": "flashpop", "flash": "flashpop", "dust cut": "dustcut", "night wire": "nightwire",
             "brush room": "brushroom", "cross stick": "crossstick", "cross-stick": "crossstick",
             "wide clap": "wideclap", "wide-clap": "wideclap", "dry room": "dryroom",
             "soft room": "softroom", "roadhouse": "roadhouse", "live sticks": "livesticks"}
_KIT_SUFFIX = r"(?:drum kits?|kits?|drums?)"
_KIT_NAME = "|".join(DRUM_KITS)
# A direction like "no wide clap" describes a hand, not a whole kit.
_OMIT_KIT = "|".join(name+(rf"(?= {_KIT_SUFFIX}\b)" if name.startswith("wide") else "") for name in DRUM_KITS)
KIT_REQUEST = re.compile(rf"\b({_KIT_NAME}) {_KIT_SUFFIX}\b", re.I)
_KIT = (r"kicks?(?: drums?)?|bass drums?|snares?(?: drums?)?|(?:wide[ -])?(?:hand[ -]?)?claps?|"
        r"rim(?:[ -]?(?:shot|click))?s?|side[ -]?sticks?|snaps?|shakers?|"
        rf"(?:closed|open) {_HATS}")
_SOLO_PART = (rf"(?:(?:a|an|the) )?(?:{_CHORD_PLAYER}|fiddle|banjo|harmonica|pedal[ -]steel(?: guitar)?|"
              rf"(?:lead |rhythm ){_CHORD_PLAYER}|{_KIT}|{_HATS}|back[ -]?beat|"
              r"lead(?: melody| line)?|melody|counter(?:[ -]?melody)?|(?:wordless )?vocals?)")
_LOCAL_PART = rf"(?:{_PART}|{_SOLO_PART})"
_LOCAL_LIST = rf"{_LOCAL_PART}(?:(?:\s*,\s*(?:and )?|\s*(?:&|\+)\s*|\s+and\s+){_LOCAL_PART})*"
_CONNECTED = rf"{_LOCAL_PART}(?:(?:\s*(?:&|\+)\s*|\s+and\s+){_LOCAL_PART})*"
_COUNT_FIRST = re.compile(
    rf"\b(?:(?P<early>{_VISITS}) )?{_BARS}(?: of| per| (?:in|for)(?: each)?| each)? (?:(?P<ordinal>{_VISITS}) )?"
    rf"(?:(?P<feel>{_SECTION_FEEL}) |"
    rf"(?P<players>{_CONNECTED})(?P<only>[ -]only)? )?"
    rf"(?P<description>{_SECTION})(?! loop\b)", re.I)
_COUNTED_PLAYER = re.compile(
    rf"\b(?P<count>{_INTRO_COUNT}) (?P<player>{_CONNECTED})(?:[ -]only)? intro(?:duction)?\b", re.I)
_ONLY_SECTION = re.compile(
    rf"\b(?:(?:only|just) (?P<after>{_LOCAL_LIST})|(?P<before>{_CONNECTED})[ -]only)"
    rf"\s+(?:{_PREP} )?{_SECTION}(?! (?:melody|lead|singer|solo)\b)", re.I)
_SECTION_ONLY = re.compile(
    rf"\b{_SECTION}(?: with| using|:| is)? (?:just|only) (?P<after>{_LOCAL_LIST})\b"
    rf"(?! (?:{_PREP}|melody|lead|singer|solo)\b)", re.I)
_BREAK = re.compile(r"\b(?P<part>drumless|bassless) "+_SECTION, re.I)
_NO_VERSE = re.compile(
    _NEGATIVE.pattern + rf"(?:a |the |any )?(?:(?P<visit>{_VISITS})[ -])?"
    r"(?:verse (?:melod(?:y|ies)|tune|lead(?: melody| line)?)|melodic verses?)\b"
    r"(?! (?:synth|guitar|vocal|singer)s?\b)", re.I)
PLAYER = (rf"(?:{_PATCH}|{_FELT}|{PICKED_BASS.pattern}|(?:electric |acoustic |clean |nylon |jazz |steel[ -]string )?guitars?|"
          r"(?:pedal|lap)[ -]steel(?: guitar)?|steel guitar|grand piano|electric (?:piano|keys)|pianos?|"
          r"keys|rhodes|stage ?73|fiddles?|banjos?|harmonicas?|strings|flutes?|pads?|organs?|"
          r"harps?|cellos?|sax(?:ophones?)?|brass|trumpets?|bells?|chimes?|hand ?pans?)")
LEAD_PLAYER = re.compile(rf"\blead (?={PLAYER}\b|synths?\b)", re.I)
_JOB_WORD = (r"(?:lead(?: melody| line)?|melody|hook|riff|motif|counter(?:[ -]?(?:melody|line|part))?|"
             r"repl(?:y|ies)|answers?|answering|responses?|responding|fills?|rhythm|chords?|chord part)")
WORDLESS_HOOK = r"wordless (?:refrains?|hooks?|chorus(?:es)?)"
HOOK = r"(?:(?:last|final|returning|instrumental) )*(?:hook|chorus|refrain)"
_OMIT_ITEM = re.compile(
    r"(?:(?:a|an|the|any)\s+)?(?:"
    r"(?P<solo>(?:(?:lead |acoustic |electric |pedal steel )?guitar |(?:pedal|lap)[ -]steel )?solos?)|"
    rf"(?P<wordless>{WORDLESS_HOOK})|"
    rf"(?P<harmony>(?:added |extra )*(?:(?:{HOOK}|instrumental|(?:backing )?vocal|backing) )?harmon(?:y|ies))|"
    r"(?P<cuts>(?:vocal )?(?:chops?|chopping|stutters?|chopped vocals?))|"
    r"(?P<voice>(?:lead |female |male |wordless )*(?:vocals?|voices?|singers?|singing|duet))|"
    rf"(?P<hats>{_HATS})|(?P<backbeat>back[ -]?beat)|"
    rf"(?P<named_kit>{_OMIT_KIT})(?: {_KIT_SUFFIX})?|"
    rf"(?P<kit>{_KIT}|crash(?:es| cymbals?)?|ride(?:s| cymbals?)?|cymbals?|toms?|percussion)|"
    r"(?P<synth>synth[ -]leads?|lead synths?|synth bass)|"
    r"(?P<low>808s?(?: bass)?|sub[ -]?bass)|"
    rf"(?P<job>{_JOB_WORD})\s+(?:(?:on|by|played on) (?:the |an? )?)?(?P<by>{PLAYER})|"
    rf"(?P<sound>{PLAYER})(?:\s+(?:(?:on|as|playing) (?:the )?)?(?P<part>{_JOB_WORD}))?|"
    r"(?P<all_synths>synth(?:esi[sz]er)?s?)|"
    r"(?P<mute>drums?(?: kit)?|bass(?: line|line| guitar)?|lead(?: melody| line)?|melody|"
    r"counter(?:[ -]?melody)?|chords|chord part))\b"
    r"(?!\s+(?:solo\w*|singer\w*|vocal\w*|break\w*|fill\w*|guitar\w*|synth\w*|"
    r"chops?|rolls?|slides?|glides?|sliding|gliding|portamento|pickups?|runs?|movement|harmonics?)\b)", re.I)

_EXCLUDE = {
    "guitar": ("guitar", "clean", "bridgegtr", "jazzgtr", "steelgtr", "nylon", "twang", "stickgtr", "pedalsteel"),
    "electric guitar": ("clean", "bridgegtr", "jazzgtr", "twang", "pedalsteel"),
    "acoustic guitar": ("guitar", "nylon", "steelgtr", "stickgtr"),
    "clean guitar": ("clean",), "nylon guitar": ("nylon",), "jazz guitar": ("jazzgtr",),
    "steel-string guitar": ("steelgtr",), "steel string guitar": ("steelgtr",),
    "piano": ("grand", "c5grand", "piano", "felt", "stage73", "fmkeys", "cp80", "pianet", "wurli"),
    "electric piano": ("stage73", "fmkeys", "cp80", "pianet", "wurli"),
    "stage73": ("stage73",), "stage 73": ("stage73",),
    "fiddle": ("solo",), "flute": ("flute",), "harmonica": ("harmonica",),
    "banjo": ("banjo",), "strings": ("strings", "pizz", "cello", "solo"),
    "organ": ("organ", "drawbar"), "harp": ("harp",), "cello": ("cello",), "sax": ("sax",),
    "brass": ("brass", "trumpet", "horn"), "trumpet": ("brass", "trumpet"),
    "bell": ("vibes", "chimes"), "chime": ("chimes",), "handpan": ("handpan",), "hand pan": ("handpan",),
}


def player_sounds(item):
    """Sound IDs covered by a named performer, including portable alternatives."""
    if PICKED_BASS.fullmatch(item):
        return {"live:pickbass"}
    if item in CAST_NAMES:
        from . import session
        return {"live:"+session.ROLE[CAST_NAMES[item]]}
    if item in studio_players.WORDS:
        return {"live:"+studio_players.WORDS[item]}
    if item in synth_palette.WORDS:
        return {"synth:"+synth_palette.WORDS[item]}
    if re.fullmatch(_FELT, item):
        return {"live:felt"}
    if item == "grand piano":
        return {"live:grand", "live:c5grand", "live:felt", "synth:piano", "sf:0:0"}
    if item.startswith(("pedal", "lap", "steel guitar")):
        return {"live:pedalsteel"}
    name = {"keys": "piano", "rhodes": "electric piano", "electric keys": "electric piano",
            "strings": "strings", "brass": "brass",
            "saxophone": "sax", "saxophones": "sax"}.get(item, item.removesuffix("s"))
    blocked = {"live:"+x for x in _EXCLUDE.get(name, ())}
    if name in ("guitar", "acoustic guitar", "nylon guitar"):
        blocked.add("synth:nylon")
    if name == "guitar":
        blocked.update("sf:0:"+str(n) for n in range(24,32))
    if name == "piano":
        blocked.update(("synth:tapekeys", "synth:epiano", "synth:piano", "dexed:7", "dexed:8", "dexed:9", "dexed:10"))
        blocked.update("sf:0:"+str(n) for n in range(6))
    elif name == "electric piano":
        blocked.update(("synth:tapekeys", "synth:epiano", "sf:0:2", "sf:0:4", "sf:0:5", "dexed:10"))
    elif name == "organ":
        blocked.update(("dexed:16", "sf:0:16", "sf:0:17", "sf:0:18", "sf:0:19"))
    elif name == "pad":
        blocked.update(("synth:pad", "synth:drift", "synth:halo", "surge:pad"))
    elif name == "brass":
        blocked.add("synth:velvet")
    elif name == "bell":
        blocked.update(("synth:bell", "synth:prism", "synth:alloy"))
    return blocked


def _omitted_lists(text):
    through = 0
    for prefix in _NEGATIVE.finditer(text):
        if prefix.start() < through:
            continue
        at = prefix.end()
        items = []
        while match := _OMIT_ITEM.match(text, at):
            items.append(match)
            link = _NEXT.match(text, match.end())
            if not link:
                break
            at = link.end()
            # "No kick and no bass in verse two" shares a single qualifier.
            # A comma before another 'no' starts an independent direction.
            if "," not in link[0] and (again := _NEGATIVE.match(text, at)):
                at = again.end()
        if items:
            through = items[-1].end()
            yield prefix.start(), items


def _named_job(match):
    instrument = (match["sound"] or match["by"]).lower()
    job = (match["job"] or match["part"] or "").lower()
    part = (None if not job else "chords" if job.startswith(("chord", "rhythm")) else
            "melody" if job.startswith(("lead", "melody", "hook", "riff", "motif")) else "counter")
    return instrument, part


def _kit_voices(item):
    if item["hats"]:
        return ("hat", "openhat", "pedal")
    if item["backbeat"]:
        return ("snare", "clap", "rim", "snap")
    name = item["kit"].lower()
    if name.startswith(("bass", "kick")):
        return ("kick",)
    if name.startswith("side"):
        return ("rim",)
    if name.startswith("cymbal"):
        return ("crash", "ride", "hat", "openhat", "pedal")
    if name.startswith("ride"):
        return ("ride",)
    if name.startswith("tom"):
        return ("htom", "ltom")
    if name.startswith("percussion"):
        return ("perc", "shaker", "cowbell", "cabasa")
    if name.startswith(("open", "closed")):
        return ("openhat",) if name.startswith("open") else ("hat",)
    return (next(k for k in ("snare", "clap", "rim", "snap", "shaker", "crash") if k in name),)


def _ensemble(names):
    """Name instruments in the casting text and chairs in the section list."""
    parts, choices, hits = set(), [], set()
    full_kit = False
    for name in re.split(r"\s*,\s*(?:and )?|\s*(?:&|\+)\s*|\s+and\s+", names.lower()):
        name = re.sub(r"^(?:a|an|the) ", "", name)
        if re.fullmatch(_PART, name):
            part = ("drums" if name.startswith("drum") else "chords" if "chord" in name else "bass")
            full_kit |= part == "drums"
            choices.append(name)
        elif (item := _OMIT_ITEM.fullmatch(name)) and item.lastgroup in ("hats", "kit", "backbeat"):
            part = "drums"
            hits.update(_kit_voices(item))
        elif name in ("lead", "lead melody", "lead line", "melody"):
            part = "melody"
        elif name.startswith("counter"):
            part = "counter"
        elif "vocal" in name:
            part = "counter"
            choices.append("with a wordless vocal")
        elif name.startswith(("lead ", "rhythm ")):
            part = "melody" if name.startswith("lead ") else "chords"
            choices.append(name)
        elif re.fullmatch(_CHORD_PLAYER, name) and "chords" not in parts:
            part = "chords"
            choices.append(name+" chords")
        else:
            part = "melody"
            choices.append(name+" melody")
        parts.add(part)
    rule = dict(only=[k for k in ("drums", "bass", "chords", "melody", "counter") if k in parts])
    if hits and not full_kit:
        rule["only_hits"] = sorted(hits)
    return rule, choices


def section_requests(text):
    """Remove local directions from global casting. Store visits, not bar offsets."""
    if not re.search(r"\b(?:intro|verses?|(?:pre)?(?:hooks?|chorus(?:es)?)|bridge|outro)\b", text or "", re.I):
        return text, []
    from . import motion
    text = motion.player_text(text)
    text = _COUNTED_PLAYER.sub(r"\g<count> intro with only \g<player>", text)
    clean = list(text)
    rules = []
    choices = []

    def add(where, **parts):
        role, visits = _addresses(where)
        rules.extend(dict(role=role, visit=visit, **parts) for visit in visits)

    def local(where, **parts):
        add(where, **parts)
        end = where.end()
        while more := _MORE_SECTIONS.match(text, end):
            add(more, **parts)
            end = more.end()
        return end

    for match in _NO_VERSE.finditer(text):
        add(dict(visit=match["visit"], section="verse", number=None), omit=["melody"])
        clean[match.start():match.end()] = " " * len(match[0])
    for match in _BREAK.finditer(text):
        end = local(match, omit=["drums" if match["part"].lower() == "drumless" else "bass"])
        clean[match.start():end] = " " * (end-match.start())
    for match in (*_ONLY_SECTION.finditer(text), *_SECTION_ONLY.finditer(text)):
        if not "".join(clean[match.start():match.end()]).strip():
            continue
        rule, players = _ensemble(match["after"] or match["before"])
        end = local(match, **rule)
        # Leave positive sound choices (e.g. a moving 808) in the casting text.
        # Keep a boundary so a preceding exclusion cannot swallow that list.
        casting = ";"+", ".join(players)+";"
        if len(casting) > end-match.start():
            choices.append(casting)
            casting = ";"
        clean[match.start():end] = casting.ljust(end-match.start())
    for start, items in _omitted_lists(text):
        where = _LOCAL.match(text, items[-1].end())
        if not where:
            continue
        excluded = set()
        players = []
        kit = set()
        for item in items:
            if item["mute"]:
                name = item["mute"].lower()
                excluded.add("drums" if name.startswith("drum") else "bass" if name.startswith("bass")
                             else "chords" if name.startswith("chord") else "counter" if name.startswith("counter")
                             else "melody")
            elif item["voice"]:
                excluded.add("vocal")
            elif item["low"]:
                excluded.add("sub")
            elif item["kit"] or item["hats"] or item["backbeat"]:
                kit.update(_kit_voices(item))
            elif item["sound"] or item["by"]:
                name, part = _named_job(item)
                players.append(dict(part=part, sounds=sorted(player_sounds(name))))
        if excluded or players or kit:
            extra = {}
            if players:
                extra["players"] = players
            if kit:
                extra["omit_hits"] = sorted(kit)
            end = local(where, omit=sorted(excluded), **extra)
            clean[start:end] = " " * (end-start)
    return "".join(clean+choices), rules


def singer_text(text):
    """Excluding backing voices or edits must leave the requested singer intact."""
    if not re.search(r"wordless|harmon|chop|stutter", text, re.I):
        return text
    clean = list(text)
    for _, items in _omitted_lists(text):
        for match in items:
            if match["wordless"] or match["harmony"] or match["cuts"]:
                clean[match.start():match.end()] = " " * len(match[0])
    return re.sub(r"\binstrumental harmon(?:y|ies)\b", "", "".join(clean), flags=re.I)


def declined_layer(text, layer, *, vocal=True):
    """Distinguish a layer from the whole band, including lists after 'without'."""
    for _, items in _omitted_lists(text or ""):
        where = _LOCAL.match(text, items[-1].end())
        if where and (vocal or not re.search(r"\b(?:hooks?|chorus(?:es)?)\b", where[0], re.I)
                      or re.search(r"\b(?:first|second)\b", where[0], re.I)):
            continue
        for item in items:
            if not item[layer]:
                continue
            context = item[layer].lower()
            if layer == "harmony" and ("instrumental" in context if vocal else "vocal" in context):
                continue
            return True
    return False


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
    for start, items in _omitted_lists(text):
        # A section qualifier applies to the entire list. Keep it out of
        # the global mutes and never cast a negated instrument as a request.
        stop = items[-1].end()
        clean[start:stop] = " " * (stop-start)
        if _LOCAL.match(text, stop):
            continue
        for match in items:
            item = match[match.lastgroup].lower()
            if match["sound"] or match["by"]:
                name, part = _named_job(match)
                if not part:
                    blocked.update(player_sounds(name))
                    continue
                per_part.setdefault(part, set()).update(player_sounds(name))
                if part == "melody" and "guitar" in name:
                    intent["no_solo"] = True
            elif match.lastgroup in ("voice", "solo", "hats", "backbeat"):
                intent["no_"+match.lastgroup] = True
            elif match["named_kit"]:
                blocked.add("kit:"+DRUM_KITS[item])
            elif match["kit"]:
                intent["omit_hits"] = sorted(set(intent.get("omit_hits", ())).union(_kit_voices(match)))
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
            # Long exclusion lists can exhaust the whole first group.
            # Only draw on another family if none of that group can play.
            choices = ["live:"+name for name in options if "live:"+name not in avoid]
            if not choices:
                choices = ["live:"+name for name in ("nylon", "cello", "flute", "clean", "banjo")
                           if "live:"+name not in avoid]
            if not choices:
                raise ValueError("Leave an instrument available for the "+part+" part.")
        else:
            choices = ["synth:"+name for name in ("epiano", "pad", "pluck", "bell", "arp")
                       if "synth:"+name not in avoid]
            if not choices:
                # A portable fallback still needs a voice when the recorded
                # bank and external instruments are unavailable.
                choices = [sid for sid in ("synth:nylon", "synth:piano") if sid not in avoid]
                if not choices:
                    continue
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
