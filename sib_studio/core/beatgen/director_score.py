"""Perform the Director's saved decisions on the normal editable score.

Every lane can stand on its own. No random decision is made at playback.
Drum changes precede the grid editor so it sees exactly what it can replace.
"""
from __future__ import annotations

from . import drums

REST, SOFT, PLAY, LIFT = range(4)
NO_HATS, HANDS, COUNT_IN, TOP, NO_FOOT = range(4, 9)
LANES = ("drums", "bass", "chords", "melody", "counter")
_ROLES = ("Intro", "Verse", "Pre-Hook", "Hook", "Bridge", "Outro")
_HAND = frozenset(("snare", "clap", "rim", "snap"))
_HATS = frozenset(("hat", "shaker", "openhat", "pedal", "ride", "crash"))


def read(plan):
    d = plan.get("director")
    return d if isinstance(d, dict) and d.get("version") == 1 else {}


def valid(rows, length):
    return (isinstance(rows, list) and len(rows) == length and length <= 256
            and all(isinstance(row, list) and len(row) == 6 and
                    all(type(v) is int and 0 <= v <= hi for v, hi in zip(row, (8, 3, 3, 3, 3, 16)))
                    for row in rows))


def check(d):
    """Bound external plans before translating their instructions to the score."""
    if not isinstance(d, dict) or d.get("version") != 1:
        raise ValueError("Choose a supported Beat Director plan.")
    from . import director_memory as memory, director_theme
    if d.get("mode") not in memory.MODES:
        raise ValueError("Invalid Beat Director mode.")
    if "pocket" in d and (type(d["pocket"]) is not int or d["pocket"] != 2):
        raise ValueError("Invalid Beat Director drum performance.")
    if "hand_response" in d and (type(d["hand_response"]) is not int
                                 or d["hand_response"] != 1 or d.get("pocket") != 2):
        raise ValueError("Invalid Director backbeat response.")
    if "hat_stick" in d and (type(d["hat_stick"]) is not int
                            or d["hat_stick"] != 1 or d.get("pocket") != 2):
        raise ValueError("Invalid Director hi-hat articulation.")
    if "phrase_touch" in d and (type(d["phrase_touch"]) is not int
                                or d["phrase_touch"] != 1 or d.get("pocket") != 2):
        raise ValueError("Invalid Director phrase ending.")
    if "theme" in d:
        theme = d["theme"]
        if (not isinstance(theme, (tuple, list)) or len(theme) != 3
                or theme[0] not in tuple(director_theme.CELLS)
                or theme[1] not in tuple(director_theme.SHAPES)
                or type(theme[2]) is not int or theme[2] not in director_theme.SELECT):
            raise ValueError("Invalid Beat Director phrase.")
    if "cadence" in d:
        turn = d["cadence"]
        if (not isinstance(turn, list) or len(turn) != 3 or turn[0] != 1
                or not all(type(degree) is int and 0 <= degree <= 6 for degree in turn)):
            raise ValueError("Invalid Beat Director cadence.")
    if "initial_mix" in d:
        from . import director_balance
        if not d["initial_mix"] or director_balance.clean(d["initial_mix"]) != d["initial_mix"]:
            raise ValueError("Invalid starting faders.")
    if "brass_touch" in d and (d.get("signature") != "brass" or
                                type(d["brass_touch"]) is not int or d["brass_touch"] != 1):
        raise ValueError("Invalid Director brass performance.")
    if "signature" in d and d["signature"] not in ("brass", "jazz"):
        raise ValueError("Invalid instrumental phrasing.")
    if "string_touch" in d and d["string_touch"] not in ("finger", "palm"):
        raise ValueError("Invalid Director guitar performance.")
    if "riff" in d and (not d.get("theme") or type(d["riff"]) is not int or d["riff"] != 1):
        raise ValueError("Invalid one-bar riff.")
    if "opening" in d and (type(d["opening"]) is not int or
                           not d.get("theme") or d["opening"] != d["theme"][2]):
        raise ValueError("Invalid Director opening.")
    if "response" in d:
        from . import director_reply
        director_reply.check(d["response"])
    if any(k in d for k in ("groove", "half", "balance")):
        measurements = memory.guide(dict(style="trap", bpm=120, grids=d.get("groove"),
                                         half=d.get("half"), balance=d.get("balance")))
        for field, key in (("groove", "grids"), ("half", "half"), ("balance", "balance")):
            if field in d and (key not in measurements or field == "groove"
                               and len(measurements[key]) != len(d[field])):
                raise ValueError("Invalid Beat Director study fields.")
    if "bottom" in d and not memory._row(d["bottom"], (3, 2, 2)):
        raise ValueError("Invalid bass gesture.")
    if "bass_touch" in d and ("bottom" not in d or not memory._row(d["bass_touch"], (2, 2))):
        raise ValueError("Invalid Director bass articulation.")
    if "sustain" in d and (type(d["sustain"]) is not int or d["sustain"] != 1
                           or "bottom" not in d or d["bottom"][1] != 2):
        raise ValueError("Invalid bass sustain.")
    if "drum_brief" in d:
        from . import director_requests
        if not director_requests.valid(d["drum_brief"]):
            raise ValueError("Invalid drum request.")
    if "hat_pulse" in d:
        from . import reference_detail
        if not reference_detail.valid_pulse(d["hat_pulse"]):
            raise ValueError("Invalid cymbal pulse.")
    if "hat_groups" in d:
        from . import reference_detail
        if not reference_detail.valid(d["hat_groups"]):
            raise ValueError("Invalid hat groups.")
    if "kit_profile" in d:
        profile = memory.kit_profile(d["kit_profile"])
        if not profile or len(profile) != len(d["kit_profile"]):
            raise ValueError("Invalid drum measurements.")
    if "revisions" in d:
        records = d["revisions"]
        if (not isinstance(records, dict) or len(records) > 4 or
                any(k not in ("restored", "reply", "hats", "bed") or
                    not isinstance(ids, list) or len(ids) > 256 or
                    not all(type(i) is int and 1 <= i <= 256 for i in ids)
                    for k, ids in records.items())):
            raise ValueError("Invalid Beat Director review.")
    roadmap = d.get("form", ())
    if (not isinstance(roadmap, (tuple, list)) or len(roadmap) > 64
            or any(not isinstance(r, list) or len(r) != 3 or r[0] not in _ROLES or
                   type(r[1]) is not int or not 1 <= r[1] <= 128 or
                   type(r[2]) is not int or not 1 <= r[2] <= 100 for r in roadmap)
            or sum(r[1] for r in roadmap) > 256):
        raise ValueError("Invalid Beat Director song form.")
    if "band" in d:
        from . import director_band
        band = d["band"]
        if (not isinstance(band, dict) or not isinstance(band.get("kind"), str)
                or ("performance" in band and
                    (type(band["performance"]) is not int or band["performance"] != 1))
                or ("comping" in band and
                    (type(band["comping"]) is not int or band["comping"] != 1))
                or band["kind"] not in director_band._FIGURES or band.get("touch") not in (0, 1, 2)
                or band.get("turn") not in (-1, 1) or band.get("register") not in (56, 58, 60, 62)
                or not isinstance(band.get("cells"), list) or len(band["cells"]) != 2
                or any(not isinstance(line, list) or not 2 <= len(line) <= 8
                       or not all(type(t) is int and 0 <= t <= 15 for t in line)
                       or line[0] or line != sorted(set(line)) for line in band["cells"])):
            raise ValueError("Invalid Director rhythm.")
    if "releases" in d:
        from . import reference_releases
        if (not isinstance(d.get("parts"), list)
                or not reference_releases.valid(d["releases"], len(d["parts"]), playback=True)):
            raise ValueError("Invalid Director bass releases.")
    if "staging" in d:
        from . import director_story
        if not isinstance(d.get("parts"), list) or not director_story.clean(d["staging"], len(d["parts"])):
            raise ValueError("Invalid Beat Director instrument entrances.")
    if "keep_landing" in d and (type(d["keep_landing"]) is not int or d["keep_landing"] != 1
                                or not d.get("staging")):
        raise ValueError("Invalid Director melody ending.")
    if "parts" in d:
        rows = d["parts"]
        if (not isinstance(rows, list) or not 1 <= len(rows) <= 256
                or not valid(rows, len(rows)) or not isinstance(d.get("layout"), list)
                or len(d["layout"]) > 256 or any(not isinstance(s, list) or len(s) != 2 or
                    not isinstance(s[0], str) or not 1 <= len(s[0]) <= 80 or
                    type(s[1]) is not int or not 1 <= s[1] <= 256 for s in d["layout"])
                or sum(s[1] for s in d["layout"]) != len(rows)):
            raise ValueError("Invalid Beat Director part instructions.")
    if "handoffs" in d:
        from . import director_handoff
        if not d.get("parts") or not director_handoff.valid(d["handoffs"], d["layout"]):
            raise ValueError("Invalid hook pickup.")
    if "prelude" in d:
        from . import reference_intro
        if not d.get("staging") or not reference_intro.valid(d["prelude"]):
            raise ValueError("Invalid Beat Director intro.")
    if "recall" in d:
        from . import reference_recall
        if (not d.get("staging") or not reference_recall.valid(d["recall"], len(d["parts"]))
                or d["layout"][0][0] != "Intro" or d["layout"][0][1] < 2
                or d["recall"][0] < d["layout"][0][1]):
            raise ValueError("Invalid returning opening.")
    if "intro_cuts" in d:
        cuts = d["intro_cuts"]
        if (not d.get("prelude") or not isinstance(cuts, list) or not 1 <= len(cuts) <= 4
                or not d.get("layout") or d["layout"][0][0] != "Intro"
                or len(cuts) > d["layout"][0][1] or d.get("signature") != "brass"
                or not all(type(x) is int and 0 <= x <= 4 for x in cuts)
                or not any(k.startswith("scratch") for _, k in d.get("releases", ()))):
            raise ValueError("Invalid intro turntable cues.")
    if "return_cuts" in d:
        turns = d["return_cuts"]
        if (not d.get("intro_cuts") or not d.get("recall") or not isinstance(turns, list)
                or not 1 <= len(turns) <= 2*len(d["recall"])):
            raise ValueError("Invalid return of the turntable.")
        roles = [role for role, n in d["layout"] for _ in range(n)]
        possible = {i+j: slot for i in d["recall"] for j, slot in enumerate(d["intro_cuts"][:2])
                    if roles[i+j] == "Bridge"}
        prior = -1
        for pair in turns:
            if (not isinstance(pair, list) or len(pair) != 2 or any(type(x) is not int for x in pair)
                    or pair[0] <= prior or possible.get(pair[0]) != pair[1]):
                raise ValueError("Invalid bridge turntable cue.")
            prior = pair[0]
    if "reprise" in d:
        window = d["reprise"]
        if (not d.get("parts") or not isinstance(window, list) or len(window) != 2 or
                not all(type(i) is int for i in window) or not 0 <= window[0] < window[1] <= len(d["parts"]) or
                window[1]-window[0] != 4):
            raise ValueError("Invalid returning phrase.")
    if "breaks" in d:
        from . import director_breaks
        if not d.get("parts") or not director_breaks.valid(d["breaks"], len(d["parts"])):
            raise ValueError("Invalid filtered passage.")


