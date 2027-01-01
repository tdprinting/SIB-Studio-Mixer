"""Fretted rhythm and lead parts. Fingering is ephemeral and rebuilt with the score."""
from dataclasses import dataclass
import random
import re

import numpy as np

from . import drums, guitar_solo, rap, studio_players, theory

SOUNDS = ("live:guitar","live:nylon","live:clean","live:jazzgtr","live:steelgtr","live:twang","live:bridgegtr")
ROLES = ("guitar","nylon","electric","jazzgtr","steelgtr","twang","bridgegtr")
MODES = {"auto":"Follow the song","strum":"Strum","pick":"Fingerpick","written":"As written"}


def settings(idea, seed, chord_rhythm):
    text=(idea or "").lower()
    picking=re.search(r"finger[ -]?(?:pick|style)|travis picking|picked guitar",text)
    mode="pick" if picking else "strum" if re.search(r"\bstrum",text) else "auto"
    solo="on" if re.search(r"\b(?:guitar solo(?:s|ing)?|solo (?:electric |acoustic |nylon |jazz )?guitar|"
                           r"(?:pedal|lap)[ -]steel solo|solo (?:pedal|lap)[ -]steel)\b",text) else "auto"
    if re.search(r"\b(?:no|without) (?:a |any )?(?:guitar )?solos?\b",text):
        solo="off"
    return dict(version=3, seed=seed, mode=mode, comp=chord_rhythm in ("auto","",None),
                solo=solo, bends=not re.search(r"\b(?:no|without) (?:pitch )?bend",text),
                slides=not re.search(r"\b(?:no|without) slid",text),
                feature=bool(re.search(r"\b(?:bend|slide|sliding|vibrato)",text)))


def roles_for_band(roles, config, pinned):
    from .session import ROLE
    if config["mode"] in ("strum","pick") and config["solo"]!="on":
        if len(roles)==1 and roles[0] in ROLES and "chords" not in pinned:
            pinned["chords"]="live:"+ROLE[roles[0]]
            return []
        if not roles:
            pinned.setdefault("chords","live:guitar")
    return roles


def active(plan, part):
    sound = plan["sounds"].get(part)
    return (plan.get("guitar") and (sound in SOUNDS or sound == "live:pedalsteel" and part != "chords") and
            part not in plan.get("edited_parts",()) and part in ("chords","melody","counter"))


def accompany(plan):
    return active(plan,"chords") and plan["guitar"]["comp"] and plan["guitar"]["mode"]!="written"


def country_acoustic(plan):
    """A new country take with a playable acoustic grip, including matched previews."""
    design = plan.get("design") or {}
    return (plan.get("style") == "country" and design.get("country_strings") == 1
            and design.get("country_performance") == 1 and plan.get("humanize", .2) > 0
            and not design.get("manual_comp") and plan.get("density") in ("open", "balanced")
            and plan["sounds"].get("chords") in ("live:guitar", "live:steelgtr", "live:nylon")
            and accompany(plan) and (plan.get("playing") or {}).get("country") is not None
            and not any(plan.get(k) for k in ("reference", "sketch", "instrument_clip", "vocal_fit", "songbook"))
            and (not plan.get("custom_sections") or plan.get("_audition", {}).get("generated_form")))


def change(plan, key, value):
    if not plan.get("guitar"):
        raise ValueError("This take has no guitar settings")
    if key=="mode" and value in MODES:
        if not active(plan,"chords") or not plan["guitar"]["comp"]:
            raise ValueError("Keep the hand-written chord rhythm")
    elif key=="solo" and value in ("off","on","auto"):
        if not any(active(plan,p) for p in ("melody","counter")):
            raise ValueError("No playable lead guitar")
    elif key not in ("bends","slides") or not isinstance(value,bool):
        raise ValueError("Unknown guitar control")
    return dict(plan,guitar=dict(plan["guitar"],**{key:value}))


def soloist(plan):
    cfg=plan.get("guitar")
    if plan.get("sketch") and "melody" in plan.get("edited_parts", ()):
        return None
    if cfg and cfg["solo"]!="off":
        if cfg["solo"] == "auto":
            from . import song_lead
            if song_lead.active(plan):
                return None
        return next((p for p in ("melody","counter") if active(plan,p) and plan.get(p)),None)


def sections(plan, sections):
    """Feature the existing player in a bridge. Custom section masks always win."""
    part=soloist(plan)
    if not part or plan.get("custom_sections"):
        return sections
    items=list(sections)
    if (plan["guitar"]["solo"]=="on" and plan["length"]=="auto_song"
            and not any(s[0]=="Bridge" for s in items)):
        last=max((i for i,s in enumerate(items) if s[0]=="Hook"),default=len(items)-1)
        items.insert(last, ("Bridge",4,.66,{"chords","bass","drums",part}))
    for i,(role,size,energy,parts) in enumerate(items):
        if role=="Bridge":
            items[i]=(role,size,energy,parts|{part})
    return items


def feature_bar(plan, bar, part, has_bridge):
    if not part:
        return False
    if bar.role=="Bridge":
        return True
    if plan["guitar"]["solo"]!="on":
        return False
    return (bar.role in ("Loop","Loop B") or
            (not has_bridge and bar.role=="Hook" and bar.final_hook and bar.i>=bar.size-4))


class Notes(list):
    """Score tuples stay editable. Articulations never enter the user's note data."""
    def __init__(self):
        super().__init__()
        self.fingers={}
        self.solos=set()
        self.landings={}
        self.steel_chords={}


