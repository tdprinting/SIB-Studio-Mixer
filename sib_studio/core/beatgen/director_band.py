"""Pass a recognizable figure between the foreground and the accompaniment.

The bass can stay still for several bars. The right hand moves through
the chord in that time. Timings and voicings are written to the score, so
piano roll, MIDI, stems, section previews and the mix hear the same thing.
"""
from __future__ import annotations

import random
import re

from . import drums, phrases, registers, song_bed

KEYS = (*song_bed._PIANO, "synth:tapekeys", "live:pizz", "live:harp", "live:vibes", "live:glass",
        "live:organ", "live:drawbar", "live:clavi", "live:marimba")
_FAST = ("live:pizz", "live:clavi", "live:marimba")
_NO_REWRITE = ("country", "afro", "jersey", "latin_trap")
_FIGURES = {
    "cut": ((0, 3, 6, 10, 12), (0, 4, 6, 10, 14)),
    "turn": ((0, 2, 4, 8, 12), (0, 2, 4, 8, 10, 12, 14)),
    "roll": ((0, 2, 4, 6, 10, 12), (0, 2, 4, 8, 10, 14)),
    "answer": ((0, 6, 12), (0, 6, 10, 12)),
    "float": ((0, 6, 10), (0, 4, 10)),
}


def free_pace(text):
    return not re.search(r"\b(?:changing chords|moving harmony|chord changes|new chords?)\b", text, re.I)


def pace_for(text, guide):
    """A one-chord vamp, two centers or a longer harmonic journey."""
    if re.search(r"\b(?:one|1)[ -]chord|\bpedal point\b|\bstatic (?:chord|harmony)", text, re.I):
        return "pedal"
    if re.search(r"\b(?:two|2)[ -]chord|\balternating chords?\b", text, re.I):
        return "pair"
    if not free_pace(text):
        return
    return ((guide or {}).get("music") or {}).get("pace")


def progression(mode, scale, seed, *, literal=False):
    """Place turns in a long vamp without modulating out from under the rapper."""
    rng = random.Random(seed ^ 0x411)
    if mode == "pedal":
        change = rng.choice((3, 5, 6, 5) if scale == "minor" else (3, 5, 3))
        degrees = [0]*8
        if not literal:
            degrees[7] = change
            if rng.random() < .5:
                degrees[6] = change
    else:
        b = rng.choice((5, 6, 3, 5) if scale == "minor" else (3, 5, 1))
        degrees = [0, b]*4
    # Pair the open and closed sounds, giving each return a destination.
    first = rng.choice(("triad", "7th", "add9"))
    hold = "triad" if first == "add9" else "add9"
    colors = [first, "triad", first, hold, first, "triad", hold, "triad"]
    if mode == "pair":
        colors[3] = colors[7] = "7th"
    if mode == "pedal" and literal:
        colors = [first]*8
    return degrees, colors