def form(plan, original):
    """A measured shape can use the same instruments as a hand-written song."""
    direction = read(plan)
    roadmap = direction.get("form")
    if roadmap:
        original = []
        for role, count, level in roadmap:
            parts = {"chords"}
            if role == "Hook":
                parts.update(LANES)
            elif role == "Verse":
                parts.update(("bass", "drums", "melody_soft", "counter"))
            elif role == "Bridge":
                parts.update(("counter", "bass", "drums", "melody_soft"))
            else:
                parts.add("melody")
                if role == "Intro":
                    parts.update(("bass", "drums"))
            original.append((role, count, level/100., parts))
        # Some measured endings still have a drummer or a bass player.
        # Open only the requested lanes, before any manual masks apply.
        if rows := cues(plan, original):
            start = 0
            for role, count, _, parts in original:
                if role == "Outro":
                    for lane, name in enumerate(LANES[:2]):
                        if any(row[lane] for row in rows[start:start+count]):
                            parts.add(name)
                start += count
    elif direction.get("pickup") is True:
        original = [(r, n, e, parts | {"drums"} if r == "Bridge" else parts)
                    for r, n, e, parts in original]
    return original


def layout(sections):
    return [[r, n] for r, n, *_ in sections]


def cues(plan, sections):
    d = read(plan)
    if (not d or plan.get("custom_sections") or plan.get("density") == "original"
            or d.get("layout") != layout(sections)):
        return
    rows = d.get("parts")
    if rows and len(rows) == sum(s[1] for s in sections):
        return rows


