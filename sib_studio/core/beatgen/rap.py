"""Original rap arrangements. Times are sixteenths, before swing and player feel."""
from __future__ import annotations

import random
import re

from . import phrases, production, theory as T


_BEAT = re.compile(
    r"\b(?:"
    r"(?:rap|hip[ -]?hop|trap|boom[ -]?bap|west coast|808s?) (?:type )?"
    r"(?:instrumentals?|beats?(?![ -]switch))"
    r"|(?:instrumentals?|beats?) (?:for |in the style of )?(?:melodic |hard |atmospheric |psychedelic |modern )?"
    r"(?:rap|hip[ -]?hop|trap|boom[ -]?bap|west coast|808s?)"
    r")\b", re.I)


def full_beat(text):
    """A requested rap beat or instrumental normally needs room to record verses."""
    return bool(_BEAT.search(text or ""))


def atmosphere(text):
    """A requested mood can narrow the automatic player and tempo choices."""
    if not re.search(r"\b(?:trap|rap|hip[ -]?hop)\b", text or "", re.I):
        return None
    if re.search(r"\b(?:psychedelic|hazy|spacey|spaced[ -]out|trippy|atmospheric (?:melodic )?trap)\b", text, re.I):
        return "late"
    # Keep the description attached to the genre. A dark piano in a
    # boom-bap beat or a roomy reverb on a snare shouldn't set its tempo.
    if re.search(r"\b(?:late[ -]night|moody|nocturnal|intimate|atmospheric|"
                 r"(?:melodic|dark|ambient|spacious|wavy|dreamy|modern)"
                 r"(?:[ ,]+(?:and |& )?(?:slow|smooth|melodic|dark|ambient|spacious|wavy|dreamy|modern)){0,2}"
                 r" (?:rap|hip[ -]?hop)|(?:ambient|spacious) trap)\b", text, re.I):
        return "float"


def scene(text, direction):
    """Separate the placement of the players from the drummer's requested flow."""
    if direction:
        return {"night": "close", "haze": "space"}.get(direction)
    if re.search(r"\b(?:intimate|nocturnal|late[ -]night|after[ -]hours)\b", text or "", re.I):
        return "close"
    if atmosphere(text) == "late" or re.search(r"\b(?:atmospheric|spacious|ambient|dreamy)\b", text or "", re.I):
        return "space"


def _reference(text):
    text = production.reference_text(text)
    for lane, words in (
        ("bay",r"g[- ]?eazy|bay lights|bay area"),
        ("soul",r"j\.? ?cole|crate soul|soul rap"),
        ("bars",r"joyn?er(?: lucas)?|cut time|technical rap|fast rap"),
        ("orbit",r"travis scott|night orbit|space trap"),
    ):
        if re.search(r"\b(?:"+words+r")\b", text,re.I):
            return lane, None
    color = production.color_hint(text)
    return (production.COLORS[color].lane, color) if color else (None, None)


def reference_lane(text):
    return _reference(text)[0]


def design(text, style, direction, seed):
    from . import backbeat, hi_hats
    text = backbeat.style_text(hi_hats.style_text(text))
    wanted, color = _reference(text)
    # These hints fill an unspecified band. A producer direction or another
    # genre overrides them, even if it shares the same phrase writer.
    if color and (direction or style != {"bay":"westcoast", "bars":"trap",
                                          "soul":"boombap", "orbit":"melodic_trap"}[wanted]):
        wanted = color = None
    if direction in ("night", "haze") and style in ("trap", "melodic_trap"):
        wanted = wanted or "orbit"
    if direction and not wanted:
        return None
    if style=="trap":
        lane = wanted if wanted in ("orbit","bars") else (
            "bars" if re.search(r"\b(fast|aggressive|hard|double time)\b",text or "",re.I)
             else "orbit" if atmosphere(text) or seed%3 else "bars")
    else:
        lane={"boombap":"soul","westcoast":"bay","melodic_trap":"orbit"}.get(style)
    if lane:
        intro = random.Random(seed ^ 0x526A).choice(("quick","original","original","staged"))
        if re.search(r"\b(quick intro|one[ -]bar pickup)\b",text or "",re.I):
            intro="quick"
        elif re.search(r"\bstaged intro\b",text or "",re.I):
            intro="staged"
        switch = direction == "switch" or (not production.steady_groove(text)
                 and re.search(r"\b(beat[ -]switch|double[ -]time)\b", text or "", re.I))
        version = 2 if lane=="orbit" and not switch else 1
        low_break = bool(re.search(r"\bbass break\b",text or "",re.I))
        low_break |= version==1 and (lane=="orbit" or seed%3==0)
        result = dict(version=version,lane=lane,seed=seed,intro=intro,low_break=low_break,
                      phrasing=1 if switch else 2)
        if color:
            result["color"] = color
        return result


