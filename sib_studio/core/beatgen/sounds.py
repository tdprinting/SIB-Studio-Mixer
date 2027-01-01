"""Instruments for the Beat Maker.

Sound ids:
  live:<name>          bundled multi-sampled instruments
  sf:<bank>:<preset>   MuseScore General SoundFont (real sampled instruments, via tinysoundfont)
  dexed:<program>      Dexed FM synth (VST3) built-in DX7 presets
  surge:<recipe>       Surge XT synth (VST3) with a SIB recipe (pad, pluck, lead, whine, bass)
  synth:<name>         SIB's own synths (808, sub, piano, epiano, bell, arp, rage, choir, pad, pluck, lead, whine, cowbell)
  kit:<name>           drum kits: sib (synthesized), 808 / standard / room / power (SoundFont), ref (cut from a beat)
"""
from __future__ import annotations

import math
import os
import sys
import threading

import numpy as np
from scipy import signal

from .. import dsp
from . import drums as D
from . import gm_bank, portable_synths, prompt, sf_cache, session, studio_players, synth_palette, texture

SF_RATE = 44100
GM_DRUM_NOTE = {
    "kick": 36, "snare": 38, "clap": 39, "hat": 42, "openhat": 46, "rim": 37,
    "perc": 45, "cowbell": 56, "shaker": 70, "crash": 49, "logdrum": 63, "snap": 39,
    "htom": 50, "ltom": 41, "ride": 51, "pedal": 44, "cabasa": 69, "deadpluck": 62,
}
DEXED_NAMES = ["Brass 1", "Brass 2", "Brass 3", "Strings 1", "Strings 2", "Strings 3", "Orchestra", "Piano 1",
               "Piano 2", "Piano 3", "E.Piano 1", "Guitar 1", "Guitar 2", "Syn-Lead 1", "Bass 1", "Bass 2",
               "E.Organ 1", "Pipes 1", "Harpsichord", "Clav", "Vibes", "Marimba", "Koto", "Flute 1",
               "Orch Chime", "Tubular Bells", "Steel Drum", "Timpani", "Whistle", "Voice 1", "Train", "Take Off"]
# Closest standard MIDI programs for the original SIB FM interpretations and sampled synths.
FM_PROGRAMS = (62, 63, 61, 48, 49, 50, 55, 0, 1, 2, 5, 24, 27, 81, 38, 39,
               16, 19, 6, 7, 11, 12, 107, 73, 14, 14, 114, 47, 78, 54, 125, 125)
SYNTH_PROGRAMS = {**{f"dexed:{i}": program for i, program in enumerate(FM_PROGRAMS)},
                  "surge:pad": 89, "surge:pluck": 98, "surge:lead": 81, "surge:whine": 80, "surge:bass": 38}
SURGE_DEFAULTS = dict(
    a_osc_1_type="Classic",
    a_osc_1_unison_voices=1,
    a_osc_1_unison_detune=0.1,
    a_portamento=0.0,
    a_play_mode="Poly",
    a_filter_1_cutoff=8000.0,
    a_filter_1_feg_mod_amount=0.0,
    a_filter_eg_decay=0.5,
    a_filter_eg_sustain=1.0,
    a_amp_eg_attack=0.005,
    a_amp_eg_decay=0.5,
    a_amp_eg_sustain=0.85,
    a_amp_eg_release=0.25,
)
SURGE_RECIPES = {
    "pad": ("Surge Warm Pad", dict(a_osc_1_type="Classic", a_osc_1_unison_voices=5, a_osc_1_unison_detune=0.35,
                                    a_filter_1_cutoff=1800.0, a_amp_eg_attack=0.35, a_amp_eg_decay=1.0,
                                    a_amp_eg_sustain=0.85, a_amp_eg_release=1.2)),
    "pluck": ("Surge Pluck", dict(a_osc_1_type="Classic", a_osc_1_unison_voices=3, a_osc_1_unison_detune=0.15,
                                  a_filter_1_cutoff=900.0, a_filter_1_feg_mod_amount=0.75, a_filter_eg_decay=0.25,
                                  a_filter_eg_sustain=0.0, a_amp_eg_attack=0.0, a_amp_eg_decay=0.45,
                                  a_amp_eg_sustain=0.0, a_amp_eg_release=0.3)),
    "lead": ("Surge Supersaw Lead", dict(a_osc_1_type="Classic", a_osc_1_unison_voices=7, a_osc_1_unison_detune=0.25,
                                         a_filter_1_cutoff=5200.0, a_amp_eg_attack=0.005, a_amp_eg_sustain=0.8,
                                         a_amp_eg_release=0.25)),
    "whine": ("Surge G-Funk Whine", dict(a_osc_1_type="Sine", a_osc_1_unison_voices=1, a_portamento=0.12,
                                         a_play_mode="Mono", a_filter_1_cutoff=8000.0, a_amp_eg_attack=0.02,
                                         a_amp_eg_sustain=0.9, a_amp_eg_release=0.2)),
    "bass": ("Surge Synth Bass", dict(a_osc_1_type="Classic", a_osc_1_unison_voices=1, a_filter_1_cutoff=420.0,
                                      a_amp_eg_attack=0.0, a_amp_eg_decay=0.4, a_amp_eg_sustain=0.6,
                                      a_amp_eg_release=0.12, a_play_mode="Mono")),
}
SYNTH_NAMES = {
    **{key: val[0] for key, val in synth_palette.PATCHES.items()},
    "808": "SIB 808",
    "sub": "SIB Sub Bass",
    "finger": "SIB Finger Bass",
    "round": "SIB Round Bass",
    "nylon": "SIB Nylon",
    "piano": "SIB Felt Piano",
    "epiano": "SIB Rhodes EP",
    "bell": "SIB Dark Bell",
    "arp": "SIB Crystal Arp",
    "rage": "SIB Rage Supersaw",
    "choir": "SIB Dark Choir",
    "pad": "SIB Warm Pad",
    "pluck": "SIB Pluck",
    "lead": "SIB Lead",
    "whine": "SIB Whine Lead",
    "cowbell": "SIB Cowbell",
}
KITS = {**{key: kit.name for key, kit in session.KITS.items()},
        "sib": "SIB Drum Machine", "808": "TR-808 (SoundFont)", "standard": "Standard kit (SoundFont)",
        "room": "Room kit (SoundFont)", "power": "Power kit (SoundFont)", "electronic": "Electronic kit (SoundFont)",
        "ref": "Drums from the reference beat"}
KIT_PRESET = {"808": 25, "standard": 0, "room": 8, "power": 16, "electronic": 24}

# role -> preferred sounds (first available wins; the generator also picks among them for variety)
ROLE_SOUNDS = {
    **{key: ["synth:" + key] for key in synth_palette.PATCHES},
    "bells": ["dexed:25", "sf:0:14", "sf:0:9", "sf:0:10", "sf:0:8", "sf:0:98", "synth:bell"],
    "arp": ["synth:arp", "dexed:25", "surge:pluck", "sf:0:98", "synth:bell"],
    "rage": ["surge:lead", "synth:rage", "sf:0:81"],
    "pluck": ["surge:pluck", "sf:0:45", "sf:0:108", "dexed:22", "synth:pluck"],
    "piano": ["sf:0:0", "sf:0:1", "dexed:7", "synth:piano"],
    "rhodes": ["sf:0:4", "dexed:10", "sf:0:5", "synth:epiano"],
    "flute": ["sf:0:73", "sf:0:75", "sf:0:79", "synth:whine"],
    "choir": ["sf:0:52", "sf:0:53", "sf:0:91", "sf:0:54", "synth:choir"],
    "strings": ["sf:0:48", "sf:0:49", "sf:0:50", "synth:pad"],
    "pad": ["surge:pad", "sf:0:89", "sf:0:94", "sf:0:99", "synth:pad"],
    "guitar": ["sf:0:24", "sf:0:25", "sf:0:27", "sf:0:26", "synth:nylon"],
    "pedalsteel": ["sf:0:27", "synth:nylon"],
    "sax": ["sf:0:66", "sf:0:65", "synth:lead"],
    "organ": ["sf:0:16", "dexed:16", "sf:0:19", "synth:epiano"],
    "synth": ["surge:lead", "sf:0:81", "sf:0:80", "synth:lead", "synth:rage"],
    "whine": ["surge:whine", "synth:whine", "sf:0:80"],
    "cowbell": ["synth:cowbell"],
    "marimba": ["sf:0:12", "dexed:21", "sf:0:11", "synth:bell"],
    "brass": ["sf:0:61", "dexed:0", "sf:0:56", "synth:rage"],
    "violin": ["sf:0:40", "sf:0:110", "synth:pad"],
    "harp": ["sf:0:46", "synth:pluck"],
    "kalimba": ["sf:0:108", "synth:arp"],
    "sitar": ["sf:0:104", "synth:pluck"],
}
WORD_ROLE = {"bell": "bells", "glock": "bells", "music box": "bells", "pluck": "pluck", "piano": "piano",
             "keys": "piano", "keyboard": "piano", "rhodes": "stage73",
             "electric piano": "rhodes", "electric keys": "rhodes",
             "flute": "flute", "choir": "choir",
             "vocal": "choir", "voice": "choir", "string": "strings", "orchestra": "strings", "violin": "violin",
             "pad": "pad", "atmospher": "pad", "ambient": "pad", "guitar": "guitar", "sax": "sax", "organ": "organ",
             "synth": "synth", "lead": "synth", "whine": "whine", "cowbell": "cowbell", "marimba": "marimba",
             "brass": "brass", "horn": "brass", "trumpet": "brass", "harp": "harp", "kalimba": "kalimba",
             "sitar": "sitar", "arabic": "sitar", "arp": "arp", "arpeggio": "arp",
             "rage": "rage", "supersaw": "rage"}
