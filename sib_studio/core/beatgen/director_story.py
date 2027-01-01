"""Song-level instrument entrances and changes of foreground.

A cue gives an existing player a job for a few bars. It contains no source
pitches or audio. Score the changes before player timing so the song, print,
MIDI and sectional auditions all use the same fingering and attack history.
"""
from __future__ import annotations

import random
import re

from . import director_band, director_reply, drums, phrases, registers, song_bed

_STYLES = ("trap", "melodic_trap", "boombap", "westcoast", "pluggnb", "rnb", "lofi", "drill", "rage", "phonk",
           "detroit", "pop")
KINDS = ("handoff", "bass", "stair", "pluck", "stabs", "pulse", "echo", "distant")
LANDMARKS = {
    "distant": "the chords recall the hook behind the rhythm section",
    "floor": "bass and drums step forward", "bare": "leave just the backbeat and kick",
    "keys": "the accompaniment takes over", "pulse": "a short chord keeps time",
    "expose": "the lead comes forward", "answer": "the reply takes the motif",
    "double": "the returning hook widens", "wait": "hold back the second voice",
    "echo": "the reply echoes a lead note", "tail": "one final ringing chord",
    "stabs": "chord accents follow the drums", "fade": "thin the last phrase",
}
_PATTERNS = (
    ("distant", r"(?:distant|filtered|muffled|underwater|low[ -]pass) (?:opening to (?:the )?)?verses?|"
                r"(?:distant|muffled|filtered) (?:piano|keys|chords) (?:under|in) (?:the )?verses?|"
                r"(?:filter|muffle) (?:the )?verses?"),
    ("bass", r"bass[ -]led verses?|(?:bass|808s?) (?:carries|carry|leads?|opens?) (?:the )?verses?"),
    ("stair", r"two[ -]stage (?:hook|chorus)|(?:hook|chorus) (?:grows|builds|arrives) in (?:two )?stages"),
    ("handoff", r"trade (?:the )?(?:melody|hook|riff|phrases)|take turns|pass (?:the )?melody"),
    ("echo", r"echo (?:the )?(?:lead|hook|riff)|echoed (?:lead|hook|riff)"),
    ("pulse", r"(?:pulse|rhythmic chords|keep time) (?:in|through|under) (?:the )?(?:break|bridge)"),
    ("stabs", r"chords (?:with|follow) (?:the )?(?:snare|clap|drums)|percussive chord stabs"),
    ("pluck", r"exposed (?:lead|melody|pluck)|lead (?:out )?in front|strip back the chords"),
)


def request(text):
    for name, words in _PATTERNS:
        if name == "distant" and re.search(r"\b(?:no|without|avoid|skip) (?:a )?(?:filtered|muffled|"
                                          r"underwater|distant|low[ -]pass)\b", text or "", re.I):
            continue
        if re.search(r"\b(?:"+words+r")\b", text or "", re.I):
            return name


def clean(data, length):
    """Validate non-overlapping cues on the original song clock."""
    if not isinstance(data, dict) or data.get("version") != 1 or data.get("kind") not in KINDS:
        return
    rows = data.get("cues")
    if not isinstance(rows, list) or len(rows) > 128:
        return
    out, end = [], 0
    for row in rows:
        if (not isinstance(row, list) or len(row) != 3 or type(row[0]) is not int or type(row[1]) is not int
                or not end <= row[0] < length or not 1 <= row[1] <= 32 or row[0]+row[1] > length
                or not isinstance(row[2], str) or row[2] not in LANDMARKS):
            return
        out.append(list(row))
        end = row[0]+row[1]
    return dict(version=1, kind=data["kind"], cues=out)


def _choose(plan, rows):
    # Use actual phrase sizes and planned drums to choose a way through.
    mode = plan["director"]["mode"]
    cfg = plan.get("design") or {}
    if cfg.get("open_hook") and cfg.get("manual_answer"):
        # A vocal opening leaves little room for simultaneous lines.
        # Let the requested player take a turn instead of disappearing.
        pool = ("handoff", "echo")
    elif not any(r[0] for r in rows):
        pool = ("echo", "handoff", "pluck")
    elif mode == "lift":
        pool = ("stair", "stair", "handoff", "bass", "pulse", "echo")
    elif mode == "space":
        pool = ("bass", "bass", "pluck", "echo", "handoff", "stabs")
    else:
        pool = ("pulse", "stair", "stabs", "bass", "pluck", "handoff")
    return random.Random(plan["seed"] ^ 0xBC12).choice(pool)


