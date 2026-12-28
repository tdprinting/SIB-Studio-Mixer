"""Voicing and timbre of the SIB 808, independent of the kick pattern."""
from __future__ import annotations

import re

import numpy as np

from . import songcraft, theory


VOICES = {
    "classic": ("Classic", "Use the original SIB 808 and its saved drive."),
    "round": ("Round", "A soft attack and long, even tail for slower songs and half-time beats."),
    "punch": ("Punch", "A quick pitch drop and a tighter tail for syncopated doubles."),
    "driven": ("Driven", "Rich upper harmonics that settle back into the bass after the attack."),
}
_TONE = {"classic": "classic", "original": "classic",
         "soft": "round", "deep": "round", "round": "round", "smooth": "round",
         "warm": "round", "clean": "round", "long": "round", "sustained": "round",
         "tight": "punch", "punchy": "punch", "punch": "punch", "short": "punch",
         "hard": "punch", "knocking": "punch",
         "distorted": "driven", "driven": "driven", "overdriven": "driven",
         "dirty": "driven", "gritty": "driven", "saturated": "driven"}
_BASS = r"(?:808s?|sub(?:[ -]?bass)?|bass)"
_MODIFIER = r"(?:"+"|".join(_TONE)+r"|sliding|gliding|low|heavy)"
_REQUEST = re.compile(rf"\b({_MODIFIER}(?:[ ,\-]+(?:and[ ]+)?{_MODIFIER}){{0,4}})[ ,\-]+{_BASS}\b")


def style_text(text):
    """Keep a bass patch name or slide from choosing the genre or the form."""
    # In isolation, "classic" and "sliding" are also Boom Bap and Drill
    # cues. "Hard" can call for a beat switch. Here they describe the bass.
    text = _REQUEST.sub(" ", text)
    return re.sub(rf"\b{_BASS}\s+(?:with\s+)?(?:sliding|gliding)\b", " ", text)


def _generated(plan):
    return (plan.get("style") in ("trap", "melodic_trap", "rnb")
            and "bass" not in (plan.get("design") or {}).get("omit_parts", ())
            and songcraft.supported(plan))


def supported(plan):
    return (plan.get("sounds", {}).get("bass") == "synth:808"
            and plan.get("palette") != "acoustic" and bool(plan.get("treatment"))
            and _generated(plan))


def request(text):
    """Keep adjectives about the drums or a guitar away from the bass patch."""
    text = (text or "").lower()
    fallback = None
    for match in _REQUEST.finditer(text):
        words = re.findall(r"\w+", match[1])
        if re.search(r"\b(?:no|without|skip|avoid)\s+(?:a |the |any )?$", text[:match.start()]):
            if any(_TONE.get(w) == "driven" for w in words):
                fallback = "round"
            continue
        tone = next((_TONE[w] for w in reversed(words) if w in _TONE), None)
        return tone, bool({"deep", "low"}.intersection(words))
    return fallback, False


def glide_amount(text):
    """Only direct a bass slide when the 808 slider is set to Auto."""
    text = (text or "").lower()
    motion = r"(?:slides?|glides?|sliding|gliding|portamento)"
    if re.search(rf"\b(?:no|without|avoid|skip) (?:any )?(?:{_BASS} )?{motion}\b(?! guitar)", text):
        return 0.
    if re.search(rf"\b{_BASS} (?:with )?(?:heavy |big |long |lots of )?{motion}\b", text):
        return .85
    if any(re.search(r"\b(?:sliding|gliding)\b", match[1]) for match in _REQUEST.finditer(text)):
        return .85


def defaults(plan):
    """Resolve once. A new melody or different kit must not change the 808."""
    wanted, deep = request(plan.get("idea"))
    if not wanted:
        feel = songcraft.profile(plan)
        choices = {"float": ("round", "round", "classic"), "swing": ("round", "punch", "classic"),
                   "late": ("round", "driven", "classic"), "push": ("punch", "driven", "punch")}
        wanted = choices[feel][(plan["seed"] ^ 0x92B5) % 3]
    settings = {"sub_voice": wanted}
    if deep:
        settings["low_808"] = 1
    return settings


def voice(plan):
    """Sound selection survives piano-roll edits; studio processing remains optional."""
    choice = (plan.get("design") or {}).get("sub_voice")
    if choice not in VOICES or choice == "classic":
        return None
    if plan["sounds"].get("drums") == "kit:ref":
        # A captured bass sample takes priority in the renderer. When only
        # drums were captured, the fallback is still the selected oscillator.
        plan = dict(plan, sounds=dict(plan["sounds"], drums="kit:sib"))
    if (supported(plan) and songcraft.active(plan, "studio_depth") and plan["treatment"].get("enabled")):
        return choice


def label(plan):
    """Identify the actual sound printed to the stem, including dry comparisons."""
    name = VOICES[voice(plan) or "classic"][0]
    return name+" 808"+(" · low register" if low(plan) else "")