BASS_SOUNDS = {"808": "synth:808", "upright": "sf:0:32", "soft": "sf:0:33", "synth": "surge:bass"}
WORD_ROLE.update(synth_palette.WORDS)
WORD_ROLE.update(studio_players.WORDS)
WORD_ROLE.update(prompt.CAST_NAMES)
WORD_ROLE.update({"fm piano":"fmkeys", "fm keys":"fmkeys", "clavi":"clavi", "clavisynth":"clavi",
                  "banjo":"banjo", "ganjo":"banjo", "stage 73":"stage73","stage73":"stage73",
                  "hollowbody":"twang", "hollowbody guitar":"twang","hollowbody twang":"twang",
                  "hollow body guitar":"twang","hollow-body guitar":"twang","twang guitar":"twang",
                  "gretsch guitar":"twang", "twang":"twang", "clean guitar":"electric",
                  "rhodes piano":"stage73","suitcase piano":"stage73","tine piano":"stage73",
                  "pedal steel guitar":"pedalsteel", "pedal steel":"pedalsteel",
                  "pedal-steel guitar":"pedalsteel", "pedal-steel":"pedalsteel",
                  "lap steel guitar":"pedalsteel", "lap steel":"pedalsteel", "steel guitar":"pedalsteel",
                  "steel-string guitar":"steelgtr", "steel string guitar":"steelgtr",
                  "steel-string acoustic guitar":"steelgtr", "steel string acoustic guitar":"steelgtr",
                  "steel-string":"steelgtr","steel string":"steelgtr","flat top guitar":"steelgtr",
                  "martin guitar":"steelgtr","dreadnought guitar":"steelgtr","dreadnought":"steelgtr",
                  "harmonica":"harmonica", "strumstick":"stickgtr", "fiddle":"solo", "saxophone":"sax",
                  "nylon":"nylon", "nylon guitar":"nylon", "classical guitar":"nylon",
                  "acoustic guitar":"guitar", "electric archtop":"jazzgtr", "jazz guitar":"jazzgtr",
                  "archtop":"jazzgtr","open trumpet":"openbrass","french horn":"horn",
                  "dan tranh":"dantranh", "đàn tranh":"dantranh", "zither":"dantranh",
                  "renaissance organ":"organ", "wine glass":"glass","singing glass":"glass",
                  "singing glasses":"glass","glass":"glass","ocarina":"ocarina",
                  "solo violin":"solo", "cello":"cello","bowed cellos":"cello","clarinet":"clarinet",
                  "pizzicato strings":"pizz", "pizzicato":"pizz", "balafon":"balafon",
                  "grand piano": "piano", "upright piano": "upright_piano", "electric guitar": "electric",
                  "felt piano": "felt", "felt grand": "felt", "felt keys": "felt",
                  "muted grand": "felt", "soft felt piano": "felt",
                  "vibraphone": "vibes", "vibes": "vibes", "double bass": "bass_only",
                  "bass guitar": "bass_only", "acoustic bass": "bass_only", "upright bass": "bass_only"})


# ---------------------------------------------------------------- availability
def instruments_dir():
    from ..paths import app_dir
    return app_dir("Instruments", local=True, make=False)


def bundled_instruments_dir():
    """Instruments shipped inside the standalone exe (so a friend's PC gets real instruments too)."""
    if getattr(sys, "frozen", False):
        return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "instruments")
    return None


def soundfont_path():
    """The user's own Instruments folder wins; the copy bundled with the exe is the fallback."""
    for d in (instruments_dir(), bundled_instruments_dir()):
        if not d:
            continue
        for name in ("MuseScore_General.sf3", "MuseScore_General.sf2"):
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.lower().endswith((".sf2", ".sf3")):
                    return os.path.join(d, f)
    return None


_VST_PATHS = {}


def _vst_path(name):
    """The 64-bit binary inside <name>.vst3 in any plugin folder (cached; no folder walking)."""
    if name in _VST_PATHS:
        return _VST_PATHS[name]
    from .. import paths as _paths
    dirs = [_paths.user_vst3_dir()]
    try:
        from .. import plugins as PL
        dirs = list(PL.plugin_dirs()) + dirs
    except Exception:
        pass
    found = None
    for d in dirs:
        b = os.path.join(d, name + ".vst3")
        inner = os.path.join(b, "Contents", "x86_64-win", name + ".vst3")
        if os.path.isfile(inner):
            found = inner
            break
        if os.path.isfile(b):
            found = b
            break
    _VST_PATHS[name] = found
    return found


def have_soundfont():
    try:
        import tinysoundfont  # noqa: F401
    except Exception:
        return False
    return soundfont_path() is not None


def _gm_preset(sound_id):
    """Only canonical GM IDs can use the shared bank."""
    fields = sound_id.split(":")
    if len(fields) == 3 and fields[0] == "sf" and fields[1] == "0" and fields[2] in GM_PROGRAMS:
        return int(fields[2])


GM_PROGRAMS = frozenset(map(str, range(128)))


def available(sound_id):
    eng = sound_id.split(":")[0]
    if eng == "live":
        return sound_id.partition(":")[2] in session.PATCHES and session.installed()
    if eng == "synth":
        return sound_id[6:] in SYNTH_NAMES
    if eng == "kit":
        k = sound_id.split(":")[1]
        if k in session.KITS:
            return session.kit_installed(k)
        return k in ("sib", "ref") or k in KIT_PRESET and (gm_bank.installed() or have_soundfont())
    if eng == "sf":
        return _gm_preset(sound_id) is not None and gm_bank.installed() or have_soundfont()
    if portable_synths.can_play(sound_id):
        return True
    if eng == "dexed":
        return sound_id in SYNTH_PROGRAMS and _vst_path("Dexed") is not None and _pedalboard()
    if eng == "surge":
        return sound_id in SYNTH_PROGRAMS and _vst_path("Surge XT") is not None and _pedalboard()
    return False


def _pedalboard():
    try:
        import pedalboard  # noqa: F401
        return True
    except Exception:
        return False


def bass_sound(kind):
    preferred = BASS_SOUNDS.get(kind, "synth:sub")
    if available(preferred):
        return preferred
    return "synth:finger" if kind == "upright" else "synth:round"


