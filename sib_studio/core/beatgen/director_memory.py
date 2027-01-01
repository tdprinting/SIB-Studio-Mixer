"""Offline musical memory. A guide is timing and balance data, never audio.

Teach retains independent examples rather than averaging a half-time backbeat
and a straight four into the same beat. Ratings update a small table of
preferences per style. A seed and a pinned guide don't require this file.
"""
from __future__ import annotations

import math
import random
import re
import statistics

from . import drums, theory

MODES = ("space", "lift", "pulse")
VOICES = ("kick", "snare", "clap", "hat")
LIMIT = 48
MAX_BARS = 256
FORMAT = "sib-director/1"


def _within(value, lo, hi):
    return type(value) in (int, float) and lo <= value <= hi and math.isfinite(value)


def _row(row, high):
    return (isinstance(row, (list, tuple)) and len(row) == len(high) and
            all(type(x) is int and 0 <= x <= n for x, n in zip(row, high)))


def clean_shape(obj):
    if not isinstance(obj, dict) or obj.get("version") != 1:
        return
    bars, sections = obj.get("bars"), obj.get("sections")
    if not (isinstance(bars, list) and 8 <= len(bars) <= MAX_BARS and
            isinstance(sections, list) and 1 <= len(sections) <= 64 and
            all(_row(b, (7, 7, 7, 7, 2)) for b in bars)):
        return
    start = 0
    for row in sections:
        if (not _row(row, (MAX_BARS, MAX_BARS, 4, MAX_BARS)) or row[0] != start or row[1] < 1):
            return
        start += row[1]
    if start == len(bars):
        return dict(version=1, bars=list(map(list, bars)), sections=list(map(list, sections)))


def kit_profile(fields):
    """Six relative dB values at most, never an impulse or audio data."""
    if isinstance(fields, dict):
        result = {}
        for k, width in (("kick", 2), ("hand", 3), ("hat", 1)):
            row = fields.get(k)
            if (isinstance(row, (list, tuple)) and len(row) == width
                    and all(_within(v, -36, 30) for v in row)):
                result[k] = [round(float(x), 1) for x in row]
        return result or None


def guide(feats):
    """Allowlist the measurements. No filenames, extracted kit, or song tags."""
    if not isinstance(feats, dict):
        return
    bpm, style = feats.get("bpm"), feats.get("style")
    if not (_within(bpm, 40, 220) and isinstance(style, str) and style in drums.STYLES):
        return
    result = dict(style=style, bpm=round(float(bpm), 2))
    scale = str(feats.get("scale", "")).lower()
    if type(feats.get("root")) is int and 0 <= feats["root"] <= 11 and scale in theory.SCALES:
        result.update(root=feats["root"], scale=scale)
    if _within(feats.get("swing"), 0., .45):
        result["swing"] = round(float(feats["swing"]), 3)
    music = feats.get("music")
    if isinstance(music, dict) and music.get("pace") in ("pedal", "pair", "journey"):
        accents = music.get("accents")
        result["music"] = dict(pace=music["pace"], accents=list(accents) if _row(accents, [3]*32) else [])
        if _row(music.get("low"), (3, 2, 2)):
            result["music"]["low"] = list(music["low"])
    for name in ("has808", "half", "uncertain_key"):
        if type(feats.get(name)) is bool:
            result[name] = feats[name]
    raw = feats.get("grids")
    if isinstance(raw, dict):
        for name in VOICES:
            row = raw.get(name)
            if (isinstance(row, (tuple, list)) and len(row) == 16 and
                    all(_within(x, 0., 1.) for x in row)):
                result.setdefault("grids", {})[name] = [round(float(x), 3) for x in row]
    if shape := clean_shape(feats.get("shape")):
        result["shape"] = shape
        if _row(feats.get("bass_touch"), (2, 2)):
            result["bass_touch"] = list(feats["bass_touch"])
        if feats.get("upper_touch") is True:
            result["upper_touch"] = True
        if type(feats.get("entry")) is str:
            from .reference_entry import KINDS
            if feats["entry"] in KINDS:
                result["entry"] = feats["entry"]
        if "recall" in feats:
            from . import reference_recall
            if reference_recall.valid(feats["recall"], len(shape["bars"])):
                result["recall"] = list(feats["recall"])
        if "intro" in feats:
            from . import reference_intro
            if reference_intro.valid(feats["intro"]):
                result["intro"] = list(feats["intro"])
        if "releases" in feats:
            from . import reference_releases
            if reference_releases.valid(feats["releases"], len(shape["bars"])):
                result["releases"] = list(map(list, feats["releases"]))
                ring = feats.get("ring_through")
                if isinstance(ring, list) and 0 < len(ring) <= len(result["releases"]):
                    candidates = {i for i, mode in result["releases"] if mode != "bass"}
                    if all(type(i) is int and i in candidates for i in ring) and ring == sorted(set(ring)):
                        result["ring_through"] = list(ring)
        if "ensemble" in feats:
            from . import study_band
            if band := study_band.clean(feats["ensemble"]):
                result["ensemble"] = band
        if "figure" in feats:
            from . import director_reply
            if director_reply.valid(feats["figure"]):
                result["figure"] = feats["figure"]
        if "staging" in feats:
            from . import director_story
            if cues := director_story.clean(feats["staging"], len(shape["bars"])):
                result["staging"] = cues
    if "hat_pulse" in feats:
        from . import reference_detail
        if reference_detail.valid_pulse(feats["hat_pulse"]):
            result["hat_pulse"] = list(feats["hat_pulse"])
    if "hat_groups" in feats:
        from . import reference_detail
        if reference_detail.valid(feats["hat_groups"]):
            result["hat_groups"] = list(map(list, feats["hat_groups"]))
    if profile := kit_profile(feats.get("kit_profile")):
        result["kit_profile"] = profile
    # Five broad spectral bands and a section contrast, in decibels.
    levels = feats.get("balance")
    if (isinstance(levels, (tuple, list)) and len(levels) == 6
            and all(_within(x, -80, 12) for x in levels[:5]) and _within(levels[5], 0, 40)):
        result["balance"] = [round(float(x), 2) for x in levels]
    return result


