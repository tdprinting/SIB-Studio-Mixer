"""Composition choices for a take. Saved with the beat so replay never consults history."""
from __future__ import annotations

import random

# The most characteristic accompaniment is weighted twice. These are style
# constraints, not complete songs. Explicit rhythm and chord selections win.
COMP = {
    "country": "pulse pulse broken sustain",
    "trap": "sustain sustain broken pulse arp",
    "melodic_trap": "broken broken sustain arp syncopated",
    "drill": "pulse sustain pulse broken stabs",
    "rage": "pulse syncopated pulse arp sustain",
    "phonk": "stabs pulse arp sustain",
    "detroit": "syncopated stabs pulse broken",
    "pluggnb": "broken arp sustain syncopated",
    "jersey": "stabs pulse syncopated sustain",
    "rnb": "broken sustain sustain syncopated stabs",
    "lofi": "sustain sustain broken stabs syncopated",
    "boombap": "stabs stabs sustain broken syncopated",
    "afro": "syncopated syncopated stabs broken pulse",
    "latin_trap": "syncopated stabs broken arp",
    "westcoast": "stabs pulse sustain syncopated",
    "pop": "pulse broken sustain arp syncopated",
}


def design(seed, style, scale, mood):
    """Use independent streams so editing a sound never reshuffles the band."""
    rng = random.Random(seed ^ 0x542A)
    warm = style in ("lofi", "boombap", "rnb", "pluggnb", "westcoast")
    dance = style in ("afro", "latin_trap", "jersey", "phonk", "detroit")
    songful = warm or style in ("melodic_trap", "pop", "country")
    soft = mood in ("romantic", "chill", "sad")
    modes = ["hold", "pick", "off", "original"]
    rng.shuffle(modes)
    bridges = (("5346", "3544", "3054", "2534", "5364") if scale != "major" else
               ("5214", "3504", "2314", "1344", "5234"))
    # A common pulse across sections. Negative space belongs to the groove.
    patterns = ([(0,3,6,10), (0,3,8,11), (0,6,10,14), (0,3,7,11)] if dance else
                [(0,6,10), (0,3,10), (0,7,12), (0,4,10), (0,6,12,14)])
    return dict(version=2, form=rng.choice(
        ["rise", "return", "refrain", "turn", "break", "rise", "return"] if songful else
        ["drop", "refrain", "turn", "break", "answer", "drop", "answer"]),
        intro=rng.choice(["pick","hold","original","off"] + (["pick","hold"] if soft else ["off"])),
        intro_bars=rng.choice([2,4,4,8] if not soft else [4,4,8]),
        verse=modes, bridge=[int(d) for d in rng.choice(bridges)],
        bridge_motion=rng.choice(["rise","off","pick"]),
        refrain=rng.choice(["rise","off","original","pick"]),
        pulse=list(rng.choice(patterns)), chord_rhythm=rng.choice(COMP[style].split()),
        feel=rng.choice(["laid back","flowing","driving"] + (["laid back"] if warm else ["driving"])),
        pickup=rng.choice([11,13,14] if dance else [10,12,14]),
        ending=rng.choice(["hold", "pick", "off"]),
        motif=rng.randrange(1, 10**9),
        # Modest retuning and damping within the selected acoustic kit.
        kit_setup=[rng.choice((0, 0, -1, 1)), rng.choice((-1, 0, 1)),
                   rng.choice((-1, 0, 0, 1)), rng.choice((.83, .94, 1., 1.12, 1.20))])


