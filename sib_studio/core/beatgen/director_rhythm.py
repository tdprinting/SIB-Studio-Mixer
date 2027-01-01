"""Play an original two-bar rhythm under the Director's entrance cues.

An imported grid describes relative emphasis, not a list of events. Use the
same accents throughout a song, then vary the spaces between them. Work
before gates and sequencer overrides. Never depend on an editor's new hits.
"""
from __future__ import annotations

from . import drums, sub_bass

_TRAP = ("trap", "melodic_trap", "drill", "rage", "phonk", "detroit", "pluggnb")
_STYLES = (*_TRAP, "westcoast", "boombap")
_HAND = ("snare", "clap", "snap", "rim")
_TOP = ("hat", "openhat", "shaker", "pedal")
_ROWS = ("kick", "snare", "clap", "hat")


def _enabled(plan):
    d = plan.get("director")
    return (isinstance(d, dict) and d.get("version") == 1
            and plan.get("style") in _STYLES and plan.get("density") == "balanced"
            and not plan.get("custom_sections") and not plan.get("instrument_clip")
            and not plan.get("sketch") and not plan.get("vocal_fit") and not plan.get("vocal_hook")
            and not plan.get("reference") and not plan.get("songbook")
            and (plan.get("sounds") or {}).get("drums") != "kit:ref")


def measured_entry(plan, bar):
    """An exact study has its own drops. Preserve breaks requested in words."""
    d = plan.get("director")
    design = plan.get("design") or {}
    if (not _enabled(plan) or d.get("pocket") != 2 or not d.get("form")
            or bar.role not in ("Intro", "Verse") or not bar.cut
            or plan.get("take") == "Space" or design.get("omit_hits")
            or {"drums", "bass"}.intersection(plan.get("edited_parts", ()))
            or design.get("player_edits", {}).get(f"{bar.role}/{bar.visit}")):
        return False
    rows = d.get("parts") or ()
    if not 0 <= bar.absolute < len(rows):
        return False
    level, low = rows[bar.absolute][:2]
    if not (level or low):
        return False
    import re
    request = r"\bstaged intro\b" if bar.role == "Intro" else r"\bbass break\b"
    return not re.search(request, plan.get("idea") or "", re.I)


def _auto_top(design):
    return (design.get("hat_style", "auto") == design.get("hat_timing", "auto") == "auto"
            and not design.get("hat_request") and not design.get("hat_pitch"))


def color(plan):
    """Return only the renderer's small, deterministic set of tone controls."""
    if (not _enabled(plan) or plan.get("palette") == "acoustic"
            or (plan.get("treatment") or {}).get("enabled") is False):
        return
    d = plan.get("design") or {}
    return (plan["seed"], plan["style"] in _TRAP,
            d.get("hand_mic", d.get("backbeat", "written")) == "written", _auto_top(d))


def _groove(plan):
    source = plan["director"].get("groove")
    if (isinstance(source, dict) and
            all(isinstance(source.get(k), (tuple, list)) and len(source[k]) == 16 and
                all(type(x) in (float, int) and 0 <= x <= 1 for x in source[k]) for k in _ROWS)):
        return source
    # A Director take without a reference can use its own written loop.
    g = {name: [0.]*16 for name in _ROWS}
    bars = max(1, plan.get("loop_bars", 4))
    for t, name, v in plan.get("drum_events", ()):
        if name in g:
            row = g[name]
            pos = round(t)%16
            row[pos] = min(1., row[pos]+v/(110*bars))
    return g


def _feet(k, back, seed, fast):
    """Two complementary measures. A heavy pickup stays a pickup."""
    available = [s for s in range(2, 15) if s not in back]
    # Prefer accented subdivisions shared by the measured player and a
    # new syncopation. A broad low-end score can also be a sustained bass.
    push = (3, 6, 10, 13) if seed % 2 else (2, 7, 11, 14)
    score = {s: k[s]+(.077 if s in push else .015) for s in available}
    early = sorted((s for s in available if s < 8), key=score.get, reverse=True)
    late = sorted((s for s in available if s >= 9), key=score.get, reverse=True)
    a, b = early[0], late[0]
    busy = sum(k) > 2.5
    # In dense low parts, two or three short strokes surround a held note.
    # In sparse parts, the pickup has room to land by itself.
    rows = [[0, a, b], [0, early[1], b]]
    if abs(early[1]-a) < 2:
        rows[1][1] = next(s for s in early if abs(s-a) >= 2)
    if k[b] < .16:
        rows[1].pop()
    if busy:
        for j, row in enumerate(rows):
            for t in (early if j == 0 else late):
                if k[t] >= .16 and min(abs(t-x) for x in row) >= 2:
                    row.append(t)
                    break
        if fast and sum(k) > 3.1:
            # The answering group can cross a bar line. Let its last
            # attack take the space of the following downbeat.
            if 14 in rows[0] and rows[1][1] >= 4:
                rows[1][0] = 2
    return tuple(sorted(set(row)) for row in rows)


