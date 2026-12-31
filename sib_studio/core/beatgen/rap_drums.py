"""Four rap rhythm sections. All times are sixteenths within the current bar."""
from __future__ import annotations

import random

from . import rap, theory, interplay, balance, beat_switch, flow, production_mix, sub_bass, drumcraft
from .drums import apply_swing, swing_for


# Each call has an answering rhythm. Recall the first syncopation in bar
# three, then change the landing and leave a gap for the next vocal line.
CALLS = {
    "bay": (((0, 7, 10), (0, 3, 9, 14)), ((0, 6, 11), (0, 7, 14)),
            ((0, 3, 10), (0, 6, 9, 14)), ((0, 7, 11), (0, 3, 8, 14))),
    "bars": (((0, 3, 6, 11), (0, 2, 10, 14)), ((0, 2, 6, 10), (0, 5, 11, 13)),
             ((0, 3, 7, 10), (0, 6, 10, 12)), ((0, 5, 10, 13), (0, 3, 6, 14))),
    "orbit": (((0, 6, 11), (0, 13)), ((0, 7, 12), (0, 10)),
              ((0, 3, 10), (0, 11)), ((0, 6, 13), (0, 5, 11))),
    "soul": (((0, 7, 10), (0, 3, 9, 14)), ((0, 3, 7, 10), (0, 6, 11, 14)),
             ((0, 6, 9), (0, 7, 11, 14)), ((0, 7, 11), (0, 2, 9, 14))),
}
TURNAROUNDS = {
    "bay": ((0, 6), (0, 3, 11), (0, 7, 10), (0, 3, 9, 14)),
    "bars": ((0, 6, 10), (0, 3, 11), (0, 2, 5, 11), (0, 3, 6, 10)),
    "orbit": ((0, 6), (0, 3, 11), (0, 10), (0, 7, 12)),
    "soul": ((0, 7, 14), (0, 3, 11), (0, 6, 9, 14), (0, 7, 11, 14)),
}


def _velocity(value):
    return max(1, min(127, round(value)))


def _cut(bar, lane, next_role):
    end = bar.cut
    if bar.role == "Verse":
        # Leave a line exposed before the drop, especially for a fast verse.
        if lane == "bars" and bar.i % 4 == 3:
            end = min(end, 12 if bar.phrase % 2 and not bar.last else 8)
        elif bar.last and next_role == "Hook" and lane == "soul":
            end = min(end, 8)
        elif bar.i % 8 == 7:
            end = min(end, 12)
    elif bar.role == "Hook" and bar.last and next_role == "Verse":
        end = min(end, 14)
    return end


# Keep the first syncopation recognizable across the song. The fourth
# downbeat is still home even when the pickup into the next phrase changes.
_ORBIT = (
    ((0, 6, 10), (0, 10, 13)), ((0, 6, 12), (0, 3, 10)),
    ((0, 3, 10), (0, 6, 14)), ((0, 6, 11), (0, 10, 14)),
    ((0, 6, 10), (0, 4, 12)), ((0, 7, 10), (0, 4, 14)),
)


