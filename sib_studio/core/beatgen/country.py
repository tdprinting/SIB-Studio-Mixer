"""New country arrangements. Old plans retain the original playing dictionary."""
from __future__ import annotations

from itertools import pairwise, product
import random
import re

from . import phrases, theory as T


# Shared by the two creation panels. A saved song already carries its
# resolved choice in playing.country, including songs made on Auto.
FEELS = {
    "auto": "From idea", "brushes": "Brush ballad", "porch": "Back porch",
    "shuffle": "Honky-tonk shuffle", "train": "Train beat", "radio": "Country pop",
    "highway": "Highway rock", "trap": "Country rap",
}
TEMPOS = {"brushes": (74, 90), "porch": (88, 102), "shuffle": (96, 116), "train": (112, 128),
          "radio": (92, 108), "highway": (102, 119), "trap": (124, 148)}


CHANGES = {"country_turn": "Country · Band turnarounds", "country_classic": "Country · Classic changes"}


def changes_request(text):
    """Distinguish a writing choice from a request for a particular chord."""
    words = " ".join((text or "").lower().replace("-", " ").split())
    if re.search(r"\b(?:(?:classic|traditional) (?:country )?(?:chord )?changes|"
                 r"(?:no|without|skip|avoid) (?:country |band )?turnarounds?)\b", words):
        return "country_classic"
    if re.search(r"\b(?:country |band |eight bar |four bar )turnarounds?\b", words):
        return "country_turn"


def shuffle_request(text):
    """Swing the eighths of a two-step when the writer names that feel."""
    text = (text or "").lower().replace("-", " ")
    from . import prompt
    if prompt.straight(text) or re.search(
            r"\b(?:(?:no|without|avoid) (?:a |the )?(?:country |texas )?shuffle|"
            r"train|railroad|bluegrass|ballad|brushes|brush kit|slow dance|slow country|back porch|"
            r"highway|country rock|heartland|road band)\b", text):
        return False
    return bool(re.search(r"\b(?:honky tonk|western swing|shuffle|swung eighths?|eighth note swing)\b", text))


def radio_request(text):
    """Let an explicit road band, train beat, ballad or porch take precedence."""
    from . import production
    words = " ".join((text or "").lower().replace("-", " ").split())
    if shuffle_request(words) or re.search(r"\b(?:ballad|slow dance|slow country|brush(?:es| kit)|train|railroad|bluegrass|"
                 r"highway|country rock|heartland|road band|back porch|americana|traditional country)\b", words):
        return False
    if re.search(r"\b(?:(?:contemporary|modern|current|new|pop|radio(?: ready)?) "
                 r"(?:country|nashville)|country (?:radio|pop))\b", words):
        return True
    clean = production.reference_text(words)
    return bool(re.search(r"\bpost(?:y| malone)\b", clean)
                and not re.search(r"\b(?:rap|hip ?hop|trap|808s?)\b", clean))


def roles(instruments, guitarist):
    """An acoustic named first can still accompany the requested soloist."""
    if (len(instruments) > 1 and instruments[0] in ("guitar", "nylon", "steelgtr")
            and instruments[1] in ("solo", "harmonica", "banjo", "mando", "twang", "stickgtr", "pedalsteel")
            and (guitarist["solo"] != "on" or instruments[1] == "pedalsteel")):
        return [instruments[1], instruments[0], *instruments[2:]]
    return instruments


def tempos(text, *, radio=False):
    """Keep the pickup playable when the idea gives a feel but no metronome mark."""
    sticks_classic = re.search(r"\b(?:90s country|neon moon|two[ -]step|live sticks)\b", text, re.I)
    if sticks_classic and not re.search(r"\b(?:brush(?:es| kit)|train|bluegrass|shuffle)\b", text, re.I):
        return (96, 106)
    if re.search(r"\b(ballad|slow dance|brushes|brush kit|slow country)\b", text, re.I):
        return TEMPOS["brushes"]
    if re.search(r"\b(train beat|train rhythm|bluegrass)\b", text, re.I):
        return TEMPOS["train"]
    if re.search(r"\b(highway|country[ -]rock|heartland|road band)\b", text, re.I):
        return TEMPOS["highway"]
    if shuffle_request(text):
        return TEMPOS["shuffle"]
    if radio:
        return TEMPOS["radio"]
    if re.search(r"\b(back porch|americana|fingerpick\w*)\b", text, re.I):
        return TEMPOS["porch"]


TAKE_LABELS = {"brushes": "Ballad", "porch": "Porch", "shuffle": "Shuffle", "train": "Train",
               "radio": "Pop", "highway": "Rock", "trap": "Rap"}


def title(plan, rng):
    """Name a new instrumental for a place, using the same seed as its take."""
    landscape = ("Cedar", "Cottonwood", "June", "Aspen", "Copper", "Clover", "Laurel",
                 "Magnolia", "Dogwood", "Willow", "Maple", "Orchard", "Tupelo", "Hickory")
    if plan["mood"] in ("sad", "dark", "emotional", "mysterious"):
        landscape = ("Lost", "Silent", "Shady", "Lonesome", "Crooked", "Silver", "Hidden",
                     "Shadow", "Rainy", "Autumn", "Willow")
    places = {
        "brushes": ("Hollow", "Creek", "Lake", "Valley", "Falls", "Bend"),
        "porch": ("Springs", "Grove", "Lane", "Farm", "Hill", "Acres"),
        "train": ("Station", "Junction", "Crossing", "Bridge", "Pass", "Depot"),
        "shuffle": ("Hall", "Square", "Saloon", "Tavern", "Motel", "Alley"),
        "radio": ("Heights", "Avenue", "Bay", "Shore", "Point", "Park"),
        "highway": ("County", "Road", "Ridge", "Turnpike", "Canyon", "Bluff"),
        "trap": ("Basin", "Yard", "County", "Trace", "Run", "Mile"),
    }
    return f"{rng.choice(landscape)} {rng.choice(places[enabled(plan)])}"


def take_labels(plans):
    """The short band name fits below the take button in the narrowest panel."""
    bands = [enabled(p) for p in plans]
    if not all(band in TAKE_LABELS for band in bands) or len(set(bands)) < 2:
        return {}
    return {i: TAKE_LABELS[band] for i, band in enumerate(bands)}


def automatic(text, seed, bpm, mood, swing):
    """Choose the band's pulse before writing the chart for a plain Country idea."""
    from . import prompt

    words = (text or "").lower().replace("-", " ")
    # A specific style, a named player or a written part has its own
    # casting rules. A plain country request never opts into an 808.
    if (tempos(words) or re.search(
            r"\b(?:railroad|train|bluegrass|two step|swing|shuffle|country rock|brush|"
            r"honky tonk|trad(?:itional)? country|classic country|rap|hip ?hop|trap|808s?)\b", words)):
        return None
    pool = [key for key in TEMPOS if key != "trap"]
    if prompt.straight(words) or swing is not None and swing < .16:
        pool.remove("shuffle")
    # A fixed tempo (including the first of three producer takes) is
    # authoritative. Choose from all bands at that tempo. At the extremes
    # use the nearest range without changing the writer's BPM.
    if bpm is not None:
        speed = float(bpm)
        distances = {k: max(0., TEMPOS[k][0]-speed, speed-TEMPOS[k][1]) for k in pool}
        nearest = min(distances.values())
        pool = [k for k in pool if distances[k] == nearest]
    if re.search(r"\b(?:slow|soft|quiet|laid back|gentle)\b", words):
        mood = "chill"
    elif re.search(r"\b(?:upbeat|up tempo|uptempo|driving|lively|fast)\b", words):
        mood = "hype"
    if mood in ("sad", "emotional", "romantic", "chill", "dark", "mysterious"):
        choices = ("brushes", "brushes", "brushes", "porch", "porch", "radio")
    elif mood in ("aggressive", "hype", "epic"):
        choices = ("highway", "highway", "train", "radio", "shuffle")
    elif mood == "happy":
        choices = ("radio", "porch", "shuffle", "train", "highway")
    else:
        choices = pool
    suited = [k for k in choices if k in pool]
    return random.Random(seed ^ 0xAE712).choice(suited or pool)


def band(text, seed, roles, pinned, *, radio=False, acoustic=False, feel=None):
    """Choose a complementary front player, rhythm guitar and answer for each feel."""
    if not roles and not pinned.get("melody") and not pinned.get("chords"):
        wants_90s = bool(re.search(r"\b(?:90s country|neon moon|two[ -]step|classic country)\b", text or "", re.I))
        if feel:
            # A direction named in the old brief should not recast an
            # explicitly selected band. Named players have precedence above.
            text = ""
        if wants_90s and not acoustic:
            groups = (("pedalsteel", "steelgtr", "twang"),)
        elif radio:
            # A steel-string rhythm part leaves the higher register open to
            # the electric hook. The second player fills between vocal lines.
            groups = (("solo", "steelgtr", "grand"), ("grand", "guitar", "solo"),
                      ("harmonica", "steelgtr", "grand")) if acoustic else (
                ("clean", "steelgtr", "pedalsteel"), ("twang", "steelgtr", "grand"),
                ("solo", "steelgtr", "clean"), ("grand", "steelgtr", "pedalsteel"),
                ("clean", "guitar", "solo"), ("pedalsteel", "steelgtr", "grand"))
        elif feel == "shuffle" or shuffle_request(text):
            groups = (("solo", "steelgtr", "grand"), ("grand", "guitar", "solo"),
                      ("harmonica", "steelgtr", "solo"))
            if not acoustic:
                groups += (("twang", "steelgtr", "grand"), ("solo", "grand", "pedalsteel"),
                           ("grand", "steelgtr", "twang"))
        elif feel == "train" or re.search(r"\b(train beat|train rhythm|bluegrass)\b", text, re.I):
            groups = (("banjo", "steelgtr", "solo"), ("harmonica", "guitar", "banjo"),
                      ("solo", "steelgtr", "banjo"))
        elif feel == "highway" or re.search(r"\b(highway|country[ -]rock|heartland|road band)\b", text, re.I):
            groups = (("banjo", "steelgtr", "grand"), ("solo", "steelgtr", "harmonica"),
                      ("harmonica", "guitar", "solo")) if acoustic else (
                ("twang", "steelgtr", "grand"), ("solo", "steelgtr", "clean"),
                ("clean", "guitar", "harmonica"))
        elif feel == "porch":
            groups = (("banjo", "guitar", "solo"), ("harmonica", "steelgtr", "banjo"),
                      ("solo", "steelgtr", "mando"), ("mando", "guitar", "harmonica"))
        elif feel == "brushes" or re.search(r"\b(ballad|slow dance|brushes|slow country)\b", text, re.I):
            groups = (("solo", "steelgtr", "grand"), ("mando" if acoustic else "clean", "nylon", "solo"),
                      ("grand", "steelgtr", "harmonica"))
            if feel and not acoustic:
                groups += (("pedalsteel", "steelgtr", "grand"), ("solo", "guitar", "pedalsteel"))
        elif acoustic:
            groups = (("solo", "guitar", "harmonica"), ("harmonica", "guitar", "solo"),
                      ("grand", "guitar", "solo"), ("solo", "steelgtr", "banjo"))
        else:
            groups = (("solo", "guitar", "harmonica"), ("clean", "steelgtr", "grand"),
                      ("harmonica", "steelgtr", "solo"), ("grand", "guitar", "twang"),
                      ("twang", "steelgtr", "solo"), ("solo", "steelgtr", "banjo"))
        for part, sound in zip(("melody", "chords", "counter"), random.Random(seed ^ 0xC01D).choice(groups)):
            pinned.setdefault(part, "live:"+sound)