def low(plan):
    # Register belongs to the notes. Recasting the player must not move them.
    return ((plan.get("design") or {}).get("low_808") == 1
            and "bass" not in plan.get("edited_parts", ()) and plan.get("density") != "original"
            and _generated(plan))


def change(plan, *, tone=None, lower=None):
    if not supported(plan) and not (tone is None and lower is False and low(plan)):
        raise ValueError("Choose a generated SIB 808 part.")
    design = dict(plan["design"])
    if tone is not None:
        if tone not in VOICES:
            raise ValueError("Choose an available 808 sound.")
        design["sub_voice"] = tone
    if lower is not None:
        if "bass" in plan.get("edited_parts", ()):
            raise ValueError("Use the piano roll to move your written bass notes.")
        if lower:
            design["low_808"] = 1
        else:
            design.pop("low_808", None)
    return dict(plan, design=design)


def octave_reply(plan, root):
    """Reserve the upper 808 register when choosing a keyboard or guitar inversion."""
    # Plan from the chord root, before the drummer chooses a particular
    # pickup. Changing the bass take must not change the guitarist's grip.
    if ((plan.get("design") or {}).get("ring_clearance") == 1
            and (plan.get("rhythm") or {}).get("sub") and plan["density"] != "original"
            and plan.get("style") != "country"):
        return 41+(root-41) % 12


def pickup_gate(plan, length, gap):
    """Let a very late kick speak alone when the sub cannot complete two cycles."""
    if ((plan.get("design") or {}).get("sub_gates") != 1 or plan["rhythm"]["bass"] != "auto"
            or plan["density"] == "original" or not plan["rhythm"]["sub"]
            or plan.get("sketch") or plan.get("instrument_clip") or plan.get("reference")
            or plan["sounds"]["drums"] == "kit:ref" or {"bass", "drums"}.intersection(plan.get("edited_parts", ()))):
        return length
    # At D1 two cycles take 54.5 ms. Leave time for the pitch transient
    # and the release without crossing a fill or the next swung attack.
    minimum = max(.5, .065 * plan["bpm"] / 15)
    if length >= minimum:
        return length
    return minimum if gap >= minimum+.04 else 0.


