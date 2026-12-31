"""Emotional direction for a new song and reversible phrasing for an existing take."""
from __future__ import annotations

from dataclasses import dataclass
import random
import re

from . import drums, theory


@dataclass(frozen=True)
class Color:
    name: str
    mood: str
    pace: float             # pull an automatic tempo towards the edge of its genre range
    register: int           # center of the lead in MIDI notes
    contour: tuple          # beginning, peak and answer, measured in semitones
    gate: float             # fraction of the written length; never cover the next player
    touch: int              # difference in MIDI velocity for a foreground note
    arc: str


COLORS = {
    "plain": Color("As written", "", 0, 68, (0, 0, 0), 1., 0, "steady"),
    "heartbreak": Color("Heartbreak", "sad", -.36, 64, (3, 1, -4), .99, -10, "fade"),
    "longing": Color("Longing", "emotional", -.20, 67, (-3, 5, -1), .98, -5, "build"),
    "nostalgia": Color("Nostalgia", "emotional", -.18, 66, (1, 4, -2), .89, -6, "fade"),
    "tender": Color("Tenderness", "romantic", -.32, 65, (-1, 2, 0), 1., -9, "steady"),
    "tension": Color("Tension", "dark", .06, 70, (0, -2, 4), .68, 1, "release"),
    "defiant": Color("Defiance", "aggressive", .28, 66, (-3, -2, 4), .62, 9, "build"),
    "hope": Color("Hope", "happy", .12, 71, (-3, 2, 5), .93, 3, "build"),
    "joy": Color("Joy", "happy", .34, 73, (0, 5, 2), .74, 6, "steady"),
}
EMOTIONS = {key: color.name for key, color in COLORS.items()}
ARCS = {"steady": "Stay close", "build": "Build to the last hook", "fade": "Gradually pull back",
        "release": "Tension → release", "recover": "Hurt → hope", "rise": "Quiet → defiant"}

_WORDS = (
    ("heartbreak", r"heart[ -]?(?:break|broken)|breakup|grief|grieving|loss|sad(?:ness)?|devastated|sorrow(?:ful)?"),
    ("longing", r"longing|yearning|missing (?:you|her|him|them)|lonel(?:y|iness)|melanchol(?:y|ic)|emotional"),
    ("nostalgia", r"nostalgi[ac]|bittersweet|reminisc(?:e|ing)|memories|wistful|homesick"),
    ("tender", r"tender(?:ness)?|affection(?:ate)?|gentle|romantic|love song"),
    ("tension", r"tense|tension|anxi(?:ety|ous)|uneasy|unease|suspense(?:ful)?|unsettling|dread"),
    ("defiant", r"defian(?:t|ce)|determined|anger|angry|furious|fearless|revenge|resilien(?:ce|t)"),
    ("hope", r"hope(?:ful)?|optimis(?:m|tic)|triumph(?:ant)?|redemption|uplifting|healing"),
    ("joy", r"joy(?:ful|ous)?|euphori[ac]|elat(?:ed|ion)|celebrat(?:e|ion)|carefree|feel[ -]good"),
)
_ARCS = (
    ("recover", r"(?:hurt|sad(?:ness)?|pain|dark(?:ness)?|heartbreak|grief|loss|sorrow|lonely|broken|melanchol\w*)"
                r".{0,65}?(?:hope(?:ful)?|joy|light|healing|uplifting|triumph\w*|redemption)"),
    ("rise", r"(?:quiet|soft|fragile|vulnerable|gentle|tender).{0,55}?(?:defian\w+|angry|powerful|fearless|strong)"),
    ("release", r"tension (?:and |then |to )?release|build (?:up )?and release|relief at the end"),
    ("fade", r"(?:fall|falls|fading|fade) away|pull(?:s|ing)? back at the end|(?:quiet|fragile|soft) ending"),
    ("build", r"slow build|build(?:s|ing)? (?:up |to |toward(?:s)? )?(?:the |a )?(?:big|last|final|strong)"
              r"|big finish|crescendo|(?:grows?|gets?) (?:bigger|stronger)"),
    ("steady", r"(?:steady|flat|no) (?:emotional )?arc|same intensity"),
)


