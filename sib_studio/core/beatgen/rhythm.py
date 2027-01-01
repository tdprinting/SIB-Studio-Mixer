"""A kick, bass and percussion part written together, one phrase at a time."""
from __future__ import annotations

import random
from . import theory as T, genres, rap_drums, interplay, balance, after_hours, beat_switch, sub_bass
from .drums import apply_swing, swing_for
from . import country_trap, drumcraft

# Accent pairs, in sixteenths. The first is the main cell, the second its reply.
CELLS = {
    "trap": ((6,11),(3,10),(7,14),(6,13),(3,11)),
    "drill": ((5,11),(7,13),(3,10),(6,14)),
    "detroit": ((3,6),(5,10),(7,11)),
    "boombap": ((7,10),(6,9),(3,10),(7,11)),
    "lofi": ((7,10),(3,9),(6,11)),
    "rnb": ((6,11),(7,14),(3,10),(6,9)),
    "afro": ((3,10),(6,11),(3,7),(7,10)),
    "pop": ((4,10),(6,12),(3,8)),
    "westcoast": ((6,10),(3,11),(7,14)),
    "phonk": ((4,10),(4,12),(3,10)),
    "jersey": ((6,10),(8,11),(6,12)),
    "latin_trap": ((4,10),(6,12),(8,12)),
}
TOPS = ("hat","openhat","ride","shaker","pedal","cabasa")
BACK = ("snare","clap","rim")
HALF = ("trap","melodic_trap","rage","drill","pluggnb","detroit","phonk")
DANCE = ("afro","latin_trap","jersey")
WARM = ("boombap","lofi","rnb","westcoast")
BASS_MODES = {"auto":"Auto bass","lock":"Follow kick","space":"Long & sparse","bounce":"Short & bouncy"}
FILL_MODES = {"auto":"Auto fills","less":"Section ends","more":"More fills","off":"No fills"}


def design(plan):
    rng = random.Random(plan["seed"] ^ 0xDC27)
    a,b = rng.choice(CELLS.get(plan["style"], CELLS["trap"]))
    settings = dict(version=1, groove_version=2, seed=plan["seed"], cell=[a,b], bass="auto", fills="auto",
                    touch=rng.choice(["staccato","space","rolling"]), pickup=rng.choice([13,14,15]),
                    ghost=rng.choice([3,7,9,11,15]), orbit=rng.randrange(9),
                    soft_snare=plan["sounds"].get("chords") == "live:stage73",
                    sub=plan["sounds"]["bass"]=="synth:808")
    if ((plan.get("design") or {}).get("version") == 2 and plan["style"] in interplay.STYLES
            and plan["style"] != "drill"):
        # One bar catches a kick. In the other the hat anticipates a beat,
        # answers it or leaves a rest. Drill already has a skipping hat line.
        first, second = rng.sample((2, 6, 10, 14), 2)
        moves = ("rest", "late", "early", "rest" if plan["style"] in WARM else "late")
        phrase = [[first, "kick"], [second, rng.choice(moves)]]
        rng.shuffle(phrase)
        settings["hat_phrase"] = phrase
    return settings