def _foot(row, bar, steps, verse, seed, stop, back, reply=None):
    old = [(t, v) for t, key, v in row if key == "kick"]
    if not old or any(abs(t-round(t)) > .13 for t, _ in old):
        return
    first = max(v for t, v in old)
    hits = list(steps[bar.i%2])
    # Every fourth bar can leave a gap or recall the drummer's own answer.
    if bar.i%4 == 3 and len(hits) > 1:
        end = round(old[-1][0])
        if end >= 9 and end-hits[-2] >= 2 and end not in back:
            hits[-1] = end
        elif bar.i%8 == 7:
            hits.pop()
    if verse:
        if len(hits) > 2 and (bar.i+seed)%2:
            hits.pop(1)
        if bar.i%4 == 2 and len(hits) > 2:
            hits.pop()
    if reply:
        from . import director_pocket
        hits = director_pocket.answer(hits, *reply, back, bar, stop)
    hits = [s for s in hits if s < stop]
    if not hits:
        return
    result = [(t, key, v) for t, key, v in row if key != "kick"]
    for i, s in enumerate(hits):
        accent = 1. if not i else .94 if i+1 == len(hits) else .84
        result.append((s, "kick", min(124, max(1, round(first*accent)))))
    return result, hits


def _lower(line, feet, bar, stop, swing, sub):
    """Keep the player's pitches and resolving slides. Change the gates."""
    if (not line or len(line) > 2 or any(n[-1] is not None for n in line)
            or any(len(n) != 5 or n[0] < 0 for n in line)):
        return line
    targets = [feet[0]]
    if len(line) > 1:
        if len(feet) == 1:
            return line
        at = min(feet[1:], key=lambda s: abs(s-line[-1][0]))
        targets.append(at)
    elif len(feet) > 1 and (not sub or bar.i%2 == 0):
        # Let the 808 sound through one drum, then answer the next one.
        at = next((s for s in feet[1:] if s-feet[0] >= 4 and s < stop-1), None)
        if at is not None:
            targets.append(at)
    if len(targets) == 2 and targets[-1]-targets[0] < 4 and stop-targets[-1] >= 8:
        late = next((s for s in reversed(feet) if s >= targets[-1]+4 and s < stop-1), None)
        if late is not None:
            targets.append(late)
    result = []
    for j, at in enumerate(targets):
        _, prev_len, pitch, velocity, _ = line[min(j, len(line)-1)]
        next_at = targets[j+1] if j+1 < len(targets) else stop
        end = min(next_at, drums.apply_swing(next_at, swing))
        room = min(next_at-at, end-drums.apply_swing(at, swing))-.14
        if room < .6:
            return line
        if j >= len(line):
            velocity = max(1, round(velocity*.86))
        if sub:
            # Give the fundamental time to develop behind the beater.
            stretch = (.89 if not j else .73) if bar.i%4 != 2 else (.77 if not j else .61)
            span = min(room, max(prev_len*.9, room*stretch))
        else:
            span = min(room, prev_len if j else max(prev_len, room*.65))
        result.append((at, round(span, 4), pitch, velocity, None))
    return result


