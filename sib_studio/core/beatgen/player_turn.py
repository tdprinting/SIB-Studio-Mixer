"""Two hands behind the written call. Work on the performed score only."""
from __future__ import annotations

from . import drums, guitar, registers, song_bed


def _restore(plan, bars, chart, rows, solos, swing):
    """A requested answer can lose every entrance to the open-hook treatment."""
    from . import director_band as band
    cfg = plan["design"]
    if (not cfg.get("manual_answer") or cfg.get("reply_seed") or not plan.get("counter")
            or plan.get("take") == "Space" or {"melody", "counter"}.intersection(plan.get("edited_parts", ()))
            or any(line and row[4] for line, row in zip(bars["counter"], rows))):
        return
    source = band._by_bar(plan["counter"], plan["loop_bars"])
    bounds = registers.lead_bounds(plan["sounds"]["counter"])
    for i, (bar, chord, parts) in enumerate(chart):
        if (bar.role != "Hook" or bar.i % 4 != 3 or i in solos or not rows[i][4]
                or "counter" not in parts or not chord or bars["counter"][i]):
            continue
        # Use an actual note from the saved answering part. A quiet breath
        # on either side matters more than hearing it on every fourth bar.
        cut = min(bar.cut, rows[i][-1])
        call = bars["melody"][i] if rows[i][3] else ()
        occupied = [(drums.apply_swing(t-16*i, swing), d) for t, d, *_ in call]
        for t, d, key, v in band._pick(source, bar.i, len(source), chord, *bounds):
            for s in (t, 6, 10, 4):
                step = drums.apply_swing(s, swing)
                end = min([cut]+[a for a, _ in occupied if a > step])
                room = end-step-.55
                if (room >= 2.5 and d >= 1. and
                        all(step < a or step >= a+length+.55 for a, length in occupied)):
                    bars["counter"][i].append((16*i+s, round(min(room, d), 3), key, v))
                    break
            if bars["counter"][i]:
                break


