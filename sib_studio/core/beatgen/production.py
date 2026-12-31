"""Original production directions. Reference names only choose musical parameters."""
from __future__ import annotations

import random
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Direction:
    name: str
    style: str
    mood: str
    tempos: tuple[int, int]
    leads: str
    harmony: str
    answers: str
    rhythms: str
    feel: str
    bass: str
    idea: str


DIRECTIONS = {
    "night": Direction("After hours", "rnb", "romantic", (72,86), "grand clean vibes",
                       "piano strings grand", "trumpet harp clean", "sustain broken", "laid back",
                       "808", "after hours, dark and intimate with a soft sub"),
    "coast": Direction("Island bounce", "afro", "chill", (100,113), "kalimba clean balafon",
                       "guitar grand clean", "pizz flute vibes", "syncopated stabs", "flowing",
                       "bass", "island bounce, warm keys and hand percussion"),
    "haze": Direction("Slow burn", "melodic_trap", "mysterious", (128,154), "guitar harp clean",
                      "strings grand", "pizz flute trumpet", "broken sustain", "flowing",
                      "808", "slow burn, psychedelic trap with a hazy outro"),
    "switch": Direction("Beat switch", "trap", "dark", (140,158), "pizz grand vibes",
                        "strings piano", "harp trumpet flute", "pulse sustain", "driving",
                        "808", "beat switch, dark trap with a new groove halfway through"),
    "story": Direction("Story verse", "boombap", "emotional", (82,100), "piano grand guitar",
                       "strings grand", "pizz trumpet flute", "sustain broken", "laid back",
                       "upright", "story verse, intimate and cinematic, leave room to rap"),
    "pressure": Direction("Rapid fire", "trap", "aggressive", (142,162), "piano grand",
                          "pizz strings", "trumpet pizz clean", "stabs pulse", "driving",
                          "808", "rapid fire, hard drums with stops for fast rap"),
}


@dataclass(frozen=True)
class Color:
    """Hints for an existing rap band, with the first groove favored on auto."""
    lane: str
    tempos: tuple[int, int]
    flows: tuple[str, ...]
    trios: tuple[tuple[str, str, str], ...]


# Pick a lead, accompaniment and reply as a unit. The actual players still go
# through the same instrument locks, acoustic palette and exclusions as usual.
COLORS = {
    "funk": Color("bay", (88, 103), ("swing", "push", "late"), (
        ("clavi", "wurli", "sax"), ("clean", "drawbar", "trumpet"),
        ("fmkeys", "clavi", "flute"), ("jazzgtr", "pianet", "sax"),
        ("clavi", "stage73", "clean"), ("clean", "wurli", "flute"))),
    "cinematic": Color("soul", (82, 99), ("push", "swing", "late"), (
        ("cp80", "strings", "horn"), ("clean", "grand", "cello"),
        ("grand", "cello", "flute"), ("pizz", "piano", "solo"),
        ("steelgtr", "strings", "cp80"), ("felt", "strings", "clarinet"))),
    "bass_first": Color("bars", (132, 158), ("push", "late", "swing"), (
        ("pizz", "clavi", "horn"), ("glass", "pianet", "clean"),
        ("clavi", "pizz", "trumpet"), ("marimba", "cp80", "flute"),
        ("harp", "piano", "pizz"), ("vibes", "clavi", "brass"))),
    "conversational": Color("bars", (98, 114), ("late", "swing", "float"), (
        ("clavi", "pianet", "clarinet"), ("marimba", "wurli", "pizz"),
        ("pizz", "pianet", "flute"), ("clean", "clavi", "vibes"),
        ("glass", "pizz", "sax"), ("vibes", "pianet", "clean"))),
    "crossover": Color("orbit", (118, 142), ("float", "swing", "push"), (
        ("clean", "cp80", "vibes"), ("grand", "nylon", "strings"),
        ("nylon", "pianet", "flute"), ("jazzgtr", "stage73", "harp"),
        ("cp80", "clean", "cello"), ("steelgtr", "wurli", "glass"))),
    "anthem": Color("orbit", (118, 138), ("float", "swing", "push"), (
        ("vibes", "steelgtr", "stage73"), ("glass", "steelgtr", "strings"),
        ("felt", "steelgtr", "vibes"), ("stage73", "steelgtr", "glass"),
        ("cp80", "nylon", "vibes"), ("vibes", "clean", "strings"))),
}