def portable_sound(sound_id, part):
    """Preserve a playable ID. Substitute only for missing or user-supplied banks."""
    if portable_synths.can_play(sound_id):
        return sound_id
    if gm_bank.installed() and (_gm_preset(sound_id) is not None or
                                sound_id.startswith("kit:") and sound_id[4:] in KIT_PRESET):
        return sound_id
    if sound_id.startswith("live:"):
        name = sound_id.partition(":")[2]
        if name in session.PATCHES:
            return sound_id if available(sound_id) else "synth:" + session.PATCHES[name][3]
    if sound_id.startswith("kit:") and sound_id[4:] in session.KITS:
        return "kit:" + session.playback_kit(sound_id[4:])
    if sound_id.startswith("synth:") and available(sound_id) or sound_id in ("kit:sib", "kit:ref"):
        return sound_id
    if part == "drums":
        return "kit:sib"
    if part == "bass":
        return "synth:finger" if sound_id == "sf:0:32" else "synth:round"
    for choices in ROLE_SOUNDS.values():
        if sound_id in choices:
            return next((s for s in choices if s.startswith("synth:")), "synth:pad")
    return "synth:pad" if part == "chords" else "synth:piano"


def portable_role(role):
    """Give a named session player an equivalent role when using a portable bank."""
    if not role or role in ROLE_SOUNDS:
        return role
    if role in ("stage73", "fmkeys", "clavi", "pianet", "wurli"):
        return "rhodes"
    if role in ("cp80", "drawbar", "mando"):
        return {"cp80": "piano", "drawbar": "organ", "mando": "pluck"}[role]
    if role in ("steelgtr", "electric", "nylon", "twang", "jazzgtr", "bridgegtr"):
        return "guitar"
    if role in ("felt", "upright_piano", "c5grand"):
        return "piano"
    if role in ("chimes", "handpan"):
        return "bells"
    recorded = session.ROLE.get(role)
    if recorded in session.PATCHES:
        return "synth:" + session.PATCHES[recorded][3]
    return role


def resolve(role, rng=None, avoid=()):
    """Best available sound for a role ('bells', 'pad', …) or a sound id."""
    if ":" in role:
        return role if available(role) else "synth:pad"
    opts = [s for s in ROLE_SOUNDS.get(role, []) if available(s) and s not in avoid]
    if not opts:
        return {"pluck": "synth:pluck", "whine": "synth:whine", "synth": "synth:lead",
                "cowbell": "synth:cowbell", "bells": "synth:bell", "piano": "synth:piano",
                "rhodes": "synth:epiano", "arp": "synth:arp", "rage": "synth:rage",
                "choir": "synth:choir"}.get(role, "synth:pad")
    if rng is not None and len(opts) > 1 and rng.random() < 0.35:
        return rng.choice(opts[:3])
    return opts[0]


def label(sound_id):
    eng, _, rest = sound_id.partition(":")
    if eng == "live" and rest in session.PATCHES:
        return session.PATCHES[rest][0]
    if eng == "sf":
        b, p = (int(v) for v in rest.split(":"))
        if name := gm_bank.preset_name(b, p):
            return "GM · " + name
        try:
            nm = SoundFontBank.get().preset_name(b, p) if SoundFontBank.loaded() else None
        except Exception:
            nm = None
        return f"{nm or GM_NAMES.get(p, f'Preset {p}')}"
    if eng == "dexed":
        i = int(rest)
        return f"SIB FM · {DEXED_NAMES[i] if 0 <= i < len(DEXED_NAMES) else i}"
    if eng == "surge":
        return SURGE_RECIPES.get(rest, (rest,))[0]
    if eng == "synth":
        return SYNTH_NAMES.get(rest, rest)
    if eng == "kit":
        return KITS.get(rest, rest)
    return sound_id


GM_NAMES = {0: "Grand Piano", 1: "Bright Piano", 4: "Rhodes (Tine EP)", 5: "FM Electric Piano", 8: "Celesta",
            9: "Glockenspiel", 10: "Music Box", 11: "Vibraphone", 12: "Marimba", 14: "Tubular Bells",
            16: "Drawbar Organ", 19: "Church Organ", 24: "Nylon Guitar", 25: "Steel Guitar", 26: "Jazz Guitar",
            27: "Clean Guitar", 32: "Upright Bass", 33: "Finger Bass", 38: "Synth Bass", 40: "Violin",
            45: "Pizzicato Strings", 46: "Harp", 48: "Strings", 49: "Slow Strings", 50: "Synth Strings",
            52: "Choir Aahs", 53: "Voice Oohs", 54: "Synth Voice", 56: "Trumpet", 61: "Brass Section",
            65: "Alto Sax", 66: "Tenor Sax", 73: "Flute", 75: "Pan Flute", 79: "Ocarina", 80: "Square Lead",
            81: "Saw Lead", 89: "Warm Pad", 90: "Polysynth Pad", 91: "Choir Pad", 94: "Halo Pad",
            98: "Crystal", 99: "Atmosphere", 104: "Sitar", 108: "Kalimba", 110: "Fiddle"}


def catalog(kind="melodic"):
    """[(sound_id, label)] for the UI pickers."""
    if kind == "drums":
        return [(f"kit:{k}", v) for k, v in KITS.items() if available(f"kit:{k}")]
    if kind == "bass":
        ids = ["synth:808", "synth:sub", "synth:finger", "synth:round", "surge:bass", "dexed:14", "dexed:15"]
        ids += [f"sf:0:{p}" for p in range(32, 40)]
        ids = ["live:" + name for name in session.BASSES] + ids
        return [(i, label(i)) for i in ids if available(i)]
    return [item for _, group in catalog_grouped(kind) for item in group]


def catalog_grouped(kind="melodic"):
    """[(group_title, [(sound_id, label), ...])] for categorized UI sound menus."""
    if kind in ("drums", "bass"):
        return [("Available Sounds", catalog(kind))]
    groups = [
        ("Recorded instruments", ["live:" + k for k in session.PATCHES if k not in session.BASSES]),
        ("SIB Studio Synths", [
            f"synth:{k}" for k in (*synth_palette.PATCHES, "piano", "epiano", "bell", "arp", "rage", "choir",
                                   "pad", "pluck", "nylon", "lead", "whine", "cowbell")
        ]),
        ("Surge XT · recorded", [f"surge:{k}" for k in SURGE_RECIPES if k != "bass"]),
        ("SIB FM Synths", [f"dexed:{i}" for i in range(len(DEXED_NAMES))]),
    ]
    if gm_bank.installed() or have_soundfont():
        groups += [
            ("Pianos, Keys & Bells", [f"sf:0:{p}" for p in range(24)]),
            ("Guitars, Harp & Plucks", [f"sf:0:{p}" for p in [*range(24, 32), 45, 46, *range(104,109)]]),
            ("Strings & Choir", [f"sf:0:{p}" for p in [*range(40, 45), *range(48, 56), 110]]),
            ("Winds & Brass", [f"sf:0:{p}" for p in [*range(56, 80), 109, 111]]),
            ("Pads & Leads", [f"sf:0:{p}" for p in range(80, 104)]),
            ("Bass", [f"sf:0:{p}" for p in range(32, 40)]),
            ("Percussion & Effects", [f"sf:0:{p}" for p in [47, *range(112,128)]]),
        ]
    out = []
    seen = set()
    for gname, ids in groups:
        items = []
        for sid in ids:
            if sid not in seen and available(sid):
                seen.add(sid)
                items.append((sid, label(sid)))
        if items:
            out.append((gname, items))
    return out


def audition_sound(sound_id, sr=44100, root=60, samples=None):
    """Render a quick ~1.0s studio preview phrase for the UI '🔊' audition button."""
    if sound_id.startswith("kit:"):
        kit = sound_id.split(":", 1)[1]
        evs = [(0, "kick", 116), (2, "hat", 84), (4, "snare", 112), (6, "hat", 78),
               (8, "kick", 110), (10, "openhat", 82), (12, "clap", 110), (14, "hat", 90)]
        stems = render_drums(kit, evs, 0.11, 1.0, sr, samples=samples, studio_bank=True)
        n = max((len(a) for a in stems.values()), default=int(sr))
        mix = np.zeros((n, 2), np.float32)
        for v, a in stems.items():
            mix[:len(a)] += a * (0.45 if v in ("hat", "openhat") else 0.8)
        m = float(np.abs(mix).max())
        # Include the clap on beat four and let the open hat close.
        return (mix * (0.85 / m) if m > 1e-6 else mix)[:int(1.76 * sr)]
    if (sound_id in ("live:bass", "live:upright", "live:softbass", "live:pickbass", "synth:808", "synth:sub", "synth:finger",
                     "synth:round", "surge:bass", "dexed:14", "dexed:15") or _gm_preset(sound_id) in range(32, 40)):
        base = 36 + (root % 12)
        notes = [(0, 4, base, 112, base + 12), (4, 4, base + 3, 100, None)]
        a = render_notes(sound_id, notes, 0.12, 1.05, sr)
    elif sound_id == "live:pedalsteel":
        from . import pedal_steel
        a = render_notes(sound_id, pedal_steel.audition(60+root%12), .12, 1.15, sr, expressive=True)
    else:
        base = 60 + (root % 12)
        notes = [(0, 6, base, 92), (1, 5, base + 3, 86), (2, 4, base + 7, 90), (4, 4, base + 10, 84)]
        a = render_notes(sound_id, notes, 0.12, 1.1, sr)
    m = float(np.abs(a).max())
    return (a * (0.8 / m) if m > 1e-6 else a)[:int(1.25 * sr)]


