"""Compose around a transcribed hook without retaining the source recording."""
from __future__ import annotations

from . import phrases, theory, balance


def active(plan):
    return bool((plan.get("sketch") or {}).get("rebuild"))


def band(sketch, style, roles, sounds):
    """A player chosen in the clip dialog leads, unless a sound was pinned."""
    from .session import ROLE
    chosen = dict(sounds or {})
    if sketch.player.startswith("live:"):
        chosen.setdefault("melody", sketch.player)
        parts=["live:"+ROLE[r] for r in roles if r in ROLE and "live:"+ROLE[r]!=chosen["melody"]]
        backing={"live:"+k for k in ("guitar","nylon","steelgtr","stage73","fmkeys","grand",
                                     "piano","strings","jazzgtr","clean","clavi","organ","harp")}
        chord=next((s for s in parts if s in backing),None)
        if chord:
            chosen.setdefault("chords",chord)
            parts.remove(chord)
        if parts and parts[-1]!="live:voxair":
            chosen.setdefault("counter",parts[-1])
    if style=="country":
        chosen.setdefault("chords", "live:guitar" if chosen.get("melody")=="live:steelgtr"
                          else "live:steelgtr")
    elif chosen.get("melody") in ("live:steelgtr","live:nylon","live:clean"):
        # Keep another guitar from playing the same figure at the same pitch.
        if style in ("trap","melodic_trap","drill"):
            chosen.setdefault("chords","live:strings")
        elif style in ("boombap","rnb","lofi"):
            chosen.setdefault("chords","live:stage73")
    return chosen


def _near(m, pcs):
    return phrases.nearest(m,pcs,36,91)


def _turn(m, pcs, direction):
    """Next chord tone without a large leap."""
    options = [m+i*direction for i in range(1,8) if (m+i*direction)%12 in pcs]
    return options[0] if options and 39<=options[0]<=86 else _near(m,pcs)


def hook(plan):
    """Keep the pick pattern. Develop repeated strums into a singable phrase."""
    line = plan["melody"]
    scale = set(theory.scale_notes(plan["root"],plan["scale"]))
    out = []
    for j,(s,d,m,v) in enumerate(line):
        bar,beat = divmod(int(s),16)
        before = line[j-1][2] if j else m
        after = line[j+1][2] if j+1<len(line) else m
        # Repair a short isolated octave detection error surrounded by
        # the same note. Long jumps and intentional chromatic runs survive.
        if d<=2.1 and before==after and abs(m-before)==12:
            m=before
        if d<2 and m%12 not in scale and before==after and abs(m-before)>5:
            m=_near(before,scale)
        repeated = m==before or m==after
        # Leave space for the next pick and preserve real rests.
        accent = 7 if beat==0 else 2 if beat%4==0 else -6
        vel = min(111, max(46,round(83+.66*(v-88)+accent)))
        gate = .91 if d>3 else .82 if repeated else .96
        out.append((s,round(d*gate,3),int(m),vel))
    return out