_COLOR_WORDS = {
    "funk": r"snoop(?: dogg)?|funk rap",
    "cinematic": r"eminem|cinematic rap|orchestral rap",
    "bass_first": r"lil['’]? wayne|bass[ -]first rap",
    "conversational": r"lil['’]? dicky|conversational rap|deadpan rap",
    "crossover": r"cardiff (?:brothers|bros)|hook[ -]led rap|crossover rap",
    "anthem": r"post(?:y| malone)|guitar[ -]trap|pop[ -]trap|melodic guitar trap|anthem(?:ic)? trap",
}
_COLOR = re.compile(r"\b(?:" + "|".join(
    f"(?P<{name}>{words})" for name, words in _COLOR_WORDS.items()) + r")\b", re.I)
_REFERENCE = (r"(?:drake|travis scott|joyn?er(?: lucas)?|g[- ]?eazy|j\.? ?cole|"
              + "|".join(_COLOR_WORDS.values()) + r")\b")
_DECLINED = re.compile(
    r"\b(?:no|not|without|avoid|skip|except|instead of|rather than|anything but|nothing like|don['’]t)"
    r"\s+(?:(?:like|use|want)\s+)?(?:(?:an?|any|the)\s+)?" + _REFERENCE +
    r"(?:\s*(?:,|and|or|/|&)\s*" + _REFERENCE + r")*", re.I)


def reference_text(text):
    """A declined comparison should not choose a direction or a band."""
    return _DECLINED.sub(" ", text or "")


def color_hint(text):
    match = _COLOR.search(text)
    return match.lastgroup if match else None


def color_flow(rap):
    flows = COLORS[rap["color"]].flows
    return random.Random(rap["seed"] ^ 0x6A17).choice((*flows, flows[0]))


def steady_groove(text):
    """A negated transition is a request to keep the pocket through the bridge."""
    from . import beat_switch
    return bool(re.search(
        r"\b(?:no|without|skip|avoid|don't|do not) (?:a |any |the )?(?:beat[ -])?"
        r"(?:switch(?:es|ing)?|double[ -]time|tempo changes?)\b", beat_switch.form_text(text), re.I))


def select(idea, seed):
    from . import backbeat, hi_hats
    text = reference_text(backbeat.style_text(hi_hats.style_text(idea))).lower()
    steady = steady_groove(text)
    for key, d in DIRECTIONS.items():
        if d.name.lower() in text and not (key == "switch" and steady):
            return key
    if not steady and re.search(r"\bbeat-switch\b", text):
        return "switch"
    rng = random.Random(seed ^ 0x793C)
    rnb = re.search(r"\b(?:r&b|rnb|r and b|slow jam|neo[ -]soul|rhythm and blues)\b", text)
    if rnb and re.search(r"\b(?:late[ -]night|dark|moody|nocturnal|after[ -]hours|intimate)\b", text):
        return "night"
    if re.search(r"\bdrake\b", text):
        if "travis scott" in text:
            if "switch" in text and not steady:
                return "switch"
            if rnb:
                return "night"
            # "Or" allows two different starting points. Pick once for the
            # session; all three auditions share that tempo and direction.
            if (re.search(r"\b(?:drake\s+or\s+travis scott|travis scott\s+or\s+drake)\b", text)
                    and not re.search(r"\b(?:psychedelic|hazy|trippy|hard trap)\b", text)):
                return rng.choice(("night", "haze"))
            return "haze"
        if re.search("dancehall|island|tropical|passionfruit|one dance", text):
            return "coast"
        return "night"
    if re.search(r"\btravis scott\b", text):
        from . import sub_bass
        if rnb and not re.search(r"\b(?:trap|psychedelic|hazy|trippy)\b", text):
            return "night"
        return "switch" if not steady and re.search(r"\b(?:switch|hard)\b", sub_bass.style_text(text)) else "haze"
    if re.search(r"\bjoyner(?: lucas)?\b", text):
        if re.search("fast|aggressive|hard|double time", text):
            return "pressure"
        return "story" if re.search("story|emotional|piano", text) else rng.choice(("story","pressure"))
    return None