def lead_finishes(plan, bar, active, rows):
    """A waiting player can't take the last notes of the lead's phrase."""
    d = read(plan)
    if not rows or not d.get("keep_landing") or bar.role != "Hook" or d.get("preserve"):
        return False
    i = bar.absolute
    melody, reply, stop = rows[i][3:]
    if not melody or reply or not stop or not _open_lane(plan, bar, "counter", active):
        return False
    cfg = plan.get("design") or {}
    if (not _open_lane(plan, bar, "melody", active) or cfg.get("open_hook")
            or cfg.get("player_edits", {}).get(f"{bar.role}/{bar.visit}")):
        return False
    return any(cue == "wait" and first <= i < first+size
               for first, size, cue in d["staging"]["cues"])


def _open_lane(plan, bar, part, active):
    """A hand-entered note or newly exposed player belongs to the editor."""
    if part in plan.get("edited_parts", ()):
        return False
    roles = {part, "melody_soft"} if part == "melody" else {part}
    if not roles & active:
        return False
    masks = (plan.get("design") or {}).get("player_edits", {})
    changed = masks.get(f"{bar.role}/{bar.visit}")
    if changed and roles.intersection(changed[0]):
        return False
    return bool(active - roles - {"fx"})


def kit(plan, out, chart, rows):
    if not rows or "drums" in plan.get("edited_parts", ()):
        return
    from . import director_rhythm
    director_rhythm.arrange(plan, out, chart, rows)
    rhythm = plan.get("rhythm") or {}
    fixed = (rhythm.get("fills") not in (None, "auto") or
             (plan.get("design") or {}).get("hat_request"))
    active = [_open_lane(plan, b, "drums", mask) for b, _, mask in chart]
    new = []
    for t, player, velocity in out["drums"]:
        i, _, step = drums._slot(t, player)
        i = min(len(chart)-1, i)
        if not active[i]:
            new.append((t, player, velocity))
            continue
        code, *_, stop = rows[i]
        if step >= stop or code in (REST, COUNT_IN):
            continue
        if code == HANDS and player not in _HAND:
            continue
        if code == TOP and player not in _HATS | _HAND:
            continue
        if code == NO_FOOT and player == "kick":
            continue
        if player in _HATS and not fixed:
            if code == NO_HATS:
                continue
            if code == SOFT and (player not in ("shaker", "hat", "ride") or step % 4):
                continue
        if code == SOFT:
            velocity = round(velocity * (.84 if player in _HATS | _HAND else .92))
        elif code == LIFT and player in _HAND | {"kick"}:
            velocity = min(127, round(velocity * 1.045))
        if i and t < i*16 and (rows[i-1][0] == REST or rows[i-1][-1] < 16):
            t = i*16
        new.append((t, player, max(1, velocity)))
    # A drummer re-enters with a quiet count followed by a shortened
    # version of the song's backbeat. The downbeat of the hook stays free.
    standard = plan["style"] not in ("boombap", "rnb", "lofi", "westcoast")
    anchors = (8,) if read(plan).get("half", standard) else (4, 12)
    for i, (bar, _, _) in enumerate(chart):
        if not active[i] or rows[i][0] != COUNT_IN:
            continue
        start = 16*i
        stop = min(rows[i][-1], bar.cut)
        if bar.i == bar.size-3:
            hits = [(12, "hat", 40), (14, "hat", 49)]
        else:
            hits = [(0, "kick", 76), (6, "hat", 46)] + [(s, "snare", 65) for s in anchors]
        new.extend((start+t, key, v) for t, key, v in hits if t < stop)
    out["drums"] = sorted(new, key=lambda n: n[0])


