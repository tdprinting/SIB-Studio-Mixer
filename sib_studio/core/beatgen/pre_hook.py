"""Play a rising variation of the next hook, then give its first note space."""
from __future__ import annotations

from functools import lru_cache

from . import drums, registers, singing, verse_theme, voices


def _automatic(plan):
    design = plan.get("design") or {}
    return (design.get("cadence_palette") == 1
            and not plan.get("fixed_harmony") and not plan.get("custom_sections")
            and "chords" not in plan.get("edited_parts", ())
            and (plan["scale"] in ("major", "minor") or design.get("modal_turns") == 1))


def _varies(plan, size, visit):
    # The first four bars of a modal rap or R&B lift already have their
    # own turnaround. Only a longer build or another visit needs an answer.
    return size >= 4 and (plan["scale"] in ("major", "minor") or plan["style"] == "country"
                          or size > 4 or visit > 0)


def can_change(plan):
    """Check the whole form once for the menu and when selecting defaults."""
    if not _automatic(plan):
        return False
    from .engine import sections
    form = sections(plan)
    visit = 0
    for (role, n, _, parts), after in zip(form, form[1:]):
        if role == "Pre-Hook":
            if "chords" in parts and after[0] == "Hook" and _varies(plan, n, visit):
                return True
            visit += 1
    return False


def changing(plan, bar):
    """Playback already has the visit and its players, including the next bass cue."""
    from . import songcraft
    return (bar.role == "Pre-Hook" and bar.next_hook and bar.has_chords
            and (plan.get("design") or {}).get("pre_hook_changes") == 1
            and plan.get("density") != "original" and _automatic(plan) and songcraft.supported(plan)
            and _varies(plan, bar.size, bar.visit))


