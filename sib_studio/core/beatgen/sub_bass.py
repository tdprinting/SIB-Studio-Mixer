"""Voicing and timbre of the SIB 808, independent of the kick pattern."""
from __future__ import annotations

import re

import numpy as np

from . import country_trap, songcraft, theory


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
_MODIFIER = r"(?:"+"|".join(_TONE)+r"|sliding|gliding|low|heavy|melodic|moving)"
_REQUEST = re.compile(rf"\b({_MODIFIER}(?:[ ,\-]+(?:and[ ]+)?{_MODIFIER}){{0,4}})[ ,\-]+{_BASS}\b")


# In "keep the drums moving, deep 808" the comma ends the first
# instruction. A comma inside a list such as "deep, moving 808" does not.
_OTHER_PLAYER = re.compile(
    rf"\b((?:drums?|hats?|keys|guitar|piano|melody|groove|beat|strings?|vocals?)"
    rf"(?: (?:sound|feel|are|is))?) {_MODIFIER}(?=\s*,)")


def _bass_words(text):
    return _OTHER_PLAYER.sub(r"\1", (text or "").lower())


def style_text(text):
    """Keep a bass patch name or slide from choosing the genre or the form."""
    # In isolation, "classic" and "sliding" are also Boom Bap and Drill
    # cues. "Hard" can call for a beat switch. Here they describe the bass.
    text = _REQUEST.sub(" ", _bass_words(text))
    return re.sub(rf"\b{_BASS}\s+(?:with\s+)?(?:sliding|gliding)\b", " ", text)


def _generated(plan):
    return ((plan.get("style") in ("trap", "melodic_trap", "rnb") or country_trap.active(plan))
            and "bass" not in (plan.get("design") or {}).get("omit_parts", ())
            and songcraft.supported(plan))


def supported(plan):
    return (plan.get("sounds", {}).get("bass") == "synth:808"
            and plan.get("palette") != "acoustic" and bool(plan.get("treatment"))
            and _generated(plan))


def request(text):
    """Keep adjectives about the drums or a guitar away from the bass patch."""
    text = _bass_words(text)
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
    text = _bass_words(text)
    motion = r"(?:slides?|glides?|sliding|gliding|portamento)"
    if re.search(rf"\b(?:no|without|avoid|skip) (?:any )?(?:{_BASS} )?{motion}\b(?! guitar)", text):
        return 0.
    if re.search(rf"\b{_BASS} (?:with )?(?:heavy |big |long |lots of )?{motion}\b", text):
        return .85
    if any(re.search(r"\b(?:sliding|gliding)\b", match[1]) for match in _REQUEST.finditer(text)):
        return .85


def pickup_request(text):
    """Distinguish movement in the sub from a melodic lead or guitar pickup."""
    text = _bass_words(text)
    if re.search(rf"\b(?:(?:no|skip|avoid|without) (?:any )?(?:melodic |moving )?{_BASS} "
                 rf"(?:pickups?|runs?|fills?|movement)|(?:simple|static|root[ -]only) {_BASS}|"
                 rf"(?:no|without) (?:a )?(?:moving|melodic) {_BASS}|root notes only)\b", text):
        return False
    if (re.search(rf"\b{_BASS} (?:with )?(?:melodic )?(?:pickups?|runs?|movement)\b", text)
            or any(re.search(r"\b(?:melodic|moving)\b", m[1]) for m in _REQUEST.finditer(text))):
        return True


def _allow_harmonics(text):
    """A guitar harmonic or a vocal harmony is not a bass instruction."""
    return not re.search(rf"\b(?:no|without|skip|avoid) (?:any )?(?:extra )?"
                         rf"(?:{_BASS}|low[ -]note) harmonics?\b", text or "", re.I)