def steady(plan):
    settings = plan.get("rap") or {}
    return settings.get("lane")=="orbit" and settings.get("version")==2


def anthem_progression(scale, seed, bars=8):
    """Four-chord anthemic guitar-trap loops with a subtle second-half turnaround lift."""
    if scale == "major":
        options = ((0, 4, 5, 3), (0, 4, 3, 5), (1, 4, 0, 3), (3, 0, 5, 4), (0, 5, 3, 4))
    else:
        options = ((0, 5, 2, 6), (0, 3, 5, 4), (5, 3, 0, 4), (0, 6, 5, 4))
    rng = random.Random(seed ^ 0x9057A)
    head = list(rng.choice(options))
    if bars <= 4:
        return head[:bars]
    # Expand cleanly to 8 bars with an anthemic lift on the final turnaround bar.
    tail = list(head)
    if scale == "major" and tail[-1] != 4:
        tail[-1] = 4 if tail[-2] != 4 else 5
    elif scale != "major" and tail[-1] not in (4, 6):
        tail[-1] = 6 if tail[-2] != 6 else 4
    return (head + tail)[:bars]


def vamp(scale, seed):
    """Two bars at home or a four-chord descent. Avoid diminished bass landings."""
    if scale == "major":
        options = ((0,0,3,3), (0,0,5,4), (0,5,3,4), (0,4,5,3))
    elif scale == "dorian":
        options = ((0,0,3,3), (0,0,6,3), (0,6,3,6), (0,3,2,6))
    elif scale in ("phrygian","harmonic minor"):
        options = ((0,0,5,5), (0,0,3,3), (0,3,5,3))
    else:
        options = ((0,0,5,5), (0,3,5,4), (0,0,5,6), (0,2,6,3), (0,5,2,6),
                   (0,5,3,4), (0,6,5,6), (0,0,6,4), (0,0,3,5), (0,3,0,6))
    return list(random.Random(seed ^ 0x9A13).choice(options))


def automatic(plan):
    return (plan.get("rap") and plan.get("length")=="auto_song" and
            not plan.get("custom_sections") and not plan.get("reference"))