def cadence(plan, sections):
    """Write a two-bar answer under the theme, never through its opening."""
    from . import arrangement, theory
    d = plan["director"]
    cfg = plan["design"]
    vamp = d.get("vamp")
    prog = plan["progression"]
    hooks = [n for name, n, *_ in sections if name == "Hook"]
    if (not plan.get("melody") or len(hooks) < 2 or hooks[-1] < 4 or plan["scale"] not in ("minor", "major")
            or (plan.get("rap") or {}).get("color") == "anthem"
            or plan.get("fixed_harmony") and not vamp or len(prog) != 8 or plan["loop_bars"] != 8
            or plan["style"] in _NO_REWRITE or cfg.get("manual_comp") or cfg.get("keyboard_ranges")
            or cfg.get("chord_request") or cfg.get("omit_colors")):
        return
    end = hooks[-1]
    closing = sections[-1][0] == "Hook"
    # Check the lead's held notes over each proposed chord before moving
    # the bass. Adjacent diatonic roots can support very different colors.
    melody = _by_bar(plan["melody"], 8)
    minor = plan["scale"] == "minor"
    pairs = ([(3, 0), (5, 0), (6, 0), (4, 0), (2, 0), (5, 6), (3, 6), (3, 4), (5, 3), (2, 3)] if minor
             else [(3, 0), (4, 0), (5, 0), (1, 0), (1, 4), (3, 4), (5, 3), (2, 3)])
    root = theory.scale_notes(plan["root"], plan["scale"])
    source = phrases.harmony(plan["chords"], 8)
    members = [{m % 12 for m in theory.voice_chord(plan["root"], plan["scale"], k, style=plan["style"],
                                                  quality=arrangement._substitution(plan, k, cadence=True))}
               for k in range(7)]

    def fit(i, k):
        if prog[i % 8] == k:
            return 0
        cost = 0.
        for t, dur, m, _ in melody[i % 8]:
            if m % 12 not in members[k]:
                weight = min(dur, 5.) + 2*(t % 16 < 2)
                cost += weight*(1.4 if (m-root[k]) % 12 in (1, 11) else .6)
        return cost

    before, a, b = (prog[i % 8] for i in range(end-3, end))
    options = [(x, y) for x, y in pairs if (x, y) != (a, b) and (not closing or y == 0)
               and (not vamp or x != prog[-1])]
    rng = random.Random(plan["seed"] ^ 0xD91)
    rng.shuffle(options)

    def price(pair):
        x, y = pair
        # Reward two shared tones under a held line and a fresh bass note
        # at the turn. Let a long final hook foreshadow that note once.
        return (fit(end-2, x) + fit(end-1, y) + (.7*fit(4, x) if end >= 12 else 0)
                + 2.5*(before == x) + 1.5*(x == a) + .8*(y == b)
                - .6*len(members[x] & source[(end-2) % 8]) - .3*len(members[y] & source[(end-1) % 8])
                - .65*(x not in prog))

    d["cadence"] = [1, *min(options, key=price)]


def degree(plan, bar):
    """Use the same cadence for the chord sheet, low pickups and every player."""
    if (plan.get("custom_sections") or plan.get("vocal_hook") or plan.get("vocal_fit")
            or plan.get("reference") or plan.get("instrument_clip") or plan.get("sketch")
            or plan.get("songbook") or plan.get("length") != "auto_song"
            or plan["design"].get("manual_comp") or plan["design"].get("keyboard_ranges")
            or {"chords", "bass", "melody", "counter"}.intersection(plan.get("edited_parts", ()))):
        return
    d = plan["director"]
    vamp = d.get("vamp")
    if plan.get("fixed_harmony") and not vamp:
        return
    _, pivot, landing = d["cadence"]
    if bar.final_hook and bar.size >= 4:
        if bar.size >= 12 and bar.i == 4:
            return pivot
        if bar.i == bar.size-2:
            return pivot
        if bar.last:
            return landing
    # A measured pace is not a user-written chart. Let alternating chords
    # breathe in two-bar groups. Give the bridge its own two centers.
    if not vamp:
        return
    other = plan["progression"][-1]
    if bar.role == "Verse":
        if vamp == "pair" and bar.phrase % 2 != bar.visit % 2:
            return 0 if bar.i % 4 < 2 else other
        if vamp == "pedal" and bar.visit % 2 and bar.i == bar.size-2:
            return pivot
    if bar.role in ("Bridge", "Pre-Hook"):
        width = 4 if vamp == "pair" else 8
        return other if (bar.size-1-bar.i) % width < 2 else pivot
    if bar.role == "Outro" and bar.last:
        return 0


def supports_score(plan):
    """Only a newly written clavi band opted into keyboard rewrites at playback."""
    sound = plan["sounds"]["chords"]
    if sound not in KEYS:
        return False
    if sound != "live:clavi":
        return True
    band = (plan.get("director") or {}).get("band") or {}
    marker = band.get("clavi")
    return type(marker) is int and marker == 1