def defaults(plan):
    """Resolve once. A new melody or different kit must not change the 808."""
    wanted, deep = request(plan.get("idea"))
    if not wanted:
        feel = songcraft.profile(plan)
        choices = {"float": ("round", "round", "classic"), "swing": ("round", "punch", "classic"),
                   "trap": ("round", "punch", "round"),
                   "late": ("round", "driven", "classic"), "push": ("punch", "driven", "punch")}
        wanted = choices[feel][(plan["seed"] ^ 0x92B5) % 3]
    settings = {"sub_voice": wanted}
    if _allow_harmonics(plan.get("idea")):
        settings["sub_harmonics"] = 1
    if plan.get("rap") and plan["density"] != "original":
        settings["sub_connections"] = 1
    if deep:
        settings["low_808"] = 1
    pickup = pickup_request(plan.get("idea"))
    if pickup is None:
        # Keep some takes on a pedal, especially in the slower R&B pocket.
        pickup = (not plan.get("fixed_harmony") and not country_trap.active(plan)
                  and plan["seed"] % (4 if plan["style"] == "rnb" else 2) == 0)
    if pickup and can_phrase(plan):
        settings["sub_pickups"] = 1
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
    return (name+" 808"+(" · low register" if low(plan) else "")
            + (" · low-note harmonics" if harmonics(plan) else "")
            + (" · melodic pickups" if melodic(plan) else ""))


def harmonics(plan):
    return ((plan.get("design") or {}).get("sub_harmonics") == 1
            and can_shape(plan))


def can_shape(plan):
    return voice(plan) in _PRESENCE


def low(plan):
    # Register belongs to the notes. Recasting the player must not move them.
    return ((plan.get("design") or {}).get("low_808") == 1
            and "bass" not in plan.get("edited_parts", ()) and plan.get("density") != "original"
            and _generated(plan))


def can_phrase(plan):
    return (_generated(plan) and plan["rhythm"]["sub"] and plan["rhythm"]["bass"] == "auto"
            and plan["density"] != "original"
            and not {"bass", "drums"}.intersection(plan.get("edited_parts", ())))


def melodic(plan):
    return (plan.get("design") or {}).get("sub_pickups") == 1 and can_phrase(plan)


def change(plan, *, tone=None, lower=None, pickups=None, presence=None):
    if not supported(plan) and not (tone is None and lower is False and low(plan)):
        raise ValueError("Choose a generated SIB 808 part.")
    design = dict(plan["design"])
    if tone is not None:
        if tone not in VOICES:
            raise ValueError("Choose an available 808 sound.")
        design["sub_voice"] = tone
    if presence is not None:
        if design.get("sub_voice") not in _PRESENCE:
            raise ValueError("Choose the Round or Punch 808 to shape its low-note harmonics.")
        if presence:
            design["sub_harmonics"] = 1
        else:
            design.pop("sub_harmonics", None)
    if lower is not None:
        if "bass" in plan.get("edited_parts", ()):
            raise ValueError("Use the piano roll to move your written bass notes.")
        if lower:
            design["low_808"] = 1
        else:
            design.pop("low_808", None)
    if pickups is not None:
        if not can_phrase(plan):
            raise ValueError("Choose Auto bass with a generated drum and 808 part.")
        if pickups:
            design["sub_pickups"] = 1
        else:
            design.pop("sub_pickups", None)
    return dict(plan, design=design)


def octave_reply(plan, root):
    """Reserve the upper 808 register when choosing a keyboard or guitar inversion."""
    # Plan from the chord root, before the drummer chooses a particular
    # pickup. Changing the bass take must not change the guitarist's grip.
    if ((plan.get("design") or {}).get("ring_clearance") == 1
            and (plan.get("rhythm") or {}).get("sub") and plan["density"] != "original"
            and plan.get("style") != "country"):
        return 41+(root-41) % 12


def _auto_sub(plan):
    return (plan["rhythm"]["bass"] == "auto" and plan["density"] != "original" and plan["rhythm"]["sub"]
            and not (plan.get("sketch") or plan.get("instrument_clip") or plan.get("reference"))
            and plan["sounds"]["drums"] != "kit:ref"
            and not {"bass", "drums"}.intersection(plan.get("edited_parts", ())))


def pickup_gate(plan, length, gap):
    """Let a very late kick speak alone when the sub cannot complete two cycles."""
    if (plan.get("design") or {}).get("sub_gates") != 1 or not _auto_sub(plan):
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