def library(rows):
    """Keep short recordings usable as live references, out of the songbook."""
    valid = []
    for feat in rows[-LIMIT:] if isinstance(rows, list) else ():
        item = guide(feat)
        if item and item.get("shape") and item not in valid:
            valid.append(item)
    return valid


def export(rows):
    return dict(format=FORMAT, guides=library(rows))


def restore(obj):
    if (not isinstance(obj, dict) or obj.get("format") != FORMAT or
            not isinstance(obj.get("guides"), list) or not 1 <= len(obj["guides"]) <= LIMIT):
        raise ValueError("Choose a SIB Director study with up to 48 songs.")
    rows = library(obj["guides"])
    if len(rows) != len(obj["guides"]):
        raise ValueError("The study has invalid or duplicate song measurements.")
    return rows


def merge(data, rows):
    old = library(data.get("guides"))
    fresh = [row for row in library(rows) if row not in old]
    if fresh:
        data["guides"] = (old + fresh)[-LIMIT:]
    return len(fresh)


def vote(taste, plan, liked):
    direction = plan.get("director")
    if not isinstance(direction, dict) or direction.get("mode") not in MODES:
        return
    key = direction["mode"]
    choices = taste.setdefault("directions", {})
    if isinstance(choices, dict):
        old = choices.get(key)
        old = old if _within(old, -8, 8) else 0
        choices[key] = min(8, max(-8, old + (1 if liked else -1)))


def select(plan, memory, preferred):
    """A preference is a bias, not a lock. Explicit choices always win."""
    if preferred in MODES:
        return preferred
    style = plan["style"]
    base = [.35, .36, .29]
    if style in ("trap", "drill", "westcoast", "boombap"):
        base = [.36, .22, .42]
    elif style in ("rnb", "lofi"):
        base = [.52, .32, .16]
    if plan.get("density") == "open" or plan.get("design", {}).get("lean"):
        base = [.74, .16, .1]
    if memory and hasattr(memory, "style_stats"):
        votes = memory.style_stats(style).get("taste", {}).get("directions", {})
        if isinstance(votes, dict):
            for i, mode in enumerate(MODES):
                if _within(votes.get(mode), -8, 8):
                    base[i] *= 2**(votes[mode]/3)
    return random.Random(plan["seed"] ^ 0xD1EC70).choices(MODES, weights=base)[0]