def arrange_band(profile, roles, pinned, rng, idea, acoustic, *, hybrid=False):
    """Explicit words, reference kits and pinned instruments have priority."""
    d = DIRECTIONS[profile]
    if not re.search(r"\b(?:808s?|bass)\b", idea, re.I):
        bass = "bass" if acoustic and d.bass == "808" else d.bass
        pinned.setdefault("bass", "synth:808" if bass == "808" else "live:" + bass)
    from .session import ROLE
    if profile == "switch" and hybrid and not acoustic and not roles:
        groups = (("synth:prism", "live:strings", "live:glass"),
                  ("synth:silk", "synth:tapekeys", "live:cello"),
                  ("live:grand", "synth:drift", "live:cello"),
                  ("live:pizz", "synth:tapekeys", "live:clean"),
                  ("live:dantranh", "live:stage73", "live:flute"),
                  ("live:vibes", "live:strings", "live:harp"),
                  ("synth:prism", "synth:velvet", "live:cello"),
                  ("live:felt", "synth:halo", "live:glass"),
                  ("synth:alloy", "live:strings", "synth:vapor"),
                  ("synth:vapor", "synth:tapekeys", "live:glass"))
        for part, sid in zip(("melody", "chords", "counter"), rng.choice(groups)):
            if sid not in pinned.values():
                pinned.setdefault(part, sid)
    if profile in ("night", "haze") and not roles:
        # A percussive lead leaves room for a slower instrument. A ringing
        # guitar gets a shorter reply, especially at slow R&B tempos.
        groups = (("stage73", "clean", "strings"), ("jazzgtr", "stage73", "grand"),
                  ("clean", "fmkeys", "vibes"), ("grand", "strings", "harp"),
                  ("vibes", "nylon", "stage73"), ("harp", "stage73", "clean")) if profile == "night" else (
                  ("glass", "strings", "harp"), ("dantranh", "cello", "vibes"),
                  ("harp", "organ", "clean"), ("flute", "nylon", "glass"),
                  ("clean", "strings", "pizz"), ("vibes", "fmkeys", "flute"))
        if hybrid and not acoustic:
            groups += ((("synth:tapekeys", "nylon", "strings"), ("clean", "synth:drift", "vibes"),
                        ("jazzgtr", "stage73", "synth:silk"),
                        ("felt", "synth:halo", "clean"), ("clean", "felt", "synth:velvet"),
                        ("jazzgtr", "felt", "synth:vapor"), ("nylon", "stage73", "synth:alloy"))
                       if profile == "night" else
                       (("synth:prism", "strings", "cello"), ("harp", "synth:drift", "clean"),
                        ("synth:silk", "stage73", "harp"),
                        ("felt", "synth:halo", "glass"), ("synth:prism", "synth:velvet", "cello"),
                        ("synth:alloy", "synth:drift", "flute"), ("synth:vapor", "nylon", "synth:alloy"),
                        ("synth:vapor", "synth:halo", "cello")))
        for part, role in zip(("melody", "chords", "counter"), rng.choice(groups)):
            sid = role if ":" in role else "live:" + role
            if sid not in pinned.values():
                pinned.setdefault(part, sid)
    additions = {"night":("fmkeys stage73", "fmkeys organ stage73", "clarinet glass"),
                 "story":("solo fmkeys", "cello organ", "clarinet solo"),
                 "haze":("dantranh fmkeys steelgtr", "cello organ stage73", "glass ocarina"),
                 "switch":("dantranh clavi", "cello organ", "glass solo"),
                 "coast":("clavi dantranh", "fmkeys", "ocarina"),
                 "pressure":("clavi", "cello", "solo clarinet")}[profile]
    used = {ROLE.get(role, role) for role in roles}
    used.update(sound[5:] for sound in pinned.values() if sound and sound.startswith("live:"))
    for i,(part,pool) in enumerate(zip(("melody","chords","counter"),(d.leads,d.harmony,d.answers))):
        if i < len(roles) or part in pinned:
            continue
        choices = [v for v in pool.split()+additions[i].split() if v not in used]
        name = rng.choice(choices or pool.split())
        used.add(name)
        pinned[part] = "live:" + name


