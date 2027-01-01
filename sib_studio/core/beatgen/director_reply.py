"""Keep one recognizable fragment alive across the band's rests.

The figure uses the song's own first two bars, the harmony underneath
the player and the actual kit. Leave an unattended rest where the verse
needs it. This is scored before player timing, not an extra audio layer.
"""
from __future__ import annotations

import random
import re

from . import drums, phrases, registers, theory

# Each set names a different way of getting out of a line. The time and
# touch of the answering figure matter more than another independent tune.
# Starts, gates in sixteenths and velocity at the default dynamic.
_FIGURES = {
    "turn": ([(9, .89, 73), (10, .91, 64), (11, 1.4, 74), (13, 2.4, 86)],
             [(6, 1.5, 79), (9, .90, 71), (10, .9, 68), (11, 2.6, 88)]),
    "skip": ([(3, 1.6, 78), (6, 2.1, 89), (11, 1.7, 79), (14, 1.1, 63)],
             [(2, 1.4, 80), (5, 1.5, 72), (7, 2.2, 88), (12, 1.9, 78)]),
    "chop": ([(6, .86, 84), (7, 1.32, 68), (11, 1.46, 91)],
             [(3, 1.22, 78), (6, 1.65, 87), (10, 1.31, 71)]),
    "echo": ([(5, 2.1, 85), (8, 1.5, 65), (11, 1.1, 50)],
             [(7, 2.1, 84), (10, 1.4, 66), (13, 1.17, 53)]),
    "sigh": ([(6, 3.73, 78), (10, 4.7, 86)],
             [(9, 1.84, 71), (11, 4.2, 84)]),
    "bell": ([(9, 5.8, 80)], [(6, 7.18, 85)]),
}

_WORDS = (("off", r"(?:no|skip|without) (?:melody|melodic|instrumental|piano) (?:fills?|turns?|runs?|tags?)"),
          ("turn", r"(?:piano|quick|melodic|short|little) (?:turns?|runs?|flourishes)"),
          ("chop", r"(?:chopped|short|clipped|staccato) (?:answers?|repl(?:y|ies)|tags?|responses?)"),
          ("echo", r"(?:echoing|echoed) (?:answers?|repl(?:y|ies)|tags?)"),
          ("sigh", r"(?:held|long|singing) (?:answers?|repl(?:y|ies)|tags?)"),
          ("skip", r"(?:syncopated|bouncy|skipping) (?:answers?|repl(?:y|ies)|tags?)"))


def request(text):
    for kind, pattern in _WORDS:
        if re.search(r"\b(?:"+pattern+r")\b", text, re.I):
            return kind


def valid(kind):
    return isinstance(kind, str) and kind in _FIGURES


def check(phrase):
    if (not isinstance(phrase, dict) or set(phrase) != {"figure", "voice", "variant", "interval"}
            or not valid(phrase["figure"]) or phrase["voice"] not in ("counter", "melody")
            or type(phrase["variant"]) is not int or phrase["variant"] not in (0, 1)
            or type(phrase["interval"]) is not int or phrase["interval"] not in (2, 4)):
        raise ValueError("Invalid Director response phrase.")


def choose(plan, ask, guide):
    d = plan["director"]
    cfg = plan["design"]
    if not d.get("theme") or ask.get("figure") == "off" or ask.get("story") == "bass":
        return
    rng = random.Random(plan["seed"] ^ 0x3AD1)
    kind = ask.get("figure") or (guide or {}).get("figure")
    # A second player need not appear in every track. Let the written
    # instrument take its own turnaround, especially in a piano feature.
    voice = "counter" if cfg.get("manual_answer") or rng.random() < .37 else "melody"
    if kind == "turn" and "piano" in plan.get("idea", "").lower() and not cfg.get("manual_answer"):
        from .song_bed import _PIANO
        voice = next((part for part in ("melody", "counter") if plan["sounds"][part] in _PIANO), voice)
    sid = plan["sounds"][voice]
    if not kind:
        accents = ((guide or {}).get("music") or {}).get("accents", ())
        if sid in ("live:strings", "live:solo", "live:horn", "live:cello", "live:sax", "live:flute"):
            kind = rng.choice(("sigh", "bell", "sigh"))
        elif "pizz" in sid or plan["style"] in ("westcoast", "detroit"):
            kind = rng.choice(("skip", "chop", "echo"))
        elif sum(bool(x) for x in accents) >= 10 or d["mode"] == "pulse":
            kind = rng.choice(("turn", "skip", "chop"))
        else:
            kind = rng.choice(("turn", "echo", "sigh", "bell"))
    quiet = ask.get("room") or d["mode"] == "space" or plan.get("take") == "Space"
    d["response"] = dict(figure=kind, voice=voice, variant=rng.randrange(2),
                         interval=4 if quiet or kind == "turn" and not guide else 2)


def _steps(figure, variant, hits, cut):
    """Prefer the shape that answers a hand instead of obscuring it."""
    def price(row):
        collide = sum(2 if v > 75 else .5 for t, _, v in row if t in hits)
        return collide + 1.8*(row is not _FIGURES[figure][variant]) + 5*(row[-1][0]+1 > cut)
    return min(_FIGURES[figure], key=price)