def thirds(plan, voices, chart, solos, swing):
    """Let a spare doubled root or fifth say major or minor after a handoff."""
    d = plan["director"]
    sid = plan["sounds"]["chords"]
    if not d.get("cadence") or not supports_score(plan):
        return
    low, high = registers.bounds(sid, (48, 74))
    for i, (bar, chord, _) in enumerate(chart):
        keys = voices["chords"][i]
        if i in solos or len(keys) < 2 or not bar.has_chords or bar.root_pc is None:
            continue
        root = bar.root_pc
        third = next((pc for pc in chord if (pc-root) % 12 in (3, 4)), None)
        front = voices["melody"][i]+voices["counter"][i]
        bass = voices["bass"][i]
        sounding = [m % 12 for _, _, m, *_ in keys+front+bass]
        if third is None or third in sounding or root not in sounding:
            continue
        # Don't trade a third for a jump at the top of the grip. Look ahead
        # only inside this four-bar phrase, also available in a draft preview.
        top = max(n[2] for n in keys)
        adjacent = [voices["chords"][i-1]] if i else []
        if not bar.last and bar.i % 4 != 3 and i+1 < len(chart):
            adjacent.append(voices["chords"][i+1])
        peaks = [max(n[2] for n in line) for line in adjacent if line]
        options = []
        for j, (t, dur, m, v) in enumerate(keys):
            duplicate = sounding.count(m % 12) > 1
            if m % 12 in bar.guides or (m-root) % 12 not in (0, 7) or (not duplicate and m % 12 == root):
                continue
            pitch = m + ((third-m+6) % 12-6)
            if not low <= pitch <= high:
                continue
            upper = max(pitch if k == j else n[2] for k, n in enumerate(keys))
            if any(abs(upper-p) > max(7, abs(top-p)) for p in peaks):
                continue
            at = drums.apply_swing(t, swing)
            if at+dur > 16*(i+1):
                continue

            def overlaps(n):
                start = drums.apply_swing(n[0], swing)
                return max(at, start) < min(at+dur, start+n[1])

            if (any(abs(pitch-n[2]) in (0, 1, 2, 13) and overlaps(n) for n in keys+front)
                    or any(pitch-n[2] < 6 and overlaps(n) for n in bass)):
                continue
            options.append((not duplicate, sum(abs(upper-p) for p in peaks), abs(m-pitch), -dur, j, pitch))
        if options:
            *_, j, pitch = min(options)
            t, dur, _, v = keys[j]
            keys[j] = (t, dur, pitch, v)
            keys.sort(key=lambda n: (n[0], n[2]))