def thin_rhythm(plan,bar,kit,low):
    """Let the backbeat carry a break without moving any surviving hits."""
    if not automatic(plan) or {"drums","bass"}.intersection(plan.get("edited_parts",())):
        return kit,low
    if plan.get("director") and bar.role in ("Intro", "Verse"):
        from . import director_rhythm
        if director_rhythm.measured_entry(plan, bar):
            return kit,low
    if bar.role=="Intro" and plan["rap"].get("intro")=="staged":
        if bar.i<4:
            return [],[]
    elif (bar.role=="Verse" and not bar.visit and plan["rap"].get("low_break")
            and bar.i//4==(1 if bar.size>=12 else 0)):
        if ((plan.get("design") or {}).get("phrase_development") == 1
                and not re.search(r"\bbass break\b", plan.get("idea") or "", re.I)):
            # Keep the first bar, breathe on the second, then bring the
            # low end back as a single paired accent before playing out.
            if bar.i % 4 in (0, 3):
                return kit,low
            if bar.i % 4 == 2 and low and low[0][-1] is None:
                return [hit for hit in kit if hit[1]!="kick" or abs(hit[0]-low[0][0]) < .36],low[:1]
    else:
        return kit,low
    return [hit for hit in kit if hit[1]!="kick"],[]


def phrase_cut(plan,sections):
    """Shared gap in the backing only. Return boundaries in sixteenths."""
    if (not automatic(plan) or plan["rap"]["lane"] not in ("bay","soul") or
            {"chords","melody","counter"}.intersection(plan.get("edited_parts",()))):
        return None
    start=0
    for role,size,*_ in sections:
        if role=="Hook" and size>=4:
            pickup=(start+3)*16+14
            return pickup-2,pickup
        start+=size


# Choose the foreground, accompaniment and answer together. A short, percussive
# voice leaves room for a reed or a bowed reply, and vice versa.
_TRIOS = {
    "bay": (("clavi", "fmkeys", "sax"), ("clean", "clavi", "trumpet"),
            ("pizz", "grand", "clean"), ("fmkeys", "pizz", "flute")),
    "bars": (("grand", "pizz", "horn"), ("pizz", "piano", "solo"),
             ("piano", "cello", "harp"), ("clavi", "strings", "grand")),
    "orbit": (("harp", "strings", "flute"), ("dantranh", "cello", "vibes"),
              ("vibes", "fmkeys", "clean"), ("clean", "strings", "harp"),
              ("flute", "stage73", "nylon"), ("stage73", "steelgtr", "cello")),
    "soul": (("vibes", "piano", "sax"), ("trumpet", "fmkeys", "jazzgtr"),
             ("jazzgtr", "grand", "flute"), ("sax", "fmkeys", "vibes")),
}


def band(rap, mood=None, *, hybrid=False):
    mood = {"close": "float", "space": "late"}.get(rap.get("scene"), mood)
    choices = _TRIOS[rap["lane"]]
    color = production.COLORS.get(rap.get("color"))
    if color and not mood:
        choices = color.trios
    elif rap["lane"] == "orbit" and mood == "float":
        choices = (("clean", "stage73", "grand"), ("grand", "nylon", "strings"),
                   ("vibes", "stage73", "harp"), ("jazzgtr", "fmkeys", "flute"),
                   ("stage73", "clean", "glass"), ("harp", "grand", "cello"))
        if hybrid:
            choices += (("synth:tapekeys", "clean", "grand"), ("nylon", "synth:drift", "vibes"),
                        ("clean", "stage73", "synth:silk"),
                        ("felt", "synth:halo", "clean"), ("nylon", "felt", "synth:velvet"),
                        ("jazzgtr", "felt", "synth:vapor"), ("synth:alloy", "stage73", "nylon"))
    elif rap["lane"] == "orbit" and mood == "late":
        choices = (("dantranh", "strings", "vibes"), ("harp", "cello", "glass"),
                   ("glass", "fmkeys", "clean"), ("flute", "strings", "pizz"),
                   ("clean", "organ", "harp"), ("pizz", "stage73", "dantranh"))
        if hybrid:
            choices += (("synth:prism", "cello", "glass"), ("flute", "synth:drift", "harp"),
                        ("synth:silk", "nylon", "glass"),
                        ("synth:prism", "synth:velvet", "cello"), ("glass", "synth:halo", "felt"),
                        ("synth:alloy", "synth:drift", "flute"), ("synth:vapor", "synth:halo", "glass"),
                        ("synth:vapor", "nylon", "synth:alloy"), ("synth:alloy", "strings", "cello"))
    trio = random.Random(rap["seed"] ^ 0xB49A).choice(choices)
    return {part: key if ":" in key else "live:" + key
            for part, key in zip(("melody", "chords", "counter"), trio)}


def _rhythms(lane, rng):
    """Build an opening, reply and cadence. Odd bars end early for the second player."""
    pick = rng.choice
    if lane == "bay":
        # Two short jabs against the backbeat, then a delayed payoff.
        start = pick((0, 2, 3))
        call = (start, start + pick((2, 3)), pick((9, 10, 11, 14)))
        return call, (pick((0, 2)), pick((6, 7))), (3, 5, 8)
    if lane == "bars":
        # A double attack on one key, a jump, and a clipped snare response.
        start = pick((0, 0, 2, 3))
        call = (start, start + pick((1, 2)), pick((6, 7)), pick((10, 11, 13)))
        return call, (0, 3, pick((5, 6))), (pick((0, 2)), 6)
    if lane == "orbit":
        # Sustain the first note through the kick syncopation. Occasionally
        # catch a second echo on the other side of the half-time clap.
        call = (pick((0, 2, 3, 4)), pick((6, 7, 9, 10, 11)))
        if rng.random() < .45:
            call += (pick((12, 14)) if call[-1] < 11 else 14,)
        return call, (pick((0, 2, 4, 6)),), (0, 6)
    # A small pickup into a long note, the last chop sits behind the snare.
    start = pick((0, 2, 3))
    turn = pick((6, 7, 8))
    return (start, turn - 1, turn, pick((10, 11, 13))), (0, 3, 6), (2, 7)


def _orbit_hook(pcs, source, rng, scale):
    # A long call, two short connected notes, then a held response. Keep the
    # rhythmic signature on the repeat even when the underlying chord moves.
    call, reply = rng.choice((((0, 6, 10), (0, 6)), ((0, 2, 6), (0, 4)),
                              ((0, 2, 4), (0, 8)), ((2, 6, 8), (0, 4)),
                              ((2, 10, 12), (0, 6)), ((0, 6, 8), (2, 6)),
                              ((0, 10, 12), (0, 4)), ((0, 10, 14), (0, 6))))
    home = phrases.nearest(69 + source[0][0] % 6, pcs[0], 66, 76)
    direction = -1 if home >= 73 else rng.choice((-1, 1))
    result = []
    for i, chord in enumerate(pcs):
        steps = reply if i%2 else call
        turn = -1 if i%8 in (4,5) else 1
        peak = home + (3 * direction if i%8 in (4,5) else 0)
        first = phrases.nearest(peak, chord, 65, 79)
        aim = first + turn * direction * (4 if i%4 != 3 else -3)
        last = phrases.nearest(aim, chord - {first%12} or chord, 64, 79)
        if i%2:
            pitches = (last, first) if i%4 == 1 else (first, last)
        else:
            middle = phrases.nearest((first+last)/2, scale - {first%12,last%12} or chord, 63, 80)
            pitches = (first, middle, last)
        for j, (step, note) in enumerate(zip(steps,pitches)):
            stop = steps[j+1]-.1 if j+1<len(steps) else (12 if i%2 else 15.4)
            vel = (91 if not j else 73 if j+1<len(steps) else 84) + rng.randint(-3,3)
            result.append((16*i+step, round(stop-step,2), note, vel))
    return result


def _hook_meter(lane, kick, response, rng):
    """Share an accent with each half of the kick figure, then leave beat four open."""
    hit = kick[1]
    if lane=="bars":
        turn = rng.choice((6 if hit < 5 else 8, min(10, kick[2])))
        start = (0, hit, turn, rng.choice([t for t in (10, 11, 12, 14) if t-turn >= 2]))
        answer = rng.choice(((0,2,6), (0,4,6), (0,3,6)))
    elif lane=="bay":
        start = (rng.choice((0, 0, 2)) if hit >= 6 else 0, hit, rng.choice((9, 10, 11, 12, 14)))
        answer = rng.choice(((2,6), (0,4), (0,6)))
    elif lane=="soul":
        # A light approach to the chopped sample on the kick.
        start = (0, hit-1, hit, rng.choice((9,10,12,14)))
        answer = rng.choice(((0,3,6), (2,6), (0,4,6), (0,4), (2,4,7)))
    else:
        # Pick one spacing for the whole phrase. A pickup may shorten
        # beat one, but never displace the kick or the half-time clap.
        start = rng.choice(((0,hit,10), (0,hit,12), (0,hit,10,12),
                            (0,2,hit,10) if hit>=6 else (0,hit,6,10),
                            (2 if hit>=6 else 0,hit,8 if hit<7 else 10)))
        answer = rng.choice(((0,4), (0,6), (0,4,6), (0,2,6), (2,6)))
    # A short answer catches the second kick. If that kick is late, echo
    # its position half a bar earlier so the bass can finish the phrase.
    if lane != "soul" and (len(answer) == 2 or lane == "bars"):
        accent = response[1] % 8
        if 2 <= accent <= 7 and accent not in answer:
            options = [(0, accent), (0, accent, min(9, accent+3))]
            if accent >= 4:
                options += [(2, accent), (0, accent-2, accent)]
            elif lane != "bars":
                options.append((accent, accent+4))
            answer = rng.choice(options)
    closing = rng.choice([r for r in ((0,4), (0,6), (0,2,4), (0,6,8)) if r!=answer])
    return start, answer, closing


def _sentence(lane, pcs, source, rng, scale, kick, response, meter=None, scene=None):
    """Two-bar idea, restatement, a higher development and a return home."""
    call, answer, close = meter or _hook_meter(lane, kick, response, rng)
    tones = [m for m in range(128) if m%12 in scale]
    first = source[0][0]
    home = phrases.nearest(66+(first-66)%10, pcs[0], 64, 75)
    if scene == "close":
        home = phrases.nearest(63+(first-63)%6, pcs[0], 61, 70)
    elif scene == "space":
        home = phrases.nearest(69+(first-69)%6, pcs[0], 67, 75)
    up = next((1 if n>first else -1 for n in source[0] if n!=first), 1)
    if home>=74:
        up = -1
    cell = rng.choice(((0,1,2,1), (0,2,1,0), (0,1,0,-2), (0,2,0,-1), (0,3,2,1)))
    if lane=="bars":
        cell = rng.choice(((0,0,2,1), (0,0,3,2), (0,0,2,0), (0,0,-2,-1)))
    elif lane=="soul":
        cell = rng.choice(((0,1,2,0), (0,1,2,1), (0,-1,0,2), (0,2,1,-1)))
    call_shape = tuple(up*n for n in cell)
    reply_shape = rng.choice(((up,0,-up), (2*up,0,up), (0,-2*up,-up)))
    rise = rng.choice((2,3)) if home<73 else -2
    last = home
    out = []
    for i, chord in enumerate(pcs):
        pos = i%8
        cadence = i%4==3
        end = i==len(pcs)-1
        rhythm = close if cadence else answer if pos%2 else call
        shape = (up,0,-up) if cadence else reply_shape if pos%2 else call_shape
        if pos==5:
            rhythm = answer[:2]
        anchor = home+(rise if pos in (4,5) else 0)
        center = tones.index(phrases.nearest(anchor, chord, 61, 78))
        goals = [tones[center+n] for n in shape[:len(rhythm)]]
        if cadence:
            # Leave a question at the midpoint. At the end aim for a
            # common tone or the shortest step back to the opening note.
            target = out[0][2] if end else home+3*up
            goals[-1] = phrases.nearest(target, chord, 60, 81)
            approach = 1 if rhythm[-2]%4 else 2
            goals[-2] = tones[tones.index(goals[-1]) + (approach if end else -approach*up)]
        line = phrases._voice(goals, rhythm, chord, tones, last, sung=True, land=cadence)
        if pos in (1, 5):
            # Keep the double attack on the call, even over a static vamp.
            # Give the answer a destination beyond those same two pitches.
            line = phrases.shape_answer([m for t, _, m, _ in out if t >= (i-1)*16], line, chord)
        for j, (step, pitch) in enumerate(zip(rhythm,line)):
            final = j==len(line)-1
            stop = (12 if i%2 else 15) if final else rhythm[j+1]
            gap = stop-step
            length = {"bars":1.55, "bay":2.15, "soul":3.45, "orbit":6.6}[lane]
            if final and i%2:
                length = 6.3 if cadence else 4.65
            elif final and lane=="orbit":
                length = 4.7
            soft = lane=="soul" and not i%2 and j==1
            strength = 62 if soft else 94 if not j else 88 if step==kick[1] else 83 if final else 75
            vel = strength + rng.randint(-3,3) - 4*(i%2)
            duration = min(length,gap*(.94 if lane=="orbit" else .85))
            out.append((i*16+step,round(duration,3),pitch,vel))
        last = line[-1]
    return out


def hook(rap, notes, chords, bars, scale=(), *, develop=False):
    """Rescore the take's contour as a two-bar call, its variation and a turnaround."""
    if not notes or not chords or not bars:
        return notes
    lane = rap["lane"]
    rng = random.Random(rap["seed"] ^ 0xAFF1)
    call, reply, cadence = _rhythms(lane, rng)
    pcs = phrases.harmony(chords, bars)
    source = [[m for t, _, m, _ in notes if t // 16 == i] for i in range(bars)]
    if not source[0] or not all(pcs):
        return notes
    if rap.get("phrasing")==2 and scale:
        from .rap_drums import kick_pair
        from . import flow
        seed = rap.get("kick_seed", rap["seed"])
        key = flow.mode({"rap": rap})
        kick, response = flow.pair(key, seed) if key else kick_pair(lane, seed, steady({"rap":rap}))
        meter = None
        if develop and lane == "orbit" and key in ("late", "float", "swing"):
            meter = flow.instrument_rhythm(key, kick, response, rap["seed"])
        # A swing call already has its own register and double attack.
        placement = rap.get("scene") if key in ("float", "late") else None
        return _sentence(lane, pcs, source, rng, set(scale), kick, response, meter, placement)
    if rap.get("version")==2 and lane=="orbit":
        return _orbit_hook(pcs,source,rng,set(scale))

    first = source[0]
    home = first[0]
    # Borrow the opening interval of this particular take, including direction.
    leap = next((m - home for m in first if m != home), rng.choice((-4, 4)))
    sign = 1 if leap > 0 else -1
    leap = sign * min(7, max(3, abs(leap)))
    if lane == "orbit":
        leap = sign * max(5, abs(leap))
    if home > 74 or lane == "orbit" and home > 70:
        home -= 12
    gate = {"bay": 1.7, "bars": 1.32, "orbit": 7.8, "soul": 3.3}[lane]
    result = []
    for i, chord in enumerate(pcs):
        pos = i % 8
        timing = call if i % 2 == 0 else cadence if i % 4 == 3 else reply
        if pos == 5:
            timing = tuple(t + 2 for t in reply)
        if pos == 6:
            # Sequence the head, then turn its interval around before the ending.
            timing = call[:3]
        anchor = home + (leap if pos == 6 else 0)
        far = home if pos == 6 else home + leap
        turn = home - sign * (4 if pos in (2, 6) else 2)
        targets = {
            "bars": (anchor, anchor, far, turn),
            "bay": (anchor, far, turn),
            "orbit": (anchor, far, anchor),
            "soul": (anchor, far, far, turn),
        }[lane]
        if i % 2:
            line = source[i] or first
            answer = home + max(-5, min(5, line[0] - first[0]))
            targets = (answer, home - leap, home) if i % 4 == 1 else (turn, home, home)
        for j, step in enumerate(timing):
            end = timing[j + 1] if j + 1 < len(timing) else 11.75 if i % 2 else 15.75
            gap = end - step
            target = targets[j]
            options = chord
            if result:
                last = result[-1][2]
                repeat = lane == "bars" and not i % 2 and j == 1
                if repeat:
                    target = last
                elif j and len(chord) > 1:
                    options = chord - {last % 12}
                target = min(last + 6, max(last - 6, target))
            pitch = phrases.nearest(target, options, 55, 81)
            # The second soul attack is a soft approach to the held note. Use
            # an actual in-key passing tone from the phrase only on weak beats.
            grace = lane == "soul" and i % 2 == 0 and j == 1
            if grace and step % 4:
                goal = phrases.nearest(far, chord, 55, 81)
                pitch = next((m for m in source[i] if 0 < abs(m - goal) <= 2
                              and abs(m - last) <= 7), pitch)
            length = gate
            if i % 2 and j == len(timing) - 1:
                length = max(gate, 3.65)
            elif lane == "bay" and j == 2:
                length = 3.1
            velocity = (96 if not j else 62 if grace else 88 if j == 2 else 78)
            velocity += rng.randint(-4, 4) - 6 * (i % 2)
            duration = min(length, gap * .91, gap - (.48 if step % 2 else .09))
            result.append((16 * i + step, round(duration, 4), pitch, velocity))
    return result


def accompany(plan, bar, degree, keys):
    """Play the supplied voicing. Keep harmony edits and register changes intact."""
    rap = plan.get("rap")
    if not rap or not keys or bar.role == "Outro":
        return None
    lane, i = rap["lane"], bar.i
    verse = bar.role == "Verse"
    second = verse and bar.visit > 0
    breakdown = bar.role in ("Intro", "Bridge", "Pre-Hook")
    # A broken source voicing can double the bass an octave down. Keep
    # the upper occurrence and pick out the guide tones of a seventh chord.
    voices = sorted({k % 12: k for k in sorted(keys)}.values())
    guides = {T.degree_pitch(plan["root"], plan["scale"], degree + n) % 12 for n in (2, 6)}
    shell = [k for k in voices if k % 12 in guides]
    if len(shell) < 2:
        shell = voices[::max(1, len(voices) - 1)]
    high = voices[-2:]
    phase = (rap["seed"] + bar.visit + bar.phrase) % 4
    turn = (i + phase) % 4
    main = shell if verse else voices
    color = rap.get("color") if (plan.get("design") or {}).get("studio_pocket") == 1 else None
    if verse and i % 8 == 7 and lane in ("bars", "soul"):
        return []
    if bar.role == "Bridge" and i < bar.size // 2:
        # Let the answer player carry the first half of the bridge.
        hits = [(0, 11.5, shell, 69)]
    elif lane == "bay":
        hits = [(0, 2.65, main, 84)]
        if second and not i % 2:
            hits = [(3, 1.55, high, 77)]
        if not verse or turn in (1, 3):
            hits.append((7 if turn != 2 else 9, 1.36, shell, 75))
        if not verse and (i % 4 == 2 or bar.final_hook and i % 2):
            hits.append((14, 1.14, high, 68))
    elif lane == "bars" and verse and i % 4 == 3:
        # Stop the chord with the drums before the next run of syllables.
        hits = [(0, 1.8, voices[:1], 76)] if second else []
    elif color == "conversational" and bar.role in ("Verse", "Hook"):
        # Leave a full half bar for a line, then punctuate the reply well
        # clear of the clap. Bring the first half back under the last hook.
        answer = (10, 12, 11, 10)[phase]
        hits = [] if i % 2 and not bar.final_hook else [(0, 2.2, main, 83)]
        if i % 2 or second or bar.final_hook:
            hits.append((answer, 1.36, high, 74))
    elif color == "bass_first" and bar.role in ("Verse", "Hook"):
        # Expose the bass attack before a single upper-shell stroke. Land
        # together on the answering bar, with a pickup into each turnaround.
        if not i % 2:
            hits = [((3, 5, 3, 6)[phase], 1.55, high, 78)]
        else:
            hits = [(0, 2.85, main, 83)]
        if not verse and i % 4 == 2:
            hits.append((13, 1.38, voices[-1:], 69))
    elif color == "anthem" and bar.role in ("Verse", "Hook"):
        # Ringing guitar/keys bed in the verse with a quiet upper answer;
        # driving two-hit anthemic push with turnaround shimmer in the hook.
        if verse:
            if i % 4 == 3:
                hits = [(0, 6.2, main[:1], 76)]
            else:
                dur = 9.2 if (i % 2 == 0 or second) else 10.5
                hits = [(0, dur, main, 82)]
                if i % 2 == 0 or second:
                    hits.append((10 if phase % 2 == 0 else 11, 3.2, high, 69))
        else:
            push = 6 if phase % 2 == 0 else 8
            hits = [(0, 5.8, voices, 88), (push, 4.8, high, 79)]
            if i % 2 == 1 or bar.final_hook:
                shimmer = 12 if push == 6 else 14
                hits.append((shimmer, 1.8 if shimmer == 14 else 2.8, voices[-1:], 72))
    elif lane == "bars":
        hits = [(0, 3.5 if turn % 2 else 5.6, main, 87)]
        if second and i % 2 == 0:
            hits = [(6, 1.6, shell, 73)]
        if not verse or turn == 1:
            hits.append((10 + phase % 2, 1.68, high, 74))
        if not verse and i % 4 == 2:
            hits.append((14, 1.25, voices[:1], 80))
    elif rap.get("scene") == "close" and not breakdown:
        # Let go of the lower shell, then answer the lead with the right
        # hand. A verse has whole bars without the second stroke.
        at = (7, 10, 6, 11)[turn]
        answer = not verse and i % 2 == 0 or second and i % 4 == 1
        hits = [(0, at-.85 if answer else (6.3, 9.4, 5.8, 11.3)[turn],
                 main if not verse or not i % 2 else main[:1], 76 if verse else 84)]
        if answer:
            hits.append((at, 2.6 if turn % 2 else 3.7, high, 64))
    elif (rap.get("scene") == "space" and not breakdown and not plan.get("vocal_hook")
          and not (verse and len(main) <= 2)):
        # A sustained middle note comes into focus first. Delayed upper
        # voices fade away before the kick starts the next line.
        delay = (3, 6, 4, 7)[turn]
        held = main[len(main)//2]
        others = [k for k in main if k != held]
        hits = [(0, 11.6 if i % 2 else 14.2, [held], 72)]
        if others and (not verse or not i % 2 or second):
            start = 0 if not i % 4 and not verse else delay
            hits.append((start, (11.8 if i % 2 else 13.4)-start, others, 64 if start else 70))
    elif lane == "orbit":
        if steady(plan) and plan["sounds"]["chords"]=="live:stage73":
            # A sustained two-hand shell with a quiet right-hand answer.
            # Restate the upper voices on the offbeat without a new bass.
            hits = [(0, 13.8, main, 83 if verse else 89)]
            if (not verse and i%2==0) or (second and i%4==1):
                if (plan.get("design") or {}).get("version") == 2:
                    # Leave the left hand down. Only the re-struck keys
                    # release early, including when humanization is off.
                    velocity = hits[0][3]
                    hits = [(0, 13.8, [k for k in main if k not in high], velocity),
                            (0, 9.9, [k for k in main if k in high], velocity)]
                hits.append((10,4.8,high,68))
        elif second and steady(plan) and i%4==1:
            hits = [(0, 7.6, main[:1], 75), (8, 5.8, high, 64)]
        elif second and i < 4 and not steady(plan):
            # Pull the sustain out for the four-bar backbeat change.
            hits = [(0, 4.75, shell, 78), (6, 2.65, high, 68), (10, 3.6, shell, 72)]
        elif verse and i % 4 in (1, 3):
            hits = [(0, 6.5, main[:1], 74)]
        else:
            # Hold one common voice as the others enter from opposite ends.
            delay = (3, 6, 7, 10)[turn]
            hits = [(0, 14.8, main[:1], 74)]
            if len(main) > 1:
                hits.append((delay if i % 2 else 0, 14.3, main[1:], 69))
    else:
        # Short sample-like cuts. Re-strike only the inner voices after the
        # downbeat, and throw a single top note into the turnaround.
        hits = [(0, 2.62, main, 85)]
        if second and i % 2 == 0:
            hits = [(2, 2.18, voices, 80)]
        if not verse or turn != 2:
            hits.append(((7, 6, 9, 7)[phase], 1.47, shell, 76))
        if not verse or turn == 3:
            hits.append((11 if i % 4 != 3 else 14, 1.32, high if i % 4 != 3 else voices[-1:], 69))

    cut = bar.cut
    if verse and lane == "soul" and bar.last and bar.next_hook:
        cut = min(8, cut)
    if verse and i % 8 == 7:
        cut = min(12, cut)
    if breakdown and bar.last:
        cut = min(12, cut)
    gain = .83 if breakdown else .89 if verse else 1.
    notes = [(t, min(d, cut - t), k, round(v * gain))
             for t, d, group, v in hits if t < cut for k in group]
    return T.play_chords(notes, plan["sounds"]["chords"], plan["humanize"], plan["bpm"])


def form(plan, intro, a, b, hook, chorus, bridge, lift, outro):
    """Orchestrate the drops around the verses, keeping the selected take up front."""
    lane = plan["rap"]["lane"]
    design = plan.get("design") or {}
    early = design.get("form") in ("drop", "answer", "refrain", "break")
    opening = design.get("intro_bars", intro[1])
    mode = plan["rap"].get("intro")
    opening = {"quick":1,"staged":8}.get(mode, opening)
    intro = ("Intro", opening, intro[2], intro[3]|({"drums"} if mode=="staged" else set()))
    if lane == "bay":
        # Short tease, then a drum break before the last hook.
        space = ("Bridge", 4, .56, {"chords", "drums", "counter"})
        if early:
            return [intro, hook, a, chorus, b, space, chorus, outro]
        return [intro, a, hook, b, chorus, space, chorus, outro]
    if lane == "bars":
        count = 16 if plan["bpm"] >= 120 else a[1]
        a = ("Verse", count, .72, a[3] if plan["rap"].get("flow") else a[3] - {"melody_soft"})
        b = ("Verse", count, .82, b[3])
        start = intro if mode in ("quick","staged") else ("Intro", min(4, opening), .42, {"chords"})
        if early:
            return [start, hook, a, lift, chorus, b, bridge, chorus, outro]
        return [start, a, hook, b, lift, chorus, bridge, chorus, outro]
    if lane == "orbit":
        if steady(plan):
            space = ("Bridge", 4, .61, {"chords", "counter", "drums"})
            tail = outro
        else:
            space = ("Bridge", 4, .44, {"chords", "counter"})
            tail = ("Outro", 8, .45, {"chords", "melody", "bass"})
        if early:
            return [intro, hook, a, chorus, space, b, lift, chorus, tail]
        return [intro, a, hook, space, b, chorus, lift, chorus, tail]
    # Give the story a long first verse and let the reeds lead into the reprise.
    parts = a[3] | {"melody_soft"} if plan["rap"].get("flow") else a[3] - {"melody_soft"}
    a = ("Verse", 16 if plan["bpm"] >= 84 else 12, .7, parts)
    b = ("Verse", max(12, b[1]), .78, b[3])
    if early:
        return [intro, hook, a, chorus, b, bridge, chorus, outro]
    return [intro, a, hook, b, chorus, bridge, chorus, outro]