def _pitch(figure, target, notes, chord, ladder):
    """Approach a stable note using a short fragment of the call."""
    def near(m):
        return min(ladder, key=lambda x: (x % 12 not in chord, abs(x-m)))
    end = near(target)
    landing = ladder.index(end)
    if figure == "bell":
        return [end]
    if figure == "echo":
        return [end]*3
    up = 1 if notes[0] < notes[-1] else -1
    if landing+2*up not in range(len(ladder)):
        up *= -1
    if figure == "turn":
        # A passing tone is always short and immediately resolves.
        return [near(end+up*4), ladder[landing+up], end, near(end-up*4)]
    if figure == "sigh":
        return [near(end+up*4), end]
    start = near(notes[0])
    if start == end or abs(start-end) > 7:
        start = near(end+up*4)
    if figure == "chop":
        return [start, start, end]
    # Keep the leap in the original register. A call handed to a new
    # player must fit both ends of the answer, even on a different chord.
    bridge = [m for m in ladder if m%12 in chord and max(abs(m-start), abs(m-end)) <= 7]
    middle = min(bridge or [end], key=lambda m: (m in (start, end), abs(m-notes[1]), m))
    return [start, middle, end, start]


def _write(plan, spec, voice, chord, cut, at, swing, hits, avoid, quieter):
    sid = plan["sounds"][voice]
    lo, hi = registers.lead_bounds(sid)
    scale = theory.scale_notes(plan["root"], plan["scale"])
    keys = [m for m in range(lo, hi+1) if m % 12 in scale]
    if len(keys) < 5 or not any(m % 12 in chord for m in keys):
        return []
    call = [n[2] for n in plan["melody"] if n[0] < 32]
    if len(call) < 2:
        return []
    kind = spec["figure"]
    # Never ask a slow bow or breath to hammer a sixteenth-note turn.
    if (kind in ("turn", "chop", "skip") and
            sid in ("live:strings", "live:solo", "live:cello", "live:horn")):
        kind = "sigh"
    row = _steps(kind, spec["variant"], hits, cut)
    anchor = call[-1]
    if kind in ("turn", "bell") and anchor < 68 and anchor+12 <= hi:
        anchor += 12
    if kind == "sigh" and anchor > 77:
        anchor -= 12
    pitches = _pitch(kind, anchor, call, chord, keys)
    out = []
    for (t, dur, level), pitch in zip(row, pitches):
        played = drums.apply_swing(t, swing)
        length = min(cut-played-.13, dur)
        if length < .35:
            return []
        for pos, span, m, *_ in avoid:
            shared = min(at+played+length, pos+span)-max(at+played, pos)
            if shared > .26 and abs(pitch-m) < 2:
                return []
        out.append((at+t, round(length, 3), pitch, level-(10 if quieter else 0)))
    return phrases.swing_releases(out, swing)


def play(plan, voices, chart, rows, solos, written, swing):
    d = plan["director"]
    spec = d.get("response")
    if not spec or {"melody", "counter"}.intersection(written):
        return
    cfg = plan["design"]
    if cfg.get("manual_comp") or cfg.get("player_edits") or cfg.get("section_parts"):
        return
    actions = {k: (action, k-start, size) for start, size, action in d["staging"]["cues"]
               for k in range(start, start+size)}
    for i, (bar, chord, seats) in enumerate(chart):
        if i in solos or not chord or bar.role not in ("Hook", "Verse", "Bridge"):
            continue
        stop = min(bar.cut, rows[i][-1])
        if stop < 11 or bar.role == "Hook" and bar.i < 2:
            continue
        line = voices["melody"][i]
        reply = voices["counter"][i]
        bed = voices["chords"][i]
        kind, index, _ = actions.get(i, ("", bar.i, bar.size))
        bare = kind in ("floor", "bare") and not bed
        exposed = kind == "expose" and not voices["bass"][i]
        # Keep the first breath. Each reply has to fit between actual
        # statements on this score, never on top of an existing one.
        if reply or line or kind in ("distant", "wait", "tail", "answer", "double", "fade"):
            continue
        if not exposed and (index+1) % spec["interval"]:
            continue
        if not (bare or exposed):
            if bar.role == "Hook" and (bar.i % 4 != 3 or not bar.final_hook and not bar.visit):
                continue
            if kind == "keys" and bar.i % 4 != 3 or len(bed) > 4:
                continue
            # A short quote in an otherwise empty vocal phrase. Leave the
            # bar before a new section and chord-heavy moments to the band.
            if (bar.last and bar.next_hook or cfg.get("open_hook") and bar.role == "Hook"
                    or i and not voices["melody"][i-1] and voices["counter"][i-1]):
                continue
        before = voices["melody"][i-1]+voices["counter"][i-1] if i else ()
        if any(n[0]+n[1] > 16*i+2 for n in before):
            continue
        hits = {round(pos-i*16) for pos, part, v in voices["drums"][i]
                if part in ("snare", "clap", "rim", "snap") and v > 52}
        preferred = spec["voice"]
        other = "melody" if preferred == "counter" else "counter"
        for voice in (preferred, other):
            if voice not in seats and not (voice == "melody" and "melody_soft" in seats):
                continue
            if not rows[i][3 if voice == "melody" else 4]:
                continue
            # Preserve the exposed lead's identity across bars.
            if exposed and voice != "melody":
                continue
            n = _write(plan, spec, voice, chord, stop, 16*i, swing, hits, bed,
                       quieter=not (bare or exposed) or rows[i][3] == 1 and not bare)
            if n:
                voices[voice][i] = n
                if exposed and not bar.guides and "chords" not in written:
                    bed.clear()
                break
