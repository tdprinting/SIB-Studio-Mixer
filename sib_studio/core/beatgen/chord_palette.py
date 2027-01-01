"""Color a new progression or read an explicit, one-chord-per-bar chart."""
from __future__ import annotations

from functools import lru_cache
import random
import re

from . import theory


_CHART = re.compile(r"\b(?:chords?|(?:chord )?progression)\s*[:=]\s*", re.I)
_LETTER = re.compile(r"([A-Ga-g])([#b]?)([a-zA-Z0-9()/,+#]*)$")
_SYMBOL = re.compile(r"[a-g][#b♯♭]?(?:(?:maj(?:or)?|min(?:or)?|mmaj|m|dim|aug|sus|add|madd)?"
                     r"(?:\d+(?:/\d+)?(?:b5)?)?(?:\([^()]*\))*)"
                     r"(?=$|[\s,|–—→;.!?\-])", re.I)
_SEPARATOR = re.compile(r"[ \t,|–—→\-]+")
_NOTES = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
_COLORS = (
    ("triad", r"triads?|simple chords|no (?:chord )?extensions?"),
    ("6/9", r"6/9|six[ -]nine chords?"),
    ("add9", r"add[ -]?9|added (?:ninth|9th)s?"),
    ("sus4", r"sus[ -]?4|suspended (?:fourths?|chords?)|suspensions?"),
    ("sus2", r"sus[ -]?2|suspended seconds?"),
    ("6th", r"(?:sixth|6th) chords?|sixths|6ths"),
    ("7th", r"(?:seventh|7th) chords?|sevenths|7ths"),
    ("9th", r"(?:ninth|9th) chords?|ninths|9ths"),
    ("power", r"power chords?"),
    ("rich", r"(?:rich|lush|dreamy|soulful|jazzy|extended|colorful|colourful) "
             r"(?:(?:piano|guitar|keyboard) )?(?:chords?|voicings?|harmony)"),
)
_NEGATIVE = re.compile(r"\b(?:no|without|skip|avoid|remove|leave out|(?:do not|don't) (?:use|want)) "
                       r"(?:(?:the|any) )?(?:(?:major|minor) )?$")
_MORE = re.compile(r"\s*(?:,\s*(?:(?:and|or|nor) )?|(?:and|or|nor) )(?:(?:major|minor) )?")


def _plain_chart(text):
    """Without a colon, require two consecutive capitalized chord symbols."""
    for label in re.finditer(r"\b(?i:chords|(?:chord )?progression)[ \t]+(?=[A-G])", text):
        first = _SYMBOL.match(text, label.end())
        gap = first and _SEPARATOR.match(text, first.end())
        second = gap and _SYMBOL.match(text, gap.end())
        if second and second[0][0].isupper():
            return label


def split(text, *, validate=True):
    """Read a labelled chart. Preserve the surrounding directions and tempo."""
    match = _CHART.search(text or "")
    plain = not match
    if plain:
        match = _plain_chart(text or "")
        if not match:
            return text, ()
    pos = match.end()
    symbols = []
    while True:
        sep = _SEPARATOR.match(text, pos)
        start = sep.end() if sep else pos
        item = _SYMBOL.match(text, start)
        if (item and item[0].lower() == "a" and sep and ("," in sep[0] or plain and item[0] == "a")
                and re.match(r"\s+[a-z]{2,}", text[item.end():], re.I)
                and not _SYMBOL.match(text, item.end()+1)):
            break  # "chords: G D Em C, a clean guitar"
        if not item:
            # A bar line followed by an unknown symbol is an incomplete
            # chart. Never silently drop a problem bar or a bass inversion.
            if validate and start < len(text) and (
                    re.match(r"[a-g][#b♭♯]?(?:[0-9/]|(?:m|maj|min)\d)", text[start:], re.I)
                    or symbols and sep and re.search(r"[|–—→\-]", sep[0])
                    and text[start] not in ";.!?\n,"):
                raise ValueError("Check the chord after the separator. Use names such as F#m7, Dadd9 or Asus4.")
            break
        symbols.append(item[0])
        pos = item.end()
    if not symbols:
        return text, ()
    if validate and len(symbols) not in (1, 2, 4, 8):
        raise ValueError("Give 1, 2, 4 or 8 chords, one per bar. For example: chords: Am | F | C | G")
    # In "felt piano chords Gm Eb Cm F" the word chords assigns a role.
    keep = match.end() if plain else match.start()
    return text[:keep]+" "+text[pos:], tuple(symbols*2 if len(symbols) == 1 else symbols)