def _write(sections, kind):
    """Draft an original through-line. Only later hooks can trade the call."""
    cues = []
    hooks = verses = start = 0
    for role, size, _, seats in sections:
        def offer(i, n, name):
            if 0 <= i < size and n > 0:
                cues.append([start+i, min(n, size-i), name])
        if role == "Intro" and size >= 4:
            if kind in ("pluck", "handoff", "echo"):
                offer(0, min(4, size//2), "expose")
            elif kind in ("stabs", "pulse"):
                offer(0, min(4, size//2), "pulse")
        elif role == "Hook":
            if kind == "stair":
                split = 8 if size >= 16 else 4 if size >= 8 else 2
                offer(0, split, "wait")
                offer(split, split, "double")
            elif kind == "handoff" and (size >= 8 or hooks):
                offer(4 if size >= 8 else 2, 2, "answer")
            elif kind == "echo":
                offer(0, min(4, size), "echo")
            elif kind == "stabs" and size >= 4:
                offer(0 if not hooks else size-4, 4, "stabs")
            elif kind == "pluck":
                offer(0, 2, "expose")
            elif hooks and size >= 8:
                offer(4, 4, "double")
            hooks += 1
        elif role == "Verse" and size >= 4:
            turn = min(4, size//2)
            if kind == "bass" and "bass" in seats:
                offer(0, turn, "floor")
                offer(turn, turn, "keys")
            elif kind == "distant":
                offer(0, turn, "distant")
                offer(turn, turn, "keys" if not verses else "answer")
            elif kind == "stabs":
                offer(0, 2 if not verses else turn, "bare")
                offer(turn, turn, "stabs")
            elif kind in ("pluck", "stair", "echo"):
                offer(0, turn, "keys" if not verses else "floor")
            elif kind == "handoff":
                offer(0, turn, "keys")
                if verses and size >= 12:
                    offer(6, 2, "answer")
            elif kind == "pulse":
                offer(0 if not verses else turn, turn, "pulse")
            verses += 1
        elif role in ("Bridge", "Pre-Hook") and size >= 2:
            if kind in ("stabs", "pulse", "bass"):
                offer(0, min(size, 8), "pulse")
            elif kind in ("pluck", "handoff"):
                offer(0, min(size, 4), "answer")
            elif kind == "echo":
                offer(0, 4, "echo")
        elif role == "Outro" and size >= 2:
            if kind in ("echo", "pulse"):
                offer(max(0, size-4), 4, "fade")
            elif kind in ("stair", "handoff", "pluck"):
                offer(size-1, 1, "tail")
        start += size
    return dict(version=1, kind=kind, cues=cues)


def direct(plan, sections, ask, source):
    d = plan["director"]
    cfg = plan["design"]
    rows = d.get("parts")
    if (not rows or plan["style"] not in _STYLES or plan.get("vocal_hook") or ask.get("keep")
            or cfg.get("manual_comp") or cfg.get("keyboard_ranges") or cfg.get("chord_request")
            or cfg.get("player_edits") or plan.get("density") == "original"):
        return
    curated = (source or {}).get("staging")
    requested = ask.get("story")
    if not requested and d.get("form") and curated:
        script = clean(curated, len(rows))
    else:
        kind = requested or (curated or {}).get("kind") or _choose(plan, rows)
        script = _write(sections, kind)
    if not script or len(script["cues"]) > 128:
        return
    d["staging"] = script
    director_reply.choose(plan, ask, source)
    # Leave the drummer's measured rests and all hand-set entrances alone.
    # The verse can hand back to a second voice only when it is free.
    for first, count, action in script["cues"]:
        for row in rows[first:first+count]:
            if action == "distant" and row[2]:
                row[2] = min(2, row[2])
            elif action == "double":
                row[4] = max(2, row[4])
            elif action in ("answer", "echo") and not ask.get("room"):
                row[4] = max(1, row[4])
            elif action == "wait":
                row[4] = 0
                if row[3] and not cfg.get("open_hook"):
                    d["keep_landing"] = 1
            elif action == "floor" and row[1] and not ask.get("late_bass"):
                row[1] = max(row[1], 2)


def _line(source, bar, chord, part, plan, cut, *, quiet=False):
    sid = plan["sounds"][part]
    low, high = registers.lead_bounds(sid)
    model = director_band._pick(source, bar.i % 2, plan["loop_bars"], chord, low, high)
    line = []
    for local, dur, pitch, v in model:
        room = cut-local-.12
        if room < .35:
            continue
        pitch = phrases.nearest(max(low, min(high, pitch)), chord, low, high)
        strength = min(100, max(49, round(v*(.80 if quiet else .97))))
        line.append((bar.absolute*16+local, round(min(room, dur), 3), pitch, strength))
    return line


def _pulse(voices, bar, chord, stabs, cut, plan, i):
    # Damp a dyad together, then answer with a single high note. A new
    # bass pitch shouldn't leave the right hand to play the previous chord.
    notes = voices["chords"][i]
    if not notes or not director_band.supports_score(plan):
        return
    t0 = bar.absolute*16
    events = voices["drums"][i]
    if stabs:
        hits = [round(at-t0) for at, v, w in events if v in ("clap", "snare", "rim", "snap") and w >= 60]
        if not hits:
            return
        pos = [0] + hits[:2] if hits[0] >= 3 else hits[:2]
    else:
        even = plan["seed"] % 2
        pos = ([0, 6, 12], [0, 6, 10])[bar.i % 2 ^ even]
    keys = sorted({n[2] for n in notes if n[2] % 12 in chord and 52 <= n[2] <= 76})
    if not keys:
        return
    main = min(keys, key=lambda m: abs(m-63))
    other = next((x for x in keys if 3 <= abs(x-main) <= 9), None)
    swing = drums.swing_for(plan)
    # In a long breakdown, the left hand can hold the harmony while
    # the right keeps the two-bar rhythm. Let the second visit lean
    # into a different chord tone, then hand the last beat to the band.
    alone = (not stabs and bar.role == "Bridge" and bar.size >= 4 and not events
             and plan["sounds"]["chords"] in song_bed._PIANO and not voices["bass"][i] and (plan.get("director") or {}).get("pocket") == 2)
    support = None
    if alone and (bar.visit or bar.i % 4 >= 2):
        if bar.visit % 2:
            if other is not None and bar.i % 4 in (1, 2):
                main, other = other, main
            pos = [0, 6, 10 if not bar.i % 2 else 14]
        if bar.i % 4 == 3 or bar.last or voices["counter"][i]:
            pos = pos[:2]
        if not voices["counter"][i] and bar.root_pc is not None:
            lower = [p for p in range(46, min(58, min(keys)-2))
                     if p % 12 in chord and all((p-k) % 12 not in (1, 11) for k in keys)]
            if lower:
                support = min(lower, key=lambda p: (p % 12 != bar.root_pc, abs(p-51)))
    line = []
    for j, t in enumerate(pos):
        room = cut-drums.apply_swing(t, swing)-.12
        if not 0 <= t < cut or room < .32 or j and t-pos[j-1] < 2:
            continue
        hold = 1.95 if stabs else 1.37
        if alone and (bar.last or bar.i % 4 == 3):
            hold = 3.8 if not j else 5.1
        elif support is not None:
            hold = 2.48 if not j else 1.72
        d = round(min(room, hold), 3)
        level = min(86, max(52, max(n[3] for n in notes))) - (0 if stabs else 5)
        if j == 0 and support is not None:
            line.append((t0, round(min(room, 10.8 if bar.last else 13.4), 3), support, level-11))
        elif j == 0 and other:
            line.append((t0+t, d, other, level-6))
        line.append((t0+t, d, other if j == 2 and other else main, level-(j % 2)*9))
    if line:
        voices["chords"][i] = sorted(line, key=lambda n: (n[0], n[2]))


def _echo(line, chord, sound, cut, t0, swing):
    lo, hi = registers.lead_bounds(sound)
    for j in reversed(range(len(line))):
        at, dur, note, v = line[j]
        if v < 43:
            continue
        slot = round(at-t0)+3
        gap = line[j+1][0]-t0 if j+1 < len(line) else cut
        if (not 0 <= slot < cut-1 or at+dur-t0 > slot-.17 or gap-slot < 2):
            continue
        span = min(1.48, cut-drums.apply_swing(slot, swing)-.14)
        if span < .3:
            continue
        pitch = phrases.nearest(min(hi, max(lo, note)), chord, lo, hi)
        return [(t0+slot, round(span, 3), pitch, min(65, max(38, round(.67*v))))]
    return []


def note(script, bars):
    """Report a landmark that survived the rehearsal and the user's edits."""
    for i, n, action in script["cues"]:
        if action not in ("distant", "floor", "bare", "answer", "keys", "expose", "double", "tail"):
            continue
        for j in range(i, min(i+n, len(bars))):
            b = bars[j]
            upper = b["melody"] or b["counter"]
            if (action == "distant" and b["chords"] and not upper
                    or action == "floor" and b["bass"] and not (upper or b["chords"])
                    or action == "bare" and b["drums"] and not (upper or b["bass"] or b["chords"])
                    or action == "keys" and b["chords"] and not upper
                    or action == "answer" and b["counter"] and not b["melody"]
                    or action == "double" and b["counter"] and b["melody"]
                    or action == "expose" and b["melody"] and not b["chords"]
                    or action == "tail" and b["chords"] and not upper):
                return f"Bar {j+1} · {LANDMARKS[action]}."


def perform(plan, out, chart, rows):
    """Move or remove phrases, never generate a continuous extra part."""
    script = plan["director"].get("staging")
    cfg = plan["design"]
    if (not script or plan.get("vocal_hook") or plan.get("custom_sections")
            or cfg.get("section_parts") or cfg.get("omit_parts") or not plan["melody"]):
        return
    # Write temporary lists first. Restore an edited player, or an entire
    # section explicitly reorchestrated in the editor, before committing.
    written = set(plan.get("edited_parts", ()))
    if cfg.get("manual_comp") or cfg.get("keyboard_ranges"):
        written.add("chords")
    voices = {key: director_band._by_bar(out[key], len(chart))
              for key in ("drums", "bass", "melody", "chords", "counter")}
    solos = {i for name in ("melody", "counter") for i in getattr(out[name], "solos", ())}
    source = director_band._by_bar(plan["melody"], plan["loop_bars"])
    swing = drums.swing_for(plan)
    protected = {i for a, b in plan["director"].get("breaks", ()) for i in range(a, b)}
    for first, count, action in script["cues"]:
        for i in range(first, min(first+count, len(chart))):
            bar, chord, seats = chart[i]
            cut = min(rows[i][-1], bar.cut)
            if (i in solos or cut < 1 or not chord or
                    cfg.get("player_edits", {}).get(f"{bar.role}/{bar.visit}")):
                continue
            low = bool(voices["bass"][i])
            line = voices["melody"][i]
            chords, reply = voices["chords"][i], voices["counter"][i]
            strong = any(k in ("kick", "clap", "snare", "rim", "snap") and v >= 48
                         for _, k, v in voices["drums"][i])
            if action == "distant" and chords and not bar.guides and "chords" not in written:
                from . import director_breaks
                director_breaks.behind(chords, source, i, chord, bar, plan, cut, swing)
                line.clear()
                reply.clear()
            elif action == "floor" and low and not strong and i in protected:
                from . import director_breaks
                director_breaks.carry(voices, i, bar, cut, rows, plan, written, swing)
            elif (action == "floor" and low) or (action == "bare" and strong):
                # Allow silence between the notes of the bass. Leave the
                # keyboard in place on any bar where the rhythm section rests.
                line.clear()
                chords.clear()
                reply.clear()
                if action == "bare":
                    voices["bass"][i].clear()
            elif action == "expose" and line:
                reply.clear()
                chords.clear()
            elif action == "keys" and chords:
                line.clear()
                reply.clear()
            elif action in ("pulse", "stabs") and chords:
                if not bar.guides:
                    _pulse(voices, bar, chord, action == "stabs", cut, plan, i)
                if bar.role not in ("Hook", "Intro"):
                    line.clear()
                    reply.clear()
            elif (action == "answer" and "counter" in seats and rows[i][4] and
                  bar.role != "Intro" and (bar.role != "Hook" or bar.i >= 2)):
                answer = _line(source, bar, chord, "counter", plan, cut, quiet=bar.role == "Verse")
                if answer:
                    voices["counter"][i] = answer
                    line.clear()
            elif action == "echo" and "counter" in seats and rows[i][4]:
                echo = _echo(line, chord, plan["sounds"]["counter"], cut, i*16, swing)
                if echo and (not reply or script["kind"] == "echo"):
                    reply[:] = echo
            elif action == "double" and "counter" in seats and rows[i][4] and not reply:
                # Place just the tail of the answer where the lead has turned.
                answer = _line(source, bar, chord, "counter", plan, cut, quiet=True)
                for at, dur, m, v in reversed(answer):
                    if not any(min(t+d, at+dur)-max(t, at) > .1 for t, d, *_ in line):
                        reply.append((at, min(dur, 3.65), m, v))
                        break
            elif action == "tail" and chords and 0 < cut:
                first_at = chords[0][0]
                keep = [n for n in chords if n[0] < first_at+.38]
                remaining = cut-(first_at-i*16)-.15
                if keep and remaining >= 1.4:
                    chords[:] = [(t, round(min(11., remaining-.4), 3), m, v) for t, _, m, v in keep]
                    line.clear()
                    reply.clear()
            elif action == "fade":
                factor = .93 - .42*(i-first)/max(1, count-1)
                for hand in (line, chords, reply):
                    hand[:] = [(t, d, m, max(1, round(v*factor))) for t, d, m, v in hand]
    director_reply.play(plan, voices, chart, rows, solos, written, swing)
    if (plan["director"].get("cadence") and not cfg.get("player_edits")
            and not written.intersection(("chords", "melody", "bass", "counter"))):
        director_band.thirds(plan, voices, chart, solos, swing)
    for key in ("melody", "chords", "counter", "bass"):
        if key in written:
            continue
        notes = out[key]
        notes[:] = [n for block in voices[key] for n in block]
        for attr in ("roles", "fingers"):
            if hasattr(notes, attr):
                kept = {(n[0], n[2]) for n in notes}
                meta = {k: v for k, v in getattr(notes, attr).items() if k in kept}
                setattr(notes, attr, meta)