def harmony(prog, scale, seed):
    """Extend a mood progression using a related opening or an alternate turnaround."""
    if len(prog) != 4:
        return prog
    rng = random.Random(seed ^ 0x2D91)
    p = list(prog)
    minor = scale != "major"
    # Related chords share two notes. The turnaround heads toward the first chord.
    relatives = ({0: (2,5), 2:(0,5), 3:(5,0), 4:(6,2), 5:(3,0), 6:(4,2)} if minor else
                 {0:(2,5), 1:(3,5), 2:(0,4), 3:(1,5), 4:(2,0), 5:(0,3)})
    if rng.random() < .67:
        i = rng.choice((0,1,1,2))
        other = [d for d in relatives.get(p[i],()) if d not in (p[i-1],p[i+1])]
        if other:
            p[i] = rng.choice(other)
    if rng.random() < .49:
        options = [d for d in ((p[0]+4)%7, (p[0]+3)%7, 6 if minor else 4)
                   if d not in (p[2],p[0],1 if minor else 6)]
        if options:
            p[3] = rng.choice(options)
    return p


def rhythm(call, response, hints, motif):
    """Vary the accent and pickup positions while retaining the genre's subdivisions."""
    rng = random.Random(motif)
    def change(original, end):
        cells = list(original)
        for _ in range(rng.choice((1, 1, 2, 3))):
            j = rng.randrange(len(cells))
            candidates = [s for s in sorted(set(hints) | {0,2,4,6,8,10,12,14})
                          if s <= end and abs(s-cells[j]) <= 4 and s != cells[j]
                          and all(abs(s-t) >= 2 for k,t in enumerate(cells) if k != j)]
            if candidates:
                cells[j] = rng.choice(candidates)
        return tuple(sorted(cells))
    return change(call,14),change(response,10)


def remembers_comparison(p):
    """Take history follows the comparison, even when a teaser came first."""
    from . import songcraft
    if p.get("custom_sections"):
        return False
    design = p.get("design") or {}
    # A single generation can reshape its lead and kick just as much as a
    # shortlisted take. Share the comparison clock so both paths remember
    # the played hook. Earlier sessions retain their original fingerprints.
    performed = design.get("studio_pocket") == 1 or (p.get("take") and songcraft.active(p))
    return (songcraft.active(p, "open_hook") or bool(design.get("omit_parts") or design.get("section_parts")
                                                     or design.get("section_lengths") or design.get("omit_hits"))
            or bool(performed and p.get("length") not in ("loop", "loop8")))