def configure(plan, source):
    """Freeze the player's pattern into the plan, not a pointer to a recording."""
    d = plan["director"]
    cfg = plan["design"]
    if (plan.get("style") in _NO_REWRITE or plan.get("vocal_hook") or cfg.get("manual_comp")
            or cfg.get("omit_parts") or cfg.get("section_parts") or not d.get("theme")
            or plan["sounds"]["chords"] not in KEYS or cfg.get("chord_request")
            or plan.get("fixed_harmony") and not d.get("vamp")
            or cfg.get("keyboard_ranges") or plan.get("length") != "auto_song"):
        return
    text = plan.get("idea") or ""
    rng = random.Random(plan["seed"] ^ 0x314)
    music = (source or {}).get("music") or {}
    high = music.get("accents", ())
    if plan["sounds"]["chords"] in _FAST or re.search(r"\b(?:choppy|stabs|chop(?:ped)? sample)\b", text, re.I):
        kind = "cut"
    elif re.search(r"\b(?:arp|arpeggio|rolling|picked|picking)\b", text, re.I):
        kind = "roll"
    elif plan["sounds"]["melody"] in song_bed._PIANO:
        kind = "turn"
    elif high and sum(bool(v) for v in high) > 9:
        kind = rng.choice(("turn", "roll", "cut"))
    else:
        kind = rng.choice(("cut", "answer", "roll", "float", "turn", "answer"))
    start = []
    for half, times in enumerate(_FIGURES[kind]):
        choices = list(times)
        pulse = high[16*half:16*half+16]
        # Keep only the strongest recurrent stresses. Complete the figure
        # with our own pickups. Don't quantize every hit in a busy sample.
        if pulse:
            accents = [i for i in range(2, 15) if pulse[i] >= 2]
            for at in sorted(accents, key=lambda i: -pulse[i])[:3]:
                index = min(range(1, len(choices)), key=lambda j: abs(at-choices[j]))
                if abs(choices[index]-at) <= 2 and all(abs(x-at) >= 2 for j, x in enumerate(choices) if j != index):
                    choices[index] = at
        if kind != "turn" and rng.random() < .4 and len(choices) >= 4:
            choices.pop(rng.randrange(1, len(choices)-1))
        start.append(sorted(choices))
    # Keep a distinct, slightly quieter answer, even on an identical chord.
    d["band"] = dict(kind=kind, cells=start, turn=rng.choice((-1, 1)),
                     register=rng.choice((56, 58, 60, 62)), touch=rng.randrange(3))
    if plan["sounds"]["chords"] == "live:clavi":
        d["band"]["clavi"] = 1
    if cfg.get("session_touch") == 1 and plan["sounds"]["chords"] in (*song_bed._PIANO, "synth:tapekeys"):
        d["band"]["performance"] = 1
    # Save the opt-in with the band. Playback never parses the brief.
    sound = plan["sounds"]["chords"]
    if (cfg.get("session_touch") == 1 and not d.get("preserve") and not cfg.get("omit_colors")
            and sound in (*song_bed._PIANO, "live:organ", "live:drawbar")
            and not pace_for(text, None)
            and not re.search(r"\b(?:arp|arpeggi\w*|rolling|choppy|stabs?|staccato|chop(?:ped)? sample|"
                              r"(?:picked|clipped|short|strumm?ed|broken) (?:[a-z0-9-]+ ){0,3}"
                              r"(?:keys|piano|chords?|organ|rhodes))\b", text, re.I)):
        d["band"]["comping"] = 1


