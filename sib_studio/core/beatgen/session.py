"""Local multisamples, recorded drum kits and instrument choices for Beat Maker."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from io import BytesIO
import json
import re
from pathlib import Path
from zipfile import ZipFile, BadZipFile

import numpy as np
from scipy import signal
import soundfile as sf

from . import kit_attack, prompt, recorded_tone, studio_players, synth_palette

BANK = Path(__file__).resolve().parents[2] / "data" / "session-v1.zip"
PLAYERS = BANK.with_name("session-players.zip")
KIT_BANK = BANK.with_name("studio-kits.zip")
ROOM_BANK = BANK.with_name("room-kits.zip")
BOW_BANK = BANK.with_name("country-bows.zip")
STRING_BANK = BANK.with_name("country-strings.zip")
UPRIGHT_BANK = BANK.with_name("country-upright.zip")

# Display name, GM program for MIDI export, release in seconds, synth fallback.
INSTRUMENTS = {
    "grand": ("Studio grand", 0, .47, "piano"),
    "piano": ("Knight upright piano", 0, .36, "piano"),
    "guitar": ("Acoustic archtop", 25, .22, "nylon"),
    "clean": ("Clean electric guitar", 27, .16, "nylon"),
    "bridgegtr": ("Bridge electric guitar", 27, .20, "nylon"),
    "vibes": ("Soft vibraphone", 11, .49, "bell"),
    "harp": ("Concert harp", 46, .39, "pluck"),
    "marimba": ("Wood marimba", 12, .19, "pluck"),
    "balafon": ("Soft mallet balafon", 13, .21, "pluck"),
    "kalimba": ("Tanzanian kalimba", 108, .27, "pluck"),
    "pizz": ("Pizzicato strings", 45, .18, "pluck"),
    "trumpet": ("Muted trumpet", 59, .095, "lead"),
    "fmkeys": ("TX81Z FM piano", 5, .42, "epiano"),
    "clavi": ("TX81Z Clavisynth · clavinet style", 7, .15, "epiano"),
    "organ": ("Renaissance organ", 19, .27, "pad"),
    "dantranh": ("Đàn tranh", 107, .34, "pluck"),
    "glass": ("Singing glasses", 92, .46, "bell"),
    "ocarina": ("Ocarina", 79, .095, "whine"),
    "solo": ("Solo violin", 40, .19, "pad"),
    "cello": ("Bowed cellos", 42, .24, "pad"),
    "clarinet": ("Clarinet", 71, .10, "whine"),
    "harmonica": ("Hohner harmonica", 22, .10, "whine"),
    "stickgtr": ("Fingerpicked strumstick", 25, .28, "pluck"),
    "nylon": ("Nylon acoustic guitar", 24, .34, "pluck"),
    "jazzgtr": ("Electric archtop", 26, .22, "epiano"),
    "brass": ("Open trumpet", 56, .12, "whine"),
    "horn": ("French horn", 60, .20, "pad"),
    "strings": ("Violin section", 48, .26, "pad"),
    "sax": ("Tenor sax", 66, .085, "lead"),
    "flute": ("Concert flute", 73, .11, "whine"),
    "banjo": ("Six-string banjo", 105, .25, "pluck"),
    "steelgtr": ("Steel-string acoustic", 25, .33, "nylon"),
    "stage73": ("Stage 73 electric piano", 4, .36, "epiano"),
    "twang": ("Hollowbody twang", 27, .24, "nylon"),
    "voxair": ("Airy female vocal", 53, .18, "choir"),
    "bass": ("Fingered electric bass", 33, .089, "round"),
    "softbass": ("Soft double bass", 32, .10, "round"),
    "upright": ("Plucked double bass", 32, .14, "finger"),
    **studio_players.INSTRUMENTS,
}
BASSES = ("bass", "upright", "softbass", "pickbass")
# These are playable presets. INSTRUMENTS is the list of actual sample
# groups in the bank. The steel sound is performed on the electric takes.
PATCHES = {**INSTRUMENTS,
           "pedalsteel": ("Pedal steel style · electric guitar", 27, .25, "nylon"),
           "felt": ("Felt piano · muted grand", 0, .36, "piano")}


@dataclass(frozen=True)
class Kit:
    name: str
    kick: str
    snare: str
    hat: str
    openhat: str
    clap: str
    rim: str
    perc: str
    tuning: tuple[float, float, float]  # kick, snare, cymbals in semitones
    decay: float                       # time to drop ~9 dB after the initial hit
    layers: tuple[int, int, int, int] = (111, 87, 79, 84)  # kick, snare, closed and open hat


# These are production kits assembled from four drum sets and additional hand percussion.
# Keep IDs stable. Saved plans store instrument IDs, never paths into the user's filesystem.
KITS = {
    "trap": Kit("Trap · Knock", "cleanKick", "brightSnare", "tightHat", "rustOpen", "clap", "stick", "clave", (-3, 3, 2), .096),
    "melodic_trap": Kit("Piano trap · Velvet", "deepKick", "shortSnare", "tipHat", "clubOpen", "slap", "rim", "tamb", (-1, 1, 1), .14),
    "rage": Kit("Rage · Drive", "dustKick", "crack", "shankHat", "tipOpen", "clap", "stick", "cowbell", (-4, 2, 3), .085),
    "drill": Kit("Drill · Cut", "cleanKick", "crack", "tipHat", "tipOpen", "slap", "stick", "darbuka", (-5, 4, 4), .073),
    "detroit": Kit("Detroit · Skates", "clubKick", "brightSnare", "shankHat", "rustOpen", "clap", "stick", "clave", (1, 4, 2), .075),
    "pluggnb": Kit("Pluggnb · Silk", "feltKick", "edge", "tightHat", "clubOpen", "slap", "rim", "tamb", (-3, 1, 3), .118),
    "boombap": Kit("Boom bap · Dust", "deepKick", "deepSnare", "looseHat", "rustOpen", "clap", "stick", "tamb", (-2, -2, -2), .165),
    "lofi": Kit("Lo-fi · Brushes", "brushKick", "brushSnare", "brushHat", "brushOpen", "slap", "rim", "bongo", (-2, -3, -2), .21),
    "rnb": Kit("R&B · After hours", "clubKick", "shortSnare", "clubHat", "clubOpen", "stick", "rim", "tamb", (-4, -1, 0), .156),
    "westcoast": Kit("West Coast · Cruise", "cleanKick", "clubSnare", "looseHat", "tipOpen", "clap", "rim", "cowbell", (-2, 0, 1), .135),
    "phonk": Kit("Phonk · Rust", "dustKick", "edge", "shankHat", "rustOpen", "clap", "stick", "cowbell", (-5, -3, -3), .10),
    "afro": Kit("Afrobeats · Highlife", "marchKick", "clubSnare", "brushHat", "clubOpen", "slap", "clave", "conga", (-1, 2, 0), .146),
    "latin_trap": Kit("Latin · Dembow", "deepKick", "brightSnare", "clubHat", "tipOpen", "slap", "stick", "bongo", (-3, 2, 1), .105),
    "jersey": Kit("Jersey · Steps", "cleanKick", "shortSnare", "tightHat", "rustOpen", "clap", "rim", "darbuka", (-1, 3, 2), .067),
    "pop": Kit("Pop · Daylight", "clubKick", "clubSnare", "tipHat", "clubOpen", "clap", "stick", "tamb", (0, 0, 0), .225),
    "country": Kit("Country · Back porch", "feltKick", "clubSnare", "brushHat", "brushOpen", "stick", "rim", "tamb", (0, -1, 0), .195),
    # Additional sessions use different heads, cymbals and takes. The soft
    # player can reach a second snare layer even on a laid-back backbeat.
    "dryroom": Kit("Rap · Dry room", "cleanKick", "deepSnare", "tightHat", "tipOpen", "stick", "rim", "clave",
                   (-2, 0, 1), .082, (107, 80, 68, 72)),
    "wideclap": Kit("Trap · Wide clap", "dustKick", "crack", "shankHat", "rustOpen", "clap", "stick", "darbuka",
                    (-3, 2, 1), .116, (107, 88, 71, 72)),
    "softroom": Kit("R&B · Soft room", "dustKick", "edge", "brushHat", "brushOpen", "clap", "rim", "tamb",
                    (-2, -2, -1), .159, (110, 80, 68, 72)),
    "roadhouse": Kit("Country · Roadhouse", "feltKick", "edge", "tipHat", "tipOpen", "stick", "rim", "tamb",
                     (-3, 1, 0), .171, (91, 83, 60, 63)),
}
STUDIO_KIT_GROUPS = {}
for _id, _title, _decay, _thresholds in (
    ("flashpop", "Pop · Flash", .18, (106,86,69,74)),
    ("dustcut", "Rap · Dust cut", .118, (104,82,66,72)),
    ("nightwire", "Trap · Night wire", .09, (106,86,70,74)),
):
    _groups = tuple(_id+v for v in ("Kick","Snare","Hat","Openhat","Clap","Rim","Perc"))
    KITS[_id] = Kit(_title, *_groups, (0,0,0), _decay, _thresholds)
    STUDIO_KIT_GROUPS.update(dict.fromkeys(_groups, _id))

ROOM_KIT_GROUPS = {}
for _id, _title, _decay, _thresholds, _other in (
    ("brushroom", "Country · Brush room", .208, (90,75,59,65), ("stick","rim","tamb")),
    ("livesticks", "Country · Live sticks", .209, (89,84,58,68), ("stick","livesticksRim","tamb")),
    ("crossstick", "Rap · Cross stick", .112, (103,83,66,70), ("clap","rim","clave")),
):
    _groups = tuple(_id+v for v in ("Kick","Snare","Hat","Openhat"))
    _tuning = (.6, -2.35, -.4) if _id == "livesticks" else (0,0,0)
    KITS[_id] = Kit(_title, *_groups, *_other, _tuning, _decay, _thresholds)
    ROOM_KIT_GROUPS.update(dict.fromkeys(_groups, _id))
ROOM_KIT_GROUPS.update(brushroomEdge="brushroom", brushroomSweep="brushroom",
                       livesticksRim="livesticks")


_ALTERNATE_KIT = {"brushroom": "country", "crossstick": "boombap", "dustcut": "boombap",
                  "nightwire": "trap", "flashpop": "pop", "livesticks": "roadhouse"}


def kit_installed(key):
    kit = KITS.get(key)
    if not kit or not installed():
        return False
    zones = _zones()
    return all(group in zones for group in
               (kit.kick, kit.snare, kit.hat, kit.openhat, kit.clap, kit.rim, kit.perc))


def playback_kit(key):
    """Use one related recorded kit if a saved song needs an absent expansion."""
    if kit_installed(key):
        return key
    alternate = _ALTERNATE_KIT.get(key)
    return alternate if alternate and kit_installed(alternate) else "sib"


def kit_choices(style, feel, *, focused=False):
    # Keep the weighting of the remaining candidates. Never propose an
    # expansion solely because the core studio bank was installed.
    choices = _kit_choices(style, feel, focused=focused)
    return tuple(key for key in choices if key == style or kit_installed(key)) or (style,)


def _kit_choices(style, feel, *, focused=False):
    """Complement the requested pocket without changing the written pattern."""
    if style == "country":
        if feel == "trap":
            return ("melodic_trap", "dryroom", "wideclap")
        if focused and feel == "shuffle":
            return ("country", "livesticks", "livesticks")
        if focused and feel in ("radio", "highway"):
            return ("country", "roadhouse", "livesticks")
        if feel == "radio":
            return ("roadhouse", "country")
        # Train rolls need the matching velocity curve before the wire
        # mic can replace the original shell in automatic arrangements.
        if (feel == "brushes" or focused and feel == "train") and kit_installed("brushroom"):
            return ("brushroom", "brushroom", "country")
        if feel == "porch" and kit_installed("brushroom"):
            return ("country", "country", "brushroom")
        return ("country", "roadhouse") if feel == "highway" else (style,)
    stick = "crossstick" if kit_installed("crossstick") else style
    if style == "rnb":
        return ("rnb", "softroom", stick, "dryroom", "dustcut")
    if style in ("trap", "melodic_trap"):
        if feel in ("float", "swing"):
            return (style, "dryroom", stick if feel == "swing" else style, "softroom", "dustcut", "nightwire")
        return (style, "wideclap", style, "dryroom", "nightwire", stick if feel == "late" else "nightwire")
    if style in ("boombap", "westcoast"):
        return (style, "dustcut", stick, "dryroom")
    if style == "pop":
        return ("flashpop", "pop", "flashpop", "dryroom")
    if style == "drill":
        return ("drill", "nightwire", "drill", "dustcut", "wideclap")
    return (style,)

# Lead pool, harmony pool, response pool, bass. The sampled-only setting swaps
# the sub for a player while the default keeps gliding 808s in bass-heavy styles.
PALETTES = {
    "trap": ("grand harp vibes", "strings piano guitar", "flute harp guitar", "808"),
    "melodic_trap": ("grand guitar piano", "grand strings", "guitar vibes flute pizz", "808"),
    "rage": ("grand strings", "piano strings", "harp clean", "808"),
    "drill": ("piano grand strings pizz", "strings grand", "flute harp pizz", "808"),
    "detroit": ("grand piano", "clean grand", "sax vibes", "808"),
    "pluggnb": ("vibes guitar clean", "grand harp", "flute vibes", "808"),
    "boombap": ("piano sax vibes trumpet", "piano grand clean vibes guitar", "sax flute clean trumpet", "upright"),
    "lofi": ("vibes clean piano kalimba", "piano guitar clean vibes", "flute guitar vibes trumpet", "softbass"),
    "rnb": ("clean guitar grand", "grand piano clean guitar strings", "sax vibes flute trumpet", "bass"),
    "westcoast": ("clean grand sax", "piano clean", "sax vibes", "bass"),
    "phonk": ("piano marimba", "strings piano", "clean harp", "808"),
    "afro": ("balafon kalimba clean guitar", "clean guitar grand", "marimba flute balafon kalimba", "bass"),
    "latin_trap": ("guitar flute", "guitar grand", "flute marimba", "bass"),
    "jersey": ("grand clean", "piano strings", "harp vibes", "808"),
    "pop": ("grand guitar clean", "guitar grand clean strings", "strings vibes flute", "bass"),
    "country": ("solo harmonica stickgtr clean", "guitar guitar nylon", "piano solo harmonica stickgtr jazzgtr", "upright"),
}
EXTRA_PLAYERS = {
    "country": ("banjo", "steelgtr steelgtr", "banjo"),
    "trap": ("clavi dantranh nylon brass", "organ cello fmkeys horn", "glass solo brass"),
    "melodic_trap": ("fmkeys solo nylon", "organ cello horn", "glass clarinet"),
    "drill": ("solo dantranh", "cello organ", "glass"),
    "rnb": ("fmkeys jazzgtr nylon stage73", "fmkeys organ jazzgtr nylon stage73", "clarinet glass jazzgtr"),
    "boombap": ("fmkeys clarinet brass jazzgtr", "organ cello jazzgtr", "solo clarinet brass horn"),
    "lofi": ("clavi fmkeys", "fmkeys", "clarinet"),
    "afro": ("dantranh clavi", "fmkeys", "ocarina"),
    "westcoast": ("clavi", "fmkeys", "ocarina"),
    "pop": ("fmkeys", "fmkeys", "solo"),
    "jersey": ("clavi", "organ", "glass"),
    "pluggnb": ("fmkeys", "organ", "glass"),
    "detroit": ("clavi", "fmkeys", "clarinet"),
    "latin_trap": ("dantranh", "fmkeys", "ocarina"),
    "phonk": ("clavi", "cello", "glass"),
    "rage": ("clavi", "organ", "solo"),
}

ROLE = {
    **{key: key for key in studio_players.INSTRUMENTS if key not in BASSES},
    "bridgegtr": "bridgegtr",
    "pedalsteel": "pedalsteel",
    "felt": "felt",
    "voxair": "voxair",
    "banjo": "banjo", "steelgtr": "steelgtr", "stage73": "stage73", "twang": "twang",
    "harmonica": "harmonica", "stickgtr": "stickgtr", "jazzgtr": "jazzgtr",
    "nylon": "nylon", "horn": "horn", "openbrass": "brass",
    "piano": "grand", "upright_piano": "piano", "vibes": "vibes", "bells": "vibes",
    "sax": "sax", "harp": "harp", "guitar": "guitar", "electric": "clean",
    "pluck": "harp", "strings": "strings", "violin": "strings", "flute": "flute",
    "marimba": "marimba", "kalimba": "kalimba", "arp": "harp", "brass": "trumpet",
    "balafon": "balafon", "pizz": "pizz",
    "rhodes": "fmkeys", "fmkeys": "fmkeys", "clavi": "clavi", "organ": "organ",
    "dantranh": "dantranh", "glass": "glass", "ocarina": "ocarina", "solo": "solo",
    "cello": "cello", "clarinet": "clarinet",
}
SYNTH_ROLES = {**{name: name for name in synth_palette.PATCHES},
                "rhodes": "epiano", "rage": "rage", "organ": "epiano", "pad": "pad",
                "synth": "lead", "choir": "choir", "whine": "whine", "cowbell": "cowbell"}
SOLOISTS = frozenset(("sax", "flute", "trumpet", "clarinet", "ocarina", "solo", "harmonica", "brass",
                      "pedalsteel"))
KEYBOARDS = frozenset(("piano", "grand", "upright_piano", "rhodes", "stage73", "fmkeys", "tapekeys",
                       "felt", "organ", "pianet", "cp80", "wurli", "drawbar", "c5grand"))


def arrange_roles(roles, *, vocal=False, solo=False):
    """Give a named soloist a line it can play, leaving a free hand for harmony."""
    if len(roles) < 2 or ROLE.get(roles[1]) not in SOLOISTS:
        return roles
    # The first player takes the melody. Where a chord player is named
    # third, keep all three instruments and swap the latter two jobs.
    if len(roles) >= 3 and ROLE.get(roles[2]) not in SOLOISTS:
        return [roles[0], roles[2], roles[1], *roles[3:]]
    if ROLE.get(roles[0]) not in SOLOISTS and (vocal or not solo and roles[0] not in ("banjo", "twang", "stickgtr")):
        return [roles[1], roles[0], *roles[2:]]
    if len(roles) == 2 and not vocal:
        # Two soloists: ask the session for a chord player and let the
        # second instrument answer the tune in the gaps between phrases.
        return [roles[0], "", roles[1]]
    return roles


def assign_parts(roles, jobs, pinned, omit=()):
    """Keep named players in their requested parts, filling vacancies in playing order."""
    parts = ("melody", "chords", "counter")
    if not roles:
        return roles
    # A named sound already selected in a picker fulfils that request.
    # Keep another independent part if the text *explicitly* puts it there.
    selected = {pinned[part] for part in parts if part in pinned and part not in omit}
    def covered(role):
        return (role in ROLE and "live:"+ROLE[role] in selected
                or role in SYNTH_ROLES and "synth:"+SYNTH_ROLES[role] in selected)
    if not (jobs or any(part in omit for part in parts)):
        if not any(covered(r) for r in roles):
            return roles
        seats = ["" if covered(r) else r for r in roles]
        while seats and not seats[-1]:
            seats.pop()
        return seats
    seats = ["", "", ""]
    free = [role for role in roles if role]
    for i, part in enumerate(parts):
        role = jobs.get(part)
        if role not in roles or part == "chords" and ROLE.get(role) in SOLOISTS:
            continue
        # Two distinct jobs can intentionally name one keyboard. Once
        # seated, it cannot also fill an unrequested vacancy.
        if role in free:
            free.remove(role)
        if part not in pinned:
            seats[i] = role
    free = [role for role in free if not covered(role)]
    for i, part in enumerate(parts):
        if seats[i] or part in pinned or part in omit:
            continue
        role = next((r for r in free if i != 1 or ROLE.get(r) not in SOLOISTS), None)
        if role:
            seats[i] = role
            free.remove(role)
    while seats and not seats[-1]:
        seats.pop()
    return seats


@lru_cache(maxsize=1)
def _zones():
    zones = _load_zones(BANK)
    if zones:
        zones.update(_load_zones(studio_players.BANK))
        zones.update(_load_zones(studio_players.COLORS))
        zones.update(_load_zones(studio_players.ACCENTS))
        zones.update(_load_zones(KIT_BANK))
        zones.update(_load_zones(ROOM_BANK))
        zones.update(_load_zones(BOW_BANK))
        zones.update(_load_zones(STRING_BANK))
        zones.update(_load_zones(UPRIGHT_BANK))
    return zones


def _load_zones(path):
    try:
        with ZipFile(path) as z:
            rows = json.loads(z.read("index.json"))
    except (OSError, BadZipFile, KeyError, ValueError):
        return {}
    result = {}
    for group, members in rows.items():
        by_key = result.setdefault(group, {})
        for key, layer, file in members:
            by_key.setdefault(key, {}).setdefault(layer, []).append(file)
    return result


@lru_cache(maxsize=1)
def _players():
    # Build a separate index. Legacy sessions must retain their original
    # velocity layers, root choices and order of repeated strokes.
    from copy import deepcopy
    zones = deepcopy(_zones())
    for group, keys in _load_zones(PLAYERS).items():
        target = zones.setdefault(group, {})
        for key, layers in keys.items():
            target.setdefault(key, {}).update(layers)
    return zones


def installed():
    return bool(_zones())


PICKED_BASS = prompt.PICKED_BASS


def bass_sound(style, idea, acoustic):
    bass = PALETTES[style][3]
    if PICKED_BASS.search(idea):
        # Recasting reads the original idea. Ignore declined bass requests
        # before matching either "picked" or the embedded "electric bass".
        idea, excluded, _ = prompt.omissions(idea)
        if bass == "808" and "synth:808" in excluded:
            bass = "bass"
        if PICKED_BASS.search(idea) and "live:pickbass" not in excluded:
            return "live:pickbass"
    if re.search(r"\b(upright|double|acoustic) bass\b", idea, re.I):
        bass = "upright"
    elif re.search(r"\b((electric|finger|live|fingered) bass|bass guitar)\b", idea, re.I):
        bass = "bass"
    elif re.search(r"\b(?:808s?|sub[ -]?bass)\b", idea, re.I):
        bass = "808"
    if acoustic and bass == "808":
        bass = "bass"
    return "synth:808" if bass == "808" else "live:" + bass


def choose(style, roles, idea, rng, pinned, acoustic=False):
    """Pick a complementary ensemble without overwriting explicit sound choices."""
    profile = PALETTES[style]
    sounds = dict(pinned)
    sounds.setdefault("drums", "kit:" + style)
    sounds.setdefault("bass", bass_sound(style, idea, acoustic))
    for i, part in enumerate(("melody", "chords", "counter")):
        if part in sounds:
            continue
        role = roles[i] if i < len(roles) else ""
        choices = profile[i].split() + EXTRA_PLAYERS.get(style, ("","",""))[i].split()
        if style == "country" and acoustic:
            # A named player or pinned instrument still owns the part.
            choices = [k for k in choices if k not in ("clean", "jazzgtr")]
        free = [k for k in choices if "live:" + k not in sounds.values()]
        if not role and i+1 < len(roles):
            reserved = {ROLE.get(r) for r in roles[i+1:]}
            free = [k for k in free if k not in reserved] or free
        if role in ROLE:
            sid = "live:" + ROLE[role]
        elif not acoustic and role in SYNTH_ROLES:
            sid = "synth:" + SYNTH_ROLES[role]
        elif not acoustic and not role and i == 0 and style in ("phonk", "rage"):
            sid = "synth:cowbell" if style == "phonk" else "synth:rage"
        else:
            sid = "live:" + rng.choice(free or choices)
        sounds[part] = sid
    return sounds


_open_banks = ContextVar("sib_render_banks", default=None)


@contextmanager
def read_banks():
    """Share the ZIP indexes only within one render on the current worker."""
    with ExitStack() as stack:
        token = _open_banks.set((stack, {}))
        try:
            yield
        finally:
            _open_banks.reset(token)


def _sample_bytes(file):
    path = PLAYERS if file.startswith("players/") else BANK
    if file.startswith("studio/"):
        path = studio_players.BANK
    elif file.startswith("colors/"):
        path = studio_players.COLORS
    elif file.startswith("accents/"):
        path = studio_players.ACCENTS
    elif file.startswith("kits/"):
        path = KIT_BANK
    elif file.startswith("room/"):
        path = ROOM_BANK
    elif file.startswith("bows/"):
        path = BOW_BANK
    elif file.startswith("frets/"):
        path = STRING_BANK
    elif file.startswith("plucks/"):
        path = UPRIGHT_BANK
    scope = _open_banks.get()
    if scope is None:
        # A one-shot audition has no owning render.
        with ZipFile(path) as bank:
            return bank.read(file)
    stack, banks = scope
    if path not in banks:
        banks[path] = stack.enter_context(ZipFile(path))
    return banks[path].read(file)


@lru_cache(maxsize=48)
def _wave(file, semitones, sr):
    # Cache read-only pitched audio. Each note gets its own envelope.
    data, recorded_sr = sf.read(BytesIO(_sample_bytes(file)), dtype="float32", always_2d=True)
    rate = sr / recorded_sr * 2 ** (-semitones / 12.)
    if rate != 1.:
        ratio = Fraction(rate).limit_denominator(512)
        data = signal.resample_poly(data, ratio.numerator, ratio.denominator, axis=0).astype(np.float32)
    data.setflags(write=False)
    return data


def _upright_ready(index):
    # Never change bass halfway through a part on an incomplete installation.
    keys = index.get("upright_pluck", {})
    return all(keys.get(key, {}).get(layer) for key in range(21, 61, 3) for layer in range(3))


def _upright_take(note, velocity, counts, index):
    keys = index["upright_pluck"]
    key = min(keys, key=lambda k: (abs(k - note), k))
    level = 0 if velocity < 70 else 1 if velocity < 91 else 2
    files = keys[key][level]
    n = counts.get((key, level), 0)
    counts[key, level] = n + 1
    return key, files[n % len(files)]


def _stroke(group, root, hard, counts, index=None):
    layers = (index if index is not None else _zones())[group][root]
    level = int(hard and 1 in layers)
    files = layers[level] if level in layers else next(iter(layers.values()))
    key = group, root, level
    i = counts.get(key, 0)
    counts[key] = i + 1
    return files[i % len(files)]


def kit_file(style, voice, velocity, counts, *, country_feel=None, inside_kick=False, handclap=False,
             brush_touch=False):
    """Select a microphone take. Auditions can advance the kit without decoding it."""
    kit = KITS[style]
    shells = ("brush" if style in ("lofi","pluggnb","country","brushroom") else "room" if style in
              ("rnb","pop","westcoast","afro","latin_trap","softroom","roadhouse","livesticks","flashpop") else "dry")
    group = getattr(kit, voice, None) if voice in ("kick", "snare", "clap", "hat", "openhat", "rim", "perc") else {
        "snap": "slap", "crash": "crash", "cowbell": "cowbell", "shaker": "shaker", "logdrum": "djembe",
        "htom": shells+"htom", "ltom": shells+"ltom", "ride": shells+"Ride",
        "pedal": "pedal", "cabasa": "cabasa", "deadpluck": "deadpluck"
    }.get(voice)
    layer = {"kick": 0, "snare": 1, "hat": 2, "openhat": 3}.get(voice)
    threshold = kit.layers[layer] if layer is not None else 80
    if handclap and voice == "clap" and group == "stick":
        # Some kits normally play this pad with a side stick. A request for
        # handclaps needs the palm recordings, even on those kits.
        group = "clap"
    if inside_kick and voice == "kick" and style in ("melodic_trap", "rnb"):
        # The long room take can cancel the first cycles of a low 808.
        # Keep the kit's pitch, decay and dynamics on the shorter inside mic.
        group = "cleanKick"
    if brush_touch and style == "brushroom" and voice == "snare":
        # Brush the head under a ballad backbeat. A roll or a pickup needs
        # short taps instead. Keep the original wire for the loud accents
        # and for phones that have only the original room kit cached.
        if country_feel in ("brushes", "porch", "train") and velocity < 54:
            if "brushroomEdge" in _zones():
                group, threshold = "brushroomEdge", 31
        elif (country_feel == "brushes" and velocity < 89
              and "brushroomSweep" in _zones()):
            group, threshold = "brushroomSweep", 76
    if style=="country" and voice=="snare" and velocity<87:
        group = "brushSnare"
    if style == "country" and country_feel:
        # The country player's written accents peak below the pop kit's
        # hard threshold. Give the brush roll both of its recorded layers
        # and let a stick on a rock backbeat bring out the center mic.
        if voice == "snare":
            if country_feel in ("highway", "radio", "trap"):
                # A country rap backbeat can use the acoustic kit too.
                # Give soft pickups the short stick and save the center
                # microphone for the main snare, even on a grid edit.
                group = "clubSnare" if velocity >= 71 else "shortSnare"
                threshold = 84
            else:
                layers = {"brushes": 78, "porch": 81, "train": 72, "shuffle": 79}
                threshold = layers.get(country_feel, threshold)
        elif voice == "kick":
            # The inside mic has a shorter decay. Leave room between the
            # four quarter-note kicks underneath the rolling snare.
            if country_feel in ("train", "radio"):
                group = "cleanKick"
            threshold = 91 if country_feel in ("highway", "train", "radio") else 98
        elif voice == "hat":
            threshold = 65 if country_feel == "brushes" else 60
        elif country_feel in ("highway", "radio") and voice in ("htom", "ltom", "ride"):
            group = "room" + ("Ride" if voice == "ride" else voice)
    if group not in _zones():
        return None
    return _stroke(group, 0, velocity >= threshold, counts)


def clap_group(center, sr, rr, cache, *, snare=False):
    """Two more recorded hands around a centered strike on the Wide clap kit."""
    key = ("palms", id(center), rr, snare)
    if key in cache:
        return cache[key]
    takes = _zones()["clap"][0][0]
    length = round(.13*sr)
    reference = np.mean(center[:round(.04*sr)]**2)
    out = np.zeros((max(len(center), length), 2), np.float32)
    out[:len(center)] = center[:, None]
    # The direct hit owns the beat. Independent performances a few ms
    # behind it give width without putting a phase-shifted copy on one side.
    band = signal.butter(2, [620., min(8400., sr*.44)], "bandpass", fs=sr, output="sos").astype("f")
    for side, (offset, delay, pitch) in enumerate(((1, .0065, .5), (-1, .014, -.7))):
        start = round((delay+.0006*((rr+side)%3))*sr)
        recorded = _wave(takes[(rr+offset) % len(takes)], pitch, sr)[:length-start, 0]
        samples = signal.sosfilt(band, recorded)
        sec = np.arange(len(samples), dtype=np.float32)/sr
        samples *= np.minimum(1., sec/.00065)*np.exp(-sec*25)*np.clip((.11-sec)*100, 0., 1.)
        level = np.mean(samples[:round(.04*sr)]**2)
        # The snare supplies a stronger shell than a single hand. Let the
        # extra palms sit behind its wire instead of swallowing the attack.
        weight = .215 if snare else .39
        gain = min(weight*np.sqrt(reference/max(level, 1.e-9)), .31/max(np.max(abs(samples)), 1.e-6))
        out[start:start+len(samples), side] += samples*gain
    cache[key] = out
    return out


def kit_setup(plan):
    """Pass the saved tuning and optional mic preparation to pads and song renders."""
    design = plan.get("design") or {}
    tuning = design.get("kit_setup")
    if (design.get("kit_attack") == 1 and plan.get("palette") == "session"
            and plan["sounds"]["drums"].removeprefix("kit:") in KITS):
        return kit_attack.Setup(tuple(tuning or ()), bool((plan.get("treatment") or {}).get("enabled")))
    return tuning


def hit(style, voice, velocity, sr, counts, cache, setup=None, *, country_feel=None, inside_kick=False,
        handclap=False, brush_touch=False):
    file = kit_file(style, voice, velocity, counts, country_feel=country_feel, inside_kick=inside_kick,
                    handclap=handclap, brush_touch=brush_touch)
    if file is None:
        return None
    prepared = isinstance(setup, kit_attack.Setup)
    key = (voice, file, setup) if prepared else (voice, file)
    if key not in cache:
        kit = KITS[style]
        tuning = setup.tuning if prepared else setup
        slot = {"kick": 0, "snare": 1, "hat": 2, "openhat": 2}.get(voice)
        shift = kit.tuning[slot] if slot is not None else 0
        if tuning and slot is not None:
            shift += tuning[slot]
        if voice == "logdrum":
            shift = -9
        x = _wave(file, shift, sr)[:, 0]
        decay = kit.decay * {"hat": .68, "openhat": 2.1, "kick": .82, "crash": 6., "ride": 5.,
                             "htom": 1.6, "ltom": 2., "deadpluck": .58, "cabasa": .84}.get(voice, 1.)
        if tuning and slot is not None:
            decay *= tuning[3]
        env = np.exp(-np.maximum(0, np.arange(len(x), dtype=np.float32) / sr - .032) / decay)
        gain = {"kick": 1.28, "hat": .57, "openhat": .51, "clap": .82, "shaker": .63,
                "rim": .76, "perc": .78, "crash": .62}.get(voice, 1.)
        shot = np.tanh(x * env * gain * 1.35).astype(np.float32)
        cache[key] = kit_attack.prepare(file, shot, sr, setup.damped) if prepared else shot
    return cache[key]


def hat_release(style, step, pressure, sr, cache, setup):
    """Choose another cymbal take without advancing the open-hat player."""
    kit = KITS[style]
    bar, slot = divmod(round(step), 16)
    # Alternate tip and shoulder responses on the two halves of a bar.
    # The absolute position also works with just one cell under audition.
    hard = pressure == 3
    cycle = bar + slot // 4 + (slot % 4 >= 2)
    counts = {(kit.openhat, 0, int(hard)): cycle}
    return hit(style, "openhat", 93 if hard else 52, sr, counts, cache, setup)


def _articulation(name, note, velocity, duration, index):
    choice = name
    if name == "voxair":
        # The same singer opens the vowel as the phrase gets louder.
        vowel = "voxair_ah" if velocity >= 93 else "voxair_oh" if velocity >= 73 else name
        return vowel if vowel in index else name
    if name == "twang":
        if duration < .16:
            choice = "twang_short"
        elif velocity < 76:
            choice = "twang_soft"
    elif name in ("strings", "flute") and duration < .30:
        choice += "_short"
    elif name == "strings" and velocity < 80:
        choice += "_soft"
    elif name in ("sax", "flute") and duration >= .74 and velocity >= 64:
        choice += "_long"
    # Some instruments have a smaller playable range for a special attack.
    if choice != name and min((abs(k-note) for k in index.get(choice, {})), default=99) <= 3:
        return choice
    return name


def _resonance(phrase, sr, name, velocity, returning):
    """Shape the recorded attack and release without touching the sample cache."""
    if name in ("strings", "cello", "solo"):
        # Start each bow with a different pressure. A returning player
        # blends a soft re-bow into the previous release on the same pitch.
        n = len(phrase)
        ramp = min(n // 3, round(sr*(.135 if returning else .058)))
        if ramp:
            phrase[:ramp] *= np.linspace(.18 if returning else .56, 1., ramp, dtype=np.float32)[:, None]
        if n > sr*.46:
            peak = .42 + .17*(velocity % 5)/4
            phrase *= np.interp(np.arange(n), (0, n*peak, n-1), (.86, 1.09, .76)).astype(np.float32)[:, None]
        return
    # Finger and hammer pressure change high partials most during the
    # attack. Warm the soft strikes while preserving their original onset.
    n = min(len(phrase), round(.24*sr))
    weight = min(.68, max(0., (103.-velocity)/55.))
    if n < 3 or not weight:
        return
    cutoff = 2350 if name in ("stage73", "fmkeys", "vibes") else 3500
    pole = np.float32(np.exp(-2*np.pi*cutoff/sr))
    body = signal.lfilter(np.array([1-pole], np.float32), np.array([1.,-pole], np.float32),
                          phrase[:n], axis=0)
    gain = np.linspace(weight, 0., n, dtype=np.float32)
    phrase[:n] += (body-phrase[:n])*gain[:, None]


def _felt(phrase, sr, note, velocity):
    """Soften the hammer of the recorded grand, then let the upper strings die first."""
    # Track the played key: a fixed low-pass would lose the highest notes.
    # A harder strike lets more of the original contact through the fabric.
    hz = 440.*2**((note-69)/12.)
    touch = min(1., velocity/127.)**2
    cutoff = min(sr*.43, 790.+980.*touch+1.45*hz)
    poles = signal.butter(2, cutoff, fs=sr, output="sos").astype(np.float32)
    body = signal.sosfilt(poles, phrase, axis=0)
    attack = min(len(phrase), round(sr*(.018-.011*touch)))
    front = min(len(phrase), round(.22*sr))
    # Fade the hammer in place, keeping the key's position on the grid.
    dry = np.linspace(.055+.15*touch, 0., front, dtype=np.float32)**2
    body[:front] += (phrase[:front]-body[:front])*dry[:, None]
    body[:attack] *= np.sin(np.linspace(0., np.pi/2, attack, dtype=np.float32))[:, None]**2
    # Preserve a little of the natural soundboard decay behind the attack.
    body *= np.interp(np.arange(len(body)), (0., .064*sr, .39*sr, 1.4*sr),
                      (.69, .90, 1.04, 1.12)).astype(np.float32)[:, None]
    return body


@lru_cache(maxsize=256)
def _hammer_filter(sr, cutoff):
    b, a = signal.butter(2, cutoff, fs=sr)
    return b.astype(np.float32), a.astype(np.float32)


def _piano_touch(phrase, sr, note, velocity, *, hammer=False):
    """Voice one recorded hammer continuously from a quiet key to a hard strike."""
    # The two dynamics are separate performances. Mixing them would beat
    # against the held note. Start with the brighter take, keeping the
    # fundamental audible even for a very soft high note.
    pitch = 440.*2**((note-69)/12.)
    cutoff = (min(.43*sr, 575.+1.48*pitch+5350.*(velocity/110.)**3.5) if hammer
              else min(.43*sr, 370.+1.25*pitch+5100.*(velocity/110.)**4))
    b, a = _hammer_filter(sr, round(cutoff))
    body = signal.lfilter(b, a, phrase, axis=0)
    if hammer:
        # The small contact sound and upper partials of the first hammer
        # stroke identify the piano, even on a quiet note. Keep some of
        # that same recording before settling into the warmer sustain.
        force = min(1., max(0., (velocity-32.)/76.))
        n = min(len(phrase), round(.115*sr))
        attack = np.linspace(1., 0., n, dtype=np.float32)
        amount = (.14+.68*force)*attack*attack*(3.-2.*attack)
        body[:n] += (phrase[:n]-body[:n])*amount[:, None]
    return body


def _piano_release(events, i, tail, sr):
    """Catch the damper when a new key would beat against the release."""
    start, note, _, duration, _ = events[i]
    lift = start+duration
    for j in range(i+1, len(events)):
        at, key = events[j][:2]
        gap = at-lift
        if gap >= tail/sr:
            break
        # Keep intentional close voicings and rolls. A key still held
        # through the next attack is part of the harmony.
        if gap < -.025 or at-start <= .048:
            continue
        distance = abs(key-note)
        if distance in (1, 2, 13):
            overlap = .043 if distance == 1 else .083
            tail = min(tail, round((gap+overlap)*sr))
    return tail


def _tine_touch(phrase, sr, note, velocity):
    """A continuous bell attack on the recorded electric piano.

    The bright and soft zones have similar fundamental levels but very
    different upper partials. Move the cutoff with the hammer and let
    the bright strike recede, without crossfading two pitched recordings.
    """
    pitch = 440.*2**((note-69)/12.)
    force = min(1., max(0., (velocity-42.)/65.))
    cutoff = min(.43*sr, 205.+1.48*pitch+2860.*force**2.5)
    b, a = _hammer_filter(sr, round(cutoff))
    body = signal.lfilter(b, a, phrase, axis=0)
    n = min(len(body), round(.16*sr))
    strike = (.04+.48*force**2)*np.linspace(1., 0., n, dtype=np.float32)**2
    body[:n] += (phrase[:n]-body[:n])*strike[:, None]
    return body


def play(name, events, sr, frames, expressive=False, natural=False, *, align=False, section=False, first=0, skip=(),
         focused=False):
    """Events before `first` select the same sample variations as the full song."""
    if name == "pedalsteel":
        from . import pedal_steel
        return pedal_steel.play(events, sr, frames, _players(), _stroke, _wave, first=first)
    if align == recorded_tone.BAND_TOUCH and expressive and name != "clean":
        from . import director_color
        if _players().get("grand" if name == "felt" else name):
            return director_color.perform(name, events, sr, frames, first, skip, _players(), _wave,
                                          _piano_release, recorded_tone.piano_image)
    felt = name == "felt"
    if felt:
        name = "grand"
    steady_keys = focused and expressive and name in ("grand", "piano")
    index = _players() if expressive else _zones()
    if name not in index:
        name = studio_players.FALLBACK.get(name, name)
    if name not in index:
        # A user with an older bank can still open a newer project.
        name = {"banjo": "stickgtr", "steelgtr": "guitar", "stage73": "fmkeys",
                "twang": "clean", "voxair": "flute"}.get(name, name)
    if expressive and events and events[0][-1] is not None:
        from . import guitar
        if isinstance(events[0][-1], guitar.Touch):
            if name in ("solo", "harmonica"):
                from . import country_player
                return country_player.play(name, events, sr, frames, index, _stroke, _wave, first=first)
            if align == recorded_tone.BAND_TOUCH and name == "clean":
                from . import director_color
                played = guitar.play(name, events, sr, frames, index, _stroke, _wave, first=first, skip=skip)
                return director_color.pickup(played, events, sr, first, skip, index, _wave)
            return guitar.play(name, events, sr, frames, index, _stroke, _wave, first=first,
                               skip=skip if name == "bridgegtr" else ())
    out = np.zeros((frames, 2), np.float32)
    counts = {}
    mono = name in BASSES or (name in SOLOISTS and not section)
    picked = expressive and name == "pickbass"
    release = int(sr * PATCHES["felt" if felt else name][2])
    bowed = natural and name in ("strings", "cello", "solo")
    line = align == 3 and expressive and name == "strings"
    backing = (name == "strings" and expressive
               and align in (recorded_tone.SECTION_BOW, recorded_tone.SECTION_BOW_PLAIN,
                             recorded_tone.SECTION_BLEND))
    upright = name == "upright" and align == recorded_tone.COUNTRY_UPRIGHT and _upright_ready(index)
    textured = expressive and align == recorded_tone.TEXTURE_TOUCH
    tine = expressive and (align == recorded_tone.TINE_PIANO or textured) and name == "stage73"
    pianist = expressive and align == recorded_tone.PIANO_HAND
    aligned = align and not tine and align not in (recorded_tone.SECTION_BOW_PLAIN, recorded_tone.COUNTRY_UPRIGHT,
                                      recorded_tone.TINE_PIANO, recorded_tone.PIANO_HAND)
    resonant = natural and name in ("grand", "piano", "stage73", "fmkeys", "harp", "dantranh", "vibes", "kalimba", "c5grand")
    if resonant:
        release += round(sr*(.24 if name in ("harp", "vibes", "dantranh") else .11))
    last_end = {}
    restrike = {}
    preparation = {}
    if expressive and not mono:
        following = {}
        for i in reversed(range(first, len(events))):
            t, note = events[i][:2]
            if note in following:
                restrike[i] = following[note]
            following[note] = int(t * sr)
    for i, (t, note, velocity, duration, _) in enumerate(events):
        start = max(0, int(t * sr))
        if start >= frames or velocity <= 0:
            continue
        group = (_articulation(name, note, velocity, duration, index)
                 if expressive or name in ("twang", "voxair") else name)
        held = backing and duration >= .30
        if held:
            group = recorded_tone.section_group(note, velocity, group, index)
        if (aligned and expressive and name == "strings" and duration < .30 and group == name
                and index.get("strings_short") and note < min(index["strings_short"])):
            # The low end of the section has a slow swell. Use the same
            # pitched short bow as the notes above it for quick answers.
            group = "strings_short"
        if line:
            group, joined = recorded_tone.bow_stroke(events, i, group, index)
        if name in studio_players.INSTRUMENTS:
            root, file = studio_players.take(name, note, velocity, counts, index)
        elif upright:
            root, file = _upright_take(note, velocity, counts, index)
        else:
            root = min(index[group], key=lambda k: (abs(k - note), k))
        if expressive and name in ("grand", "piano") and not steady_keys:
            # Preserve the original player's alternating keys on saved takes.
            # Alternate a close recorded key on repeated hammer strokes.
            # Avoid stretching it more than a whole tone in either direction.
            strike = ("hammer", note, not felt and velocity >= 86)
            if counts.get(strike, 0) % 2:
                neighbor = [k for k in index[group] if k != root and abs(k - note) <= 2]
                if neighbor:
                    root = min(neighbor, key=lambda k: (abs(k - note), k))
            counts[strike] = counts.get(strike, 0) + 1
        if name not in studio_players.INSTRUMENTS and not upright:
            threshold = {"fmkeys": 108, "solo": 99, "clavi": 99, "stage73": 96, "twang": 88, "bridgegtr": 88}.get(name, 86)
            hard = not felt and (steady_keys or tine or velocity >= threshold) and not (held and group == "cello")
            file = _stroke(group, root, hard, counts, index)
        if i < first or i in skip:
            continue
        shift = int(np.clip(note - root, -48, 48))
        if aligned:
            shift = recorded_tone.shift(file, shift)
        wave = _wave(file, shift, sr)
        if held or aligned:
            key = (file, shift, held)
            if key not in preparation:
                preparation[key] = (recorded_tone.section_pressure(wave, sr) if held else
                                    recorded_tone.prepare(wave, sr, name, group=group, align_attack=align == 2 or textured))
            trim, *shape = preparation[key]
            wave = wave[trim:]
        gate = max(1, int(duration * sr))
        tail = release
        if picked:
            tail = studio_players.bass_release(duration, note, sr)
            available = frames - start
            if i + 1 < len(events):
                available = min(available, int(events[i+1][0]*sr) - start)
            if min(gate, available) > len(wave):
                wave = recorded_tone.sustain(wave, sr, min(available, gate + tail))
        elif expressive and natural and name == "c5grand":
            # Brief stabs release the low keys cleanly. The top strings
            # can resonate a little longer, as can held pedal chords.
            treble = min(1., max(0., (note - 54)/22.))
            tail = min(release, round(sr*(.155 + .70*duration + .045*treble)))
        if pianist:
            tail = _piano_release(events, i, tail, sr)
        if name == "drawbar" and min(frames-start, gate+release) > len(wave):
            wave = recorded_tone.sustain(wave, sr, min(frames-start, gate+release))
        elif ((held or aligned) and name in recorded_tone.SUSTAINED and gate+round(.05*sr) > len(wave)
                and frames-start > len(wave)):
            wave = recorded_tone.sustain(wave, sr, min(frames-start, gate+release))
        length = min(len(wave), frames - start, gate + tail)
        fade = max(0, length - gate)
        if (mono and i + 1 < len(events)) or i in restrike:
            # A sung attack rises more slowly than a new string strike.
            overlap = .095 if bowed else .055 if name == "voxair" else .016
            next_hit = int(events[i+1][0] * sr) if mono else restrike[i] + round(overlap * sr)
            limit = max(0, next_hit - start)
            if limit < length:
                length = limit
                fade = max(length - gate, round(.012 * sr))
        if length < 2:
            continue
        phrase = wave[:length]
        if expressive and name == "voxair":
            from . import voices
            phrase = voices.inflect(wave, length, sr, events, i)
        phrase = phrase * (min(127., velocity) / 115.) ** 1.28
        if held:
            recorded_tone.section_attack(phrase, sr, note, velocity, *shape)
            if align == recorded_tone.SECTION_BLEND:
                from . import section_blend
                section_blend.support(phrase, sr, note, velocity, index, preparation, _wave)
        elif aligned:
            # One glass zone starts on a ringing cycle, right at the
            # beginning of the file. Fade that onset in even without trim.
            fade_in = trim or ((align == 2 or textured) and name == "glass")
            recorded_tone.shape(phrase, sr, fade_in, *shape)
        if pianist and name in ("grand", "piano"):
            key = file, shift
            if key not in preparation:
                preparation[key] = recorded_tone.piano_image(wave, sr)
            center, width = preparation[key]
            if center != 1.:
                mid = phrase.sum(axis=1)*(.5*(center-width))
                phrase *= width
                phrase += mid[:, None]
        if felt:
            phrase = _felt(phrase, sr, note, velocity)
        elif tine and 1 in index[group][root]:
            phrase = _tine_touch(phrase, sr, note, velocity)
        elif steady_keys and 1 in index[group][root]:
            # Stay on the nearest key. The neighbouring key can be several
            # dB louder with a different set of upper partials.
            phrase = _piano_touch(phrase, sr, note, velocity, hammer=pianist)
        elif bowed or resonant:
            if not held:
                _resonance(phrase, sr, name, velocity, start <= last_end.get(note, -1))
            last_end[note] = start+length
        if expressive and not held and name in ("strings","sax","flute","trumpet","clarinet","ocarina","cello","solo",
                                  "harmonica","brass","horn") and duration > .48:
            swell = min(length, round(sr * .42))
            phrase[:swell] *= np.linspace(.88, 1., swell, dtype=np.float32)[:, None]
        if textured:
            from . import director_touch
            phrase = director_touch.touch(phrase, sr, name, note, velocity, index, _wave, i)
        if (expressive and name == "brass" and duration < .36
                and align in (recorded_tone.BRASS_TOUCH, recorded_tone.BRASS_PUSH)):
            from . import director_horns
            phrase = director_horns.call(phrase, sr, velocity, note, i, align == recorded_tone.BRASS_PUSH,
                                          index, _wave)
        if line:
            recorded_tone.phrase_bow(phrase, sr, group, joined, velocity)
        if picked:
            studio_players.damp_bass(phrase, gate, note, sr)
        else:
            fade = min(length, max(round(.003 * sr), fade))
            phrase[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None] ** 2
        if expressive and name == "c5grand":
            phrase = studio_players.seat(phrase, studio_players.grand_position(note))
        if name == "pianet":
            studio_players.key_return(phrase, gate, note, velocity, sr, index, _wave)
        out[start:start+length] += phrase
    return out