def _hand(row, hand, back, bar, seed, fast, verse, stop):
    """Give the written backbeat a short answer in its own voice."""
    if verse or bar.i%4 != (seed//13)%3 or max(hand) < .42:
        return row
    main = [(t, k, v) for t, k, v in row if k in _HAND]
    if len(main) != len(back) or not all(round(t) in back for t, _, _ in main):
        return row
    occupied = [round(t) for t, k, _ in row if k == "kick"] + list(back)
    choices = (12, 6, 2, 14) if fast else (9, 7, 2, 14)
    free = [s for s in choices if s < stop and min(abs(s-t) for t in occupied) >= 2]
    if free:
        t = max(free, key=hand.__getitem__)
        _, voice, v = main[-1]
        if hand[t] >= .02:
            row.append((t, voice, round(v*(.55 if fast else .44))))
    return row


def _top(row, g, bar, back, seed, fast, verse, stop):
    """Use relative hat accents to vary release, register and density."""
    if not any(key in _TOP for _, key, _ in row):
        return row
    density = sum(g)
    strong = max(range(16), key=g.__getitem__)
    # A headroom gap makes the shorter metallic answer stand out. The
    # second measure uses a quieter hand, not a repeat of the same roll.
    core = {s for s in range(0, 16, 2) if s%4 == 0 or density >= 2.35 or g[s] >= .12}
    core.update(s for s in range(1, 16, 2) if g[s] > .23)
    core -= set(back)
    if not verse and bar.i%2 == 0:
        core.add(strong)
    if density < 2.35:
        core.discard((strong+8)%16)
    if not fast:
        # A two-and-four player may leave only the pedal release
        # measurable on the snare. Carry the quiet eighths between hits.
        core.update((2, 6, 10, 14))
        if not verse and g[back[0]] > .25:
            core.add(back[bar.i%len(back)])
    if verse:
        core = {s for s in core if s%4 == 0 or g[s] > .14}
    if bar.i%4 == 3 and stop >= 16:
        core.update((10, 14))
    cymbal = max((s for s in core if s%4 == 2), key=g.__getitem__, default=-1)
    rate = .84 if verse else 1.
    row = [(t, k, v) for t, k, v in row if k not in _TOP]
    for s in sorted(core):
        if s >= stop or s == 0 and any(k == "crash" for _, k, _ in row):
            continue
        top = min(1., g[s]/max(.18, g[strong]))
        # Uneven pressure, even pulse.
        v = round((61 + (8 if not s%4 else 0) + 24*top)*rate)
        if s in back and not fast:
            row.append((s, "openhat", round(v*.88)))
        elif s == cymbal and bar.i%4 == 2 and not verse:
            row.append((s, "openhat", round(v*.84)))
        else:
            row.append((s, "hat", v))
    if fast and not verse and bar.i%4 == (seed//7)%2:
        # The frequent roll belongs on one side of a four-bar statement.
        starts = [s for s in (2, 6, 10, 12, 14) if s in core and s+2 <= stop]
        if starts:
            t = max(starts, key=lambda s: g[s]+g[s+1])
            row = [h for h in row if h[1] != "hat" or not t <= h[0] < t+2]
            if (seed+bar.visit)%2:
                run = ((0, 86), (2/3, 58), (4/3, 69))
            else:
                run = ((0, 82), (1, 63), (1.5, 49))
            row.extend((t+a, "hat", v) for a, v in run)
    return row


def arrange(plan, out, chart, rows):
    """Call at entry to director_score.kit, before its cue and cutoff pass."""
    from . import director_score as ds
    r, design = plan.get("rhythm") or {}, plan.get("design") or {}
    edited = plan.get("edited_parts", ())
    if (not _enabled(plan) or not rows or len(rows) != len(chart) or "drums" in edited
            or r.get("fills") != "auto" or design.get("swing_division") == 8
            or design.get("omit_hits") or plan.get("take") == "Space"):
        return
    seed = r.get("seed", plan["seed"])
    fast = plan["style"] in _TRAP
    g = _groove(plan)
    hand = [max(a, b) for a, b in zip(g["snare"], g["clap"])]
    half = plan["director"].get("half", fast)
    back = (8,) if half and hand[8] >= min(hand[4], hand[12]) else (4, 12)
    pocket = None
    if plan["director"].get("pocket") == 2:
        from . import director_pocket as pocket
        if not plan["director"].get("groove"):
            g = pocket.original(g, seed, fast)
    steps = pocket.feet(g["kick"], back, seed) if pocket else _feet(g["kick"], back, seed, fast)
    pattern = (pocket.response(g["kick"], back)
               if pocket and plan["director"].get("groove") else None)
    swing = drums.swing_for(plan)
    auto_top = _auto_top(design)
    groups = ()
    if pocket and auto_top:
        from . import director_rolls
        groups = director_rolls.figures(plan, g["hat"], back, seed, fast)
    auto_hand = design.get("backbeat", "written") == "written"
    from . import director_presence
    presence = director_presence.profile(plan) if pocket and auto_hand and auto_top else None
    auto_foot = (r.get("bass") == "auto" and not design.get("slide_request")
                 and sub_bass.glide_amount(plan.get("idea")) is None
                 and sub_bass.pickup_request(plan.get("idea")) is None)
    auto_low = auto_foot and "bass" not in edited
    from . import director_turn
    turns = pocket and auto_low and director_turn.active(plan)
    kits = [[] for _ in chart]
    lows = [[] for _ in chart]
    for t, k, v in out["drums"]:
        i = min(len(chart)-1, drums._slot(t, k)[0])
        kits[i].append((t-16*i, k, v))
    if auto_low:
        for t, *n in out["bass"]:
            i = min(len(chart)-1, max(0, int(t//16)))
            lows[i].append((t-16*i, *n))
    for i, (bar, _, mask) in enumerate(chart):
        level, low, *_, cut = rows[i]
        if not ds._open_lane(plan, bar, "drums", mask):
            continue
        row = kits[i]
        stop, verse = min(cut, bar.cut), bar.role == "Verse"
        if (bar.role not in ("Hook", "Verse", "Loop", "Loop A", "Loop B") or bar.size < 4
                or level not in (ds.PLAY, ds.LIFT, ds.NO_HATS)):
            # Keep the same main backbeat through the intro, break and tail.
            # Don't bring back a missing hand or add a fill in the quiet bars.
            if (pocket and auto_hand and plan["director"].get("groove") and half != fast
                    and level not in (ds.REST, ds.COUNT_IN) and stop > back[0]):
                row = pocket.hand(row, hand, back, bar, seed, True, stop, _HAND)
                kits[i] = sorted(row, key=lambda n: n[0])
            if (pocket and auto_top and auto_hand and stop == 16 and level in (ds.PLAY, ds.LIFT)
                    and bar.role in ("Intro", "Bridge") and plan["director"].get("phrase_touch") == 1):
                from . import director_entry
                kits[i] = director_entry.move(plan, kits[i], g, back, bar, presence)
            continue
        # A piano-roll edit cannot change a different player's clock.
        if auto_foot and not bar.last and low:
            changed = _foot(row, bar, steps, verse, seed, stop, back,
                            (g["kick"], pattern) if pattern else None)
            if changed:
                row, hits = changed
                if (auto_low and ds._open_lane(plan, bar, "bass", mask)
                        and i not in getattr(out["bass"], "solos", ())):
                    lower = pocket.lower if pocket else _lower
                    # Let the bass mark the harmony before the answering kick.
                    targets = [0, *hits] if pattern and hits[0] else hits
                    lows[i] = lower(lows[i], targets, bar, stop, swing, r.get("sub"))
                    if pattern:
                        lows[i] = pocket.release(lows[i], hits, pattern, bar, stop, swing, r.get("sub"))
        if (turns and stop == 16 and low in (ds.PLAY, ds.LIFT) and level in (ds.PLAY, ds.LIFT)
                and ds._open_lane(plan, bar, "bass", mask) and i not in getattr(out["bass"], "solos", ())):
            row, lows[i] = director_turn.settle(row, lows[i], g["kick"], back, swing, bar)
        if auto_hand and (pocket or not bar.last):
            row = (pocket.hand(row, hand, back, bar, seed, verse, stop, _HAND) if pocket
                   else _hand(row, hand, back, bar, seed, fast, verse, stop))
        if auto_top and not bar.last and level != ds.NO_HATS:
            row = (pocket.top(row, g["hat"], bar, back, seed, verse, stop, _TOP) if pocket
                   else _top(row, g["hat"], bar, back, seed, fast, verse, stop))
            if groups:
                row = director_rolls.place(row, groups, bar, back, stop, plan.get("bpm", 120), swing, seed)
            if pocket and plan["director"].get("hat_pulse"):
                row = pocket.carry_pulse(row, plan["director"]["hat_pulse"], bar, seed, back, stop)
            if presence and stop == 16:
                row = director_presence.reply(row, presence, bar, _HAND)
        kits[i] = sorted(row, key=lambda n: n[0])
    out["drums"][:] = [(16*i+t, k, v) for i, row in enumerate(kits) for t, k, v in row]
    if auto_low:
        out["bass"][:] = [(16*i+t, *n) for i, row in enumerate(lows) for t, *n in row]
