"""Non-destructive bar directions shared by playback, previews, MIDI and stems.

A move is applied to a fresh performance. The source piano roll and grid
remain available, so cancelling a move never has to reconstruct a note.
Absolute bar directions pause if the user changes the song form.
"""
from __future__ import annotations

from collections import Counter

from . import director_commands as commands, director_score as score, drums

LIMIT = 32
_HATS = frozenset(("hat", "openhat", "shaker", "pedal", "ride", "cabasa"))
_HAND = frozenset(("snare", "clap", "snap", "rim"))
_ACTIONS = ("space", "lift", "stop", "fill", "lock", "mute", "thin", "level", "hit", "offhit", "filter", "turn", "trade", "echo", "width", "chop")


def check(book):
    if not isinstance(book, dict) or book.get("version") != 1:
        raise ValueError("Choose a supported set of beat edits.")
    layout = book.get("form")
    if (not isinstance(layout, list) or not 1 <= len(layout) <= 256
            or any(not isinstance(r, list) or len(r) != 2 or not isinstance(r[0], str)
                   or len(r[0]) > 256 or type(r[1]) is not int or not 1 <= r[1] <= 256 for r in layout)
            or sum(s[1] for s in layout) > 256):
        raise ValueError("Invalid song length for beat edits.")
    length = sum(s[1] for s in layout)
    moves = book.get("moves")
    if not isinstance(moves, list) or not 1 <= len(moves) <= LIMIT:
        raise ValueError("Invalid beat edit history.")
    batches = book.get("batches", [])
    if not isinstance(batches, list) or len(batches) > len(moves)//2:
        raise ValueError("Invalid edit groups.")
    last = 0
    for group in batches:
        if (not isinstance(group, list) or len(group) not in (3, 4)
                or not all(type(item) is int for item in group)
                or not last <= group[0] <= len(moves)-len(group)+1
                or not all(0 <= i < length for i in group[1:])):
            raise ValueError("Invalid edit group.")
        last = group[0]+len(group)-1
    for m in moves:
        expected = {"action", "lane", "windows", "amount"}
        if isinstance(m, dict) and m.get("action") == "chop":
            expected.add("slices")
        if not isinstance(m, dict) or set(m) != expected:
            raise ValueError("Invalid beat edit.")
        action, lane, value = m["action"], m["lane"], m["amount"]
        if (action not in _ACTIONS or lane not in commands.LANES+commands.VOICES+("rhythm", "all")
                or type(value) not in (int, float) or not -12 <= value <= 15
                or (action == "turn" and (lane not in ("melody", "counter")
                                          or type(value) is not int or value not in (-1, 0, 1)))
                or (action == "trade" and (lane != "melody" or type(value) is not int or value != 0))
                or (action == "level" and not -12 <= value <= 6)
                or (action == "width" and (type(value) is not int or value not in (-1, 0, 1)
                                           or lane not in ("melody", "chords", "counter", "all")))
                or (action == "echo" and (type(value) is not int or value not in (0, 1, 2, 3)
                                          or lane not in ("melody", "chords", "counter")))
                or (action == "filter" and (type(value) is not int or value not in (0, 2)
                                            or lane not in commands.LANES+("all",)))
                or (action in ("hit", "offhit") and (lane not in commands.VOICES or lane == "hand"
                                                       or type(value) is not int or not 1 <= value <= 15))
                or (action == "stop" and value != 4) or (action == "mute" and lane == "all")):
            raise ValueError("Invalid beat direction.")
        windows = m["windows"]
        if not isinstance(windows, list) or not 1 <= len(windows) <= length:
            raise ValueError("Invalid bar selection.")
        last = 0
        for w in windows:
            if (not isinstance(w, list) or len(w) != 2 or not all(type(v) is int for v in w)
                    or not last <= w[0] < w[1] <= length):
                raise ValueError("Bar selections must be in order and inside the song.")
            last = w[1]
        if action == "chop":
            from . import director_chops
            if not director_chops.valid(m):
                raise ValueError("Invalid instrument sample cut.")