@lru_cache(maxsize=512)
def _changes(minor, band, home, seed, visit):
    """Work backwards from the hook's first bass note in four-bar phrases."""
    back = 6 if minor else 4
    if band == "train":
        # A rolling banjo can keep its drone over all three grips.
        calls = ((3, 0), (3, 3), (0, 3), (0, 0), (back, 0), (back, 3))
        endings = ((3, back), (back, back), (0, back), (0, 3), (3, 0), (back, 0))
    else:
        # Keep a pedal in the first half of a spaced-out beat. A shuffle
        # or soul band can move in fourths under the same melodic pickup.
        if band in ("float", "late", "trap"):
            calls = ((5, 5), (3, 3), (0, 0), (5, 3), (3, 5), (0, 3))
        elif band in ("shuffle", "rnb", "swing", "brushes"):
            calls = (((3, 6), (2, 5), (0, 3), (5, 2), (3, 5), (5, 6)) if minor else
                     ((1, 4), (2, 5), (5, 1), (0, 5), (3, 2), (1, 2)))
        else:
            calls = (((3, 5), (5, 6), (2, 6), (5, 2), (3, 0), (3, 3)) if minor else
                     ((1, 2), (5, 2), (5, 3), (3, 0), (1, 3), (3, 3)))
        endings = (((5, 6), (3, 4), (3, 6), (6, 4), (5, 4), (6, 3), (2, 5),
                    (4, 0), (3, 0), (6, 2)) if minor else
                   ((1, 4), (3, 4), (5, 4), (1, 3), (4, 3), (2, 5), (5, 1),
                    (4, 0), (3, 0), (5, 2)))
        if band in ("radio", "highway", "porch", "trap", "float"):
            endings += ((back, back), (3, 3))
    # A dominant, plagal or stepwise arrival is useful even for a chorus
    # starting away from the tonic. Don't park on that chord ahead of time.
    closes = [pair for pair in endings if (pair[1]-home) % 7 in (3, 4, 6)]
    if len(closes) < 2:
        closes = [pair for pair in endings if pair[1] != home]
    cadence = closes[(seed//17 + visit) % len(closes)]
    leads = [pair for pair in calls if pair != cadence and pair[1] != cadence[0]]
    call = leads[(seed//5 + visit) % len(leads)]
    return _extend(call + cadence, calls, seed, visit)


@lru_cache(maxsize=512)
def _modal(scale, band, home, seed, visit):
    """Resolve the characteristic chord into the hook, wherever it starts."""
    from . import chord_palette, country
    color, away, extra = country.MODAL_GRIPS[scale]
    centers = (0, color, away) if band == "train" else (0, color, away, *extra)
    calls = [(a, b) for a in centers for b in centers if a != b]
    if band == "train":
        turns = [(a, b, c, d) for a,b in calls for c,d in calls
                 if (a, b) != (c, d) and color in (a, b, c, d)]
    else:
        turns = list(chord_palette.MODAL_TURNS[scale])
        # If the chorus starts *on* the modal color (e.g. V in harmonic
        # minor), resolve home in the last bar before leaning back into it.
        turns.extend(((away, color, away, 0), (color, color, away, 0),
                      (away, 0, color, 0), (0, away, color, 0)))
    choices = [row for row in turns if row[-1] != home and row[0] != home]
    phrase = choices[(seed//17 + visit) % len(choices)]
    return _extend(phrase, calls, seed, visit)


def _extend(phrase, calls, seed, visit):
    # A longer build stretches a pair across four bars, then moves twice
    # as fast at the close. Extending the section keeps its ending intact.
    pairs = tuple(dict.fromkeys(pair for a,b in calls if a != b for pair in ((a,b), (b,a))))
    for i in range(3):
        # In a twelve- or sixteen-bar build, anticipate the second change
        # in the middle phrase. Avoid looping the same two pedals verbatim.
        earlier = {phrase[j:j+4] for j in range(0, len(phrase), 4)}
        choices = []
        for a,b in pairs:
            block = (a, b, a, b) if i == 1 else (a, a, b, b)
            if b != phrase[0] and block not in earlier:
                choices.append(block)
        phrase = choices[(seed//11 + visit + i) % len(choices)] + phrase
    return phrase


def degree(plan, bar):
    """Use the same chord in the chart, the band and the bassist's approach."""
    from . import songcraft
    band = "rnb" if plan["style"] == "rnb" else songcraft.profile(plan)
    args = band, plan["progression"][0], plan["arrangement_seed"], bar.visit
    if plan["scale"] in ("major", "minor"):
        path = _changes(plan["scale"] == "minor", *args)
    else:
        path = _modal(plan["scale"], *args)
    return path[(bar.i-bar.size) % len(path)]


def _pair(role, size, parts, following, players, sung=False):
    return (role == "Pre-Hook" and size >= 4 and "chords" in parts
            and {"melody", "melody_soft"}.intersection(parts)
            and following == "Hook" and "melody" in players
            and (not sung or "counter" in parts and "counter" in players))


def accents(plan):
    """The instrumentalist carries the tune over short vocal answers and cuts."""
    return ((plan.get("design") or {}).get("accent_phrasing") == 1 and singing.modern(plan)
            and plan["vocal_hook"]["mode"] in ("chop", "answer", "hum"))


def can_play(plan, *, sung=False):
    if (not plan.get("melody") or (voices.used(plan) and not accents(plan)) != sung
            or {"melody", "counter", "chords"}.intersection(plan.get("edited_parts", ()))):
        return False
    if sung and (not singing.modern(plan) or plan["vocal_hook"]["mode"] not in singing.MELODIC):
        return False
    from .engine import sections
    form = sections(plan)
    return any(_pair(role, n, parts, after[0], after[3], sung)
               for (role, n, _, parts), after in zip(form, form[1:]))


def _rhythm(bar, pickup, gap, seed, feel, sparse):
    """Turn the opening two notes into a sequence, a reply and a suspension."""
    slot = bar.i % 4
    turn = seed//7 + bar.phrase + 2*bar.visit
    if bar.last or slot == 3:
        # Land before the rest. A breath on beat four keeps even a long
        # pickup on the other side of the downbeat in the listener's ear.
        if bar.cut <= 10 or sparse:
            return ((0,), (2,), (3,), (0, 4))[turn % 4]
        if feel in ("brushes", "float", "late") and turn % 2:
            return ((2,), (5,), (4,))[turn % 3]
        return ((0, 5), (3, 6), (0, 4, 8), (2, 7), (4, 8), (0, 6))[turn % 6]
    if slot == 1:
        if sparse:
            return ()
        if feel in ("porch", "highway", "train", "shuffle", "radio"):
            return ((2, 6, 10), (0, 4, 7), (4, 8), (0, 3, 6), (2, 8))[turn % 5]
        return ((5,), (0, 7), (3, 8), (6, 10), (2, 5, 9), (4,))[turn % 6]
    # Compress a long entry to a pickup within the first two beats. Keep
    # the figure's spacing when it moves to a new beat on the return.
    at = round(pickup) % 8
    if not slot:
        at = (at + (0, 2, 4, 6)[(seed+bar.phrase) % 4]) % 8
    elif bar.visit or bar.phrase:
        at = (at + (2, 4, 6)[(turn+bar.visit) % 3]) % 8
    at = min(at, 11-gap)
    if sparse and not slot:
        return (at,)
    pair = (at, at+gap)
    if slot and at+gap <= 9 and not sparse and (feel == "push" or turn % 3):
        return *pair, at+gap+(2 if turn % 2 else 3)
    return pair


def _rest(syllables, stop, swing, bpm, gap, sparse):
    """Answer the complete vocal stack, including a later harmony or cut."""
    from . import interplay
    on = lambda step: drums.apply_swing(step, swing)
    spans = [(on(t), on(t+d)-on(t)) for t, d, _ in syllables]
    windows = []
    for start, end in interplay._rests(spans, stop, max(.55, bpm*.0055)):
        at = next((t for t in range(16) if on(t) >= start), None)
        if at is not None and min(end, stop)-on(at) >= 1.55:
            windows.append((at, min(stop, end)))
    if not windows:
        return (), stop
    # Favor the end of the line. If the singer sustains to the rest,
    # a single quiet pickup can sit before the first syllable instead.
    t, end = max(windows, key=lambda w: w[1]-on(w[0])+1.5*(w[0] != 0))
    if not sparse and on(t+gap)+1.6 <= end:
        return (t, t+gap), end
    return (t,), end


def follows_voice(plan):
    """Whether a ringing fill needs a damper at a sung entrance."""
    from . import songcraft
    return (songcraft.active(plan, "vocal_lift")
            or accents(plan) and songcraft.active(plan, "pre_hook_theme"))


def handovers(plan, form):
    """Bar lines where an instrumental answer can meet the next sung line."""
    if not follows_voice(plan):
        return
    end = 0
    for (role, n, _, parts), following in zip(form, form[1:]):
        end += n
        if "counter" in parts and _pair(role, n, parts, following[0], following[3], not accents(plan)):
            yield from range(end-3, end)


def arrange(plan, score, chart):
    """Write only in a supporting lead's chair, preserving handovers and masks."""
    from . import motif, songcraft
    sung = songcraft.active(plan, "vocal_lift")
    if not sung and not songcraft.active(plan, "pre_hook_theme"):
        return
    accented = accents(plan)
    lead = score["melody"]
    line = [[] for _ in chart]
    keys = [set() for _ in chart]
    replies = {}
    for t, d, m, v in lead:
        line[int(t//16)].append((t % 16, d, m, v))
    for t, _, m, _ in score["chords"]:
        keys[int(t//16)].add(m)
    for t, d, m, _ in score["counter"]:
        replies.setdefault(int(t//16), []).append((t % 16, d, m))
    solos = set(getattr(lead, "solos", ())) | set(getattr(score["counter"], "solos", ()))
    swing = drums.swing_for(plan)
    seed = plan["design"]["motif"]
    feel = songcraft.profile(plan)
    voice = plan["sounds"]["melody"]
    low, high = registers.bounds(voice, (55, 81))
    held = voice in ("live:strings", "live:solo", "live:pedalsteel", "live:cello",
                     "synth:drift", "synth:halo", "synth:velvet")
    from . import song_lead
    sparse = (song_lead.active(plan) or plan.get("density") == "open" or plan.get("take") == "Space"
              or voices.backing(plan.get("idea")))
    for start, (section, _, parts) in enumerate(chart):
        end = start + section.size
        if section.i or not section.next_hook or end >= len(chart):
            continue
        hook, _, players = chart[end]
        if (not _pair(section.role, section.size, parts, hook.role, players, sung)
                or solos.intersection(range(start, end+min(2, hook.size)))):
            continue
        # A hum can hold the actual tune. Chops and sung answers leave it
        # to the instrumentalist, who may play a shorter gate under a cut.
        hummed = accented and plan["vocal_hook"]["mode"] == "hum" and "counter" in players
        cell = next((c for gate in (1.25, .9)
                     if (c := motif._cell(score, end, sung or hummed, hook.size, min_gate=gate))), None)
        if accented and not cell:
            cell = motif._cell(score, end, False, hook.size, min_gate=.5, min_distance=1.45)
            if not cell and hook.size >= 4 and not solos.intersection((end+2, end+3)):
                cell = motif._cell(score, end+2, False, min_gate=.5, min_distance=1.45)
        if sung and not cell:
            # A duet can have a dotted-sixteenth pickup, a long reply on
            # the other pitch and a return to the very first note. The
            # answering singer owns bar two; don't mistake it for a rest.
            cell = motif._cell(score, end, True, hook.size, min_gate=.9, min_distance=1.45)
        if not cell:
            continue
        pickup, first, second, gap, v, w = cell
        interval = max(-5, min(5, second-first))
        landing = line[end][0][2] if line[end] and not sung else first
        for i in range(start, end):
            bar, chord, _ = chart[i]
            # Keep the deliberate opening rest in a fingerpicked beat.
            if not line[i] or bar.cut < 5:
                continue
            tones = verse_theme.safe_tones(chord, keys[i], low, high)
            if not tones:
                continue
            slot = bar.i % 4
            stop = min(bar.cut-.25, 13.8 if bar.last else 15.5)
            # A drumless R&B turnaround hands beat four to the responding
            # instrument. Keep its original notes and leave a damper gap
            # before the handoff. Earlier entries already have their own duo.
            response = replies.get(i)
            if (sung or accented) and response:
                # The country player already follows the sung phrase with
                # a picked, bowed or pedal-steel fill. Keep that performance.
                if plan["style"] == "country" and songcraft.active(plan):
                    continue
                steps, stop = _rest(response, stop, swing, plan["bpm"], gap, sparse)
            else:
                if response:
                    if response[0][0] < 8:
                        continue
                    stop = min(stop, drums.apply_swing(response[0][0], swing)-.65)
                steps = [t for t in _rhythm(bar, pickup, gap, seed, feel, sparse)
                         if stop-drums.apply_swing(t, swing) >= 1.45]
            if not steps:
                line[i] = []
                continue
            # Build from below the hook to a high point. Let the last
            # held chord member resolve by a short step as the band enters.
            target = first + (-5, -2, 2, 1)[slot] + min(3, bar.phrase+bar.visit)
            if bar.last:
                target = landing + (2 if interval > 0 else -2)
            aim = interval if slot in (0, 2) else -interval
            previous = line[i-1][-1][2] if i and line[i-1] else None
            following = landing if bar.last else None
            if response and response[0][0] > steps[-1]:
                following = response[0][2]
            pitches = verse_theme._voice(steps, tones, target, aim, previous, following, keys[i])
            strength = max(66, min(82, round((v+w)*.41))) + (0, 3, 10, 7)[slot]
            if sung and response:
                strength -= 10
            notes = []
            for j, (t, m) in enumerate(zip(steps, pitches)):
                until = steps[j+1] if j+1 < len(steps) else stop
                duration = (until-t)*(.94 if held or bar.last else .78 if sparse else .84)
                velocity = strength + (0, -5, -2)[j] - (6 if sparse else 0)
                if notes and notes[-1][2] == m:
                    a, _, _, velocity = notes.pop()
                    duration += t-a
                    t = a
                if response:
                    # A harp with flowing feel can ring for another 46%.
                    duration = min(duration, .68*(stop-drums.apply_swing(t, swing)))
                notes.append((t, min(duration, 11. if held or bar.last else 8.), m, velocity))
            line[i] = songcraft._release(notes, stop, swing, plan["bpm"])
            verse_theme._join(line, i, swing, following=bar.last)
    lead[:] = [(16*i+t, d, m, v) for i, notes in enumerate(line) for t, d, m, v in notes]