def _suffix(value):
    value = re.sub(r"^M(?=[79]|$)", "maj", value).lower().replace("(", "").replace(")", "")
    if value in ("maj", "major"):
        return ""
    return re.sub(r"^min(?:or)?", "m", value)


@lru_cache(maxsize=35)
def _labels(scale, degree):
    """Invert the chord card labels, including modal alterations and extensions."""
    name = theory.scale_names(0, scale)[degree]
    labels = {}
    for quality in theory.CHORD_QUALITIES[1:]:
        symbol = theory.chord_symbol(0, scale, degree, quality).split(" · ")[1]
        labels.setdefault(_suffix(symbol[len(name):]), quality)
    return labels


def resolve(symbols, root=None, scale=None, *, preferred="minor"):
    """Accept a chart only if the band can play every supplied pitch in one key."""
    steps = []
    for symbol in symbols:
        match = _LETTER.fullmatch(symbol.replace("♭", "b").replace("♯", "#"))
        if not match:
            raise ValueError(f"Check the chord {symbol}. Use a chord name such as F#m7, Dadd9 or Asus4.")
        pc = _NOTES[match[1].lower()] + {"": 0, "#": 1, "b": -1}[match[2]]
        steps.append((pc % 12, _suffix(match[3])))
    # For ambiguous loops prefer the requested mode, then a tonic in the
    # opening or closing bar. Match the whole chart before choosing a key.
    roots = [root] if root is not None else list(dict.fromkeys([steps[0][0], steps[-1][0], *range(12)]))
    modes = [scale] if scale else list(dict.fromkeys([preferred, "major", "minor", *theory.SCALES]))
    matches = []
    for key in roots:
        for mode in modes:
            if mode not in theory.SCALES:
                continue
            pitches = theory.scale_notes(key, mode)
            if any(pc not in pitches for pc, _ in steps):
                continue
            degrees = [pitches.index(pc) for pc, _ in steps]
            qualities = [_labels(mode, d).get(s) for d, (_, s) in zip(degrees, steps)]
            if all(qualities):
                fit = (mode in ("major", "minor", preferred), degrees[0] == 0, degrees[-1] == 0,
                       mode == preferred, 0 in degrees)
                matches.append((fit, (key, mode, degrees, qualities)))
    if not matches:
        raise ValueError("These chords need to fit one available scale. Check the chord names and key, "
                         "or set Key to Auto. Example: chords: Am7 | Fmaj7 | Cadd9 | Gsus4")
    return max(matches, key=lambda x: x[0])[1]


def requests(text):
    """A negative request also rules out the same extension on an automatic take."""
    text = " ".join((text or "").lower().replace("’", "'").split())
    blocked = set()
    wanted = None
    # Consume the whole expression: the ninth in "no added ninths" is
    # part of the same request, not a second instruction to play ninths.
    last = None
    for match in _REQUEST.finditer(text):
        quality = _COLORS[int(match.lastgroup[1:])][0]
        if (_NEGATIVE.search(text[:match.start()])
                or last is not None and _MORE.fullmatch(text[last:match.start()])):
            if quality == "rich":
                blocked.update(("7th", "9th", "add9", "6th", "6/9"))
            elif quality == "sus4" and match[0].startswith(("suspended chord", "suspension")):
                blocked.update(("sus2", "sus4"))
            else:
                # A ninth chord contains a seventh. An added ninth doesn't.
                blocked.update({"9th": ("9th", "add9", "6/9"), "7th": ("7th", "9th"),
                                "6th": ("6th", "6/9")}.get(quality, (quality,)))
            last = match.end()
            continue
        last = None
        if wanted is None or wanted == "rich":
            wanted = quality
    return wanted, blocked