def requested_slides(plan, notes, chart):
    """Give a requested slide a place in a four-bar hook, even on a Space take."""
    if (not notes or (plan.get("design") or {}).get("slide_request") != 1
            or not plan.get("glide") or plan["density"] == "original"
            or plan["rhythm"]["bass"] != "auto" or not plan["rhythm"]["sub"]
            or {"bass", "drums"}.intersection(plan.get("edited_parts", ()))
            or plan.get("reference") or plan.get("instrument_clip") or plan.get("sketch")):
        return
    # Use the real next note, including a loop seam. Work before hook-grid
    # overrides so an edit to one kick never rewrites a different bass bar.
    loop = plan["length"] in ("loop", "loop8") and not plan.get("custom_sections")
    drumless = (plan["design"].get("reduced_band") == 1 and not plan.get("custom_sections")
                and "drums" in plan["design"].get("omit_parts", ()))
    phrases = {}
    for j, (t, *_) in enumerate(notes):
        bar, _, parts = chart[int(t//16)]
        if bar.role in ("Loop", "Loop A", "Loop B", "Hook") and ("drums" in parts or drumless):
            phrases.setdefault(int(t//16) - bar.i % 4, []).append(j)
    for indices in phrases.values():
        if any(notes[j][-1] is not None for j in indices):
            continue
        options = []
        for j in indices:
            t, d, m, v, _ = notes[j]
            if d*15/plan["bpm"] < .095 or j+1 == len(notes) and not loop:
                continue
            u, _, dest, *_ = notes[(j+1) % len(notes)]
            if j+1 == len(notes):
                u += 16*len(chart)
            # Keep the pitch stable through the attack. Favor a short pickup
            # or a held root leading to the next bar, ahead of an inner note.
            rest = u - t - d
            if rest > 4.5 or abs(m-dest) > 12:
                continue
            change = m != dest
            if not change:
                if t % 16 and m <= 40:
                    m += 12
                elif not t % 16:
                    dest += 12
                else:
                    continue
            rank = (change, u % 16 == 0, t % 16 >= 9, rest < 1.8, j)
            options.append((rank, j, (t, d, m, v, dest)))
        if options:
            _, j, bend = max(options)
            notes[j] = bend


def place(plan, notes, destinations=()):
    """Voice the D–E roots down an octave while keeping the high answers.

    Generated anchors occupy F1–E2. In the low setting they sit in D1–C#2.
    Fit a slide to its landing note as a unit. Keep the original direction
    unless doing so would start the slide below the lowest usable D.
    """
    if not low(plan):
        return notes

    def pitch(midi):
        return midi-12 if midi >= 38 and midi % 12 in (2, 3, 4) else midi

    placed = []
    for index, (t, d, m, vel, dest) in enumerate(notes):
        bar = int(t//16)
        if dest is not None:
            interval = m-dest
            dest = pitch(dest)
            # A held downbeat can now lead into a different root. Keep
            # both anchors inside the low octave, including D through E.
            if (plan["design"].get("slide_request") == 1 and not t % 16
                    and 29 <= m <= 40 and 26 <= dest <= 37 and abs(interval) < 12):
                m = pitch(m)
            else:
                m = dest+interval
            if m < 26 or interval < -12:
                m += 12
            elif interval > 12:
                m -= 12
        else:
            m = pitch(m)
            if m > 38:
                # Don't let an upper reply overshoot a newly lowered root
                # by a second octave. Use the written harmony across the bar
                # line so a sequencer edit only changes its own bass bar.
                if index+1 < len(notes) and notes[index+1][0]//16 == bar:
                    target = pitch(notes[index+1][2])
                else:
                    chart = plan["progression"]
                    step = destinations[bar] if destinations else chart[(bar+1) % len(chart)]
                    target = 26+(theory.degree_pitch(plan["root"], plan["scale"], step)-26) % 12
                if m-target > 12:
                    m -= 12
        placed.append((t, d, m, vel, dest if dest != m else None))
    return placed


# The coefficients describe one pitched oscillator. Partial amplitudes can
# move independently without detuning the tail or adding a second bass note.
_PARTIALS = {
    "round": (1., .192, .117, .054, .032, .044, .014, .031),
    "punch": (1., .241, .182, .097, .061, .049, .032, .021, .007, .008),
    "driven": (1., .211, .282, .116, .146, .067, .074, .048, .038, .029, .022, .018),
}
_ENV = {
    # attack, initial pitch above the note in semitones, pitch decay, amplitude decay
    "round": (.012, 1.4, 83., .44),
    "punch": (.0038, 5.8, 99., 1.95),
    "driven": (.006, 3.3, 82., .89),
}


def render(midi, duration, velocity, sr, glide, drive, config):
    """A mono 808 with a timed pitch fall, a controlled sustain and a final slide."""
    from .studio_depth import glide_window

    voice = config["sub_voice"]
    attack, fall, snap, decay = _ENV[voice]
    t = np.arange(max(8, round((duration+.028)*sr)), dtype=np.float64)/sr
    accent = min(1., max(0., (velocity-40.)/78.))
    fall *= .70+.30*accent
    hz = 440.*2.**((midi-69)/12.)
    pitch = fall*np.exp(-snap*t)
    if glide is not None:
        start, end = glide_window(duration)
        x = np.clip((t-start)/max(.0001, end-start), 0., 1.)
        pitch += (glide-midi)*(.5-.5*np.cos(np.pi*x))
    freq = hz*2.**(pitch/12.)
    phase = (2*np.pi/sr)*np.cumsum(freq)
    bite = float(np.clip(.35 if drive is None else drive, 0., 1.))
    # Harder hits open the upper partials for the first 100 ms. As the
    # note decays, retain enough harmonics to trace its pitch on a phone.
    strike = np.exp(-t*(11. if voice == "punch" else 7.5))
    bright = (.64+.98*bite)*(.83+.17*accent)*(.84+(.16+.30*accent)*strike)
    bright *= (.91, 1.06, .96, 1.11)[config["tone"]]
    bass = np.zeros_like(t)
    ceiling = .47*sr
    low_hz, high_hz = float(freq.min()), float(freq.max())
    high_note = np.clip((124.-freq)/62., .17, 1.)
    # At D1 the fourth harmonic is still below 150 Hz. Raise the existing
    # partials gently under the low roots, easing out during an upward slide.
    presence = {"round": 1.02, "punch": .48, "driven": 0.}[voice]
    if presence:
        high_note *= 1.+presence*np.clip((84.-freq)/36., 0., 1.)
    for i, level in enumerate(_PARTIALS[voice], 1):
        if i*low_hz >= ceiling:
            break
        partial = np.sin(i*phase + (0. if i%2 else .34))
        if i > 1:
            partial *= bright*level
        if i >= 4:
            # Keep the same apparent edge on high notes and short octave slides.
            partial *= high_note
        if i*high_hz > .38*sr:
            partial *= np.clip((ceiling-i*freq)/(.09*sr), 0., 1.)
        bass += partial
    # Smooth edges avoid a click and the click's associated limiter duck.
    attack = min(attack, duration*.20)
    rise = np.minimum(t/max(.0001, attack), 1.)
    release = np.clip((duration+.027-t)/min(.059, .027+duration*.17), 0., 1.)
    env = .25*(1.-np.cos(np.pi*rise))*(1.-np.cos(np.pi*release))
    env *= np.exp(-t*decay)
    env *= (.89+.11*strike)*(velocity/127.)**1.19
    y = (bass*env).astype(np.float32)
    return np.broadcast_to(y[:, None], (len(y), 2))
