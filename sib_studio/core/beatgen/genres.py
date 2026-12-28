"""Genre-specific accompaniment written into the same bar score as MIDI and playback."""
from __future__ import annotations

import random
import re
from . import theory as T

STYLES = ("country", "boombap", "rnb", "trap", "melodic_trap")


def choose(plan, chord_rhythm):
    rng = random.Random(plan["seed"] ^ 0xA7F5)
    text = (plan.get("idea") or "").lower()
    train = bool(re.search(r"\b(train|railroad|bluegrass)\b", text))
    if not train and plan["bpm"] >= 112 and "back porch" not in text:
        train = rng.random() < .46
    return dict(version=1, train=train and plan["style"] == "country",
                comp=chord_rhythm in (None, "", "auto"), pattern=rng.randrange(4),
                answer=rng.choice([6, 7, 9, 10, 11]), roll=rng.choice([4, 6, 12, 14]))


def _register(note, center):
    return note + 12 * round((center-note)/12)


def banjo_roll(notes, chords, bars, seed):
    """Pick a repeating three-finger roll around this hook's strong notes."""
    from . import phrases
    shapes = phrases.harmony(chords,bars)
    pattern = random.Random(seed ^ 0xBA17).choice(((1,0,2,1,0,2,1,2),
                                                  (1,2,0,1,2,0,1,0),
                                                  (1,0,2,0,1,2,0,2)))
    out = []
    for i,pcs in enumerate(shapes):
        line = [m for t,d,m,v in notes if t//16==i]
        if not pcs:
            continue
        target = _register(line[0],62) if line else 62
        middle = phrases.nearest(target,pcs,55,66)
        low = phrases.nearest(middle-5,pcs,middle-12,middle-1)
        high = phrases.nearest(middle+4,pcs,middle+1,middle+12)
        count = (8,5,8,6)[i%4]
        for j,slot in enumerate(pattern[:count]):
            pitch = (low,middle,high)[slot]
            if j==count-1 and i%2:
                # Let the answering voice take over after the long landing.
                pitch = middle if out[-1][2]!=middle else low
            velocity = (90,64,77,69,84,61,75,63)[j]
            out.append((16*i+2*j, 3.45 if j==count-1 and i%2 else 1.88, pitch, velocity))
    return out or notes


def _porch(plan, bar, degree, keys, pattern):
    # The pick alternates a single low string and a higher chord. Do not
    # stack the entire voicing over every bass note.
    root = _register(T.degree_pitch(plan["root"], plan["scale"], degree), 46)
    fifth = _register(T.degree_pitch(plan["root"], plan["scale"], degree+4), 48)
    strings = sorted({_register(m, 59) for m in keys})
    if strings[0] < 55:
        strings = strings[1:] + [strings[0]+12]
    if (plan.get("design") or {}).get("harmony_performance") == 1:
        # At the half-octave tie F3 and F4 can fold onto the same key.
        # A second simultaneous key-down cuts off the first in MIDI.
        strings = sorted(set(strings))
    if bar.guides and fifth % 12 not in {m % 12 for m in keys}:
        # The 6/9 and ninth shells give this hand a third instead of a fifth.
        # Keep the thumb note on the chart, including under a muted bass.
        fifth = _register(T.degree_pitch(plan["root"], plan["scale"], degree+2), 48)
    if bar.guides and any(a+1 in strings for a in strings):
        # Open a minor ninth: move the third below the ninth instead of
        # holding both notes a semitone apart on every backbeat.
        from . import interplay
        options = interplay._voicings(tuple(strings), 49, False, True)
        if options:
            strings = sorted(min(options, key=lambda row: row[1])[0])
    elif len(strings) >= 3 and strings[-1] - strings[0] < 10:
        strings.append(strings[0]+12)
    if bar.role in ("Intro", "Bridge") and (bar.i+pattern)%2 == 0:
        arpeggio = [root, strings[0], strings[-1], strings[min(1,len(strings)-1)], fifth, strings[-1]]
        return [(t, 3.55 if t < 12 else 3.2, m, v)
                for t,m,v in zip((0,2,4,6,8,12),arpeggio,(86,67,78,66,81,71))]
    turn = (pattern+bar.i+bar.visit) % 4
    chorus = bar.role in ("Hook","Loop","Loop A","Loop B")
    notes = [(0,3.48,root,92), (8,3.05,fifth,80)]
    for t in (4,12):
        up = chorus and (turn in (0,2) or t==12) or (turn==1 and t==4)
        if bar.role=="Verse" and not bar.visit and t==12 and bar.i%4==3:
            continue
        for j,m in enumerate(strings if chorus else strings[:3]):
            notes.append((t,1.52 if up else 2.8,m,84-3*j if chorus else 73-2*j))
        if up:
            notes.extend((t+2,1.3,m,65) for m in strings[-2:])
    return sorted(notes)


def _rnb_answer(plan, bar, degree, keys):
    """Answer a held left hand, resolving the ninth in its actual inversion."""
    from . import songcraft
    qualities = plan.get("chord_qualities") or ["auto"]
    right = list(keys[1:])
    if (plan.get("design") or {}).get("chord_spacing") != 1 or not songcraft.active(plan):
        if all(q == "auto" for q in qualities):
            scale = T.scale_notes(plan["root"], plan["scale"])
            right[-1] = next(m for m in range(right[-1]-1, right[-1]-6, -1) if m%12 in scale)
        return sorted(set(right))

    slot = (bar.i + 4*(bar.role == "Loop B")) % plan["loop_bars"]
    if qualities[slot % len(qualities)] != "auto":
        return right
    root = T.degree_pitch(plan["root"], plan["scale"], degree)
    ninth = T.degree_pitch(plan["root"], plan["scale"], degree+1)
    # An inversion can put the seventh on top. Moving that note down
    # can land a flat sixth right above the bass player's fifth.
    if root % 12 not in {m % 12 for m in keys}:
        return right
    for i, m in enumerate(right):
        if m % 12 != ninth % 12:
            continue
        landing = m - (ninth-root)
        if landing in keys:
            # Let a root that's already held take over. Don't strike the
            # same string twice or cut off the left-hand pedal.
            right.pop(i)
        elif landing > keys[0] and not any(abs(k-landing) == 1 for k in keys):
            right[i] = landing
        break
    return sorted(right)


def accompany(plan, bar, degree, keys):
    """Return None to retain the arranged part, including explicit rhythm settings."""
    feel = plan["playing"]
    if not feel["comp"] or bar.role=="Outro":
        return None
    style, pat = plan["style"], feel["pattern"]
    verse = bar.role=="Verse"
    turn = (bar.i+bar.visit+pat) % 4
    if style == "country":
        notes = _porch(plan, bar, degree, keys, pat)
    elif bar.role in ("Intro","Bridge","Pre-Hook"):
        return None
    elif style == "boombap":
        # Replay a chopped chord with the tail cut short. The last bar
        # leaves the snare exposed before one last slice.
        starts = ((0,7,10), (0,3,11), (0,6,9), (0,7,14))[pat]
        if verse and bar.i%4 == 2:
            starts = starts[:1] if not bar.visit else starts[1:]
        elif bar.i%4 == 3:
            starts = (0, 6, 15) if bar.visit or not verse else (0, 7)
        elif turn==1:
            starts = (0, feel["answer"])
        notes = [(s, (2.32 if not s else .86 if s==15 else 1.47), m,
                  (85 if s==0 else 74) - (6 if verse else 0))
                 for s in starts for m in (keys if not s else keys[-3:])]
    elif style=="rnb":
        # Keep the third and seventh ringing. Let the upper voices lean
        # into the next accent, then resolve the ninth down a scale tone.
        if len(keys)<3:
            return None
        answer = feel["answer"] if turn!=2 else 12
        if verse and bar.i%4==2 and not bar.visit:
            return [(0,12.9,m,72) for m in keys[1:]]
        start = 1 if turn==3 and bar.i else 0
        notes = [(start, (14.3 if j==0 else answer-.48)-start, m, 76+j*2)
                 for j,m in enumerate(keys)]
        right = _rnb_answer(plan, bar, degree, keys) if turn in (1, 3) else keys[1:]
        notes.extend((answer,min(15.6-answer, 5.1),m,69 if verse else 80)
                     for m in right)
    else:
        # A two-note answer at the phrase boundary, with the middle
        # of most bars left to the 808. Keep the directed switch intact.
        if plan.get("direction") or bar.i%4==0:
            return None
        if verse and bar.i%4==3 and not bar.visit:
            return []
        notes = [(0, 6.5 if turn==2 else 10.7, keys[0], 79)]
        if not verse or turn%2:
            notes.append((0, 5.8 if turn==2 else 9.75, keys[-1], 75))
        if (bar.i+bar.visit)%4==3 or (turn==2 and not verse):
            notes += [(12,1.26,keys[-1],74), (14,1.62,keys[min(1,len(keys)-1)],67)]
    return T.play_chords(notes,plan["sounds"]["chords"],plan["humanize"],plan["bpm"])


def country_kit(plan, bar, cut, rng):
    """Use the kit's own soft snare takes for ghosts and its rim on quiet verses."""
    playing, r = plan["playing"], plan["rhythm"]
    train = playing["train"]
    quiet = bar.role=="Verse" and not bar.visit
    full = bar.role in ("Hook","Loop","Loop B") or bar.visit>0
    turn = (bar.i+r["orbit"]+bar.visit)%4
    fill = r["fills"]!="off" and (bar.last or r["fills"]=="more" and bar.i%2
                                  or r["fills"]=="auto" and bar.i%4==3)
    kick = [0,4,8,12] if train else [0,8]
    if not train and full and turn in (1,3):
        kick.append(6 if turn==1 else 14)
    if fill and not train and 14 not in kick:
        kick.append(14)
    kit = [(s,"kick",100 if s==0 else 89 if s==8 else 68) for s in kick]
    if train:
        for s in range(16):
            if fill and s>=12:
                break
            if (quiet or turn==3) and s%2 and (s<8 or quiet):
                continue
            level = 84 if s%4==2 else 45 if not s%2 else 26
            touch = .74 if quiet else .85 if s%8<4 else 1.
            t = s + (.04*plan["humanize"] if s%2 else 0.)
            kit.append((t,"snare",round(touch*level)+rng.randint(-6,6)))
        kit += [(s,"pedal",57) for s in (4,12)]
    else:
        kit += [(s,"rim" if quiet else "snare",86 if quiet else 100) for s in (4,12)]
        for s in range(0,16,4 if quiet and turn==2 else 2):
            if fill and s>=12:
                continue
            v = "ride" if bar.final_hook and not s%4 else "hat"
            kit.append((s,v,(69 if not s%4 else 49)+rng.randint(-5,5)))
    if fill:
        if train:
            kit.append((12,"snare",99))
        kit.extend([(13,"snare",47), (14,"htom",80), (15,"ltom",89)] if bar.last
                   else [(14,"snare",50), (15,"snare",69)])
    if bar.role=="Hook" and not bar.i:
        kit.append((0,"crash",71))
    return sorted((s,v,w) for s,v,w in kit if s<cut)


def tops(plan, bar, hits, cut, fill, switch):
    """One related gesture per phrase, timed against the existing kick and backbeat."""
    if not plan.get("playing") or switch:
        return hits
    style, playing = plan["style"], plan["playing"]
    if style in ("trap","melodic_trap") and plan["rhythm"]["fills"]!="off":
        if (bar.i+bar.visit)%4 != (1 if playing["pattern"]%2 else 2):
            return hits
        start = playing["roll"]
        if start+2 > min(cut,fill):
            return hits
        hits = [(s,v,w) for s,v,w in hits if v not in ("hat","openhat") or not start-.1 <= s < start+1.9]
        hits += [(round(start+k*2/3,4),"hat",w) for k,w in enumerate((79,50,66))]
    elif style=="boombap":
        delay = plan["swing"]*(.34+.06*playing["pattern"])
        hits = [(s+delay if v=="hat" and round(s)%4==2 else s,v,w) for s,v,w in hits]
    elif style=="rnb" and bar.role!="Verse" and bar.i%4==1:
        from . import after_hours
        # The new two-bar figure has already answered the opening kick.
        # Keep the extra pickup for the intentionally denser Bounce take.
        if after_hours.active(plan) and plan.get("take") != "Bounce":
            return hits
        s = playing["answer"]
        if s<min(fill,cut) and not any(v=="kick" and abs(t-s)<1.9 for t,v,_ in hits):
            hits.append((s,"kick",81))
    return hits