def active(plan, sections):
    book = plan.get("directions")
    if book and not plan.get("_skip_directions") and (plan.get("_audition") or score.layout(sections) == book["form"]):
        return book["moves"]
    return ()


def _lane(target, lane, voice=None):
    if target == "all" or lane == target:
        return True
    if target == "rhythm":
        return lane == "bass" or lane == "drums" and voice == "kick"
    if lane != "drums" or voice is None:
        return False
    return (target == voice or target == "hat" and voice in _HATS or
            target == "hand" and voice in _HAND)


def _bars(m):
    return {i: i-start for start, end in m["windows"] for i in range(start, end)}


def _part_level(m, part, local):
    if m["action"] == "level" and _lane(m["lane"], part):
        return m["amount"]
    if m["action"] == "lift":
        if part == "drums":
            return 1.35 if local % 4 == 0 else 1.
        if part in ("bass", "melody"):
            return 1.2 if part == "melody" else .8
        if part == "counter" and local >= 4:
            return .6
    if m["action"] == "space" and part in ("chords", "counter", "melody"):
        return (-1.5 if part == "chords" else -2.6) if local % 4 != 3 else -.6
    return 0.


def _curve(moves, lane, count):
    values = [0.]*count
    for m in moves:
        for start, end in m["windows"]:
            for index in range(start, end):
                values[index] += _part_level(m, lane, index-start)
    return values


