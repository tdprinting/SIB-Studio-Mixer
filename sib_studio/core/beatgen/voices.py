"""Wordless hooks live on the editable Counter track."""
import random
import re

import numpy as np

from . import phrases, theory, singing, vocal_phrasing

MODES = {"off":"Instrumental reply", "hum":"Soft humming", "answer":"Sung answers",
         "runs":"Solo runs", "harmony":"Runs with harmonies", "chop":"Vocal chops",
         "ensemble":"Runs, harmonies & chops", "refrain":"Sung refrain",
         "duet":"Call & response"}
VOICE = "live:voxair"
# Include the vocal patches outside the GM choir family (Solo Vox,
# Space Voice and Breath Noise), the FM patch and Halo's vowel formants.
VOCAL_SOUNDS = frozenset((VOICE, "synth:choir", "synth:halo", "dexed:29", "sf:0:52", "sf:0:53",
                          "sf:0:54", "sf:0:85", "sf:0:91", "sf:0:121"))
CREDIT = ("VocalSet (Julia Wilkins, Prem Seetharaman, Alison Wahl and Bryan Pardo, 2018), "
          "https://zenodo.org/records/1442513, CC BY 4.0 "
          "https://creativecommons.org/licenses/by/4.0/, edited and repitched.")


def vocal_parts(plan):
    """Only independent voice buses can be muted without rewriting the song."""
    return {key for key in ("melody", "chords", "counter", "bass")
            if plan.get("sounds", {}).get(key) in VOCAL_SOUNDS}


def instrumental(sounds, *, keep=(), excluded=(), recorded=False):
    """Replace only automatic vocal assignments. Keep the original chart."""
    choices = {
        "chords": ("synth:drift", "live:stage73", "synth:pad"),
        "melody": ("live:felt", "synth:piano", "synth:tapekeys"),
        "counter": ("live:harp", "synth:pluck", "synth:prism"),
        "bass": ("live:bass", "synth:sub", "synth:round"),
    }
    result = dict(sounds)
    for part in sorted(vocal_parts({"sounds": sounds}) - set(keep)):
        family = choices[part]
        result[part] = next((k for k in family if (recorded or not k.startswith("live:"))
                             and k not in excluded and k not in result.values()), family[-1])
    return result


def vocal_mixer(plan, enabled):
    parts = vocal_parts(plan)
    mixer = plan.get("mixer") or {}
    muted = set(mixer.get("muted", ()))
    solo = set(mixer.get("solo", ()))
    if enabled:
        muted -= parts
        if solo:
            solo.update(parts)
    else:
        muted.update(parts)
        solo -= parts
    return dict(muted=sorted(muted), solo=sorted(solo))


def used(plan):
    return VOICE in plan.get("sounds",{}).values()


def save_mix(path, audio, sr, plan, *, part=None):
    import soundfile as sf
    from . import credits
    note = CREDIT if part == "singer" else credits.for_plan(plan, part)
    with sf.SoundFile(path,"w",samplerate=sr,channels=audio.shape[1],subtype="PCM_24") as f:
        if note:
            f.comment = note
        f.write(audio)


def backing(text):
    """A voice mentioned as a future overdub should leave the lead part free."""
    from .prompt import LEAD_PLAYER
    # A song without lead guitar can still have a full fiddle or piano tune.
    text = LEAD_PLAYER.sub("", text or "")
    return bool(re.search(
        r"\b(?:backing[ -](?:tracks?|beats?|instrumentals?)|karaoke|(?:no|without(?: a)?) lead|"
        r"open (?:hooks?|chorus(?:es)?)|leave (?:the )?(?:hooks?|chorus(?:es)?) open|"
        r"(?:vocal|rap) (?:space|pocket)|(?:my|our) (?:own )?(?:vocals?|voice|singing|rap)|"
        r"(?:room|space) (?:for me )?to (?:sing|rap|record)|(?:for|under) (?:a |an |the |my |our |own |live |male |female |lead )*"
        r"(?:singers?|vocals?|voice|vocalists?|singing|rappers?|rapping|rap)|to (?:sing|rap) (?:on|over))\b",
        text or "", re.I))


_NO_CUTS = re.compile(r"\b(?:no|without|skip|avoid) (?:any )?(?:vocal )?(?:chops?|chopping|stutters?|chopped vocals?)\b", re.I)
_NO_SINGER = re.compile(
    r"\b(?:no|without|skip|avoid) (?:a |any |female |male |background |lead |wordless )*"
    r"(?:vocals?|voices?|singing|sung|singers?|hums?|humming|hummed)\b", re.I)