def _touch(line, origin, cut, chord, swing, picked, replies):
    """Join a picked climb, soften repeated piano hammers. Keep the written tune."""
    result = []
    for j, (t, d, m, v) in enumerate(line):
        start = drums.apply_swing(t-origin, swing)
        next_at = drums.apply_swing(line[j+1][0]-origin, swing) if j+1 < len(line) else cut
        room = min(cut, next_at)-start
        echo = j > 0 and m == line[j-1][2]
        repeat = j+1 < len(line) and m == line[j+1][2]
        if echo:
            v -= min(9, v//9)
        elif j and m > line[j-1][2] and not repeat:
            v += 4
        if m % 12 in chord and room > 1.:
            if repeat:
                d = min(d, room-.38)
            elif d >= 2.3:
                # Let a chord tone bridge the pick strokes. A long written
                # rest is still a rest, even on an electric guitar.
                reach = (2.35 if picked else 1.4) if room-d < 6 else .7
                stop = min((drums.apply_swing(u-origin, swing)-start for u, *_ in replies
                            if u > t), default=room)
                d = min(room-.15, max(d, min(stop-.35, d+reach)))
        result.append((t, round(d, 3), m, min(127, v)))
    return result


def _steps(band, bar, cut, front, model, space):
    """Leave openings on the actual call, then answer in the saved rhythm."""
    verse = bar.role == "Verse"
    bridge = bar.role in ("Bridge", "Outro")
    turn = bar.i % 4 == 3
    steps = band["cells"][bar.i % 2][1:]
    if verse and not front and model and bar.i % 4 < 2:
        # Echo the shape of the hook in a lower register behind the vocal.
        steps = sorted({*(round(n[0]) for n in model if 2 <= n[0] <= 12),
                        *[s for s in steps if s >= 8]})
    if turn or bar.last and bar.next_hook:
        cut = min(cut, 12)
    if bridge:
        # Let the lead speak first, then shift the answering figure.
        steps = [s+1 for s in steps if s >= 4]
    room = []
    for s in steps:
        if s+.9 >= cut or any(abs(s-t) < 1.45 for t, _, _ in front):
            continue
        if not room or s-room[-1] >= 2:
            room.append(s)
    limit = (2 if space else 3) if verse else (2 if bridge or turn else 4)
    if band["kind"] in ("answer", "float") or (space and bar.role == "Hook"):
        limit = min(limit, 3)
    if bar.guides and front:
        limit = min(limit, 2)
    if len(room) > limit:
        if verse or turn:
            room = room[:limit]
        elif limit == 2:
            room = [room[0], room[-1]]
        else:
            # Let the second half land after a small hole in the first.
            room = room[:2]+room[1-limit:-1]
    return room


def _line(band, bar, chord, bass, front, model, previous, cut, space, swing):
    """Hold a root or inversion while a single upper voice turns around it."""
    origin = 16*bar.absolute
    center = band["register"]
    root = bar.root_pc
    steps = _steps(band, bar, cut, front, model, space)
    low = max((m for a, b, m in bass if a < 2), default=31)
    keys = [m for m in range(max(43, low+7), 73) if m % 12 in chord]
    if not keys or cut < 1.3:
        return [], None
    picked = band["kind"] == "cut"
    # On a return, let the bass and the pick have beat one. The thumb
    # lands on the next eighth, sometimes together with the upper voice.
    entry = 0
    if (steps and steps[0] >= 2 and cut > 5 and bar.i % 4 == 2
            and any(a < .5 and b >= 2 for a, b, _ in bass)
            and any(a < .5 for a, b, _ in front)
            and all(abs(a-2) >= 1.45 for a, b, _ in front)):
        entry = 2
    elif (steps and not front and bar.role == "Hook" and bar.i % 4 == band["touch"]
          and (bar.final_hook or steps[0] <= 3)):
        steps[0] = 0
    roll = band["kind"] == "roll"
    verse = bar.role == "Verse"
    floating = bar.role in ("Bridge", "Outro")
    open_bar = bar.role == "Intro" or floating
    target = center-(6 if bass else 10) - 2*floating
    guide = set(bar.guides)
    last_low, last_high = previous or (None, None)

    def clear(key, start, end):
        # A ninth in the chord is welcome. A minor ninth or a doubled
        # hammer underneath a moving lead is much more intrusive.
        return (all(abs(key-m) not in (0, 1, 13) or a >= end or b <= start for a, b, m in front)
                and all(key-m >= 6 or a >= end or b <= start for a, b, m in bass))

    attack = drums.apply_swing(entry, swing)
    options = [m for m in keys if clear(m, attack, min(attack+3, cut))]
    if not options:
        return [], None

    def bass_cost(m):
        motion = abs(m-last_low) if last_low is not None else 0
        return (abs(m-target) + .45*motion + max(0, motion-7)
                + 7*(not bass and m % 12 != root)
                + 2*(bool(bass) and m % 12 == root)
                + 4*any(a < 1 and (m-p) % 12 == 0 for a, b, p in front))

    anchor = min(options, key=bass_cost)
    guide.discard(anchor % 12)
    if guide and not steps:
        # A change of color must still be heard under a busy lead.
        steps = [next((s for s in (2, 6, 4, 8) if s+1 < cut and
                       all(abs(s-t) >= 1.45 for t, *_ in front)), 0)]
    level = 77 - 3*(bar.i % 2) - 4*bool(front) - 4*verse - 6*floating
    crest = steps[1] if len(steps) > 1 else 6
    pedal = (7.1 if open_bar else 5.3 if roll else 2.1 if verse else 4.2)
    left = attack+1.8 if picked else min(13.4, max(attack+4.2, crest+pedal))
    # A high slide late in the bar only needs an early release.
    # Both hands can keep their opening register.
    left = min([left, cut-.16]+[a-.16 for a, b, m in bass if a > attack and anchor-m < 6]
               + [a-.16 for a, b, m in front if a > attack and abs(anchor-m) in (0, 1, 13)])
    notes = [(origin+entry, round(left-attack, 3), anchor, level+2*bool(entry))]
    right = [m for m in keys if m-anchor >= (6 if anchor < 51 else 3) and m-anchor != 13]
    # Keep a recognizable direction over both measures. A turn or an
    # inverted answer lands on a different upper chord tone.
    shape = (0, 4, 8, 3) if roll else (0, 5, 2, -2)
    reverse = (bar.i % 2 and not roll) or floating or (roll and bar.i % 4 == 3)
    sign = -band["turn"] if reverse else band["turn"]
    pivot = center+4+(2 if open_bar else 0)-2*verse
    if sign < 0:
        pivot += 3
    echoed = {round(t): key-12 for t, _, key, _ in model} if verse and not front else {}
    prior = None
    for j, s in enumerate(steps):
        at = drums.apply_swing(s, swing)
        following = drums.apply_swing(steps[j+1], swing) if j+1 < len(steps) else cut
        span = following-at
        if cut-at < .8 or span < .5:
            continue
        if picked:
            gate = min(1.6, .72*span)
        else:
            overlap = 2.15 if roll or open_bar else 1.35
            gate = min(7.8, span+overlap)
            if j == len(steps)-1:
                gate = min(gate, 3.8 if verse or bar.i % 4 == 3 else 6.2)
        end = min(cut-.18, at+gate)
        possible = [m for m in right if m != prior and clear(m, at, end)]
        if not possible:
            continue
        aim = echoed.get(s, pivot+sign*shape[j])
        prev = prior if prior is not None else last_high

        def cost(m):
            move = abs(m-prev) if prev is not None else 0
            return (abs(m-aim) + .28*move + 2.4*max(0, move-7)
                    + 5*(m % 12 == anchor % 12) - 28*(m % 12 in guide)
                    + 4*any(a < end and b > at and abs(p-m) in (2, 11) for a, b, p in front)
                    + 3*any(a < end and b > at and p <= m+2 for a, b, p in front))

        key = min(possible, key=cost)
        guide.discard(key % 12)
        if prior is not None:
            # Hold a consonant finger under the next one, releasing before
            # a close second. Lift earlier notes to keep two hands distinct.
            for idx in range(max(1, len(notes)-2), len(notes)):
                t, d, m, v = notes[idx]
                if idx < len(notes)-1 or abs(m-key) in (0, 1, 2, 13):
                    gap = at-drums.apply_swing(t-origin, swing)-.16
                    notes[idx] = (t, min(d, round(gap, 3)), m, v)
        # An unstressed pickup, a singing apex and a lighter resolution.
        stress = (0, 6, -3, -9) if sign > 0 else (5, -6, 1, -8)
        velocity = level+stress[j]-5*(span < 3)+3*(not front)-5*(s == entry)
        notes.append((origin+s, round(end-at, 3), key, velocity))
        prior = key
    if guide:
        return [], None
    return notes, (anchor, prior)


def play(plan, output, chart, rows):
    """Called only for the versioned automatic keyboard arrangement."""
    from . import director_band as band
    cfg = plan["design"]
    if (cfg.get("player_edits") or cfg.get("section_parts") or cfg.get("omit_parts")
            or cfg.get("manual_comp") or cfg.get("chord_request")):
        return
    edited = plan.get("edited_parts", ())
    swing = drums.swing_for(plan)
    voices = {k: band._by_bar(output[k], len(chart)) for k in ("chords", "melody", "counter", "bass")}
    solos = set(getattr(output["melody"], "solos", ())) | set(getattr(output["counter"], "solos", ()))
    source = band._by_bar(plan["melody"], plan["loop_bars"])
    sound = plan["sounds"]["melody"]
    bounds = registers.lead_bounds(sound)
    picked = sound in guitar.SOUNDS
    # The short-note theme writer caps all its attacks at 4.7 steps.
    # Also leave an intentionally clipped automatic tune alone.
    expressive = ((picked or sound in song_bed._PIANO) and "melody" not in edited
                  and max(d for _, d, *_ in plan["melody"]) > 4.75)
    space = plan["director"]["mode"] == "space"
    comp = None
    if plan["director"]["band"].get("comping") == 1:
        from . import keys_player
        comp = keys_player.prepare(plan, chart, rows, source, swing)
    _restore(plan, voices, chart, rows, solos, swing)
    previous = None
    for i, (bar, chord, parts) in enumerate(chart):
        cut = min(bar.cut, rows[i][-1])
        if (i in solos or "chords" not in parts or not bar.has_chords or not chord or cut < 2 or not rows[i][2]
                or bar.role == "Pre-Hook" or bar.role == "Outro" and bar.last):
            previous = None
            continue
        if bar.i == 0:
            previous = None
        bass = []
        if rows[i][1] or "bass" in edited:
            for t, d, m, *_ in voices["bass"][i]:
                a = drums.apply_swing(t-16*i, swing)
                bass.append((a, a+d, m))
        if "melody" not in edited and not bar.guides:
            low = max((m for a, b, m in bass), default=29)
            intro = band._lead_in(plan, bar, parts, source, chord, bounds, low)
            if intro:
                voices["melody"][i] = intro
        if expressive:
            replies = voices["counter"][i] if rows[i][4] or "counter" in edited else ()
            voices["melody"][i] = _touch(voices["melody"][i], 16*i, cut, chord, swing, picked, replies)
        front = []
        for key, lane in (("melody", 3), ("counter", 4)):
            if rows[i][lane] or key in edited:
                for t, d, m, _ in voices[key][i]:
                    a = drums.apply_swing(t-16*i, swing)
                    if a < cut:
                        front.append((a, min(a+d, cut), m))
        model = band._pick(source, bar.i, plan["loop_bars"], chord, *bounds)
        phrase = comp(bar, chord, bass, front, previous, cut) if comp else None
        chosen, previous = phrase or _line(plan["director"]["band"], bar, chord, bass, front,
                                          model, previous, cut, space, swing)
        if chosen:
            voices["chords"][i] = chosen
    for key in ("chords", "melody", "counter"):
        if key not in edited:
            output[key][:] = [n for line in voices[key] for n in line]