def _solo_phrase(plan, bar, target, hook, previous, *, sung=False):
    """Quote the first hook gesture and answer it in a four-bar solo."""
    seed = plan["guitar"]["seed"]
    rng = random.Random(seed ^ 0x52AA)
    section = bar.i%4
    # Leave the end of the answer for the band. Bring the motif back
    # higher in bar three before walking home over the final chord.
    onset = rng.choice(((0,4,6,10), (0,2,4,8), (2,4,6,10)))
    timings = (onset, (0,4,6), onset[:3]+(8,10,12), (0,2,4,8))[section]
    if section==2 and plan["style"]!="country":
        timings = (0,4,6,8,12)
    notes = [m for t,d,m,v in hook[:5]]
    direction = next((1 if m>notes[0] else -1 for m in notes if m!=notes[0]),1)
    scale = theory.scale_notes(plan["root"],plan["scale"])
    # The two inner strings carry the low answer. Keep the peak in reach
    # of the B and high E strings even when the source was written for keys.
    home = 60+(notes[0]-60)%12
    center = home+(0,-2,4,-1)[section]
    candidates = [n for n in range(55,79) if n%12 in scale]
    chord = [n for n in candidates if n%12 in target] or candidates
    motion = ((0,direction,2*direction,direction), (1,0,-1),
              (0,direction,2*direction,1,2,1), (1,0,-1,-2))[section]
    first = min(chord,key=lambda n:abs(n-center)+.75*max(0,abs(n-(previous or center))-5))
    index = candidates.index(first)
    phrase=[]
    for j,step in enumerate(timings):
        if step>=bar.cut-.2:
            break
        last = j==len(timings)-1 or timings[j+1]>=bar.cut-.2
        stop = min(bar.cut,(14.5,11.7,15.4,13.7)[section] if last else timings[j+1])
        goal = candidates[max(0,min(len(candidates)-1,index+motion[j]))]
        choices = chord if j==0 or last or step==8 else candidates
        if sung and (stop-step-.08)*15/plan["bpm"] >= .24:
            # Keep the call's rhythm against the held vowel. A quick
            # semitone approach can lean on the backing; a long one must
            # leave the chord and its vocal harmonies room to ring.
            choices = [n for n in choices if n in chord or (n-1) % 12 not in target] or chord
        # Prefer an adjacent string or fret to an octave leap. Land on
        # the actual chord rather than hard-coding one pentatonic key.
        prev = phrase[-1][2] if phrase else None
        note = min(choices,key=lambda n:abs(n-goal)+3.8*(n==prev)
                   +(2*max(0,abs(n-prev)-5) if prev else 0))
        length = max(.1,stop-step-(.34 if last else .08))
        vel = (89 if not j else 92 if last else 79 if step%4 else 84)+rng.randint(-4,4)
        phrase.append((step,round(length,4),note,vel))
    return phrase


def solo_line(plan, bar, target, previous):
    """Restate the hook, answer higher, then land on a note of the changed chord."""
    seed=plan["guitar"]["seed"]
    hook=plan.get("melody") or plan["counter"]
    if guitar_solo.enabled(plan) and (player := soloist(plan)):
        if plan["design"]["solo_phrasing"] == 2 and "solo_seed" not in plan["design"]:
            return _solo_phrase(plan, bar, target, hook, previous, sung=True)
        return guitar_solo.write(plan, bar, target, hook, previous, player)
    if plan["guitar"].get("version")==3:
        return _solo_phrase(plan,bar,target,hook,previous)
    pcs=theory.scale_notes(plan["root"],plan["scale"])
    scale=[n for n in range(50,89) if n%12 in pcs]
    chord=[n for n in scale if n%12 in target] or scale
    j=bar.i%4
    head=[n[2] for n in hook[:5]]
    contour=[0]
    for a,b in zip(head,head[1:]):
        contour.append(max(-3,min(3,round((b-a)/1.7))) or (1 if len(contour)%2 else -1))
    contour.extend([2,-1,1,-2,1,2])
    rng=random.Random(seed ^ 0x52AA)
    rhythm=rng.choice(((0,3,5,6,10),(2,4,6,9,10),(0,2,4,7,10),(0,2,5,8,11)))
    if j==1:
        rhythm=rng.choice(((0,6,8,10),(0,4,7,8),(2,5,6,9)))
    elif j==2:
        rhythm=tuple(t for t in rhythm if t<10)+(10,11,12)
    elif j==3:
        rhythm=rng.choice(((0,3,4,7),(1,2,4,6),(0,4,6)))
    if bar.last:
        rhythm=tuple(t for t in rhythm if t<9)
    center=max(61,min(74,head[0])) + (0,3,6,1)[j] + (2 if bar.i>=4 else 0)
    if rap.steady(plan):
        rhythm = ((0,4,6,10), (0,6,8), (0,4,6,8,12), (0,4,6))[j]
        center = max(63,min(69,head[0]-4)) + (0,-2,3,-1)[j]
        scale = [m for m in scale if 57<=m<=76]
        chord = [m for m in scale if m%12 in target] or scale
    near=previous if previous is not None else center
    line=[]
    rng.seed(seed+bar.i+bar.visit*117)
    for k,t in enumerate(rhythm):
        last=k==len(rhythm)-1
        pool=chord if k==0 or t%4==0 or last else scale
        delta=contour[k] * (-1 if j in (1,3) else 1)
        aim=center if k==0 else near+delta*1.75
        if last:
            aim=center+(3 if j in (0,2) and not bar.last else -2)
        def cost(m):
            return (abs(m-aim)+.42*abs(m-center)+1.7*max(0,abs(m-near)-5)
                    + (4 if k and m==near else 0))
        near=min(pool,key=cost)
        gap=(min(14.6,bar.cut-.22) if last else rhythm[k+1])-t
        if gap<=.12:
            break
        vel=(93 if k==0 else 97 if last else 86 if t%4==0 else 77)+rng.randrange(-4,5)
        line.append((t,round(gap*(.82 if last else .97),4),near,vel))
    return line


@dataclass(frozen=True)
class Touch:
    string: int
    mode: str = "plain"
    start: float = 0.
    speed: float = .0
    depth: float = .0
    rate: float = 5.
    noise: str = ""
    soft: bool = False
    balanced: bool = False
    expressive: bool = False
    swell: float = 0.
    fretted: bool = False
    pressure: tuple[float, ...] = ()
    round_pickup: bool = False
    release: float = 0.
    contact: float = 0.
    steel_layer: int = -1
    partner: int = 0
    pick_pressure: float = 0.
    pick_take: int = 0
    precise_tuning: bool = False
    picked_lead: bool = False