def players(plan, out, chart, rows):
    if not rows:
        return
    if read(plan).get("band"):
        from . import director_band
        director_band.play(plan, out, chart, rows)
    swing = drums.swing_for(plan) if read(plan).get("pocket") == 2 and plan.get("swing") else None
    for lane, key in enumerate(LANES[1:], 1):
        notes = out[key]
        if (not notes or key in plan.get("edited_parts", ()) or
                key == "counter" and plan.get("vocal_hook")):
            continue
        solo = getattr(notes, "solos", ())
        active = [i not in solo and _open_lane(plan, b, key, mask)
                  for i, (b, _, mask) in enumerate(chart)]
        # Do not turn an already sparse instrumental into a silent bar.
        # Chord mutes are never generated as a general thinning strategy.
        result = []
        for n in notes:
            t, span, m, v, *tail = n
            i = min(len(chart)-1, max(0, int(t//16)))
            if not active[i]:
                result.append(n)
                continue
            level, stop = rows[i][lane], rows[i][-1]
            if not level or t >= i*16+stop:
                continue
            if stop < 16 or (i+1 < len(chart) and rows[i+1][lane] == REST):
                # A displaced pickup still releases at the written stop.
                at = drums.apply_swing(t, swing) if swing is not None and key == "bass" else t
                span = min(span, i*16+stop-at)
                if span < .12:
                    continue
                if key == "bass" and tail and span < n[1]:
                    tail = [None]
            if level == SOFT:
                v = max(1, round(v*(.88 if key == "bass" else .81)))
            elif level == LIFT:
                v = min(127, round(v*1.055))
            result.append((t, span, m, v, *tail))
        if len(result) < len(notes):
            for name in ("roles", "fingers"):
                if hasattr(notes, name):
                    keep = {(n[0], n[2]) for n in result}
                    setattr(notes, name, {k: v for k, v in getattr(notes, name).items() if k in keep})
        notes[:] = result
    if read(plan).get("staging"):
        from . import director_story
        director_story.perform(plan, out, chart, rows)
    if read(plan).get("signature") == "brass":
        from . import director_brass
        director_brass.apply(plan, out, chart, rows)
    elif read(plan).get("signature") == "jazz":
        from . import director_jazz
        director_jazz.apply(plan, out, chart, rows)
    if read(plan).get("string_touch") == "finger":
        from . import director_strings
        director_strings.play(plan, out, chart, rows)
    if read(plan).get("prelude"):
        from . import director_intro
        director_intro.play(plan, out, chart, rows)
    if read(plan).get("recall"):
        from . import director_recall
        director_recall.play(plan, out, chart, rows)
