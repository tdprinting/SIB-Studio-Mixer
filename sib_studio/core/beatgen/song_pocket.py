"""Remember the rhythm section's opening figure under a changing song."""
from __future__ import annotations

from . import country_trap, drums, interplay, sub_bass, theory


_TWO_FOUR = {"boombap", "westcoast", "lofi", "rnb"}


_STYLES = {"trap", "melodic_trap", "drill", "rage", "detroit", "pluggnb", "phonk",
           "westcoast", "boombap", "lofi", "rnb"}
_ROLES = {"Verse", "Hook", "Loop", "Loop A", "Loop B"}
_HATS = {"hat", "openhat"}
_BACK = {"snare", "clap", "rim", "snap"}


def active(plan):
    design = plan.get("design") or {}
    return (design.get("song_pocket") == 1 and bool(plan.get("rhythm"))
            and (plan.get("style") in _STYLES or country_trap.active(plan))
            and plan.get("density") in ("balanced", "open")
            and plan.get("direction") != "switch" and not plan.get("custom_sections")
            and not any(plan.get(k) for k in ("reference", "kit_source", "songbook", "sketch",
                                              "instrument_clip", "vocal_fit"))
            and plan.get("sounds", {}).get("drums") != "kit:ref"
            and "drums" not in plan.get("edited_parts", ())
            and not design.get("section_parts") and not design.get("omit_hits")
            and not {"drums", "bass"}.intersection(design.get("omit_parts", ())))


def drummer(plan):
    """Keep the drummer's cues through a piano-roll edit to the bass."""
    edits = plan.get("edited_parts", ())
    if "bass" in edits:
        from . import country
        if active(plan) or country.rhythm_section(plan):
            return dict(plan, edited_parts=[part for part in edits if part != "bass"])
    return plan