def ride(plan, sr, part, audio, *, consume):
    """Print rides once after automatic balance and before the master."""
    d = score.read(plan)
    book = plan.get("directions") or {}
    if any(m["action"] == "chop" and m["lane"] == part for m in book.get("moves", ())):
        from . import director_chops, engine
        moves = active(plan, engine.sections(plan))
        offset = int((plan.get("_audition") or {}).get("start", 0)//16)
        result = director_chops.apply(plan, moves, part, sr, audio, offset, consume=consume)
        if result is not audio:
            audio, consume = result, True
    automatic = part == "melody" and any(kind == "ring" for _, kind in d.get("handoffs", ()))
    if automatic or (part in ("melody", "chords", "counter") and
                     any(m["action"] == "echo" and m["lane"] == part for m in book.get("moves", ()))):
        from . import director_echo, engine
        sections = engine.sections(plan)
        moves = active(plan, sections)
        if moves or automatic:
            size = sum(n for _, n in book["form"]) if moves else len(d["parts"])
            levels = director_echo.curve(moves, part, size, plan=plan, sections=sections)
            offset = int((plan.get("_audition") or {}).get("start", 0)//16)
            result = director_echo.send(audio, sr, plan["bpm"], levels, moves, offset, consume=consume)
            if result is not audio:
                audio, consume = result, True
    if d.get("releases"):
        from . import director_releases
        result = director_releases.release(plan, sr, part, audio, consume=consume)
        if result is not audio:
            audio, consume = result, True
    if any(kind == "cut" for _, kind in d.get("handoffs", ())):
        from . import director_handoff
        result = director_handoff.release(plan, sr, part, audio, consume=consume)
        if result is not audio:
            audio, consume = result, True
    if not (plan.get("directions") or d.get("breaks")):
        return audio
    import numpy as np
    from . import director_breaks, engine

    form = engine.sections(plan)
    moves = active(plan, form)
    if not moves and not d.get("breaks"):
        return audio
    start = int(plan.get("_audition", {}).get("start", 0)//16)
    n = sum(r[1] for r in plan["directions"]["form"]) if moves else len(d["parts"])
    if part in ("melody", "chords", "counter") and any(m["action"] == "width" for m in moves):
        from . import director_width
        widths = director_width.curve(plan, moves, part, n)
        result = director_width.apply(audio, sr, plan["bpm"], widths, start, consume=consume)
        if result is not audio:
            audio, consume = result, True
    filters = director_breaks.curve(plan, moves, part, n, form)
    levels = _curve(moves, part, n)[start:]
    if not any(levels) and not any(filters):
        return audio
    frames = sr*240./plan["bpm"]
    ramp = max(1, round(sr*.012))
    out = audio if consume and audio.flags.writeable else audio.copy()
    if any(filters):
        director_breaks.print_filter(out, sr, filters, start, frames)
        if not any(levels):
            return out
    # Only allocate a short edge ramp, even on long stereo exports.
    last = None
    for i, db in enumerate(levels):
        a = round(i*frames)
        if a >= len(out):
            break
        b = len(out) if i == len(levels)-1 else min(len(out), round((i+1)*frames))
        gain = 10**(max(-18., min(9., db))/20.)
        if last is not None and last != gain:
            edge = min(a+ramp, b)
            out[a:edge] *= np.linspace(last, gain, edge-a, dtype=np.float32)[:, None]
            a = edge
        if gain != 1.:
            out[a:b] *= gain
        last = gain
    return out


def _cut(notes, result):
    # Keep finger assignments and line identities paired with the notes they describe.
    if len(result) < len(notes):
        for name in ("fingers", "roles"):
            if hasattr(notes, name):
                keep = {(n[0], n[2]) for n in result}
                setattr(notes, name, {k: v for k, v in getattr(notes, name).items() if k in keep})
    notes[:] = result


def _lock(out, selected):
    by_bar = {}
    for t, k, _ in out["drums"]:
        if k == "kick":
            i = drums._slot(t, k)[0]
            if i in selected:
                by_bar.setdefault(i, []).append(t)
    line = out["bass"]
    for index, n in enumerate(line):
        t, length, pitch, v, *tail = n
        i = int(max(0, t)//16)
        # Preserve long slides, overlapping ties and hand-played ghost accents.
        if not by_bar.get(i) or any(tail) or length < .5:
            continue
        target = max(16*i, min(by_bar[i], key=lambda k: abs(t-k)))
        if not .025 <= abs(t-target) <= 1.04:
            continue
        if index and line[index-1][0]+line[index-1][1] > target-.02:
            continue
        finish = min(t+length, line[index+1][0]-.08) if index+1 < len(line) else t+length
        if finish-target >= .4:
            line[index] = (target, finish-target, pitch, v, *tail)


def _kit(plan, m, out, sections, selected):
    op, target = m["action"], m["lane"]
    result = []
    hands = Counter()
    for hit in out["drums"]:
        t, v, vel = hit
        i, _, step = drums._slot(t, v)
        if v in _HAND:
            hands[v] += 1
        if i not in selected:
            result.append(hit)
            continue
        if op == "stop" and t >= i*16+12:
            continue
        if op == "space" and v in _HATS and step % 2 and selected[i] % 4 != 3:
            continue
        if _lane(target, "drums", v):
            if op == "mute":
                continue
            if op == "level" and target in commands.VOICES+("rhythm",):
                hit = (t, v, min(127, max(1, round(vel*10**(m["amount"]/20.)))))
            if op == "thin":
                if v in _HATS and (step % 4 or v in ("shaker", "openhat", "pedal")):
                    continue
                if v in _HAND and (step % 4 or vel < 52):
                    continue
                if v == "kick" and step % 4 and vel < 98:
                    continue
                if v not in _HATS | _HAND | {"kick", "crash"}:
                    continue
        result.append(hit)
    if op in ("hit", "offhit", "fill"):
        from . import arrangement
        masks = [parts for _, n, _, parts in sections for _ in range(n)]
        rests = arrangement.kit_rests(plan, sections)
        occupied = {(drums._slot(t, k)[0], k, round(t*2)) for t, k, _ in result}
        v = (hands.most_common(1)[0][0] if hands else "snare") if op == "fill" else target
        for i in selected:
            if "drums" not in masks[i] or rests and v in rests[i]:
                continue
            if op in ("hit", "offhit"):
                strength = {"kick": 105, "snare": 94, "clap": 91, "openhat": 68,
                            "cowbell": 66, "ride": 62, "cabasa": 62}.get(v, 71)
                offset = 2 if op == "offhit" else 0
                hits = [(4*j+offset, strength) for j in range(4) if m["amount"] & (1 << j)]
            else:
                hits = [(12, 70), (14, 53), (15, 78)]
            for step, strength in hits:
                t = i*16+step
                if (i, v, 2*t) not in occupied:
                    result.append((float(t), v, strength))
    out["drums"] = sorted(result, key=lambda n: n[0])


def _player(plan, lane, m, line, selected):
    op = m["action"]
    if not _lane(m["lane"], lane) or op not in ("space", "thin", "mute", "stop"):
        return
    if op == "space" and (lane not in ("counter", "melody") or lane in plan.get("edited_parts", ())
            or lane == "counter" and plan.get("vocal_hook")
            or lane == "melody" and any(plan.get(k) for k in ("songbook", "sketch", "instrument_clip"))):
        return
    result = []
    first = {}
    for n in line:
        t = n[0]
        i = int(max(0,t)//16)
        if i in selected:
            pos = t-i*16
            if op == "mute":
                continue
            if op == "space" and i not in getattr(line, "solos", ()):
                if selected[i] % 4 < (3 if lane == "counter" else 2):
                    continue
            if op == "thin":
                # Keep whole voicings and rolled chords, rather than every
                # other note of a chord. Preserve the first bass attack.
                entry = first.setdefault(i, pos)
                if pos > entry+1.1 and not (pos >= 8 > entry and pos < 9.1):
                    continue
            if op == "stop":
                room = 12-pos
                if room < .16:
                    continue
                if n[1] > room:
                    n = (n[0], room, n[2], n[3], *((None,) if len(n) > 4 else ()))
        result.append(n)
    _cut(line, result)


def perform(plan, out, sections, *, chart=()):
    for m in active(plan, sections):
        op = m["action"]
        if op in ("lift", "filter", "echo", "width", "chop") or op == "level" and m["lane"] in commands.LANES+("all",):
            continue
        if op in ("turn", "trade"):
            from . import director_variation
            director_variation.apply(plan, out, chart, m)
            continue
        selected = _bars(m)
        if op == "lock":
            _lock(out, selected)
            continue
        if op in ("fill", "hit", "offhit", "space", "stop") or m["lane"] not in commands.LANES[1:]:
            _kit(plan, m, out, sections, selected)
        for lane in commands.LANES[1:]:
            _player(plan, lane, m, out[lane], selected)
    return out


def _last_group(book):
    """Return the saved index and first changed bars for one undo."""
    moves = book["moves"]
    batches = book.get("batches")
    if batches and batches[-1][0]+len(batches[-1])-1 == len(moves):
        return batches[-1][0], batches[-1][1:]
    return len(moves)-1, [moves[-1]["windows"][0][0]]


def undo(plan, *, all_moves=False):
    result = plan.copy()
    book = result.pop("directions", {})
    if not all_moves and book.get("moves"):
        index, _ = _last_group(book)
        if index:
            rest = dict(book, moves=book["moves"][:index])
            groups = [g for g in rest.pop("batches", ()) if g[0] < index]
            if groups:
                rest["batches"] = groups
            result["directions"] = rest
    return result

def _pack(plan, sections, move):
    existing = plan.get("directions")
    if existing and not active(plan, sections):
        raise ValueError("The song length changed. Restore that form or clear the old directions first.")
    moves = list(existing["moves"]) if existing else []
    if len(moves) >= LIMIT:
        raise ValueError("This song holds 32 directions. Undo a move or save a copy before clearing.")
    book = dict(version=1, form=score.layout(sections), moves=moves+[move])
    if existing and existing.get("batches"):
        book["batches"] = existing["batches"]
    check(book)
    return dict(plan, directions=book)


def _preview_target(plan, first, last):
    """Use the nearest existing four-bar preview containing the change, if any."""
    from . import compare
    for name, (step, (_, size, *_)) in compare.passages(plan).items():
        if step//16 <= first < step//16+size:
            return name
    return "full"


def audition(plan, request, *, sr=24000, samples=None, progress=None, cancel=None):
    """Before, a short pause, then the same passage with the proposed change."""
    import numpy as np
    from . import compare
    result, info = propose(plan, request)
    added = (result.get("directions") or {}).get("moves", ())[len((plan.get("directions") or {}).get("moves", ())):]
    width_only = bool(added) and all(m["action"] == "width" for m in added)
    chops_only = bool(added) and all(m["action"] == "chop" for m in added)
    changed = False
    points = info.get("auditions") or [info["first"]]
    blocks = []
    pause = np.zeros((round(sr*.44), 2), dtype=np.float32)
    for i, bar in enumerate(points):
        if cancel and cancel():
            raise InterruptedError

        def report(message, fraction):
            if progress:
                progress(message, (i+fraction)/len(points))

        pair = compare.render([plan, result], bar, sr, samples=samples,
                              progress=report, cancel=cancel)
        if (width_only or chops_only) and not changed:
            changed = not np.array_equal(pair[0], pair[1])
        for clip in pair:
            fade = min(round(.012*sr), len(clip)//2)
            ramp = np.linspace(0., 1., fade, dtype=np.float32)[:, None]
            clip[:fade] *= ramp
            clip[-fade:] *= ramp[::-1]
        if blocks:
            blocks.extend((pause, pause))
        blocks.extend((pair[0], pause, pair[1]))
    if chops_only and not changed:
        raise ValueError("No clear sample cut in this preview. Choose another instrument or phrase.")
    if width_only and not changed:
        raise ValueError("No stereo change in this preview. Mono parts stay mono. Try another instrument or section.")
    return np.concatenate(blocks)


def _audible(plan, part):
    from . import engine
    return part not in engine.mix_mutes(plan) and (plan.get("gains") or {}).get(part, 1.) > 0


def _conflicts(left, right):
    """Do not guess which direction wins when two requests share bars."""
    if _bars(left).keys().isdisjoint(_bars(right)):
        return False
    actions = {left["action"], right["action"]}
    if actions == {"space", "lift"}:
        return True
    if actions == {"width"} and (left["lane"] == right["lane"] or "all" in (left["lane"], right["lane"])):
        return left["amount"] != right["amount"]
    if "chop" in actions and len(actions) == 2:
        from . import director_chops
        cut, other = (left, right) if left["action"] == "chop" else (right, left)
        return other["action"] == "stop" or director_chops.changes_attacks(other, cut["lane"])
    if left["lane"] != right["lane"]:
        return False
    if "mute" in actions and actions.intersection(("hit", "offhit")):
        return True
    if actions in ({"echo"}, {"filter"}, {"chop"}):
        return left["amount"] != right["amount"]
    if actions == {"level"}:
        return left["amount"] * right["amount"] < 0
    return actions in ({"mute", "level"}, {"mute", "thin"}, {"mute", "echo"}, {"mute", "width"})


def propose(plan, request):
    """Dry run the exact direction without playing audio or changing the user's song."""
    from . import engine
    sections = engine.sections(plan)
    text = commands._normalize(request)
    parts = commands.clauses(text)
    if len(parts) == 1:
        return _single(plan, sections, parts[0])
    # All changes are provisional until every one has passed the editor's
    # checks. Each step sees the previous one, including its gain limits.
    result = plan
    positions = []
    edits = []
    for index, part in enumerate(parts, 1):
        try:
            move = commands.parse(plan, sections, part)
            # "The verses are too busy, make room for vocals" describes
            # one pass. A second space ride would lower the lead twice.
            if move["action"] in ("space", "lift", "thin", "width") and move in edits:
                continue
            if any(_conflicts(prev, move) for prev in edits):
                raise ValueError("Those edits conflict in the same bars. Give each one a different section.")
            result, info = _propose_move(result, sections, move)
        except ValueError as exc:
            raise ValueError(f"Edit {index} · {exc} Nothing applied.") from exc
        positions.append(info["first"])
        edits.append(move)
    if len(edits) == 1:
        return result, info
    book = result["directions"]
    first = len(book["moves"])-len(edits)
    book["batches"] = [*book.get("batches", ()), [first, *positions]]
    check(book)
    return result, _batch_info(plan, book["moves"][first:], positions)


def _batch_info(plan, moves, positions, *, undo=False):
    from . import compare
    chosen = []
    end = -1
    for bar in sorted(positions):
        if bar >= end:
            start, (_, width, *_) = compare._region_at(plan, bar)
            end = start//16+width
            chosen.append(bar)
    first = chosen[0]
    title = ("Undo together" if undo else "Apply together")+" · "+str(len(moves))+" edits"
    detail = " / ".join(commands.label(m) for m in moves)
    if len(chosen) > 1:
        points = ", ".join(str(i+1) for i in chosen)
        detail += f". Compare changes at bars {points}. Each phrase plays twice."
    return dict(label=title, detail=detail, first=first, part=_preview_target(plan, first, first),
                auditions=chosen)


def _single(plan, sections, text):
    if text in ("undo", "undo direction", "undo last direction", "reset", "clear directions"):
        if not plan.get("directions"):
            raise ValueError("No directions to undo.")
        old = plan["directions"]["moves"][-1]
        reset = text in ("reset", "clear directions")
        target = undo(plan, all_moves=reset)
        first, positions = _last_group(plan["directions"])
        if not reset and len(positions) > 1:
            return target, _batch_info(plan, plan["directions"]["moves"][first:], positions, undo=True)
        label = "Clear all directions" if reset else "Undo · "+commands.label(old)
        a, b = old["windows"][0]
        if old["action"] == "chop":
            from . import director_chops
            before = director_chops.curve(active(plan, sections), old["lane"])
            after = director_chops.curve(active(target, sections), old["lane"])
            changed = [i for i in before.keys() | after.keys() if before.get(i) != after.get(i)]
            if changed:
                a = min(changed)
                b = a+1
        return target, dict(label=label, detail="Keep the original notes and your other editor changes.",
                            first=a, part=_preview_target(plan, a, b))
    return _propose_move(plan, sections, commands.parse(plan, sections, text))


def _propose_move(plan, sections, move):
    from . import engine
    if move["action"] == "chop":
        from . import director_chops
        lane = move["lane"]
        if not _audible(plan, lane):
            raise ValueError("Unmute the instrument to hear a sample cut.")
        old, _ = engine.arrange(plan)
        saved, bars = director_chops.write(plan, sections, old, active(plan, sections), move)
        target = _pack(plan, sections, saved)
        first, count = bars[0], len(bars)
        why = ("Restores the original rhythm.", "Two quick cuts repeat the attack.",
               "One repeat drops in pitch.", "The attack moves forward and back.")[move["amount"]]
        detail = f"{why} Changes {count} bar{'s' if count != 1 else ''}, starting at bar {first+1}."
        return target, dict(label=commands.label(saved), first=first, detail=detail,
                            part=_preview_target(plan, first, bars[-1]))
    target = _pack(plan, sections, move)
    old, size = engine.arrange(plan)
    after = old if move["action"] == "width" else engine.arrange(target)[0]
    touched = set()
    delta = set()
    for lane in commands.LANES:
        if not _audible(plan, lane):
            continue
        def onset(n):
            return drums._slot(*n[:2])[0] if lane == "drums" else int(max(0, n[0])//16)

        changes = set(map(tuple, old[lane])) ^ set(map(tuple, after[lane]))
        if changes:
            delta.update(onset(n) for n in changes)
            touched.add(lane)
        if move["action"] in ("filter", "echo", "width"):
            if move["action"] == "width":
                from . import director_width
                first_curve = director_width.curve(plan, active(plan, sections), lane, size)
                next_curve = director_width.curve(target, active(target, sections), lane, size)
                relevant = {min(size-1, onset(note)) for note in old[lane]}
            elif move["action"] == "filter":
                from . import director_breaks
                first_curve = director_breaks.curve(plan, active(plan, sections), lane, size, sections)
                next_curve = director_breaks.curve(target, active(target, sections), lane, size, sections)
                relevant = {min(size-1, onset(note)) for note in old[lane]}
            else:
                from . import director_echo
                first_curve = director_echo.curve(active(plan, sections), lane, size, plan=plan, sections=sections)
                next_curve = director_echo.curve(active(target, sections), lane, size, plan=target, sections=sections)
                relevant = {min(size-1, onset(note)) for note in old[lane]
                            if note[0] % 16 < 16-(3 if move["amount"] == 2 else 2)}
            changed = {i for i in relevant if first_curve[i] != next_curve[i]}
            if changed:
                delta.update(changed)
                touched.add(lane)
        levels = _curve([move], lane, size)
        for n in old[lane]:
            i = min(size-1, onset(n))
            if levels[i]:
                delta.add(i)
                touched.add(lane)
        if touched and levels and any(levels):
            curve = _curve(target["directions"]["moves"], lane, size)
            if min(curve) < -18 or max(curve) > 9:
                raise ValueError("That stacks too much gain. Use the mixer or undo a previous level move.")
    if not touched:
        if move["action"] == "width":
            raise ValueError("No width change for these bars. Choose a playing instrument with a different width. "
                             "Vocals, recorded clips and edited parts stay unchanged.")
        if move["action"] == "turn":
            raise ValueError("No free phrase ending fits this chord and register. Try a different hook or range.")
        if move["action"] == "trade":
            raise ValueError("Choose a hook with two different, audible players and a gap for the reply.")
        if move["action"] == "lock":
            raise ValueError("No close bass hits need moving. I left the wider syncopations and slides alone.")
        raise ValueError("Nothing would change in those bars. Check which parts are playing or pick another section.")
    if move["action"] in ("mute", "space", "thin"):
        def sounding(events):
            return {min(size-1, drums._slot(*n[:2])[0] if k == "drums" else int(max(0, n[0])//16))
                    for k in commands.LANES if _audible(plan, k) for n in events[k]}
        lost = sounding(old) - sounding(after)
        if lost and move["action"] in ("space", "thin"):
            raise ValueError(f"That would empty bar {min(lost)+1}. Try lowering one part instead.")
        if not sounding(after):
            raise ValueError("This would silence the entire take. Leave a player in the mix.")
    first = min(delta)
    order = ", ".join(("replies" if k == "counter" else k) for k in commands.LANES if k in touched)
    count = len(delta)
    detail = f"Changes {order} in {count} bar{'s' if count != 1 else ''}."
    if move["action"] == "width":
        detail += " Only existing stereo detail moves. Mono, bass and drums stay unchanged."
    if move["action"] == "turn":
        detail += " The rhythm stays put. A phrase ends on a different note from its chord."
    elif move["action"] == "trade":
        detail += " The reply takes the end of a line. The two players share the same rhythm."
    if move["action"] == "echo" and move["amount"]:
        detail += {1: " A short eighth-note reply.",
                   2: " Dotted eighth-note echoes duck under the player and stop at the bar line.",
                   3: " Three fading eighths come through in the gaps and stop at the bar line."}[move["amount"]]
    if move["action"] == "offhit":
        detail += " The & lands between beats and follows the kit swing."
    if move["action"] == "filter" and move["amount"]:
        detail += " Softens the top end, then opens up over the last beat."
    if move["action"] == "level" and move["lane"] in commands.VOICES+("rhythm",):
        detail += " Drum hits use velocity, so the level is approximate."
    if move["action"] == "mute" and lost:
        detail += f" No new notes in bar {min(lost)+1}" + (f" and {len(lost)-1} more." if len(lost)>1 else ".")
    return target, dict(label=commands.label(move), detail=detail, first=first,
                        part=_preview_target(plan, first, max(delta)))


def apply(plan, request):
    return propose(plan, request)[0]


def inspect(plan, *, arranged=None):
    """Propose edits from this particular played score. Never apply a suggestion here."""
    from . import engine
    sections = engine.sections(plan)
    saved = (plan.get("directions") or {}).get("moves", ())
    enabled = active(plan, sections)
    history = [commands.label(m) for m in saved]
    for group in reversed((plan.get("directions") or {}).get("batches", ())):
        first, end = group[0], group[0]+len(group)-1
        history[first:end] = [" / ".join(history[first:end])]
    result = dict(history=history, paused=bool(saved and not enabled),
                  suggestions=[], observations=[])
    if result["paused"]:
        result["observations"].append("The form changed. Old edits are paused until you restore it or clear them.")
        return result
    output, bars = arranged if arranged is not None else engine.arrange(plan)
    table = [Counter() for _ in range(bars)]
    kicks = [[] for _ in table]
    for key in commands.LANES:
        if not _audible(plan, key):
            continue
        for n in output[key]:
            i = min(bars-1, drums._slot(*n[:2])[0] if key == "drums" else int(max(0, n[0])//16))
            table[i][key] += 1
            if key == "drums":
                if n[1] in _HATS:
                    table[i]["hat"] += 1
                if n[1] == "kick":
                    kicks[i].append(n[0])
    pos, verses, hooks = 0, [], []
    for role, size, *_ in sections:
        if role == "Verse":
            verses.append((pos, pos+size))
        if role == "Hook":
            hooks.append((pos, pos+size))
        pos += size
    def offer(request, why):
        m = commands.parse(plan, sections, request)
        if m not in saved:
            result["suggestions"].append(dict(request=request, reason=why, label=commands.label(m)))
    def visits(rows, keys):
        return sum(row[k] for row in rows for k in keys)
    lines = result["observations"]
    if _audible(plan, "melody") and len(saved) < LIMIT and bars <= 256:
        from . import director_echo
        if echo := director_echo.opening(plan, sections, output, saved):
            offer(*echo)
    if verses:
        start, end = max(verses, key=lambda w: visits(table[slice(*w)], ("melody","counter"))/(w[1]-w[0]))
        sec = table[start:end]
        played = sum(bool(row["melody"]+row["counter"]) for row in sec)
        lines.append(f"Verse {verses.index((start,end))+1} · Lead or reply plays in {played} of {len(sec)} bars.")
        if played >= max(2, len(sec)*.36) and all(
                any(r[k] for k in ("chords", "bass", "drums")) or not r for r in sec):
            offer(f"Leave room in verse {verses.index((start,end))+1}", "Save the ends of lines for an answer.")
    if hooks:
        start, end = hooks[-1]
        previous = table[max(0, start-4):start]
        if previous and any(r["drums"]+r["bass"] for r in previous):
            t = 16*start
            if any(t-4 <= n[0] < t-.08 for k in commands.LANES if _audible(plan, k) for n in output[k]):
                offer("A break before the last hook", f"Make the return at bar {start+1} easier to hear.")
        if any(r["drums"]+r["melody"]+r["bass"] for r in table[start:end]):
            offer("Lift the last hook", "A little more weight on the downbeats and melody.")
    feet = [t for hits in kicks for t in hits]
    bass = output["bass"] if _audible(plan, "bass") else []
    if feet and bass:
        joined = sum(any(abs(t-n[0]) <= .16 for t in kicks[min(bars-1, int(max(0,n[0])//16))]) for n in bass)
        lines.append(f"{joined} of {len(bass)} bass attacks land with the kick.")
        trial = dict(drums=output["drums"], bass=list(bass))
        _lock(trial, range(bars))
        count = sum(a != b for a,b in zip(trial["bass"], bass))
        if count and "bass" not in plan.get("edited_parts", ()):
            offer("Lock bass to kick", f"Move {count} nearby bass attacks onto the kick. Leave slides alone.")
    if bars:
        i = max(range(bars), key=lambda b: table[b]["hat"])
        if table[i]["hat"] >= 8:
            start, end = (i//4)*4+1, min(bars, (i//4+1)*4)
            offer(f"Thin hats in bars {start}-{end}", f"Bar {i+1} has {table[i]['hat']} cymbal or shaker hits.")
        if not result["suggestions"]:
            for lane in ("counter", "chords", "melody", "drums", "bass"):
                if any(row[lane] for row in table):
                    offer(f"Lower {lane} 2 dB", "Compare the balance while the other parts keep playing.")
                    break
    result["suggestions"] = result["suggestions"][:4]
    if bars <= 256:
        from . import compare
        chunks = compare.runs(sections)
        result["map"] = dict(
            levels=[[min(15, bar[lane]) for lane in commands.LANES] for bar in table],
            phrases=[[title, start//16] for title, (start, _) in chunks.items()],
            short={str(start//16): section[1] for start, section in chunks.values() if section[1] < 4})
    return result
