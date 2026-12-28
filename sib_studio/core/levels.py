"""Experience levels (Beginner / Intermediate / Pro) and the simple "quick controls" that combine settings.

Every effect setting has a level (set in ``param_help.py``): 0 = everyone sees it, 1 = Intermediate and Pro,
2 = Pro only. In Beginner mode an effect shows its *quick controls* instead of the raw settings they drive.
For example, a compressor shows "Amount" (threshold and ratio together) and "Speed" (attack and release
together). The quick controls write real settings, so a chain made in Beginner mode opens unchanged in Pro.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

BEGINNER, INTERMEDIATE, PRO = 0, 1, 2
LEVELS = ["Beginner", "Intermediate", "Pro"]
LEVEL_TIPS = [
    "Only the controls you need. Similar settings are combined into simple knobs, and a few technical tools are hidden.",
    "The main settings of every effect, plus editing and processing tools.",
    "Every setting, effect, menu and panel.",
]


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _lerp(a, b, t):
    return a + (b - a) * t


def _inv(v, a, b):
    """Where v sits between a and b, as 0..1."""
    return _clamp((v - a) / (b - a), 0.0, 1.0) if b != a else 0.0


@dataclass
class Macro:
    key: str
    label: str
    tip: str
    covers: tuple                    # the real settings this control drives (hidden while it's shown)
    set: Callable                    # (params, value) -> {key: new value}
    get: Callable                    # (params) -> value shown
    kind: str = "float"              # float | choice
    min: float = 0.0
    max: float = 100.0
    step: float = 1.0
    unit: str = "%"
    choices: list | None = None
    default: object = 50.0


def _pct(key, label, tip, covers, lo_vals, hi_vals, read_key=None):
    """A 0-100% control that slides every covered setting together from its 'low' to its 'high' value."""
    rk = read_key or covers[0]

    def s(p, v):
        t = v / 100.0
        return {k: round(_lerp(lo_vals[k], hi_vals[k], t), 3) for k in covers}

    def g(p):
        return round(_inv(float(p.get(rk, lo_vals[rk])), lo_vals[rk], hi_vals[rk]) * 100.0)

    return Macro(key, label, tip, tuple(covers), s, g)


def _choice(key, label, tip, options, read_key, getter=None):
    """A pick-one control: each option sets several settings at once."""
    names = list(options)

    def s(p, v):
        return dict(options.get(v, options[names[0]]))

    def g(p):                       # the option whose main value is nearest the current one
        if getter is not None:
            return getter(p)
        cur = float(p.get(read_key, 0) or 0)
        return min(names, key=lambda n: abs(float(options[n][read_key]) - cur))

    covers = tuple(sorted({k for o in options.values() for k in o}))
    return Macro(key, label, tip, covers, s, g, kind="choice", choices=names, default=names[0], unit="")


# ------------------------------------------------------------------------------------------ quick controls
MACROS = {
    "compressor": [
        _pct("m_amount", "Amount",
             "How much the compressor evens out loud and quiet words. Turning it up makes the vocal steadier "
             "and more \"in your face\". Too much makes it flat and lifeless. 40–60% suits most rap vocals.",
             ("threshold_db", "ratio"), {"threshold_db": -8.0, "ratio": 1.5}, {"threshold_db": -38.0, "ratio": 8.0}),
        _choice("m_speed", "Speed",
                "How fast it reacts. Fast tames sharp peaks and suits quick rap flows. Medium works for most "
                "vocals. Slow is smooth and natural, good for singing and R&B.",
                {"Fast": {"attack_ms": 1.0, "release_ms": 40.0},
                 "Medium": {"attack_ms": 10.0, "release_ms": 80.0},
                 "Slow": {"attack_ms": 30.0, "release_ms": 250.0}}, "attack_ms"),
    ],
    "tube_comp": [
        _pct("m_amount", "Amount",
             "How much it smooths the vocal's level. Higher makes the voice sit steadier and fuller. "
             "Start around 40–50%.",
             ("threshold_db", "ratio"), {"threshold_db": -8.0, "ratio": 1.5}, {"threshold_db": -36.0, "ratio": 6.0}),
        _pct("m_warmth", "Warmth",
             "How hard the virtual tube is pushed. More adds a warm, thick grit, like old studio gear. "
             "A little (20–40%) is usually enough.",
             ("drive_db",), {"drive_db": 0.0}, {"drive_db": 18.0}),
    ],
    "reverb": [
        _pct("m_size", "Room size",
             "How big the space sounds, from a small booth to a big hall. Bigger rooms ring longer and push the "
             "vocal further back. Rap leads usually sound best small (20–40%). Hooks and singing can go bigger.",
             ("decay_s", "size", "predelay_ms"), {"decay_s": 0.4, "size": 0.2, "predelay_ms": 10.0},
             {"decay_s": 3.5, "size": 0.95, "predelay_ms": 60.0}),
        _pct("m_bright", "Brightness",
             "How bright or dark the echo sounds. Darker sits behind the vocal without fighting it. "
             "Brighter sounds more airy and modern.",
             ("damping", "high_cut"), {"damping": 0.85, "high_cut": 4000.0}, {"damping": 0.15, "high_cut": 14000.0},
             read_key="high_cut"),
    ],
    "delay": [
        _choice("m_timing", "Timing",
                "How far apart the echoes are, locked to the beat. 1/4 echoes once per beat, the classic rap "
                "delay. 1/8 is twice as fast and busier. Dotted (D) gives a bouncy, off-beat feel. Short slap "
                "is a quick 100 ms doubling echo that thickens the voice without sounding like an echo.",
                {"1/4 note": {"sync": True, "division": "1/4"}, "1/8 note": {"sync": True, "division": "1/8"},
                 "Dotted 1/8 (bouncy)": {"sync": True, "division": "1/8D"},
                 "1/2 note (slow)": {"sync": True, "division": "1/2"},
                 "Short slap": {"sync": False, "time_ms": 100.0}}, "division",
                getter=lambda p: "Short slap" if not p.get("sync", True) else
                {"1/4": "1/4 note", "1/8": "1/8 note", "1/8D": "Dotted 1/8 (bouncy)", "1/2": "1/2 note (slow)"}
                .get(p.get("division"), "1/4 note")),
        _pct("m_repeats", "Echoes",
             "How many times the echo repeats before fading out. Low gives one quick slap. High gives a long "
             "trail. Watch out: very high keeps building up.",
             ("feedback",), {"feedback": 0.0}, {"feedback": 70.0}),
    ],
    "deesser": [
        _pct("m_strength", "Strength",
             "How much it tames harsh \"s\", \"sh\" and \"t\" sounds. Turn it up until the esses stop stinging. "
             "Too much makes the rapper sound like they have a lisp.",
             ("max_reduction_db",), {"max_reduction_db": 0.0}, {"max_reduction_db": 14.0}),
    ],
    "doubler": [
        _pct("m_width", "Width",
             "How wide and thick the double is: more copies, spread further left and right. "
             "Great for hooks and ad-libs. Keep it subtle on the main verse.",
             ("voices", "spread", "detune_cents"), {"voices": 1, "spread": 0.2, "detune_cents": 4.0},
             {"voices": 5, "spread": 1.0, "detune_cents": 18.0}, read_key="spread"),
    ],
    "saturation": [
        _pct("m_warmth", "Warmth",
             "Adds warm harmonics, like recording to tape or through a tube amp. The vocal sounds thicker and "
             "louder without being turned up. 20–40% is warm; past 60% it gets gritty.",
             ("drive_db", "mix"), {"drive_db": 0.0, "mix": 10.0}, {"drive_db": 20.0, "mix": 70.0}, read_key="drive_db"),
    ],
    "noise_reduction": [
        _pct("m_amount", "Amount",
             "How much background noise (hiss, fans, room hum) is removed. Turn it up until the noise is gone "
             "between words. Too much makes the voice sound watery or robotic.",
             ("reduction_db", "sensitivity"), {"reduction_db": 3.0, "sensitivity": 1.1},
             {"reduction_db": 30.0, "sensitivity": 3.0}),
    ],
    "gate": [
        _pct("m_strength", "Strength",
             "Mutes the quiet noise between words and phrases. Higher closes the gate more often and more "
             "firmly. Too high can chop off the ends of quiet words.",
             ("threshold_db", "range_db"), {"threshold_db": -70.0, "range_db": -10.0},
             {"threshold_db": -30.0, "range_db": -60.0}),
    ],
    "limiter": [
        _pct("m_loud", "Loudness",
             "Makes the track louder while stopping it from ever clipping (distorting). Push it until it's loud "
             "enough. If it starts to sound squashed or pumping, back off.",
             ("input_db",), {"input_db": 0.0}, {"input_db": 12.0}),
    ],
    "multiband": [
        _pct("m_amount", "Amount",
             "Evens out the lows, mids and highs separately, so a boomy word or a harsh one gets controlled on "
             "its own. 30–50% is a gentle polish.",
             ("low_thr", "mid_thr", "high_thr"), {"low_thr": -6.0, "mid_thr": -6.0, "high_thr": -8.0},
             {"low_thr": -42.0, "mid_thr": -42.0, "high_thr": -46.0}, read_key="mid_thr"),
    ],
    "chorus": [
        _pct("m_amount", "Amount",
             "A shimmering, swirling thickness, like several voices slightly out of step. A little sounds lush; "
             "a lot sounds like a dreamy effect.",
             ("depth_ms", "mix"), {"depth_ms": 0.5, "mix": 5.0}, {"depth_ms": 8.0, "mix": 60.0}, read_key="mix"),
    ],
    "sib_tune": [
        _choice("m_style", "Style",
                "How strong the auto-tune is. Natural just nudges notes. Smooth is the polished modern sound. "
                "Melodic is the sung-rap sound. Hard is the robotic snap (T-Pain or Travis style).",
                {"Natural": {"retune_ms": 60.0, "humanize": 40.0, "flex_cents": 25.0},
                 "Smooth": {"retune_ms": 25.0, "humanize": 20.0, "flex_cents": 15.0},
                 "Melodic": {"retune_ms": 12.0, "humanize": 10.0, "flex_cents": 5.0},
                 "Hard": {"retune_ms": 0.0, "humanize": 0.0, "flex_cents": 0.0}}, "retune_ms"),
    ],
    "breath_control": [
        _pct("m_amount", "Amount",
             "How much quieter the breaths between lines get. Turning breaths down (not off) keeps it sounding "
             "human. Around 50% is natural.",
             ("reduce_db",), {"reduce_db": 0.0}, {"reduce_db": -30.0}),
    ],
}


def apply_macro(effect_def, params, macro, value):
    """Turn a quick-control value into real settings: whole numbers where a setting needs one, kept in range.
    Returns {key: value} for the settings that change."""
    by = {p.key: p for p in effect_def.params}
    out = {}
    for k, v in macro.set(params, value).items():
        p = by.get(k)
        if p is None:
            continue
        if p.kind == "int":
            v = int(round(v))
        elif p.kind == "float":
            v = float(v)
        if p.kind in ("int", "float") and p.min is not None and p.max is not None:
            v = type(v)(_clamp(v, p.min, p.max))
        out[k] = v
    return out


def macros_for(effect_id, level):
    """The quick controls shown for an effect at this level (Beginner only)."""
    return MACROS.get(effect_id, []) if level == BEGINNER else []


def visible_params(effect_def, level, show_all=False):
    """The real settings shown for an effect at this level, in order."""
    out = [p for p in effect_def.params if p.kind != "hidden"]
    if show_all or level >= PRO:
        return out
    covered = {k for m in macros_for(effect_def.id, level) for k in m.covers}
    return [p for p in out if getattr(p, "level", 1) <= level and p.key not in covered]


def effect_visible(effect_def, level):
    """Whether an effect is offered in the "+ Add effect" menu at this level."""
    return getattr(effect_def, "level", 1) <= level