def harmony(plan, bar):
    """Give a verse its own departure and return without changing the hook chart."""
    if plan["scale"] not in ("major", "minor"):
        return None
    major = plan["scale"] == "major"
    if bar.role == "Pre-Hook":
        # Climb into the dominant and hold through the pickup.
        path = (1, 3, 4, 4) if major else (3, 5, 6, 6)
        return path[(bar.i - bar.size) % 4]
    if bar.role == "Verse" and bar.size >= 8:
        if bar.i >= bar.size-4:
            choices = ((5, 3, 0, 4), (3, 0, 1, 4), (5, 0, 3, 4)) if major else (
                (5, 2, 3, 6), (3, 0, 5, 6), (2, 6, 3, 4))
            turn = (plan["arrangement_seed"]//17 + bar.visit) % len(choices)
            return choices[turn][bar.i-bar.size]
        if bar.i < 4:
            # Let the singer start at home. A returning verse can move
            # through the relative minor or reach the dominant earlier.
            paths = ((0, 0, 3, 0), (0, 3, 0, 4), (0, 0, 5, 3), (0, 4, 3, 0)) if major else (
                (0, 0, 5, 6), (0, 0, 3, 3), (0, 2, 6, 0), (0, 0, 6, 3))
            return paths[(plan["arrangement_seed"]+bar.visit) % 4][bar.i]
    return None


def _long_hold(phrase):
    """Count across the downbeat too: the last bar may ring into the pickup."""
    cycle = phrase + phrase[:2]
    return any(a == b == c for a, b, c in zip(cycle, cycle[1:], cycle[2:]))


MODAL_GRIPS = {
    "phrygian": (1, 3, (5, 6)),
    "dorian": (3, 6, (1, 4)),
    "harmonic minor": (4, 3, (5,)),
}


def modal_changes(scale, seed, band, bars):
    """Let the alternating bass keep a perfect fifth in a modal country song."""
    # An open drone and two changes define the mode on a train beat.
    # The slower band can answer with two additional grips.
    color, away, extra = MODAL_GRIPS[scale]
    other = (away,) if band == "train" else (away, *extra)
    rng = random.Random(seed ^ 0xEA51)
    if band == "trap":
        # Give the sub two whole bars to answer the acoustic pickup.
        start = rng.choice((0, color, away))
        move = color if start != color else 0
        third = rng.choice([x for x in (0, color, *other) if x not in (start, move)])
        call = (start, start, move, move)
        answer = (start, start, third, move)
    else:
        heads = ((0, 0), (0, away), (0, color), (away, 0), (color, 0))
        if band in ("brushes", "shuffle"):
            heads += tuple((n, color) for n in other)
        opening = rng.choice(heads)
        turns = ((color, 0), (0, color), (away, color), (color, away),
                 *((n, 0) for n in other), *((0, n) for n in other))
        call = rng.choice([opening+turn for turn in turns if color in opening+turn
                           and turn != opening and not _long_hold(opening+turn)])
        endings = [call[:2]+turn for turn in turns
                   if turn != call[:2] and turn != call[2:] and not _long_hold(call+call[:2]+turn)]
        answer = rng.choice(endings)
    return list(call if bars == 4 else call+answer)


def hook_changes(scale, seed, band, bars):
    """Write a two-bar call, a departure and a related return for the band.

    The numbers are zero-based scale degrees. All four bars can loop; on
    longer takes the second half recalls the call with a new cadence.
    """
    rng = random.Random(seed ^ 0xBC43)
    minor = scale == "minor"
    if band == "trap":
        # Leave the guitar on a pedal long enough for the half-time kick
        # to answer it. Move the bass first, then turn back to the hook.
        home = rng.choice((0, 0, 5, 3))
        away = rng.choice([x for x in (0, 3, 5, 6 if minor else 4) if x != home])
        back = 6 if minor else 4
        via = rng.choice([x for x in (0, 2, 3, 5) if x not in (home, away)])
        call = (home, home)
        move = rng.choice(((away, away), (away, back if away != back else via), (via, away)))
        answer = (home, via) if move[0] == move[1] else call
        close = (via if answer[-1] != via else away, back if home != back else 0)
    elif minor and band == "train":
        # A modal roll can stay on the fifth string over i, iv and bVII.
        call = rng.choice(((0, 0), (0, 3), (0, 6), (3, 0), (6, 0)))
        move = rng.choice(((6, 0), (3, 6), (3, 0), (0, 6)))
        answer = (3, 0) if call[0] == 0 else (0, 3)
        close = (6, 0)
    elif minor and band == "shuffle":
        call = rng.choice(((0, 0), (0, 3), (3, 3), (0, 5), (3, 0)))
        move = rng.choice(((3, 6), (5, 4), (6, 0), (3, 4)))
        answer = rng.choice(((0, 3), (5, 3), (3, 6)))
        close = (4, 0) if answer[-1] != 6 else (5, 4)
    elif minor and band == "brushes":
        call = rng.choice(((0, 2), (0, 5), (5, 3), (2, 6), (3, 5)))
        move = rng.choice(((5, 6), (3, 0), (3, 4), (6, 5)))
        answer = (call[0], 5 if call[0] != 5 else 3)
        close = rng.choice(((4, 0), (6, 0), (3, 6)))
    elif minor:
        call = rng.choice(((0, 0), (0, 3), (5, 2), (0, 2), (5, 6), (3, 0)))
        move = rng.choice(((5, 6), (3, 4), (6, 5), (6, 0), (2, 6)))
        answer = (5, 2) if call[0] == 0 else (0, 3)
        close = rng.choice(((3, 0), (5, 6), (4, 0)))
    elif band == "shuffle":
        # Rhythm changes, a quick change to IV, or an answering ii–V.
        call = rng.choice(((0, 5), (0, 3), (0, 0), (3, 3), (0, 0)))
        move = rng.choice(((1, 4), (0, 4), (3, 4), (3, 0)))
        answer = rng.choice(((0, 5), (3, 0), (0, 0)))
        close = (4, 0) if answer == (3, 0) else (1, 4)
    elif band == "train":
        # Keep the roll on I, IV and V. The banjo thumb can stay on
        # the same open string through the shorter changes.
        call = rng.choice(((0, 0), (0, 3), (3, 3), (0, 4)))
        move = rng.choice(((0, 4), (3, 0), (4, 0), (3, 4)))
        answer = (3, 0) if call[0] == 0 else (0, 0)
        close = (4, 0)
    elif band == "brushes":
        # A common tone over I–iii or vi–IV leaves room for the steel
        # guitar to sustain. A plagal answer can soften the return home.
        call = rng.choice(((0, 2), (5, 3), (0, 5), (0, 0), (3, 0), (5, 4)))
        move = rng.choice(((3, 0), (1, 4), (3, 4), (5, 3)))
        answer = (call[0], 5 if call[1] != 5 and call[0] != 5 else 3)
        close = rng.choice(((3, 0), (1, 4), (4, 0)))
    else:
        # Keep the first two bars recognizable over a different bass
        # resolution, with room for the answering electric or fiddle.
        call = rng.choice(((0, 4), (5, 3), (0, 3), (3, 0), (0, 5)))
        move = rng.choice(((5, 3), (3, 4), (0, 4), (1, 3), (4, 0)))
        answer = call if band in ("highway", "radio") else (3, 0)
        close = rng.choice(((3, 0), (4, 0), (3, 4)))
    # Check the two ways the same call can be heard: repeated as a short
    # loop, or answered by the other players in bars five through eight.
    back = 6 if minor else 4
    cadences = ((3, back), (0, back), (back, 0), (3, 0))
    if band == "trap":
        cadences += ((5, back),)
    elif band != "train":
        cadences += ((5, back), (4, 0)) if minor else ((1, 4), (5, 3))
    first = call + move
    if call == move or _long_hold(first):
        first = call + rng.choice([pair for pair in cadences
                                  if pair != call and not _long_hold(call + pair)])
    if bars == 4:
        return list(first)
    last = answer + close
    if first == last or _long_hold(first + last) or (band == "trap" and close[0] == close[1]):
        # Keep the return of the opening pedal in a crossover. Over a
        # quick roll, moving to IV early gives the banjo a new low note.
        returns = (answer, call) if band == "trap" else (answer, (3, 0), (0, 3))
        for pickup in returns:
            options = [pickup + pair for pair in cadences
                       if first != pickup + pair and not _long_hold(first + pickup + pair)]
            if options:
                last = rng.choice(options)
                break
    return list(first + last)


def shuffle_colors(progression, original, blocked, *, minor=False):
    """Give the tonic a sixth and let a seventh lead into the next root."""
    result = list(original)
    sevenths = ((0, 3), (3, 6), (4, 0)) if minor else ((1, 4), (4, 0))
    for i, degree in enumerate(progression):
        following = progression[(i+1) % len(progression)]
        if not minor and degree == 0 and (following in (0, 5) or i == len(result)-1) and "6th" not in blocked:
            result[i] = "6th"
        elif (degree, following) in sevenths and "7th" not in blocked:
            result[i] = "7th"
    return result


def chorus(prog, scale, seed, idea="", *, radio=False, band=None, bars=8, turnaround=False):
    """Answer the first four bars with a related progression and a turnaround."""
    if scale not in ("major", "minor"):
        return modal_changes(scale, seed, band, bars) if band else prog
    if band:
        # Keep some familiar four-chord songs in the pool alongside the
        # band's own turnarounds. A quick train beat stays on I/IV/V.
        if turnaround or band == "train" or random.Random(seed ^ 0x42A1).random() < (
                .75 if band in ("trap", "shuffle") else .55):
            return hook_changes(scale, seed, band, bars)
        if bars == 4:
            return prog
    rng = random.Random(seed ^ 0x63E8)
    # A ballad can open away from home and build up to the tonic. Keep
    # the quicker train rhythm close to I/IV/V so the banjo can keep rolling.
    if rng.random() < .52:
        if scale == "minor":
            starts = ((0, 0, 3, 6), (5, 6, 0, 0), (0, 2, 3, 4), (3, 5, 0, 6))
        elif re.search(r"\b(?:train|railroad|bluegrass)\b", idea, re.I):
            starts = ((0, 3, 0, 4), (0, 0, 4, 0), (3, 3, 0, 4), (0, 4, 3, 0))
        elif radio:
            starts = ((0, 4, 5, 3), (3, 0, 4, 5), (5, 3, 0, 4), (0, 4, 3, 3), (0, 2, 5, 3))
        elif re.search(r"\b(?:country[ -]rock|highway|road band|heartland)\b", idea, re.I):
            starts = ((0, 4, 3, 3), (5, 3, 0, 4), (3, 0, 4, 5), (0, 3, 5, 4))
        else:
            starts = ((3, 0, 5, 4), (0, 2, 3, 4), (5, 3, 0, 4), (3, 4, 0, 0))
        prog = list(rng.choice(starts))
    if rng.randrange(4) == 0:
        return prog
    if scale == "major":
        # Let an early arrival home breathe. Otherwise hold the dominant
        # before repeating the hook or bringing the next verse back in.
        if prog[-1] == 0:
            reply = rng.choice(((3, 0, 4, 0), (5, 3, 4, 0), (1, 3, 4, 4)))
        elif prog[-1] == 3:
            reply = rng.choice(((0, 4, 3, 0), (5, 3, 0, 4), (0, 4, 1, 3)))
        else:
            reply = rng.choice(((0, 5, 3, 4), (5, 3, 4, 0), (0, 3, 4, 0), (0, 0, 1, 4)))
    else:
        reply = rng.choice(((0, 5, 6, 0), (3, 0, 5, 6), (0, 2, 3, 4), (5, 2, 6, 0)))
    return [*prog, *reply]


def feel(plan, train):
    text = (plan.get("idea") or "").lower()
    wants_sticks = bool(re.search(r"\b(?:90s country|neon moon|two[ -]step|live sticks)\b", text))
    if wants_sticks and not re.search(r"\b(?:brush(?:es| kit)|train|bluegrass|shuffle|highway|country[ -]rock)\b", text):
        return "porch"
    if re.search(r"\b(ballad|slow dance|brushes|brush kit|slow country)\b",text):
        return "brushes"
    if re.search(r"\b(highway|country[ -]rock|heartland|road band)\b",text):
        return "highway"
    if train or re.search(r"\b(?:bluegrass|train rhythm)\b", text):
        return "train"
    if re.search(r"\b(?:back porch|americana)\b", text):
        return "porch"
    if plan["bpm"]<93:
        return "brushes"
    return "porch" if "back porch" in text or plan["seed"]%3 else "highway"


def enabled(plan):
    return plan.get("style")=="country" and (plan.get("playing") or {}).get("country")


def chorus_notes(line, prior, chord, low, high=79):
    """Separate repeated targets created when the tune is fitted to a new grip.

    Keep the accent, fingering range and rhythm. A pair of repeated notes
    across the bar line can be a pickup; on a third stroke, move to a nearby
    chord tone. A short re-strike inside the bar can use the same move.
    """
    line = list(line)
    out = []
    recent = [m for _, _, m, _ in prior[-2:]]
    for j, (t, d, m, v) in enumerate(line):
        after = line[j+1][2] if j+1 < len(line) else None
        if recent and m == recent[-1]:
            third = (len(recent) >= 2 and m == recent[-2]) or m == after
            joined = out and t-out[-1][0]-out[-1][1] < 1.
            if third or joined:
                options = [k for k in range(max(low, m-5), min(high, m+5)+1)
                           if k != m and k % 12 in chord
                           and (after is None or 0 < abs(k-after) <= 7)]
                if options:
                    target = after if after is not None else m
                    m = min(options, key=lambda k: abs(k-m)+.6*abs(k-target))
                elif (not j and third and after is not None and after % 12 in chord
                      and m % 12 in chord and 0 < abs(m-after) <= 5):
                    # The other nearby chord tone is already the answer.
                    # Reverse the pair instead of reaching over an octave.
                    s, gate, _, velocity = line[1]
                    line[1] = (s, gate, m, velocity)
                    m = after
        recent.append(m)
        out.append((t, d, m, v))
    return out


def _verse_cell(plan, bar, mode, sung):
    """Return to the first lyric rhythm after the fill, changing its landing."""
    # The same two bars have to come back after a drum reroll or a new mix.
    # Let the returning verse borrow the opening but use a new response.
    seed = plan["design"]["motif"]
    turn = bar.phrase + 3*bar.visit
    slot = bar.i % 4
    if sung or mode == "brushes" or plan["sounds"]["melody"] == "live:pedalsteel":
        # A singer or volume pedal needs room on the first and last vowels.
        calls = ((2, 6, 8), (4, 6, 10), (2, 4, 8), (0, 6, 10), (2, 6, 10),
                 (4, 8), (0, 4, 6, 10), (4, 6, 8), (2, 8, 10))
        replies = ((0, 4), (2, 6), (0, 4, 6), (2, 4, 6), (0, 6), (0, 2, 6))
    elif mode == "trap":
        calls = ((0, 3, 6), (2, 5, 10), (0, 6, 9), (3, 6, 11), (0, 4, 7, 10), (2, 6, 10))
        replies = ((0, 6), (3, 6), (0, 3, 9), (2, 6), (0, 5, 10))
    elif mode == "shuffle":
        calls = ((0, 2, 4, 10), (2, 4, 6, 8), (0, 4, 6, 10), (0, 2, 6, 8, 10),
                 (2, 6, 8, 10), (0, 2, 4, 8), (2, 4, 8, 10), (0, 2, 6, 8))
        replies = ((0, 2, 6), (2, 4, 6, 8), (0, 4, 6), (2, 6, 8), (0, 2, 4))
    elif mode == "train":
        calls = ((0, 2, 4, 8, 10), (0, 2, 6, 8), (2, 4, 6, 10), (0, 3, 6, 10),
                 (0, 4, 6, 8, 10), (2, 4, 8, 10), (0, 4, 8, 10), (0, 2, 4, 6, 10))
        replies = ((0, 2, 6), (0, 4, 6), (2, 4, 6, 8), (0, 2, 4, 8), (0, 4, 8), (2, 6, 8))
    elif mode == "radio":
        calls = ((2, 5, 8), (0, 3, 6, 10), (2, 6, 9), (0, 5, 8), (3, 6, 8, 10),
                 (0, 2, 6, 9), (2, 4, 7, 10), (0, 4, 6, 10), (2, 5, 8, 11))
        replies = ((0, 3, 6), (0, 6), (2, 6, 8), (2, 5, 8), (0, 4, 7), (0, 3, 8))
    elif mode == "highway":
        calls = ((0, 3, 6, 10), (0, 4, 6, 8), (2, 4, 6, 10), (0, 3, 6, 8),
                 (0, 2, 6, 10), (0, 3, 8), (2, 6, 8, 11), (0, 4, 6, 11))
        replies = ((0, 4, 6), (2, 4, 8), (0, 3, 6), (0, 6), (2, 6, 8), (0, 3, 6, 8))
    else:
        calls = ((0, 4, 6, 10), (2, 4, 8), (0, 4, 8, 10), (2, 6, 10),
                 (0, 6, 8), (0, 2, 6, 10), (2, 6, 8, 10), (0, 4, 8))
        replies = ((2, 6), (0, 4, 6), (0, 6), (0, 2, 6), (2, 4, 8), (0, 4, 8))
    if slot % 2:
        index = seed//19 + turn + (1 + seed % 3 if slot == 3 else 0)
        cell = replies[index % len(replies)]
        return cell[:2] if bar.last else cell[:3] if slot == 3 else cell
    cell = calls[(seed + bar.phrase % 2) % len(calls)]
    if slot == 2:
        # Keep the accent and change just the end of the question.
        cell = cell[:4]
        landing = cell[-1] + (2 if cell[-1] <= 8 else -2)
        if landing - cell[-2] >= 2:
            cell = (*cell[:-1], landing)
        elif len(cell) > 2 and (seed//3 + turn) % 2:
            cell = cell[:-1]
    return cell


def verse(plan, bar, chord, previous=None, *, sung=False):
    """Write a quieter four-bar question and reply from the hook's first interval."""
    from . import drums, songcraft
    if not chord or bar.cut < 2:
        return []
    seed = plan["arrangement_seed"]
    line = plan["counter" if sung else "melody"]
    if not line:
        return []
    mode = enabled(plan)
    # The thumb and snare keep the pulse. Play through a downbeat in one
    # phrase, then enter on the other side of it on the next response.
    slow = mode == "brushes" or sung
    fast = mode in ("train", "highway") and not sung
    sparse = plan.get("density") == "open" or plan.get("take") == "Space"
    i = bar.i % 4
    if sparse and (i == 2 or i == 0 and bar.phrase % 2):
        return []
    offset = (seed//5 + bar.visit + bar.phrase) % 3
    phrased = plan["design"].get("phrase_rhythm") == 1
    if phrased and not sung and plan["sounds"]["melody"] == "live:banjo":
        # An actual roll has a thumb and two inside fingers. Move the grip
        # with the chord, keeping that right hand intact in the verse too.
        from . import motif
        roll = motif._roll(line, chord, plan["design"]["motif"] + bar.i + 3*bar.visit,
                           False, None, ())
        if roll:
            limit = min(bar.cut, 10 if i % 2 or bar.last else 14)
            return songcraft._release(roll, limit, drums.swing_for(plan), plan["bpm"])
    if slow:
        cells = ((2, 6, 8), (0, 4), (2, 6, 8), (0, 3, 5))
        duration = 5.6
    elif fast:
        cells = ((0, 3, 6, 10), (0, 4, 6), (0, 3, 6, 8), (2, 4, 8))
        duration = 3.3 if mode == "train" else 4.2
    else:
        cells = ((0, 4, 6, 10), (2, 6), (0, 4, 6), (0, 4, 6))
        duration = 4.7
    if phrased:
        times = _verse_cell(plan, bar, mode, sung)
        if sparse and i % 2:
            times = times[:2]
    else:
        times = cells[i]
        if i == 2 and offset != 1:
            times = tuple(t+2 for t in times)
        if i == 3 and (offset == 2 or bar.last) or sparse and i % 2:
            times = times[:2]
        if bar.visit and i == 1 and not sparse and not slow:
            times = (0, 2, 4, 6)
        if mode == "train" and not sung and not i % 2:
            times = (0, 2, 4, 8, 10) if i == 0 else (2, 4, 6, 8)
        if sung and i == 0 and not bar.i:
            times = (4, 6, 8)
    end = min(bar.cut, 10 if i % 2 or bar.last else 14)
    if mode == "trap" and not sung and times and times[-1] == end-1:
        # A swung pickup into the rest still needs time for the pick and
        # the note. Borrow a fraction of the rest, never the chorus stop.
        end = min(bar.cut, max(end, drums.apply_swing(end-1, drums.swing_for(plan)) + .07*plan["bpm"]/15))
    times = [t for t in times if t < end-.8]
    if not times:
        return []

    # Start below the hook. An answer may reverse the opening gesture,
    # but repeats the same rhythmic cue two bars later.
    center = min(69, max(63, line[0][2]-3)) + (2 if bar.visit and bar.phrase % 2 else 0)
    sense = next((1 if n[2] > line[0][2] else -1 for n in line[1:5] if n[2] != line[0][2]), 1)
    if bar.phrase % 2 and offset != 1:
        sense = -sense
    path = ((0, 2, 4, 2, 0), (2, 0, -2, 0), (0, 2, 4, 5, 2), (2, -1, -3))
    if bar.visit and offset == 1:
        path = ((0, -2, 2, 4, 2), (4, 2, 0, -2), (0, -2, 2, 0), (0, -2, 2))
    scale = set(T.scale_notes(plan["root"], plan["scale"]))
    pitches = sorted(m for m in range(128) if m % 12 in scale)
    start = phrases.nearest(center, chord, 61, 73)
    goals = [start+sense*d for d in path[i][:len(times)]]
    if bar.last:
        goals[-1] = phrases.nearest(line[0][2], chord, 60, 73)
    keys = phrases._voice(goals, times, chord, pitches, previous or start, sung=True, land=bar.last,
                          max_passing=2 if phrased else None)
    notes = []
    for j, (t, key) in enumerate(zip(times, keys)):
        last = j+1 == len(times)
        hold = min(duration, end-t-.25) if last else times[j+1]-t
        if not sung and not last:
            hold *= .78 if mode == "train" else .94
        vel = (83 if not j else 79 if last else 72) + 3*bool(bar.visit) - 3*(i == 1)
        if phrased:
            # Lean into a held syllable. Let short connecting strokes recede.
            vel += (3 if hold >= 3.6 else -3 if not last and hold < 2.5 else 0)
            vel -= 4 * (bar.last and last)
        notes.append((t, round(hold, 4), key, vel))
    if sung:
        return notes
    return songcraft._release(notes, end, drums.swing_for(plan), plan["bpm"])


def refrain(plan, bar, notes):
    """Phrase the written notes in breaths, saving the run for the cadence."""
    if bar.role not in ("Hook", "Loop", "Loop A", "Loop B") or not notes:
        return notes
    slot = (bar.i + 4 * (bar.role == "Loop B")) % 8
    seed = plan["vocal_hook"].get("seed", plan["arrangement_seed"])
    phrase = list(notes)
    if slot in (0, 2, 4) and len(notes) >= 3:
        # Give the first vowel time to open before leaning into the next one.
        t, d, m, v = phrase[0]
        breath = min(.6, max(.27, plan["bpm"]*.0048))
        if d > 2.4 and (seed % 2 or slot == 4):
            phrase[0] = (t, round(d-breath, 5), m, v)
    if slot == 6 and len(phrase) >= 5 and not bar.final_hook:
        t, _, m, v = phrase[0]
        phrase = [(t, round(phrase[-2][0]-t, 5), m, v), *phrase[-2:]]
    if slot == 7 and len(phrase) >= 4 and bar.final_hook:
        # Arrive early on the last word and carry its harmony into the rest.
        at = phrase[-2][0]
        _, _, m, v = phrase[-1]
        return [*phrase[:-2], (at, round(max(.25, min(14.5, bar.cut)-at), 5), m, v)]
    t, d, m, v = phrase[-1]
    end = min(bar.cut, (10. if slot % 2 else 13.5) + (.75 if bar.final_hook else 0.))
    if end-t > d and slot not in (3, 7):
        phrase[-1] = (t, round(min(end-t, d+1.3+(seed % 3)*.35), 5), m, v)
    return phrase


def _theme_rhythm(mode, seed):
    """Place the pick against the drum part and leave a space for a second player."""
    pick = random.Random(seed ^ 0xC01B).choice
    if mode == "trap":
        # The fiddle can anticipate the clap or enter in its wake. Give the
        # following bar a shorter answer, leaving the bass pickup exposed.
        head = pick(((0, 3, 6), (0, 6), (2, 5, 7), (0, 4, 7), (3, 6), (2, 6)))
        call = head + pick(((10, 13), (11,), (10,), (9, 12), (11, 14)))
        answer = pick(((0, 3, 6), (0, 6), (2, 5, 9), (3, 7), (0, 4, 10), (2, 6)))
    elif mode == "shuffle":
        # The short note of a pair leans into the next backbeat. Echo the
        # gesture on a different beat, leaving space for the steel or keys.
        first = pick(((0, 2, 4), (2, 4), (0, 2, 6), (0, 4, 6), (2, 4, 6), (2, 6)))
        last = pick(((8, 10), (10, 12), (8, 12), (10, 14), (8, 14)))
        call = first+last
        answer = pick(((0, 2, 4, 8), (2, 4, 6), (0, 6, 8), (2, 6, 10),
                       (0, 4, 6, 10), (2, 4, 8), (0, 2, 6), (0, 6)))
    elif mode == "brushes":
        # Behind the beat, with room to open up the long notes.
        start = pick((0, 0, 2, 4))
        middle = pick((6, 8))
        call = pick(((start, middle, 12), (start, middle, 10),
                     (start, middle, middle+2, 12), (start, 6, 10, 12)))
        answer = pick(((0, 6), (2, 6), (0, 4, 8), (2, 4, 8), (0, 6, 8)))
    elif mode == "train":
        # Trade the short run before beat three with one after it.
        a = pick(((0, 2, 4), (0, 2, 6), (0, 4, 6), (2, 4, 6), (0, 3, 6)))
        b = pick(((8, 12), (8, 10), (10, 12), (8, 14)))
        call = a + b
        answer = pick(((0, 4, 6, 8), (2, 4, 8, 10), (0, 2, 4, 8),
                       (0, 2, 6), (0, 4, 8), (2, 6, 8)))
    elif mode == "highway":
        # Push the backbeat with the electric guitar, then hold its answer.
        a = pick(((0, 3, 6), (0, 4), (0, 2, 6), (0, 4, 6), (2, 4, 6)))
        b = pick(((8, 12), (8, 10, 14), (10, 12), (8, 11), (9, 12)))
        call = a+b if len(a+b) <= 5 else a+b[1:]
        answer = pick(((0, 4, 6, 8), (0, 4, 10), (0, 3, 6), (2, 4, 8), (0, 6)))
    elif mode == "radio":
        # Anticipate the backbeat and sustain the last syllable over it.
        # A shorter second measure leaves a pocket for the steel or piano.
        # A pick-up into beat two, or a short held note over it. Reuse
        # this entrance in the next line, even when only the cue is kept
        # for an overdub. The approach always leaves room to breathe.
        lead_in = pick((0, 0, 0, 0, 2, 2, 3))
        landing = pick([t for t in (3, 4, 5, 6, 6, 7) if t-lead_in >= 2])
        inner = [t for t in (2, 3, 4, 5) if lead_in+2 <= t <= landing-2]
        if inner and pick((True, True, False)):
            head = (lead_in, pick(inner), landing)
        else:
            head = (lead_in, landing)
        tail = pick([pair for pair in ((8, 11), (9, 12), (10, 13), (8, 10),
                                       (10,), (8, 12), (10, 12), (11, 14))
                     if pair[0] >= landing+2])
        call = head + tail
        answer = pick(((0, 3, 8), (2, 5, 8), (0, 6), (0, 4, 6), (2, 6, 9), (0, 3, 6, 9),
                       (0, 5, 10), (2, 4, 7, 10), (3, 6, 8), (0, 3, 7), (0, 6, 9)))
    else:
        # The lower string keeps the downbeat when the fiddle enters late.
        a = pick(((0, 4), (0, 6), (2, 4), (2, 6), (0, 2)))
        b = pick(((8, 12), (8, 10), (6, 10), (10,), (8, 14)))
        call = a+b if a[-1] < b[0] else (*a, 8, 12)
        answer = pick(((0, 4, 8), (2, 4, 6, 10), (0, 6), (2, 6, 8), (0, 2, 6)))
    return call, answer


def _steel_rhythm(seed):
    """A pedal swell, a connected slide and a held destination before the reply."""
    pick = random.Random(seed ^ 0x5E17).choice
    start = pick((0, 0, 0, 2, 2, 3, 4))
    middle = pick([t for t in (4, 6, 6, 7, 8, 8, 10) if 3 <= t-start <= 8])
    end = pick([t for t in (8, 10, 10, 11, 12, 12, 13) if 2 <= t-middle <= 6])
    # After a late arrival let the band carry the next downbeat alone.
    # Leave the end of the answer free for another instrument.
    pickup = pick((2, 3, 4) if end >= 12 else (0, 0, 2))
    landing = pick([t for t in (4, 6, 6, 7, 8) if t-pickup >= 3])
    answer = (pickup, landing)
    if landing-pickup >= 5 and pick((True, False)):
        answer = (pickup, landing-2, landing)
    return (start, middle, end), answer


def banjo_roll(plan):
    """Pick the hook on three adjacent chord tones, moving the grip between bars."""
    rng = random.Random(plan["seed"] ^ 0xBA17)
    # The opening five strokes are also the cue the player quotes in the
    # verse and pickups. Keep these evenly spaced, then leave a gap for
    # the second player or carry the roll through the last offbeat.
    hand = rng.choice(((1, 0, 2, 1, 0, 2, 1, 2), (1, 2, 0, 1, 2, 0, 1, 0),
                       (1, 0, 2, 0, 1, 2, 0, 2), (1, 2, 0, 2, 1, 0, 2, 0)))
    endings = ((10, 12, 14), (10, 14), (12, 14), (10, 12), (12,), (10,))
    train = enabled(plan) == "train"
    tail = rng.choice(endings[:4] if train else endings)
    answer = rng.choice(((0, 2, 4, 6, 8), (2, 4, 6, 8), (0, 2, 4, 8),
                         (0, 2, 6, 8), (0, 2, 4, 6, 10), (2, 4, 6, 8, 10)))
    close = rng.choice([row for row in ((0, 2, 4, 6), (0, 2, 4, 8), (2, 4, 6),
                                        (0, 2, 4, 6, 8), (0, 2, 6, 8)) if row != answer])
    reply = rng.choice([other for other in endings if other != tail and (not train or len(other) >= 2)])
    out = []
    previous = None
    for i, pcs in enumerate(phrases.harmony(plan["chords"], plan["loop_bars"])):
        tones = [m for m in range(50, 76) if m % 12 in pcs]
        grips = [tones[j:j+3] for j in range(len(tones)-2)
                 if 55 <= tones[j+1] <= 67 and tones[j+2]-tones[j] <= 9]
        if not grips:
            # A single-note custom chord has no three-string inversion.
            from . import genres
            return genres.banjo_roll(plan["melody"], plan["chords"], plan["loop_bars"], plan["seed"])
        cue = next((m for t, _, m, _ in plan["melody"] if t//16 == i), 62)
        target = cue + 12*round((62-cue)/12)

        def cost(grip):
            distance = abs(grip[1]-target)
            if previous:
                jump = abs(out[-1][2]-grip[1])
                distance += .15*sum(abs(a-b) for a, b in zip(previous, grip))
                distance += 4*max(0, jump-6) + 1.8*(not jump)
            return distance

        previous = min(grips, key=cost)
        if i % 2:
            times = close if i % 4 == 3 else answer
        else:
            times = (0, 2, 4, 6, 8) + (tail if i % 4 == 0 else reply)
        for j, t in enumerate(times):
            slot = hand[j]
            last = j == len(times)-1
            if last and i % 2 and j >= 3:
                # Let an inside string ring under the turnaround.
                slot = 1 if hand[j-1] != 1 else hand[1]
            room = (times[j+1] if not last else 16)-t
            gate = min(room-.12, 3.45 if last else 2.72)
            gain = 90 if not j else 81 if t % 4 == 0 else 72 if slot == 0 else 65
            out.append((i*16+t, round(gate, 2), previous[slot], gain+rng.randint(-3, 3)))
    return out


def roll_return(bar, line):
    """End a returning roll on a real string from the hook's grip."""
    if bar.final_hook and bar.last:
        t, _, m, v = line[-1]
        return [*line[:-1], (t, max(.5, 13.5-t), m, min(105, v+9))]
    if bar.i % 4 == 3 and len(line) >= 3:
        t, _, m, v = line[-2]
        return [*line[:-2], (t, min(4., 15.8-t), m, v)]
    if bar.final_hook and bar.i % 4 == 2 and len(line) > 5:
        t, _, m, v = line[4]
        return [*line[:4], (t, 3.45, m, v)]
    return line


def theme(plan):
    """Two bars of call and answer. Keep the pickup recognizable over changed chords."""
    rng = random.Random(plan["seed"]^0xAFF)
    harmony = phrases.harmony(plan["chords"],plan["loop_bars"])
    mode = enabled(plan)
    call,answer = _theme_rhythm(mode, plan["seed"])
    steel = plan["sounds"]["melody"] == "live:pedalsteel"
    if steel:
        call, answer = _steel_rhythm(plan["seed"])
    melodic = T.scale_notes(plan["root"],plan["scale"])
    # Major or minor pentatonic for moving tones. Accents return to the chord.
    indices = (0,1,2,4,5) if plan["scale"]=="major" else (0,2,3,4,6)
    passing = {melodic[i%len(melodic)] for i in indices}
    register = rng.randint(64,70)
    shape = rng.choice(((0,2,4,7,4),(0,-3,2,4,2),(0,5,4,2,0),(0,3,5,3,-2),
                        (0,-2,-5,-2,0),(0,4,2,0,-3)))
    reply = rng.choice(((4,2,0,-3), (2,4,2,0), (0,-3,0,2), (-3,0,2,0)))
    out=[]
    for i,pcs in enumerate(harmony):
        if not pcs:
            continue
        start=16*i
        times=call if not i%2 else answer
        if i%4==3:
            times=answer[:2]+(10,) if len(answer)>2 else answer
        if i==6:
            times=call[:-1]
        base=phrases.nearest(register+(2 if i>=4 else 0),pcs)
        for j,t in enumerate(times):
            last=j==len(times)-1
            distance=shape[j] if not i%2 else reply[j]
            if last and i%4==3:
                distance=-3
            choices=pcs if last or not j or t%4==0 else passing
            pitch=phrases.nearest(base+distance,choices,57,79)
            if j and not last and out[-1][2]==pitch:
                alternatives=choices-{pitch%12}
                if alternatives:
                    pitch=phrases.nearest(pitch+(2 if not i%2 else -2),alternatives,57,79)
            stop=times[j+1] if not last else 12 if i%2 else 16
            length=min(stop-t-.12, (5.7 if mode=="brushes" else 4.7) if last else (stop-t)*.93)
            if steel:
                length = min(stop-t-.08, 7.8)
            v=(91 if not j else 82 if t%4==0 else 70)+rng.randrange(-4,5)
            out.append((start+t,round(length,3),pitch,v))
    from . import drums, songcraft
    if plan["design"].get("modal_turns") == 1 and not plan.get("fixed_harmony"):
        out = [note for i, chord in enumerate(harmony)
               for note in songcraft._modal_fill([n for n in out if n[0]//16 == i], chord, plan["bpm"])]
    return phrases.swing_releases(out, drums.swing_for(plan)) or plan["melody"]


def turns(plan):
    """A saved two-bar bass-drum phrase, with the original backing on older takes."""
    from . import songcraft
    return ((plan.get("design") or {}).get("country_turns") == 1 and enabled(plan)
            and songcraft.active(plan) and plan["density"] != "full"
            and not {"drums", "bass"}.intersection(plan.get("edited_parts", ()))
            and plan["rhythm"]["fills"] == "auto")


def rhythm_section(plan, *, grid=False):
    """The automatic acoustic band can keep playing under a written bass part."""
    design = plan.get("design") or {}
    rhythm = plan.get("rhythm") or {}
    return (design.get("country_performance") == 1 and design.get("song_pocket") == 1
            and enabled(plan) in ("brushes", "porch", "radio", "highway", "train", "shuffle")
            and plan.get("density") in ("balanced", "open") and bool(rhythm)
            and ("drums" not in plan.get("edited_parts", ()) or grid and rhythm.get("grid_timing") == 2)
            and plan["sounds"]["drums"] != "kit:ref"
            and not any(plan.get(k) for k in ("reference", "kit_source", "custom_sections",
                                              "sketch", "songbook", "instrument_clip", "vocal_fit")))


def walk_fill(plan, bar, kit, low, cut):
    """Give a walking bass the last eighth before the band's next downbeat."""
    mode = enabled(plan)
    if (not low or cut < 16 or not (bar.last or bar.i % 4 == 3)
            or mode not in ("brushes", "porch", "radio", "highway")
            or not rhythm_section(plan) or not turns(plan)
            or low[-1][0] != 14 or not any(
                t >= 13 and k in ("snare", "htom", "ltom") for t, k, _ in kit)):
        return kit, low

    # Keep each supporting kick at its written position. Feather it under
    # the snare on four, then let the bass player's approach note lead.
    walk = any(t == 12 for t, *_ in low)
    lift = bar.last and (bar.next_hook or bar.role in ("Verse", "Hook", "Pre-Hook"))
    strong = mode in ("radio", "highway")
    hits = []
    for t, voice, v in kit:
        if voice == "kick":
            if t == 12 and walk:
                v = min(v, 43 if strong else 38)
            elif t == 14:
                v = min(v, 54 if strong else 46)
        elif t >= 13 and voice in ("snare", "htom", "ltom"):
            # Brush into a new section. On the road kit keep the early
            # snare and a softer tom, leaving the last sixteenth empty.
            if mode == "brushes" and lift and t == 15:
                v = round(v * .74)
            elif t == 14 and voice in ("htom", "ltom") and lift:
                v = round(v * (.80 if strong else .69))
            elif not walk and lift and t == 15 and voice == "snare" and plan["bpm"] <= 100:
                v = round(v * .72)
            elif not (t == 13 and (strong or lift)):
                continue
        hits.append((t, voice, v))

    # Dampen the long approach with the fretting hand. Short Bounce
    # pickups and the root and fifth on beats one and three stay intact.
    if low[-1][1] >= 1.78:
        low = [(t, min(d, 1.43 if t == 14 else 1.60) if t >= 12 else d,
                m, min(v, 71) if t == 14 else v, g) for t, d, m, v, g in low]
    return hits, low


def turnaround(plan, bar, kit, low, cut):
    """Let one player lead the last beat. Keep the first statement intact."""
    mode = enabled(plan)
    if (mode not in ("brushes", "shuffle", "train") or not low or cut < 16
            or bar.role not in ("Verse", "Pre-Hook", "Hook", "Bridge")
            or not (bar.last or bar.i % 4 == 3)
            or bar.role == "Hook" and not bar.visit and not bar.phrase
            or not rhythm_section(plan) or not turns(plan)
            or plan["rhythm"]["bass"] != "auto" or plan.get("take") == "Space"):
        return kit, low

    lift = bar.last and bar.next_hook
    pickup = low[-1][0] == 14
    if mode == "brushes":
        # A pluck back on the same root before the next downbeat is
        # sometimes just another kick. Hold the fifth instead. Keep a
        # real step into the next chord, including the walk into a hook.
        if (not lift and pickup and len(low) == 3 and low[1][0] == 8
                and low[0][2] == low[2][2] and plan.get("take") != "Bounce"):
            t, d, m, v, g = low[1]
            low = [low[0], (t, max(d, 6.75), m, v, g)]
            kit = [h for h in kit if h[:2] != (14, "kick")]
        if not lift:
            kit = [h for h in kit if not (h[0] >= 13 and h[1] == "snare")]
        return kit, low

    if not any(t >= 13 and k in ("htom", "ltom", "snare") and v > 42 for t, k, v in kit):
        return kit, low
    # Do not mistake the train drummer's ordinary accented offbeat for
    # a fill. The right hand has to move off the drum on beat four first.
    if mode == "train" and not any(t == 12 and k == "snare" and v > 65 for t, k, v in kit):
        return kit, low
    hits = []
    for t, k, v in kit:
        if k == "kick" and t >= 12 and pickup:
            v = min(v, 48 if t == 14 else 44)
        if t >= 13 and k in ("snare", "htom", "ltom"):
            if not lift:
                continue
            v = round(v * (.76 if pickup and t >= 14 else .9))
        hits.append((t, k, v))
    if not lift and not (bar.last and bar.role == "Hook"):
        if mode == "train":
            # Stick with the roll inside a verse. Accent the offbeat
            # before the new bar, leaving space after the last phrase.
            lag = plan["humanize"]
            hits.extend(((13+.054*lag, "snare", 18),
                         (14+.078*lag, "snare", 56 if pickup else 69)))
            if not bar.last:
                hits.append((15-.031*lag, "snare", 22))
        elif bar.role != "Verse" or bar.visit:
            # The brush and walking bass share a single triplet.
            hits.append((13 if pickup else 14, "snare", 39 if pickup else 51))
    return sorted(hits), low


def _two_step(plan, bar, mode, seed, repeat):
    """Keep the one and three under the bass; move the heel after a strum."""
    # The first bar belongs to the lyric. Keep its first two kicks stable,
    # even after a drum reroll. A single offbeat can anticipate the answer.
    rng = random.Random(seed ^ 0x47D9)
    part = bar.i % 4
    verse = bar.role == "Verse"
    lift = bar.final_hook or plan.get("take") == "Bounce"
    if mode == "radio":
        # The right foot cues the acoustic upstroke, then answers it in
        # the other half of the bar. Save the longer run for the last hook.
        call = rng.choice(((3, 10), (6,), (6, 14), (3, 6), (6, 10), (3, 14)))
        answers = ((6, 10), (3, 14), (10,), (3, 6), (6, 14), (3, 10), (14,))
        i = (rng.randrange(len(answers))+repeat) % len(answers)
        answer = answers[i] if answers[i] != call else answers[(i+1) % len(answers)]
        extra = answer if part == 1 else call
        if verse and not bar.visit:
            extra = () if not part else (extra[-1],)
        elif lift and part == 2:
            extra = (3, 6, 10) if 3 in call else (6, 10, 14)
        return sorted((0, 8, *extra))
    if mode == "train":
        # The snare roll and hi-hat pedal keep moving through the spaces in
        # the bass drum. Leave beat four to the pedal on the lighter call.
        head = rng.choice(((4, 12), (4,), (4, 12), (4, 14)))
        reply = ((4,), (12,), (4, 12), (4, 14), (4, 12, 14))
        tail = reply[(rng.randrange(len(reply))+repeat) % len(reply)]
        if verse and not bar.visit:
            head = (4,) if 12 in head else ()
            tail = () if 12 in tail else (12,)
        elif lift and part == 2:
            head = (4, 12, 14)
        return sorted((0, 8, *(tail if part == 1 else head)))

    head, turns = {
        "brushes": ((0, 0, 0, 10, 14), (0, 10, 0, 14)),
        "porch": ((0, 0, 10, 14), (10, 0, 6, 14)),
        "highway": ((0, 10, 10, 14), (6, 10, 14, 6, 0)),
    }[mode]
    call = rng.choice(head)
    answer = turns[(rng.randrange(len(turns))+repeat) % len(turns)]
    if call == answer and call:
        # Answer an early push with a late pickup, or leave the snare alone.
        answer = 0 if mode == "brushes" else 6 if call == 14 else 14
    if verse and not bar.visit:
        # Leave the first line of verse one bare. A soft heel can lead into
        # the third bar as the guitar answers the singer.
        call = 0
        if mode == "brushes" or answer == 6:
            answer = 0
    if part == 2 and mode == "highway" and lift:
        return [0, 6, 8, 10]
    extra = answer if part == 1 else call
    return sorted((0, 8, extra)) if extra else [0, 8]


def _pulse(plan, bar, mode, kick, fill):
    """A two-bar kick answer, with room for a bass walk in the fourth bar."""
    if fill or bar.last or bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B"):
        return kick
    seed = plan["rhythm"]["seed"]
    part = bar.i % 4
    repeat = bar.phrase + int(bar.role == "Loop B") + bar.visit
    if (turns(plan) and part < 3 and plan.get("density") != "open"
            and plan.get("take") != "Space"):
        return _two_step(plan, bar, mode, seed, repeat)
    # Consecutive seeds are common in the producer. Pick independently of
    # the fill and bass choices, then vary the answer on each return.
    variant = (random.Random(seed ^ 0x4516).randrange(4) + repeat) % 4
    quiet = (bar.role == "Verse" and not bar.visit or plan.get("take") == "Space"
             or plan.get("density") == "open")
    if mode == "train":
        # Let the sticks carry the second and fourth beats under the verse.
        if quiet:
            return [0, 8] if part % 2 else [0, 4, 8]
        if part == 1:
            return ([0, 4, 8, 12], [0, 8, 12], [0, 4, 8], [0, 4, 8, 14])[variant]
        if part == 2 and bar.final_hook:
            return [0, 4, 8, 12, 14]
    elif quiet:
        return [0, 8]
    elif part == 1:
        second = {"brushes": (None, 10, None, 14),
                  "porch": (10, None, 6, 14),
                  "radio": (3, 6, 10, 14),
                  "highway": (6, 10, 14, 6)}[mode][variant]
        return [0, 8] if second is None else sorted((0, 8, second))
    elif part == 2 and mode == "highway" and (variant == 3 or bar.final_hook):
        return [0, 6, 8, 10] if bar.final_hook else [0, 8, 10]
    return kick


def _cymbals(plan, bar, mode, kit, quiet, fill):
    """Play a two-bar right-hand pattern over the steady thumb and bass.

    On a ballad the snare carries a beat alone. On the road groove keep
    the eighths driving, opening one near a turnaround. The porch player
    leans into the offbeat and answers it two beats later.
    """
    if bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B", "Pre-Hook"):
        return kit
    seed = plan["rhythm"]["seed"]
    turn = (seed//5 + bar.phrase + bar.visit + (bar.role == "Loop B")) % 4
    side = (seed//31 + bar.i) % 2
    push = bar.final_hook or plan.get("take") == "Bounce"
    sparse = plan["density"] == "open" or plan.get("take") == "Space"
    accent = (2, 10, 6, 14)[(turn + 2*side) % 4]
    lift = (4, 12)[side ^ (turn//2)]
    amount = plan["humanize"]
    late = {"brushes": 19, "porch": 14, "highway": 6, "radio": 9}[mode]
    out = []
    for t, voice, v in kit:
        if voice not in ("hat", "openhat", "ride"):
            out.append((t, voice, v))
            continue
        off = t % 4 == 2
        if t in (4, 12):
            if t == lift and (sparse or mode != "highway" and not push and (quiet or turn != 2)):
                continue
            v -= 6 if mode != "highway" else 3
        elif off:
            if (not push and t == (accent+8) % 16 and (sparse or mode == "brushes" or
                    mode == "porch" and not quiet and side)):
                continue
            if t == accent:
                v += 12 if mode == "porch" else 8
            elif mode == "brushes":
                v -= 5
            if mode == "highway" and t == 14 and not fill and not quiet and (push or turn == 1 and side):
                voice, v = "openhat", max(v, 57)
        elif t in (0, 8) and (t == 0) == bool(side):
            v += 5
        # A stroke can be behind the beat without moving to the next
        # sequencer step. Keep the opening downbeat exactly on the kick.
        if t:
            lag = (late + (2 if t == accent else 0)) if off else late*.29
            t += min(.15, lag*amount*plan["bpm"]/15000.)
        out.append((round(t, 5), voice, v))
    return out


def _shuffle_kit(plan, bar, cut, rng, fill):
    """Two-beat shuffle. The hat plays long-short pairs against a steady heel."""
    seed = plan["rhythm"]["seed"]
    chorus = bar.role in ("Hook", "Loop", "Loop A", "Loop B")
    verse = bar.role == "Verse" and not bar.visit
    open_space = plan.get("take") == "Space" or plan["density"] == "open"
    lift = bar.final_hook or plan.get("take") == "Bounce"
    turn = (seed//7 + bar.phrase + bar.visit + int(bar.role == "Loop B")) % 4
    pulse = [0, 8]
    if not open_space and not verse and not fill:
        pickups = ((6, 10), (None, 6), (10, 14), (2, 10), (6, 14), (None, 10))
        cue = pickups[(seed//19 + turn) % len(pickups)][bar.i % 2]
        if cue and (chorus or bar.i % 2):
            pulse.append(cue)
    out = [(t, "kick", (94 if not t else 84 if t == 8 else 68) - 6*verse) for t in pulse]
    if chorus and not bar.i and not open_space:
        out.append((0, "crash", 71 if lift else 59))
    # The left hand brushes in front of the last backbeat. The right
    # moves to a ride for a returning chorus; the foot closes on two and four.
    ride = chorus and not open_space and (lift or bar.visit and turn in (1, 3))
    back = "rim" if verse or open_space else "snare"
    for beat in range(4):
        t = beat*4
        if beat % 2:
            lag = (12. + (2 if beat == 3 else 0))*plan["humanize"]*plan["bpm"]/15000.
            out.append((t+lag, back, (68 if back == "rim" else 84) + 3*(beat == 3)))
        if fill and beat == 3:
            break
        v = (63 if beat % 2 == 0 else 54) - 5*verse
        if not open_space or not beat % 2:
            out.append((t, "ride" if ride else "hat", v+rng.randint(-3, 3)))
        if (not open_space and (not verse or beat % 2 or bar.i % 2) or open_space and beat in (1, 3)):
            up = 48 + 5*(beat % 2) - 6*verse
            voice = "openhat" if beat == 3 and chorus and not ride and turn == 2 and bar.i % 2 else "hat"
            out.append((t+2, "ride" if ride else voice, up+rng.randint(-4, 3)))
    if fill:
        # At a 2:1 swing, 12, 13 and 14 play as an eighth-note triplet.
        if bar.last or turn % 2:
            out.extend(((13, "htom", 61), (14, "ltom", 74)))
        else:
            out.append((14, "snare", 54))
    elif not open_space and not verse and bar.i % 2 and plan["rhythm"]["fills"] != "off":
        out.append((2 if turn % 2 else 10, "snare", 38))
    return sorted(hit for hit in out if hit[0] < cut)


def kit(plan,bar,cut,rng):
    """One drummer. Hold the backbeat, answer vocal gaps, choose a fill at the turn."""
    mode=enabled(plan)
    train=mode=="train"
    hook=bar.role in ("Hook","Loop","Loop A","Loop B")
    first=bar.role=="Verse" and not bar.visit
    quiet=first or (bar.role=="Bridge" and bar.i<2)
    rising=bar.role=="Pre-Hook" or bar.final_hook
    turn=(bar.i+plan["rhythm"]["orbit"]+bar.visit)%4
    fills=plan["rhythm"]["fills"]
    fill=fills!="off" and (bar.last or (fills=="more" and bar.i%2) or
                            (fills=="auto" and bar.i%4==3 and not quiet))
    if mode == "shuffle":
        return _shuffle_kit(plan, bar, cut, rng, fill)
    kick=[0,4,8,12] if train else [0,8]
    if not train and (hook or rising or bar.visit) and mode!="brushes":
        if mode=="highway" and bar.i%2==1:
            kick.append(6)
        elif turn==2 and bar.i%2 and not fill:
            kick.append(10)
    if fill and (bar.last or turn%2) and not train:
        kick.append(14)
    from . import songcraft
    develop = songcraft.active(plan) and "bass" not in plan.get("edited_parts", ())
    seed = plan["rhythm"]["seed"] if develop else plan["seed"]
    if develop and fills == "auto":
        kick = _pulse(plan, bar, mode, kick, fill)
    kit=[(t,"kick", (95 if t==0 else 85 if t==8 else 68)-(9 if quiet else 0)) for t in kick]
    if develop and turns(plan):
        # Keep pickups behind the alternating bass. A rock chorus can lean
        # into the first approach, but the downbeat remains the accent.
        lift = (7 if mode in ("highway", "radio") and hook else -7 if mode == "brushes" else 0)
        kit = [(t, voice, v + (lift if t in (3, 6, 10, 14) else 0)) for t, voice, v in kit]
    if hook and not bar.i and (mode!="brushes" or bar.final_hook):
        kit.append((0,"crash",73 if bar.final_hook else 60))
    # The train's ghost strokes sit under the accented offbeats.
    if train:
        from . import country_player
        feather = country_player.phrasing(plan, "drums")
        for t in range(12 if fill else 16):
            if quiet and t%2 and t<8:
                continue
            v=78 if t%4==2 else 49 if t%2==0 else 29
            lag = .045*(t%2)
            if develop:
                # One hand accents the offbeat; the other plays a softer
                # double and leans into the next accent. Keep the roll moving.
                if t % 4 == 2 and (t//4+seed+bar.i) % 2:
                    v -= 9
                elif t % 4 == 3:
                    v += 7
                lag = (0., .054, .078, -.031)[t % 4]
            v += rng.randint(-5,4)
            if feather and t % 4 != 2:
                # The leading hand accents the offbeat. Keep the rebound
                # under the guitar and clear the foot on the quarter notes.
                v = round(v * (.56 if t % 2 else .62))
            kit.append((t+lag*plan["humanize"],"snare",v))
        kit.extend((t,"pedal",54) for t in (4,12))
    else:
        # These accents belong to the written brush part. Muting room
        # processing or changing one hat must leave every snare intact.
        wire = (develop and mode == "brushes" and plan["sounds"]["drums"] == "kit:brushroom"
                and (plan.get("design") or {}).get("country_touch") == 1
                and plan.get("humanize", .2) > 0 and "drums" not in plan.get("edited_parts", ())
                and not (plan.get("sketch") or plan.get("instrument_clip") or plan.get("vocal_fit"))
                and (not plan.get("custom_sections") or plan.get("_audition", {}).get("generated_form")))
        for t in (4,12):
            nash_90s = (plan.get("design") or {}).get("nashville_90s") == 1
            voice="rim" if quiet and mode!="brushes" and not nash_90s else "snare"
            # Use the actual brush takes even on the stronger strokes.
            v=(78 if (quiet and nash_90s) else 65 if quiet else 77 if mode=="brushes" else 82)+(3 if t==12 else 0)
            if nash_90s and hook and not fill:
                kit.append((t + 0.03, "perc", 52 if t == 4 else 58))
            if wire:
                # Lean on two, answer on four, then back off before a
                # turnaround. The rhythm and the drummer's timing stay put.
                side = (bar.i + bar.visit + seed//13) % 2
                rise = (0, 2, 1, -2)[(bar.i + bar.phrase + seed//31) % 4]
                lean = 2 if (t == 4) == bool(side) else -4
                v += round((rise + lean - 2*(fill and t == 12)) * min(1., 2.5*plan["humanize"]))
            if develop:
                # The backbeat sits behind the kick; the heel stays on time.
                ms = {"highway": 5., "porch": 12., "brushes": 17., "radio": 8.}[mode]
                t += min(.18, (ms + (2 if t == 12 else 0))*plan["humanize"]*plan["bpm"]/15000.)
                if (mode == "radio" and hook and fills != "off" and plan.get("take") != "Space"
                        and plan.get("density") != "open" and (t >= 12 or bar.visit or bar.final_hook)):
                    # One tambourine hand follows the snare. Open up from
                    # beat four to both backbeats as the chorus returns.
                    fresh = rhythm_section(plan) and turns(plan)
                    if not fresh or (t >= 12 and not fill or t < 12 and (bar.final_hook or bar.i % 2)):
                        # The hand playing a fill is off the tambourine.
                        # Keep the second backbeat lighter under a lyric.
                        level = 69 if bar.final_hook else 57
                        if fresh:
                            level = (61 if bar.final_hook else 52) - (6 if (t < 12) == bool(bar.i % 2) else 0)
                        kit.append((t, "perc", level))
            kit.append((t,voice,v))
        pulse=4 if quiet and mode=="brushes" else 2
        nashville_hats = (plan.get("design") or {}).get("nashville_strum") == 1 and mode != "brushes"
        for t in range(0,12 if fill else 16,pulse):
            voice="ride" if bar.final_hook and t%4==0 else "hat"
            if t==14 and not quiet and turn==2 and mode!="brushes":
                voice="openhat"
            if nashville_hats:
                v = (76 if not t % 4 else 56) + (4 if rising else -6 if quiet else 0)
            else:
                v=(62 if not t%4 else 43)+(5 if rising else -6 if quiet else 0)
            kit.append((t,voice,v+rng.randint(-4,4)))
        if not fill and not quiet and turn==1:
            kit.append((10,"snare",37))
        if develop and fills != "more" and plan.get("density") != "full":
            kit = _cymbals(plan, bar, mode, kit, quiet, fill)
    if fill:
        if train:
            kit.append((12,"snare",83))
        choices=(((14,"snare",49),(15,"snare",68)),
                 ((13,"snare",46),(14,"htom",70),(15,"ltom",79)),
                 ((14,"ltom",72),))
        n=(seed+bar.visit+bar.i//4)%3
        kit.extend(choices[0 if mode=="brushes" else n])
    return sorted(e for e in kit if e[0]<cut)


def connect_bass(plan, notes, chord, dest):
    """Place the alternating bass and its walk in reach of the next downbeat."""
    if not 2 <= len(notes) <= 4 or any(g is not None for *_, g in notes):
        return notes
    # The generated country player centers each new root around C2. Include
    # the open E string below it when stepping up to F or F sharp.
    root = T.degree_pitch(plan["root"], plan["scale"], dest) % 12
    goal = phrases.nearest(36, {root}, 29, 48)
    pitches = [n[2] for n in notes]
    # The right hand hasn't resolved a suspended fourth yet. A long
    # major third on beat three would sound a semitone below it. Keep
    # the low player's pulse and use the other stable string instead.
    if (plan["design"].get("harmony_performance") == 1
            and (pitches[0]+5) % 12 in chord and (pitches[0]+4) % 12 not in chord
            and (pitches[0]+7) % 12 in chord):
        for j, (t, d, m, v, g) in enumerate(notes):
            if t not in (6, 8) or (m-pitches[0]) % 12 != 4:
                continue
            tones = {pitches[0] % 12, (pitches[0]+7) % 12}
            following = pitches[j+1] if j+1 < len(pitches) else goal
            choices = [n for n in range(28, 49) if n % 12 in tones and n != pitches[j-1]]
            pitches[j] = min(choices, key=lambda n: (n == following, abs(n-pitches[j-1])+abs(n-following), abs(n-m)))
            notes = [*notes[:j], (t, d, pitches[j], v, g), *notes[j+1:]]
    if (len(notes) == 3 and notes[1][0] == 6 and notes[2][0] == 8 and turns(plan)
            and enabled(plan) == "highway" and pitches[1]-pitches[0] == 4):
        # On the push into three, leave the diatonic fourth available to
        # the singer. Play the fifth under a returning root, or pass through
        # the second when the following bass note already has the fifth.
        # Pick from the key so muting the guide cannot change the backing.
        first, third, landing = pitches
        scale = T.scale_notes(plan["root"], plan["scale"])
        fifth = (first+7) % 12
        if (third+1) % 12 in scale and fifth in chord and third % 12 in chord:
            pc = (first+2) % 12 if landing % 12 == fifth else fifth
            options = [n for n in range(28,49) if n % 12 == pc and pc in scale
                       and (n+1) % 12 not in chord and 0 < abs(n-first) <= 7 and 0 < abs(n-landing) <= 7]
            if options:
                pitches[1] = min(options, key=lambda n: abs(n-first)+abs(n-landing))
                t, d, _, v, g = notes[1]
                notes = [notes[0], (t, d, pitches[1], v, g), notes[2]]
    # An arranged rest can take the second eighth note off a two-note walk.
    walk = notes[-1][0] in (12, 14) and pitches[-1] % 12 != pitches[0] % 12
    modal = walk and plan["design"].get("modal_turns") == 1 and not plan.get("fixed_harmony")

    def stroke(t, d, key, v, g):
        # The strummer can still be holding a low string from beat
        # three. Touch the passing fret lightly on either side of it.
        if modal and t >= 12 and ((key+1) % 12 in chord or (key-1) % 12 in chord and key >= 41):
            d = min(d, round(.145*plan["bpm"]/15, 4))
        return t, d, key, v, g

    steps = [abs(a-b) for a,b in pairwise([*pitches, goal])]
    stuck = any(a[2] == b[2] and b[0]-a[0] <= 4 for a,b in pairwise(notes))
    clean = (0 < steps[-1] <= 2 and all(0 < d <= 4 for d in steps[1:])
             and all((n+1) % 12 not in chord for n in pitches[2:]))
    if max(steps) <= 12 and (clean if walk else not stuck):
        return [stroke(*n) for n in notes] if modal else notes
    scale = T.scale_notes(plan["root"], plan["scale"])
    choices = []
    for t, _, m, *_ in notes[1:]:
        if walk and t == notes[-1][0]:
            # The last step can approach from either side. Avoid sustaining
            # a half step below the guitarist's ringing thumb string.
            choices.append([n for n in range(max(28, goal-2), goal+3)
                            if n != goal and n % 12 in scale] or [m])
        elif walk and t == 12:
            # Walk through the current chord's third or a short diatonic
            # passing note. A near neighbour can turn back into the new root.
            choices.append([n for n in range(max(28, goal-5), goal+6)
                            if n % 12 in scale and (n+1) % 12 not in chord] or [m])
        elif t == 8:
            # On beat three a third or fifth connects two positions when
            # folding a high octave down would merely repeat the root.
            tones = [m] + [n for n in range(28, 49) if n != m and n % 12 in chord]
            if walk and len(notes) == 3 and {(goal+i) % 12 for i in (3, 7, 10)} <= chord:
                # A major triad above the coming relative minor makes a
                # minor seventh. Anticipate it, then step away and return.
                tones.append(goal)
            choices.append(tones)
        else:
            choices.append([n for n in (m, m-12, m+12) if n == m or 28 <= n <= 48])

    def cost(path):
        # Charge more for changing the two-beat pulse than for taking a
        # different route on beat four. Never move the first note or kick.
        motion = (pitches[0], *path, goal)
        distances = [abs(a-b) for a,b in pairwise(motion)]
        penalty = sum(20*max(0, d-12) + .44*max(0, d-7) + .14*d for d in distances)
        penalty += sum(1.5 if m % 12 == n % 12 else 3.5 if t == 8 else 1.8
                       for (t, _, m, *_), n in zip(notes[1:], path) if m != n)
        penalty += 6*distances[:-1].count(0)
        penalty += 2.2*(not distances[-1] and pitches[-1] != goal)
        if walk:
            penalty += 14*((path[-1]+1) % 12 in chord)
            penalty += sum(.9*max(0, d-3) for d in distances[1:-1])
            # The guitar can ring its lowest root again on beat three.
            # Keep an added ninth on the high strings while the bass
            # starts its walk from a third or fifth. Short steps on beat
            # four can still pass through the ninth.
            if turns(plan) and pitches[0] >= 38 and notes[1][0] == 8 and (pitches[0]+2) % 12 in chord:
                penalty += 4.*(abs(pitches[0]-path[0]) == 2)
                penalty += 1.2*sum(max(0, d-4) for d in distances[1:-1])
            # Once the line is moving, prefer a direct walk to a zigzag.
            penalty += .91*sum((b-a)*(c-b) < 0 for a,b,c in zip(motion, motion[1:], motion[2:]))
        return penalty

    line = min(product(*choices), key=cost)
    return [notes[0], *(stroke(t, d, key, v, g) for (t, d, _, v, g), key in zip(notes[1:], line))]


def low(plan,bar,kit,degree,dest,cut,shift):
    """Anchor the first and third beats. Walk up or down to the incoming root."""
    from . import songcraft
    develop = songcraft.active(plan)
    def at(deg,center):
        pc=T.degree_pitch(plan["root"],plan["scale"],deg)%12
        return phrases.nearest(center,{pc},29,48)
    root=at(degree,36)
    fifth=at(degree+4,root-1)
    target=at(dest,36)
    if (plan.get("design") or {}).get("nashville_90s") == 1 and cut >= 14:
        # Iconic 90s Neon Moon driving Nashville bass pocket:
        # Root on 1, anticipating bounce on & of 2 (step 6), fifth on 3 (step 8),
        # and smooth diatonic 2-note walking lead-ins on beats 4 & 4.5 into every
        # chord change (or sweet 3rd/5th bounce when holding the same chord).
        v0 = 96 if bar.role != "Verse" else 88
        b_notes = [(0, root, v0), (6, root, v0 - 14), (8, fifth, v0 - 6)]
        if root != target:
            sign = 1 if target > root else -1
            p1 = at(dest - 2 * sign, target - sign * 4)
            p2 = at(dest - sign, target - sign * 2)
            b_notes.extend([(12, p1, v0 - 10), (14, p2, v0 - 8)])
        else:
            bounce = at(degree + 2, root + 4) if bar.i % 2 == 0 else fifth
            b_notes.append((14, bounce, v0 - 12))
        b_notes = [n for n in b_notes if n[0] < cut]
        out = []
        for j, (t, p, v) in enumerate(b_notes):
            stop = b_notes[j + 1][0] if j + 1 < len(b_notes) else cut
            gate = 0.92 if t >= 12 else 0.88
            out.append((t, round((stop - t) * gate, 3), T.in_register(p + shift), v, None))
        return out
    walk=((bar.last or bar.i%4==3) and root!=target and cut>=14
          and plan.get("take")!="Space" and plan["rhythm"]["fills"]!="off")
    # Re-enter the second verse with a third in place of the alternating
    # fifth. Leave the two-beat pulse under the vocal unchanged.
    reply=at(degree+2,root+4) if bar.role=="Verse" and bar.visit and bar.i%4==1 else fifth
    notes=[(0,root,94),(8,reply,80)]
    if walk:
        sign=1 if target>root else -1
        passing=at(dest-sign,target-sign*2)
        if abs(target-root)>=4 and enabled(plan)!="brushes":
            notes.append((12,at(dest-2*sign,target-sign*4),72))
        notes.append((14,passing,76))
    elif any(t==14 and v=="kick" for t,v,_ in kit):
        notes.append((14,root,69))
    elif enabled(plan)=="highway" and any(t==6 and v=="kick" for t,v,_ in kit):
        notes.insert(1,(6,at(degree+2,root+4),69))
    if develop and plan.get("take") != "Bounce":
        mode = enabled(plan)
        seed = plan["rhythm"].get("bass_seed", plan["rhythm"]["seed"])
        turn = (random.Random(seed ^ 0x91F3).randrange(4) + bar.visit + bar.phrase) % 4
        if mode == "shuffle" and not walk and plan.get("take") != "Space" and plan["density"] != "open":
            # Answer a lighter kick with a short fifth or third. Hold
            # beats one and three through the quiet verse.
            if bar.role in songcraft.CHORUS and not bar.last:
                feet = {t for t, v, _ in kit if v == "kick"}
                third = at(degree+2, root+4)
                if 6 in feet:
                    notes.insert(1, (6, third if turn % 2 else fifth, 69))
                    if not turn % 2:
                        notes[2] = (8, root, 81)
                elif 10 in feet and turn in (0, 2):
                    notes.append((10, root, 70))
        elif mode == "radio" and not walk:
            # The electric player holds the root through a light verse.
            # Play into three on a kick, then land the fifth or a high root.
            if bar.role == "Verse" and not bar.visit and not bar.i % 2:
                notes = [notes[0]]
            elif bar.role in songcraft.CHORUS and not bar.last:
                strokes = {t for t,v,_ in kit if v == "kick"}
                landing = root+12 if (bar.i+turn) % 3 == 1 and root <= 36 else fifth
                notes = [(t, landing, 83) if t == 8 else (t, m, v) for t,m,v in notes]
                if 6 in strokes and 14 not in strokes:
                    notes.insert(1, (6, fifth if landing != fifth else root, 68))
        elif mode == "brushes" and bar.role == "Verse" and not bar.visit and not bar.i % 2 and not walk:
            # A slow ballad can pedal through the kick on three.
            notes = [notes[0]]
        elif bar.role in songcraft.CHORUS and not walk and not bar.last:
            # Hold the tonic under the very first word, then change the
            # second beat-three reply on the lift, keeping the walk intact.
            if mode == "highway" and bar.i % 4 == 2:
                notes = [(t, root+12, 79) if t == 8 else (t, m, v) for t,m,v in notes]
            elif mode in ("porch", "brushes") and bar.i % 4 == 1:
                notes = [(t, at(degree+2,root+4), 77) if t == 8 else (t,m,v) for t,m,v in notes]
            if mode == "train" and bar.i % 4 == 2:
                reply = (fifth, root+12, at(degree+2,root+4), root)[turn]
                notes = [(t, reply, 79) if t == 8 else (t,m,v) for t,m,v in notes]
        # Answer the drummer once per phrase. A bass reroll can change the
        # approach and release, without moving the kick or inventing a fill.
        if (not walk and bar.i % 4 == 1 and plan["rhythm"]["fills"] == "auto"
                and not bar.last and bar.role in (*songcraft.CHORUS, "Verse")):
            if (notes[-1][0] == 8 and any(t == 10 and v == "kick" for t,v,_ in kit)
                    and turn in (0, 2)):
                notes.append((10, root if turn == 0 else root+12, 70))
            if turn in (1, 3):
                tone = at(degree+2,root+4) if turn == 1 else fifth
                notes = [(t, tone, 78) if t == 8 else (t,m,v) for t,m,v in notes]
        if (mode == "radio" and len(notes) >= 3 and notes[1][:2] == (6, root)
                and notes[2][:2] == (8, fifth) and (turn+bar.i) % 3 and turns(plan)
                and "chords" not in plan.get("edited_parts", ())):
            # Alternate the muted root with a short approach to beat
            # three. Walk down through the sixth, or up through the third
            # when the low string puts the fifth above the first note.
            via = at(degree+5, fifth+2) if fifth < root else at(degree+2, root+4)
            if min(root, fifth) < via < max(root, fifth) and abs(via-fifth) <= 4:
                notes[1] = (6, via, 69)
    notes=[n for n in notes if n[0]<cut]
    out=[]
    for j,(t,p,v) in enumerate(notes):
        stop=notes[j+1][0] if j+1<len(notes) else cut
        gate=.64 if plan.get("take")=="Bounce" or enabled(plan)=="train" else .91 if walk else .82
        if develop and not walk:
            if plan.get("take") != "Bounce":
                gate = {"brushes": .92, "train": .57, "highway": .77 if t else .89,
                          "radio": .49 if t == 6 and p != root else .62 if t in (6, 10, 14) else .87 if t else .92,
                          "shuffle": .63 if t in (6, 10, 14) else .78 if t else .84,
                        "porch": .73 if t else .85}[enabled(plan)]
            # Dampen the answering beat with the left hand. A bass reroll
            # gets a fresh release even over an unchanged two-beat pattern.
            bass_seed = plan["rhythm"].get("bass_seed", plan["rhythm"]["seed"])
            shape = (bass_seed//7 + bar.i + bar.visit) % 4
            gate += ((.025, -.076, .035, -.038) if t else (.02, .008, -.032, .015))[shape]
        out.append((t,round((stop-t)*gate,3),T.in_register(p+shift),v-(6 if bar.role=="Verse" else 0),None))
    if enabled(plan) == "shuffle":
        from . import drums
        return phrases.swing_releases(out, drums.swing_for(plan))
    return out


def answer(plan,bar,pcs,lead):
    """A second player finishes a line after the lead has stopped singing."""
    if (plan.get("design") or {}).get("nashville_90s") == 1 and pcs and bar.cut >= 8:
        # Brent Mason-style Telecaster double-stop 3rds/6ths trading with the pedal steel!
        scale_pcs = set(T.scale_notes(plan["root"], plan["scale"]))
        def dstop(step_pos, dur, target, pool, vel):
            hi = phrases.nearest(target, pool or scale_pcs, 64, 76)
            lo_cands = [p for p in range(hi - 5, hi - 2) if p % 12 in (pool or scale_pcs)]
            if not lo_cands:
                lo_cands = [p for p in range(hi - 5, hi - 2) if p % 12 in scale_pcs]
            lo = lo_cands[-1] if lo_cands else hi - 4
            return [(step_pos, min(dur, bar.cut - step_pos - 0.08), lo, max(50, vel - 4)),
                    (round(step_pos + 0.06, 3), min(dur, bar.cut - step_pos - 0.14), hi, vel)]
        if bar.role == "Intro":
            # Iconic Telecaster double-stop opening hook!
            hits = []
            if bar.i % 4 == 0:
                hits.extend(dstop(0.0, 2.4, 69, pcs, 86))
                hits.extend(dstop(2.5, 1.4, 71, scale_pcs, 88))
                hits.extend(dstop(4.0, 3.4, 69, pcs, 84))
                hits.extend(dstop(10.0, 4.8, 69, pcs, 80))
            elif bar.i % 4 == 3:
                hits.extend(dstop(0.0, 1.9, 73, pcs, 86))
                hits.extend(dstop(2.0, 1.9, 71, scale_pcs, 84))
                hits.extend(dstop(4.0, 6.0, 69, pcs, 82))
            else:
                hits.extend(dstop(0.0, 3.4, 71, pcs, 86))
                hits.extend(dstop(4.0, 3.4, 73, pcs, 88))
                hits.extend(dstop(8.0, 5.8, 71, pcs, 82))
            return [h for h in hits if h[0] < bar.cut - 0.5 and h[1] > 0.2]
        if bar.role == "Verse":
            # Spacious vocal verse: one tasteful Telecaster double-stop tag every other bar!
            if bar.i % 2 == 0 and bar.cut >= 14:
                return dstop(10.0, 4.2, 71 if bar.i % 4 else 69, pcs, 72)
            return []
        if bar.role in ("Hook", "Loop", "Loop A", "Loop B", "Pre-Hook") and bar.i % 2 == 1:
            hits = []
            hits.extend(dstop(8.0, 1.85, 69 if bar.i % 4 == 1 else 73, pcs, 84))
            hits.extend(dstop(10.0, 1.85, 71, scale_pcs, 86))
            hits.extend(dstop(12.0, 3.4, 73 if bar.i % 4 == 1 else 69, pcs, 84))
            return [h for h in hits if h[0] < bar.cut - 0.5 and h[1] > 0.2]
        return []
    if not pcs or bar.cut<8 or bar.role not in ("Verse","Hook","Pre-Hook","Loop B"):
        return []
    if bar.i%2==0 or (bar.role=="Verse" and bar.i%4!=1):
        return []
    start=max(8,max((s+d for s,d,*_ in lead),default=0))
    start=int((start+1.999)//2)*2
    register=71 if "solo" not in plan["sounds"]["counter"] else 74
    voice=phrases.nearest(register,pcs)
    from . import songcraft
    seed = plan["design"].get("reply_seed",plan["arrangement_seed"]) if songcraft.active(plan) else plan["seed"]
    fall=(bar.i//2+bar.visit+seed)%2
    other=phrases.nearest(voice+(-4 if fall else 4),pcs)
    return [(t,min(1.9 if i==0 else 3.2,bar.cut-t-.08),p,74-i*6)
            for i,(t,p) in enumerate(((start,voice),(start+2,other))) if t<=bar.cut-1]