def _feet(plan, pair, side, verse):
    """Keep a delayed reply delayed. Let only one bar own a shared pickup."""
    steps = pair[side]
    if len(steps) <= 2:
        return steps
    if verse or plan.get("take") == "Space":
        if (plan["style"] in _TWO_FOUR and side and steps[1][0] < 8 <= steps[-1][0]):
            return [steps[0], steps[-1]]
        return steps[:2]
    if plan["style"] == "drill":
        # Let the skipping hat carry the middle of the three-stroke run.
        if len(steps) > 3:
            return [steps[0], steps[2], steps[-1]] if not side else [steps[0], steps[-1]]
        return steps
    if len(steps) > 3:
        steps = [steps[0], steps[1], steps[-1]]
    other = pair[1-side]
    if len(other) >= 3 and steps[-1][0] == other[-1][0] and steps[-1][0] >= 12:
        if side == (plan["rhythm"]["seed"] // 17) % 2:
            return steps[:2]
    return steps


def _return(feet, local):
    """Keep a returning hook's lift while recalling the first drummer's accents."""
    levels = {t: v for t, _, v in local}
    gain = max(levels.values()) / max(1, max(v for _, _, v in feet))
    return [(t, k, levels.get(t, max(1, min(127, round(v * gain))))) for t, k, v in feet]


def cues(plan):
    """Commit the offbeats of the hook at the writing session.

    Take the cue from both statements of the call. The drummer keeps it
    if the guitarist later changes a note or the user edits the bass.
    """
    if (plan["style"] not in _STYLES or plan["design"].get("voice_leading") != 1
            or plan.get("density") != "balanced" or plan["design"].get("lean")):
        return ()
    calls = [set() for _ in range(plan["loop_bars"])]
    for t, d, _, _ in plan["melody"]:
        bar, step = divmod(t, 16)
        if 0 <= int(bar) < len(calls) and t == int(t) and 2 <= step <= 13 and step % 4 and d >= 1.4:
            calls[int(bar)].add(int(step))
    # Prefer accents that come back on the third bar. A one-off pickup
    # belongs to the lead, not every instrument in the band.
    return [sorted(steps & calls[(i ^ 2) % len(calls)]) for i, steps in enumerate(calls)]


def _catch(feet, line, calls, kit, swing):
    """Let one secondary kick catch the call. Keep the first hit and backbeat."""
    if (not calls or len(feet) < 2 or any(t in calls for t, _, _ in feet)
            or feet[0][0] != 0 or all(t % 4 == 0 for t, _, _ in feet)):
        return feet, line
    choices = []
    for j, (old, _, _) in enumerate(feet[1:], 1):
        if old < 3 or old > 12 or old == 8:
            continue
        for step in calls:
            if (not isinstance(step, int) or not 3 <= step <= 12 or step % 4 == 0
                    or not 0 < abs(step-old) <= 2 or (old < 8) != (step < 8)
                    or step-feet[j-1][0] < 3 or j+1 < len(feet) and feet[j+1][0]-step < 3):
                continue
            if any(abs(t-step) < 1.5 and k in _BACK and v >= 62 for t, k, v in kit):
                continue
            # Do not cross a bass pickup, a grace note or a written slide.
            if any(min(step, old) <= t <= max(step, old) and (t != old or bend is not None)
                   for t, _, _, _, bend in line):
                continue
            choices.append((abs(step-old), j, step))
    if not choices:
        return feet, line
    _, j, at = min(choices)
    old, _, power = feet[j]
    changed = list(feet)
    changed[j] = (at, "kick", max(power, min(121, power+3)))
    if not any(t == old for t, *_ in line):
        return changed, line
    notes = []
    for k, (t, d, m, v, bend) in enumerate(line):
        nxt = line[k+1][0] if k+1 < len(line) else 16
        if t == old or nxt == old:
            t = at if t == old else t
            nxt = at if nxt == old else nxt
            room = min(nxt-t, drums.apply_swing(nxt, swing)-drums.apply_swing(t, swing))
            if room < .5 or (bend is not None and d > room-.04):
                return feet, line
            d = min(d, round(room-.04, 4))
        notes.append((t, d, m, v, bend))
    return changed, notes


def _answer_hats(hats, calls, feet, kit):
    """A light cymbal response on a repeated offbeat left free by the feet."""
    if not calls or not hats or any(t in calls for t, _, _ in feet):
        return hats
    # A roll or a pedal splash has its own phrasing. Preserve it intact.
    if any(abs(t-round(t)) > .16 for t, k, _ in kit+hats if k in _HATS):
        return hats
    choices = []
    for i, (t, k, _) in enumerate(hats):
        if k != "hat" or round(t) % 4 == 0:
            continue
        for step in calls:
            if (not isinstance(step, int) or not 2 <= step <= 13 or step % 4 == 0
                    or abs(step-round(t)) > 1
                    or any(abs(h-step) < 1.5 and v >= 60 and k in _BACK for h, k, v in kit)
                    or any(j != i and abs(h-step) < 1.6 for j, (h, _, _) in enumerate(hats))):
                continue
            choices.append((abs(step-round(t)), -step, i))
    if not choices:
        return hats
    _, neg_step, i = min(choices)
    t, k, v = hats[i]
    offset = t - round(t)
    hats[i] = (round(offset-neg_step, 6), k, max(v, min(92, v+12)))
    return hats


def _pedal(plan, bar, hats, feet, kit, swing):
    """Open one existing upbeat and close it with the drummer's next stroke.

    A useful opening needs a real release. Stay out of rolls, backbeats,
    crashes and kick pickups and keep a fast song's eighth-note pulse clear.
    """
    if (len(hats) < 3 or bar.role == "Verse" or bar.i % 4 not in (1, 2)
            or any(k in ("openhat", "pedal", "crash") for _, k, _ in kit+hats)
            or any(abs(t-round(t)) > .16 for t, k, _ in kit+hats if k in _HATS)):
        return hats
    seed = plan["rhythm"]["seed"]
    beat = (seed//31) % 4
    if bar.i % 4 != (1 if beat < 2 else 2):
        return hats
    hats.sort(key=lambda h: h[0])
    target = (10, 6, 10, 6)[beat]
    blockers = [t for t, name, v in kit if name in _BACK and v >= 60]
    blockers += [t for t, _, _ in feet]
    choices = []
    for j, (t, _, level) in enumerate(hats[:-1]):
        step = round(t)
        if (step not in (2, 6, 10) or level < 32
                or j and t-hats[j-1][0] < 1.65 or any(abs(t-u) < 1.35 for u in blockers)):
            continue
        release = hats[j+1][0]
        duration = (drums.apply_swing(release, swing)-drums.apply_swing(t, swing))*15/plan["bpm"]
        if release-t >= 1.65 and .15 <= duration <= .56:
            choices.append((abs(target-step), -step, j))
    if not choices:
        return hats
    _, _, j = min(choices)
    t, _, level = hats[j]
    hats[j] = t, "openhat", min(67, max(40, round(level*.9)))
    return hats


def _turn(feet, kit):
    """Recall one of the player's late kicks in the gap before bar five."""
    if len(feet) > 2 or feet[-1][0] >= 8:
        return feet
    for t, k, v in reversed(kit):
        if k != "kick" or not 9 <= t <= 14:
            continue
        if any(abs(t-s) < .32 and voice in _BACK for s, voice, _ in kit):
            continue
        # Keep the opening foot. Trade a short double for the pickup
        # rather than adding a second answer to a busy bar.
        if t-feet[0][0] >= 3:
            return [feet[0], (t, k, min(v, round(.86*feet[0][2])))]
    return feet


def _verse_reply(plan, bar, feet, kits, base):
    """Recall the drummer's own second-half accent in the answering bar."""
    if (bar.role != "Verse" or bar.size < 5 or not bar.i % 2 or plan["style"] not in _TWO_FOUR
            or feet[-1][0] >= 8 or plan["rhythm"]["fills"] != "auto"
            or plan["rhythm"]["sub"] or base+3 >= len(kits) or plan.get("vocal_hook")):
        return None
    # The first four bars often leave a hole before beat four. If the
    # first pair already has a late foot, its contrast is intentional.
    if any(k == "kick" and t >= 8 for t, k, _ in kits[base]):
        return None
    if (plan.get("density") == "open" or plan.get("take") == "Space") and bar.i % 4 != 3:
        return None
    return base + 3


def _top(kit):
    """The pulse underneath a roll. Never copy triplet grace notes as straight hats."""
    return {round(t): (t, v) for t, k, v in kit if k in _HATS and abs(t - round(t)) < .16}


def _sixteenths(plan, bar, kit):
    """Keep each requested stroke. Lean into one beat and play through the others softly."""
    if sum(k == "hat" for t, k, v in kit) < 6:
        return kit
    back = {round(t) for t, k, v in kit if k in _BACK and v >= 60}
    side = (bar.i + bar.visit + plan["rhythm"]["seed"]//11) % 2
    strong = 46 if bar.role == "Verse" else 59
    if plan.get("take") == "Space" or plan.get("density") == "open":
        strong -= 6
    out = []
    for t, k, v in kit:
        if k == "hat":
            beat, hand = divmod(round(t), 4)
            contour = ((1., .87, .72, .84), (.83, .69, .64, .93))[side][beat % 4]
            lift = beat == (3 if side else 1) and hand == 3
            stroke = (1., .20, .51, .49 if lift else .27)[hand]
            if round(t) in back or round(t)-1 in back:
                stroke *= .61
            # Retain a little of the player's dynamics. A fill or human
            # timing control never shifts or deletes a written sixteenth.
            v = min(v, max(1, round(.18*v + .82*strong*contour*stroke)))
        out.append((t, k, v))
    return out


def _verse_hats(plan, bar, pulse, base, top):
    """Let the closed cymbal carry time under the long two-and-four backbeat."""
    if (bar.role != "Verse" or plan["style"] not in _TWO_FOUR or not top
            or plan.get("vocal_hook") or plan.get("density") != "balanced"
            or plan.get("take") == "Space" or bar.size < 6 or len(top) > 4):
        return top
    # In a sparse opening, learn one quiet offbeat on either side of
    # beat three from the same drummer once the verse opens up. Carry
    # the player's swung timing and leave the two backbeats uncovered.
    tail = pulse[base+4:min(len(pulse), base+bar.size-1, base+8)]
    result = top.copy()
    for half in (0, 8):
        if any(half < t < half+8 and t != half+4 for t in result):
            continue
        choices = (half+2, half+6) if not bar.i % 2 else (half+6, half+2)
        for step in choices:
            hit = next((row[step] for row in tail if step in row), None)
            if hit:
                result[step] = hit
                break
    return result


def _hat_line(plan, bar, kit, pulse):
    current = [h for h in kit if h[1] in _HATS]
    if not pulse or not current:
        return current
    # Keep a single performed reply at the end of four bars, including
    # its original timing. The feet answer at the end of the next four.
    if bar.i % 8 == 3 and any(abs(t - round(t)) > .16 for t, _, _ in current):
        return current
    back = [t for t, k, v in kit if (k in _BACK and v >= 62) or k == "crash"]
    soft = (plan.get("mood") in ("dark", "chill", "emotional") or plan.get("take") == "Space")
    heard = {round(t): (t, k, v) for t, k, v in current if abs(t - round(t)) < .16}
    result = []
    for step, (t, level) in pulse.items():
        # Use this bar's human timing where possible. A closed stroke can
        # lead to one open accent, without repeating a splash every bar.
        if step not in heard and plan.get("vocal_hook"):
            continue
        t, name, velocity = heard.get(step, (t, "hat", level))
        if any(abs(t - s) < .32 for s in back):
            continue
        if name == "openhat" and bar.i % 4 != 3:
            name = "hat"
        anchor = round(t) % 4 == 0 or plan["style"] == "drill" and round(t) in (3, 11)
        factor = (.93 if anchor else .76) if soft else (1. if anchor else .88)
        if bar.role == "Verse" and not anchor:
            factor *= .88
        v = round((level + velocity)*.5*factor)
        if (bar.role == "Verse" and plan["style"] in _TWO_FOUR and not plan.get("vocal_hook")
                and plan.get("density") == "balanced" and plan.get("take") != "Space"):
            # The drummer has already backed off for the first four bars.
            # Keep that dynamic intact so a swung eighth stays audible.
            v = max(v, round((level + velocity)*(.55 if anchor else .48)))
        result.append((t, name, max(1, v)))
    return result


def _bass(plan, bar, chord, original, template, feet, swing, moving, turning):
    """Repeat the accents and rests, taking pitches from the destination bar."""
    if not original or not template:
        return original
    r = plan["rhythm"]
    mode = r["bass"]
    crossover = country_trap.active(plan)
    sub = r["sub"] and not crossover
    anchors = {t: (d, m, v, g) for t, d, m, v, g in template}
    here = {t: (d, m, v, g) for t, d, m, v, g in original}
    starts = [t for t, _, _ in feet]
    pickup = starts[-1] if turning and starts[-1] >= 9 and starts[-1] in here else None
    if not crossover and (mode == "space" or mode == "auto" and plan.get("take") == "Space"):
        starts = starts[:1]
    elif mode != "lock":
        starts = [t for t in starts if t in anchors] or starts[:1]
        if mode == "auto" and sub and len(starts) > 2:
            # A kick can answer over a held root. The 808 doesn't have
            # to restart on every pickup, even in a bouncy arrangement.
            starts = [starts[0], starts[-1]] if bar.i % 2 else starts[:2]
        if pickup is not None and starts[0] < pickup:
            starts = [starts[0], pickup]
        elif (mode == "auto" and sub and plan["design"].get("slide_request") == 1
              and len(starts) > 1 and starts[-1] < 8 and feet[-1][0] >= 9):
            # The last drill kick can carry the slide while the middle
            # one plays over the root. Keep the same pattern on returns.
            starts = [starts[0], feet[-1][0]]
    root = original[0][2]
    if bar.root_pc is not None and root % 12 != bar.root_pc:
        root = 29 + (bar.root_pc - 29) % 12
    bends = [note for note in original if note[4] is not None]
    notes = []
    for j, t in enumerate(starts):
        end = starts[j+1] if j+1 < len(starts) else bar.cut
        gap = min(end - t, drums.apply_swing(end, swing) - drums.apply_swing(t, swing))
        if gap < .12:
            continue
        d, _, velocity, _ = anchors.get(t, (gap*.72, root, 90, None))
        local_d, pitch, v, bend = here.get(t, (d, root, velocity, None))
        last = j == len(starts)-1
        if pickup is not None and t in here:
            d = local_d
        if (last and j and bends and bend is None and not any(n[-1] is not None for n in notes)
                and t >= 8 and bends[-1][0] >= 8 and abs(t-bends[-1][0]) <= 4):
            # A late slide may follow a nearby pickup. Moving its high
            # start onto beat one replaces the root for the whole bar.
            _, local_d, pitch, v, bend = bends[-1]
        if bend is None:
            if not j or (pitch % 12 not in chord and not moving):
                pitch = root
            if sub and not moving and pitch >= root + 10 and bar.i % 8 != 3:
                pitch = root
        if mode == "auto" and sub and t != pickup:
            # Give the attack enough time to develop on small speakers.
            # Let the answer breathe before the next swung kick.
            body = .68 if plan.get("take") == "Bounce" else .82
            d = max(d, min(6. if not j else 4., gap*body))
        if bend is not None:
            d = min(4.5, local_d) if t >= 8 else local_d
        notes.append((t, round(min(gap-.035, d), 4), pitch, v, bend))
    return notes


def _late_accent(bar, i, kits, feet, low, swing):
    """Answer three identical calls once, keeping the same subdivision."""
    if (bar.role != "Verse" or bar.i % 8 != 6 or bar.size < 8 or len(feet) != 2
            or feet[0][0] != 0 or not 5 <= feet[1][0] <= 7):
        return feet, low
    step, kind, v = feet[1]
    if any([t for t, k, _ in kits[i-j] if k == "kick"] != [0, step] for j in (2, 4, 6)):
        return feet, low
    # No extra attacks or free-running jitter. Let the backbeat land
    # before the answering foot. Its placement depends only on drums so
    # a piano-roll edit or Follow Kick cannot change the drummer.
    late = step + 4
    if any(k in _BACK and abs(t-late) < .9 for t, k, _ in kits[i]):
        return feet, low
    feet = [feet[0], (late, kind, min(v, round(feet[0][2] * .88)))]
    edge = drums.apply_swing(late, swing)
    notes = []
    for t, d, m, velocity, bend in low:
        if t == step:
            # Move the unedited 808 with its pitch, touch and any bend.
            t = late
            d = min(d, bar.cut-edge-.035)
        elif t == 0 and bend is None:
            # A long single root releases an eighth before the pickup.
            d = min(d, edge-2.)
        notes.append((t, round(d, 4), m, velocity, bend))
    return feet, notes


def _answers(plan, lows, chart, swing):
    """Find a surviving offbeat for the melodic 808 after the kicks settle."""
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    seconds = 15. / plan["bpm"]
    choices = {}
    for i, row in enumerate(lows[:-1]):
        bar, chord, parts = chart[i]
        if (bar.role not in _ROLES or bar.size < 4 or bar.last or bar.cut < 16 or not {"drums", "bass"} <= parts
                or len(row) != 2 or not lows[i+1] or not bar.has_chords or not sub_bass.pickup_bar(plan, bar)):
            continue
        start, _, root, _, bend = row[0]
        t, d, m, v, g = row[1]
        u, _, target, *_ = lows[i+1][0]
        # Leave every slide, octave and existing melodic answer in place.
        if (bend is not None or g is not None or m != root or t < 5 or t-start < 3
                or not 29 <= target <= 40 or not .09 <= d*seconds <= .56):
            continue
        other = lows[i-1 if bar.i % 2 else i+1]
        if other and any(n[4] is not None or n[2] != other[0][2] for n in other):
            continue
        gap = 16 + drums.apply_swing(u, swing) - drums.apply_swing(t, swing) - d
        if gap*seconds > .7:
            continue
        for pitch in range(29, 41):
            pc = pitch % 12
            if pc not in scale or (pc+1) % 12 in scale or pitch == root:
                continue
            # Check both registers so changing Low 808 only moves octaves.
            low = sub_bass._lower(pitch)
            distance = max(abs(pitch-target), abs(low-sub_bass._lower(target)))
            reach = max(abs(pitch-root), abs(low-sub_bass._lower(root)))
            stable = pc in chord and (pitch-root) % 12 in (3, 4, 7)
            # A short chord tone can anticipate the next root. Permit a
            # minor sixth into it only when the downbeat repeats it.
            anticipate = pitch == target
            if anticipate and (not stable or t < 11 or d*seconds > .3 or gap > 2):
                continue
            if distance > 7 or reach > (8 if anticipate else 7):
                continue
            if not stable and (t < 11 or d*seconds > .24 or gap > 1.8 or distance > 2):
                continue
            # A held chord tone can answer before a longer rest. Prefer
            # one quiet reply in four bars, near the end of the phrase.
            key = i - bar.i % 4
            rank = (not anticipate, bar.i % 4, stable, -distance, -reach)
            if key not in choices or rank > choices[key][0]:
                choices[key] = rank, i, (t, d, pitch, v, None)
    for _, i, note in choices.values():
        lows[i][-1] = note


def arrange(plan, output, chart):
    """After automatic playing, before hook cells, mix controls and expression."""
    if not active(plan) or not chart:
        return
    design, r = plan["design"], plan["rhythm"]
    swing = drums.swing_for(plan)
    turns = interplay.active(drummer(plan), "turns")
    response = (design.get("verse_response") == 1 and r["sub"] and r["fills"] == "auto"
                and not design.get("slide_request") and not plan.get("vocal_hook")
                and (plan.get("interplay") or {}).get("turns"))
    written = "bass" in plan.get("edited_parts", ())
    melodic = sub_bass.melodic(plan)
    moving = melodic and sub_bass.pickup_request(plan.get("idea")) is True
    crossover = country_trap.active(plan)
    hands = (not crossover and design.get("hat_style", "auto") == "auto"
             and design.get("hat_timing", "auto") == "auto" and r["fills"] == "auto")
    pedal = (hands and design.get("voice_leading") == 1 and not plan.get("vocal_hook")
             and not design.get("lean") and plan.get("take") != "Space" and plan.get("density") == "balanced"
             and plan["style"] in ("boombap", "lofi", "rnb", "westcoast", "melodic_trap", "trap"))
    accents = design.get("hook_accents")
    if (design.get("voice_leading") != 1 or not isinstance(accents, (tuple, list))
            or len(accents) != plan.get("loop_bars") or crossover or r["fills"] != "auto"
            or plan.get("take") == "Space"
            or design.get("slide_request") or plan.get("vocal_hook")):
        accents = None
    kits = [[] for _ in chart]
    lows = [[] for _ in chart]
    for t, name, v in output["drums"]:
        i = min(len(chart)-1, drums._slot(t, name)[0])
        kits[i].append((t-16*i, name, v))
    if not written:
        for t, *row in output["bass"]:
            i = int(t//16)
            lows[i].append((t-16*i, *row))
    kicks = [[h for h in row if h[1] == "kick"] for row in kits]
    pulse = [_top(row) for row in kits] if hands else None
    played = kits.copy()
    bass_patterns = lows.copy()
    hook = None
    for i, (bar, chord, parts) in enumerate(chart):
        if bar.role not in _ROLES or bar.size < 4 or not {"drums", "bass"} <= parts:
            continue
        if not crossover and design.get("hat_style") == "sixteenths":
            kits[i] = _sixteenths(plan, bar, kits[i])
        if bar.cut < 16 or bar.last or not kicks[i]:
            continue
        if bar.i % 8 == 7 and turns:
            # kick_turn and bass_turn wrote the approach against this
            # exact next chord. Leave the pair together once per eight.
            continue
        if bar.i % 4 == 3 and all(t < 8 or name in _HATS for t, name, _ in kits[i]):
            continue  # a written half-bar stop under the first lyric
        side = bar.i % 2
        base = i - bar.i
        # Learn the first played chorus once. A later chorus can hit
        # harder or change chord, but it still belongs to the same song.
        if bar.role == "Hook":
            if hook is None:
                hook = base
            base = hook
        if base + 1 >= len(chart):
            continue
        returning = base != i - bar.i
        if crossover:
            # Country trap answers a four-bar guitar figure. Keep all four
            # kick patterns, the local hand part and the original 808 gates.
            if not returning:
                continue
            source = base + bar.i % 4
            feet = kicks[source]
        else:
            # A pickup or a missing first downbeat isn't a loop. Take the
            # next complete pair as the cue, without filling an actual rest.
            a, b = (j if kicks[j] or j+2 >= len(chart) else j+2 for j in (base, base+1))
            source = b if side else a
            feet = _feet(plan, (kicks[a], kicks[b]), side, bar.role == "Verse")
        if not kicks[source] or (not bass_patterns[source] and lows[i]):
            continue
        if returning:
            feet = _return(feet, kicks[i])
        turning = (turns and not crossover and r["sub"] and r["fills"] in ("auto", "more")
                   and bar.i % 8 == 3)
        if turning:
            feet = _turn(feet, kits[i])
        pattern = bass_patterns[source]
        reply = _verse_reply(plan, bar, feet, played, base)
        if reply is not None:
            candidate = _turn(feet, played[reply])
            if candidate != feet and not any(k in _BACK and abs(t-candidate[-1][0]) < .32
                                             for t, k, _ in kits[i]):
                feet = candidate
                # Learn timing only. _bass supplies this bar's root and
                # checks the actual next attack against the swing clock.
                pattern = pattern + [n for n in bass_patterns[reply] if n[0] == feet[-1][0]]
        if not written:
            lows[i] = _bass(plan, bar, chord, lows[i], pattern, feet, swing, moving, turning)
        if response:
            feet, lows[i] = _late_accent(bar, i, kits, feet, lows[i], swing)
        calls = ()
        if accents and not side and bar.role != "Verse":
            index = (bar.i + (4 if bar.role == "Loop B" else 0)) % len(accents)
            if isinstance(accents[index], (tuple, list)):
                calls = [n for n in accents[index][:12] if type(n) is int and 2 <= n <= 13 and n % 4]
                feet, lows[i] = _catch(feet, [] if written else lows[i], calls, kits[i], swing)
        hits = [h for h in kits[i] if h[1] != "kick"]
        if pulse:
            top = pulse[source]
            if len(top) < 3 and source+2 < min(len(chart), base+4):
                top = pulse[source+2] or top
            top = _verse_hats(plan, bar, pulse, base, top)
            hats = _hat_line(plan, bar, kits[i], top)
            if calls:
                hats = _answer_hats(hats, calls, feet, kits[i])
            if pedal:
                hats = _pedal(plan, bar, hats, feet, kits[i], swing)
            hits = [h for h in hits if h[1] not in _HATS] + hats
        kits[i] = sorted(hits + feet, key=lambda h: h[0])
    output["drums"][:] = [(16*i+t, *rest) for i, row in enumerate(kits) for t, *rest in row]
    if not written:
        if melodic and not crossover:
            _answers(plan, lows, chart, swing)
        output["bass"][:] = [(16*i+t, *rest) for i, row in enumerate(lows) for t, *rest in row]