def requests(text, ask, mode):
    """Translate musical requests once. Keep this brief in the current session."""
    from . import director_band, hi_hats, prompt
    t = " ".join((text or "").lower().split())
    want = {}
    # Backbeat position and swing describe different things.
    hand = r"\b(?:snare|clap|backbeat|rim|snap)s? (?:hits? )?(?:on )?(?:the )?(?:beats? )?"
    if re.search(r"\b(?:no|without|avoid|skip) (?:a )?half[ -]?time\b|"+hand+
                 r"(?:2|two)\s*(?:and|&|\+)\s*(?:the )?(?:4|four)\b", t):
        want["half"] = False
    elif re.search(r"\bhalf[ -]?time\b|"+hand+r"(?:3|three)\b", t):
        want["half"] = True
    if pace := director_band.pace_for(t, None):
        want["pace"] = ("pedal", "pair", "journey").index(pace)
    elif not director_band.free_pace(t):
        want["pace"] = 2
    if ask.get("room") or mode == "space":
        want["verse"] = 0
    if ask.get("lift") or mode == "lift":
        want["lift"] = 2
    if ask.get("pulse") or mode == "pulse":
        want["drive"] = True
    if re.search(r"\b(?:busy|dense|rapid|driving) kicks?\b", t):
        want["feet"] = 2
    if re.search(r"\b(?:few|light|sparse|minimal|occasional) kicks?\b", t):
        want["feet"] = 0
    if push := re.search(r"\b(syncopated|off[ -]?beat) (?:kick|kicks|drums|groove)\b", t):
        want["push"] = 1 if push[1] == "syncopated" else 2
    hats = hi_hats.request(t)
    if hats and hats != "written":
        want["top"] = (0 if hats in ("sparse", "off") else
                       2 if hats in ("sixteenths", "triplets", "fast") else 1)
    if ask.get("late_hats"):
        want["late_hats"] = True
    if first := re.search(r"\b(hook|chorus|verse)[ -]first\b", t):
        want["first"] = 1 if first[1] == "verse" else 2
    if count := prompt.verse_count(t):
        want["verses"] = count
    for key in ("story", "figure"):
        if ask.get(key) and ask[key] != "off":
            want[key] = ask[key]
    # A vote must not downrank the notes or gate the musician asked for.
    for field, key in (("count", "call"), ("shape", "motion"), ("gate", "gate"),
                       ("register", "register"), ("late_bass", "bass")):
        if ask.get(field):
            want[key] = ask[field]
    return want


def available(memory, style, want):
    """Apply votes only to decisions the user has left open."""
    from . import director_taste as taste
    locked = set(want)
    if want.get("drive"):
        locked.add("feet")
    if want.get("late_hats"):
        locked.add("top")
    return {k: v for k, v in taste.preferences(memory, style).items() if k not in locked}


def _traits(ex, seed=0):
    """Estimate broad choices, using the same kick writer as a new take."""
    from . import director_pocket, director_taste as taste
    values = {}
    pace = ex.get("music", {}).get("pace")
    if pace in ("pedal", "pair", "journey"):
        values["pace"] = ("pedal", "pair", "journey").index(pace)
    if ex.get("upper_touch"):
        values["register"] = 2
    grid = ex.get("grids") or {}
    back = (8,) if ex.get("half") else (4, 12)
    kick, hat = grid.get("kick"), grid.get("hat")
    if kick and max(kick) >= .14:
        taps = [s for row in director_pocket.feet(kick, back, seed) for s in row]
        values["feet"] = taste._bucket(len(taps)/2, 2.35, 3.45)
        values["push"] = taste._bucket(sum(bool(s%4) for s in taps)/len(taps), .4, .7)
    if hat:
        values["top"] = taste._bucket(sum(v for i, v in enumerate(hat) if i not in back), .95, 2.25)
    shape = ex.get("shape") or {}
    bars, sections = shape.get("bars", ()), shape.get("sections", ())
    song = [r for _, _, r, _ in sections if r in (1, 2)]
    if song:
        values.update(first=song[0], verses=song.count(1))
    verse, hook = ([b for start, n, r, _ in sections if r == role for b in bars[start:start+n]]
                   for role in (1, 2))
    if verse and hook:
        # The measured curve describes the rhythm section. Vocal room is
        # assessed on the actual melody and response later, during ranking.
        values["verse"] = taste._bucket(sum(b[1] for b in verse)/len(verse), 5.5, 6.25)
        lift = sum(b[3] for b in hook)/len(hook)-sum(b[3] for b in verse)/len(verse)
        values["lift"] = taste._bucket(lift, .25, .60)
    return values