def request(text, emotion=None, arc=None):
    """The two controls override their respective words independently."""
    text = (text or "").lower().replace("→", " to ")
    if arc in (None, "", "auto"):
        arc = next((k for k, pat in _ARCS if re.search(rf"\b(?:{pat})\b", text)), None)
    if emotion in (None, "", "auto"):
        emotion = next((k for k, pat in _WORDS if re.search(rf"\b(?:{pat})\b", text)), None)
        if arc == "recover" and emotion in (None, "hope", "joy"):
            emotion = "heartbreak"
        if arc == "rise" and emotion in (None, "defiant"):
            emotion = "tender"
        if arc == "release" and not emotion:
            emotion = "tension"
        emotion = emotion or "plain"
    if emotion not in COLORS or arc is not None and arc not in ARCS:
        raise ValueError("Choose a listed emotion and song arc.")
    arc = arc or COLORS[emotion].arc
    if emotion != "plain" or arc != "steady":
        return dict(version=1, emotion=emotion, arc=arc)


def available(plan):
    return bool(plan.get("writing") == 1 and (plan.get("design") or {}).get("version") == 2
                and plan.get("rhythm") and plan.get("density") != "original"
                and not (plan.get("sketch") or plan.get("reference") or plan.get("instrument_clip"))
                and plan.get("sounds", {}).get("drums") != "kit:ref")


def settings(plan):
    cfg = (plan.get("design") or {}).get("expression") or {}
    if (isinstance(cfg, dict) and cfg.get("version") == 1 and cfg.get("emotion") in COLORS
            and cfg.get("arc") in ARCS and available(plan)):
        return cfg["emotion"], cfg["arc"]
    return "plain", "steady"


def change(plan, *, emotion=None, arc=None):
    """Keep the original players and harmonic chart when auditioning an interpretation."""
    if not available(plan):
        raise ValueError("Choose a generated beat with studio balance.")
    current, path = settings(plan)
    cfg = request("", current if emotion is None else emotion, path if arc is None else arc)
    design = dict(plan["design"])
    if cfg:
        design["expression"] = cfg
    else:
        design.pop("expression", None)
    return dict(plan, design=design)


def tempo(bpm, lo, hi, cfg):
    if not cfg:
        return bpm
    bias = COLORS[cfg["emotion"]].pace
    return round(bpm + abs(bias)*((lo if bias < 0 else hi)-bpm))


def band(style, cfg, seed, acoustic):
    """Choose a lead and accompaniment as a pair before filling empty seats."""
    if not cfg or cfg["emotion"] == "plain":
        return {}
    key = cfg["emotion"]
    if style == "country":
        # Leave the guitar, upright and band-specific picking patterns to Country.
        lead = {"heartbreak": ("solo", "harmonica", "felt"), "longing": ("clean", "solo", "harmonica"),
                "tender": ("nylon", "felt", "stickgtr"), "nostalgia": ("harmonica", "twang", "stickgtr"),
                "defiant": ("twang", "banjo", "clean"), "tension": ("solo", "banjo", "twang"),
                "hope": ("clean", "twang", "solo"), "joy": ("banjo", "stickgtr", "twang")}[key]
        return {"melody": "live:"+random.Random(seed ^ 0xE413).choice(lead)}
    if style not in ("trap", "melodic_trap", "rnb", "boombap", "westcoast", "lofi", "drill", "pluggnb"):
        return {}
    pairs = {
        "heartbreak": ("felt cello", "nylon piano", "clean felt", "synth:vapor felt"),
        "longing": ("clean stage73", "flute strings", "felt nylon", "synth:silk synth:tapekeys"),
        "nostalgia": ("vibes fmkeys", "jazzgtr piano", "harmonica grand", "synth:tapekeys clean"),
        "tender": ("jazzgtr stage73", "harp felt", "nylon fmkeys", "clean synth:halo"),
        "tension": ("pizz cello", "glass strings", "dantranh piano", "synth:alloy synth:drift"),
        "defiant": ("grand pizz", "pizz grand", "clavi strings", "synth:prism synth:velvet"),
        "hope": ("stage73 clean", "harp grand", "flute fmkeys", "synth:vapor synth:tapekeys"),
        "joy": ("clavi stage73", "pizz clean", "vibes piano", "synth:prism synth:halo"),
    }[key]
    pair = random.Random(seed ^ 0xE413).choice(pairs[:-1] if acoustic else pairs)
    return {part: name if ":" in name else "live:"+name
            for part, name in zip(("melody", "chords"), pair.split())}