def kick_pair(lane, seed, steady):
    """The two-bar figure shared by the hook writer and rhythm section."""
    bank = _ORBIT if steady else CALLS[lane]
    return bank[seed % len(bank)][0], bank[(seed // len(bank)) % len(bank)][1]


def kick_call(lane, seed, steady):
    return kick_pair(lane, seed, steady)[0]


def _groove(plan):
    return plan["rhythm"].get("groove_version") == 2


def _phrase_end(plan, bar, lane, next_role):
    """Leave one deliberate vocal stop. Let the ordinary backbeats through."""
    if bar.role != "Verse" or bar.visit or rap.steady(plan):
        return bar.cut
    if lane == "bars" and bar.i == 3 and not bar.last:
        return min(bar.cut, 8)
    if bar.last and next_role == "Hook" and bar.cut < 16:
        if lane == "soul":
            return min(bar.cut, 8)
        if lane in ("bay", "orbit") and bar.size % 8 == 0:
            return min(bar.cut, 12)
    return bar.cut


def _pocket(plan, bar, lane, switch):
    """Repeat a two-bar kick figure. Vary its pickup into the next phrase."""
    if flow.mode(plan):
        return production_mix.feet(plan, bar, flow.feet(plan, bar))
    seed = plan["rhythm"]["seed"]
    if bar.role == "Pre-Hook":
        return (0,)
    if bar.role in ("Intro", "Bridge", "Outro"):
        return (0, 10) if not bar.i % 2 else (0,)
    steady = rap.steady(plan)
    call, reply = kick_pair(lane, seed, steady)
    if switch:
        # The requested double-time snare switch keeps its downbeat.
        if beat_switch.phrased(plan):
            return beat_switch.feet(plan, bar)
        call, reply = (0, 6, 10), (0, 3, 10, 14)
    steps = reply if bar.i % 2 else call
    if plan["energy"] < .72 or plan.get("take") == "Space":
        return steps[:2]
    if bar.role == "Verse" and not bar.visit and bar.i < 4:
        return steps[:2]
    if bar.i % 4 == 3:
        # Let the last kick lead into one, or leave its place to the hats.
        ending = TURNAROUNDS[lane][(seed // 7 + bar.phrase + bar.visit) % 4][-1]
        return (*steps[:2], ending) if ending >= steps[1]+2 else steps[:2]
    lift = bar.final_hook or plan.get("take") == "Bounce" or plan["energy"] > 1.1
    if lift and not bar.i % 2:
        return (*[s for s in steps if s <= 12], 14)
    return steps


def _phrase(plan, bar, lane, written):
    """Shape the generated foot before the shared pickup and bass writers."""
    if ((plan.get("design") or {}).get("rap_pocket") != 1 or not written
            or bar.role not in ("Hook", "Verse", "Loop", "Loop A", "Loop B")
            or bar.cut < 16 or plan["rap"].get("phrasing") != 2 or not _groove(plan)
            or plan.get("density") != "balanced" or plan["energy"] < .8
            or plan.get("take") in ("Space", "Bounce") or plan["rhythm"]["fills"] != "auto"
            or plan.get("custom_sections") or plan.get("sketch") or plan.get("instrument_clip")
            or plan.get("direction") == "switch" or plan["sounds"].get("drums") == "kit:ref"
            or plan.get("kit_source") or plan["design"].get("swing_division") == 8
            or {"bass", "drums"}.intersection(plan.get("edited_parts", ()))
            or "kick" in plan["design"].get("omit_hits", ())
            or "drums" in plan["design"].get("omit_parts", ()) or not production_mix.active(plan)):
        return written
    key = flow.mode(plan)
    if key and not production_mix.turns(plan):
        return written
    seed = plan["rhythm"]["seed"]
    figure = flow.pair(key, seed) if key else kick_pair(lane, seed, rap.steady(plan))
    return flow.develop_kicks(plan, bar, written, *figure)


def hook_kicks(plan):
    """Signature of the two-bar kick heard on the first hook."""
    from .arrangement import Bar
    lane = plan["rap"]["lane"]
    result = []
    for i in range(2):
        bar = Bar("Hook", 0, i, 8, False, False, 1., 16)
        steps = _phrase(plan, bar, lane, _pocket(plan, bar, lane, False))
        result.extend(16*i+t for t in steps)
    return result


def _orbit_feet(plan, bar):
    seed = plan["rhythm"]["seed"]
    call, reply = _ORBIT[seed % len(_ORBIT)]
    slot = bar.i % 4
    steps = reply if slot%2 else call
    if bar.role in ("Intro", "Bridge", "Outro"):
        return (0, 10) if not slot%2 else (0,)
    if bar.role=="Verse" and not bar.visit and slot%2:
        steps = (0, reply[1])
    if slot==3:
        if bar.last:
            return (0, 6)
        if (bar.phrase + bar.visit + seed)%2:
            steps = (0, 6, 12)
    if plan["energy"]<.72 or plan.get("take")=="Space":
        steps = steps[:2]
    elif slot==2 and (bar.final_hook or plan.get("take")=="Bounce" or plan["energy"]>1.1):
        steps = (*steps, 14)
    return steps


def _feet(plan, bar, lane, switch, turn):
    if _groove(plan):
        return _pocket(plan, bar, lane, switch)
    if bar.role == "Pre-Hook":
        return []
    if rap.steady(plan):
        return _orbit_feet(plan,bar)
    if switch:
        return ((6, 10), (0, 3, 10, 14), (0, 6, 10), (0, 3, 7))[bar.i % 4]
    bank = CALLS[lane]
    index = plan["rhythm"]["seed"] % len(bank)
    call = bank[index][0]
    reply = bank[(index + turn) % len(bank)][1]
    slot = bar.i % 4
    if slot == 0:
        steps = call
    elif slot == 1:
        steps = reply
    elif slot == 2:
        landings = (9, 10, 11, 14) if lane in ("bay", "soul") else (10, 11, 12, 13)
        options = [s for s in landings if s != call[-1]]
        steps = (*call[:2], options[(turn // 16 + bar.phrase) % len(options)])
    else:
        steps = TURNAROUNDS[lane][(turn // 4 + bar.phrase + bar.visit) % 4]

    if bar.role == "Verse":
        if bar.visit and bar.i == 0 and bar.size >= 4:
            steps = (6, 11)
        elif bar.i % 8 == 5:
            steps = steps[1:]
        elif slot == 0 and not bar.phrase:
            steps = steps[:2]
    elif bar.final_hook and slot in (0, 2):
        steps = (*[s for s in steps if s <= 12], 14)
    elif bar.role in ("Bridge", "Intro", "Outro") or plan["energy"] < .72:
        steps = (0, steps[-1])
    elif (plan.get("take") == "Bounce" or plan["energy"] > 1.1) and slot == 2:
        steps = (*steps, 14) if steps[-1] <= 12 else (0, 3, 6, steps[-1])
    return steps


# Quarter-note anchors stay put. The Bay accents the offbeats, Soul lays
# them back, and the two faster lanes differ in where the eighths lean.
_HATS = {
    "bay":   (78, 73, 60, 85, 70, 74, 59, 79),
    "soul":  (88, 58, 73, 64, 83, 54, 77, 62),
    "bars":  (91, 60, 78, 53, 79, 68, 83, 57),
    "orbit": (92, 62, 84, 67, 81, 57, 87, 64),
}


def _hands(plan, bar, lane, switch, turn, cut):
    """A single hand pattern per bar. Fills replace strokes in that hand."""
    verse = bar.role == "Verse"
    pre = bar.role == "Pre-Hook"
    sparse = (verse and bar.i < 4 or bar.role in ("Intro", "Outro", "Bridge")
              or plan["energy"] < .8 or plan.get("take") == "Space")
    fills = plan["rhythm"]["fills"]
    groove = _groove(plan)
    slot = bar.i % 4
    fast = lane in ("bars", "orbit")
    accents = (8,) if fast and not switch else (4, 12)
    voice = "clap" if lane in ("bay", "orbit") and not switch else "snare"
    soft_snare = rap.steady(plan) and plan["rhythm"].get(
        "soft_snare", plan["sounds"].get("chords") == "live:stage73")
    if soft_snare:
        voice = "snare"
    lag = {"bars": 2, "orbit": 9, "soul": 24, "bay": 11}[lane]
    delay = min(.15, lag * plan["humanize"] * plan["bpm"] / 15000)
    back = [(s + delay, voice, 82 if soft_snare else 112 if s != 4 else 105) for s in accents
            if groove or not pre or bar.i >= bar.size // 2]
    if groove:
        quarters = bar.role == "Bridge" or (plan.get("take") == "Space" and slot % 2)
        ticks = range(0, 16, 4 if quarters else 2)
        if not sparse and not pre:
            if lane == "bay" and slot % 2:
                back.append((13 if turn % 2 else 9, "rim", 53))
            elif lane == "soul":
                back.append(((3, 9, 5, 11)[(slot + turn) % 4], "snare", 39))
    elif lane == "bay":
        # Let the clap occupy the quarter. A rim answers in the hole.
        ticks = (2, 6, 10, 14) if sparse or not slot % 2 else (0, 2, 6, 8, 10, 14)
        if slot % 2 and not sparse:
            back.append((13 if turn % 2 else 9, "rim", 53))
    elif rap.steady(plan):
        ticks = tuple(range(0, 16, 2))
        if bar.role=="Bridge" or plan.get("take")=="Space" and slot%2:
            ticks = ticks[::2]
    elif lane == "orbit":
        # Rotate the missing pair around a fixed half-time clap.
        ticks = ((0, 2, 6, 10, 12), (2, 4, 6, 12, 14), (0, 4, 10, 12, 14),
                 (0, 2, 4, 6, 10, 14))[(turn + slot) % 4]
        if switch:
            ticks = (2, 6, 10, 14)
        elif sparse:
            ticks = ticks[::2]
    else:
        ticks = tuple(range(0, 16, 2))
        if lane == "soul":
            if not sparse:
                back.append(((3, 9, 5, 11)[(slot + turn) % 4], "snare", 39))
        elif slot == 2 or sparse:
            ticks = (0, 2, 6, 10, 12, 14)
    if pre:
        ticks = tuple(range(0, 16, 4 if bar.i < bar.size // 2 else 2))
    hats = []
    for s in ticks:
        loose = plan["swing"] * .47 if lane == "soul" and s % 4 == 2 else 0
        opened = not sparse and not pre and (
            (slot == 1 and s == 14) or (bar.final_hook and slot == 2 and s == 6))
        vel = 71 if opened else 80 if s % 4 == 0 or lane == "bay" and s == 6 else 54
        if groove and not opened:
            vel = _HATS[lane][s//2]
        elif rap.steady(plan) and not opened:
            vel = (92, 62, 84, 67, 81, 57, 87, 64)[s//2]
        hats.append((s + loose, "openhat" if opened else "hat", vel - 9 * sparse))

    # An interior answer leads into the backbeat. Keep section-end fills
    # separate so a four-bar loop gets the same controls as a long verse.
    answer = fills in ("auto", "more") and slot == 1 and not sparse
    steady = rap.steady(plan)
    if steady and fills=="auto" and (not groove or bar.size > 4):
        answer = False
    tail = fills != "off" and (bar.last or fills != "less" and slot == 3)
    if balance.automatic(plan) and fills == "auto" and plan["density"] != "full" and bar.size > 4:
        # A roll announces an arrival. Repeating it every second bar masks a vocal.
        answer = answer and not verse and (turn + bar.phrase) % 3 == 0 and plan["density"] != "open"
        tail = tail and (bar.last or not answer and not verse and (turn + bar.phrase) % 3 == 1)
    extra = fills == "more" and slot == 2
    # An early vocal stop is a rest, not an invitation to move the fill
    # onto the backbeat. On a full bar the last roll resolves onto one.
    if cut >= (16 if groove else 4) and (tail or answer or extra):
        # Even start times keep the triplet group straight under swing.
        start = 2 * int(cut // 2) - 2 if tail else 6 if answer else 10
        hats = [hit for hit in hats if not start <= hit[0] < start + 2]
        # Distinguish a vocal line ending from the payoff into a chorus.
        # Keep one stroke per hand and leave the backbeat in place.
        ending = (plan["rhythm"]["seed"]//6 + bar.phrase + bar.visit) % 4
        if steady and tail and bar.size>4 and not bar.last and ending!=0:
            if ending==1:
                hats.extend([(start,"hat",70),(start+1,"hat",49)])
            elif ending==2:
                hats.append((start,"openhat",62))
            else:
                hats.append((start,"hat",60))
                back.append((start+1,"rim",49))
        elif fast:
            # Bars drives into the snare, Orbit lets an isolated roll decay.
            if not groove and lane == "orbit" and answer and not rap.steady(plan):
                hats = [hit for hit in hats if hit[0] != 4]
            hats.extend((round(start + j * 2 / 3, 4), "hat", v)
                        for j, v in enumerate((75, 43, 64)))
        else:
            if lane == "soul":
                hats.append((start, "hat", 69))
                back.append((start + 1, "snare", 56))
            elif tail:
                hats.append((start, "openhat", 69))
                back.append((start + 1, "rim", 56))
            elif groove:
                hats.extend([(start, "hat", 73), (start + 1, "hat", 48)])
            else:
                hats.append((start + 1, "hat", 58))
    if steady and not sparse and not pre and fills in ("auto","more") and slot==0 and bar.phrase%2:
        # A quiet sixteenth leads into the same quarter-note accent.
        hats.append((3,"hat",48))
    if bar.role == "Hook" and not bar.i:
        hats.append((0, "crash", 78 if bar.final_hook else 57))
    return hats + back


def _kit(plan, bar, lane, cut):
    seed = plan["rhythm"]["seed"]
    turn = seed // 4 + plan["rap"]["seed"] + bar.phrase + bar.visit + (bar.role == "Loop B")
    switch = beat_switch.double_time(plan, bar)
    written = _feet(plan, bar, lane, switch, turn)
    feet = _phrase(plan, bar, lane, written)
    hands = _hands(plan, bar, lane, switch, turn, cut)
    if flow.mode(plan):
        hands = flow.hands(plan, bar, hands)
    hits = [(s, "kick", 119 if not s else 96 if s >= 13 else 110) for s in feet]
    if (len(feet) == 4 and flow.mode(plan) == "float" and production_mix.turns(plan)
            and flow.slot(bar) == 0 and bar.role in ("Hook", "Loop", "Loop A")):
        hits[2] = (feet[2], "kick", 83)
    if len(feet) == 3 and bar.i % 2 and production_mix.swing_pair(plan, bar):
        hits[1] = (feet[1], "kick", 84)
    if feet != written and len(feet) >= 2 and bar.i % 2 and feet[1] < 8:
        hits[1] = (feet[1], "kick", 91)
    # Keep a ghost out of the way of a foot accent or a written fill.
    hands.sort(key=lambda hit: -hit[2])
    for s, voice, v in hands:
        if voice in ("snare", "rim") and v < 70:
            anchor = plan["rhythm"].get("backbeat_anchor") == 1 and abs(s-8) < .16
            if any(t == s and (name in ("snare", "rim") or name == "kick" and not anchor)
                   for t, name, _ in hits):
                continue
        hits.append((s, voice, v))
    rng = random.Random(seed ^ (bar.i + 331 * bar.visit))
    gain = 1 + .24 * (plan["energy"] - 1) + .28 * (bar.energy - 1)
    if bar.role == "Pre-Hook":
        gain *= (.76 + .24 * (bar.i+1) / bar.size if _groove(plan)
                 else .54 + .44 * bar.i / bar.size)
    swing = swing_for(plan)
    # Spend the original draws even when a kick rests. An added accent
    # has its written strength; the hands keep their recorded dynamics.
    accents = ({s: rng.uniform(-9, 9) for s in written if apply_swing(s, swing) < cut}
               if feet != written else None)

    def touch(s, name):
        if accents is not None and name == "kick":
            return accents.get(s, 0.)
        return rng.uniform(-9, 9)

    return sorted((s, name, _velocity(gain * v + touch(s, name) * plan["humanize"]))
                  for s, name, v in hits if apply_swing(s, swing) < cut)


def _float_answer(plan, bar, kicks, seed):
    """Play the opening pedal, a second accent, or a pickup into the long answer."""
    if ((plan.get("design") or {}).get("float_bass") != 1 or not production_mix.turns(plan)
            or bar.role == "Verse" or bar.last or not plan["rhythm"]["sub"]
            or plan["density"] == "open" or plan["energy"] < .8 or plan.get("instrument_clip")
            or plan["sounds"].get("drums") == "kit:ref" or kicks[0][0] != 0):
        return kicks[:1]
    # Keep a motif for the first four bars. In the back half, give a held
    # call an answer or let a busy opening breathe. A fresh bass take has
    # its own accent choice, independent of the kick and the soloist.
    shape = random.Random(seed ^ 0xB45E).randrange(8)
    if flow.slot(bar) == 4:
        shape = (shape + 4) % 8
    if bar.visit and bar.final_hook:
        shape = (shape + 1) % 8
    if shape < 3:
        return kicks[:1]
    # On a double, leave the grace stroke to the kick. The sub is always
    # under the actual offbeat or the last strong accent of the bar.
    return [kicks[0], kicks[1] if shape < 5 else kicks[-1]]


def _bass(plan, bar, lane, source, kicks, degree, dest, cut):
    rhythm = plan["rhythm"]
    feel = flow.mode(plan)
    sub = rhythm["sub"]
    mode = rhythm["bass"]
    if mode == "auto":
        mode = {"Bounce": "bounce", "Space": "space"}.get(plan.get("take"), mode)
    seed = rhythm.get("bass_seed", rhythm["seed"])
    rng = random.Random(seed ^ (bar.i + 117 * bar.visit + 493))
    phrase = seed + bar.phrase + bar.visit + (bar.role == "Loop B")
    # Allow a kick to land in the decay of a held sub, or let it answer
    # completely alone after the short west coast stab.
    if mode == "space":
        kicks = kicks[:1]
    elif mode == "auto" and len(kicks) > 1:
        if feel and bar.role in ("Verse", "Hook", "Loop", "Loop A", "Loop B"):
            # A held note lets an intervening kick speak alone. Shorter
            # doubles answer the rapper's second line and the returning hook.
            i = flow.slot(bar)
            if feel == "float" and i in (0, 4):
                kicks = _float_answer(plan, bar, kicks, seed)
            elif feel == "push" and i in (0, 2, 6):
                kicks = kicks[:3]
            elif feel == "swing" and len(kicks) == 3 and production_mix.swing_pair(plan, bar):
                # Two bass strokes under three feet. Sometimes let the kick
                # speak alone on the offbeat, sometimes on the pickup.
                # A requested slide still needs the last kick of the pair.
                late = (seed ^ (seed >> 3) ^ bar.visit) % 2
                if late or i == 1 and plan["glide"] >= .6:
                    kicks = [kicks[0], kicks[-1]]
                else:
                    kicks = kicks[:2]
            elif feel == "late" or i in (1, 3, 5, 7):
                kicks = [kicks[0], kicks[-1]]
            else:
                kicks = kicks[:2]
        elif _groove(plan):
            # Keep the recurring bass rhythm under the call even when the
            # last kick changes. The switch arrangement has a long 808.
            if lane == "orbit" and not rap.steady(plan) and not bar.i % 2:
                kicks = kicks[:1]
            elif bar.i % 2 and (bar.final_hook or bar.role == "Verse" and bar.visit):
                # The returning player's answer leans into the last kick
                # and can use it to approach the next chord.
                kicks = [kicks[0], kicks[-1]]
            else:
                kicks = kicks[:2]
        elif rap.steady(plan):
            if len(kicks)>2 and bar.i%4==2 and (bar.role=="Verse" or bar.role.startswith("Loop")):
                kicks = [kicks[0], kicks[-1]]
        elif lane == "orbit" and bar.i % 4 == 0:
            kicks = kicks[:1]
        elif lane == "bars" and len(kicks) > 2:
            # The last kick answers a clipped bass double on some phrases.
            early = (phrase + bar.i) % 3 == 0 and not bar.final_hook
            kicks = [kicks[0], kicks[1] if early else kicks[-1]]
        elif lane == "orbit":
            kicks = [kicks[0], kicks[-1]]
        elif len(kicks) > 2 and (bar.i + phrase) % 2 == 0:
            kicks = [kicks[0], kicks[-1]]

    def pitch(step):
        return 29 + (theory.degree_pitch(plan["root"], plan["scale"], step, 1) - 29) % 12

    # The editor shifts both source patterns by octave. Keep that register
    # when the arrangement replaces a chord or writes a passing note.
    index = (bar.i + (4 if bar.role == "Loop B" else 0)) % plan["loop_bars"]
    original = plan["progression"][index % len(plan["progression"])]
    shift = 12 * round((source[0][2] - pitch(original)) / 12)

    def register(note):
        # Preserve the pitch class when the transpose control reaches a limit.
        return theory.in_register(note + shift)

    root, target = pitch(degree), pitch(dest)
    swing = swing_for(plan)
    result = []
    for j, (s, v) in enumerate(kicks):
        last = j == len(kicks) - 1
        end = cut if last else kicks[j + 1][0]
        stop = cut if last else apply_swing(end, swing)
        gap = min(end - s, stop - apply_swing(s, swing))
        note, glide = root, None
        floating = (j and last and mode == "auto" and feel == "float" and flow.slot(bar) in (0, 4)
                    and bar.role in ("Hook", "Loop", "Loop A", "Loop B"))
        if floating:
            if s >= 9 and gap >= 1.8 and rng.random() < plan["glide"]:
                note = root + 12 if root == target else root
                glide = target
        elif j and last and s >= 9 and bar.i % 2 and (not rap.steady(plan) or bar.i%4==3):
            # Approach the actual next chord, including at a custom loop seam.
            if sub and gap >= 1.5 and rng.random() < plan["glide"]:
                note = root + 12 if root == target else root
                glide = target
            elif lane == "soul":
                step = 1 if target <= root else -1
                note = pitch(dest + step)
                if note == root:
                    note = pitch(dest - step)
                if note < target - 6:
                    note += 12
            elif (phrase + bar.i) % 3:
                note = pitch(degree + 4) if lane == "bay" else root + 12
        elif j and mode == "auto" and feel in ("late", "push") and flow.slot(bar) in (2, 6):
            # A close double is one bass gesture. Reserve the high
            # octave for a separated answer or a deliberate slide.
            close = production_mix.phrasing(plan) and s-kicks[j-1][0] <= 3
            note = root + 12 if last and not close else root
            if sub and last and gap >= 2 and rng.random() < plan["glide"]:
                if note != root:
                    glide = root
        elif j and lane in ("bay", "soul"):
            if last and j > 1:
                note = root + 12 if lane == "bay" and phrase % 2 else root
            else:
                note = pitch(degree + (2 if lane == "soul" and phrase % 2 else 4))
                if note < root - 4:
                    note += 12
        elif j and mode == "bounce" and (j + phrase) % 2:
            note = root + 12

        gate, limit = {"bay": (.65, 4.2), "soul": (.79, 7.5),
                       "bars": (.71, 6.4), "orbit": (.95, 15.5)}[lane]
        if rap.steady(plan):
            gate, limit = .91, 7.6
            if s < 8 and end > 8:
                limit = min(limit, 7.9 - s)
        if mode == "auto" and feel:
            gate, limit = production_mix.bass_gate(plan, bar, j, s, gap)
            if floating:
                # Keep the low tone present through the clap and carry
                # a slide almost to the next downbeat.
                gate, limit = (1., 7.) if glide else (.98, 8.5)
        if mode == "space":
            gate, limit = .94, 15
        elif mode == "bounce":
            gate, limit = .56, 3.3
        if j and not glide:
            gate *= .86
        width = rng.uniform(.93, 1.03)
        duration = min(gap - .04, gap * gate * width, limit * width)
        vel = .84 * v + (4 if j else 8) + plan["humanize"] * rng.uniform(-6, 6)
        if sub:
            duration = sub_bass.pickup_gate(plan, duration, gap)
            if not duration:
                continue
        if floating:
            vel *= .94
        result.append((s, round(duration, 4), register(note), _velocity(vel),
                       register(glide) if glide is not None else None))
    return result


def play(plan, bar, source, degree, dest, drums_on, bass_on, next_role):
    lane = plan["rap"]["lane"]
    if drums_on and _groove(plan):
        cut = _phrase_end(plan, bar, lane, next_role)
    else:
        cut = _cut(bar, lane, next_role) if drums_on and not rap.steady(plan) else bar.cut
    kit = _kit(plan, bar, lane, cut) if drums_on else []
    kit = drumcraft.backbeat_phrase(plan, bar, kit, cut)
    kit = drumcraft.shape(plan, bar, kit, cut, next_role)
    if (plan.get("sketch") or {}).get("follow"):
        from .reinterpret import pocket
        kit = pocket(plan,bar,kit,cut)
    kit, pickup = interplay.kick_turn(plan, bar, kit, cut, next_role)
    kit = balance.feet(plan, bar, kit)
    if pickup is not None and not any(t == pickup and v == "kick" for t, v, _ in kit):
        pickup = None
    if not bass_on or not source or not cut:
        return kit, []
    if "bass" in plan.get("edited_parts", ()):
        return kit, list(source)
    kicks = [(s, v) for s, name, v in kit if name == "kick"]
    if not drums_on:
        kicks = [(0, 91)]
        if bar.i % 2 and cut >= 14:
            kicks.append((11, 77))
    low = _bass(plan, bar, lane, source, kicks, degree, dest, cut)
    return kit, interplay.bass_turn(plan, low, pickup, degree, dest, cut)