def perform(plan,part,score,feel,strength):
    """One right-hand clock. A string cannot ring through the next fret."""
    from . import performance
    cfg=plan["guitar"]
    touch_at=performance.expression(plan, part, cfg["seed"] ^ {"chords":0x701,"melody":0x902,"counter":0x307}[part])
    unit=plan["bpm"]/15
    delta,gate,_=feel
    sw=drums.swing_for(plan)
    chords=part=="chords"
    local_pick = chords and (plan.get("design") or {}).get("comp_phrasing") == 1 and plan.get("density") != "original"
    expressive=cfg.get("version")==3
    balanced=expressive or cfg.get("version")==2
    precise_tuning = (plan.get("design") or {}).get("mix_pass") == 1
    steady=rap.steady(plan)
    natural = (plan.get("design") or {}).get("performance") == 2
    fretted = (cfg.get("fret_touch") == 1 and expressive and natural and not chords
               and plan.get("density") != "original" and part not in plan.get("edited_parts", ())
               and not (plan.get("sketch") or plan.get("reference") or plan.get("instrument_clip")
                        or plan.get("vocal_fit") or plan.get("custom_sections")))
    electric=plan["sounds"][part] in ("live:clean","live:jazzgtr","live:twang","live:bridgegtr")
    bridge_lead = (part == "melody" and plan["sounds"][part] == "live:bridgegtr"
                   and (plan.get("design") or {}).get("phrase_development") == 1
                   and not (plan.get("songbook") or plan.get("vocal_fit")))
    playing=getattr(score,"solos",set())
    fingers=getattr(score,"fingers",{})
    playing_hand = (plan.get("director") or {}).get("string_touch") if part == "melody" else None
    if playing_hand:
        from . import director_strings
        if not director_strings.active(plan):
            playing_hand = None
    landings = getattr(score, "landings", {})
    steel = chords and plan["sounds"][part] == "live:steelgtr" and country_acoustic(plan)
    prev=None
    last_gesture=-32
    last_bend=-32
    solo_start=None
    from . import song_lead
    focused = (expressive and song_lead.active(plan) and part not in plan.get("edited_parts", ())
               and cfg.get("mode") != "written")
    archtop = (chords and focused and plan["sounds"][part] == "live:guitar"
               and plan["design"].get("country_release") == 1 and country_acoustic(plan))
    # One hand for this take. Space lets the string ring; Bounce releases
    # sooner and plays nearer the bridge. Neither moves the written attack.
    hand = random.Random(cfg["seed"] ^ 0x5354).uniform(.8, 1.18)
    acoustic_hand = (chords and focused and plan["design"].get("country_motion") == 1
                     and country_acoustic(plan))
    joined = focused and plan["design"].get("voice_leading") == 1
    dynamic_pick = (focused and (plan["design"].get("period") == 1 or acoustic_hand or
                                 joined and (plan.get("rap") or {}).get("color") == "anthem") and strength > 0
                    and plan["sounds"][part] in ("live:clean", "live:jazzgtr", "live:nylon", "live:steelgtr", "live:guitar"))
    strikes = {}
    relaxed = plan.get("take") == "Space" or plan.get("density") == "open"
    space = relaxed
    tight = plan.get("take") == "Bounce" or plan.get("mood") in ("hype", "aggressive")
    take=[]
    bass_strings=[]
    for t,d,m,v,*_ in sorted(score,key=lambda n:n[0]):
        if playing_hand == "finger" and (t, m) in fingers:
            # Keep these separate until the top line has linked its slides.
            bass_strings.append(director_strings.bass_pick(plan, fingers[t, m], m, t, d, v, unit, strength, sw))
            continue
        rng=touch_at(t)
        down=round(t)
        solo=int(t//16) in playing
        if solo and solo_start is None:
            solo_start=int(t//16)
        elif not solo:
            solo_start=None
        if prev is None or abs(t-prev[0])>.48:
            offset=(delta+rng.uniform(-6,6))*strength*.001*unit
        swing=drums.apply_swing(down,sw)-down if chords else drums.apply_swing(t,sw)-t
        s=max(0.,t+swing+offset)
        duration=max(.05,d*(1+strength*(gate-1)))
        sec=duration/unit
        velocity=max(1,min(127,round(v*(1+strength*rng.uniform(-.08,.07)))))
        string=fingers.get((t,m),m) if chords else -1
        if not chords and part=="melody" and (plan.get("sketch") or {}).get("doubles"):
            # A double stop uses a second string, not a retrigger of the first.
            string = -2 if prev and prev[0]==t else -1
        last=prev[2] if prev else m
        gap=(t-prev[0]-prev[1])/unit if prev else 2.
        mode,start,speed="plain",0.,0.
        depth=0.
        noise=""
        soft=velocity<76 or (chords and cfg["mode"]=="pick" and down%4!=0)
        if chords:
            if archtop and not solo:
                # The normal threshold selects the same soft sample for
                # nearly every string. Let the pick catch the middle pair
                # on stronger strokes. Keep the bass and top strings round.
                if plan["playing"]["country"] == "brushes":
                    soft = velocity < 70 or (cfg["mode"]=="pick" and down%4!=0)
                elif plan["playing"]["country"] in ("porch", "train"):
                    soft = velocity < (62 if string in (3, 4) else 67 if string == 5 else 76)
            if sec<.19 and (down%4 or plan.get("rap")):
                mode="mute"
            # A skipped upstroke must not advance the next bar's random
            # stream or put a new pick noise on its opening thumb stroke.
            crossing = local_pick and prev and int(prev[0]//16) != int(t//16)
            if prev and not crossing and abs(t-prev[0])>.8 and abs(last-m)>5 and rng.random()<.13:
                noise="gtr_mute" if mode=="mute" else "gtr_pickrest"
                if mode=="mute" and not electric and down%16>=10:
                    noise="gtr_brush"

        elif expressive:
            # A slide needs a sounding source. No scooping into a phrase
            # from an unrelated note in the previous section.
            connected = -.03<=gap<.072 and 0<abs(m-last)<=5
            intro = solo and (int(t//16)-solo_start)%4==0
            detail = cfg["feature"] and (natural or not steady) and not solo
            if natural and not solo:
                # Keep the same pickup for the response, with a lighter
                # attack on the changing finger. A long rest gets a new pick.
                soft = connected or velocity < 68
                if connected:
                    velocity = max(1, round(.89*velocity))
                elif sec >= .28 and velocity >= 75:
                    velocity = max(1, round(.95*velocity))
            if bridge_lead and not solo and m >= 66:
                # The high bridge pickup really cuts through. A softer
                # stroke on the answering finger keeps successive plucks
                # distinct without making each one another hard accent.
                reply = connected or (prev and 0 <= gap < .24 and abs(last-m) <= 4)
                if reply or down % 4:
                    soft = True
                    velocity = max(1, round(velocity*(.87 if reply else .94)))
            answer = natural and not solo and connected and abs(m-last) >= 2
            if fretted:
                # A fifth-fret change on every return sounds like a pitch
                # wheel. Re-pick the wide jumps, reserving that long slide
                # for a pickup, a solo or a specific playing request.
                if abs(m-last) > 3 and not cfg["feature"] and t % 16 < 12:
                    answer = False
                if prev and last == m and -.03 <= gap < .07:
                    # Let the fingertip stop a repeated note just before
                    # its next attack, without moving the pick off the grid.
                    pt, pd, pm, pv, old = take[-1]
                    stop = min(.034*unit, .18*(s-pt))
                    if s-pt > .09*unit:
                        take[-1] = (pt, min(pd, s-pt-stop), pm, pv, old)
                if bridge_lead and solo and connected and (down % 4 or m >= 71):
                    soft = True
                    velocity = max(1, round(velocity*.91))
            if joined and part == "counter" and not (cfg["feature"] or solo) and sec < .28:
                # A two-note answer may be only an eighth long. Pick the
                # change (or hammer on below) instead of sliding for most
                # of the answer and lifting as soon as it reaches pitch.
                answer = False
            room = t-last_gesture >= (11 if solo else 28)
            if (room and connected and cfg["slides"] and sec>.14 and
                    ((intro and 2<=t%16<=6) or (detail and rng.random()<.2)
                     or (answer and t-last_gesture >= 48))):
                mode,soft="slide",True
                start=float(last-m)
                speed=min(sec*.46,.026+.011*abs(start))
                if fretted:
                    speed = min(sec*.40, .020 + (.009 if electric else .007)*abs(start))
            elif (room and cfg["bends"] and sec>.36 and m>=56 and t-last_bend>=24
                    and ((solo and t%16>=8) or (detail and rng.random()<.17))):
                mode="bend"
                last_bend=t
                start=-2. if electric and last==m-2 else -1.
                speed=min(sec*.45,rng.uniform(.115,.176))
            elif connected and abs(m-last)<=3 and (down%4 or (solo and rng.random()<.55)):
                mode,soft="legato",True
            elif sec<.16:
                mode="mute"
            if mode in ("slide","legato"):
                # Hold the previous finger right up to the new attack,
                # including when the selected feel would shorten the note.
                pt,pd,pm,pv,old=take[-1]
                if old.mode == "palm":
                    mode, speed, start = "plain", 0., 0.
                else:
                    take[-1]=(pt,max(pd,s-pt),pm,pv,old)
            if sec>.43 or natural and sec>.31:
                depth=(.088 if electric else .042)*rng.uniform(.76,1.17)*min(1.,strength*1.7)
            if speed:
                last_gesture=t
            if mode=="slide" and abs(start)>=3:
                noise="gtr_fingers"
            elif prev and .10<gap<.42 and rng.random()<.35:
                noise="gtr_release"
        else:
            focus=solo or cfg["feature"]
            connected=0 < abs(m-last) <= 5 and -.025 <= gap < .085
            space=t-last_gesture >= ((10 if solo else 24) if balanced else (4 if solo else 7))
            bend_ok = not balanced or (solo and t%16>=8 and sec>.4) or (not steady and sec>.51)
            slide_ok = not balanced or (connected and (solo or not steady or focus))
            if (space and bend_ok and cfg["bends"] and sec>.31 and m>=56 and t-last_bend>=12 and
                    ((solo and t%16>=7) or rng.random()<(.20 if focus else .085))):
                mode="bend"
                last_bend=t
                start=-2. if electric and rng.random()<.6 else -1.
                if balanced:
                    start=-2. if electric and last==m-2 else -1.
                speed=min(sec*.55,rng.uniform(.117,.205))
            elif (space and slide_ok and cfg["slides"] and sec>.115 and abs(last-m)>=1 and
                  ((solo and 2<=t%16<=5 and int(t//16)%2==0) or
                   (2<=abs(last-m)<=7 and rng.random()<(.26 if focus else .12)))):
                mode="slide"
                start=float(max(-4,min(4,last-m)))
                speed=min(sec*.48,.029+abs(start)*.012)
                soft=gap<.065
            elif 0<abs(m-last)<=2 and gap<.07 and down%4 and rng.random()<.50:
                mode,soft="legato",True
            if sec>.32:
                depth=(.16 if electric else .085)*rng.uniform(.76,1.22)*min(1.,strength*1.7)
                if balanced:
                    depth *= .49 if sec>.46 else 0.
            if speed:
                last_gesture=t
            if mode=="slide" and abs(start)>=3:
                noise="gtr_fingers"
            elif prev and gap>.14 and rng.random()<.28:
                noise="gtr_release"
        fretted_slide = fretted
        landing = landings.get((t, m))
        if (landing and landing[0] == "fall" and expressive and not solo and not chords
                and cfg["slides"] and strength > 0 and sec >= .4):
            # A written two-beat handoff has two audible pitches: strike the
            # upper one cleanly, travel down the frets and settle on the lower.
            mode, start = "fall", float(landing[1])
            speed = min(.89, .77*sec)
            depth = .058*min(1., strength*2.2)
            soft, noise = False, ""
            last_gesture = t
        elif (landing and mode == "plain" and expressive and not solo and not chords
                and t-last_gesture >= 24 and sec >= .255 and strength > 0):
            kind, distance = landing
            if cfg["slides" if kind == "slide" else "bends"]:
                mode, start = kind, float(distance)
                if kind == "slide":
                    speed = min(.39*sec, .034+.015*abs(start))
                    fretted_slide = True
                else:
                    speed = min(.36*sec, .088+.014*abs(start))
                    last_bend = t
                velocity = max(1, round(velocity*.92))
                noise = ""
                depth = .053*min(1., strength*2.2) if sec > .35 else 0.
                last_gesture = t
        contact = release = 0.
        if focused and mode != "mute" and not solo:
            # A small early release stops a short upstroke. Allow a long
            # picked note to keep its sampled decay until a new fret wins.
            # A gap big enough for a slide does not change the take's feel.
            # Older performances used that interval for their release too.
            open_hand = relaxed if dynamic_pick else space
            ring = .58 if open_hand else .30 if tight else .46
            if chords:
                ring = .40 if cfg["mode"] == "pick" else .34
            release = min(ring, .15+.62*sec)
            if not electric:
                release *= .88
            if plan["sounds"][part] in ("live:clean", "live:jazzgtr") and mode == "plain":
                touch_level = min(1., max(0., (velocity-48)/46.))
                contact = hand*(.095+.25*touch_level)*(.54 if soft else 1.)
                contact *= .68 if open_hand or chords else 1.15 if tight else 1.
        # Chord velocities already leave room for a singer. Match the three
        # recorded attacks to the guitarist's range without changing MIDI.
        layer = -1
        if steel and 0 <= string < 6:
            layer = 0 if velocity < 59 else 1 if velocity < 73 else 2
        pressure = 0.
        strike = 0
        if dynamic_pick and not solo:
            # Track successive attacks on *this pitch*, including the pickup
            # before a preview. Chord and lead players use different forces.
            strike = strikes.get(m, 0)
            strikes[m] = strike + 1
            pressure = max(.08, min(1., (velocity-(37 if chords else 44))/54.))
            if prev and not chords and gap < .09:
                pressure *= .67 if mode in ("legato", "slide") else .86
            if down % 4:
                pressure *= .88
            elif not chords and gap >= .16 and mode == "plain":
                pressure = min(1., pressure+.055)
            if strike % 2 and mode == "plain":
                pressure *= .91
            if acoustic_hand and 0 <= string < 6:
                # The thumb catches a low string on the first and third
                # beat. Let a return brush glance off the treble strings.
                # The same-string choke in play() still wins over the tail.
                thumb = string < 3 and down % 8 == 0
                up = down % 4 != 0
                energy = min(1., strength*1.85)
                factor = 1.16 if thumb else .68 if up else 1.04 if string in (3, 4) else .91
                pressure = min(1., pressure*(1.+energy*(factor-1.)))
                if mode == "plain":
                    release *= 1.+energy*(.24 if thumb else -.32 if up else .09)
                velocity = max(1, min(127, round(velocity*(
                    1.+energy*(.025 if thumb else -.068 if up else -.022 if string == 5 else 0.)))))
            contact *= .58+.38*pressure
        picked_lead = bool(joined and not chords and pressure and mode == "plain"
                           and plan["sounds"][part] in ("live:clean", "live:jazzgtr"))
        if picked_lead and contact:
            # Bring out a quiet stroke. Compress the strongest attacks
            # gradually so Hook and Bounce keep different pick weights.
            contact = .084+1.44*contact
            if contact > .30:
                extra = contact-.30
                contact = .30+extra/(1.+8.*extra)
        if playing_hand == "palm" and mode == "plain" and not solo:
            # The palm can lift off a longer landing note.
            lift = sec >= .57 and (prev is None or gap > .13)
            mode, release, depth = "palm", .115 if lift else .078, 0.
            duration = min(duration, unit*(.58 if lift else .29 if down % 4 else .395))
            contact *= .52
            soft = velocity < 84 or lift
            picked_lead = False
        touch=Touch(string,mode,start,speed,depth,rng.uniform(4.55,5.95),noise,soft,balanced,expressive,
                    fretted=fretted_slide and mode in ("slide", "fall"),round_pickup=fretted and bridge_lead,
                    release=release, contact=contact, steel_layer=layer, pick_pressure=pressure,
                    pick_take=strike, precise_tuning=precise_tuning, picked_lead=picked_lead)
        take.append((s,duration,m,velocity,touch))
        prev = t, min(d, duration) if mode == "palm" else d, m
    take.extend(bass_strings)
    take.sort(key=lambda n:n[0])
    following={}
    for i in reversed(range(len(take))):
        s,d,m,v,touch=take[i]
        if touch.string in following:
            d=min(d,max(.005,following[touch.string]-s-.005*unit))
        following[touch.string]=s
        take[i]=(s,d,m,v,touch)
    return take,0.,True


def pitch(touch,seconds):
    """Semitones from the target. The sampler and MIDI use the same curve."""
    value=0.
    if touch.speed:
        lead = .24*touch.speed if touch.mode == "fall" else .025 if touch.mode == "bend" else .0
        x=np.clip((seconds-lead)/max(.001,touch.speed-lead),0.,1.)
        value=touch.start*(1-x*x*(3-2*x))
        if touch.fretted and touch.mode in ("slide", "fall"):
            # The string briefly settles at each fret on the way to the
            # target. The continuous curve also drives exported MIDI bends.
            value = value - .125*np.sin(2*np.pi*value)
    if touch.depth:
        age=np.maximum(seconds-max(.19,touch.speed+.035),0.)
        cycles=2*np.pi*touch.rate*age
        if touch.expressive:
            cycles=cycles+.145*np.sin(2*np.pi*1.75*age)
        value=value+touch.depth*np.minimum(1.,age/.14)*np.sin(cycles)
    return value


def _calibrate(wave, midi, sr, *, precise=False):
    """Measure one pitched recording per render, without changing cached audio."""
    body = wave[round(.045*sr):round(.255*sr)]
    if precise:
        # At 44.1 kHz the adjacent correlation peaks are nearly equal.
        # A float32 dot product can move the fitted pitch by .03 cents
        # between WASM and Windows. That phase error grows through a held
        # string. Promote just the 210 ms analysis window, once per take.
        body = body.astype(np.float64, copy=False)
    body = body.mean(axis=1)
    if len(body)<.12*sr:
        return 0, 1., 0.
    level = np.std(body)
    if level<1.e-5:
        return 0, 1., 0.
    gain = float(np.clip((.168/level)**.60,.74,1.58))
    # Align late recordings while retaining the quiet start of the pick.
    attack = np.max(np.abs(wave[:round(.105*sr)]),axis=1)
    first = np.argmax(attack>.36*attack.max())
    trim = int(np.clip(first-round(.006*sr),0,round(.028*sr)))
    # Only correct a strong, unambiguous fundamental near the written
    # pitch. Fit the autocorrelation peak between two sample positions.
    period = sr/(440*2**((midi-69)/12))
    lo,hi = max(1,int(period*.96)-1),round(period*1.04)+2
    if period<9 or hi*3>=len(body):
        return trim, gain, 0.
    x = body-body.mean()
    ref = x[:-hi]
    corr = np.correlate(x[lo:],ref,mode="valid")
    i = int(np.argmax(corr))
    if i==0 or i+1==len(corr) or corr[i]<.81*np.dot(ref,ref):
        return trim, gain, 0.
    left,peak,right = corr[i-1:i+2]
    lag = lo+i+.5*(right-left)/max(1.e-10,2*peak-left-right)
    cents = 1200*np.log2(period/lag)
    correction = -cents*.87 if 3<abs(cents)<32 else 0.
    return trim, gain, correction


def _pickup_eq(wave, sr):
    """Find a dominant upper partial on this stroke, past the pick transient."""
    from .. import dsp
    body = wave[round(.038*sr):round(.178*sr)]
    if len(body) < .06*sr:
        return None
    n = 1 << (len(body)-1).bit_length()
    # A stereo recording can have different phase at the two microphones.
    # Sum their power rather than measuring just what survives a mono sum.
    windowed = body*np.hanning(len(body))[:, None]
    power = np.sum(abs(np.fft.rfft(windowed, n, axis=0))**2, axis=1)
    lo, hi = round(1230*n/sr), min(len(power), round(3550*n/sr))
    total = float(power.sum())
    if lo >= hi or total < 1.e-7:
        return None
    peak = lo + int(np.argmax(power[lo:hi]))
    share = float(power[peak-3:peak+4].sum())/total
    if share <= .13:
        return None
    return dsp.biquad_sos("peak", peak*sr/n, sr, q=2.35, gain_db=-min(5.2, (share-.13)*13))


def _warp(wave,touch,n,sr,cents=0.):
    if not (touch.speed or touch.depth or cents):
        return wave[:n]
    # Integrate playback speed to avoid jumping between sample positions.
    if touch.speed or touch.depth:
        position=np.cumsum(np.exp2((pitch(touch,np.arange(n)/sr)+cents/100.)/12.))-1.
    else:
        position=np.arange(n)*np.exp2(cents/1200.)
    position=np.clip(position,0.,len(wave)-1)
    indices=position.astype(np.int64)
    frac=(position-indices).astype(np.float32)[:,None]
    return wave[indices]*(1-frac)+wave[np.minimum(indices+1,len(wave)-1)]*frac


def _bridge_grip(signal, string, note, attack):
    """Seat the fretboard across the keys, with a quiet opposite pick."""
    positions = (.19, .17, .075, -.07, -.17, -.24)
    pan = positions[string] if string < 6 else max(-.23, min(.18, (54-note)*.017))
    spread = studio_players.seat(signal, pan)
    n = min(len(signal), len(attack))
    if n < 3:
        return spread
    # Use the actual other stroke at the same pitch, never a delayed
    # copy. Keep coherent attacks quieter to avoid a spike or a hollow
    # downmix. Only the primary string sustains into the next grip.
    main = signal[:n, 0]
    other = attack[:n]
    energy = float(np.dot(main, main))
    extra = float(np.dot(other, other))
    if min(energy, extra) < 1.e-10:
        return spread
    linked = min(1., abs(float(np.dot(main, other))) / (energy*extra)**.5)
    amount = min(.27, .21*(energy/extra)**.5)*(1.-linked)
    head = other*amount
    if n < len(attack):
        head *= np.linspace(1., 0., n, dtype=np.float32)
    close, far = (1.29, .53) if pan >= 0 else (.53, 1.29)
    spread[:n, 0] += close*head
    spread[:n, 1] += far*head
    return spread


def _pick_attack(signal, contact, midi, stroke, index, sample, sr, cache):
    """Blend just the front of a real bridge pickup into a round neck tone.

    Match the pitch and the onset, then keep the bright component of the
    pick. No second sustained note, sample rotation or new MIDI event.
    """
    roots = index.get("bridgegtr")
    if not roots or len(signal) < .046*sr:
        return
    root = min(roots, key=lambda k: (abs(midi-k), k))
    if abs(root-midi) > 3:
        return
    takes = roots[root].get(0)
    if not takes:
        return
    file = takes[stroke % len(takes)]
    key = file, midi-root
    if key not in cache:
        raw = sample(file, midi-root, sr)
        trim, _, _ = _calibrate(raw, midi, sr)
        front = raw[trim:trim+round(.162*sr), 0]
        # Subtract the earlier position of the string to emphasize the
        # high partials of just this pick. Fade before the steady tone.
        lag = max(1, round(sr*.0001))
        edge = np.zeros_like(front)
        edge[lag:] = front[lag:] - front[:-lag]
        edge *= np.linspace(1., 0., len(front), dtype=np.float32)**1.4
        cache[key] = edge
    n = min(len(cache[key]), len(signal))
    if n < 8:
        return
    body, edge = signal[:n, 0], cache[key][:n]
    level = float(np.dot(body, body))
    power = float(np.dot(edge, edge))
    if min(level, power) <= 1.e-10:
        return
    # Do not change the level or polarity of the fundamental.
    common = float(np.dot(body, edge))/level
    amount = min(.83, contact*(level/power)**.5)
    signal[:n] += ((edge-common*body)*amount)[:, None]


def _pick_pressure(wave, sr):
    """Balance the recorded attack and string separately, before velocity.

    Some hard electric picks have a much quieter sustain than the soft
    layer. Measure a short, settled portion of this exact string/pitch and
    tame only the front of an unusually percussive take.
    """
    def rms(samples):
        return float(np.sqrt(np.mean(samples*samples))) if len(samples) else 0.
    attack = rms(wave[:round(sr*.042)])
    body = rms(wave[round(sr*.058):round(sr*.265)])
    if body < .006 or not attack:
        return None
    level = float(np.clip((.146/body)**.80, .68, 2.14))
    strength = float(np.clip((1.65*body/attack)**.72, .55, 1.))
    return level, strength


def _touch_string(audio, sr, pressure, balance):
    if balance is None:
        return
    # Retain the recorded pick noise. Ease back into the string's
    # original sustain over the first tenth of a second.
    n = min(len(audio), round(.105*sr))
    if not n:
        return
    amount = min(1., balance[1]*(.88+.18*pressure))
    shape = np.linspace(0., 1., n, dtype=np.float32)
    audio[:n] *= (amount+(1.-amount)*shape*shape*(3.-2.*shape))[:, None]


def _picked_release(events, i, sr):
    """Stop at the next finger or let a second string ring briefly."""
    t, m, _, d, touch = events[i]
    when, note, _, length, following = events[i+1]
    if not (touch.picked_lead and following.picked_lead):
        return None
    if (min(d, length) < .11 or when-t < .095 or when-t-d > .090):
        return None
    stop = round(when*sr)
    if m == note:
        # The next pick starts from a briefly damped string.
        return stop-round(.005*sr), round(.054*sr)
    if abs(note-m) in (3, 4, 5, 7) and min(note, m) >= 45 and max(note, m) <= 82:
        # Adjacent guitar strings are a fourth (or major third) apart.
        # These reaches fit under one hand. The player lifts the first
        # finger after the next pick and before a third note can enter.
        ring = min(.082, length*.29)
        if i+2 < len(events):
            ring = min(ring, max(0., (events[i+2][0]-when)*.44))
        return stop+round(ring*sr), round((.043+ring)*sr)
    return stop, round(.041*sr)


def _lead_attack(signal, sr, touch):
    """Let the attack settle back into the recorded decay before the vibrato."""
    n = min(len(signal), round(.215*sr))
    u = np.linspace(0., 1., n, dtype=np.float32)
    gain = (.13+.16*touch.pick_pressure) if touch.soft else (.22+.18*touch.pick_pressure)
    signal *= 1.-.37*gain
    signal[:n] *= (1.+gain*(1.-u)**2)[:, None]


def play(name, events, sr, frames, index, stroke, sample, *, first=0, skip=()):
    """Recorded attacks and hand noises with independent string releases."""
    out=np.zeros((frames,2),np.float32)
    counts={}
    next_by_string={}
    limits={}
    for i in reversed(range(first, len(events))):
        t,m,v,d,touch=events[i]
        if touch.string in next_by_string:
            limits[i]=next_by_string[touch.string]
        # A connected finger change crossfades the two recorded timbres.
        # The MIDI notes still meet cleanly at the written attack.
        overlap = .013 if touch.expressive and touch.mode in ("slide","legato") else 0.
        next_by_string[touch.string]=round((t+overlap)*sr)
    waves={}
    picks={}
    pickup_filters={}
    pressure_cache={}
    def pick(group,m,hard,balance=False,*,skip=False,layer=-1,alternate=False,precise=False):
        if layer >= 0:
            # Fret one borrows fret two rather than transposing an open string.
            root=min(index[group],key=lambda k:(abs(m-k),-k))
            file=index[group][root][layer][0]
        else:
            root=min(index[group],key=lambda k:(abs(m-k),k))
            if alternate:
                # A neighbour in the same session is a different real strike.
                # No more than a whole tone of transposition, always tuned
                # against the destination note by _calibrate.
                other = [k for k in index[group] if k != root and abs(m-k) <= 2]
                if other:
                    root = min(other, key=lambda k: (abs(m-k), k))
            file=stroke(group,root,hard,counts,index)
        if skip:
            return
        key=(file,m-root,balance,precise)
        if key not in waves:
            wave=sample(file,m-root,sr)
            trim,gain,cents=_calibrate(wave,m,sr,precise=precise) if balance else (0,1.,0.)
            waves[key]=wave[trim:],gain,cents
        return (*waves[key], root, file)
    for i,(t,m,v,d,touch) in enumerate(events):
        a=round(t*sr)
        if a>=frames or d<=0 or v<=0:
            continue
        pressure = touch.pick_pressure
        hard = pressure >= (.62 if name == "jazzgtr" else .69) if pressure else v >= 88
        alternate = pressure and name in ("jazzgtr", "nylon", "steelgtr") and touch.pick_take % 4 in (1, 2)
        group=name
        layer=-1
        # The second acoustic part keeps its own instrument. If an older
        # installation lacks the new bank, fall back to the original Martin.
        if name=="steelgtr" and touch.steel_layer >= 0 and f"steel_string_{touch.string}" in index:
            group=f"steel_string_{touch.string}"
            layer=touch.steel_layer
        elif name=="twang":
            if touch.mode=="legato" and i and events[i-1][1]<m:
                group="twang_hammer"
            elif touch.mode=="mute":
                group="twang_short"
            elif touch.soft:
                group="twang_soft"
        elif name=="guitar" and touch.soft:
            group="gtr_soft"
        elif name=="clean" and (touch.soft or hard):
            group="gtr_lead"
        elif name=="jazzgtr" and ((pressure >= .5) != bool(touch.pick_take % 2) if pressure else i%3==1):
            group="gtr_pickup"
        if group not in index:
            group=name
        sound = "twang_release" if name=="twang" and touch.noise=="gtr_release" else touch.noise
        if i < first or i in skip:
            pick(group, m, hard, skip=True, layer=layer, alternate=alternate)
            if sound and sound in index:
                pick(sound, events[i-1][1] if touch.noise=="gtr_release" else 0, False, skip=True)
            continue
        wave,gain,cents,root,file=pick(group,m,hard,touch.balanced,layer=layer,alternate=alternate,
                                       precise=touch.precise_tuning)
        mute=touch.mode=="mute"
        release=.035 if mute else .12 if touch.string<0 else .28
        if touch.expressive and touch.string<0 and not mute:
            release=.19
        if touch.release:
            release=touch.release
        end=min(frames,limits.get(i,frames),a+len(wave),a+round(sr*(d+release)))
        damp = 0
        if touch.picked_lead and i+1 < len(events):
            handoff = _picked_release(events, i, sr)
            if handoff is not None:
                stop, damp = handoff
                end = min(frames, stop, a+len(wave), a+round(sr*(d+release)))
        n=end-a
        if n<3:
            continue
        balance = None
        if touch.pick_pressure:
            key = file, m-root
            if key not in pressure_cache:
                pressure_cache[key] = _pick_pressure(wave, sr)
            balance = pressure_cache[key]
            if balance is not None:
                gain = balance[0] if name in ("jazzgtr", "clean") else .45*balance[0]+.55*gain
        signal=_warp(wave,touch,n,sr,cents)*(gain*(v/112.)**1.23)
        if balance is not None:
            _touch_string(signal, sr, touch.pick_pressure, balance)
        if touch.contact:
            _pick_attack(signal, touch.contact, m, i, index, sample, sr, picks)
        if touch.picked_lead:
            _lead_attack(signal, sr, touch)
        if touch.round_pickup and name=="bridgegtr":
            from .. import dsp
            # Cache coefficients, not a second copy of each long recording.
            # Filtering the played portion also leaves the shared takes dry.
            key=file,m-root
            if key not in pickup_filters:
                pickup_filters[key]=_pickup_eq(wave,sr)
            signal=dsp.sosfilt(pickup_filters[key],signal)
        if name=="bridgegtr" and touch.string>=0:
            # Looking up a companion must not consume the next pick.
            # The high frets have one dynamic, the lower frets two.
            layers=index[group][root]
            takes=layers[int(hard and 1 in layers)]
            head=()
            if len(takes)>1 and not (touch.speed or touch.depth):
                other=takes[(takes.index(file)+len(takes)//2)%len(takes)]
                key=other,m-root
                if key not in picks:
                    front=sample(other,m-root,sr)[:round(.09*sr),0]
                    picks[key]=front*np.linspace(1.,0.,len(front),dtype=np.float32)**2
                head=picks[key]
            signal=_bridge_grip(signal,touch.string,m,head)
        if touch.balanced:
            # A hammer-on has much less pick energy than a fresh attack.
            seconds=.026 if touch.mode in ("legato","slide") else .006 if touch.string<0 else .0018
            if touch.expressive and touch.mode in ("legato","slide"):
                seconds=.009 if group=="twang_hammer" else .018
            k=min(n,max(1,round(sr*seconds)))
            signal[:k]*=np.linspace(0,1,k,dtype=np.float32)[:,None]
        if touch.soft:
            front=min(n,round(.068*sr))
            signal[1:front]=.48*signal[1:front]+.52*signal[:front-1]
        if touch.mode == "palm":
            # A little pressure at the bridge damps the string progressively.
            decay = (.258 if touch.release > .1 else .14)+.068*touch.pick_pressure
            signal *= np.exp(-np.arange(n, dtype=np.float32)/(sr*decay))[:, None]
        if mute and group!="twang_short":
            signal*=np.exp(-np.arange(n,dtype=np.float32)/(sr*.082))[:,None]
        if touch.mode in ("legato","slide") and not touch.expressive:
            k=min(n,round(sr*(.014 if touch.soft else .005)))
            signal[:k]*=np.linspace(.045,1,k,dtype=np.float32)[:,None]
        fade = min(n, max(min(round(.28*n), damp), round(.012*sr), n-round(d*sr)))
        tail = np.linspace(1, 0, fade, dtype=np.float32)
        if touch.release:
            # A fingertip settling back on the string, free of a sudden
            # change in slope at the end of a sustained note.
            tail *= tail*(3.-2.*tail)
        else:
            tail *= tail
        signal[-fade:] *= tail[:, None]
        out[a:end]+=signal
        if sound and sound in index:
            rel=touch.noise=="gtr_release"
            noise=pick(sound,events[i-1][1] if rel else 0,False)[0]
            level=.025 if rel else .019 if touch.noise in ("gtr_fingers","gtr_brush") else .043
            begin=max(0,a-round(sr*(.048 if rel else .019)))
            stop=min(frames,begin+len(noise),begin+round(.14*sr))
            if stop>begin:
                out[begin:stop]+=noise[:stop-begin]*(level*np.linspace(1,0,stop-begin,dtype=np.float32)**2)[:,None]
    return out
