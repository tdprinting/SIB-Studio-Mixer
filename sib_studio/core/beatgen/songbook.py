"""Historical scores played by SIB's band, with no recordings or web requests."""
from __future__ import annotations

import random

from . import classical_book, ensemble, old_songbook, theory, phrases


def _prelude():
    # Bach's 1722 autograph, first four bars, using the attacks of both
    # hands as one line. The left hand's long holds go to the chord player.
    a = (60, 64, 67, 72, 76, 67, 72, 76)
    bars = (a, (60, 62, 69, 74, 77, 69, 74, 77),
            (59, 62, 67, 74, 77, 67, 74, 77), a)
    accent = (82, 59, 65, 72, 81, 54, 66, 74)
    return dict(id="bach_prelude", title="Prelude in C, BWV 846", composer="Johann Sebastian Bach",
                published=1722, edition="Autograph, Staatsbibliothek zu Berlin, Mus.ms. Bach P 415, bars 1–4",
                url="https://commons.wikimedia.org/wiki/File:Bach-wtc1-prelude1-ms.jpg",
                category="Classical", key=0, scale="major", bpm=104, degrees=(0, 1, 4, 0),
                notes=tuple((16*i+j, .94, pitch, accent[j%8]-4*(j//8)) for i, line in enumerate(bars)
                            for j, pitch in enumerate(line*2)))


THEMES = {s["id"]: s for s in (*classical_book.THEMES, _prelude(), *old_songbook.THEMES)}
MODES = {"replay": "Play the theme", "flip": "Chop & flip"}
# Keep quick broken chords clear, leave room for a bowed country melody
# and use a short, articulate player for the blues pickups.
_PLAYERS = {
    "elise": ("melodic_trap", "c5grand", "harp", "vibes", "felt"),
    "nachtmusik": ("trap", "strings", "c5grand", "vibes", "pizz"),
    "mountain_king": ("drill", "pizz", "marimba", "c5grand", "felt"),
    "bach_prelude": ("melodic_trap", "harp", "nylon", "c5grand"),
    "entertainer": ("boombap", "c5grand", "vibes", "grand", "marimba"),
    "hard_times": ("country", "solo", "grand", "mando", "nylon"),
    "memphis_blues": ("boombap", "jazzgtr", "wurli", "trumpet"),
}
# Conservative registers for the recorded players. At the top of its
# sample map the pizzicato turns a high run into a series of clicks.
# Keep these in the score writer so a phone needs no samples to choose.
_REGISTER = {
    "pizz": (43, 81), "harp": (38, 83), "nylon": (40, 83), "solo": (55, 83),
    "strings": (55, 86), "c5grand": (30, 99), "wurli": (33, 92),
    "vibes": (53, 88), "marimba": (41, 89), "grand": (36, 88), "felt": (36, 88),
    "mando": (55, 88), "trumpet": (58, 81), "jazzgtr": (42, 84),
}


def get(theme_id):
    if not isinstance(theme_id, str) or theme_id not in THEMES:
        raise ValueError("Select a melody from the Songbook.")
    return THEMES[theme_id]


def source_scale(source):
    # The raised leading note is part of the transcribed Für Elise theme.
    return "harmonic minor" if source["id"] == "elise" else source["scale"]


def catalog():
    return [dict(id=s["id"], title=s["title"], category=s["category"], composer=s["composer"],
                 year=s["published"], bars=len(s["degrees"]), bpm=s["bpm"],
                 key=theory.key_name(s["key"], source_scale(s)), style=_PLAYERS[s["id"]][0])
            for s in THEMES.values()]


def validate(plan):
    book = plan.get("songbook")
    if (not isinstance(book, dict) or book.get("version") != 1
            or not isinstance(book.get("mode"), str) or book["mode"] not in MODES):
        raise ValueError("This Songbook arrangement is not supported.")
    get(book.get("id"))


def credit(plan):
    book = plan["songbook"]
    source = get(book["id"])
    return (f'{source["title"]} • {source["composer"]}. {source["edition"]}. '
            f'{source["url"]}\nSIB Songbook • {MODES[book["mode"]]}. '
            'Arranged from historical sheet music and performed with SIB instruments.')


def defaults(source, mode, seed, parsed, sounds, recorded, *, root, scale, style):
    if mode not in MODES:
        raise ValueError("Choose Play the theme or Chop & flip.")
    default_style, *options = _PLAYERS[source["id"]]
    if (not recorded or (sounds or {}).get("melody") or parsed["roles"] or parsed.get("players")
            or parsed.get("excluded_sounds") or parsed.get("excluded_players")):
        return default_style, sounds
    pitches = [m for _, _, m, _ in _transpose(source, root, scale)]
    lo, hi = min(pitches), max(pitches)
    usable = [name for name in options if _REGISTER[name][0] <= lo and hi <= _REGISTER[name][1]]
    pinned = [(sounds or {}).get(part) for part in ("chords", "counter")]
    choices = [name for name in usable if not any(
        other and ensemble.same_family("live:"+name, other) for other in pinned)] or usable
    # A repeated entry is a preference. Let a replay favor the original
    # idiom, and give short or ringing alternatives more chances in a flip.
    if (style or default_style) == "country":
        favor = ("solo", "mando", "nylon")
    elif mode == "flip":
        favor = ("pizz", "harp", "vibes", "nylon", "jazzgtr", "trumpet")
    else:
        favor = (options[0],)
    pool = choices + [name for name in choices if name in favor]
    # Independent from the drum, chop and arrangement random streams.
    lead = random.Random(seed ^ 0x50B0).choice(pool)
    return default_style, dict(sounds or {}, melody="live:"+lead)


# A chop is a cut in the score, never a recording or a free-running loop.
# Keep bar one recognizable. Return a slice on a weak beat, breathe, then
# answer from a different part of the SAME chord. (source, destination, span)
_CUTS = (
    ((0, 0, 6), (0, 7, 3), (10, 10, 6)),
    ((0, 0, 4), (8, 6, 4), (4, 11, 4)),
    ((0, 0, 8), (4, 10, 2), (12, 12, 4)),
    ((0, 0, 4), (4, 5, 3), (0, 8, 4), (12, 14, 2)),
)


def _slice(row, a, b, span, strength):
    return [(round(b+t-a, 7), round(min(d, a+span-t), 7), m, max(30, round(v*strength)))
            for t, d, m, v in row if a <= t < a+span and min(d, a+span-t) >= .45]


def _cut(row, index, salt):
    # Vary an answer across the phrase without changing its opening downbeat.
    pattern = _CUTS[(index + salt + index//4) % len(_CUTS)]
    notes = []
    for i, (a, b, width) in enumerate(pattern):
        notes.extend(_slice(row, a, b, width, (1., .78, .92, .84)[i]))
    return notes or row


def _transpose(source, root, scale):
    shift = (root-source["key"]+5) % 12-5
    # A key change preserves every interval. When the artist explicitly
    # changes mode too, carry diatonic notes to the same scale degrees.
    # Keep chromatic approach tones one semitone from their destinations.
    before = theory.SCALES[source_scale(source)]
    after = theory.SCALES[scale]
    def modal_pitch(index, pitch):
        note = pitch+shift
        if before == after:
            return note
        pc = (pitch-source["key"]) % 12
        if pc in before:
            return note + after[before.index(pc)] - pc
        if index+1 < len(source["notes"]):
            lead = source["notes"][index+1][2]
            target = (lead-source["key"]) % 12
            if abs(pitch-lead) == 1 and target in before:
                return note + after[before.index(target)] - target
        return note
    for index,(t, duration, pitch, velocity) in enumerate(source["notes"]):
        yield t, duration, modal_pitch(index, pitch), velocity


def write(plan, source, mode):
    count = len(source["degrees"])
    rows = [[] for _ in range(count)]
    for t, duration, pitch, velocity in _transpose(source, plan["root"], plan["scale"]):
        rows[int(t//16)].append((t % 16, duration, pitch, velocity))
    notes = []
    for i in range(plan["loop_bars"]):
        row = rows[i % count]
        if mode == "flip":
            row = _cut(row, i, plan["seed"] % 4)
        notes.extend((16*i+t, d, m, v) for t,d,m,v in row)
    plan["melody"] = notes
    plan["songbook"] = dict(version=1, id=source["id"], mode=mode)
    # Do not leave a counter line written against the discarded draft.
    if not plan.get("vocal_hook"):
        plan["counter"] = theory.counter_melody(
            plan["root"], plan["scale"], plan["progression"], plan["loop_bars"],
            notes, theory.new_rng(plan["seed"]), style=plan["style"])
    plan["design"]["piano_roll"] = 1


def line(plan, bar, row, chord):
    """First statement, cut-down quotes between vocal lines, then a reprise."""
    if not row:
        return []
    i, role = bar.i, bar.role
    source = get(plan["songbook"]["id"])
    size = len(source["degrees"])
    if role.startswith("Loop"):
        return row
    if role == "Hook":
        if not bar.visit and i < size:
            return row
        if bar.final_hook and (i < 2 or i >= bar.size-2):
            return row
        if (i+bar.visit) % 2 == 0:
            return row
        if plan["songbook"]["mode"] == "flip":
            return _slice(row, 0, 0, 8, 1.) + _slice(row, 0, 10, 5, .72)
        # Answer the statement with its own opening an octave lower.
        fragment = _slice(row, 0, 0, 9, .89)
        if fragment and min(n[2] for n in fragment) >= 66:
            fragment = [(t,d,m-12,v) for t,d,m,v in fragment]
        return fragment + _slice(row, 12, 12, 4, .8)
    if role == "Outro" and bar.last:
        p = phrases.nearest(64, {bar.root_pc} if bar.root_pc is not None else chord)
        return [(0, min(12, bar.cut), p, 60)] if bar.cut >= 1 else []
    if role == "Verse":
        if i % 4 not in ((1, 3) if bar.visit and plan.get("take") != "Space" else (3,)):
            return []
        return _slice(row, 0, 8, 6, .72)
    if role in ("Bridge", "Pre-Hook"):
        return _slice(row, 0, 0 if i % 2 == 0 else 8, 8, .82)
    if role in ("Intro", "Outro"):
        return _slice(row, 0, 0, 8 if not i % 2 else 4, .77)
    return row


def form(plan, sections):
    """Give the theme one complete statement before manual section overrides."""
    size = len(get(plan["songbook"]["id"])["degrees"])
    first = True
    result = []
    for role, n, e, parts in sections:
        if role == "Hook" and first:
            first = False
            n = max(n, size)
            parts = parts | {"melody"}
        elif role == "Verse":
            parts = parts | {"melody_soft"}
        result.append((role, n, e, parts))
    return result


def comp(plan, bar, keys):
    """Quiet sustained shells under a busy source, broken answers between quotes."""
    if not keys or bar.role not in ("Intro","Verse","Hook","Pre-Hook","Loop","Loop A","Loop B"):
        return None
    if bar.cut < 1:
        return []
    pcs = set(p % 12 for p in keys)
    # Choose a third or seventh first and keep the inside note in range.
    # Leave the bottom octave for the bassist.
    guide = [p for p in keys if (p-bar.root_pc) % 12 in (3,4,10,11)]
    high = phrases.nearest(61, {p%12 for p in guide} or pcs, 55, 66)
    low = phrases.nearest(high-5, pcs-{high%12} or pcs, max(43, high-10), high-2)
    tones = sorted({low, high})
    offbeat = (plan["seed"]//17 + bar.phrase + bar.visit) % 2
    bowed = plan["sounds"]["chords"] in ("live:cello","live:strings","live:solo")
    if bar.role in ("Intro","Verse","Pre-Hook"):
        hold = min(bar.cut, (11., 7., 14., 10.)[bar.i%4])
        strokes = [(0, hold, tones[0], 61)]
        if len(tones)>1:
            entry = 0 if bar.i%4 in (0,3) else 6 if offbeat else 4
            if bar.cut-entry >= 2:
                strokes.append((entry, min(bar.cut-entry, 9. if bowed else 6.5), high, 54))
        if bar.i%4 == 2 and not bowed and bar.cut >= 14:
            tone = phrases.nearest(64, pcs-{high%12} or pcs, 59, 70)
            if tone not in tones:
                strokes.append((10, 3.7, tone, 53))
        return strokes
    length = 13. if bowed else 8.5 if (bar.i + offbeat) % 2 else 11.75
    return [(0, min(length, bar.cut), p, 59 if p == high else 64) for p in tones]