def harmony_cost(degrees, scale, cfg):
    """Favor an audible minor/major third and a bass motion that suits the brief."""
    if not cfg:
        return 0.
    color = cfg["emotion"]
    bright = color in ("hope", "tender", "joy")
    slow = color in ("tension", "defiant", "tender")
    movement = 0
    thirds = 0
    for i, degree in enumerate(degrees):
        major = theory.degree_pitch(0, scale, degree+2) - theory.degree_pitch(0, scale, degree) == 4
        wanted = bright or cfg["arc"] == "recover" and i >= 4
        thirds += (major != wanted) * (1.4 if i in (0, 6) else .6)
        movement += int(i > 0 and degree != degrees[i-1])
    return thirds + .7*abs(movement-round(len(degrees)*(.36 if slow else .7)))


def _direction(bar, emotion, arc):
    """Local section data only: the Auto Producer prefix must match the full song."""
    position = (bar.i+.5)/bar.size
    loop = bar.role.startswith("Loop")
    if loop:
        phase = position if bar.role == "Loop" else .5*position+.5*(bar.role == "Loop B")
    elif bar.role == "Intro":
        phase = .1*position
    elif bar.role == "Outro":
        phase = 1.
    elif bar.final_hook:
        phase = .88+.12*position
    elif bar.role == "Bridge":
        phase = .68+.19*position
    elif bar.role == "Pre-Hook":
        phase = (.27 if not bar.visit else .62)+.18*position
    else:
        phase = min(.84, (.32 if bar.role == "Hook" else .11) + .26*bar.visit + .16*position)
    level = 0.
    if arc == "build":
        level = -10+19*phase
    elif arc == "fade":
        level = 5-17*phase
    elif arc in ("recover", "rise"):
        level = -7+15*phase
        if phase >= .82:
            emotion = "hope" if arc == "recover" else "defiant"
        elif phase > .47:
            emotion = "longing" if arc == "recover" else "tension"
    elif arc == "release":
        gathering = bar.role in ("Bridge", "Pre-Hook") or loop and phase < .72
        landed = bar.role in ("Hook", "Outro") or loop and phase >= .72
        if gathering:
            emotion, level = "tension", 8*position
        elif landed:
            emotion, level = ("hope" if bar.final_hook else "tender"), 4-7*position
    if bar.role == "Outro":
        level -= 8*position
    return COLORS[emotion], level