def no_cuts(text):
    from . import prompt
    return bool(_NO_CUTS.search(text or "") or
                re.search(r"chop|stutter", text or "", re.I) and prompt.declined_layer(text, "cuts"))


def omit_choir(text):
    """'Vocal' and 'voice' are also sound names. Don't play a requested overdub."""
    if re.search(r"\bchoir\b", text or "", re.I):
        return bool(re.search(r"\b(?:no|without|skip|avoid) (?:a |any |background )*choir\b", text, re.I))
    return backing(text) or no_cuts(text) or bool(_NO_SINGER.search(text or ""))


def request(text):
    from . import prompt, sends, tape_chops
    text = _NO_CUTS.sub("", prompt.singer_text(sends.player_text(text).lower()))
    text = tape_chops.WORDING.sub("", text)
    text = re.sub(r"\bsinging glass\b", "glass", text)
    if backing(text) and not re.search(r"\b(?:with|add|include|and) (?:a |some )?(?:sung|vocal|hummed|wordless|choir)\b", text):
        return None
    singer = r"(?:girls?|wom[ae]n|female) singing"
    duet = r"(?:duet|two (?:female )?singers?|call[ -](?:and|&)[ -]response(?: (?:vocals?|singing))?)"
    if _NO_SINGER.search(text) or re.search(
            r"\b(?:no|without|skip|avoid) (?:a |any |vocal |wordless )*(?:"+duet+"|"+singer+r")\b",text):
        return None
    if re.search(r"\b"+duet+r"\b", text):
        return "duet"
    if re.search(rf"\b(?:sung (?:verses?|hook|chorus|refrain)|vocal refrain|{prompt.WORDLESS_HOOK}|"
                 r"singing (?:the )?verses?)\b", text):
        return "refrain"
    vocal = re.search(r"\b(?:vocals?|singing|sung|singer|melisma)\b", text)
    chops = vocal and re.search(r"\b(?:chops?|chopped|vocal sample)\b", text)
    harmony = vocal and re.search(r"\b(?:harmon(?:y|ies)|harmoni[sz]ed|layered vocals?)\b", text)
    runs = (vocal and re.search(r"\b(?:runs?|melisma)\b", text)) or "solo runs" in text
    if chops and (runs or harmony):
        return "ensemble"
    if harmony:
        return "harmony"
    if runs:
        return "runs"
    if chops:
        return "chop"
    if re.search(r"\b(?:hum|hums|hummed|humming)\b", text):
        return "hum"
    if vocal and re.search(r"\b(?:country|nashville|americana|bluegrass)\b", text):
        return "refrain"
    if (vocal and not re.search(r"\binstrumental\b", text)
            and re.search(r"\b(?:dry (?:vocals?|singer)|(?:vocals?|singer) (?:kept )?dry|"
                          r"(?:reverb|delay|echo) on (?:the )?(?:vocals?|singer))\b", text)):
        return "refrain"
    if re.search(r"(?:\blead vocals?|\b(?:with|add|include|and) (?:a |some )?(?:vocals|singer)|"
                 r",\s*(?:a )?(?:singer|vocals))\b", text):
        return "refrain"
    if re.search(r"\b(?:wordless|female vocal|sung answer|vocal (?:hook|melod)|voxair|"+singer+r")",text):
        return "answer"


def inflect(wave, length, sr, events, i):
    """Lean into connected notes without retiming the score or changing cached takes."""
    t, note, _, duration, _ = events[i]
    if duration < .14 or length < 4:
        return wave[:length]
    bend = -.32 if duration > .5 else -.18
    if i:
        start, prev, _, held, _ = events[i-1]
        gap = t - (start + held)
        if -.045 <= gap <= .12 and 0 < abs(prev-note) <= 5:
            bend = np.clip((prev-note)*.65, -1.55, 1.55)
    # Ease back to the recorded pitch, preserving natural vibrato in the sustain.
    n = min(length-1, round(sr*min(.11, .4*duration)))
    speed = np.exp2(bend*(1+np.cos(np.linspace(0, np.pi, n)))/24)
    pos = np.arange(length, dtype=float)
    pos[1:n+1] = np.cumsum(speed)
    pos[n+1:] += pos[n]-n
    x = np.arange(min(len(wave), int(pos[-1])+2))
    return np.column_stack([np.interp(pos, x, ch, right=0.)
                            for ch in wave[:len(x)].T]).astype(np.float32)


def active(plan):
    return (plan.get("vocal_hook",{}).get("mode") in ("hum","answer","chop", *singing.MELODIC)
            and plan["sounds"].get("counter")==VOICE)