def _phrase_hats(plan, bar, kit, limit):
    """Change one weak eighth, preserving the quarter pulse, existing rolls and fills."""
    phrase = plan["rhythm"].get("hat_phrase")
    if (not phrase or not kit or (plan.get("design") or {}).get("version") != 2
            or not interplay.supported(plan)
            or bar.role not in ("Hook", "Loop", "Loop A", "Loop B", "Verse")):
        return kit
    slot, move = phrase[bar.i % 2]
    if move == "kick":
        # Only follow the opening syncopation. Later kicks can be replaced
        # by a bass turn without making the drummer move the other hand.
        accent = next((round(t) for t, v, _ in kit if v == "kick" and 0 < t < 8 and t % 4), None)
        if accent is not None:
            slot = (accent // 4) * 4 + 2
        else:
            move = "late"
    elif (bar.phrase + bar.visit + int(bar.role == "Loop B")) % 2:
        # In the second four bars, answer the same accent two beats later.
        slot = (slot + 8) % 16
    if slot+2 > limit:
        return kit
    beat = [(t, v, w) for t, v, w in kit if v in ("hat", "openhat", "ride", "pedal")
            and slot-1.5 <= t < slot+1.5]
    if len(beat) != 1 or beat[0][1] != "hat" or abs(beat[0][0]-slot) > .3:
        return kit
    if any(v in BACK and abs(t-slot) <= 1.1 for t, v, _ in kit):
        return kit

    # Keep the first lines of a verse open. Bounce can keep the original
    # eighth as a quiet pickup, but never add a subdivision over a fill.
    take = plan.get("take")
    if take == "Space" or plan["energy"] < .8 or bar.role == "Verse" and bar.i < 4:
        move = "rest"
    elif take == "Bounce" and move == "rest":
        move = "late"
    original, = beat
    result = kit.copy()
    result.remove(original)
    if move == "rest":
        return result
    t, _, velocity = original
    if move == "kick":
        # Keep a laid-back eighth behind its kick; an odd sixteenth uses
        # the same swing clock as the kick and the 808.
        target = t if accent == slot else accent
        strength = velocity + 12
    else:
        target = slot + (1 if move == "late" else -1)
        strength = velocity * (.86 if move == "late" else .73)
    result.append((target, "hat", _gain(strength)))
    if take == "Bounce" and target != t and plan["rhythm"]["fills"] in ("auto", "more"):
        result.append((t, "hat", _gain(velocity * .65)))
    return sorted(result)


def _gain(v):
    return max(1, min(127, round(v)))


def _kicks(plan, bar, hits, switch):
    r = plan["rhythm"]
    style = plan["style"]
    a,b = r["cell"]
    i = bar.i
    # Call, reply, recall, turnaround. The same first two beats identify
    # the song when the rest of the pattern changes on the next visit.
    phrase = bar.phrase + 2*bar.visit
    kicks = {round(s,4) for s,v,_ in hits if v=="kick"}
    if (plan.get("reference") or {}).get("grids"):
        return sorted(kicks)
    if plan.get("direction")=="coast":
        kicks = {0,4,8,12} if bar.role!="Verse" or i>=4 else {0,8,12}
        if i%4==1:
            kicks.add(b)
    elif switch:
        # Re-accent the second half against a double-time backbeat.
        if beat_switch.phrased(plan):
            return beat_switch.feet(plan, bar)
        kicks = {0,3,10} if i%2==0 else {0,7,10,14}
        if i%4==2:
            kicks.discard(0)
            kicks.add(2)
    elif style not in ("jersey","latin_trap"):
        if i%4 in (0,2):
            kicks.add(a)
            if i%4==2 and phrase%2==0:
                kicks = {x for x in kicks if x<9} | {b}
        else:
            kicks = {x for x in kicks if x<9} | {b}
            if i%4==1 and (phrase+r["orbit"])%3==1:
                kicks.add(r["pickup"])
        if bar.role=="Verse":
            if bar.visit and i==0 and bar.size>=4:
                from . import director_rhythm
                if not director_rhythm.measured_entry(plan, bar):
                    return []
            if i<4 and i%2==0:
                kicks = {0,a}
            if i%8==5 and len(kicks)>2:
                kicks.discard(0)
        if bar.final_hook and i%4==1:
            kicks.add(r["pickup"])
        if i%4==3 and len(kicks)<3:
            kicks.add(r["pickup"])
    elif style=="latin_trap" and i%4 in (1,3):
        # Keep the dembow backbeat and vary a single pickup.
        if i%4==1:
            kicks.add(10 if phrase%2 else 6)
        else:
            kicks.discard(12)
            kicks.add(14 if not bar.visit else 13)
    elif style=="jersey" and i%4==3:
        # The closing three replace the club pickup, including the
        # sixteenth that would otherwise precede their first stroke.
        end = 11 if balance.automatic(plan) else 12
        kicks = {s for s in kicks if s<end} | {12,13.3333,14.6667}
    if plan.get("direction") in ("night","story") and i%2==0:
        kicks = {0,a}
    if plan.get("direction")=="pressure" and i%4==2:
        kicks = {0,2,6,11}
    # Avoid two indistinct hits occupying the same short slot at high BPM.
    selected = []
    for k in sorted(kicks):
        if not selected or (k-selected[-1])*15000/plan["bpm"]>=83:
            selected.append(k)
    if after_hours.active(plan):
        return after_hours.feet(plan, bar, selected)
    return selected


def _fill(plan, bar, next_role, cut):
    """Return the start of the drummer's hand movement and the written strokes."""
    r = plan["rhythm"]
    level = r["fills"]
    phrase_end = bar.i%4==3
    if level=="off" or cut<4 or (not bar.last and not phrase_end and
                                not (level=="more" and bar.i%4==1)):
        return cut, []
    if level=="less" and not bar.last:
        return cut, []
    if balance.automatic(plan) and level == "auto" and plan["density"] != "full":
        if cut < 16 or (not bar.last and (bar.role == "Verse" or plan["density"] == "open")):
            return cut, []
    if bar.role=="Intro" and not bar.last:
        return cut, []
    style = plan["style"]
    # A different ending when leaving a chorus, lifting into one or returning
    # to the groove. A fill replaces the ongoing hand pattern.
    major = bar.last and next_role=="Hook"
    if bar.last and next_role in ("Bridge","Outro") and level!="more":
        return max(0,cut-2), []
    if bar.role=="Verse" and not bar.last and bar.phrase%2 and level=="auto":
        return max(0,cut-2), []
    index = r["orbit"] + bar.phrase + bar.visit*2 + int(major) + int(bar.final_hook)
    if style in HALF:
        options = ["tick","stutter","flam","fall","triplet"]
    elif style in DANCE:
        options = ["hands","cross","hands","roll","shout"]
    else:
        options = ["ghost","fall","cross","shout","roll","flam"]
    if major and style not in DANCE:
        options = ["fall","roll","triplet","shout"] if style in HALF else ["roll","fall","shout"]
    which = options[index%len(options)]
    if not phrase_end and not bar.last:
        which = "ghost" if style not in HALF else "tick"
    route = (plan.get("treatment") or {}).get("route")
    if route and level=="auto":
        # Make room for the phrase end. Reserve the moving tom figure for
        # an arrival, and make some turnarounds an actual rest.
        if not bar.last and (bar.phrase+bar.visit+r["orbit"])%3==1:
            return max(0,cut-2), []
        if which in ("fall","roll","shout") and (route!="story" or not major):
            which = "cross" if route=="coast" else "tick" if style in HALF else "ghost"
    # Times are measured back from the cut. No tail note is shifted into
    # the user's drop by swing. Triplets stay straight.
    figures = {
        "tick": [(2,"hat",52),(1.3333,"hat",64),(.6667,"hat",80)],
        "flam": [(2.3,"snare",41),(2,"snare",97),(1,"pedal",64)],
        "stutter": [(3,"rim",61),(2,"snare",74),(1.5,"snare",51),(1,"snare",91)],
        "triplet": [(4-j*2/3,"hat" if j<4 else "snare",47+9*j) for j in range(6)],
        "ghost": [(3,"snare",43),(2,"hat",73),(1,"snare",55)],
        "fall": [(4,"snare",90),(3,"htom",65),(2,"htom",87),(1,"ltom",100)],
        "cross": [(3,"rim",74),(2,"cabasa",66),(1,"openhat",71)],
        "hands": [(4,"perc",77),(2.5,"rim",57),(2,"perc",85),(1,"ltom",88)],
        "shout": [(3,"htom",92),(2,"ltom",96)],
        "roll": [(6,"snare",58),(5,"snare",72),(4,"htom",92),(2,"ltom",98),(1,"ltom",67)]
    }
    strokes = [(round(cut-t,4),v,vel) for t,v,vel in figures[which] if t<=cut]
    return min(s for s,v,vel in strokes), strokes


def _drill_hands(plan, bar, kit, fill):
    """Answer a pair of bars without obscuring beat three or the next downbeat."""
    # The underlying one-bar kit can contain two extra backbeats AND a
    # four-hit roll. A separate fill writer already takes the phrase ends.
    # Keep the late answer from that kit on alternate bars. Let the other
    # hand play the 3+3+2, including any subdivisions the drummer wrote.
    verse = bar.role == "Verse"
    open_space = plan.get("take") == "Space" or plan["density"] == "open"
    phase = (plan["rhythm"]["orbit"] + bar.visit + bar.i//4 + int(verse)) % 4
    response = bar.i % 2 == (0 if phase == 3 and not verse else 1)
    late = [(t, v, vel) for t, v, vel in kit if v in BACK and 11.5 < t < fill]
    reply = None
    if late and response:
        # Pick a written answer, never add one where the original left
        # space. On the approach to a fill leave the drummer a free hand.
        target = 12 if phase == 2 and not bar.final_hook else 14
        reply = min(late, key=lambda h: (abs(h[0]-target), -h[2]))
        if reply[0] > fill - 1.3 or (open_space and bar.i % 4 != 1):
            reply = None
    steps = [s for s, v, _ in kit if v in ("hat", "openhat")]
    out = []
    for t, voice, vel in kit:
        slot = round(t)
        if voice in BACK and 11.5 < t < fill:
            if (t, voice, vel) != reply:
                continue
            # A short pickup in a verse, a stronger response on the hook.
            cap = 63 if open_space or verse and not bar.visit else 90 if bar.final_hook else 79
            vel = min(vel, cap + phase*2)
        elif (voice == "hat" and t < fill and abs(t-slot) < .13 and slot in (0, 3, 6, 8, 11, 14)
              and not any(0 < abs(t-s) < .78 for s in steps)):
            # Vary the hand doing the answering, keeping the rapid notes
            # of a triplet roll and the open cymbal's decay unchanged.
            if slot in (3, 11):
                vel = _gain(vel * (.94 if slot == (11 if response else 3) else .74))
            elif slot in (6, 14):
                vel = _gain(vel * (.72 if reply and abs(t-reply[0]) < .15 else .87))
            elif slot == 8:
                vel = _gain(vel * .86)
        out.append((t, voice, vel))
    return out


def _kit(plan, bar, hits, next_role, cut, switch, rng):
    style, r = plan["style"], plan["rhythm"]
    verse, pre = bar.role=="Verse", bar.role=="Pre-Hook"
    halftime = style in HALF and not switch
    if plan.get("direction")=="night":
        halftime = False
    kicks = _kicks(plan,bar,hits,switch) if not pre else []
    strength = plan.get("humanize",.2)
    # One drummer's backbeat and subdivisions move together. Do not displace
    # kick or bass. Preserve the louder voice on unison hand strikes.
    delay = min(.065, (16 if style in WARM else 6)*strength*plan["bpm"]/15000)
    start, figure = _fill(plan,bar,next_role,cut)
    if bar.role=="Verse" and bar.i%8==7 and not bar.last and r["fills"]!="off":
        kicks = [s for s in kicks if s<12]
    if figure and style not in DANCE:
        kicks = [s for s in kicks if s<start or s==0]
        if bar.last and next_role=="Hook" and start>=8 and bar.role!="Pre-Hook":
            kicks.append(start)
    accents = {8} if halftime else {4,12}
    kit = []
    for t in sorted(set(kicks)):
        if t>=cut:
            continue
        loud = 118 if t==0 else 110 if t in r["cell"] or t==start else 94
        if verse and bar.i<4:
            loud -= 6
        kit.append((t,"kick",_gain(loud+strength*rng.uniform(-9,9))))
    thin = verse and (bar.i<4 or bar.i%8==6) or bar.role=="Bridge"
    # Let the hand answer the second snare. The phrasing pass will choose
    # one offbeat from these eighths; stripping all of them leaves no choice.
    quarters = bar.visit and not (switch and beat_switch.phrased(plan))
    for s,voice,vel in hits:
        if s>=cut or voice=="kick":
            continue
        step = round(s)
        if pre and (voice not in ("hat","shaker","rim","snare") or bar.i<2 and voice!="hat"):
            continue
        if voice in BACK:
            if switch:
                continue
            if s>=start and (step not in accents or vel<87):
                continue
            if thin and (bar.visit or plan.get("direction") in ("night","story")) and vel>76:
                voice = "rim"
                vel *= .84
            if step in accents:
                s = step + delay
        elif s>=start:
            continue
        if voice in TOPS:
            if thin and (voice=="openhat" or abs(s-step)>.12 or (quarters and step%4)):
                continue
            if bar.final_hook and style in WARM and bar.i>=4 and voice=="hat" and step%4==0:
                voice = "ride"
                vel *= .82
            if voice=="hat" and step in (r["cell"][0],r["cell"][1]):
                vel *= 1.11
            if verse and (bar.i%4==2 or thin):
                vel *= .82
            if (bar.i+bar.visit)%4==1 and step==14 and voice=="hat" and not thin:
                voice,vel = "openhat",73
            if switch and voice=="hat" and (abs(step-s)>.1 or step%2):
                continue
        elif voice in ("perc","logdrum") and thin:
            continue
        if pre:
            vel *= .5+.4*bar.i/bar.size
        if s<cut:
            kit.append((s,voice,_gain(vel)))
    if switch:
        kit += [(s+delay,"snare",109 if s==12 else 101) for s in (4,12) if s+delay<cut]
    if not pre and not thin and start>7:
        if style in WARM and bar.i%2==1:
            kit.append((min(start-1,r["ghost"]),"snare",40+bar.visit*3))
        if style in DANCE or bar.final_hook and bar.i%2==0:
            kit += [(s,"cabasa" if style in DANCE else "shaker",69 if s%8==6 else 54)
                    for s in (2,6,10,14) if s<start]
        if style in WARM and bar.i%4==2 and plan["sounds"]["drums"].startswith("kit:"):
            kit += [(s,"pedal",63) for s in (2,10) if s<start]
    for s,voice,vel in figure:
        if voice in BACK and any(v in BACK and abs(t-s)<.19 and w>76 for t,v,w in kit):
            continue
        kit.append((s,voice,vel))
    if bar.role=="Hook" and not bar.i:
        kit.append((0,"crash",91 if bar.final_hook else 73))
    if switch and not bar.i:
        kit.append((0,"crash",96))
    if plan.get("treatment"):
        kit = _pocket(plan,bar,kit,accents,start,switch)
    kit = genres.tops(plan, bar, kit, cut, start, switch)
    opens = {round(t*4) for t,v,_ in kit if v=="openhat"}
    unique = {}
    swing = swing_for(plan)
    for t,voice,vel in kit:
        if not 0<=t<cut or apply_swing(t,swing)>=cut:
            continue
        if voice in ("hat","pedal") and round(t*4) in opens:
            continue
        key = round(t*5),voice
        if key not in unique or unique[key][2]<vel:
            unique[key] = t,voice,vel
    return sorted(unique.values()),start


def _pocket(plan, bar, hits, accents, fill, switch):
    """Choose a single backbeat and leave space around the vocal."""
    route = plan["treatment"]["route"]
    tone = plan["treatment"]["tone"]
    out = []
    main = {}
    for s, v, vel in hits:
        step = round(s)
        if v=="snare" and s>=fill and step not in accents and route!="story":
            v,vel = "rim",round(vel*.74)
        if route=="coast":
            if v=="logdrum":
                vel = round(vel*.38)
            elif v=="rim" and step in (10,14):
                continue
            elif v=="clap" and step==8:
                vel = round(vel*.61)
        if v in ("perc","rim") and route in ("haze","switch","pressure","night"):
            vel = round(vel*.68)
        if v in BACK and step in accents and abs(s-step)<.16 and vel>63:
            if step not in main or vel>main[step][2]:
                main[step] = s,v,vel
            continue
        if v=="crash":
            vel = round(vel*.54)
        if v=="ride" and route!="story":
            v = "hat"
        if s<fill and v in TOPS:
            if route=="night" and bar.role=="Verse" and bar.i%8<4 and not bar.visit:
                if v != "hat" or not after_hours.early_hat(plan, bar, step):
                    continue
                vel = _gain(.84*vel)
            if v=="openhat" and (bar.i+tone)%4!=1:
                v,vel = "hat", min(68,vel)
            if v=="hat" and step%2 and bar.i%4!=3 and route in ("night","haze","switch","story"):
                continue
            if route=="coast" and v=="hat" and step%4==0:
                continue
            if route in ("night","story") and v=="pedal":
                continue
        out.append((s,v,vel))
    for step,(s,v,vel) in main.items():
        if not switch and v!="rim":
            if route=="pressure":
                v = "snare"
            elif route in ("trap","haze","switch"):
                v = "clap" if tone!=3 else "snare"
            elif route=="night":
                v = "rim" if bar.role=="Verse" else "clap"
            elif route=="coast":
                v = "rim"
        out.append((s,v,vel))
    return out


def _pitch(plan, degree, near):
    note = T.degree_pitch(plan["root"],plan["scale"],degree,1)
    return min((p for p in range(29,54) if p%12==note%12),key=lambda p:abs(p-near))


def _transpose(plan, bar, bass, modern):
    # Loop B restarts the local number at zero, while the source pattern
    # continues into its second half, including eight-chord progressions.
    src = (bar.i + (4 if bar.role == "Loop B" else 0)) % plan["loop_bars"] if modern else bar.i
    original = plan["progression"][src % len(plan["progression"])]
    return 12 * round((bass[0][2] - _pitch(plan, original, 29))/12)


def _low(plan, bar, bass, kit, degree, dest, cut, fill, rng):
    """Keep kick anchors. Let short kick doubles speak under a single longer bass note."""
    r = plan["rhythm"]
    mode = r["bass"]
    sub = r["sub"]
    crossover = country_trap.active(plan)
    style = "melodic_trap" if crossover else plan["style"]
    kicks = [(s,v) for s,voice,v in kit if voice=="kick"]
    if not kicks:
        return []
    short = mode=="bounce" or mode=="auto" and (plan.get("take")=="Bounce" or r["touch"]=="staccato")
    air = mode=="space" or mode=="auto" and (plan.get("take")=="Space" or r["touch"]=="space")
    start = _pitch(plan,degree,29)
    source = {round(t,3):(m,v,g) for t,d,m,v,g in bass}
    # Retain intentional register shifts from the octave control.
    modern = (crossover or (plan.get("design") or {}).get("version") == 2 and interplay.supported(plan)
              or interplay.active(plan, "turns"))
    transpose = _transpose(plan, bar, bass, modern) if bass else 0
    keep = []
    for i,(t,vol) in enumerate(kicks):
        if style=="country" and mode=="auto" and plan.get("playing"):
            if t in (0,8,14) or (t==6 and plan.get("take")=="Bounce"):
                keep.append((t,vol))
            continue
        if i and mode!="lock":
            if style=="jersey" and t not in (6,8,12):
                continue
            if (t-keep[-1][0]) < (3 if sub or air else 2):
                continue
            if i+1<len(kicks) and kicks[i+1][0]-t<=1.1:
                continue
            if t>=fill and t>0 and (bar.next_hook or bar.i%2 or air):
                continue
            if air and (t<8 or len(keep)>1):
                continue
            if bar.role=="Verse" and bar.i%4==0 and (bar.visit or t<8):
                continue
            if (t not in r["cell"] and i+1<len(kicks) and
                    rng.random()<(.5 if bar.role=="Verse" else .31)):
                continue
        keep.append((t,vol))
    out = []
    swing = swing_for(plan)
    route = (plan.get("treatment") or {}).get("route")
    for i,(t,vol) in enumerate(keep):
        final = i==len(keep)-1
        end = cut if final else keep[i+1][0]
        if t<fill<end and mode!="lock":
            end = fill
        if end<=t:
            continue
        gap = min(end-t,apply_swing(end,swing)-apply_swing(t,swing))
        if final or end==fill:
            gap = min(gap,end-apply_swing(t,swing))
        if gap<=.05:
            continue
        note,g = start,None
        from_score = source.get(round(t,3))
        if i and from_score and from_score[0]%12 in {start%12,_pitch(plan,degree+4,start)%12}:
            note = from_score[0]-transpose
        if i and t>=9 and final and (bar.i%2 or bar.last):
            # Approach the actual next section's harmony, including a bridge.
            target = _pitch(plan,dest,29)
            if sub and plan.get("glide",0)>rng.random() and gap>=1.8:
                note = start + (12 if style=="drill" or target==start else 0)
                # Keep the slide within the exported MIDI bend range. In
                # descending drill lines the upper octave can be too far.
                if note-target > 12 and modern:
                    note -= 12
                g = target if target!=note else None
            else:
                direction = 1 if target<=start else -1
                note = _pitch(plan,dest+direction,target)
                if note==start:
                    note = _pitch(plan,dest-direction,target)
        elif i and (bar.i+bar.visit+i+r["orbit"])%3==0 and plan.get("direction")!="night":
            note = _pitch(plan,degree+4,start+6) if not short else start+12
        elif (i and sub and from_score and from_score[2] is not None and 2<=gap<=6
              and plan.get("direction")!="night"):
            g = from_score[2]-transpose
        elif i and not sub and bar.i%2==0 and not air and rng.random()<.55:
            note = _pitch(plan,degree+2,start+4)
        if style=="country" and plan.get("playing") and mode=="auto":
            note = start
            if t==8:
                note = _pitch(plan,degree+4,start+2)
            elif t==14:
                target = _pitch(plan,dest,start+2)
                note = _pitch(plan,dest+(-1 if target>start else 1),target)
            elif t==6:
                note = _pitch(plan,degree+2,start+4)
            g = None
        gate = (.88 if sub else .81) if i==0 else (.72 if sub else .61)
        if short:
            gate *= .69
        elif air:
            gate = .92 if i==0 else .77
        if route and sub and mode=="auto" and plan.get("take")!="Bounce":
            # A low pedal through the middle of the bar. Let the final
            # pickup point at the next chord, especially on a fourth bar.
            if (not final or bar.i%2==0 or t<9) and plan["style"]!="drill":
                note,g = start,None
            if route in ("night","haze","switch","trap"):
                gate = .94 if not final or bar.i%4!=3 else .77
            elif route=="pressure":
                gate = .84 if i==0 else .56
        if not final and keep[i+1][0]-t>4 and bar.i%2:
            gate *= .88
        limit = 15.5 if route and mode=="auto" and sub else 12 if sub else 9.5
        if route == "night" and g is None:
            gate, limit = after_hours.release(plan, bar, t, gap, gate, limit)
        length = gap if g else gap*gate
        if not sub and (after_hours.active(plan) or crossover and mode == "auto"):
            # Even a clipped pickup needs time for the finger and the first
            # two cycles to speak. Allow for the player's staccato release.
            if crossover and gap-.035 < .060*plan["bpm"]/15 and t:
                continue
            length = max(length, .060*plan["bpm"]/15)
        length = min(gap-.035, length, limit)
        velocity = vol*.85 + (9 if i==0 else 4) + rng.uniform(-6,6)*plan.get("humanize",.2)
        if sub:
            length = sub_bass.pickup_gate(plan, length, gap)
            if not length:
                continue
        def clamp(x):
            return T.in_register(x+transpose) if modern else min(108, max(24, x+transpose))
        out.append((t,round(max(.02,length),4),clamp(note),_gain(velocity),clamp(g) if g else None))
    return out


def lock_bar(plan, bar, bass, kicks, degree, dest):
    """Follow hand-placed kicks with the same bass player as the surrounding bars."""
    if not kicks or not bass:
        return []
    lane = (plan.get("rap") or {}).get("lane")
    if lane in rap_drums.CALLS:
        return rap_drums._bass(plan, bar, lane, bass, sorted(kicks.items()), degree, dest, bar.cut)
    kit = [(t, "kick", v) for t, v in sorted(kicks.items())]
    settings = plan["rhythm"]
    rng = random.Random(settings.get("bass_seed", settings["seed"]) ^ (bar.i+bar.visit*117+493))
    return _low(plan, bar, bass, kit, degree, dest, bar.cut, bar.cut, rng)


def play(plan, bar, hits, bass, degree, dest, drums_on, bass_on, next_role):
    r = plan["rhythm"]
    edits = set(plan.get("edited_parts", ()))
    # Manual patterns bypass generated fills and bass substitutions.
    if "drums" in edits:
        kit = [x for x in hits if x[0] < bar.cut] if drums_on else []
        low = list(bass) if bass_on else []
        if bar.cut < 16 and r.get("grid_timing") == 2:
            # The transition rests on the song clock. An edited roll can
            # straddle that boundary after eighth-note swing. Keep its
            # earlier strokes and end a delayed bass note at the same cut.
            swing = swing_for(plan)
            kit = [h for h in kit if apply_swing(h[0], swing) < bar.cut]
            low = [(t, min(d, bar.cut-at), *note) for t, d, *note in low
                   if (at := apply_swing(t, swing)) < bar.cut]
        return kit, low
    rap = plan.get("rap") or {}
    if rap.get("version") in (1,2) and rap.get("lane") in rap_drums.CALLS and not plan.get("reference"):
        kit, low = rap_drums.play(plan,bar,bass,degree,dest,drums_on,bass_on,next_role)
        return _phrase_hats(plan, bar, kit, bar.cut), low
    if not drums_on:
        if "bass" in edits:
            return [],list(bass) if bass_on else []
        if not bass_on or not bass or not bar.cut:
            return [],[]
        root = _pitch(plan,degree,29)
        low = [(0,min(bar.cut,10),root,87,None)]
        if bar.i%2 and bar.cut>=13:
            low.append((11,1.55,_pitch(plan,dest-1,root+5),70,None))
        if (plan.get("design") or {}).get("version") == 2 and (interplay.supported(plan) or country_trap.active(plan)):
            shift = _transpose(plan, bar, bass, True)
            low = [(t, d, T.in_register(m+shift), v, g) for t, d, m, v, g in low]
        return [],low
    salt = {"Hook":0,"Loop":0,"Loop A":0,"Loop B":4,"Verse":313,"Pre-Hook":557,
            "Bridge":787,"Outro":919}.get(bar.role,101)
    rng = random.Random(r["seed"] ^ (salt+bar.i+bar.visit*117))
    cut = bar.cut
    if bar.role=="Hook" and bar.last and next_role=="Verse" and r["fills"]!="off":
        cut = min(cut,14)
    if plan.get("direction")=="pressure" and bar.role=="Verse" and bar.i%4==3:
        cut = min(cut,12)
    switch = beat_switch.double_time(plan, bar)
    crossover = country_trap.active(plan)
    if crossover:
        kit, start = country_trap.kit(plan, bar, cut, rng), cut
    elif (plan.get("playing") or {}).get("country"):
        from . import country
        kit, start = country.kit(plan,bar,cut,rng), cut
    elif plan.get("playing") and plan["style"]=="country":
        kit, start = genres.country_kit(plan,bar,cut,rng), cut
    else:
        kit,start = _kit(plan,bar,hits,next_role,cut,switch,rng)
        kit = drumcraft.shape(plan, bar, kit, start, next_role)
        if (plan.get("sketch") or {}).get("follow"):
            from .reinterpret import pocket
            kit = pocket(plan,bar,kit,start)
        kit = _phrase_hats(plan, bar, kit, start)
    kit, pickup = interplay.kick_turn(plan, bar, kit, start, next_role)
    # Reserve the drummer's answer before thinning the hands. Otherwise
    # dropping a snare can move a kick and change a written 808 slide.
    if (plan["style"] == "drill" and (plan.get("design") or {}).get("drill_hands") == 1
            and r["fills"] != "more" and not plan.get("vocal_fit") and not plan.get("reference")
            and not plan.get("instrument_clip") and not plan.get("sketch") and not switch
            and bar.role in ("Verse", "Hook", "Loop", "Loop A", "Loop B")):
        kit = _drill_hands(plan, bar, kit, start)
    kit = balance.feet(plan, bar, kit)
    if pickup is not None and not any(t == pickup and v == "kick" for t, v, _ in kit):
        pickup = None
    if "bass" in edits:
        return kit,list(bass) if bass_on else []
    bass_rng = random.Random(r.get("bass_seed",r["seed"]) ^ (salt+bar.i+bar.visit*117+493))
    if (bass_on and bass and not crossover and (plan.get("playing") or {}).get("country")
            and r["bass"]=="auto" and not r["sub"]):
        low=country.low(plan,bar,kit,degree,dest,cut,_transpose(plan,bar,bass,True))
        # Support the walk into the new chord with quiet kick strokes.
        feet={t for t,voice,_ in kit if voice=="kick"}
        kit.extend((t,"kick",62) for t,*_ in low if t not in feet)
        if (plan.get("design") or {}).get("country_performance") == 1:
            kit, low = country.walk_fill(plan, bar, kit, low, cut)
            kit, low = country.turnaround(plan, bar, kit, low, cut)
        return sorted(kit),low
    cues = after_hours.bass_cues(plan, bar, kit) if plan.get("direction") == "night" else kit
    low = _low(plan,bar,bass,cues,degree,dest,cut,start,bass_rng) if bass_on and bass else []
    low = interplay.bass_turn(plan, low, pickup, degree, dest, start)
    if low and not r["sub"] and plan["style"] in WARM and bar.i%4==1 and start>10:
        # The muted stroke lives on the percussion stem. A fresh bass take
        # plays around the same stroke instead of adding or removing it.
        if after_hours.finger_bass(plan):
            space = not any(6 <= t <= 10 and v == "kick" for t,v,_ in kit)
        else:
            space = not any(t<=9<t+d for t,d,*_ in low)
        if space:
            kit.append((9,"deadpluck",56))
    return sorted(kit),low


def opening_kicks(plan):
    """Hear the actual opening, including Bounce and programmed hook cells."""
    from . import drums
    from .arrangement import Bar
    chart, attacks = [], []
    for i in range(2):
        bar = Bar("Hook", 0, i, 8, False, False, 1., 16)
        chart.append((bar, (), {"drums"}))
        written = [(t % 16, name, v) for t, name, v in plan["drum_events"]
                   if t//16 == i and name == "kick"]
        kit, _ = play(plan, bar, written, [], 0, 0, True, False, "Hook")
        attacks.extend((i*16+t, name, v) for t, name, v in kit)
    if changes := plan["rhythm"].get("hook_edits"):
        attacks = drums.edit_hooks(attacks, chart, changes)
    return [t for t, name, _ in attacks if name == "kick"]