_REQUEST = re.compile(r"\b(?:"+"|".join(f"(?P<q{i}>{p})" for i, (_, p) in enumerate(_COLORS))+r")\b")


# These four-bar turns keep the semitone *between* bass notes. In Phrygian
# the major flat II falls home, Dorian has a major IV and harmonic minor
# can hold its major dominant. A diminished fifth makes a poor long pedal.
MODAL_TURNS = {
    "phrygian": ((1, 1, 3, 1), (3, 3, 5, 1), (5, 6, 3, 1), (6, 3, 1, 1),
                 (2, 2, 6, 1), (1, 5, 6, 3), (5, 3, 1, 6), (3, 1, 6, 1)),
    "dorian": ((3, 3, 1, 6), (1, 1, 3, 6), (6, 3, 1, 3), (2, 6, 3, 3),
               (1, 3, 6, 4), (6, 6, 1, 3), (3, 1, 4, 6), (4, 6, 2, 3)),
    "harmonic minor": ((5, 5, 3, 4), (3, 3, 5, 4), (4, 0, 3, 4), (3, 0, 5, 4),
                       (5, 3, 4, 4), (4, 4, 5, 3), (3, 5, 0, 4), (5, 0, 3, 4)),
}
_MODAL_CADENCE = {"phrygian": (1, 1), "dorian": (5, 3), "harmonic minor": (6, 4)}