# ---------------------------------------------------------------- SoundFont engine
class SoundFontBank:
    _inst = None
    _lock = threading.Lock()

    def __init__(self, path):
        import tinysoundfont as tsf
        self.path = path
        self.synth = tsf.Synth(samplerate=SF_RATE, gain=-3)
        self.sfid = self.synth.sfload(path)
        self.lock = threading.RLock()

    @classmethod
    def loaded(cls):
        return cls._inst is not None

    @classmethod
    def get(cls):
        with cls._lock:
            if cls._inst is None:
                p = soundfont_path()
                if not p:
                    raise RuntimeError("No SoundFont installed")
                cls._inst = SoundFontBank(sf_cache.ensure(p))
            return cls._inst

    def preset_name(self, bank, preset):
        return self.synth.sfpreset_name(self.sfid, bank, preset)

    def render(self, events, total_s, bank=0, preset=0, drums=False, tail_s=2.5):
        """events: [(time_s, midi, velocity, dur_s)] -> stereo float32 at SF_RATE."""
        s = self.synth
        ev = []
        releases = {}
        if drums:
            events = sorted(events, key=lambda row: row[0])
        for t, m, v, d in events:
            if drums:
                # TinySoundFont releases a key, not an individual voice. End
                # an earlier strike *at* the retrigger, before the new note-on.
                # Otherwise its pending note-off can silence a whole roll.
                prev = releases.get(m)
                if prev is not None and ev[prev][0] > t:
                    ev[prev] = (max(0., t), 0, int(m), 0)
                releases[m] = len(ev)+1
            ev.append((max(0.0, t), 1, int(m), int(max(1, min(127, v)))))
            ev.append((max(0.0, t + max(0.02, d)), 0, int(m), 0))
        ev.sort(key=lambda e: (e[0], e[1]))
        n_total = int((total_s + tail_s) * SF_RATE)
        out = np.zeros((n_total, 2), np.float32)
        with self.lock:
            s.notes_off()
            s.sounds_off()
            ch = 9 if drums else 0
            s.program_select(ch, self.sfid, bank, preset, drums)
            pos = 0
            for t, on, m, v in ev:
                i = min(n_total, int(t * SF_RATE))
                if i > pos:
                    out[pos:i] = np.frombuffer(s.generate(i - pos), np.float32).reshape(-1, 2)
                    pos = i
                if on:
                    s.noteon(ch, m, v)
                else:
                    s.noteoff(ch, m)
            if pos < n_total:
                s.notes_off()
                out[pos:] = np.frombuffer(n_total_bytes := s.generate(n_total - pos), np.float32).reshape(-1, 2)
            s.sounds_off()
        return out


def soundfont_ready():
    """True when the first beat won't have to unpack the instruments first."""
    p = soundfont_path()
    return bool(p) and (SoundFontBank.loaded() or not sf_cache.is_compressed(p) or bool(sf_cache.cached(p)))


def warm_up_soundfont():
    if have_soundfont():
        p = soundfont_path()
        if p:
            sf_cache.warm_up_in_background(p)


preload_soundfont = warm_up_soundfont   # older name


def _safe(fn):
    try:
        fn()
    except Exception:
        pass


# ---------------------------------------------------------------- VST engine
from ..native_quiet import quiet_native_stdout

_VST = {}
_VST_LOCK = threading.RLock()


def _vst(name):
    with _VST_LOCK:
        if name not in _VST:
            from pedalboard import load_plugin
            p = _vst_path(name)
            if not p:
                raise RuntimeError(f"{name} is not installed")
            with quiet_native_stdout():
                _VST[name] = load_plugin(p)
        return _VST[name]


def _set_param(pl, key, target):
    """Set a plugin knob to the valid value nearest `target` (numbers in Hz/ms/s/% or exact strings)."""
    prm = pl.parameters.get(key)
    if prm is None:
        return
    try:
        vals = list(getattr(prm, "valid_values", []) or [])
        if isinstance(target, str):
            if target in vals:
                setattr(pl, key, target)
            return
        if vals and isinstance(vals[0], str):
            def num(sv):
                sv = sv.strip()
                try:
                    v = float(sv.split()[0].replace("%", ""))
                except ValueError:
                    return None
                if sv.endswith(" ms"):
                    v /= 1000.0
                if "%" in sv:
                    v /= 100.0
                return v
            cands = [(abs(num(v) - target), v) for v in vals if num(v) is not None]
            if cands:
                setattr(pl, key, min(cands)[1])
            else:
                prm.raw_value = float(max(0.0, min(1.0, target)))
        elif vals:
            setattr(pl, key, min(vals, key=lambda v: abs(float(v) - target)))
        else:
            prm.raw_value = float(max(0.0, min(1.0, target)))
    except Exception:
        try:
            prm.raw_value = float(max(0.0, min(1.0, target)))
        except Exception:
            pass


def render_vst(name, events, total_s, sr, program=None, recipe=None, tail_s=2.5):
    with _VST_LOCK:
        pl = _vst(name)
        if name == "Surge XT":
            # Reset every recipe-controlled parameter first so Mono/Filter EG state never leaks between stems!
            merged = dict(SURGE_DEFAULTS)
            if recipe:
                merged.update(recipe)
            for k, v in merged.items():
                _set_param(pl, k, v)
        elif recipe:
            for k, v in recipe.items():
                _set_param(pl, k, v)
        msgs = []
        if program is not None:
            msgs.append((bytes([0xC0, int(program) & 0x7F]), 0.0))
        for t, m, v, d in events:
            msgs.append((bytes([0x90, int(m) & 0x7F, int(max(1, min(127, v)))]), 0.02 + max(0.0, t)))
            msgs.append((bytes([0x80, int(m) & 0x7F, 0]), 0.02 + max(0.0, t + max(0.03, d))))
        msgs.sort(key=lambda x: x[1])
        with quiet_native_stdout():
            a = pl(msgs, duration=total_s + tail_s + 0.02, sample_rate=sr, num_channels=2, reset=True)
    a = np.asarray(a, np.float32).T[int(0.02 * sr):]
    return a


# ---------------------------------------------------------------- built-in synths
def _adsr(n, sr, a, d, s, r, length):
    t = np.arange(n) / sr
    env = np.where(t < a, t / max(a, 1e-4), s + (1 - s) * np.exp(-(t - a) / max(d, 1e-4)))
    rel = np.clip(1 - (t - length) / max(r, 1e-4), 0, 1)
    return env * np.where(t > length, rel, 1.0)


def _polyblep_saw(phase, dt):
    """Bandlimited PolyBLEP sawtooth in [-1, 1] eliminating digital aliasing hiss on high notes."""
    dt = max(1e-6, min(0.49, float(dt)))
    y = 2.0 * phase - 1.0
    m1 = phase < dt
    if np.any(m1):
        t1 = phase[m1] / dt
        y[m1] -= t1 + t1 - t1 * t1 - 1.0
    m2 = phase > (1.0 - dt)
    if np.any(m2):
        t2 = (phase[m2] - 1.0) / dt
        y[m2] -= t2 * t2 + t2 + t2 + 1.0
    return y