def change(plan, mode):
    if mode not in MODES or "counter" in plan.get("edited_parts",()):
        raise ValueError("Keep the edited Counter part.")
    shifts = plan.get("octaves")
    if shifts:
        plan = theory.set_octaves(plan, {})
    p = dict(plan, sounds=dict(plan["sounds"]))
    old = p.pop("vocal_hook",None)
    if old:
        p["sounds"]["counter"] = old["sound"]
        p["counter"] = [tuple(n) for n in old["notes"]]
    if mode!="off":
        p["vocal_hook"] = dict(mode=mode,version=3,sound=p["sounds"]["counter"],notes=p["counter"])
        p["sounds"]["counter"] = VOICE
        if (mode == "duet" and (p.get("design") or {}).get("night_pocket") == 1
                and p.get("density") != "original" and p["bpm"] <= 96
                and p.get("rhythm", {}).get("cell") and not p.get("instrument_clip")):
            # Capture the cue once. A new drummer or a later chord edit
            # should not move either singer's syllables.
            p["vocal_hook"]["duet_cue"] = p["rhythm"]["cell"][0]
        for key in vocal_phrasing.OPTIONS:
            if vocal_phrasing.supports(p, key):
                p["vocal_hook"][key] = True
        p["counter"] = write(p)
    return theory.set_octaves(p, shifts) if shifts else p