def signature(p, *, played=None):
    """Key- and tempo-independent description. Never store prompts or audio."""
    from . import interplay, singing, voices, songcraft
    sung = ((interplay.active(p, "replies") or songcraft.active(p)) and voices.active(p)
            and p["vocal_hook"]["mode"] in singing.MELODIC)
    phrase = [(round(t),m) for t,d,m,v in p["counter" if sung else "melody"] if t<32]
    backing = songcraft.active(p, "open_hook") and not p.get("custom_sections")
    comparison = remembers_comparison(p)
    if comparison:
        if played is None:
            from . import producer
            played, _ = producer._preview(p)
        if backing:
            # The guide can be silent for a whole bar. Include the reply.
            phrase = sorted((round(t), m) for part in ("melody", "counter")
                            for t, d, m, v in played[part] if t < 64)
        else:
            line = played["counter" if sung else "melody"]
            roles = getattr(line, "roles", {})
            phrase = [(round(t), m) for t, d, m, v in line if t < 32
                      and roles.get((t, m), "lead") in ("lead", "reply")]
        if not phrase:
            # If the writer omitted a part, remember the other player.
            for part in ("counter", "melody", "chords", "bass"):
                phrase = [(round(t), m) for t, d, m, *_ in played[part] if t < 64]
                if phrase:
                    break
            if not phrase:
                phrase = [(round(t), 0) for t, name, v in played["drums"] if name == "kick" and t < 64]
            if not phrase:
                phrase = [(round(t), 0) for t, _, _ in played["drums"] if t < 64]
    if not phrase:
        return {}
    design = p.get("design",{})
    omitted = design.get("omit_parts", ()) if comparison else ()
    if comparison and design.get("section_parts"):
        omitted = {part for part in ("chords", "melody", "counter", "bass", "drums")
                   if not any(t < 64 for t, *_ in played[part])}
    kicks = [round(i*16+t) for i,row in enumerate(p["kick_by_bar"][:2]) for t in row]
    if comparison:
        kicks = [t for t, voice, _ in played["drums"] if voice == "kick" and t < 32]
    elif "drums" in p.get("edited_parts", ()):
        # kick_by_bar supplies a placeholder downbeat to the bass writer
        # for empty bars. The user's actual pattern can contain a rest.
        kicks = [t for t, voice, _ in p["drum_events"] if voice == "kick" and t < 32]
    elif ((p.get("rhythm") or {}).get("hook_edits")
          or p.get("style") == "drill" and interplay.supported(p) and design.get("version") == 2):
        # A hook-only grid changes the played accents without overwriting
        # the verse. Drill also reshapes its source kicks during playback.
        from . import rhythm
        kicks = rhythm.opening_kicks(p)
    elif ((p.get("rap") or {}).get("phrasing")==2 and
            (p.get("rhythm") or {}).get("groove_version")==2):
        # Remember the pattern the listener actually hears in the hook.
        from .rap_drums import hook_kicks
        kicks = hook_kicks(p)
    elif design.get("night_pocket") or design.get("switch_phrasing"):
        from . import after_hours, beat_switch, rhythm
        if after_hours.active(p) or beat_switch.supported(p):
            kicks = rhythm.opening_kicks(p)
    elif design.get("country_turns"):
        from . import country, rhythm
        if country.enabled(p) and songcraft.supported(p):
            kicks = rhythm.opening_kicks(p)
    feel = (p.get("rap") or {}).get("flow")
    # A counter change alone can hide the very same band in the legacy
    # colors list. Keep the audible lead, accompaniment and kit separate.
    # Do not store a desktop plug-in path, clip or reference in this field.
    players = {k: sid for k in ("melody", "chords", "drums")
               if k not in omitted and (sid := p["sounds"].get(k, "")).startswith(("live:", "kit:", "synth:"))
               and sid != "kit:ref" and (not comparison or any(t < 64 for t, *_ in played[k]))}
    return dict(onsets=[t for t,m in phrase], contour=[m-phrase[0][1] for t,m in phrase],
                **({"flow": feel} if feel else {}),
                **({"backing": True} if backing else {}),
                chords=[] if "chords" in omitted else list(p["progression"]),
                comp=None if "chords" in omitted else p["chord_rhythm"],
                voicing=[] if "chords" in omitted else list(p.get("chord_qualities") or ()),
                kick=kicks,
                players=players,
                colors=[p["sounds"][k] for k in ("melody","chords","counter") if k not in omitted],
                form=design.get("structure",design.get("form")), intro=design.get("intro"),
                effect=(p.get("effect") or {}).get("mode"))


def familiarity(candidate, recent):
    """Downrank near copies even if one note, the tempo or the key changed."""
    if not candidate or not recent:
        return 0.
    def match(old):
        same = lambda k: old.get(k)==candidate[k]
        a,b = set(candidate["onsets"]),set(old.get("onsets",()))
        common = len(a & b)/max(1,len(a | b))
        shape = sum(abs(u-v)<=1 for u,v in zip(candidate["contour"], old.get("contour",())))
        harmony = .86 if not old.get("voicing") or old["voicing"] == candidate.get("voicing") else .58
        score = (common**2 + .8*shape/max(len(a),len(b),1) + harmony*same("chords") +
                 .39*same("comp") + .54*same("kick") + .4*same("colors") + .38*same("form") +
                 .35*same("intro"))
        if candidate.get("flow") and same("flow"):
            score += .74
        return score + (6 if same("onsets") and same("contour") else 0)
    return max((match(old)*(.94**i) for i,old in enumerate(reversed(recent)) if isinstance(old,dict)), default=0.)