def modal_vamp(scale, progression, seed):
    """Adapt a mood's automatic bass centers to the actual mode of the take."""
    # Keep the duration of a repeated chord and the two sides of a vamp
    # distinct. Leave fixed charts and the user's learned progressions alone.
    paths = MODAL_TURNS[scale]
    stable = {n for path in paths for n in path} | {0}
    missing = sorted(set(progression) - stable)
    result = list(progression)
    for degree in missing:
        neighbors = {result[(i+j) % len(result)] for i, n in enumerate(result)
                     if n == degree for j in (-1, 1)}
        candidates = sorted(stable - neighbors or stable)
        replacement = candidates[(seed//17 + degree) % len(candidates)]
        result = [replacement if n == degree else n for n in result]
    if len(result) == 4:
        # A generic minor vamp can miss the one note that tells the modes
        # apart. Answer the opening bass instead of changing its first note.
        tone, chord = _MODAL_CADENCE[scale]
        if len(set(result)) == 1:
            result[-1] = chord if chord != result[0] else 0
        elif not any((tone-n) % 7 in (0, 2, 4) for n in result):
            places = [i for i in (1, 2, 3) if result[i] in (result[i-1], result[(i+1) % 4])]
            result[random.Random(seed ^ 0x5357).choice(places or [2, 3])] = chord
    return result


def modal_turn(plan, bar):
    """A different four-bar response at the switch, bridge and pre-hook."""
    if bar.role == "Outro":
        return _MODAL_CADENCE[plan["scale"]][1] if bar.i == bar.size-2 else None
    if bar.role == "Bridge" and (plan.get("rap") or {}).get("lane") == "bars":
        # Keep the singer's cadence over the original one-bar changes.
        # Substitute only where a diminished or augmented triad would be
        # held for two bars under the long opening line.
        route = plan["design"]["bridge"]
        early = bar.i < bar.size-4
        i = (bar.i//2+1) % 3 if early else (bar.i-bar.size) % 4
        if early or i and route[i] == route[i-1]:
            root = theory.degree_pitch(0, plan["scale"], route[i])
            if theory.degree_pitch(0, plan["scale"], route[i]+4)-root != 7:
                return _MODAL_CADENCE[plan["scale"]][1]
        return route[i]
    paths = MODAL_TURNS[plan["scale"]]
    start = plan["progression"][0]
    choices = [row for row in paths if row[0] != start and row[-1] != start]
    if len(choices) < 2:
        choices = [row for row in paths if row[0] != start]
    offset = {"Verse": 0, "Bridge": 1, "Pre-Hook": 2}[bar.role]
    turn = (plan["arrangement_seed"]//11 + offset + bar.i//8 + max(0, bar.visit-1)) % len(choices)
    path = choices[turn]
    if bar.role == "Verse":
        return path[bar.i % 4]
    # A longer breakdown gives the first two chords twice as much time.
    if bar.i < bar.size-4:
        return path[(bar.i//2+1) % 3]
    return path[(bar.i-bar.size) % 4]


def arrange(style, scale, progression, original, seed, wanted=None, blocked=(), *, automatic=True):
    """Place color tones where they connect to the next chord.

    The result is stored in chord_qualities. Replaying the take never
    reinterprets its description or consults the current automatic choices.
    """
    result = list(original)
    rng = random.Random(seed ^ 0xC043)
    candidates = []
    for i, degree in enumerate(progression):
        root = theory.degree_pitch(0, scale, degree)
        second, third, fourth, fifth, sixth = [theory.degree_pitch(0, scale, degree+j)-root
                                               for j in range(1, 6)]
        allowed = {"triad", "7th", "power"}
        if fifth == 7:
            if second == 2:
                allowed.update(("9th", "add9", "sus2"))
            if fourth == 5:
                allowed.add("sus4")
            if sixth == 9:
                allowed.add("6th")
                if second == 2:
                    allowed.add("6/9")
        if blocked:
            allowed.difference_update(blocked)
            if theory._quality(degree, style, 3, result[i]) in blocked:
                result[i] = "7th" if style == "rnb" and "7th" in allowed else "triad"
        if wanted and wanted != "rich":
            # Chord cards can request a deliberate alteration. A general
            # 'add9 chords' brief should never imply a flat ninth.
            result[i] = wanted if wanted in allowed else "7th" if wanted == "9th" and "7th" in allowed else "triad"
            continue
        if not automatic and wanted != "rich":
            continue
        following = progression[(i+1) % len(progression)]
        target = {(n-root) % 12 for n in theory.voice_chord(0, scale, following, quality="triad")}
        # Keep a Phrygian tonic grounded. The characteristic half step
        # belongs in the bass movement to the next chord.
        if second == 1:
            continue
        # Let the fourth fall into the third when a bass note repeats.
        # An open ninth can instead become a common tone on a new bass.
        if following == degree and i+1 < len(progression) and "sus4" in allowed:
            candidates.append((i, "sus4", 3.2))
        if "add9" in allowed and (third == 4 or wanted == "rich" and style != "country"):
            candidates.append((i, "add9", (2.6 if 2 in target else 1.) + .6*(style == "country")))
        if "6th" in allowed and style in ("country", "rnb") and 9 in target:
            candidates.append((i, "6th", 1.8))
        if "6/9" in allowed and third == 4 and (style == "rnb" or wanted == "rich"):
            candidates.append((i, "6/9", 1.5+.95*(9 in target)+.7*(2 in target)))
    if not candidates or not wanted and rng.random() < .36:
        return result
    # One connection per phrase on most takes. Leave the opening call
    # recognizable, and save another color for the response.
    used = set()
    limit = max(1, len(result)//(2 if wanted else 4))
    ranked = sorted(candidates, key=lambda n: n[2]+rng.random()*2.4-.8*(n[0] == 0), reverse=True)
    for i, quality, _ in ranked:
        if any(abs(j-i) <= 1 for j in used):
            continue
        result[i] = quality
        if quality == "sus4" and original[i+1] in ("sus2", "auto", "power"):
            result[i+1] = "7th" if style == "rnb" and "7th" not in blocked else "triad"
        used.add(i)
        if len(used) == limit:
            break
    return result


def available_color(style, scale, degree, quality, *, minor_resolution=0):
    """Avoid an automatic flat ninth ringing against this particular root.

    A diatonic second over V in natural minor is a half step, even if an
    earlier chord could use a whole-step suspension. Keep the degree and
    use its triad or seventh. Explicit colors are handled by the caller.
    """
    color = theory._quality(degree, style, 3, quality)
    # The leading tone of harmonic minor creates two special cases.
    # Over VI it gives a sharp ninth against the third. Over i it can
    # keep a dark color, but don't leave most automatic tonics hanging.
    if (minor_resolution == 1 and scale == "harmonic minor" and degree % 7 == 0
            and color in ("7th", "9th")):
        return "add9" if color == "9th" else "triad"
    fallback = {"9th": "7th", "6/9": "6th", "add9": "triad", "sus2": "triad"}
    if color in fallback:
        step = theory.degree_pitch(0, scale, degree+1) - theory.degree_pitch(0, scale, degree)
        if step == 1 or (minor_resolution and step != 2):
            return fallback[color]
    return quality


def substitution(plan, degree, original):
    """Keep a general voicing request through a bridge or verse key change."""
    design = plan.get("design") or {}
    wanted = design.get("chord_request")
    blocked = design.get("omit_colors")
    if not (wanted or blocked):
        if design.get("voice_leading") == 1:
            return available_color(plan["style"], plan["scale"], degree, original,
                                   minor_resolution=design.get("minor_resolution", 0))
        return original
    return arrange(plan["style"], plan["scale"], [degree], [original],
                   plan["arrangement_seed"]+degree, wanted, blocked or (), automatic=False)[0]


def guide_tones(plan, degree, quality, previous):
    """Pitches to retain when reducing the chart to two bows or a partial strum."""
    # Follow the actual preceding bar. A substitution, a masked part or a
    # cut before the chorus can interrupt a written two-bar suspension.
    degrees = {"sus4": (3,), "add9": (1,), "6th": (5,), "6/9": (5, 1)}.get(quality, ())
    if previous == (degree, "sus4") and quality not in ("sus4", "sus2", "power"):
        degrees = (2, *degrees)
    if (plan.get("fixed_harmony") or plan["design"].get("chord_request") == quality
            or plan["design"].get("country_harmony") == 1 and quality == "7th"):
        # A named extension belongs in the performance even if the bass
        # and melody players are both muted. The bass can carry the root.
        degrees += {"7th": (6,), "9th": (6, 1), "sus2": (1,)}.get(quality, ())
    return tuple(theory.degree_pitch(plan["root"], plan["scale"], degree+i) % 12 for i in degrees)


def piano_guides(strokes, bar, root):
    """Keep a named extension when a pianist simplifies the right hand.

    An arpeggio can repeat the fifth while missing the added note. Replace
    one doubling on that same subdivision, keeping the thumb and the pulse.
    A silent bar, a handwritten part and actual guitar fingerings stay intact.
    """
    if not bar.guides or not strokes:
        return strokes
    notes = list(strokes)
    for pc in bar.guides:
        played = [m % 12 for t, _, m, _ in notes if t < bar.cut]
        if pc in played:
            continue
        choices = []
        for i, (t, d, m, v) in enumerate(notes):
            if t >= bar.cut or m < 52 or m % 12 == root and t < .5:
                continue
            repeat = played.count(m % 12) > 1
            if m % 12 in bar.guides and not repeat:
                continue
            for pitch in range(max(52, m-9), min(81, m+9)+1):
                if pitch % 12 != pc:
                    continue
                # Preserve a third before taking a fifth, and avoid placing
                # a ninth immediately beside the third in a sustained stack.
                tight = sum(abs(k-pitch) in (1, 13) for j, (u, w, k, _) in enumerate(notes)
                            if j != i and min(t+d, u+w) - max(t, u) > .7)
                cost = (12*tight + 5*(not repeat) + 3*((m-root) % 12 in (3, 4))
                        + .5*abs(pitch-m) + .07*t)
                choices.append((cost, i, pitch))
        if choices:
            _, i, pitch = min(choices)
            t, d, _, v = notes[i]
            notes[i] = (t, d, pitch, v)
    return sorted(notes)