def _answer_timing(lead, rng):
    """Find a singable opening and two reply attacks clear of the recurring riff."""
    # Choose the rhythm across all its returns. Otherwise a guitar attack can
    # mask both syllables and the player drops the entire second bar.
    def choose(options, slot):
        onsets = [t % 16 for t, *_ in lead if t // 16 % 4 == slot]
        def conflicts(pair):
            return sum(abs(s-t) < .6 for s in pair for t in onsets)
        fewest = min(map(conflicts, options))
        return rng.choice([pair for pair in options if conflicts(pair) == fewest])

    entry, = choose([(s,) for s in range(6, 12)], 0)
    gate = min(15-entry, rng.choice((3., 4., 5., 5.5)))
    first, last = choose(((1, 5), (2, 6), (3, 7), (4, 8), (2, 8), (1, 7), (3, 9)), 1)
    return entry, gate, first, last


def _answer_pair(chord, call, b, a):
    """Connect the preceding vowel to the cadence in one singer's register."""
    choices = [m for m in range(60, 73) if m % 12 in chord]
    if len(choices) < 2:
        return b, a

    def cost(pair):
        start, end = pair
        leap = max(abs(start-call[-1]), abs(end-start))
        # A repeated two-note pickup can sound like the same sample latched
        # twice. Give it a new destination if a nearby chord tone is free.
        repeat = len(call) >= 2 and len(set((*call, start, end))) < 3
        return (max(0, leap-5), start == call[-1], repeat, abs(end-a), abs(start-b))

    return min(((m, n) for m in choices for n in choices if m != n), key=cost)


def write(plan):
    """Short replies and a longer melodic turn on bar four."""
    from . import interplay, songcraft
    if "seed" in plan["vocal_hook"]:
        plan = dict(plan, seed=plan["vocal_hook"]["seed"])
    mode = plan["vocal_hook"]["mode"]
    vary = (plan.get("design") or {}).get("version") == 2 and interplay.supported(plan)
    if (mode == "refrain" and plan.get("style") == "country" and songcraft.supported(plan)
            and plan.get("density") != "original"):
        vary = True
    if singing.modern(plan) and mode in (*singing.MELODIC, "chop"):
        line = singing.write(plan, vary=vary)
        design = plan.get("design") or {}
        if mode in singing.MELODIC and (design.get("modal_turns") == 1 or design.get("vocal_pickups") == 1):
            line = songcraft.modal_pickups(plan, line)
        return line
    rng = random.Random(plan["seed"] ^ 0x2AB9)
    scale = theory.scale_notes(plan["root"],plan["scale"])
    lead = plan.get("melody") or [(0,1,67,90)]
    center = phrases.nearest(64+rng.randrange(5),{lead[0][2]%12},60,72)
    harmony = phrases.harmony(plan["chords"],plan["loop_bars"])
    delay = rng.choice((0,2,2,4))
    direction = -1 if center>=67 else 1
    if vary and mode == "answer":
        # Choose a short response to the riff, then recall it on bar three.
        # Leave the lead's pickup and strongest attack clear of the singer.
        timing = random.Random(plan["seed"] ^ 0x7249)
        entry, gate, first, last = _answer_timing(lead, timing)
        cadence = timing.choice((0, 1, 2))
        approach = timing.choice((-1, 1, 0))
        pitches = phrases.pitches(plan["root"], plan["scale"])
        grace = min(1.4, max(.72, plan["bpm"]*.0095))
    out = []
    for i,chord in enumerate(harmony):
        target = chord or set(scale)
        a = phrases.nearest(center,target,60,72)
        b = phrases.nearest(a+direction*4,target-{a%12} or target,60,72)
        link = phrases.nearest((a+b)/2,set(scale)-{a%12,b%12} or target,60,72)
        pos = i%4
        if mode=="hum":
            line = ([(delay,9,a)], [(6,7,b)], [(delay,9,a)], [(0,5,b),(6,2,link),(8,6,a)])[pos]
        elif mode=="chop":
            line = ([(delay,2,a),(delay+3,1.5,a),(10,3,b)],
                    [(6,2,b),(10,2,a)], [(delay,2,a),(delay+3,1.5,a),(10,3,b)],
                    [(2,1.8,b),(4,1.8,b),(6,1.8,link),(8,5,a)])[pos]
        elif vary and mode == "answer":
            if pos in (0, 2):
                # A light consonant pickup into the same held vowel each
                # time. Land away from a note still ringing in the riff.
                at = i*16 + entry
                held = [m for t, d, m, _ in lead if t <= at < t+d]
                clear = [m for m in range(60, 73) if m%12 in target
                         and all(abs(m-k) >= 3 for k in held)]
                if clear:
                    a = min(clear, key=lambda m: abs(m-center))
                line = [(entry, gate, a)]
                if approach:
                    step = 1 if a <= 62 else -1 if a >= 70 else approach
                    pickup = singing._neighbor(pitches, a, step)
                    line = [(entry, grace, pickup), (entry+grace, gate-grace, a)]
            else:
                call = [m for t, _, m, _ in out if t >= (i-1)*16]
                b, a = _answer_pair(target, call, b, a)
                if pos == 1:
                    line = [(first, 3, b), (last, 5, a)]
                else:
                    link = phrases.nearest((a+b)/2, set(scale)-{a%12, b%12} or target, 60, 72)
                    hold = 1.85
                    if (plan["design"].get("line_spacing") == 1 and plan["style"] == "rnb"
                            and not plan.get("fixed_harmony") and link % 12 not in target
                            and "chords" not in plan.get("edited_parts", ())):
                        # On a slow minor chord a passing flat ninth can
                        # otherwise last a full third of a second. Keep
                        # the attacks of the answer and its landing.
                        degree = plan["progression"][i % len(plan["progression"])]
                        root = theory.degree_pitch(plan["root"], plan["scale"], degree)
                        if (link-root) % 12 == 1:
                            from . import drums
                            hold = songcraft._passing_length(cadence+4, drums.swing_for(plan), plan["bpm"])
                    line = [(cadence, 3, b), (cadence+4, hold, link), (cadence+6, 3.5, a), (12, 2.6, a)]
        else:
            line = ([(8,5,a)], [(2,3,b),(6,5,a)], [(8,5,a)],
                    [(0,3,b),(4,1.85,link),(6,4,a),(12,2.6,a)])[pos]
        for j,(s,d,m) in enumerate(line):
            vel = (64 if mode=="hum" else 87)+rng.randint(-4,4)-5*(m==link)-3*j
            out.append((16*i+s,d,m,vel))
    return out


def sections(plan, items):
    if not active(plan) or plan.get("custom_sections"):
        return items
    return [(role,n,e,parts|{"counter"}) for role,n,e,parts in items]


def sing(plan,bar,notes,target,lead):
    """Alternate the vowel with the lead. Allow soft harmony on held notes."""
    if "counter" in plan.get("edited_parts",()):
        return notes
    mode = plan["vocal_hook"]["mode"]
    if bar.role=="Verse" and bar.i%4!=(1 if bar.visit else 3):
        return []
    if bar.role=="Outro" and bar.last:
        return []
    if bar.role=="Pre-Hook" and bar.i<bar.size-2:
        return []
    if bar.role=="Intro" and bar.size>2 and bar.i<bar.size-2 and mode!="hum":
        return []
    if bar.role=="Hook" and bar.visit==1 and bar.i==2:
        return []
    if bar.role=="Verse":
        notes = notes[-2:]
    gain = .78 if bar.role in ("Verse","Outro") else 1.
    result = []
    for s,d,m,v in notes:
        if d>=2 and m%12 not in target:
            m = phrases.nearest(m,target,60,72)
        if any(abs(u-s)<.6 for u,*_ in lead):
            if mode=="answer" and bar.i%4!=3:
                continue
            v *= .83
        result.append((s,d,m,round(v*gain)))
    return result