@dsp.jit_loop
def _karplus_strong_loop(init_buf, n, delay_int, frac, damp, lp_mix):
    """Fast JIT-compiled fractional-delay Karplus-Strong plucked string."""
    buf_len = len(init_buf)
    buf = init_buf.copy()
    out = np.empty(n, np.float32)
    w_idx = 0
    prev_s = 0.0
    for i in range(n):
        r0 = (w_idx - delay_int) % buf_len
        r1 = (r0 - 1) % buf_len
        delayed = (1.0 - frac) * buf[r0] + frac * buf[r1]
        out[i] = delayed
        filt = ((1.0 - lp_mix) * delayed + lp_mix * prev_s) * damp
        prev_s = delayed
        buf[w_idx] = filt
        w_idx = (w_idx + 1) % buf_len
    return out


def synth_note_stereo(name, midi, length_s, vel, sr, glide_to=None, drive=None, seed=0, *, glide_mode="auto"):
    """Render a stereo (n, 2) float32 note with bandlimited oscillators, stereo unison & velocity timbre."""
    f = 440.0 * 2 ** ((midi - 69) / 12.0)
    vel_norm = float(np.clip(vel / 127.0, 0.05, 1.0))
    amp = vel_norm ** 1.3
    if name in synth_palette.PATCHES:
        return synth_palette.note(name, midi, length_s, vel_norm, sr, seed, glide_to)
    if name == "808":
        m = D.synth_808(midi, length_s, sr, glide_to, drive=0.35 if drive is None else float(drive),
                        glide_mode=glide_mode) * amp
        return np.stack([m, m], 1).astype(np.float32)
    if name == "sub":
        m = D.synth_808(midi, length_s, sr, glide_to, drive=0.05 if drive is None else float(drive) * 0.3) * amp
        return np.stack([m, m], 1).astype(np.float32)
    if name == "cowbell":
        x = D.synth_hit("cowbell", sr, vel=vel)
        ratio = f / 540.0
        idx = np.arange(0, len(x) - 1, ratio)
        m = np.interp(idx, np.arange(len(x)), x).astype(np.float32) * amp
        return np.stack([m, m], 1)

    rel = {"pad": 0.8, "choir": 0.75, "piano": 0.45, "epiano": 0.4, "bell": 0.9,
           "arp": 0.25, "rage": 0.22, "pluck": 0.2, "lead": 0.15, "whine": 0.2}.get(name, 0.3)
    n = max(16, int(sr * (length_s + rel + 0.05)))
    t = np.arange(n) / sr

    if name in ("finger", "round", "nylon"):
        # Plucked harmonics decay at different rates. A short filtered attack gives the
        # finger and nylon patches definition without doubling the sub in stereo.
        guitar = name == "nylon"
        warm = name == "round"
        w = 2 * np.pi * f * (t + (.00008 if guitar else .0004) * (1 - np.exp(-t * 50)))
        weights = ((1., .31, .09, .035) if warm else
                   (1., .68, .37, .15, .045, .14, .12, .075, .04) if guitar else
                   (1., .57, .26, .19, .11, .038, .07))
        y = np.zeros(n)
        for k, level in enumerate(weights, 1):
            if k * f < .44 * sr:
                fall = (1.25 if guitar else .42 if warm else .84) * k ** 1.22
                y += level * np.sin(k * w * (1 + .000035 * (k*k-1))) * np.exp(-fall * t) * vel_norm ** (.19 * (k-1))
        if not warm:
            noise = np.random.default_rng(seed + int(midi)).standard_normal(n)
            y += D._bp(noise, sr, 650, 5100) * .22 * vel_norm * np.exp(-t * 90)
        env = _adsr(n, sr, .0035 if warm else .0014, .15, .8, .16 if guitar else .06, length_s)
        dry = np.tanh(y * .92) * amp * env
        side = .055 * np.sin(w * 2.003) * np.exp(-3.5 * t) * amp * env if guitar else 0
        return np.stack([dry + side, dry - side], 1).astype(np.float32)

    if name == "pluck":
        # Accurate fractional-delay Karplus-Strong string compensated for lowpass filter group delay
        lp_mix = float(np.clip(0.38 - 0.20 * vel_norm, 0.12, 0.42))
        exact_period = max(2.5, (sr / max(f, 25.0)) - lp_mix)
        d_int = max(2, int(exact_period))
        frac = float(exact_period - d_int)
        damp = float(np.clip(0.9965 ** (261.63 / max(f, 40.0)), 0.986, 0.9992))
        buf_len = d_int + 4
        init_buf = np.random.default_rng(int(midi) + int(seed) * 13).uniform(-1.0, 1.0, buf_len).astype(np.float64)
        y = _karplus_strong_loop(init_buf, n, d_int, frac, damp, lp_mix)
        env = _adsr(n, sr, 0.001, 0.32, 0.0, rel, length_s) * amp
        m = (y * env).astype(np.float32)
        # Subtle stereo body double (0.6 ms Haas offset on side)
        d_samp = max(1, int(0.0006 * sr))
        r_ch = np.pad(m[:-d_samp], (d_samp, 0)) if len(m) > d_samp else m
        return np.stack([m, 0.85 * m + 0.15 * r_ch], 1).astype(np.float32)

    if name == "bell":
        fm_idx = (1.6 + 1.6 * vel_norm) * np.exp(-t * 6.5)
        mod = np.sin(2 * np.pi * min(f * 2.756, sr * 0.44) * t) * fm_idx
        y_l = np.sin(2 * np.pi * f * t + mod) + 0.35 * np.sin(2 * np.pi * min(f * 2.0, sr * 0.45) * t) * np.exp(-t * 4.5)
        y_r = np.sin(2 * np.pi * f * 1.0012 * t + mod * 0.96 + 0.25) + 0.35 * np.sin(2 * np.pi * min(f * 2.002, sr * 0.45) * t) * np.exp(-t * 4.5)
        env = (_adsr(n, sr, 0.002, 0.55, 0.12, rel, length_s) * amp * 0.58).astype(np.float32)
        return np.stack([y_l.astype(np.float32) * env, y_r.astype(np.float32) * env], 1)

    if name == "arp":
        mod = np.sin(2 * np.pi * min(f * 2.0, sr * 0.45) * t) * ((1.1 + 1.1 * vel_norm) * np.exp(-t * 14.0))
        saw_l = _polyblep_saw((t * f) % 1.0, f / sr)
        saw_r = _polyblep_saw((t * f * 1.003 + 0.2) % 1.0, (f * 1.003) / sr)
        y_l = np.sin(2 * np.pi * f * t + mod) + 0.25 * saw_l * np.exp(-t * 10.0)
        y_r = np.sin(2 * np.pi * f * 1.001 * t + mod) + 0.25 * saw_r * np.exp(-t * 10.0)
        cut = min(3000 + 2400 * vel_norm, sr / 2 - 100)
        sos = signal.butter(2, cut, fs=sr, output="sos")
        st = signal.sosfilt(sos, np.stack([y_l, y_r], 1), axis=0)
        env = (_adsr(n, sr, 0.001, 0.22, 0.05, rel, length_s) * amp * 0.65)[:, None]
        return (st * env).astype(np.float32)

    if name == "piano":
        # Detuned string pair with stiff-string partials and a velocity-dependent hammer.
        w = 2 * np.pi * f * t
        y = .57 * np.sin(w) + .43 * np.sin(w * 1.00115)
        y *= np.exp(-t * (1.05 + .0008 * f))
        for k, amp_k in enumerate((.49, .29, .18, .12, .085, .065, .04, .02), 2):
            if k * f < .44 * sr:
                y += (amp_k * vel_norm ** (.25 * (k - 1)) *
                      np.sin(k * w * np.sqrt(1. + .00014 * k*k)) * np.exp(-t * k * 1.24))
        felt = np.random.default_rng(1000 + int(midi)).standard_normal(n)
        y += D._bp(felt, sr, 420, 3200) * .28 * vel_norm * np.exp(-t * 87)
        sos = signal.butter(2, min(1400 + 2800 * vel_norm, sr / 2 - 100), fs=sr, output="sos")
        y = signal.sosfilt(sos, y)
        m = (y * _adsr(n, sr, 0.003, 0.65, 0.22, rel, length_s) * amp * 0.65).astype(np.float32)
        pan = float(np.clip((midi - 60) / 48.0 * 0.25, -0.3, 0.3))
        gl, gr = dsp.pan_gains(pan)
        return np.stack([m * gl, m * gr], 1).astype(np.float32)

    if name == "epiano":
        w = 2 * np.pi * f * t
        tine = np.sin(2 * np.pi * min(f * 7.0, sr * 0.45) * t) * (0.15 + 0.16 * vel_norm) * np.exp(-t * 16.0)
        y = np.sin(w + (0.35 + 0.25 * vel_norm) * np.sin(2 * w) * np.exp(-t * 5.0)) + 0.22 * np.sin(2 * w) * np.exp(-t * 3.0) + tine
        env = _adsr(n, sr, 0.004, 0.7, 0.35, rel, length_s) * amp * 0.62
        # Stereo Rhodes auto-panning tremolo
        trem_l = 1.0 - 0.14 * (0.5 + 0.5 * np.sin(2 * np.pi * 4.2 * t))
        trem_r = 1.0 - 0.14 * (0.5 + 0.5 * np.cos(2 * np.pi * 4.2 * t))
        return np.stack([(y * trem_l * env).astype(np.float32), (y * trem_r * env).astype(np.float32)], 1)

    if name == "choir":
        st = np.zeros((n, 2), np.float64)
        pans = (-0.75, -0.38, 0.0, 0.38, 0.75)
        for k, pan in enumerate(pans):
            det = 1.0 + (k - 2) * 0.0055
            fk = f * det
            ph = (t * fk + k * 0.23) % 1.0
            v_wave = _polyblep_saw(ph, fk / sr)
            gl, gr = dsp.pan_gains(pan)
            st[:, 0] += v_wave * gl
            st[:, 1] += v_wave * gr
        st /= 3.2
        f1 = signal.sosfilt(signal.butter(2, [min(320, sr / 2 - 200), min(720, sr / 2 - 100)], "band", fs=sr, output="sos"), st, axis=0)
        f2 = signal.sosfilt(signal.butter(2, [min(950, sr / 2 - 200), min(1650 + 250 * vel_norm, sr / 2 - 100)], "band", fs=sr, output="sos"), st, axis=0)
        st = 0.75 * f1 + 0.45 * f2
        env = (_adsr(n, sr, 0.26, 0.6, 0.85, rel, length_s) * amp * 1.35)[:, None]
        return (st * env).astype(np.float32)

    if name == "rage":
        st = np.zeros((n, 2), np.float64)
        pans = np.linspace(-0.85, 0.85, 7)
        for k, pan in enumerate(pans):
            det = 1.0 + (k - 3) * 0.0085
            fk = f * det
            ph = (t * fk + k * 0.19) % 1.0
            v_wave = _polyblep_saw(ph, fk / sr)
            gl, gr = dsp.pan_gains(float(pan))
            st[:, 0] += v_wave * gl
            st[:, 1] += v_wave * gr
        st /= 4.2
        sub = (0.24 * np.sin(2 * np.pi * f * 0.5 * t))[:, None]
        st = st + sub
        cut = min(3800 + 2800 * vel_norm, sr / 2 - 100)
        sos = signal.butter(2, cut, fs=sr, output="sos")
        st = np.tanh(signal.sosfilt(sos, st, axis=0) * 1.45)
        env = (_adsr(n, sr, 0.004, 0.35, 0.78, rel, length_s) * amp * 0.62)[:, None]
        return (st * env).astype(np.float32)

    if name == "whine":
        vib = 1.0 + 0.006 * np.sin(2 * np.pi * 5.5 * t) * np.clip(t / 0.3, 0, 1)
        ph = 2 * np.pi * np.cumsum(f * vib) / sr
        y = np.sin(ph) + 0.2 * np.sin(2 * ph)
        m = (y * _adsr(n, sr, 0.03, 0.3, 0.85, rel, length_s) * amp * 0.6).astype(np.float32)
        return np.stack([m, m], 1)

    # Bandlimited stereo unison saw pad / lead
    voices = 5 if name == "pad" else 3
    pans = np.linspace(-0.78, 0.78, voices) if name == "pad" else np.linspace(-0.35, 0.35, voices)
    st = np.zeros((n, 2), np.float64)
    for k, pan in enumerate(pans):
        det = 1.0 + (k - voices // 2) * (0.006 if name == "pad" else 0.004)
        fk = f * det
        ph = (t * fk + k * 0.37) % 1.0
        v_wave = _polyblep_saw(ph, fk / sr)
        gl, gr = dsp.pan_gains(float(pan))
        st[:, 0] += v_wave * gl
        st[:, 1] += v_wave * gr
    st /= max(1.0, voices * 0.65)
    cut = (1300 + 800 * vel_norm) if name == "pad" else (3200 + 2000 * vel_norm)
    sos = signal.butter(2, min(cut, sr / 2 - 100), fs=sr, output="sos")
    st = signal.sosfilt(sos, st, axis=0)
    a_att = 0.38 if name == "pad" else 0.005
    env = (_adsr(n, sr, a_att, 0.6, 0.8, rel, length_s) * amp * 0.7)[:, None]
    return (st * env).astype(np.float32)


def synth_note(name, midi, length_s, vel, sr, glide_to=None, drive=None):
    """1D mono float32 note wrapper (kept backward compatible for callers & tests)."""
    st = synth_note_stereo(name, midi, length_s, vel, sr, glide_to=glide_to, drive=drive)
    return st.mean(axis=1).astype(np.float32)


def _choke_monophonic(buf, start_idx, prev_end, sr):
    """Apply a click-free 3 ms raised-cosine choke to any active monophonic 808/sub voice at `start_idx`."""
    if start_idx >= prev_end or start_idx >= len(buf):
        return
    fade = min(prev_end - start_idx, max(4, int(0.003 * sr)))
    if fade > 0:
        curve = (0.5 + 0.5 * np.cos(np.linspace(0.0, np.pi, fade, dtype=np.float32)))
        if buf.ndim == 2:
            buf[start_idx:start_idx + fade] *= curve[:, None]
            buf[start_idx + fade:prev_end] = 0.0
        else:
            buf[start_idx:start_idx + fade] *= curve
            buf[start_idx + fade:prev_end] = 0.0


# ---------------------------------------------------------------- one call for any sound
def render_notes(sound_id, notes, sec_per_step, total_s, sr, swing=0.0, progress=None, drive=None, expressive=False,
                 treatment=None, natural=False, *, align=False, section=False, history=(), offset=0, skip=(),
                 studio_bank=True, focused=False):
    """notes: (step, len_steps, midi, vel[, glide_midi]) -> stereo float32 (total_s + tail)."""
    eng, _, rest = sound_id.partition(":")
    # A pre-bank project on a workstation with its original plug-ins can
    # still use them. New sessions use the same named voices on all devices.
    local = studio_bank or sys.platform == "emscripten"
    use_gm = (eng == "sf" and _gm_preset(sound_id) is not None and gm_bank.installed()
              and (local or not have_soundfont()))
    use_fm = (portable_synths.can_play(sound_id) and
              (local or not (_vst_path("Dexed" if eng == "dexed" else "Surge XT") and _pedalboard())))
    ev = []
    origin = round(offset * sec_per_step * sr)
    # An attack written on one may start a few milliseconds before it. A
    # sampler can also truncate a fractional frame just before a rounded
    # region boundary. Play that small lead-in, then cut at the bar line.
    preroll = min(origin, round(.12*sr))
    for nt in notes:
        st, ln, m, v = nt[:4]
        t = D.apply_swing(st+offset, swing) * sec_per_step
        if origin:
            # Keep the fractional frame at the bar line. A sampler may
            # truncate the time while string players round to the nearest
            # frame; both must still land on the original sample.
            frame = max(0., t*sr - origin + preroll)
            t = frame / sr
            if int(t*sr) < int(frame):
                t = math.nextafter(t, math.inf)
        ev.append((t, m, v, ln * sec_per_step, nt[4] if len(nt) > 4 else None))
    ev.sort(key=lambda e: e[0])
    n_out = int((total_s + 2.5) * sr) + preroll
    if eng == "live" and rest in session.PATCHES:
        if session.installed():
            # The preceding notes advance alternate picking, dynamics and
            # round-robin choices only. They never reach the sample decoder.
            if history and ev:
                # A connected string phrase also needs the previous bow's
                # actual release, even when it fell before this audition.
                prior = [((D.apply_swing(n[0], swing)*sec_per_step + (preroll-origin)/sr)
                          if align == 3 else 0., n[2], n[3], n[1]*sec_per_step,
                          n[4] if len(n)>4 else None) for n in history]
                ev = prior + ev
            a = session.play(rest, ev, sr, n_out, expressive=expressive, natural=natural,
                             align=align, section=section, first=len(history) if ev else 0, skip=skip,
                             focused=focused)
            if rest == "bass" and (treatment or {}).get("bass_touch") == "finger":
                from . import director_low
                director_low.finger(a, ev, sr, len(history), skip)
            return a[preroll:]
        eng, rest = "synth", session.PATCHES[rest][3]
    if skip and eng in ("sf", "dexed", "surge"):
        ev = [note for i, note in enumerate(ev, len(history)) if i not in skip]
    if use_fm:
        return portable_synths.render(sound_id, ev, sr, n_out)[preroll:]
    if eng == "sf":
        b, p = (int(x) for x in rest.split(":"))
        played = [row[:4] for row in ev]
        if use_gm:
            a = gm_bank.render(played, total_s + preroll/sr, sr, b, p)
        else:
            a = SoundFontBank.get().render(played, total_s + preroll/sr, b, p)
            a = _resample(a, SF_RATE, sr)
    elif eng == "dexed":
        a = render_vst("Dexed", [row[:4] for row in ev], total_s + preroll/sr, sr, program=int(rest))
    elif eng == "surge":
        a = render_vst("Surge XT", [row[:4] for row in ev], total_s + preroll/sr, sr,
                       recipe=SURGE_RECIPES.get(rest, ("", {}))[1])
    else:
        out = np.zeros((n_out, 2), np.float32)
        mono = rest in ("808", "sub", "finger", "round") or (
            rest in ("silk", "vapor") and expressive and any(getattr(g, "mode", None) == "portamento" for *_, g in ev))
        prev_end = 0
        note_cache = {}
        variations = {} if rest in synth_palette.PATCHES else None
        if variations is not None:
            for _, _, m, *_ in history:
                variations[m] = (variations.get(m, 0)+1) % 3
        drv_key = None if drive is None else round(float(drive), 3)
        performed = (rest == "808" and (treatment or {}).get("bass_touch") in ("round", "punch", "automatic")
                     and treatment.get("enabled", True))
        if performed:
            from . import director_low
        for index, (t, m, v, d, g) in enumerate(ev, len(history)):
            i = int(max(0.0, t) * sr)
            if i >= n_out:
                continue
            v_q = int(max(1, min(127, round(v / 4.0) * 4)))
            take = 0
            if variations is not None:
                take = variations.get(m, 0)
                variations[m] = (take+1) % 3
            if index in skip:
                continue
            if performed:
                take = director_low.stroke(index)
            ck = (rest, int(m), round(float(d), 4), v_q, g, drv_key, take)
            y = note_cache.get(ck)
            if y is None:
                if performed:
                    y = director_low.render(m, d, v_q, sr, g, drive, treatment, take)
                elif treatment and rest=="808" and treatment.get("enabled", True):
                    y = texture.sub(m, d, v_q, sr, g, drive, treatment)
                elif treatment and rest == "808" and treatment.get("sub_profile"):
                    y = synth_note_stereo(rest, m, d, v_q, sr, g, drive=drive, glide_mode="performed")
                else:
                    y = synth_note_stereo(rest, m, d, v_q, sr, g, drive=drive, seed=take)
                    if rest == "lead" and align == session.recorded_tone.BRASS_DRIVE:
                        from . import director_horns
                        y = director_horns.drive(y, sr, v_q)
                    if rest == "tapekeys" and align == session.recorded_tone.BAND_TOUCH and session.installed():
                        from . import director_color
                        y = director_color.electric(y, m, sr, d, take, session._players(), session._wave)
                if len(note_cache) < (48 if performed else 256):
                    note_cache[ck] = y
            scale_v = (v / max(1.0, float(v_q))) ** 1.3
            if mono:
                _choke_monophonic(out, i, prev_end, sr)
            j = min(n_out, i + len(y))
            out[i:j] += y[: j - i] * scale_v
            if mono:
                prev_end = max(prev_end, j)
        a = out
    return _fit(a, n_out)[preroll:]


_ACCENTS = {
    # Stereo stage position and level for the extra kit pieces.
    "htom": (-.28,.73), "ltom": (.32,.76), "ride": (.32,.39), "pedal": (-.18,.44),
    "cabasa": (-.32,.40), "deadpluck": (0.,.39)
}


def _pitch_hat(x, semitones):
    """Slow only the closed cymbal, keeping its onset and total energy."""
    from fractions import Fraction
    # 295/221 and 442/295 keep the fifth and seventh semitones within
    # three hundredths of a cent without a song-length resampling pass.
    ratio = Fraction(2.**(-semitones/12)).limit_denominator(320)
    y = signal.resample_poly(x, ratio.numerator, ratio.denominator, axis=0)
    y *= float(ratio)**-.5
    return y.astype(np.float32, copy=False)


def render_drums(kit, events, sec_per_step, total_s, sr, swing=0.0, samples=None, variant=0, setup=None,
                 treatment=None, acoustic=False, *, window=None, country_feel=None, inside_kick=False,
                 hand_mic="written", hat_pitch="flat", pad=None, studio_bank=False, brush_touch=False,
                 hat_touch=0., director_kit=None, director_hand=None, director_stick=None):
    """events: (step, voice, vel). kit: sib | 808 | standard | … | ref (samples cut from a beat)."""
    if kit in session.KITS and session.installed():
        selected = session.playback_kit(kit)
        if selected != kit:
            director_stick = None
        kit = selected
    n_out = int((total_s + 2.5) * sr)
    stems = {}
    history = ()
    origin = 0
    clock = None
    shifts = {}
    pedal = {}
    if treatment and treatment.get("hat_pressure") and kit in session.KITS:
        from . import hi_hats
        events = list(events)
        played = D.swing_hits(events, swing)
        pedal = hi_hats.pedal_moves(played, sec_per_step, treatment["recorded_kit"], treatment["seed"])
    if hat_pitch != "flat" and kit != "ref":
        from . import hi_hats
        events = list(events)
        shifts = hi_hats.roll_pitches(events, swing, hat_pitch)
    # Under Layered hooks the verse retains the kit's original side stick
    # or spread snare. Find the pairs before narrowing to a pad or region.
    pairs = set()
    if hand_mic == "hooks":
        events = list(events)
        pairs = {t for t, v, _ in events if v == "snare"} & {t for t, v, _ in events if v == "clap"}
    palms = hand_mic in ("clap", "lift", "stack")
    played_pairs = {D.apply_swing(t, swing) for t in pairs}
    if pad is not None:
        # Swing the whole phrase before isolating a sequencer cell. Keep
        # two-step hand triplets straight, include later pedal closures, and
        # quantize each hit on the very same sample as in the full groove.
        events = sorted(events, key=lambda e: e[0])
        indices = [j for j, (t, v, _) in enumerate(events) if D._slot(t, v) == pad]
        if not indices:
            return {}
        history = events[:indices[0]]
        clock = D.swing_hits(events, swing)
        events = [clock[j] for j in indices]
        swing = 0.
        origin = int(min(t for t, _, _ in events) * sec_per_step * sr)
        last = int(max(t for t, _, _ in events) * sec_per_step * sr)
        # Here total_s is the release time after the final strike.
        n_out = last - origin + round(total_s*sr)
        total_s = n_out/sr
    elif window is not None:
        start, end = window
        # Quantize on the same absolute clock as the master. Rounding the
        # bar first can move a hi-hat one sample relative to the close mic.
        origin = round(start * sec_per_step * sr)
        events = sorted(events, key=lambda e: e[0])
        # A downbeat may lead its bar. Split history and both preview edges
        # by sequencer ownership, leaving the actual strike time for cropping.
        from bisect import bisect_left

        def boundary(step):
            if step % 16:
                return bisect_left(events, step, key=lambda row: row[0])
            return bisect_left(events, step // 16, key=lambda row: D._slot(row[0], row[1])[0])

        first, last = boundary(start), boundary(end)
        history = events[:first]
        if last < len(events) and events[last][0] < end and isinstance(swing, D._SwingV2):
            # Removing a pickup can turn the preceding strokes into a triplet.
            # Resolve their timing with the pickup present, then omit its audio.
            events = D.swing_hits(events, swing)
            swing = 0.
        events = events[first:last]
    if kit in KIT_PRESET and (gm_bank.installed() or have_soundfont()):
        local = gm_bank.installed() and (studio_bank or sys.platform == "emscripten" or not have_soundfont())
        preroll = min(max(origin, 0), round(.12*sr))

        def perform(rows, duration, tail=2.5):
            if local:
                return gm_bank.render(rows, duration, sr, 128, KIT_PRESET[kit], drums=True, tail_s=tail)
            wave = SoundFontBank.get().render(rows, duration, 128, KIT_PRESET[kit], drums=True, tail_s=tail)
            return _resample(wave, SF_RATE, sr)

        by_voice = {}
        rolls = []
        for st, v, vel in D.swing_hits(events, swing):
            if v == "hat" and st in shifts:
                rolls.append((int(st * sec_per_step * sr) - origin, vel, shifts[st]))
                continue
            frame = max(0, int(st * sec_per_step * sr) - origin + preroll)
            t = math.nextafter(frame/sr, math.inf)
            by_voice.setdefault(v, []).append((t, GM_DRUM_NOTE.get(v, 38), vel, 0.2))
        for v, ev in by_voice.items():
            stems[v] = _fit(perform(ev, total_s + preroll/sr)[preroll:], n_out)
        if rolls:
            if "hat" not in stems:
                stems["hat"] = np.zeros((n_out,2), np.float32)
            cache = {}
            for i, vel, shift in rolls:
                if (vel, shift) not in cache:
                    shot = perform([(0., GM_DRUM_NOTE["hat"], vel, .2)], .25, .2)
                    cache[vel, shift] = _pitch_hat(shot, shift)
                x = cache[vel, shift]
                first, stop = max(i,0), min(n_out, i+len(x))
                if stop > first:
                    stems["hat"][first:stop] += x[first-i:stop-i]
        return stems

    sorted_ev = D.swing_hits(sorted(events, key=lambda e: e[0]), swing)
    live = kit in session.KITS and session.installed()
    # A shaker is played independently of the hat pedal.
    closed_hat_samples = sorted(
        int(st * sec_per_step * sr) - origin
        for st, v, _vel in (clock if clock is not None else sorted_ev)
        if v in ("hat","pedal") or (not live and v == "shaker")
    )
    hit_cache = {}
    rr_counts = {}
    for step, voice, velocity in history:
        rr_counts[voice] = rr_counts.get(voice, 0) % 4 + 1
        if live:
            session.kit_file(kit, voice, velocity, rr_counts, country_feel=country_feel,
                             brush_touch=brush_touch, inside_kick=inside_kick, handclap=palms or step in pairs)
    choke_fade = max(4, int(0.004 * sr))
    accents = None

    for st, v, vel in sorted_ev:
        t = st * sec_per_step
        i = int(t * sr) - origin
        if i >= n_out:
            continue
        rr = rr_counts.get(v, 0) % 4
        rr_counts[v] = rr + 1
        vel_b = int(max(30, min(127, round(vel / 20.0) * 20)))
        smp = (samples or {}).get(v) if kit == "ref" else None
        if live:
            smp = session.hit(kit, v, vel, sr, rr_counts, hit_cache, setup, country_feel=country_feel,
                              brush_touch=brush_touch, inside_kick=inside_kick, handclap=palms or st in played_pairs)
        if smp is not None:
            x = smp
        else:
            hk = (v, variant, vel_b, rr)
            x = hit_cache.get(hk)
            if x is None:
                x = D.synth_hit(v, sr, variant, vel=vel_b, rr=rr)
                hit_cache[hk] = x
        if treatment and kit!="ref":
            x = texture.hit(x, v, sr, treatment, rr, hit_cache, acoustic)
        if director_kit and kit != "ref":
            from .director_kit import strike
            x = strike(x, v, sr, rr, hit_cache, director_kit, sample=smp)
            if director_hand and live and smp is not None and v in ("clap", "rim", "snap", "snare"):
                from . import director_hands
                x = director_hands.play(x, sr, st, v, vel, rr, director_hand, hit_cache)
        if live and v == "hat" and st in pedal:
            wash = session.hat_release(kit, st, pedal[st], sr, hit_cache, setup)
            # The dry close mic and the electronic kit have very different
            # stick sounds before filtering. Keep that character in the mix.
            group = session.KITS[kit].hat
            x = texture.cymbal(x, wash, sr, pedal[st], hit_cache, group=group, original=smp)
        if live and v == "hat" and hat_touch and smp is not None:
            x = texture.hat_touch(x, sr, vel, st, hat_touch, hit_cache)
        if director_stick and live and v == "hat" and smp is not None:
            from . import director_hats
            x = director_hats.play(x, smp, sr, vel, st, director_stick, hit_cache)
        if v == "hat" and st in shifts:
            key = ("hat_pitch", id(x), shifts[st])
            if key not in hit_cache:
                hit_cache[key] = _pitch_hat(x, shifts[st])
            x = hit_cache[key]
        if live and kit == "wideclap" and v in ("clap", "snare"):
            shell = hand_mic in ("snare", "stack") or st in played_pairs
            if v == "clap" or vel >= 80 and not shell:
                x = session.clap_group(x, sr, rr, hit_cache, snare=v == "snare")
            else:
                # An explicit snare or a separate clap layer should not
                # double the very same pair of hands on both microphones.
                x = np.broadcast_to(x[:, None], (len(x), 2))
        if i < 0:
            # Preserve the attack phase when the first strike truncated to
            # the frame immediately before the rounded audition boundary.
            x = x[-i:]
            i = 0
        if v in _ACCENTS:
            # Mix sparse strokes at their own pan positions. No need for
            # a song-length buffer and filter pass for each tom or cymbal.
            if accents is None:
                accents = np.zeros((n_out,2),np.float32)
            pan, level = _ACCENTS[v]
            gain = level*(vel/127.)**1.14
            j = min(n_out,i+len(x))
            accents[i:j,0] += x[:j-i] * (gain*(1.-pan)**.5)
            accents[i:j,1] += x[:j-i] * (gain*(1.+pan)**.5)
            continue
        # setdefault would allocate an entire song for every hi-hat hit.
        if v not in stems:
            stems[v] = np.zeros((n_out, *x.shape[1:]), np.float32)
        j = min(n_out, i + len(x))
        seg = (x[: j - i] * (vel / 127.0) ** 1.15).copy()
        # Closed-to-Open Hat Choke: truncate openhat smoothly when next closed hat strikes
        if v == "openhat" and closed_hat_samples:
            import bisect
            idx_c = bisect.bisect_right(closed_hat_samples, i + int(0.005 * sr))
            if idx_c < len(closed_hat_samples):
                choke_at = closed_hat_samples[idx_c] - i
                if 0 < choke_at < len(seg):
                    f_len = min(choke_fade, len(seg) - choke_at)
                    seg[choke_at:choke_at + f_len] *= np.linspace(1.0, 0.0, f_len, dtype=np.float32)
                    seg[choke_at + f_len:] = 0.0
        stems[v][i:j] += seg
    result = {v: m if m.ndim == 2 else np.broadcast_to(m[:, None], (len(m), 2)) for v, m in stems.items()}
    if accents is not None:
        result["accents"] = accents
    return result


def _resample(a, sr_in, sr_out):
    if sr_in == sr_out:
        return a
    from math import gcd
    g = gcd(int(sr_in), int(sr_out))
    return signal.resample_poly(a, sr_out // g, sr_in // g, axis=0).astype(np.float32)


def _fit(a, n):
    a = np.asarray(a, np.float32)
    if a.ndim == 1:
        a = np.stack([a, a], 1)
    if len(a) >= n:
        return a[:n]
    return np.pad(a, ((0, n - len(a)), (0, 0)))
