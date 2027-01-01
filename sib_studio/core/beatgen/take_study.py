"""Learn a small anonymous Director guide from a performed, editable score."""
from __future__ import annotations

import math
from collections import Counter
from itertools import groupby
from statistics import mean, median

from . import director_memory as memory, drums

_ROLES = ("Intro", "Verse", "Hook", "Bridge", "Outro")
_KIT = {"kick": "kick", "snare": "snare", "rim": "snare", "clap": "clap", "snap": "clap",
        "hat": "hat", "openhat": "hat", "pedal": "hat", "shaker": "hat", "ride": "hat"}
_UPPER = ("chords", "melody", "counter")


def _form(sections):
    """The five-role study schema has one connector, including a pre-hook."""
    start, runs = 0, []
    for role, n, *_ in sections:
        if role == "Pre-Hook":
            role = "Bridge"
        if role not in _ROLES:
            raise ValueError("Choose a full song with Verse and Hook sections. A loop or custom section name cannot be studied.")
        if not 1 <= n <= 128:
            raise ValueError("Split long sections into parts of 1 to 128 bars before studying this song.")
        runs.append([start, n, _ROLES.index(role), 0])
        start += n
    roles = Counter(r[2] for r in runs)
    if not {1, 2} <= set(roles):
        raise ValueError("Add a Verse and a Hook before saving this song as a study.")
    if not 8 <= start <= memory.MAX_BARS or len(runs) > 64:
        raise ValueError("Choose a song of 8 to 256 bars with up to 64 sections.")
    for row in runs:
        if roles[row[2]] > 1:
            row[3] = 1+row[2]
    return runs, start