def _lower(midi):
    return midi-12 if midi >= 38 and midi % 12 in (2, 3, 4) else midi


def connect(plan, notes, chart):
    """Keep a fast octave answer within reach of the next downbeat."""
    if ((plan.get("design") or {}).get("sub_connections") != 1 or not can_phrase(plan)
            or len(notes) < 2):
        return
    from .drums import apply_swing, swing_for
    swing = swing_for(plan)
    loop = plan["length"] in ("loop", "loop8") and not plan.get("custom_sections")
    for j in range(1, len(notes) if loop else len(notes)-1):
        t, d, pitch, level, bend = notes[j]
        if bend is not None or pitch < 41 or not t % 16:
            continue
        # Preserve a complete low-high-low answer on the same root, as
        # well as both ends of a slide. Only fold an octave doubling
        # whose next root is lower than the one that opened this bar.
        s, _, base, _, slide = notes[j-1]
        if slide is not None or s//16 != t//16 or pitch != base+12:
            continue
        u, _, target, *_ = notes[(j+1) % len(notes)]
        if j+1 == len(notes):
            u += 16*len(chart)
        if u % 16 or u//16 != t//16+1 or not 0 < base-target < 12:
            continue
        gap = apply_swing(u, swing)-apply_swing(t, swing)-d
        if gap*15/plan["bpm"] < .35:
            notes[j] = t, d, base, level, None


