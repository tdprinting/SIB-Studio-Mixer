"""Music theory for beats: scales, genre voicings, progressions by mood, melodies, counter-melodies & 808 lines.

Notes are (step, length_steps, midi, velocity) with 16 steps per bar.
"""
from __future__ import annotations

from functools import lru_cache
import random

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

SCALES = {
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "major": [0, 2, 4, 5, 7, 9, 11],
    "harmonic minor": [0, 2, 3, 5, 7, 8, 11],
    "phrygian": [0, 1, 3, 5, 7, 8, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
}

CHORD_QUALITIES = ("auto", "triad", "7th", "9th", "add9", "6th", "6/9", "sus2", "sus4", "power")
QUALITY_LABELS = {"auto": "Auto (by style)", "triad": "Triad", "7th": "7th", "9th": "9th",
                  "add9": "Add9", "6th": "6th", "6/9": "6/9", "sus2": "Sus2", "sus4": "Sus4", "power": "Power"}

# Named hit progressions for the Beat Maker progression picker (label, degrees)
NAMED_PROGRESSIONS = {
    "auto": ("Auto (by mood)", None),
    "explore": ("Explore changes · rap & R&B", None),
    "dark_trap": ("Dark Trap (i – VI – VII – v)", [0, 5, 6, 4]),
    "pain_melodic": ("Melodic / Pain (i – VI – III – VII)", [0, 5, 2, 6]),
    "sad_piano": ("Sad Piano (VI – IV – i – V)", [5, 3, 0, 4]),
    "drill_tension": ("Drill Tension (i – i – VI – V)", [0, 0, 5, 4]),
    "phrygian_menace": ("Phrygian Menace (i – bII – i – bVII)", [0, 1, 0, 6]),
    "rage_hype": ("Rage / Hype (i – VII – VI – VII)", [0, 6, 5, 6]),
    "lofi_jazz": ("Lo-Fi Jazz (ii – V – I – vi)", [1, 4, 0, 5]),
    "rnb_lush": ("R&B Lush (IV – V – iii – vi)", [3, 4, 2, 5]),
    "epic_anthem": ("Epic Anthem (i – iv – VI – V)", [0, 3, 5, 4]),
    "pop_hit": ("Pop Hit (I – V – vi – IV)", [0, 4, 5, 3]),
}

CHORD_RHYTHMS = {
    "auto": "Auto (by style)",
    "sustain": "Lush sustain (pads / keys)",
    "broken": "Broken piano / guitar arp",
    "stabs": "Off-beat stabs (boom bap / west coast)",
    "syncopated": "Syncopated bounce (Detroit / Afro / Latin)",
    "pulse": "Quarter-note pulse (drill / rage / pop)",
    "arp": "Eighth-note rolling arpeggio",
}

# mood -> (preferred scale, progressions as 0-based scale degrees, one chord per bar)
MOODS = {
    "dark": ("minor", [[0, 5, 6, 4], [0, 0, 5, 4], [0, 3, 5, 4], [0, 1, 0, 6], [0, 5, 3, 4]]),
    "sad": ("minor", [[0, 5, 2, 6], [0, 3, 5, 4], [5, 3, 0, 4], [0, 6, 5, 6]]),
    "emotional": ("minor", [[5, 3, 0, 4], [0, 5, 2, 6], [3, 4, 2, 5], [0, 4, 5, 3]]),
    "hype": ("minor", [[0, 0, 5, 6], [0, 6, 5, 6], [0, 3, 0, 4], [0, 1, 0, 1]]),
    "aggressive": ("phrygian", [[0, 1, 0, 1], [0, 0, 1, 6], [0, 5, 1, 0]]),
    "chill": ("dorian", [[0, 3, 0, 3], [1, 4, 0, 5], [0, 5, 3, 4]]),
    "romantic": ("major", [[3, 4, 2, 5], [0, 5, 3, 4], [3, 2, 1, 4], [0, 2, 3, 4]]),
    "happy": ("major", [[0, 4, 5, 3], [0, 3, 4, 3], [3, 0, 4, 5]]),
    "epic": ("harmonic minor", [[0, 5, 3, 4], [0, 3, 4, 4], [0, 5, 6, 4]]),
    "mysterious": ("harmonic minor", [[0, 1, 0, 6], [0, 5, 4, 4], [0, 3, 1, 4]]),
}
MOOD_WORDS = {
    "dark": ["dark", "evil", "menacing", "night", "grim", "street", "cold", "gritty", "villain", "spooky", "scary", "horror"],
    "sad": ["sad", "pain", "lonely", "cry", "tears", "heartbreak", "miss", "grief", "depressed", "rain"],
    "emotional": ["emotional", "deep", "story", "struggle", "real", "reflective", "nostalgic", "memories"],
    "hype": ["hype", "turn up", "party", "bounce", "bouncy", "energy", "banger", "club", "lit", "crazy"],
    "aggressive": ["aggressive", "angry", "hard", "rage", "war", "battle", "diss", "violent", "mean"],
    "chill": ["chill", "relax", "smooth", "lazy", "laid back", "mellow", "study", "calm", "vibe", "sunday"],
    "romantic": ["love", "romantic", "girl", "sexy", "slow jam", "late night", "valentine", "baby"],
    "happy": ["happy", "summer", "sunny", "feel good", "uplifting", "joy", "celebrate", "fun"],
    "epic": ["epic", "cinematic", "triumph", "victory", "king", "boss", "anthem", "orchestral", "motivat"],
    "mysterious": ["mysterious", "mystery", "eerie", "dream", "trippy", "haunting", "ancient", "egypt", "arabic"],
}

# Style-specific melodic phrasing profiles:
#   steps: preferred onset steps in a 16-step bar
#   len_range: (min_len, max_len) in 16th steps
#   rest_bar: whether bar 2 / bar 4 intentionally leaves >= 6 steps of vocal breathing room
#   octave_shift: relative octave offset from default octave=5
STYLE_MELODY_PROFILES = {
    "country": dict(steps=[0, 2, 4, 6, 8, 10, 12, 14], len_range=(2, 7), rest_bar=True, max_leap=4),
    "drill": dict(steps=[0, 3, 6, 8, 10, 14], len_range=(2, 5), rest_bar=True, max_leap=3),
    "westcoast": dict(steps=[0, 6, 8, 12], len_range=(5, 12), rest_bar=True, max_leap=4),
    "detroit": dict(steps=[0, 2, 3, 6, 8, 10, 11, 14], len_range=(1, 2), rest_bar=False, max_leap=3),
    "phonk": dict(steps=[0, 3, 6, 8, 10, 12, 14], len_range=(1, 3), rest_bar=False, max_leap=4),
    "rage": dict(steps=[0, 3, 6, 8, 11, 12, 14], len_range=(2, 4), rest_bar=False, max_leap=5),
    "melodic_trap": dict(steps=[0, 2, 4, 6, 8, 10, 12], len_range=(2, 6), rest_bar=True, max_leap=4),
    "pluggnb": dict(steps=[0, 3, 6, 8, 10, 14], len_range=(3, 7), rest_bar=True, max_leap=4),
    "rnb": dict(steps=[0, 3, 6, 8, 12], len_range=(4, 10), rest_bar=True, max_leap=4),
    "lofi": dict(steps=[0, 4, 6, 10, 12], len_range=(4, 9), rest_bar=True, max_leap=3),
    "boombap": dict(steps=[0, 3, 6, 10, 12], len_range=(2, 6), rest_bar=True, max_leap=4),
    "afro": dict(steps=[0, 3, 6, 10, 12, 14], len_range=(2, 4), rest_bar=True, max_leap=4),
    "latin_trap": dict(steps=[0, 3, 6, 10, 12], len_range=(2, 5), rest_bar=True, max_leap=4),
    "jersey": dict(steps=[0, 4, 8, 11, 14], len_range=(1, 3), rest_bar=False, max_leap=4),
    "pop": dict(steps=[0, 4, 6, 8, 12, 14], len_range=(2, 6), rest_bar=True, max_leap=4),
    "trap": dict(steps=[0, 3, 6, 8, 10, 12, 14], len_range=(2, 6), rest_bar=True, max_leap=4),
}


def scale_notes(root, scale):
    return [(root + i) % 12 for i in SCALES.get(scale, SCALES["minor"])]


@lru_cache(maxsize=96)
def scale_names(root, scale):
    """Spell each diatonic letter once, using the simpler enharmonic key."""
    letters, naturals = "CDEFGAB", (0, 2, 4, 5, 7, 9, 11)
    pitches = scale_notes(root, scale)
    choices = []
    for first in range(7):
        staff = [(first+i) % 7 for i in range(7)]
        shifts = [(n-naturals[j]+6) % 12-6 for n, j in zip(pitches, staff)]
        # Avoid double accidentals. Prefer Eb minor and F# major on ties.
        cost = sum(d*d for d in shifts), bool(shifts[0] > 0) != (scale == "major")
        names = tuple(letters[j] + "#"*d + "b"*(-d) for j, d in zip(staff, shifts))
        choices.append((cost, names))
    return min(choices)[1]


def key_name(root, scale):
    return f"{scale_names(root, scale.lower())[0]} {scale}"


def degree_pitch(root, scale, degree, octave=4):
    """Midi note of a scale degree (degree may go above 7 or below 0)."""
    s = SCALES.get(scale, SCALES["minor"])
    o, d = divmod(degree, len(s))
    return 12 * (octave + 1 + o) + root + s[d]


def in_register(note, low=24, high=108):
    """Fold by octave at a playback limit, keeping the pitch class intact."""
    return min(high-(high-note) % 12, max(low+(note-low) % 12, note))


def transpose_bass(notes, octaves):
    """Move the performed bass, including slides, within the playable register."""
    result = []
    for t, d, m, v, glide in notes:
        m = in_register(m + 12*octaves)
        if glide is not None:
            glide = in_register(glide + 12*octaves)
            m = in_register(m, glide-12, glide+12)
        result.append((t, d, m, v, glide if glide != m else None))
    return result


def set_octaves(plan, octaves):
    """Move editable notes together, remembering their writing register.

    The arranger chooses inversions, guitar positions and sung harmonies in
    the original register. A subsequent octave change moves the whole part.
    """
    result = dict(plan)
    old = result.pop("octaves", {})
    applied = {}
    # A downshift can fold two different 808 notes onto the same piano key
    # and collapse their slide. Keep both source patterns in the writing
    # register so that undoing the shift restores the original articulation.
    if "bass" not in plan.get("edited_parts", ()):
        bass = max(-1, min(5, int(octaves.get("bass", 0))))
        if bass:
            applied["bass"] = bass
    for part in ("chords", "melody", "counter"):
        notes = plan.get(part)
        if not notes or part in plan.get("edited_parts", ()):
            continue
        current, wanted = int(old.get(part, 0)), int(octaves.get(part, 0))
        if current != wanted:
            # Stop the entire part at the keyboard edge; folding just the
            # highest note would change the inversion on the return trip.
            low = min(n[2] for n in notes)
            high = max(n[2] for n in notes)
            delta = min((108-high)//12, max(-((low-24)//12), wanted-current))
            result[part] = [(t, d, m+12*delta, v) for t, d, m, v in notes]
            wanted = current+delta
        if wanted:
            applied[part] = wanted
    if applied:
        result["octaves"] = applied
    return result


def chord(root, scale, degree, size=3, octave=4):
    return [degree_pitch(root, scale, degree + 2 * k, octave) for k in range(size)]


def _quality(degree, style, size, quality):
    """Share Auto's extension between the player and chart."""
    q = (quality or "auto").lower()
    if q == "auto":
        if style in ("rnb", "lofi", "pluggnb"):
            q = "9th"
        elif style in ("boombap", "westcoast"):
            q = "7th"
        elif style in ("rage", "phonk", "jersey"):
            q = "power"
        elif style in ("trap", "melodic_trap", "drill"):
            q = "sus2" if (degree % 7) in (0, 4) and size >= 3 else "triad"
        else:
            q = "7th" if size >= 4 else "triad"
    return q


def voice_chord(root, scale, degree, style="trap", size=3, octave=4, quality="auto"):
    """Build in-scale chord voicings (min9, maj7, suspensions, power chords and shells)."""
    q = _quality(degree, style, size, quality)
    if q == "power":
        degs = [degree, degree + 4, degree + 7]
    elif q == "sus2":
        degs = [degree, degree + 1, degree + 4]
    elif q == "sus4":
        degs = [degree, degree + 3, degree + 4]
    elif q == "add9":
        degs = [degree, degree + 2, degree + 4, degree + 8]
    elif q == "6th":
        degs = [degree, degree + 2, degree + 4, degree + 5]
    elif q == "6/9":
        # Keep the guide tones under one hand. Leave the fifth to the band.
        degs = [degree, degree + 2, degree + 5, degree + 8]
    elif q == "9th":
        # Lush shell/drop-2 9th voicing (root, 3rd, 7th, 9th — omits muddy 5th when 4-note)
        degs = [degree, degree + 2, degree + 6, degree + 8]
    elif q == "7th":
        degs = [degree, degree + 2, degree + 4, degree + 6]
    else:
        degs = [degree, degree + 2, degree + 4]
    return sorted({degree_pitch(root, scale, d, octave) for d in degs})


def chord_symbol(root, scale, degree, quality="auto", style="trap"):
    """Roman numeral and chord name, including modal alterations in the score."""
    r_midi = degree_pitch(root, scale, degree, 4)
    r_name = scale_names(root, scale)[degree % 7]
    second, third, fourth, fifth, sixth, seventh = (degree_pitch(root, scale, degree+i)-r_midi
                                                    for i in range(1, 7))
    roman = ("I", "II", "III", "IV", "V", "VI", "VII")[degree % 7]
    if third == 3:
        roman = roman.lower()
    roman += {6: "°", 8: "+"}.get(fifth, "")
    q = _quality(degree, style, 3, quality)
    altered = {6: "(b5)", 8: "(#5)"}.get(fifth, "")
    if q == "power":
        suf = {6: "(b5,no3)", 8: "(#5,no3)"}.get(fifth, "5")
    elif q == "sus2":
        suf = {1: "sus(b2)", 2: "sus2", 3: "m"}[second] + altered
    elif q == "sus4":
        suf = {4: "sus(b4)", 5: "sus4", 6: "sus(#4)"}[fourth] + altered
    elif q in ("add9", "6th", "6/9"):
        # Use the actual scale intervals, including the minor sixth on a
        # natural-minor tonic. Add9 has a fifth and no seventh; 6/9 omits it.
        base = "m" if third == 3 else ""
        ninth = {1: "b9", 2: "9", 3: "#9"}[second]
        if q == "add9":
            suf = base + ("add9" if second == 2 and not base else f"(add{ninth})") + altered
        elif q == "6th":
            suf = base + ("6" if sixth == 9 else "(addb6)") + altered
        elif sixth == 9:
            suf = base + ("6/9" if second == 2 else f"6(add{ninth})")
        else:
            suf = base + f"(addb6,{ninth})"
    elif q in ("7th", "9th"):
        # A ninth shell omits the fifth. Its upper note may be a flat
        # ninth, and harmonic minor has a major seventh over the tonic.
        base = ("dim" if seventh == 9 else "mMaj" if seventh == 11 and third == 3
                else "maj" if seventh == 11 else "m" if third == 3 else "")
        if q == "9th":
            suf = base + {1: "7(b9)", 2: "9", 3: "7(#9)"}[second]
        elif fifth == 6:
            suf = "dim7" if seventh == 9 else "m7b5"
        else:
            suf = base + "7" + altered
    else:
        suf = {6: "dim", 8: "aug"}.get(fifth, "m" if third == 3 else "")
    return f"{roman} · {r_name}{suf}"


def voice_lead(prev, notes):
    """Choose the inversion of `notes` closest to `prev` with common-tone retention."""
    if not prev:
        # Transpose together so that a ninth doesn't fold onto the root.
        shift = 12 * round((61 - sum(notes) / len(notes)) / 12)
        return sorted(n + shift for n in notes)
    best, bscore = notes, 1e9
    center = sum(prev) / len(prev)
    prev_pcs = set(prev)
    base = sorted(notes)
    for inv in range(len(base)):
        v = sorted(base[inv:] + [n + 12 for n in base[:inv]])
        # A high root plus a seventh or ninth can sit more than two octaves
        # above the previous voicing. Search around that voicing's register.
        middle = 12 * round((center - sum(v)/len(v))/12)
        for shift in (middle - 12, middle, middle + 12):
            w = [n + shift for n in v]
            if not (45 <= min(w) and max(w) <= 81) or len(set(w)) != len(w):
                continue
            common = len(prev_pcs & set(w))
            move = sum(min(abs(a - b) for b in prev) for a in w)
            score = abs(sum(w) / len(w) - center) + 0.32 * move - 0.65 * common + 0.2 * abs(sum(w) / len(w) - 61)
            if score < bscore:
                best, bscore = w, score
    return best


def pick_progression(mood, rng, learned=None, learn_weight=0.0):
    """learned: {"0-5-3-4": weight}; mixes the Beat Brain's favourite moves with the mood's."""
    scale, progs = MOODS.get(mood, MOODS["dark"])
    pool = [(p, 1.0) for p in progs]
    if learned and learn_weight > 0:
        tot = sum(max(w, 0) for w in learned.values()) or 1
        for k, w in learned.items():
            try:
                pool.append(([int(v) for v in k.split("-")], len(progs) * learn_weight * max(w, 0) / tot * 2))
            except ValueError:
                pass
    r = rng.random() * sum(w for _, w in pool)
    for p, w in pool:
        r -= w
        if r <= 0:
            return list(p)
    return list(pool[0][0])


def chord_track(root, scale, prog, bars, rng, rhythm="sustain", size=4, octave=4, style="trap",
                qualities=None, humanize=0.0, has808=False):
    """Chords as notes. rhythm: sustain | stabs | arp | pulse | broken | syncopated."""
    out = []
    prev = None
    hum = max(0.0, min(1.0, float(humanize or 0.0)))
    for b in range(bars):
        deg = prog[b % len(prog)]
        qual = qualities[b % len(qualities)] if qualities else "auto"
        raw_notes = voice_chord(root, scale, deg, style=style, size=size, octave=octave, quality=qual)
        notes = voice_lead(prev, raw_notes)
        prev = notes
        s0 = b * 16
        strum = 0.16 * hum
        if rhythm == "stabs":
            hits = [0, 3, 6, 10] if rng.random() < 0.5 else [0, 6, 8, 14]
            for h_idx, h in enumerate(hits):
                v_base = 84 if h_idx == 0 else 72
                for k, n in enumerate(notes):
                    out.append((round(s0 + h + k * strum * 0.6, 3), 2, n, v_base))
        elif rhythm == "syncopated":
            hits = [0, 3, 6, 11, 14] if b % 2 == 0 else [0, 3, 8, 11]
            for idx, h in enumerate(hits):
                v_base = 86 if idx == 0 else 74
                for k, n in enumerate(notes):
                    out.append((round(s0 + h + k * strum * 0.5, 3), 2, n, v_base))
        elif rhythm == "broken":
            # True chord root in lower register (never an arbitrary inversion note!)
            bass_n = degree_pitch(root, scale, deg, octave - 1)
            while bass_n < (48 if has808 else 43):
                bass_n += 12
            while bass_n >= min(notes):
                bass_n -= 12
            if bass_n < 36:
                bass_n += 12
            if bass_n in notes:
                # The left hand is already holding this key. Put the
                # arpeggiated root above it so its note-off cannot cut the pedal.
                notes = sorted(n+12 if n == bass_n else n for n in notes)
            out.append((s0, 8, bass_n, 78))
            out.append((s0 + 8, 8, bass_n, 72))
            pat = [0, 1, 2, 1, 3 % len(notes), 2, 1, 2]
            for i, p_idx in enumerate(pat):
                n = notes[p_idx % len(notes)]
                out.append((s0 + i * 2, 3, n, 82 if i % 4 == 0 else 68))
        elif rhythm == "arp":
            order = notes if len(notes) > 3 else notes + [notes[0] + 12]
            for i in range(8):
                out.append((s0 + 2 * i, 2, order[i % len(order)], 70 + 12 * (i % 4 == 0)))
        elif rhythm == "pulse":
            for i in range(4):
                v_base = 82 if i == 0 else 70
                for k, n in enumerate(notes):
                    out.append((round(s0 + 4 * i + k * strum * 0.4, 3), 3, n, v_base))
        else:
            for k, n in enumerate(notes):
                st_off = round(k * strum, 3)
                out.append((s0 + st_off, max(4, round(16 - st_off, 3)), n, 76 if k in (0, len(notes) - 1) else 70))
    return out


def play_chords(notes, sound, amount, bpm):
    """Shape generated chords at the note level, so MIDI and the piano roll keep the phrasing."""
    if not sound.startswith("live:") or not amount:
        return notes
    from itertools import groupby
    guitar = sound in ("live:clean", "live:guitar", "live:nylon", "live:jazzgtr",
                       "live:stickgtr", "live:banjo", "live:steelgtr", "live:twang")
    amount = min(1., max(0., float(amount)))
    # Express a pick stroke in seconds independently of the sequencer tempo.
    spacing = min(.022, .042 * amount) * bpm / 15.
    out = []
    for step, group in groupby(sorted(notes), key=lambda nt: round(nt[0])):
        stroke = list(group)
        up = guitar and step % 4 != 0
        if up:
            stroke.sort(key=lambda nt: -nt[2])
        for i, (s, d, key, velocity) in enumerate(stroke):
            if guitar and len(stroke) > 1:
                # Keep each string in the same swing subdivision.
                offset = i * min(spacing, (.085 if step % 2 else .42) / (len(stroke) - 1))
                s = round(step + offset, 4)
                d = max(.18, d - offset)
            accent = 6 if i == 0 else 2 if i == len(stroke)-1 else -4
            if step % 4:
                accent -= 4
            if step % 16 == 0:
                accent += 6
            velocity = round(velocity + accent * min(1., amount * 3))
            out.append((s, round(d, 4), key, min(127, max(1, velocity))))
    return out


# ---------------------------------------------------------------- melody
def _rhythm_motif(rng, density, learned=None, style="trap", leave_rest=False):
    """One bar of melody onsets on the 16-step grid, tailored to `style`."""
    prof = STYLE_MELODY_PROFILES.get(style, STYLE_MELODY_PROFILES["trap"])
    if learned and rng.random() < 0.45:
        keys = list(learned)
        w = [max(learned[k], 0.01) for k in keys]
        pat = rng.choices(keys, w)[0]
        steps = [i for i, c in enumerate(pat) if c == "x"]
        if steps:
            if leave_rest:
                steps = [s for s in steps if s <= 10] or [steps[0]]
            return steps
    pref = list(prof["steps"])
    weak = [s for s in range(16) if s not in pref and s % 2 == 0] + [5, 7, 9, 11, 13, 15]
    n = max(2, int(round(2 + density * 5.5 + rng.uniform(-0.8, 0.8))))
    if style in ("westcoast", "rnb", "lofi"):
        n = max(2, min(4, n))
    steps = {pref[0] if pref else 0}
    attempts = 0
    while len(steps) < n and attempts < 24:
        attempts += 1
        cand = rng.choice(pref if rng.random() < 0.78 else weak)
        if leave_rest and cand >= 11:
            continue
        steps.add(cand)
    return sorted(steps)


def melody(root, scale, prog, bars, rng, density=0.5, octave=5, learned_rhythms=None, learned_intervals=None,
           motif_bars=2, style="trap", mood="dark"):
    """Style-aware hook melody: 2-bar motif with genuine A -> A' variation and vocal breathing space."""
    prof = STYLE_MELODY_PROFILES.get(style, STYLE_MELODY_PROFILES["trap"])
    min_ln, max_ln = prof["len_range"]
    max_leap = prof["max_leap"]
    motif = [
        _rhythm_motif(rng, density, learned_rhythms, style=style, leave_rest=(prof["rest_bar"] and mb == motif_bars - 1))
        for mb in range(motif_bars)
    ]
    out = []
    last_deg = rng.choice([0, 2, 4])
    contour = [rng.choice([-1, 1]) for _ in range(motif_bars)]
    phrase = {}
    for b in range(bars):
        mb = b % motif_bars
        cyc = (b // motif_bars) % 4               # A A' A B
        chord_deg = prog[b % len(prog)]
        tones = {chord_deg % 7, (chord_deg + 2) % 7, (chord_deg + 4) % 7}
        # Exact motif recall on A (cyc == 0 after first pass, and cyc == 2)
        if cyc in (0, 2) and mb in phrase:
            for (st, ln, deg, vel) in phrase[mb]:
                out.append((b * 16 + st, ln, degree_pitch(root, scale, deg, octave), vel))
            continue
        # A' (cyc == 1): derive directly from A's motif on bar 0, varying the tail of bar 1!
        if cyc == 1 and mb in phrase:
            src_bar = phrase[mb]
            if mb == 0 or len(src_bar) <= 1:
                for (st, ln, deg, vel) in src_bar:
                    out.append((b * 16 + st, ln, degree_pitch(root, scale, deg, octave), vel))
                if src_bar:
                    last_deg = src_bar[-1][2]
                continue
            keep_n = max(1, len(src_bar) - 2)
            for (st, ln, deg, vel) in src_bar[:keep_n]:
                out.append((b * 16 + st, ln, degree_pitch(root, scale, deg, octave), vel))
                last_deg = deg
            for (st, ln, _old_deg, vel) in src_bar[keep_n:]:
                cands = [d for d in range(last_deg - 3, last_deg + 4) if d % 7 in tones and -3 <= d <= 9] or [chord_deg]
                deg = rng.choice(cands)
                last_deg = deg
                out.append((b * 16 + st, ln, degree_pitch(root, scale, deg, octave), vel))
            continue

        steps = motif[mb]
        if cyc == 3 and rng.random() < 0.85:      # B turnaround phrase
            steps = _rhythm_motif(rng, density * 0.9, learned_rhythms, style=style, leave_rest=prof["rest_bar"])
        notes_b = []
        for i, st in enumerate(steps):
            nxt = steps[i + 1] if i + 1 < len(steps) else (12 if (prof["rest_bar"] and mb == motif_bars - 1) else 16)
            avail = max(1, nxt - st)
            ln = max(1, min(avail, rng.randint(min_ln, max_ln)))
            if st in (0, 8) or st % 4 == 0:
                cands = [d for d in range(last_deg - max_leap, last_deg + max_leap + 1) if d % 7 in tones]
            else:
                cands = list(range(last_deg - min(2, max_leap), last_deg + min(2, max_leap) + 1))
            if learned_intervals and rng.random() < 0.45:
                iv = _sample_interval(rng, learned_intervals, last_deg)
                if iv is not None:
                    cands = [last_deg + iv] + cands
            cands = [d for d in cands if -3 <= d <= 9] or [0]
            w = [1.0 / (1 + abs(d - last_deg)) * (1.5 if (d - last_deg) * contour[mb] > 0 else 1.0) for d in cands]
            deg = rng.choices(cands, w)[0]
            last_deg = deg
            vel = 96 if st % 4 == 0 else (86 if st % 2 == 0 else 76)
            notes_b.append((st, ln, deg, vel))
            out.append((b * 16 + st, ln, degree_pitch(root, scale, deg, octave), vel))
        if cyc == 0:
            phrase[mb] = notes_b
    return out


def fit_hook(notes, chords, bars, vocal_pocket=True):
    """Keep the rhythmic signature of a motif while resolving its accents over changing harmony."""
    harmony = [set() for _ in range(bars)]
    for st, _, midi, _ in chords:
        harmony[int(st // 16) % bars].add(midi % 12)
    # Transpose the entire phrase, preserving intervals, out of the piercing upper register.
    pitches = sorted(n[2] for n in notes)
    if not pitches:
        return []
    shift = 12 * round((73 - pitches[len(pitches) // 2]) / 12)
    output = []
    for st, ln, midi, vel in notes:
        bar, slot = divmod(int(st), 16)
        pcs = harmony[bar % bars]
        midi += shift
        if pcs and (slot % 4 == 0 or ln >= 4) and midi % 12 not in pcs:
            last = output[-1][2] if output else midi
            midi = min((m for m in range(58, 88) if m % 12 in pcs),
                       key=lambda m: abs(m - midi) + .3 * abs(m - last))
        if vocal_pocket and bar % 2:
            # An actual rest for an answer, even in denser genres.
            if slot >= 13:
                continue
            ln = min(ln, 13 - slot)
        output.append((st, ln, midi, vel))
    return output


def counter_melody(root, scale, prog, bars, main_melody, rng, octave=5, style="trap"):
    """Complementary counter-melody / ear-candy arp that fills real occupied-interval gaps in `main_melody`."""
    busy_by_bar = {}
    mel_midi_at = {}
    for st, ln, m, _v in main_melody:
        s_start = int(st)
        s_end = max(s_start + 1, int(round(st + ln)))
        for s_abs in range(s_start, s_end):
            b, s_loc = divmod(s_abs, 16)
            busy_by_bar.setdefault(b, set()).add(s_loc)
            mel_midi_at[(b, s_loc)] = m

    if style in ("trap", "rage", "pluggnb", "jersey", "pop"):
        mode_pool = ["arp", "arp", "answer"]
    elif style in ("drill", "phonk", "detroit"):
        mode_pool = ["chime", "arp", "answer"]
    else:
        mode_pool = ["answer", "answer", "arp"]
    mode = rng.choice(mode_pool)
    use_oct = 5 if octave >= 6 and mode != "chime" else octave

    def _safe_pitch(b_idx, s_loc, deg_choices):
        active_m = mel_midi_at.get((b_idx, s_loc))
        for d in deg_choices:
            cand = degree_pitch(root, scale, d, use_oct)
            while cand > 88:
                cand -= 12
            if active_m is None or abs(cand - active_m) % 12 not in (0, 1, 11):
                return cand
        cand = degree_pitch(root, scale, deg_choices[0], use_oct)
        return cand - 12 if cand > 88 else cand

    out = []
    for b in range(bars):
        deg = prog[b % len(prog)]
        triad = [deg, deg + 2, deg + 4, deg + 6]
        busy = busy_by_bar.get(b, set())
        o = b * 16
        if mode == "arp":
            steps = [2, 6, 10, 14] if b % 2 == 0 else [2, 6, 8, 12, 14]
            for idx, s in enumerate(steps):
                if s in busy and (s + 1) in busy and rng.random() < 0.65:
                    continue
                rot = triad[idx % len(triad):] + triad[:idx % len(triad)]
                vel = 62 if s in busy else 78
                out.append((o + s, 2, _safe_pitch(b, s, rot), vel))
        elif mode == "answer":
            # True call-and-response in gaps where main melody is resting
            free_steps = [s for s in range(0, 16, 2) if s not in busy]
            cands = [s for s in free_steps if s >= 6] or free_steps or [10, 14]
            for idx, s in enumerate(cands[:3]):
                rot = triad[(idx + 1) % len(triad):] + triad[:(idx + 1) % len(triad)]
                out.append((o + s, 2, _safe_pitch(b, s, rot), 78))
        else:
            # Sparse atmospheric chimes placed on open beats
            s1 = 0 if 0 not in busy else (4 if 4 not in busy else 0)
            out.append((o + s1, 6, _safe_pitch(b, s1, [triad[2], triad[0]]), 74))
            if b % 2 == 1:
                s2 = 10 if 10 not in busy else 12
                out.append((o + s2, 4, _safe_pitch(b, s2, [triad[3], triad[1]]), 68))
    if not out:
        deg = prog[0]
        out.append((10, 2, degree_pitch(root, scale, deg + 2, 5), 74))
    # Leave the call intact. A reply can end before, but never on top of, the next lead note.
    replies = []
    for st, ln, midi, vel in out:
        bar, slot = divmod(st, 16)
        busy = busy_by_bar.get(bar, set())
        if slot in busy:
            continue
        stop = min([s for s in busy if s > slot] + [16])
        replies.append((st, min(ln, stop - slot), midi, vel))
    return replies or out[:1]


def _sample_interval(rng, table, last_deg):
    """table: {"-2": weight, "1": weight, ...} melody steps the Beat Brain has heard most."""
    if not table:
        return None
    keys = list(table)
    w = [max(table[k], 0.01) for k in keys]
    try:
        return int(rng.choices(keys, w)[0])
    except ValueError:
        return None


def melody_degrees(notes, root, scale):
    """Inverse of degree_pitch for learning: melody intervals in scale steps."""
    s = SCALES.get(scale, SCALES["minor"])
    out = []
    for _, _, m, _ in notes:
        pc = (m - root) % 12
        best = min(range(len(s)), key=lambda i: min(abs(s[i] - pc), 12 - abs(s[i] - pc)))
        out.append((m - root) // 12 * 7 + best)
    return out


def bass_line(root, scale, prog, bars, kick_steps_by_bar, rng, octave=1, glide=0.3, style="808", beat_style="trap"):
    """808 / bass notes that lock to the kick, follow the chord roots, and perform genre-authentic slides.
    Returns notes with an extra 5th field: glide target midi or None."""
    out = []
    for b in range(bars):
        deg = prog[b % len(prog)]
        n = degree_pitch(root, scale, deg, octave)
        n = 29 + (n - 29) % 12  # F1–E2, instead of a sub that can jump into the chord register
        third = degree_pitch(root, scale, deg + 2, octave) - degree_pitch(root, scale, deg, octave)
        fifth = degree_pitch(root, scale, deg + 4, octave) - degree_pitch(root, scale, deg, octave)
        raw_kicks = kick_steps_by_bar[b % len(kick_steps_by_bar)] or [0]
        # Jersey Club has 5 fast kicks per bar; anchor 808s on strong beats so sub stays clean
        if beat_style == "jersey" and style == "808":
            kicks = [s for s in raw_kicks if s in (0, 8)] or [raw_kicks[0]]
            if b % 4 == 3 and 12 in raw_kicks:
                kicks.append(12)
        else:
            kicks = list(raw_kicks)
        for i, st in enumerate(kicks):
            nxt = kicks[i + 1] if i + 1 < len(kicks) else 16
            ln = max(1, nxt - st)
            note = n
            g = None
            if beat_style == "drill" and style == "808" and st >= 10 and rng.random() < glide:
                # Signature UK Drill high octave/fifth slide gesture on late-bar syncopations
                note = n + rng.choice([12, fifth, 12])
                g = n
                ln = min(ln, 3)
            elif style == "808" and i > 0 and rng.random() < glide and ln >= 2:
                g = n + rng.choice([12, fifth, fifth - 12 if n >= 34 else fifth, 12])
            elif i > 0 and rng.random() < 0.22:
                note = n + rng.choice([12, fifth, third])
            # Turnaround lead-in note on final bar's last hit
            if style == "808" and glide and b % 4 == 3 and i == len(kicks) - 1 and i > 0 and rng.random() < glide:
                next_deg = prog[(b + 1) % len(prog)]
                lead_n = degree_pitch(root, scale, next_deg, octave)
                g = 29 + (lead_n - 29) % 12
            # Short pickups and final releases let the following downbeat breathe.
            gate = 0.76 if style == "bass" else (0.88 if i == 0 else 0.72)
            if g is None:
                ln = round(min(ln * gate, 10 if style == "808" else 7), 3)
            out.append((b * 16 + st, ln, note, 110 if st % 8 == 0 else 96, g if g != note else None))
    return out


def new_rng(seed):
    return random.Random(seed)