def shape_hook(notes, profile, bars):
    """Give contrasting rhythms to the lead while keeping its written chord targets."""
    if not profile:
        return notes
    out = []
    for b in range(bars):
        group = [n for n in notes if int(n[0]//16)==b]
        if profile in ("night","haze","story"):
            group = [n for i,n in enumerate(group) if not (
                (b%2 and i>0 and n[0]%16 >= 9) or (0<i<len(group)-1 and i%2 and b%2==0))]
        for i, (s, length, key, v) in enumerate(group):
            last = i == len(group)-1
            space = (group[i+1][0] if not last else 16*(b+1)) - s
            if profile in ("night", "haze", "story"):
                # Leave the end of each answer open for the voice or a delay throw.
                length = min(space-.09, 6.5 if not last else 5.1, max(3.,space*.84))
                if profile=="haze":
                    length = min(space-.09,7.5)
                if profile in ("night","story") and key>=72:
                    key -= 12
                v -= 5
            elif profile in ("switch", "pressure"):
                if b%2 and i > 1 and not last:
                    continue
                length *= .68 if not last else 1.
                v += 4 if i==0 else -4
                if profile=="switch" and key>=71:
                    key -= 12
                if profile=="pressure" and b%2==1 and i==0:
                    length = min(space-.08,4.8)
            elif profile=="coast":
                length = min(length, 2.4 if i==0 else 1.45)
                v += 6 if round(s)%4 else -4
            out.append((s, round(max(.1,length),4),key,max(1,min(127,v))))
    return out


def treatment(style, direction, seed):
    """Make the sound and phrasing decisions once, independent of render order."""
    route = direction or {"rnb":"night", "afro":"coast", "melodic_trap":"haze",
                          "pluggnb":"haze", "trap":"trap", "drill":"pressure",
                          "detroit":"pressure", "boombap":"story"}.get(style)
    if not route:
        return None
    rng = random.Random(seed ^ 0xB012)
    return dict(version=1, route=route, tone=rng.randrange(4), seed=seed,
                air=round(rng.uniform(.78,1.17),3), enabled=True)


def vamp(prog, route, seed):
    """Let one bass center carry a phrase before the harmony moves."""
    if len(prog)<3 or route not in ("switch","pressure","haze","night"):
        return prog
    rng = random.Random(seed ^ 0x370B)
    if rng.random() > (.74 if route in ("switch","pressure") else .46):
        return prog
    a = prog[0]
    other = list(dict.fromkeys(x for x in prog[1:] if x!=a))
    if not other:
        return prog
    b = rng.choice(other)
    return rng.choice(([a,a,b,b],[a,a,a,b],[a,b,a,b],[a,a,b,prog[-1]]))


def focus_hook(notes, chords, bars, treatment):
    """Reuse the singer's opening rhythm. Let the endings tell the bars apart."""
    from .phrases import nearest
    route, tone = treatment["route"], treatment["tone"]
    groups = [[(t%16,d,k,v) for t,d,k,v in notes if int(t//16)==i] for i in range(bars)]
    if not groups[0]:
        return notes
    # Preserve the particular take's timing. A leap on a new chord is optional,
    # not a requirement to move the whole riff up or down.
    result = []
    for i,group in enumerate(groups):
        if not group:
            continue
        pcs = {m%12 for t,d,m,v in chords if int(t//16)==i}
        if not pcs:
            result.extend((i*16+t,d,k,v) for t,d,k,v in group)
            continue
        recall = i>0 and (i%2==0 or (i%4==1 and tone%2==0))
        line = groups[0] if recall else group
        cap = 4 if route=="coast" else 3
        if route in ("night","story","haze"):
            cap = 2 if tone!=2 else 3
        if i%2 and route!="coast":
            cap = min(cap,1 if tone==1 or i%4==3 else 2)
        line = line[:cap]
        for j,(s,d,key,vel) in enumerate(line):
            if s>=13 and i%2:
                continue
            if key>76 or route in ("night","story","haze") and key>=72:
                key -= 12
            if key<55:
                key += 12
            if recall and j==0:
                key = result[0][2]
            if recall or j==0 or round(s)%4==0:
                key = nearest(key,pcs,50,80)
            if j and result and abs(key-result[-1][2])>=9:
                key += -12 if key>result[-1][2] else 12
            gap = (line[j+1][0] if j+1<len(line) else 16)-s
            if gap<.13:
                continue
            if route in ("haze","night","story"):
                d = min(8.5,max(d,.8*gap))
            elif route in ("switch","pressure","trap") and j==0:
                d = max(d, min(4.6,.75*gap))
            result.append((i*16+s,round(min(d,gap-.07),4),key,vel))
    return result or notes


def structure(plan, intro, a, b, hook, chorus, bridge, lift, outro):
    """Longer vocal passages, a halftime switch or a percussion-led breakdown."""
    name = plan.get("direction")
    band = {"bass", "drums", "chords"}
    later = (plan.get("design") or {}).get("form") in ("refrain","turn","answer")
    if name == "story":
        opening = [hook] if plan["design"].get("opening_hook") else []
        return [intro, *opening, ("Verse",16,.70,band), *([lift] if later else []), hook,
                ("Verse",16,.79,band | {"melody_soft"}), bridge, chorus, outro]
    if name == "pressure":
        body = [a,lift,hook,b,bridge,chorus] if later else [hook,a,lift,chorus,b,chorus]
        return [("Intro",2,.45,{"chords"}), *body, outro]
    if name == "switch":
        return [intro, *([a,hook] if later else [hook,a]), ("Bridge",4,.44,{"chords","counter"}),
                ("Verse",16,.81,band | {"melody_soft"}), chorus, lift, chorus, outro]
    if name == "haze":
        return [intro, *([hook,a,chorus] if later else [a,hook]), b, bridge, chorus,
                ("Outro",8,.47,{"chords","counter","melody","bass"})]
    if name == "coast":
        return [intro, *([a,hook] if later else [hook,a]), ("Bridge",4,.59,{"drums","chords","counter"}), b, chorus, outro]
    if name == "night":
        return [intro, *([hook,a,lift,chorus] if later else [a,lift,hook]), b,
                ("Bridge",4,.45,{"chords","counter"}), chorus, outro]