def _pocket(plan, notes, chart):
    """Vary the release of a repeated two-bar figure without moving the feet."""
    idea = plan.get("idea")
    if (plan.get("style") not in ("trap", "melodic_trap") or (plan.get("rap") or {}).get("phrasing") != 2
            or not _auto_sub(plan) or plan.get("take") in ("Space", "Bounce")
            or plan["design"].get("slide_request") == 1 or glide_amount(idea) is not None
            or any(request(idea)) or pickup_request(idea) is not None):
        return
    from .drums import apply_swing, swing_for
    swing = swing_for(plan)
    seed = plan["rhythm"].get("bass_seed", plan["rhythm"]["seed"])
    seconds = 15./plan["bpm"]
    loop = plan["length"] in ("loop", "loop8") and not plan.get("custom_sections")
    tied = set()
    for j, (t, d, m, v, glide) in enumerate(notes):
        # Keep delayed entrances, slides and the notes they land on intact.
        if t % 16 or glide is not None or (j or loop) and notes[j-1][-1] is not None:
            continue
        bar, _, parts = chart[int(t//16)]
        if bar.role not in ("Loop", "Loop A", "Loop B", "Hook", "Verse") or "drums" not in parts:
            continue
        # Trade the held call and the clipped one on the next four bars.
        # Let both hook responses ring; leave more room for verse pickups.
        verse = bar.role == "Verse"
        side = (seed//5 + bar.visit + bar.phrase + (bar.role == "Loop B")) % 2
        held_call = bar.i % 4 == 2*side
        hold = held_call or (not verse and bar.i % 2 == 1)
        reply = j+1 < len(notes) and notes[j+1][0] < t+bar.cut
        if hold and reply:
            u, length, pitch, level, bend = notes[j+1]
            gap = apply_swing(u, swing)-t
            if held_call and u-t <= 3 and gap*seconds <= .42 and pitch == m and level < v and bend is None:
                # One continuous root through a weaker kick. Keep the old
                # release on the swung clock, bounded by the written score.
                stop = min(t+bar.cut, notes[j+2][0] if j+2 < len(notes) else t+16)
                d = min(gap+length, stop-t-.032/seconds)
                tied.add(j+1)
            elif u-t <= 10:
                # Keep the retrigger but let the first tone reach towards
                # it. Allow the oscillator's 28 ms release to finish.
                d = max(d, min(u-t-.04, gap-.04/seconds, d+min(3., .32/seconds)))
        elif not hold and (verse or reply) and d >= 3.:
            # Lift at the nearest eighth to two thirds of the gate. Leave
            # the floating hook's lone pedal alone.
            lift = apply_swing(t+2*round(d/3.), swing)
            d = min(d, lift-t-.028/seconds)
        if d != notes[j][1]:
            notes[j] = t, round(d, 4), m, v, glide
    if tied:
        notes[:] = [note for i, note in enumerate(notes) if i not in tied]


def _verse_doubles(plan, notes, chart):
    """Hold the root under one quiet kick in a repeated verse double."""
    if (plan["design"].get("groove_phrasing") != 1 or not notes
            or plan.get("style") not in ("trap", "melodic_trap") or not _auto_sub(plan)
            or plan["design"].get("slide_request") == 1):
        return
    from . import drumcraft, drums
    idea = plan.get("idea")
    if (request(idea)[0] == "punch" or glide_amount(idea) is not None
            or pickup_request(idea) is not None):
        return
    swing = drums.swing_for(plan)
    seconds = 15./plan["bpm"]
    if plan.get("take") == "Bounce":
        _bounce_replies(plan, notes, chart, swing, seconds)
        return
    seed = plan["rhythm"].get("bass_seed", plan["rhythm"]["seed"])
    tied = set()
    for j, (t, d, m, v, bend) in enumerate(notes[:-1]):
        if t % 16 or bend is not None or j and notes[j-1][-1] is not None:
            continue
        bar, _, parts = chart[int(t//16)]
        if (bar.role != "Verse" or bar.i < 4 or "drums" not in parts or not drumcraft.phrasing(plan, bar)
                or bar.i % 4 != 2*((seed//7 + bar.visit + bar.phrase) % 2)):
            continue
        u, length, pitch, level, slide = notes[j+1]
        if not 2 <= u-t <= 4 or pitch != m or slide is not None or level >= v:
            continue
        # The weaker note sets the release on the performed clock. Damp
        # before the next eighth at step six. Otherwise pocket_mix can
        # mistake a double for a long pedal and lift it on beat two,
        # cutting off the bass just as the swung second kick lands.
        gap = drums.apply_swing(u, swing)-t
        if gap*seconds > .44:
            continue
        stop = min(t+bar.cut, notes[j+2][0] if j+2 < len(notes) else t+16)
        gate = min(gap+length, 5.5, stop-t-.032/seconds)
        if gate > max(d, gap+.065/seconds):
            notes[j] = t, round(gate, 4), m, v, bend
            tied.add(j+1)
    if tied:
        notes[:] = [note for i, note in enumerate(notes) if i not in tied]


def _bounce_replies(plan, notes, chart, swing, seconds):
    """Give the foot a solo stroke in the busy four-kick verse answer."""
    from . import drumcraft, drums
    tied = set()
    for j, (t, _, root, v, bend) in enumerate(notes[:-3]):
        if t % 16 or bend is not None or notes[j+2][0] != t+11 or notes[j+3][0] != t+14:
            continue
        bar, _, parts = chart[int(t//16)]
        if (bar.role != "Verse" or bar.i % 8 != 6 or "drums" not in parts
                or not drumcraft.phrasing(plan, bar, bounce=True)
                or any(g is not None or level >= v for _, _, _, level, g in notes[j+1:j+4])):
            continue
        # Hold the low answer under the inner kick, then articulate the
        # pickup. If the second note plays high, join only repeated roots
        # at the end instead. Keep passing notes, slides and their targets.
        a, b, c = notes[j+1:j+4]
        if a[2] == root and b[2] in (root, root+12):
            i = j+1
        elif b[2] == c[2] == root:
            i = j+2
        else:
            continue
        s, d, m, level, _ = notes[i]
        u, length, *_ = notes[i+1]
        at = drums.apply_swing(s, swing)
        gap = drums.apply_swing(u, swing)-at
        if gap*seconds > .55:
            continue
        stop = t+14 if i == j+1 else t+bar.cut
        # Like the opening double, stay below the long-pedal threshold
        # so the final release pass cannot cut off the note mid-answer.
        gate = min(gap+length, 5.5, stop-at-.032/seconds)
        if gate > max(d, gap+.065/seconds):
            notes[i] = s, round(gate, 4), m, level, None
            tied.add(i+1)
    if tied:
        notes[:] = [note for i, note in enumerate(notes) if i not in tied]


def phrase(plan, notes, chart):
    """Choose pitches on the original kicks before joining repeated roots."""
    if melodic(plan) and len(notes) >= 3:
        _pickups(plan, notes, chart)
    if (plan.get("design") or {}).get("bass_pocket") == 1:
        _pocket(plan, notes, chart)
        _verse_doubles(plan, notes, chart)


def pickup_bar(plan, bar):
    """Make the early, drum-aware and final passes share one answer window."""
    gesture = (plan.get("director") or {}).get("bottom")
    if not gesture or not gesture[0]:
        # Old scores and an editor enabling pickups on a static part keep
        # the ordinary two-bar player.
        return True
    from .director_bottom import _rate
    rhythm = plan["rhythm"]
    seed = rhythm.get("bass_seed", rhythm.get("seed", plan["seed"]))
    return bool(_rate(gesture[0], gesture[2], bar, seed))


def _pickups(plan, notes, chart):
    """Answer repeated roots with a chord tone or a short step into the next bass note.

    Choose a single kick in a two-bar call and response. The written line
    keeps its anchors, gaps and slides, even if the melody is rerolled.
    """
    from .drums import apply_swing, swing_for
    swing = swing_for(plan)
    seconds = 15./plan["bpm"]
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    seed = plan["rhythm"].get("bass_seed", plan["rhythm"]["seed"])
    loop = plan["length"] in ("loop", "loop8") and not plan.get("custom_sections")
    choices = {}
    for j in range(1, len(notes) if loop else len(notes)-1):
        t, d, m, v, glide = notes[j]
        prev, _, root, _, bend = notes[j-1]
        if (glide is not None or bend is not None or root % 12 != m % 12
                or t % 16 < 5 or prev//16 != t//16 or t-prev < 3):
            continue
        bar, chord, _ = chart[int(t//16)]
        if bar.role not in ("Loop", "Loop A", "Loop B", "Hook", "Verse") or not pickup_bar(plan, bar):
            continue
        u, _, target, *_ = notes[(j+1) % len(notes)]
        if j+1 == len(notes):
            u += 16*len(chart)
        across = u//16 == t//16+1
        # Low–high–low is already a complete octave answer, especially
        # on a Bounce take. Save the pickup for a repeated note or a
        # wider jump into a different chord.
        if m == root+12 and target == root:
            continue
        if (not across and (u//16 != t//16 or u-t < 3) or not 29 <= target <= 40):
            continue
        gap = apply_swing(u, swing)-apply_swing(t, swing)-d
        if gap > 4.5 or gap*seconds > .54 or not .09 <= d*seconds <= .86:
            continue
        # A short note can pass by step. Sustain only the third or fifth
        # of the current harmony. The figure has to work in *both* bass
        # registers: turning on Low must only move notes by an octave.
        # Reject the lower side of any possible flat ninth in this key.
        pair = int(t//16)-bar.i % 2
        for pitch in range(29, 41):
            distance = max(abs(pitch-target), abs(_lower(pitch)-_lower(target)))
            approach = max(abs(pitch-root), abs(_lower(pitch)-_lower(root)))
            interval = (pitch-root) % 12
            if (not interval or pitch % 12 not in scale or (pitch+1) % 12 in scale
                    or not 1 <= distance <= 7 or approach > 7):
                continue
            stable = pitch % 12 in chord and interval in (3, 4, 7)
            if not stable and (not across or distance > 2 or t % 16 < 11 or d*seconds > .24 or gap > 1.8):
                continue
            if interval != 7 and d*seconds > .56:
                continue
            # Follow the recurring two-bar accent. Favor the answer into
            # a new chord, especially when the octave would overshoot it.
            accent = (seed//7 + bar.phrase + bar.visit) % 2
            rank = (across, distance <= 2, m-target > 12, bar.i % 2 == accent,
                    stable, interval == 7, -distance, -approach)
            if pair not in choices or rank > choices[pair][0]:
                choices[pair] = rank, j, (t, d, pitch, v, None)
    # Adjacent pairs can otherwise end and begin with two quick flourishes.
    # Protect the first statement when the last bar wraps back to it.
    first = last = None
    for _, j, note in choices.values():
        t = note[0]
        if last is not None and (t-last < 16 or loop and 16*len(chart)+first-t < 16):
            continue
        notes[j] = note
        if first is None:
            first = t
        last = t


def place(plan, notes, destinations=()):
    """Voice the D–E roots down an octave while keeping the high answers.

    Generated anchors occupy F1–E2. In the low setting they sit in D1–C#2.
    Fit a slide to its landing note as a unit. Keep the original direction
    unless doing so would start the slide below the lowest usable D.
    """
    if not low(plan):
        return notes

    placed = []
    for index, (t, d, m, vel, dest) in enumerate(notes):
        bar = int(t//16)
        if dest is not None:
            interval = m-dest
            dest = _lower(dest)
            # A held downbeat can now lead into a different root. Keep
            # both anchors inside the low octave, including D through E.
            if (plan["design"].get("slide_request") == 1 and not t % 16
                    and 29 <= m <= 40 and 26 <= dest <= 37 and abs(interval) < 12):
                m = _lower(m)
            else:
                m = dest+interval
            if m < 26 or interval < -12:
                m += 12
            elif interval > 12:
                m -= 12
        else:
            m = _lower(m)
            if m > 38:
                # Don't let an upper reply overshoot a newly lowered root
                # by a second octave. Use the written harmony across the bar
                # line so a sequencer edit only changes its own bass bar.
                if index+1 < len(notes) and notes[index+1][0]//16 == bar:
                    target = _lower(notes[index+1][2])
                else:
                    chart = plan["progression"]
                    step = destinations[bar] if destinations else chart[(bar+1) % len(chart)]
                    target = 26+(theory.degree_pitch(plan["root"], plan["scale"], step)-26) % 12
                if (m-target > 12 or country_trap.active(plan) and placed
                        and placed[-1][0]//16 == bar and m-placed[-1][2] > 12):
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
# The fourth through eighth harmonics put a quiet pitch cue around 200–400 Hz
# even when a speaker can't reproduce the root. Keep the brighter Punch softer.
_PRESENCE = {"round": .95, "punch": .67}
HARMONIC_VOICES = tuple(_PRESENCE)
_OVERTONES = {4: .034, 5: .048, 6: .062, 7: .025, 8: .04}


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
    extra = None
    if config.get("sub_harmonics") and voice in _PRESENCE and low_hz < 85.:
        # Follow the oscillator through a slide in either direction. Bring
        # the pitch cue up after the kick, easing it out above the low octave.
        extra = np.clip((85.-freq)/44., 0., 1.)
        extra *= _PRESENCE[voice]*(.95+.15*accent)*(.76+.45*bite)*(.98-.48*strike)
    # Let the octave come forward through the body of a low 808,
    # once the kick has released. Follow slides on the same phase clock.
    weight = None
    if extra is not None and config.get("director_weight"):
        weight = np.clip((77.-freq)/28., 0., 1.)*(.97-.54*strike)
        weight *= (.82+.28*accent)*(.76+.61*bite)
    for i, level in enumerate(_PARTIALS[voice], 1):
        if i*low_hz >= ceiling:
            break
        partial = np.sin(i*phase + (0. if i%2 else .34))
        if extra is not None and i in _OVERTONES:
            partial *= bright*level*high_note + extra*_OVERTONES[i]
        elif i >= 4:
            # Keep the same apparent edge on high notes and short octave slides.
            partial *= bright*level
            partial *= high_note
        elif weight is not None and i in (2, 3):
            partial *= bright*level + weight*(.33 if i == 2 else .053)
        elif i > 1:
            partial *= bright*level
        elif weight is not None:
            partial *= 1.-.23*weight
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
    if weight is not None:
        env *= .61+.39*np.exp(-t*4.2)
    y = (bass*env).astype(np.float32)
    return np.broadcast_to(y[:, None], (len(y), 2))