def _events(plan, form, count, mutes, *, upper=None):
    from . import arrangement, engine
    lanes, bars = engine.arrange(plan)
    if bars != count:
        raise ValueError("The current arrangement has changed. Reopen the full song and study it again.")
    muted = engine.mix_mutes(plan, mutes)
    if not plan.get("custom_sections"):
        muted.update((plan.get("design") or {}).get("omit_parts", ()))
    result = [{k: [] for k in engine.PARTS} for _ in range(count)]
    for part in engine.PARTS:
        gain = (plan.get("gains") or {}).get(part, 1.)
        if part in muted or gain <= 0:
            continue
        silent = {b for a, z, _ in arrangement.section_rests(plan, form, part)
                  for b in range(a//16, z//16)}
        for note in lanes[part]:
            t, key, velocity = note[:3] if part == "drums" else (note[0], note[2], note[3])
            if velocity <= 0:
                continue
            b = drums._slot(t, key)[0] if part == "drums" else int(max(0., t)//16)
            if b >= count or b in silent:
                continue
            if part == "drums":
                result[b][part].append((max(0., t-b*16), key, velocity))
            else:
                if upper is not None and part == "melody" and velocity >= 48:
                    upper.append((key, note[1]))
                # A tied low note is still sounding underneath the next bar.
                end = min(16*count, t+note[1])
                while b < count and b not in silent and end > b*16:
                    at = max(t, b*16)
                    length = min(end, b*16+16)-at
                    if length > 0:
                        result[b][part].append((at-b*16, key % 12, velocity, length, at == t))
                    b += 1
    return result


def _quant(values, floor):
    reference = max(1., sorted(values)[int(.85*len(values))])
    return [min(7, max(floor, round(6.*v/reference))) if v else 0 for v in values]


def _shape(bars):
    masses, pauses = [], []
    for row in bars:
        hits = row["drums"]
        top = sum(v*v for _, key, v in hits if _KIT.get(key) == "hat")
        rhythm = sum(v*v for _, k, v in hits if k != "crash")
        def weight(part):
            return sum(v*v*min(1., d/4) for _, _, v, d, _ in row[part])
        low = weight("bass")
        level = low+rhythm+sum(weight(k) for k in _UPPER)
        masses.append([math.sqrt(x) for x in (low, rhythm, top, level)])
        end = max((t+d for k in (*_UPPER, "bass") for t, _, _, d, _ in row[k]), default=0.)
        early = hits and 10 <= max(h[0] for h in hits) < 13.8 and end <= 14.1
        pauses.append(2 if not rhythm else int(bool(early)))
    curves = [_quant(values, floor) for values, floor in zip(zip(*masses), (3, 2, 3, 1))]
    # The form reader reserves 1–2 for absent hats. Without a bass, it
    # needs 5 to distinguish a played upper pulse from hands alone.
    return [[low, kit, max(hat, 5) if hat and not low else hat, level, pause]
            for low, kit, hat, level, pause in zip(*curves, pauses)]


def _hats(hats):
    """Count recurring subdivisions, keeping the strongest two distinct turns."""
    if len(hats) < 4:
        return {}
    result = {}
    occupied = [{round(t) for t, _, _ in row if abs(round(t)-t) <= .13} for row in hats]
    eighth = sum(len(cells.intersection((2, 6, 10, 14))) >= 3 for cells in occupied) >= .55*len(hats)
    inner = sum(sum(s%2 for s in cells) >= 5 for cells in occupied) >= .55*len(hats)
    if eighth or inner:
        strength = median(v for row in hats for _, _, v in row)
        open_rate = mean(any(k in ("openhat", "ride") for _, k, _ in row) for row in hats)
        result["hat_pulse"] = [2*int(eighth)+int(inner), int(strength >= 49)+int(strength >= 67),
                               int(open_rate >= .12)+int(open_rate >= .45)]
    patterns = Counter()
    for row in hats:
        hits = sorted(t for t, _, _ in row)
        for j, t in enumerate(hits):
            s = round(t)
            if abs(t-s) > .09:
                continue
            for width, count in ((2, 8), (2, 6), (2, 4), (2, 3), (4, 3), (1, 2)):
                if j+count > len(hits) or s+width > 16 or (width > 1 and s%2):
                    continue
                if all(abs(hits[j+i]-(s+i*width/count)) <= .085 for i in range(1, count)):
                    patterns[s, width, count] += 1
                    break
    groups = []
    for (s, width, count), support in patterns.most_common():
        if support < max(2, len(hats)/12) or any(a < s+width and s < a+w for a, w, *_ in groups):
            continue
        period = min((1, 2, 4, 8), key=lambda k: abs(len(hats)/support-k))
        groups.append([s, width, count, period])
        if len(groups) == 2:
            break
    if groups:
        result["hat_groups"] = groups
    return result


def _kit(bars):
    played = [r["drums"] for r in bars if any(k in _KIT for _, k, _ in r["drums"])]
    if not played:
        return {}
    grids = {k: [0.]*16 for k in memory.VOICES}
    hats = []
    for row in played:
        strongest = {}
        top = []
        for t, voice, v in row:
            lane = _KIT.get(voice)
            if not lane:
                continue
            slot = min(15, int(t+.08))
            strongest[lane, slot] = max(v, strongest.get((lane, slot), 0))
            if lane == "hat":
                top.append((t, voice, v))
        for (lane, slot), v in strongest.items():
            grids[lane][slot] += (v/127.)/len(played)
        if top:
            hats.append(top)
    result = dict(grids=grids, **_hats(hats))
    hands = [max(a, b) for a, b in zip(grids["snare"], grids["clap"])]
    if max(hands[4::4]) > .05:
        result["half"] = hands[8] > max(hands[4], hands[12])
    return result


def _low(rows):
    active = [sorted(r["bass"]) for r in rows if r["bass"]]
    if len(active) < 3:
        return
    change = mean(len({n[1] for n in line}) > 1 for line in active)
    length = mean(min(16., sum(n[3] for n in line))/16 for line in active)
    repeats = mean(a[0][1] == b[0][1] for a, b in zip(active, active[1:]))
    return [sum(change >= x for x in (.09, .21, .36)), sum(length >= x for x in (.45, .62)),
            sum(repeats >= x for x in (.30, .67))]


def _pace(rows):
    # Compare sounding harmony in successive, alternating and returning bars.
    # The internal pitch-class counts never leave the function.
    for part in ("chords", "bass", "melody", "counter"):
        if sum(bool(r[part]) for r in rows) >= 4:
            break
    vectors = []
    for row in rows:
        weights = [0.]*12
        for _, pitch, v, dur, _ in row[part]:
            weights[pitch] += v*min(4., dur)
        total = math.sqrt(sum(x*x for x in weights)) or 1.
        vectors.append([x/total for x in weights] if any(weights) else None)
    def similar(n):
        matches = [sum(x*y for x, y in zip(a, b)) for a, b in zip(vectors, vectors[n:]) if a and b]
        return median(matches) if len(matches) >= 2 else 0.
    a, b, c = (similar(n) for n in (1, 2, 4))
    if a >= .91 and max(b, c)-a < .065:
        return "pedal"
    if b >= .79 and c-b < .09:
        return "pair"
    return "journey"


def _music(rows, form):
    # Quantize recurrent accents only. Section boundaries restart the phrase.
    weights = [0.]*32
    for start, n, *_ in form:
        for i, row in enumerate(rows[start:start+n]):
            hits = {}
            for k in _UPPER:
                for at, _, v, _, attack in row[k]:
                    if attack:
                        slot = min(15, round(at))
                        hits[slot] = max(hits.get(slot, 0), v)
            for slot, v in hits.items():
                weights[16*(i%2)+slot] += v
    pattern = [0]*32
    peak = max(weights)
    if peak >= 100:
        for i in sorted(range(32), key=lambda s: -weights[s]):
            if weights[i] < .42*peak or sum(bool(v) for v in pattern) >= 12:
                break
            if not pattern[i-1] and not pattern[(i+1)%32]:
                pattern[i] = 1+int(weights[i] > .58*peak)+int(weights[i] > .76*peak)
    result = dict(pace=_pace(rows), accents=pattern if any(pattern) else [])
    if low := _low(rows):
        result["low"] = low
    return result


def _staging(rows, form):
    """Short recurring exposed players, without storing any part's notes."""
    def scene(row):
        if row["melody"] and not row["counter"] and not row["chords"]:
            return "expose"
        if row["counter"] and not row["melody"]:
            return "answer"
        if row["chords"] and not row["melody"] and not row["counter"]:
            return "keys"
        if row["drums"] and not any(row[k] for k in _UPPER):
            return "floor" if row["bass"] else "bare"
    cues = []
    for start, size, *_ in form:
        b = start
        for name, group in groupby(rows[start:start+size], key=scene):
            n = sum(1 for _ in group)
            if name and n >= 2 and len(cues) < 64:
                cues.append([b, min(n, 8), name])
            b += n
    if cues:
        kind = Counter({"expose": "pluck", "answer": "handoff", "keys": "pulse",
                        "floor": "bass", "bare": "bass"}[cue] for _, _, cue in cues)
        return dict(version=1, kind=kind.most_common(1)[0][0], cues=cues)


def read(plan, *, mutes=None):
    """Measure the full performed song. Explicit monitor mutes override saved solos."""
    from . import engine
    if (not isinstance(plan, dict) or plan.get("_audition") or not isinstance(plan.get("style"), str)
            or plan["style"] not in drums.STYLES or not isinstance(plan.get("sounds"), dict)
            or not memory._within(plan.get("bpm"), 40, 220)):
        raise ValueError("Open a complete editable SIB song with a tempo of 40 to 220 BPM.")
    try:
        form = engine.sections(plan)
        sections, count = _form(form)
        upper = []
        rows = _events(plan, form, count, mutes, upper=upper)
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError("Open the complete editable beat before saving a study.") from exc
    if not any(any(row.values()) for row in rows):
        raise ValueError("No players are audible. Unmute at least one part with notes and try again.")
    shape = dict(version=1, bars=_shape(rows), sections=sections)
    data = dict(style=plan["style"], bpm=plan["bpm"], shape=shape, swing=plan.get("swing"),
                has808=any(r["bass"] for r in rows) and plan["sounds"].get("bass") == "synth:808",
                **_kit(rows))
    if any(r[k] for r in rows for k in (*_UPPER, "bass")):
        data.update(root=plan.get("root"), scale=plan.get("scale"), music=_music(rows, sections))
    if cues := _staging(rows, sections):
        data["staging"] = cues
    from . import director_register, reference_intro, reference_recall, reference_releases, study_band
    if director_register.eligible(plan) and len(upper) >= 10:
        high = [pitch for pitch, span in upper if pitch >= 71 and span <= 2.4]
        if len(high) >= .30*len(upper) and max(high)-min(high) >= 2:
            data["upper_touch"] = True
    if returns := reference_recall.from_score(rows, shape):
        data["recall"] = returns
    if intro := reference_intro.from_score(rows, shape):
        data["intro"] = intro
    if gaps := reference_releases.from_score(rows):
        data["releases"] = gaps
    if choices := study_band.learn(plan, rows):
        data["ensemble"] = choices
    result = memory.guide(data)
    if not result or "shape" not in result:
        raise ValueError("Choose a full editable song with a Verse and a Hook.")
    return result