def _by_bar(notes, count):
    lanes = [[] for _ in range(count)]
    for n in notes:
        lanes[min(count-1, max(0, int(n[0]//16)))].append(n)
    return lanes


def _pick(line, i, count, chords, low, high):
    """Keep the original fingering when possible, otherwise use a nearby chord tone."""
    part = []
    for at, dur, pitch, v in line[i % count]:
        start = at % 16
        note = pitch if pitch % 12 in chords else phrases.nearest(pitch, chords, low, high)
        part.append((start, dur, note, v))
    return part


def _overlap(notes, note, step, span, offset, *, distance=2):
    return any(abs(m-note) < distance and min(at+d-offset, step+span)-max(at-offset, step) > .22
               for at, d, m, v in notes)


def _lead_in(plan, bar, mask, source, pitches, bounds, low):
    if (bar.role != "Intro" or "melody" not in mask or not bar.cut or bar.size < 2
            or bar.i >= 4 and bar.i % 4 > 1):
        return
    call = _pick(source, bar.i, plan["loop_bars"], pitches, *bounds)
    return [(16*bar.absolute+t, round(min(d, bar.cut-t-.06), 3), m, max(36, round(v*.93)))
            for t, d, m, v in call if bar.cut-t > .45 and m > low+7]


def _phrase(plan, band, bar, chord, low, front, model, previous, masked):
    kind, touch = band["kind"], band["touch"]
    steps = list(band["cells"][bar.i%2])
    time = bar.absolute*16
    sparse = plan["director"]["mode"] == "space"
    pluck = kind == "cut"
    flowing = kind == "roll"
    sound = plan["sounds"]["chords"]
    lower, upper = registers.bounds(sound, (49, 77))
    start = max(lower, low+8)
    candidates = [m for m in range(start, upper+1) if m % 12 in chord]
    if len(candidates) < 3:
        return [], previous
    # Keep a hand anchored near middle C and free the register of the lead.
    center = min(upper-6, max(start+4, band["register"]))
    if previous and min(abs(m-previous) for m in candidates) <= 2:
        center = round(.55*center+.45*previous)
    home = min(candidates, key=lambda m: abs(m-center) + (m % 12 != bar.root_pc)*2.1)
    main = min(range(len(candidates)), key=lambda j: abs(candidates[j]-home))
    main = min(main, len(candidates)-3)
    # Fold the first grip inwards and keep the center within one hand.
    a = candidates[main:main+4]
    if len(a) < 3:
        return [], previous
    if kind == "turn":
        degrees = (0, 1, 2, 1, 0, 1, 2) if bar.i % 2 == 0 else (0, 1, 2, 1, 2, 1, 0)
    elif flowing:
        degrees = (0, 1, 2, 3, 2, 1, 0)
    elif kind == "float":
        degrees = (0, 2, 1, 0, 2)
    else:
        degrees = (0, 2, 1, 0, 2, 1)
    if band["turn"] < 0:
        degrees = (0, *(2-i if i < 3 else 1 for i in degrees[1:]))
    if bar.i % 4 == 3 and len(steps) > 3 and not bar.last:
        steps = steps[:-1]
    if bar.i % 4 == 2 and touch == 1 and not front and len(steps) >= 4:
        steps[1] += int(steps[2]-steps[1] >= 3)
    if bar.last and (bar.next_hook or bar.role == "Outro"):
        steps = [step for step in steps if step < (7 if bar.role == "Outro" else 12)]
    exposed = not front or masked
    if exposed and model and bar.role in ("Verse", "Intro", "Bridge"):
        # Answer in the original rhythm a register down. Keep the contour on
        # the other hand when the foreground player stops, not another lick.
        times = {int(n[0]): n[2] for n in model}
        if bar.i % 4 < 2 and times:
            steps = sorted({0, *[t for t in times if 2 <= t <= 13],
                            *[t for t in steps if t >= 8 and all(abs(t-s) >= 2 for s in times)]})
    else:
        times = {}
    if not exposed and len(steps) >= 4:
        steps = [s for j, s in enumerate(steps) if j == 0 or
                 not any(abs(t-time-s) < 1.25 for t, *_ in front)]
    elif sparse and len(steps) > 4 and bar.role == "Verse":
        steps = steps[:4]
    # Don't add a competing phrase at a vocal pickup. A sounding melody on
    # the downbeat still needs a chord, and an occasional third for context.
    notes = []
    positions = {}
    for j, step in enumerate(steps):
        if step+.58 >= bar.cut:
            continue
        rest = min(bar.cut, steps[j+1] if j+1 < len(steps) else 16) - step
        rank = degrees[j % len(degrees)]
        note = a[min(rank, len(a)-1)]
        if step in times and times[step] >= 60:
            note = min(candidates, key=lambda n: abs(n-times[step]+12)+.26*abs(n-center))
        wide = (j == 0 and (not flowing or not bar.i%2 or exposed)) or (
            pluck and j % 3 == 2 and (exposed or not sparse))
        gain = (82 if not j else 73 if rest > 3 else 66) - 4*(bar.i%2) - 3*(not exposed)
        if bar.role == "Intro":
            gain -= 3
        if kind == "turn":
            gain -= (0, 6, -3, 5)[j % 4]
        elif touch == 2 and j == 2:
            gain += 4
        length = min(rest-.17, 1.38 if rest < 3 else 2.1) if pluck else (
            min(7.6, max(2., rest+1.7)) if flowing else min(8.5, max(1.6, rest*1.05)))
        if j == 0 and not pluck:
            length = max(4.4, min(10.9, length*1.8))
        if not exposed and j and not flowing:
            length *= .84
        if bar.last and bar.role == "Outro" and not pluck:
            length = max(length, bar.cut-step-1)
        length = min(bar.cut-step-.11, length)
        def add(pitch, dur, velocity):
            if pitch in positions:
                idx = positions[pitch]
                old = notes[idx]
                if old[0] >= time+step-.4:
                    return
                notes[idx] = (old[0], min(old[1], round(time+step-old[0]-.18, 3)), *old[2:])
            if _overlap(front, pitch, step, dur, time):
                return
            positions[pitch] = len(notes)
            notes.append((time+step, round(dur, 3), pitch, velocity))
        if _overlap(front, note, step, length, time):
            options = [m for m in candidates if abs(m-note) < 9 and not _overlap(front, m, step, length, time)]
            if not options:
                continue
            note = min(options, key=lambda m: (abs(m-note), m))
        add(note, length, gain)
        if wide:
            others = [m for m in candidates if 3 <= abs(m-note) <= 9 and
                      not _overlap(front, m, step, length, time, distance=3)]
            if others:
                harmony = min(others, key=lambda m: abs(m-center-2) + (m % 12 != bar.root_pc)*2)
                add(harmony, length, gain-6)
    return notes, a[0]


def play(plan, output, chart, rows):
    d = plan.get("director") or {}
    band = d.get("band")
    if (not band or not rows or not chart or plan.get("vocal_hook") or "chords" in plan.get("edited_parts", ())
            or plan.get("custom_sections") or not plan.get("melody")
            or not supports_score(plan) or not song_bed.active(plan)
            or (plan.get("design") or {}).get("keyboard_ranges")):
        return
    keyboard = plan["sounds"]["chords"]
    marker = band.get("comping")
    if (band.get("performance") == 1 and keyboard in (*song_bed._PIANO, "synth:tapekeys")
            or keyboard in ("live:organ", "live:drawbar") and type(marker) is int and marker == 1):
        from . import player_turn
        return player_turn.play(plan, output, chart, rows)
    chord_line, lead = output["chords"], output["melody"]
    size = len(chart)
    voices = {key: _by_bar(output[key], size) for key in ("melody", "counter", "bass", "chords")}
    solos = set(getattr(lead, "solos", ())) | set(getattr(output["counter"], "solos", ()))
    source = _by_bar(plan["melody"], plan["loop_bars"])
    bounds = registers.lead_bounds(plan["sounds"]["melody"])
    previous = None
    for i, (bar, chord, parts) in enumerate(chart):
        if (i in solos or "chords" not in parts or not chord or bar.cut < 2 or bar.guides
                or bar.role == "Pre-Hook" or bar.role == "Outro" and bar.last):
            continue
        low = max((n[2] for n in voices["bass"][i]), default=29) if rows[i][1] else 29
        intro = ("melody" not in plan.get("edited_parts", ()) and
                 _lead_in(plan, bar, parts, source, chord, bounds, low))
        if intro:
            voices["melody"][i] = intro
        front = []
        for key, lane in (("melody", 3), ("counter", 4)):
            if rows[i][lane]:
                front.extend(voices[key][i])
        model = _pick(source, bar.i, plan["loop_bars"], chord, *bounds)
        chosen, previous = _phrase(plan, band, bar, chord, low, front, model, previous, not rows[i][3])
        if chosen:
            voices["chords"][i] = chosen
    # Each key has its own damper. A hammer on D shouldn't release C.
    by_pitch = {}
    for block in voices["chords"]:
        for n in block:
            by_pitch.setdefault(n[2], []).append(n)
    sw = drums.swing_for(plan)
    chord_line[:] = sorted((n for notes in by_pitch.values() for n in phrases.swing_releases(notes, sw)),
                           key=lambda n: n[:1]+n[2:3])
    lead[:] = [n for line in voices["melody"] for n in line]