def _recent_cost(ex, recent):
    """Recognize the last heard kick pattern without saving a study ID."""
    kick = (ex.get("grids") or {}).get("kick")
    if not kick or not any(kick):
        return 0.
    result = 0.
    for age, record in enumerate(reversed(recent[-2:])):
        strokes = record.get("kick") if isinstance(record, dict) else None
        if not isinstance(strokes, list):
            continue
        played = [0]*16
        for t in strokes[:64]:
            if _within(t, 0, 32):
                played[round(t)%16] += 1
        norm = math.sqrt(sum(x*x for x in played)*sum(y*y for y in kick))
        if norm:
            fit = sum(x*y for x, y in zip(played, kick))/norm
            result = max(result, max(0., fit-.65)*(3.4 if not age else 1.7))
    return result


def study(plan, memory, *, want=None):
    """Follow an explicit backbeat. Prefer matching cues before taste and tempo."""
    if not memory or not hasattr(memory, "data") or not memory.data.get("guides"):
        return
    from . import director_taste as taste
    style = plan["style"]
    relatives = {"trap", "melodic_trap", "drill"}
    if want is None:
        from . import director
        text = plan.get("idea") or ""
        want = requests(text, director.brief(text), None)
    prefs = available(memory, style, want)
    recent = (memory.recent_songs(style) if not want and not prefs and hasattr(memory, "recent_songs")
              else ())
    pool = []
    for ex in memory.data["guides"]:
        if ex["style"] != style and not {style, ex["style"]} <= relatives:
            continue
        if "half" in want and ex.get("half") != want["half"]:
            continue
        distance = abs(math.log2(ex["bpm"]/plan["bpm"]))
        if distance >= .245:
            continue
        traits = _traits(ex, plan["seed"])
        cues = dict(traits, story=ex.get("staging", {}).get("kind"), figure=ex.get("figure"))
        specific = sum(k in want and want[k] == cues.get(k) for k in
                       ("pace", "story", "figure", "first", "verses"))
        feel = -sum(abs(want[k]-traits[k]) if k in traits else 2
                    for k in ("feet", "top") if k in want)
        if "push" in want:
            feel -= max(0, want["push"]-traits.get("push", 0))
        fit = [taste.weight(prefs, k, v) for k, v in traits.items() if k in prefs]
        bias = 1.23*sum(fit)/max(1, len(fit))
        # A verse's percussion is only a proxy for room under the vocal.
        # Give the closest curves a head start without excluding the rest.
        if want.get("drive"):
            bias += .78*(traits.get("feet", 1)-1)
        for key in ("verse", "lift"):
            if key in want:
                bias -= 1.28*abs(traits.get(key, 1)-want[key])
        price = 4.7*distance + .52*(style != ex["style"]) + _recent_cost(ex, recent)
        full = "verse" in traits or plan.get("length") != "auto_song"
        pool.append(((full, specific, feel), math.exp(bias-price), ex))
    if pool:
        best = max(rank for rank, _, _ in pool)
        choices = [(w, row) for rank, w, row in pool if rank == best]
        return random.Random(plan["seed"] ^ 0xF0110).choices(
            [row for _, row in choices], weights=[w for w, _ in choices])[0]


def fingerprint(ex, *, exact=False):
    """Use individual bars for an explicit form, two-bar averages for suggestions."""
    width = 1 if exact else 2
    bars = ex["shape"]["bars"]
    # Base thresholds on this recording's own loud sections. A bright snare
    # or a quiet bass shouldn't turn an entire song into a break.
    low, hands, top, level = [max(1, sorted(row[i] for row in bars)[int(.8*len(bars))])
                              for i in range(4)]
    records = []
    for start, count, role, group in ex["shape"]["sections"]:
        rows = bars[start:start+count]
        # Fractions of a local full-scale section. Each phrase retains its turn.
        curves = []
        for i in range(0, count, width):
            run = rows[i:i+width]
            # Never spread a one-bar dropout or a short cutoff over a pair.
            pause = run[0][4] if all(b[4] == run[0][4] for b in run) else 0
            curves.append([min(7, round(7*statistics.mean(b[j] for b in run)/limit))
                           for j, limit in enumerate((low, hands, top, level))]
                          + [pause])
        records.append((role, group, curves))
    return records