def shape(plan, score, chart):
    """Shape generated phrases before the other players answer and harmonize them."""
    from . import registers, songcraft
    emotion, arc = settings(plan)
    if (emotion == "plain" and arc == "steady" or not score["melody"]
            or {"melody", "chords", "counter"}.intersection(plan.get("edited_parts", ()))
            or plan.get("vocal_hook") or plan.get("fixed_harmony") or not songcraft.active(plan)
            or plan["sounds"]["melody"] in ("live:banjo", "live:pedalsteel", "live:cello")):
        # Retain the composed intervals over a fixed chart, without a
        # responding accompaniment, or for a register-specific phrase.
        # The performance pass still interprets the dynamics and gates.
        return
    low, high = registers.lead_bounds(plan["sounds"]["melody"])
    notes = score["melody"]
    solos = set(getattr(notes, "solos", ()))
    for j, (t, d, m, v) in enumerate(notes):
        i = int(t//16)
        bar, chord, _ = chart[i]
        if (i in solos or not chord or m % 12 not in chord or d < 1.25
                or plan.get("direction") == "switch" and bar.i < 2
                or bar.role not in ("Hook", "Loop", "Loop A", "Loop B")):
            continue
        # The first two bars are the singer's landmark. Quote the opening
        # color even when the last chorus is about to change direction.
        color, _ = _direction(bar, emotion, arc)
        if bar.role == "Hook" and bar.i < 2 and not bar.last:
            color = COLORS["tender" if arc == "release" else emotion]
        if color is COLORS["plain"]:
            continue
        part = 2 if bar.i % 2 else 1 if t % 16 >= 5 else 0
        aim = color.register+color.contour[part]
        prior = notes[j-1] if j and notes[j-1][0] >= (i-bar.i)*16 else None
        following = notes[j+1] if j+1 < len(notes) and notes[j+1][0] < (i-bar.i+bar.size)*16 else None
        options = [n for n in range(max(low, 55, m-10), min(high, 81, m+10)+1) if n % 12 in chord]
        if not options:
            continue
        def cost(n):
            value = .36*abs(n-m) + abs(n-aim)
            if prior:
                leap = abs(n-prior[2])
                value += 3.2*max(0, leap-6) + 3.1*(not leap and m != prior[2])
                if not leap and j >= 2 and n == notes[j-2][2] and n != m:
                    value += 8
            if following and following[0]-t-d < 2.5:
                value += 2.8*max(0, abs(n-following[2])-7)
            return value
        notes[j] = (t, d, min(options, key=cost), v)


def perform(plan, score, chart, *, before_edits=False):
    """Phrase actual written strokes. Preserve rests, pitches, slides and lyric handoffs."""
    emotion, arc = settings(plan)
    if emotion == "plain" and arc == "steady" or not chart:
        return
    states = [_direction(bar, emotion, arc) for bar, _, _ in chart]
    edits = set(plan.get("edited_parts", ()))
    rhythm = plan.get("rhythm") or {}
    hook_edits = None if before_edits else rhythm.get("hook_edits")
    if hook_edits and rhythm.get("hook_touch") == 1:
        edits.add("drums")  # already performed before the sequencer overrides
        # A kick adjustment does not take ownership of the bass dynamics.
        hook_edits = None
    if hook_edits and (plan.get("design") or {}).get("studio_pocket") != 1:
        edits.update(("drums", "bass"))
    for part in ("chords", "melody", "counter", "drums", "bass"):
        if part in edits or part not in score:
            continue
        notes = score[part]
        singer = part == "counter" and bool(plan.get("vocal_hook"))
        for j, note in enumerate(notes):
            t = note[0]
            i = int(t//16)
            if part == "drums":
                i = min(len(chart)-1, drums._slot(t, note[1])[0])
            color, level = states[i]
            bar = chart[i][0]
            if hook_edits and bar.role == "Hook" and part in ("bass", "drums"):
                # A manually written row owns its velocities. Other rows,
                # bars and verses keep their original performance.
                row = hook_edits[bar.i % len(hook_edits)]
                if ("kick" if part == "bass" else note[1]) in row:
                    continue
            # A two-bar swell and release, with a lift at the end of a build.
            beat = (t-i*16)/16
            phrasing = 4*beat if not bar.i % 2 else 3-9*beat
            if bar.next_hook and bar.last:
                phrasing = 8*beat-2
            difference = color.touch+level
            if part == "drums":
                _, voice, velocity = note
                weight = .32 if voice in ("kick", "clap", "snare", "rim") else .70
                notes[j] = (t, voice, min(127, max(1, velocity+round(weight*(difference+phrasing)))))
                continue
            _, d, m, velocity, *tail = note
            weight = .35 if part == "bass" else .7 if part == "chords" else 1.
            touch = difference + phrasing
            if part == "chords":
                # Bring out the high voice as hope returns, or soften it
                # and lean into the middle of the piano in a close verse.
                touch += max(-6, min(6, (m-60)*(color.register-68)*.14))
            elif part == "melody":
                touch += 3 if abs(t-4*round(t/4)) < .08 else -2
            if part != "bass" and not singer and d > 1.15:
                # Leave a sung syllable and a quick pick intact. Accented
                # arrivals have more weight than the approach that led in.
                gate = color.gate
                if part == "chords":
                    gate = 1.-(1.-gate)*.77
                elif bar.i % 2 and t % 16 >= 4:
                    gate = .6*gate+.4
                d = min(d, max(1.15, round(d*gate, 5)))
            notes[j] = (t, d, m, min(127, max(1, velocity+round(weight*touch))), *tail)