def reharmonize(sketch,root,scale,prog,style):
    """Change the bass under a repeated dyad without changing either note."""
    if not sketch.doubles or len(prog)<4 or len(set(prog))>2:
        return prog
    choices=list(prog)
    positions=(2,3,6) if style in ("rnb","boombap") else (2,6) if style=="country" else (4,5)
    upper=dict(sketch.doubles)
    for i in positions:
        if i>=len(prog):
            continue
        tones={m%12 for t,d,m,v in sketch.melody if t//16==i}
        tones.update(m%12 for t,m in upper.items() if t//16==i)
        if len(tones)!=2:
            continue
        for degree in range(len(theory.scale_notes(root,scale))):
            pitches=theory.chord(root,scale,degree)
            if (degree!=prog[i] and pitches[2]-pitches[0]==7
                    and tones.issubset({p%12 for p in pitches})):
                choices[i]=degree
                break
    return choices


def harmony(plan,bar,original):
    """Keep the source in every hook, move away and return in other sections."""
    if plan["scale"] not in ("major","minor"):
        return original
    minor = plan["scale"]=="minor"
    i=bar.i
    if bar.role=="Verse":
        # Leave a recognizable quotation at the end of the verse.
        if i%4>=2:
            return original
        return ((3,5,0,2) if minor else (5,3,1,4))[(i%2)+2*((i//4+bar.visit)%2)]
    if not active(plan):
        return original
    if bar.role=="Bridge":
        return ((3,2,5,4) if minor else (5,1,3,4))[i%4]
    if bar.role=="Pre-Hook":
        return ((3,5,6,4) if minor else (1,3,5,4))[i%4]
    if bar.role=="Outro" and bar.last:
        return 0
    return original


def line(plan,bar,source,pcs):
    """Each section has a different job. Let the first hook state the riff."""
    role,i = bar.role,bar.i
    keep = list(source)
    level = 1.
    if role=="Verse":
        # Short two-bar response in the space between vocal lines.
        if i%4<2:
            return []
        level = .76
        if not bar.visit:
            keep = source[:1] if i%4==2 else source[-2:]
        else:
            keep = source[:2] if i%4==2 else source[::2]
    elif role=="Intro":
        level = .84
        keep = source if i>=2 else source[:2]
    elif role=="Outro":
        level = .75
        if bar.last:
            return [(0,11.8,_near(source[0][2],{plan["root"]}),70)]
        keep=source[:2]
    elif role in ("Bridge","Pre-Hook"):
        level=.83
        keep=source[::2] if i%2 else source[:2]
    elif role=="Hook" and bar.visit:
        # Stop the penultimate answer early on the second hook so the
        # returning full line on the last chorus has somewhere to grow.
        if not bar.final_hook and i%4==3:
            keep=source[:max(1,len(source)//2)]
    out=[]
    for j,(t,d,m,v) in enumerate(keep):
        if role in ("Bridge","Pre-Hook","Verse","Outro"):
            m=_near(m,pcs)
        if (role=="Hook" and bar.visit and not plan["sketch"].get("doubles")
                and i%2 and t==6 and j and m==keep[j-1][2]):
            m=_turn(m,pcs,-1 if i%4==3 else 1)
        out.append((t,d,m,min(119,round(level*v))))
    if role in ("Intro","Hook","Loop","Loop A","Loop B") and plan["sketch"].get("doubles"):
        doubles=dict(plan["sketch"]["doubles"])
        start=(i+(4 if role=="Loop B" else 0))%plan["sketch"]["melody_bars"]*16
        out += [(t,d,doubles[start+t],round(v*.76)) for t,d,m,v in out if start+t in doubles]
    return sorted(out)


def response(plan, bar, pcs):
    """Develop a two-bar quotation where the player or vocalist leaves a gap.

    Choose a real interval and its spacing from the performance. Repeat its
    rhythm over the next chord, then answer with a longer resolving tone.
    """
    seed = plan.get("arrangement_seed", plan["seed"])
    voice = plan["sounds"]["counter"]
    short = voice in ("live:brass", "live:clavi", "live:pizz", "live:glass")
    warm = plan["style"] in ("rnb", "lofi", "boombap")
    # Find a change of pitch, including notes straddling the bar line.
    line = plan["melody"]
    pairs = [(a,b) for a,b in zip(line,line[1:]) if 1.8 <= b[0]-a[0] <= 8 and 0 < abs(b[2]-a[2]) <= 9]
    if pairs:
        a,b = pairs[(seed//7 + bar.visit + bar.phrase) % len(pairs)]
        interval = b[2]-a[2]
        gap = max(2, min(6, round(b[0]-a[0])))
    else:
        a = max(line, key=lambda n:n[3])
        gap = max(2, min(6, round(a[1])))
        interval = 4 if seed % 2 else -3
    if plan["style"] == "country":
        gap = 2 * max(1, round(gap/2))
    space = plan["density"] == "open" or plan.get("take") == "Space"
    center = (57 if voice in ("live:cello","live:brass") else 67 if warm else 71)
    center += (seed//13)%5 - 2
    if bar.i % 4 >= 2:
        interval = -interval
    first = phrases.nearest(center, pcs)
    second = phrases.nearest(first+interval, pcs-{first%12} or pcs)
    tail = bar.role == "Verse" or bar.i % 2 == 1
    # Put a response on the same subdivision as the original pick, but
    # leave the front of the vocal line and the pre-hook pickup empty.
    entry = (6 if warm else 8) if tail else (0 if seed%2 else 4)
    entry += int(a[0]) % (2 if plan["style"] == "country" else 4)
    if tail:
        first,second = second,first
    if bar.cut - entry < 1:
        return []
    single = (tail and (space or bar.last or bar.role != "Verse")) or entry+gap > bar.cut-1.5
    hold = 2.25 if short else 5.6
    if single:
        return [(entry,min(hold,bar.cut-entry-.2),second,78)]
    return [(entry,min(hold,gap-.26),first,72),
            (entry+gap,min(hold,bar.cut-entry-gap-.2),second,83)]


def pocket(plan,bar,kit,cut):
    """Echo one offbeat from the phrase in the kick before the bass is written."""
    if (not (plan.get("sketch") or {}).get("follow") or bar.role not in ("Hook","Loop","Loop A","Loop B")
            or plan.get("reference") or not kit or "drums" in plan.get("edited_parts",())):
        return kit
    idx=(bar.i+(4 if bar.role=="Loop B" else 0))%plan["loop_bars"]
    back=[s for s,v,_ in kit if v in ("snare","clap","rim")]
    options=[(s%16,v) for s,d,m,v in plan["melody"] if s//16==idx and
             2<=s%16<=min(11,cut-2) and s%4 and all(abs(s%16-t)>1 for t in back)]
    if not options:
        return kit
    t,vel=max(options,key=lambda n:n[1]-.7*n[0])
    if any(abs(s-t)<.25 for s,v,_ in kit if v=="kick"):
        return kit
    if balance.automatic(plan):
        # A melody accent can *replace* an interior kick. Let a downbeat
        # stand alone, and preserve a deliberate rest ahead of the next bar.
        interior = [s for s,v,_ in kit if v == "kick" and 0 < s < 13]
        if not interior or bar.i%4 == 3 and not bar.final_hook:
            return kit
        closest = min(interior, key=lambda s: abs(t-s))
        if abs(closest-t) > 4:
            return kit
        kit = [h for h in kit if h[:2] != (closest, "kick")]
    # Preserve the downbeat and the pickup into the following bar.
    other=[n for n in kit if n[1]!="kick" or n[0]==0 or abs(n[0]-t)>=3]
    return sorted([*other,(t,"kick",min(103,round(vel*.9)))])


def strums(plan,bar,low,notes):
    """Turn the detected accents into downstrokes and lighter return brushes."""
    b = (bar.i + (4 if bar.role=="Loop B" else 0))%plan["loop_bars"]
    part = [(int(s%16),d,v) for s,d,m,v in plan["melody"] if int(s//16)==b]
    if balance.active(plan) and len(part) >= 3:
        # The fret hand keeps the grip through runs. Alternate a brush with a
        # lighter answer, leaving the lead alone on quick repeated attacks.
        sparse = plan["density"] == "open" or plan.get("take") == "Space"
        seed = plan.get("arrangement_seed",plan["seed"])
        stride = 5 if sparse else 3 if bar.final_hook or plan["density"]=="full" else 4
        keep = [part[0]]
        for t,d,v in part[1:]:
            if t-keep[-1][0] < stride or t >= 15:
                continue
            if (t%4 and (seed+bar.i+bar.visit)%3 == 1 and t < 8 and len(part)>3):
                continue
            keep.append((t,d,v))
        part = [(t,max(d, min(5., (keep[i+1][0] if i+1<len(keep) else 16)-t-.6)),v)
                for i,(t,d,v) in enumerate(keep)]
    out=[]
    for i,(t,d,v) in enumerate(part):
        gap=(part[i+1][0] if i+1<len(part) else 16)-t
        up=t%4>=2
        if up:
            chord=list(reversed(notes[-(2+(v>90)):]))
        elif t==0:
            chord=notes[:-1] if len(notes)>3 else notes
        else:
            chord=notes[-4:] if bar.final_hook else notes[-3:]
        if bar.role=="Intro" and not i:
            chord=[low]+[m for m in chord[-2:] if m!=low]
        out.append((t,min(gap-.05,d+.52),round(v*(.76 if up else .88)),chord))
    return out
