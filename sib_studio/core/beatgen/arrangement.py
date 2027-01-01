"""Develop a take into a song, using the same score for playback, the editor and MIDI."""
from __future__ import annotations

from collections import Counter
import random
from dataclasses import dataclass, replace
from . import singing, chord_palette, hook_harmony

from . import phrases, theory as T, production, rhythm, genres, rap, guitar, fretboard, voices, interplay, drums

from . import reinterpret, country, balance, flow, songcraft, after_hours, beat_switch, motif, sub_bass, hi_hats, cohesion

BAND = {"chords", "drums", "bass"}
DANCE = ("latin_trap", "afro", "jersey", "detroit", "phonk")

# Build from the actual band's sections. Each order includes two vocal verses,
# three statements of the hook and a dedicated instrumental break.
STRUCTURES = {
    "tease": ("Four-bar hook first", "h A H B X H"),
    "head": ("Full hook first", "F A X H B H"),
    "rise": ("Build into the hook", "A L F B L H X H"),
    "middle": ("Early instrumental break", "A F X B H L H"),
    "late": ("Solo before the final hook", "A F B H X H"),
    "short": ("Short second verse", "F A H X b L H"),
    "lift": ("Lift before the last hook", "A F B X H L H"),
    "answer": ("Hook and short reply", "F A L h B X H"),
}

INTRO_LENGTHS = {None: "As arranged", 0: "No intro", 1: "One-bar pickup",
                 2: "2 bars", 4: "4 bars", 8: "8 bars"}
VERSE_COUNTS = {1: "1 verse", 2: "2 verses", 3: "3 verses"}


def with_intro(plan, sections):
    """Apply a saved opening to the automatic form without touching later sections."""
    design = plan.get("design") or {}
    length = design.get("intro_length")
    if length not in INTRO_LENGTHS or plan.get("reference") or plan.get("custom_sections") or not sections:
        return sections
    if sections[0][0] != "Intro":
        if length is None and any(r["role"] == "Intro" for r in design.get("section_parts", ())):
            length = 4
        return [("Intro", length, .34, {"chords", "melody"}), *sections] if length else sections
    if length is None:
        return sections
    if length == 0:
        return sections[1:]
    role, _, level, parts = sections[0]
    if length <= 4 and (plan.get("rap") or {}).get("intro") == "staged":
        # The staged drum entrance is in bar five.
        parts = parts - {"drums"}
    return [(role, length, level, parts), *sections[1:]]


def _with_verses(sections, count):
    """Adapt the two-verse form before resolving visit-specific lengths and players."""
    if count not in (1, 3):
        return sections
    verses = [i for i, s in enumerate(sections) if s[0] == "Verse"]
    hooks = [i for i, s in enumerate(sections) if s[0] == "Hook"]
    if len(verses) != 2 or len(hooks) < 2:
        return sections
    last = hooks[-1]
    if count == 1:
        # Keep the opening statement, the singer's first verse, the break
        # (including a featured solo) and the fully arranged final chorus.
        keep = {verses[0], hooks[0], last}
        keep.update(i for i, s in enumerate(sections) if s[0] in ("Intro", "Bridge", "Outro"))
        for i in (hooks[0], last):
            if i and sections[i-1][0] == "Pre-Hook":
                keep.add(i-1)
        return [sections[i] for i in sorted(keep)]
    # Place the guest verse on the way back to the closing hook. Keep a
    # lift attached to its hook and a late solo in front of the return.
    before = last
    if sections[before-1][0] == "Pre-Hook":
        before -= 1
    if sections[before-1][0] == "Bridge" and sections[before-2][0] == "Hook":
        before -= 1
    extra = []
    if sections[before-1][0] == "Verse":
        # Hook-first forms can use up both earlier hooks before verse two.
        # Leave a four-bar refrain between the two performances.
        extra.append(("Hook", 4, .91, sections[last][3]))
    extra.append(("Verse", sections[verses[0]][1], .76, sections[verses[1]][3]))
    return [*sections[:before], *extra, *sections[before:]]


def requested_visits(rules):
    """Remember the requested returns separately from later duration edits."""
    needed = {}
    for rule in rules:
        role, visit = rule["role"], abs(rule["visit"])
        if role == "Bridge":
            needed[role] = 1
        elif role in ("Hook", "Pre-Hook") and visit > 1:
            needed[role] = max(needed.get(role, 0), visit)
    return needed


def _with_returns(sections, needed):
    """Make space for a numbered chorus or lift, preserving the opening and finale."""
    if not needed:
        return sections
    first = next((role for role, *_ in sections if role != "Intro"), None)
    hooks = [i for i, row in enumerate(sections) if row[0] == "Hook"]
    if not hooks:
        return sections
    last = hooks[-1]
    players = sections[last][3]
    start = last - int(last > 0 and sections[last-1][0] == "Pre-Hook")
    if needed.get("Bridge") and not any(s[0] == "Bridge" for s in sections):
        bridge = ("Bridge", 4, .52, {"chords", "bass", "counter"})
        sections = [*sections[:start], bridge, *sections[start:]]
        start += 1
    # A hook at the top has no build in front of it. Use the gaps between
    # a verse and the break first, then separate a short reprise from the
    # final chorus with a four-bar lift on very short cuts.
    target = max(needed.get("Hook", 0), needed.get("Pre-Hook", 0) + (first == "Hook"))
    for _ in range(len(hooks), min(target, 4)):
        at = next((i+1 for i in range(start) if sections[i][0] in ("Verse", "Bridge")
                   and sections[i+1][0] in ("Verse", "Bridge")), start)
        insert = [("Hook", 4, .91, players)]
        if at == start and sections[at][0] != "Pre-Hook":
            insert.append(("Pre-Hook", 4, .68, {"chords", "drums", "melody_soft"}))
        sections = [*sections[:at], *insert, *sections[at:]]
        start += len(insert)
    return sections


def _matches(visit, current, total):
    return not visit or current == (total + 1 + visit if visit < 0 else visit)


def with_lengths(plan, sections):
    """Keep the selected players and order while fitting the singer's bar counts."""
    design = plan.get("design") or {}
    rules = design.get("section_lengths", ())
    lifts = [abs(r["visit"]) for r in (*rules, *design.get("section_parts", ())) if r["role"] == "Pre-Hook"]
    if plan.get("reference") or plan.get("custom_sections"):
        return sections
    sections = _with_verses(sections, design.get("verse_count"))
    sections = _with_returns(sections, design.get("requested_visits"))
    if not (rules or lifts):
        return sections
    counts = Counter(role for role, *_ in sections)
    if lifts:
        # Give a numbered lift a real visit after changing order. Prefer
        # verse-to-hook joins and leave an opening hook where it is.
        need = max(1, *lifts) - counts["Pre-Hook"]
        if need > 0:
            joins = [i for i, (role, *_) in enumerate(sections) if role == "Hook"
                     and i and sections[i-1][0] not in ("Intro", "Pre-Hook")]
            joins.sort(key=lambda i: sections[i-1][0] != "Verse")
            for before in sorted(joins[:need], reverse=True):
                lift = ("Pre-Hook", 4, .68, {"chords", "drums", "melody_soft"})
                sections = [*sections[:before], lift, *sections[before:]]
                counts["Pre-Hook"] += 1
    visits = Counter()
    result = []
    for role, length, energy, players in sections:
        visits[role] += 1
        specific = None
        for rule in rules:
            if rule["role"] != role or rule["bars"] not in (4, 8, 12, 16):
                continue
            visit = rule["visit"]
            if not visit:
                length = rule["bars"]
            elif _matches(visit, visits[role], counts[role]):
                specific = rule["bars"]
        result.append((role, specific or length, energy, players))
    return result


def _section_rules(plan, sections):
    """Resolve numbered visits, named players and the singer on this take."""
    rules = plan["design"]["section_parts"]
    totals = Counter(role for role, *_ in sections)
    visits = Counter()
    for role, *_ in sections:
        visits[role] += 1
        chosen = None
        play = None
        remove = set()
        hits = set()
        for rule in rules:
            if rule["role"] != role:
                continue
            visit = rule["visit"]
            if not _matches(visit, visits[role], totals[role]):
                continue
            hits.update(rule.get("omit_hits", ()))
            if "only" in rule:
                chosen = set(rule["only"])
                play = rule.get("only_hits")
            else:
                remove.update(rule["omit"])
                for player in rule.get("players", ()):
                    remove.update(part for part, sid in plan["sounds"].items()
                                  if (not player["part"] or player["part"] == part) and sid in player["sounds"])
        if "sub" in remove and plan["sounds"]["bass"] == "synth:808":
            remove.add("bass")
        if "vocal" in remove and voices.active(plan):
            remove.add("counter")
        if "melody" in remove:
            remove.add("melody_soft")
        if play:
            play = set(play) - hits - set(plan["design"].get("omit_hits", ()))
            if not play:
                remove.add("drums")
            hits.update(set(drums.VOICES).union(drums.EXTRA_VOICES) - play)
        yield chosen, remove, hits, play


def section_rests(plan, sections, part):
    """Explicit rests also apply to the release, room and delay returns."""
    if plan.get("custom_sections"):
        return
    design = plan.get("design") or {}
    start = 0
    if masks := design.get("player_edits"):
        visits = Counter()
        for i, (role, bars, _, parts) in enumerate(sections):
            _, removed = masks.get(f"{role}/{visits[role]}", ((), ()))
            end = start+16*bars
            key = "drums" if part == "fx" else part
            if (key in removed or key == "melody" and "melody_soft" in removed) and not (
                    key in parts or key == "melody" and "melody_soft" in parts):
                yield start, end, i == len(sections)-1
            visits[role] += 1
            start = end
        return
    if not design.get("section_parts"):
        return
    for i, ((_, bars, _, _), (chosen, remove, _, _)) in enumerate(zip(sections, _section_rules(plan, sections))):
        end = start+bars*16
        if ((chosen is not None and part not in chosen) or part in remove
                or part == "fx" and "drums" in remove):
            yield start, end, i == len(sections)-1
        start = end


def section_parts(plan, sections):
    """Apply performance directions to the correct visits after choosing a form."""
    muted = set(plan["design"].get("omit_parts", ()))
    form = []
    for (role, bars, level, parts), (chosen, remove, _, _) in zip(sections, _section_rules(plan, sections)):
        if chosen is not None or remove:
            parts = (chosen if chosen is not None else parts) - remove - muted
            # A bridge can start as just keys and replies. Give the
            # rhythm section its turn if both of those players sit out.
            if not parts and chosen is None:
                parts = BAND - remove - muted
            if not parts:
                raise ValueError(f"Leave at least one player in the {role.lower()}.")
        form.append((role, bars, level, parts))
    return form


def kit_rests(plan, sections, *, players=None):
    """Per-bar kit exclusions. Keep a kick as the bass player's silent cue."""
    design = plan.get("design") or {}
    if plan.get("custom_sections"):
        return ()
    if not any(rule.get("omit_hits") or rule.get("only_hits") for rule in design.get("section_parts", ())):
        return ()
    rests = []
    for (_, bars, _, _), (_, _, hits, play) in zip(sections, _section_rules(plan, sections)):
        if players is not None and play:
            # A later hook may assign the same row to a different instrument.
            # Keep the edited rhythm, including the deliberate gaps, on that player.
            casting = drums.grid_players(hits, play)
            if casting:
                players.update(dict.fromkeys(range(len(rests), len(rests)+bars), casting))
        rests.extend([hits]*bars)
    return rests


def _featured_drums(plan, sections, chart, output):
    """Let a requested stroke take the drummer's existing accents in a breakdown."""
    if not any(rule.get("only_hits") for rule in plan["design"]["section_parts"]):
        return
    by_bar = [[] for _ in chart]
    for t, drum, v in output["drums"]:
        index = min(len(chart)-1, drums._slot(t, drum)[0])
        by_bar[index].append((t-index*16, drum, v))
    bass = [[] for _ in chart]
    for t, *_ in output["bass"]:
        bass[int(t//16)].append(t%16)
    offset = 0
    for (_, bars, _, parts), (_, _, _, wanted) in zip(sections, _section_rules(plan, sections)):
        if wanted and "drums" in parts:
            for i in range(offset, offset+bars):
                bar = chart[i][0]
                kit = by_bar[i]
                names = {k for _, k, _ in kit}
                if "kick" in wanted and "kick" not in names:
                    kit.extend((t, "kick", 99 if t == 0 else 86) for t in bass[i] or (0,) if t < bar.cut)
                hands = wanted.intersection(balance.BACK)
                if hands:
                    # Move the existing side stick or snare phrase onto the requested drum.
                    # A generic backbeat keeps its original instrumentation.
                    if hands == set(balance.BACK):
                        hands = set() if names.intersection(hands) else {"snare"}
                    strokes = [(t,v) for t,k,v in kit if k in balance.BACK]
                    if not strokes:
                        straight = plan["style"] not in ("trap", "melodic_trap") or beat_switch.double_time(plan, bar)
                        strokes = [(t, 87) for t in ((4,12) if straight else (8,)) if t < bar.cut] or [(0,75)]
                    for drum in sorted(hands - names):
                        gain = .71 if len(hands) > 1 else 1.
                        kit.extend((t, drum, _velocity(v, gain)) for t,v in dict(strokes).items() if t < bar.cut)
                cymbals = wanted.intersection(("hat", "openhat", "pedal"))
                if cymbals:
                    # A general hat request keeps the kit's choice of strokes.
                    # When both articulations were named, give the open hat
                    # its own offbeat, without a simultaneous closing stroke.
                    if cymbals == {"hat", "openhat"} and "openhat" not in names:
                        opened = [t for t in (2, 10) if t < bar.cut]
                        kit[:] = [(t,k,v) for t,k,v in kit if k != "hat" or
                                  not any(abs(t-u) < .25 for u in opened)]
                        kit.extend((t, "openhat", 61) for t in opened)
                    if "hat" in cymbals and not any(k == "hat" for _,k,_ in kit):
                        opened = [t for t,k,_ in kit if k == "openhat"]
                        kit.extend((t, "hat", 72 if t%4 == 0 else 54) for t in range(0,16,2)
                                   if t < bar.cut and not any(abs(t-u) < .25 for u in opened))
                    elif not names.intersection(cymbals) and "hat" not in cymbals:
                        voice = "openhat" if "openhat" in cymbals else "pedal"
                        kit.extend((t, voice, 59) for t in (2,10) if t < bar.cut)
                if "shaker" in wanted and "shaker" not in names:
                    pulse = [(t, v) for t,k,v in kit if k == "hat"] or [
                        (t, 69 if t%4 == 2 else 48) for t in range(0,16,2)]
                    kit.extend((t, "shaker", v) for t,v in pulse if t < bar.cut)
        offset += bars
    output["drums"] = [(i*16+t, k, v) for i, kit in enumerate(by_bar) for t,k,v in kit]


def _lay_out(hits, rests, players=None):
    if not rests:
        return hits
    result = []
    for t, drum, vel in hits:
        bar, row, _ = drums._slot(t, drum)
        bar = min(len(rests)-1, bar)
        if players and bar in players:
            drum = players[bar].get(row, drum)
        if drum in rests[bar]:
            continue
        if t < bar*16 and drum in rests[bar-1]:
            # A push into the new section cannot anticipate its own unmute.
            t = bar*16
        result.append((t, drum, vel))
    return sorted(result, key=lambda row: row[0])


def choose_structure(plan):
    """Choose once, so rerolling a part cannot reorder a saved song."""
    if plan.get("reference") or plan.get("direction")=="switch":
        return None
    if plan["style"]=="country":
        choices=("rise","late","middle","head","lift","tease","rise","short")
    elif (plan.get("direction") == "night" and plan["style"] == "rnb"
          and plan["design"].get("night_pocket") and plan.get("density") != "original"
          and not plan.get("rap")):
        # At 76 BPM a full verse and lift can keep the hook waiting almost
        # a minute. Favor a four-bar statement or a complete first chorus.
        choices = ("head", "tease", "answer", "short", "rise", "late",
                   "head", "tease", "middle", "lift", "answer", "short")
    elif rap.steady(plan) or (plan.get("rap") or {}).get("lane") in ("bars","soul","bay"):
        choices=tuple(STRUCTURES)
    else:
        return None
    return random.Random(plan["seed"] ^ 0x730B).choice(choices)


def rnb_opening(design, bpm):
    """Set the entrance once in a new slow R&B song, before any intro override."""
    form = design["form"]
    if form not in ("rise", "turn", "return"):
        return
    verse = _verse_bars(bpm)
    wait = design["intro_bars"] + verse + (4 if form == "rise" else 0)
    if wait*240 <= 48*bpm:
        return
    if form == "rise" or (4+verse)*240 > 48*bpm:
        # Bring the first statement forward, then lift into the second hook
        # and leave a live break in front of the last chorus.
        design["form"] = "refrain"
    else:
        # Keep a verse-led song. Play the opening figure once instead of twice.
        design["intro_bars"] = 4


def rnb_take(plan, label):
    """Give the slow band's three auditions different entrances and breaks."""
    if (plan.get("style") != "rnb" or plan.get("direction") is not None
            or plan.get("length") != "auto_song" or plan.get("custom_sections")
            or (plan.get("design") or {}).get("night_pocket") != 1
            or (plan["design"].get("section_lengths") or plan["design"].get("verse_count"))
            and plan["design"].get("structure")
            or not songcraft.active(plan) or plan.get("edited_parts")):
        return plan
    # At 70 BPM an eight-bar introduction plus a verse and a lift can
    # delay the first chorus for over a minute. Open Hook on the tune,
    # leave an early verse in Space, and vary the re-entry in Bounce.
    orders = {"Hook": ("head", "tease", "answer"), "Space": ("middle", "late", "lift"),
              "Bounce": ("short", "tease", "head")}
    order = random.Random(plan["arrangement_seed"] ^ 0xB147).choice(orders[label])
    return dict(plan, design=dict(plan["design"], structure=order))


def _structure(plan, sections, lift):
    name = (plan.get("design") or {}).get("structure")
    if name not in STRUCTURES or plan.get("reference"):
        return sections
    a,b = [s for s in sections if s[0]=="Verse"]
    hook,chorus,_ = [s for s in sections if s[0]=="Hook"]
    bridge = next(s for s in sections if s[0]=="Bridge")
    # Either give the second verse the full first verse count or bring the
    # answer in a four-bar phrase earlier. Preserve room for a requested break.
    if plan["design"].get("short_reply"):
        b = ("Verse",max(8,b[1]-4),*b[2:])
    parts = {"A":a, "B":b, "b":("Verse",8,*b[2:]), "X":bridge, "L":lift,
             "F":hook, "H":chorus, "h":("Hook",4,.90,hook[3])}
    return [sections[0],*(parts[k] for k in STRUCTURES[name][1].split()),sections[-1]]


def _verse_bars(bpm):
    return 8 if bpm < 93 else 12 if bpm < 128 else 16


def auto_form(plan):
    """Count bars in fours so that a slow jam has shorter sections than a fast rap beat."""
    bpm = plan["bpm"]
    verse = _verse_bars(bpm)
    singing = plan["style"] in ("rnb", "melodic_trap", "pop", "pluggnb", "lofi")
    intro = ("Intro", 4, .34, {"chords", "melody"})
    a = ("Verse", verse, .71, set(BAND))
    if (plan.get("treatment") or {}).get("route") in ("haze","switch","trap","pressure","night","coast"):
        a[3].add("melody_soft")
    b = ("Verse", verse, .79, BAND | {"melody_soft"})
    lift = ("Pre-Hook", 4, .68, {"chords", "drums", "melody_soft"})
    hook = ("Hook", 8, 1., BAND | {"melody"})
    chorus = ("Hook", 8, 1., BAND | {"melody", "counter"})
    bridge = ("Bridge", 8 if bpm >= 105 else 4, .52, {"chords", "bass", "counter"})
    outro = ("Outro", 4, .34, {"chords", "melody"})
    d = plan.get("design")
    if plan.get("rap"):
        if (plan["rap"] or {}).get("color") == "anthem":
            hook[3].add("counter")
        base = rap.form(plan,intro,a,b,hook,chorus,bridge,lift,outro)
        return _structure(plan,base,lift)
    if plan.get("playing") and plan["style"] == "country":
        a[3].add("melody_soft")
        if country.enabled(plan):
            # A response in the second verse, then a band break. Save the
            # first verse for the singer.
            b[3].add("counter")
            bridge[3].add("drums")
            lift[3].add("bass")
        if (d or {}).get("nashville_90s") == 1:
            # 90s Neon Moon full-band Intro (Telecaster double-stop hook + full groove),
            # spacious Verse with Telecaster replies, and full Hook 1 pedal-steel/Tele interplay!
            intro = ("Intro", 4, .82, BAND | {"melody", "counter"})
            a[3].add("counter")
            hook[3].add("counter")
        if plan["playing"]["train"]:
            return _structure(plan,[intro, a, hook, b, chorus, bridge, chorus, outro],lift)
        return _structure(plan,[intro, a, lift, hook, b, chorus, bridge, chorus, outro],lift)
    if d:
        if plan["style"] == "pop" and d.get("musical_cohesion") == 1 and plan.get("idea"):
            hook[3].add("counter")
        intro = ("Intro", d["intro_bars"], .34, {"chords", "melody"})
        directed = production.structure(plan, intro, a, b, hook, chorus, bridge, lift, outro)
        if directed:
            if (plan.get("direction") == "night" and d.get("night_pocket") == 1
                    and d.get("structure") in STRUCTURES):
                # Use this band's drumless break. Keep the old verse-first
                # order and long openings for files without a selected order.
                intro = ("Intro", min(4, intro[1]), *intro[2:])
                space = next(s for s in directed if s[0] == "Bridge")
                return _structure(plan, [intro, a, hook, b, chorus, space, chorus, outro], lift)
            return directed
        if plan["style"] == "rnb" and d.get("night_pocket") == 1 and d.get("structure") in STRUCTURES:
            # Keep this bassist on the bridge. The After hours form has
            # its own drumless, bass-free break in production.structure.
            intro = ("Intro", min(4, intro[1]), *intro[2:])
            return _structure(plan, [intro, a, hook, b, chorus, bridge, chorus, outro], lift)
        turnaround = ("Pre-Hook", 4, .64, {"chords","melody_soft","counter"})
        # Different routes to the same three hook statements. The section
        # editor and fixed forms keep their own order and lengths.
        if d["form"] == "rise":
            return [intro, a, lift, hook, b, chorus, bridge, chorus, outro]
        if d["form"] == "return":
            return [intro, a, hook, b, turnaround, chorus, bridge, chorus, outro]
        if d["form"] == "refrain":
            return [intro, hook, a, lift, chorus, b, bridge, chorus, outro]
        if d["form"] == "turn":
            return [intro, a, hook, bridge, b, chorus, turnaround, chorus, outro]
        if d["form"] == "break":
            return [intro, hook, a, chorus, bridge, b, lift, chorus, outro]
        if d["form"] == "answer":
            return [hook, a, turnaround, chorus, b, bridge, chorus, outro]
        return [intro, hook, a, chorus, b, bridge, chorus, outro]
    if singing:
        return [intro, a, lift, hook, b, chorus, bridge, chorus, outro]
    return [intro, hook, a, chorus, b, bridge, chorus, outro]


@dataclass(frozen=True)
class Bar:
    role: str
    visit: int             # zero-based occurrence of this section
    i: int                 # local bar
    size: int
    final_hook: bool
    next_hook: bool
    energy: float
    cut: float             # end of audible pattern in this bar
    guides: tuple[int, ...] = ()  # pitch classes to keep in a reduced voicing
    root_pc: int | None = None    # root after any verse or bridge substitution
    has_chords: bool = True       # a numbered visit can leave the chord player out
    absolute: int = -1           # whole-song position for vocal accompaniment

    @property
    def last(self):
        return self.i == self.size - 1

    @property
    def phrase(self):
        return self.i // 4


def _split(events, size, *, exact=False, downbeats=False):
    result = [[] for _ in range(size)]
    for step, *args in sorted(events, key=lambda e: e[0]):
        if downbeats and step % 16 > 15.94:
            # A slightly early first hat still belongs to the next bar.
            # Don't strand it in a preceding fill, break or different loop.
            step = round(step)
        b, s = divmod(step, 16)
        if 0 <= b < size:
            result[int(b)].append((s if exact else round(s, 5), *args))
    return result


def _velocity(v, gain):
    return max(1, min(127, round(v*gain)))


def _harmony(plan, bar, src):
    # Keep explicit progressions and the user's edits harmonically authoritative.
    prog = plan["progression"]
    original = prog[src % len(prog)]
    if (plan.get("director") or {}).get("cadence"):
        from . import director_band
        turn = director_band.degree(plan, bar)
        if turn is not None:
            return turn
    if plan.get("fixed_harmony") or "chords" in plan.get("edited_parts", ()):
        return original
    if plan.get("vocal_fit"):
        from . import vocal_backing
        return vocal_backing.harmony(plan, bar, original)
    if (plan.get("sketch") or {}).get("follow"):
        return reinterpret.harmony(plan,bar,original)
    if bar.role == "Pre-Hook":
        from . import pre_hook
        if pre_hook.changing(plan, bar):
            return pre_hook.degree(plan, bar)
    if country.enabled(plan) and songcraft.active(plan):
        variation = country.harmony(plan, bar)
        if variation is not None:
            return variation
    if beat_switch.supported(plan) and songcraft.active(plan):
        variation = beat_switch.harmony(plan, bar)
        if variation is not None:
            return variation
    if (bar.role in ("Bridge", "Pre-Hook", "Outro")
            and (plan.get("design") or {}).get("modal_turns") == 1
            and plan["scale"] in chord_palette.MODAL_TURNS and songcraft.active(plan)
            and not {"bass", "drums"}.intersection(plan.get("edited_parts", ()))):
        turn = chord_palette.modal_turn(plan, bar)
        if turn is not None:
            return turn
    minor = plan["scale"] not in ("major",)
    if rap.steady(plan):
        if bar.role=="Bridge" and plan["scale"] in ("minor","major"):
            return (5,5,3,4)[bar.i%4]
        if bar.role=="Outro" and bar.last:
            return 0
        return original
    if bar.role == "Bridge":
        if plan.get("design"):
            route = plan["design"]["bridge"]
            if bar.size > 4 and bar.i < bar.size - 4:
                return route[(bar.i//2+1)%3]
            return route[(bar.i-bar.size)%4]
        path = (5, 3, 2, 6, 5, 3, 3, 4) if minor else (5, 2, 3, 0, 1, 3, 4, 4)
        if prog[0] == path[0]:
            path = (3, 0, 5, 6, 1, 3, 4, 4)
        return path[(bar.i - bar.size) % 8] if bar.size >= 8 else (3, 5, 6, 4)[bar.i % 4]
    if bar.role == "Pre-Hook":
        return ((3, 5, 6, 4) if minor else (1, 2, 3, 4))[bar.i % 4]
    if bar.role == "Verse" and bar.phrase % 3 == 1:
        # Sustain a harmony across the bar line to make room for the vocal.
        if ((plan.get("design") or {}).get("switch_vamp") == 1
                and beat_switch.supported(plan) and songcraft.active(plan)
                and not {"bass", "drums"}.intersection(plan.get("edited_parts", ()))):
            return beat_switch.held_degree(plan, bar, src)
        return prog[(src - src%2) % len(prog)]
    if bar.role == "Outro":
        if bar.last:
            return 0
        if bar.i == bar.size-2:
            return 4
    return original


def _substitution(plan, degree, *, cadence=False):
    """Share the arranger's actual extension with the visible chord chart."""
    quality = "auto"
    if rap.steady(plan):
        quality = "triad"
    elif (plan.get("design") or {}).get("chord_spacing") == 1:
        # A substitution has no user-written extension. Guard automatic
        # ninths here just as on the source chart.
        quality = songcraft.chord_colors(plan["style"], plan["scale"], [degree], ["auto"])[0]
    # On landing, resolve the automatic suspended second into the third.
    if (degree == 0 and quality == "auto" and plan["style"] in ("trap", "melodic_trap", "drill")
            and plan.get("fixed_harmony") and (cadence or (plan.get("director") or {}).get("cadence"))):
        quality = "triad"
    return chord_palette.substitution(plan, degree, quality)


def chord_names(plan, sections, start, count, *, bass_starts=None):
    """Chord chart for a window of the song, including section substitutions."""
    if not plan.get("writing") or "chords" in plan.get("edited_parts", ()):
        return ()
    from . import bass_register
    if not bass_register.walking(plan):
        bass_starts = {}
    elif bass_starts is None:
        # Copying a chart or auditioning just a window may not have the
        # performance at hand. Never infer a slash from chord names alone.
        from . import engine
        bass_starts = bass_register.downbeats(engine.arrange(plan)[0]["bass"])
    progression = plan["progression"]
    qualities = plan.get("chord_qualities") or ["auto"]
    visits = Counter()
    offset = 0
    result = []
    hooks = sum(s[0] == "Hook" for s in sections)
    for index, (role, size, energy, parts) in enumerate(sections):
        visit = visits[role]
        visits[role] += 1
        final = role == "Hook" and visit == hooks-1 and hooks > 1
        next_hook = index+1 < len(sections) and sections[index+1][0] == "Hook"
        for i in range(max(0, start-offset), min(size, start+count-offset)):
            if not set(parts).difference({"drums", "fx"}):
                result.append("N.C.")
                continue
            bar = Bar(role, visit, i, size, final, next_hook, energy, 16, has_chords="chords" in parts,
                      absolute=offset+i)
            src = (i + (4 if role == "Loop B" else 0)) % plan["loop_bars"]
            degree = _harmony(plan, bar, src)
            quality = qualities[src % len(qualities)]
            if degree != progression[src % len(progression)]:
                quality = _substitution(plan, degree)
            symbol = T.chord_symbol(plan["root"], plan["scale"], degree, quality, plan["style"])
            name = symbol.partition(" · ")[2]
            bass = bass_starts.get(offset+i)
            if (bass is not None and "bass" in parts and "chords" in parts
                    and bass == T.degree_pitch(plan["root"], plan["scale"], degree+2) % 12):
                name += "/" + T.scale_names(plan["root"], plan["scale"])[(degree+2) % 7]
            result.append(name)
        offset += size
        if offset >= start+count:
            break
    return tuple(result)


def _voicing(plan, degree, original, previous):
    raw = T.voice_chord(plan["root"], plan["scale"], degree, style=plan["style"],
                        quality=_substitution(plan, degree))
    notes = T.voice_lead(previous, raw)
    if original:
        center = sum(n[2] for n in original)/len(original)
        shift = round((center - sum(notes)/len(notes))/12)*12
        notes = [min(115, max(12, m+shift)) for m in notes]
    return notes


def _comp(plan, bar, source, keys, reharmonize, degree):
    """Alternate sustained shells, picked chord tones and the take's original comping."""
    if not source or not keys:
        return []
    if "chords" in plan.get("edited_parts", ()) and (plan.get("design") or {}).get("version") == 2:
        return source
    if guitar.active(plan,"chords") and plan["guitar"]["mode"]=="written" and not reharmonize:
        return source
    if plan.get("songbook") and plan["design"].get("theme_accompaniment") == 1:
        from . import songbook
        if (strokes := songbook.comp(plan, bar, keys)) is not None:
            return strokes
    role, i = bar.role, bar.i
    if plan.get("playing") and "chords" not in plan.get("edited_parts", ()):
        if plan.get("direction") == "switch":
            strokes = beat_switch.comp(plan, bar, keys)
            if strokes is not None:
                return strokes
        if plan.get("rap") and plan["playing"]["comp"]:
            strokes = rap.accompany(plan,bar,degree,keys)
        else:
            strokes = genres.accompany(plan, bar, degree, keys)
        if strokes is not None:
            return strokes
    gain = .84 if bar.energy < .6 else 1.
    dance = plan["style"] in DANCE
    if role == "Intro":
        mode = "pick" if i in (0,2) else "hold"
    elif role == "Outro":
        mode = "end" if bar.last else "pick" if i % 2 else "hold"
    elif role == "Bridge":
        mode = "hold" if i < bar.size/2 else "rise"
    elif role == "Pre-Hook":
        mode = "rise" if i >= bar.size//2 else "hold"
    elif role == "Verse":
        # Give a line to the rhythm section late in each eight-bar phrase.
        coherent_mode = cohesion.verse_comp_mode(plan, bar)
        if coherent_mode is not None:
            mode = coherent_mode
        else:
            if i % 8 == 6 and not bar.last:
                return []
            modes = ("hold", "off", "original", "pick") if not bar.visit else ("pick", "hold", "off", "original")
            mode = modes[bar.phrase % 4]
            if dance and mode == "hold":
                mode = "off"
            if i % 4 == 3:
                mode = "pick" if mode == "off" else "off"
        gain = .89
    elif role == "Hook" and bar.final_hook and bar.phrase:
        mode = "rise" if i%2 == 0 else "off"
    elif role == "Hook" and bar.visit and bar.phrase:
        mode = "off" if i%2 == 0 else "hold"
    else:
        mode = "original"
    design = plan.get("design")
    if design:
        if role == "Intro":
            mode = design["intro"] if i % 4 in (0,2) else ("hold" if i%4==3 else "pick")
        elif role == "Verse" and i%4 != 3 and not cohesion.active(plan):
            mode = design["verse"][(bar.phrase + 2*bar.visit)%4]
        elif role == "Bridge" and i >= bar.size//2:
            mode = design["bridge_motion"]
        elif role == "Hook" and bar.visit and bar.phrase and i%2==0:
            mode = design["refrain"]
        elif role == "Outro" and not bar.last:
            mode = design["ending"] if i%2==0 else "hold"
    route = (plan.get("treatment") or {}).get("route")
    if (route and role in ("Verse","Intro","Bridge","Pre-Hook") and mode!="end"
            and "chords" not in plan.get("edited_parts",())):
        if route in ("night","haze","story") and (i%4!=3 or not bar.visit):
            mode = "hold"
        elif route=="coast" and role=="Verse":
            mode = "off" if (i+bar.visit)%2==0 else "hold"
        elif route in ("switch","pressure","trap") and role=="Verse":
            if i%4==3 and not bar.visit:
                return []
            mode = "hold" if not bar.visit else "off"
    feel = flow.mode(plan)
    if feel and role == "Verse":
        # Open the voicing under the second vocal line. Change the right
        # hand rhythm when the same bass cycle returns eight bars later.
        if feel == "push" and i % 4 == 1:
            mode = "off" if i < 8 else "pick"
        elif feel == "float" and i % 8 == 5:
            mode = "pick"
        elif feel == "late" and i % 4 == 1:
            mode = "pick" if bar.visit else "rise"
        elif feel == "swing" and i % 4 == 2:
            mode = "off" if i < 8 else "hold"
    if mode == "original" and not reharmonize:
        return source
    if "chords" in plan.get("edited_parts", ()):
        return source
    if mode == "pick":
        pattern = ((0, 0), (6, -1), (10, 1)) if i%2==0 else ((0, 0), (3, 1), (8, -1), (14, 1))
        if role == "Intro" and not i:
            pattern = ((0,0),(3,1),(6,-1),(12,1))
        if design:
            order = (0,1,-1,1) if (i+bar.visit)%2 else (0,-1,1,-1)
            pattern = tuple(zip(design["pulse"], order))
        notes = [(s, min(6 if not s else 3.75, 16-s), keys[min(k, len(keys)-1)], 86 if not s else 74)
                 for s,k in pattern]
        if design and design.get("chord_spacing") == 1 and songcraft.active(plan):
            # A picked seventh can ring through the following root. Lift
            # only that finger; the rest of the pattern can overlap freely.
            swing = drums.swing_for(plan)
            for j, ((s, d, m, v), (u, _, key, _)) in enumerate(zip(notes, notes[1:])):
                if abs(m-key) in (1, 13):
                    gap = drums.apply_swing(u, swing) - drums.apply_swing(s, swing)
                    notes[j] = (s, min(d, max(.45, gap-.14)), m, v)
    else:
        if mode == "off":
            hits = ((0, 3.4), (6, 2.5), (11, 2.3)) if dance else ((0, 5.5), (7, 2.65), (12, 2.7))
            if design:
                pulse = design["pulse"]
                hits = [(t, min(4.2, (end-t)*.74)) for t,end in zip(pulse,pulse[1:]+[16])]
        elif mode == "rise":
            hits = ((0, 5.8), (6, 3.6), (10, 1.8), (12, 3.2))
        else:
            hits = ((0, 10 if mode == "end" else 14.75),)
        if role == "Verse" and mode == "hold" and i % 2 == 0:
            keys = [keys[0], keys[-1]]
        elif len(keys) >= 3:
            keys = songcraft.held_voicing(plan, keys)
        notes = []
        for j, (t, d) in enumerate(hits):
            for k, key in enumerate(keys):
                offset = round(k * .085 * plan.get("humanize", .2), 3)
                v = 80 + j*2 if mode == "rise" else 80 - (6 if j else 0)
                notes.append((t+offset, d-offset, key, v))
    notes = T.play_chords(notes, plan["sounds"]["chords"], plan.get("humanize",.2), plan["bpm"])
    return [(s,d,m,_velocity(v,gain)) for s,d,m,v in notes]


def _rhythm(plan, bar, hits, bass, degree, changed, drums_on, bass_on):
    """Keep the low end locked. Change orchestration in four-bar groups and write pickups."""
    i, role, style = bar.i, bar.role, plan["style"]
    cutoff = bar.cut
    if role == "Verse" and bar.size >= 4 and bar.visit and i < 1:
        bass_on = False
    if role == "Hook" and bar.visit and not bar.final_hook and i == 0 and any(n[1]=="kick" and n[0]>=4 for n in hits):
        # One beat of the hook in the clear before the kit answers.
        hits = [n for n in hits if n[0] >= 4]
    if role == "Verse" and i%8 == 7 and not bar.last:
        cutoff = min(cutoff, 12)
    if role == "Hook" and bar.last and not bar.final_hook:
        cutoff = min(cutoff, 14)
    kit = []
    for s, voice, vel in hits if drums_on else ():
        if s >= cutoff:
            continue
        if role == "Verse":
            if i < 4 and voice in ("openhat", "perc", "crash"):
                continue
            if i < 4 and voice in ("hat", "shaker") and (abs(s-round(s)) > .13 or (bar.visit and round(s)%4)):
                continue
            if bar.visit and i < 1 and bar.size>=4 and voice == "kick":
                continue
            if bar.visit and i < 4 and voice in ("snare", "clap"):
                voice = "rim"
            if voice in ("hat", "shaker", "perc"):
                vel = _velocity(vel, (.76,.9,1.04,.88)[bar.phrase%4])
        elif role == "Pre-Hook":
            if voice not in ("rim","hat","shaker","snare","clap") or (i < 2 and voice != "hat"):
                continue
            vel = _velocity(vel, .45+.45*i/bar.size)
        elif role == "Hook" and bar.final_hook and i >= 4 and voice in ("hat","clap"):
            vel = _velocity(vel, 1.09)
        kit.append((s,voice,vel))
    if role == "Hook" and not i and drums_on:
        kit.append((0,"crash",97 if bar.final_hook else 79))
    edited = "drums" in plan.get("edited_parts", ())
    # On the second verse break up the original kick pattern. The bass
    # follows the pickup into the next bar by a single scale step.
    pickup = None
    if (drums_on and bass_on and bass and not edited and "bass" not in plan.get("edited_parts", ())
            and role == "Verse" and bar.visit and i%4 == 1 and not bar.last):
        pickup = plan.get("design", {}).get("pickup", 13 if style in DANCE else 14)
        kit = [n for n in kit if n[1]!="kick" or n[0]<pickup-2]
        kit.append((pickup,"kick",94))
    if drums_on and not edited and role=="Hook" and bar.final_hook:
        # Open up the top end on the last return. Keep the backbeat clear.
        for t in ((3,6,10,14) if style in DANCE else (2,6,10,14)):
            if t < cutoff and not any(v == "shaker" and abs(s-t)<.3 for s,v,_ in kit):
                kit.append((t,"shaker",62 if t%8==2 else 81))
    if drums_on and not edited and cutoff >= 3 and (bar.last or (i%4==3 and role in ("Verse", "Hook"))):
        # Reserve the final beat for a figure. Backbeats and kick anchors survive.
        fast = style in ("drill","trap","melodic_trap","rage")
        fill = (bar.visit + bar.phrase + plan.get("arrangement_seed",0) + int(bar.last)) % 3
        if bar.last and (role == "Hook" or (not bar.next_hook and role == "Verse")):
            fill = 0
        start = max(0, cutoff - 4)
        kit = [n for n in kit if n[0] < start or n[1]=="kick"
               or (n[1] in ("snare","clap") and abs(n[0]-round(n[0]/4)*4)<.1)]
        if fill or bar.next_hook:
            if fast and fill != 2:
                figure = [(k*2/3,"hat",48+8*k) for k in range(6)]
            elif style in DANCE:
                figure = [(0,"perc",85),(1.5,"rim",67),(3,"perc",96)]
            else:
                figure = [(1,"rim",57),(2,"snare",68),(3,"snare",86)] if fill==1 else [
                    (0,"openhat",72), (2,"rim",75)]
            for s, v, vel in figure:
                if not any(abs(t-start-s)<.4 and part in (v,"snare","clap") for t,part,_ in kit):
                    kit.append((round(start+s,4),v,vel))
    kicks = {s for s,v,_ in kit if v == "kick"}
    low = []
    for t,d,m,v,g in bass if bass_on else ():
        if t >= cutoff or t == pickup or (drums_on and t not in kicks):
            continue
        if role == "Verse" and bar.phrase == 1 and t > 0 and t < 8:
            continue
        if changed:
            root = T.degree_pitch(plan["root"], plan["scale"], degree, 1)
            m = 29+(root-29)%12
            g = None
        if role == "Bridge":
            if low:
                continue
            t, d, g = 0, 10, None
        if role == "Verse" and g is None:
            d *= (.8, 1., .9, .82)[bar.phrase%4]
        low.append((t,min((pickup or cutoff)-t,d),m,_velocity(v,.84 if role=="Bridge" else 1.),g))
    if pickup:
        nxt = (i+1) % plan["loop_bars"]
        dest = _harmony(plan, bar, nxt)
        approach = T.degree_pitch(plan["root"], plan["scale"], dest+(1 if bar.phrase%2 else -1), 1)
        low.append((pickup, 1.44, 29+(approach-29)%12, 88, None))
    # A snare and clap converted to a rim can now coincide.
    unique = {}
    for s,voice,v in kit:
        k = (round(s*4),voice)
        if k not in unique or unique[k][2] < v:
            unique[k] = s,voice,v
    return sorted(unique.values()), low


def _refrain(plan, bar, source, pitches, pcs):
    """Keep the band's original rhythm. Develop the answer on returns."""
    i = bar.i
    if not i or not bar.visit and i<plan["loop_bars"]:
        return source
    if (plan["design"].get("country_roll") == 1 and plan["sounds"]["melody"] == "live:banjo"
            and songcraft.active(plan)):
        return country.roll_return(bar, source)
    if bar.final_hook and bar.last:
        # Reuse the written pickup; let the last tone lean into the outro.
        target = plan["melody"][0][2]
        goal = phrases.nearest(target, pcs, 60, 81)
        start = source[-1][0] if len(source)>1 else source[0][0]
        if start>9 or len(source)==1:
            return [(source[0][0],max(.25,12-source[0][0]),goal,93)]
        return [*source[:-1], (start,round(13.5-start,3),goal,96)]
    if bar.visit and not bar.final_hook and i==3:
        # An earlier breath in the second refrain. Preserve its first attack.
        return source[:1]
    if i%4 not in (1,3) or i<4 and not bar.final_hook:
        return source
    if len(source)==1 and len(pcs)>1:
        s,d,m,v = source[0]
        return [(s,d,phrases.nearest(m,pcs-{m%12},48,93),v)]
    if bar.final_hook and i==3:
        return source[-1:] if len(source)>1 else []
    # Sequence a short answer by one third while retaining its accents.
    shift = -2 if source[0][2]>=73 else 2
    goals = [pitches[min(len(pitches)-1,max(0,pitches.index(n)+shift))]
             if n in pitches else n for _,_,n,_ in source]
    steps = [s for s,*_ in source]
    line = phrases._voice(goals, steps, pcs, pitches, source[0][2], sung=True)
    if i % 4 == 1 and plan["design"].get("version") == 2 and interplay.supported(plan):
        earlier = (i-1) % plan["loop_bars"]
        call = [m for t, _, m, _ in plan["melody"] if t//16 == earlier]
        if call:
            line = phrases.shape_answer(call, line, pcs)
    return [(s,d,m,v) for (s,d,_,v),m in zip(source,line)]


def _line(plan, bar, source, pitches, pcs, part):
    """Recall a hook, then vary its ending. Verses invert the short opening cell."""
    if not source:
        return []
    role, i = bar.role, bar.i
    reply = part == "counter"
    if reinterpret.active(plan) and not reply and part not in plan.get("edited_parts",()):
        return reinterpret.line(plan,bar,source,pcs)
    if plan.get("sketch") and not reply and part in plan.get("edited_parts", ()):
        if plan["sketch"].get("instrument"):
            if "Verse" == role:
                return [(s,d,m,_velocity(v,.69)) for s,d,m,v in source] if i%4 >= 2 else []
            if role=="Outro" and bar.last and source[0][0]==0:
                # Let the last downbeat ring instead of ending on a pickup
                # into a phrase that will no longer follow.
                _,d,m,v = source[0]
                return [(0,max(d,11.8),m,_velocity(v,.82))]
            gain = .81 if role in ("Intro","Outro","Pre-Hook") else 1.
            return [(s,d,m,_velocity(v,gain)) for s,d,m,v in source]
        if role=="Verse":
            return source[:2] if i%4==3 else []
        if role in ("Intro","Outro","Pre-Hook"):
            return [(s,d,m,_velocity(v,.79)) for s,d,m,v in source] if i%2==0 else []
        return source
    if part in plan.get("edited_parts", ()) and (
            reply or role=="Hook" or (plan.get("design") or {}).get("piano_roll") == 1):
        return source
    if role in ("Loop", "Loop A", "Loop B"):
        return source
    phrased = (not reply and (plan.get("design") or {}).get("phrasing")==2
               and part not in plan.get("edited_parts", ()))
    if phrased and role=="Hook":
        return _refrain(plan,bar,source,pitches,pcs)
    if role == "Hook" and not reply and beat_switch.reprise(plan):
        # After the switch, the first two bars are the cue that the hook
        # is back. Develop the answer on the take's own subdivisions.
        if i < 2 and not bar.last:
            return source
        if bar.final_hook and bar.last:
            if plan.get("rap"):
                return beat_switch.held_cadence(plan, source, pcs)
            if len(source) == 1 or bar.size == 4:
                if close := beat_switch.closing_call(plan, source, pcs):
                    return close
        # The middle rap hook already has a rising variation that leads
        # into the break. Bring the held figure back after the switch.
        if not plan.get("rap") or bar.final_hook:
            return _refrain(plan, bar, source, pitches, pcs)
    if phrased and role=="Verse":
        if flow.mode(plan):
            return flow.verse_line(plan, bar, source, pcs)
        # Let the vocal line finish before quoting the actual hook. Keep
        # the answer in the same place when the harmony changes underneath.
        if i%4!=3 and not (bar.visit and i%8==6):
            return []
        excerpt = source[:2 if not bar.visit or i%2==0 else 3]
        return [(s,d,phrases.nearest(m,pcs,55,81),_velocity(v,.77)) for s,d,m,v in excerpt]
    if (plan["style"]=="country" and plan["sounds"].get(part)=="live:banjo"
            and part=="melody" and part not in plan.get("edited_parts",())):
        if role=="Hook" and (not i or not bar.visit or i%4!=3):
            return source
        if role=="Verse":
            if i%4!=(2 if bar.visit else 3):
                return []
            return [(s,d,m,_velocity(v,.82)) for s,d,m,v in source if 4<=s<14]
    if rap.steady(plan) and not reply and part not in plan.get("edited_parts", ()):
        # The fingerpicked figure is the verse riff. Let the hook guitar
        # answer only at line endings until the full refrain comes back.
        if role=="Hook":
            if bar.visit==1 and not bar.final_hook and i==3:
                return source[:1]
            if bar.final_hook and i%8==7:
                return [(0, min(12,bar.cut), phrases.nearest(source[0][2],pcs,65,79), 90)]
            return source
        if role=="Verse":
            if i%4!=3 and not (bar.visit and i%8==6):
                return []
        elif role=="Intro" and bar.size>1 and i < bar.size-2:
            return []
        elif role=="Outro" and bar.last:
            return [(0, 9., phrases.nearest(source[0][2],{plan["root"]},62,78), 70)]
        elif (role=="Outro" and i>=2) or (role=="Pre-Hook" and i<2):
            return []
        if role == "Pre-Hook":
            from . import pre_hook
            if pre_hook.changing(plan, bar):
                # A sparse guitar may only speak twice, or play alone if
                # the singer sits out. Keep its rhythm over the new bass.
                source = [(s, d, phrases.nearest(m, pcs, 48, 84), v) for s,d,m,v in source]
        return [(s,d,m,_velocity(v,.77 if role=="Verse" else .84)) for s,d,m,v in source]
    if reply and role not in ("Bridge","Pre-Hook"):
        if role == "Outro" and i != 1:
            return []
        if role == "Hook" and not bar.final_hook and i % 4 == 1 and i < 4:
            return []
        return source
    head = [n[2] for n in source]
    center = head[0]
    def tone(m, shift=0):
        j = min(range(len(pitches)), key=lambda k: abs(pitches[k]-m))
        return pitches[min(len(pitches)-1,max(0,j+shift))]
    def accent(m):
        return phrases.nearest(m, pcs, 24, 108)
    def melody(steps, lengths, notes, v):
        result = []
        for j,(t,d,m) in enumerate(zip(steps,lengths,notes)):
            key = accent(m)
            if result and key==result[-1][2] and len(pcs)>1:
                choices = pcs - {key%12}
                key = phrases.nearest(key+(1 if m>=notes[j-1] else -1),choices,24,108)
            result.append((t,d,key,v-j*5))
        return result
    treatment = plan.get("treatment")
    if treatment and part=="melody" and part not in plan.get("edited_parts",()):
        route = treatment["route"]
        if role=="Intro" and route in ("haze","switch","pressure","trap"):
            if bar.last:
                return [(s,min(d,11.5-s),m,_velocity(v,.8)) for s,d,m,v in source if s<11]
            return [(s,d,m,_velocity(v,.91)) for s,d,m,v in source]
        if role=="Verse" and route!="story":
            if not bar.visit:
                if i%2 or (i%8==6 and route!="coast"):
                    return []
                count = 1 if route=="night" else 3 if route in ("pressure","coast") else 2
                return [(s,d,accent(m),_velocity(v,.8)) for s,d,m,v in source[:count]]
            if i%4==1:
                return [(s,d,accent(m),_velocity(v,.74)) for s,d,m,v in source[:2]]
    if role == "Intro":
        if i == 0:
            return []
        if bar.last:
            if plan.get("design") and plan["design"]["feel"] == "laid back":
                return melody((6,12), (4.8,2.9), [center,tone(center,-2)],78)
            return melody((8,11,14), (2.4,2.35,1.35), [tone(center,-2),tone(center,-1),center], 77)
        if i%2 == 0:
            return []
        return [(s,min(d,5),m,_velocity(v,.76)) for s,d,m,v in source[:2]]
    if role == "Outro":
        if bar.last:
            final = phrases.nearest(center-3, {plan["root"]} if plan["root"] in pcs else pcs,24,108)
            return [(0,8,final,72)]
        if i == bar.size-2:
            return melody((4,10), (4.8,4),[tone(center,-1),tone(center,-3)],73)
        return [(s,d,m,_velocity(v,.76)) for s,d,m,v in source[:(3 if i==0 else 1)]]
    if role == "Verse":
        if i%4 != (3 if not bar.visit else 2) and (plan.get("vocal_pocket") or i%4 != 1):
            return []
        d = -1 if bar.phrase%2 else 1
        return melody((3,6,10) if i%4==2 else (6,10), (2.3,3.35,3.8),
                      [tone(center,-2),tone(center,-2+2*d),tone(center,-2-2*d)], 77)
    if role == "Pre-Hook":
        rise = min(i,3)-2
        return melody((0,6,10) if i>=2 else (2,8), (4.4,3.4,2.6),
                      [tone(center,rise),tone(center,rise+2),tone(center,rise+3)],70+5*min(i,3))
    if role == "Bridge":
        # Stretch and invert the lead's intervals in a new register. The second
        # instrument takes the foreground even if the hook had very few replies.
        distance = max(2, min(5,abs(head[0]-head[-1])))
        start = center-(4 if i%2==0 else 1)
        if plan.get("design"):
            pulse = plan["design"]["pulse"]
            dots = pulse[:3] if i%2==0 else [pulse[1], pulse[-1]]
            lengths = [min(6.,(end-t)*.86) for t,end in zip(dots,dots[1:]+[16])]
            return melody(dots, lengths, (start,start+distance,start+2), 88 if reply else 78)
        return melody((0,7,10) if i%2==0 else (2,8), (5.85,2.55,4.9) if i%2==0 else (5,6),
                      (start, start+distance, start+2), 88 if reply else 78)
    if role != "Hook":
        return source
    if (not bar.visit and i < plan["loop_bars"]) or i == 0:
        return source
    if i==4:
        if bar.final_hook:
            return melody((0,3,6,10), (2.4,2.45,3.4,4.85),
                          [center,tone(center,2),tone(center,4),tone(center,3)],104)
        # Delay the first attack, retain the interval pattern, trade the
        # second half of the bar with the rhythm section.
        return [(s+2,min(d,12-s),m,v) for s,d,m,v in source[:3] if s<12]
    if bar.last:
        # Leave a breath for the first lyric of the next section.
        target = tone(center, 2 if bar.final_hook else -2)
        if bar.final_hook:
            return melody((0,3,6), (2.35,2.4,7.4), [tone(target,2),tone(target,1),target],102)
        return melody((0,6) if not bar.visit else (2,4,8), (4.95,4.2) if not bar.visit else (1.6,3.3,3.5),
                      [center,target,tone(target,-2)],94)
    if i % 4 == 3:
        if not bar.final_hook:
            return source[:2]
        return melody((0,4,6,9), (3.5,1.6,2.5,3.), [center,tone(center,1),tone(center,2),tone(center,4)],99)
    if bar.visit and i%4 == 2:
        if not bar.final_hook:
            return melody((2,6,9), (3.45,2.4,3.8),[center,tone(center,-2),tone(center,-1)],92)
        # A longer top note opens the last return, followed by a pickup.
        return melody((0,7,10,12), (6.2,2.1,1.7,2.85),
                      [tone(center,3),tone(center,1),tone(center,-1),center],102)
    # Retain the rhythm of the selected take and sequence its last notes.
    direction = 1 if bar.final_hook or i%2 == 0 else -1
    shift = direction * (3 if bar.final_hook and bar.phrase else 2)
    notes = []
    for j, (s,d,m,v) in enumerate(source):
        if j or bar.phrase:
            m = tone(m,shift)
            if s%4==0 or d>=3 or j in (0,len(source)-1):
                m = accent(m)
        notes.append((s,d,m,_velocity(v,1.05 if direction>0 else .92)))
    return notes


def _place(notes, offset, limit):
    return [(offset+s,round(min(d,limit-s),4),*tail) for s,d,*tail in notes if s<limit and d>0]


def hook_start(sections, bars, with_counter):
    """Find the first complete phrase with both players. Return a sixteenth offset."""
    cursor = 0
    for role, count, _, parts in sections:
        if (role == "Hook" and count >= bars and "melody" in parts
                and (not with_counter or "counter" in parts)):
            return cursor
        cursor += 16*count
    return None


def _drum_span(track, start, length, cursor=0):
    """Crop on the same sequencer cells as the audio and preserve the strike clock."""
    end = start + length
    first_bar = start // 16 if start % 16 == 0 else None
    stop_bar = end // 16 if end % 16 == 0 else None
    for t, voice, v in track:
        if t < start - .08 or t >= end:
            continue
        if t < start and (first_bar is None or drums._slot(t, voice)[0] < first_bar):
            continue
        if stop_bar is not None and t >= end - .08 and drums._slot(t, voice)[0] >= stop_bar:
            continue
        # The part of a pushed hit before the start of the file is inaudible.
        yield max(0., round(t-start+cursor, 5)), voice, v


def excerpt(score, spans):
    """Join score windows on the sixteenth grid, retaining performance markers."""
    result = {}
    for part, track in score.items():
        roles = getattr(track, "roles", None)
        fingers = getattr(track, "fingers", None)
        landings = getattr(track, "landings", {})
        steel_chords = getattr(track, "steel_chords", {})
        clip = singing.Score() if roles is not None else guitar.Notes() if fingers is not None else []
        cursor = 0
        for start, length in spans:
            if part == "drums":
                clip.extend(_drum_span(track, start, length, cursor))
                cursor += length
                continue
            if fingers is not None:
                clip.solos.update(int((16*b-start+cursor)//16) for b in track.solos
                                  if start <= 16*b < start+length)
            for t, *note in track:
                if start <= t < start+length:
                    onset = round(t-start+cursor, 5)
                    clip.append((onset, *note))
                    if roles is not None:
                        clip.roles[onset, note[1]] = roles[t, note[1]]
                    if fingers is not None and (t, note[1]) in fingers:
                        clip.fingers[onset, note[1]] = fingers[t, note[1]]
                    if (t, note[1]) in landings:
                        clip.landings[onset, note[1]] = landings[t, note[1]]
                    if (t, note[1]) in steel_chords:
                        clip.steel_chords[onset, note[1]] = steel_chords[t, note[1]]
            cursor += length
        result[part] = clip
    return result


def _finish_hands(plan, output, chart):
    """Complete the drummer's part before manual hook cells take ownership."""
    from . import backbeat, continuity, drumcraft
    connect = continuity.active(plan) and "drums" not in plan.get("edited_parts", ())
    mode = hi_hats.style(plan)
    hand = backbeat.style(plan)
    timing = hi_hats.performed_timing(plan, mode)
    if not connect and mode == hand == timing == "written":
        return
    bars = [[] for _ in chart]
    for t, name, v in output["drums"]:
        bars[int(t//16)].append((t % 16, name, v))
    sung = [[] for _ in chart]
    roles = getattr(output["counter"], "roles", {})
    if roles and mode not in ("written", "off", "straight", "sparse"):
        for t, d, m, _ in output["counter"]:
            if roles.get((t, m)) in ("lead", "cut", "reply"):
                for i in range(int(t//16), min(len(chart), int((t+d)//16)+1)):
                    sung[i].append((t-16*i, t+d-16*i))
    for i, (bar, _, _) in enumerate(chart):
        kit = continuity.hands(plan, bar, bars[i]) if connect else bars[i]
        kit = hi_hats.play(plan, mode, bar, kit, sung[i])
        bars[i] = drumcraft.hands(plan, bar, kit, sung[i])
    if roles:
        hi_hats.vocal_pickups(plan, mode, chart, bars, sung)
    hits = []
    for i, (bar, _, _) in enumerate(chart):
        kit = hi_hats.offbeats(plan, timing, bar, bars[i])
        kit = backbeat.orchestrate(plan, bar, kit)
        kit = backbeat.play(hand, bar, kit)
        hits.extend((i*16+t, name, v) for t, name, v in kit)
    output["drums"] = hits


@dataclass(frozen=True)
class HookKit:
    """The unedited performances needed to preview a pad without rewriting a song."""
    events: list
    chart: list
    rests: list | tuple
    players: dict | None

    def phrase(self, start, bars):
        return list(_drum_span(self.events, start, 16*bars))

    def play(self, edits):
        if not any(edits):
            return self.events
        hits = drums.edit_hooks(self.events, self.chart, edits, rests=self.rests, players=self.players)
        return _lay_out(hits, self.rests, self.players)


def _edit_hooks(plan, output, kit, tracks):
    """Keep the drummer's other sections and re-lock bass only where kicks moved."""
    edits = plan["rhythm"]["hook_edits"]
    chart = kit.chart
    output["drums"] = kit.play(edits)
    if "bass" in plan.get("edited_parts", ()) or not any("kick" in row for row in edits):
        return

    def kick_bars(events):
        bars = [{} for _ in chart]
        for t, voice, vel in events:
            if voice == "kick":
                # A kick roll has one bass attack, on the first stroke.
                bars[int(t//16)].setdefault(int(t % 16), vel)
        return bars

    old, new = kick_bars(kit.events), kick_bars(output["drums"])
    low = [[] for _ in chart]
    for note in output["bass"]:
        low[int(note[0]//16)].append(note)
    locked = dict(plan, rhythm=dict(plan["rhythm"], bass="lock"))
    for i, (bar, _, parts) in enumerate(chart):
        if bar.role == "Hook" and {"bass", "drums"} <= parts:
            row = edits[bar.i % len(edits)]
            if all(row.get(voice) == {} for voice in drums.VOICES):
                # A cleared bar is also a rest for a bassist who was
                # playing to a deliberately inaudible kick.
                low[i] = []
                continue
        if old[i].keys() == new[i].keys() or "bass" not in parts:
            continue
        src = bar.i % plan["loop_bars"]
        following = chart[(i+1) % len(chart)][0]
        degree = _harmony(plan, bar, src)
        dest = _harmony(plan, following, following.i % plan["loop_bars"])
        source = tracks["bass"][src]
        notes = rhythm.lock_bar(locked, bar, source, new[i], degree, dest)
        low[i] = _place(notes, i*16, bar.cut)
    output["bass"] = [note for group in low for note in group]


def exposed_player(plan, role, size, parts):
    """Can a newly isolated instrumental player carry an otherwise empty bar?"""
    if (role not in ("Verse", "Hook", "Bridge") or size < 4
            or parts not in ({"chords"}, {"melody"}, {"melody_soft"})
            or (plan.get("design") or {}).get("version") != 2
            or plan.get("density") == "original" or plan.get("take") == "Space" or voices.active(plan)
            or any(plan.get(k) for k in ("reference", "songbook", "sketch", "instrument_clip", "vocal_fit"))):
        return False
    player = "chords" if "chords" in parts else "melody"
    return bool(plan.get(player)) and player not in plan.get("edited_parts", ())


def masked_score(plan, sections, *, capture_kit=None):
    """Keep unedited performances intact when muting or adding a player.

    A bass rest must not cause the drummer to write a new pattern on the
    next refrain. Write the original guide once. Generate a second score
    only for actual entrances or newly exposed arrangements, then use
    those phrases in their own section. No audio is rendered here.
    """
    from . import engine
    design = dict(plan["design"])
    design.pop("player_edits", None)
    guide = dict(plan, design=design)
    original = engine.sections(guide)
    if len(original) != len(sections) or any(a[:3] != b[:3] for a, b in zip(original, sections)):
        return score(plan, sections, capture_kit=capture_kit)
    choices = {part: [] for part in engine.PARTS}
    edited = False
    for (_, _, _, before), (role, bars, _, after) in zip(original, sections):
        expose = after != before and exposed_player(plan, role, bars, after)
        for part, flags in choices.items():
            lane = {part, "melody_soft"} if part == "melody" else {part}
            was, now = lane & before, lane & after
            # 0 keeps the guide, 1 is a rest, 2 uses the new performance.
            decision = 0
            if was != now or expose and now:
                decision = 2 if now else 1
            elif (part == "chords" and now and "chords" not in plan.get("edited_parts", ())
                  and (after-before) & {"melody", "melody_soft", "counter"}):
                # Let the keys make room under the newly entered player.
                decision = 2
            flags.extend([decision]*bars)
            edited |= decision == 2
    changed_kit = any(choices["drums"])
    take, bars = score(guide, original, capture_kit=None if changed_kit else capture_kit)
    if edited or (changed_kit and capture_kit):
        other, _ = score(plan, sections, capture_kit=capture_kit if changed_kit else None)
    else:
        other = {}
    for part, flags in choices.items():
        if not any(flags):
            continue
        current = take[part]
        alternate = other.get(part, ())
        if part == "drums":
            # A few hats and kicks lead the beat by milliseconds. Use the
            # same cell clock as the drum editor for the mask boundary.
            events = []
            for mode, source in ((0, current), (2, alternate)):
                for t, key, volume in source:
                    i = min(bars-1, drums._slot(t, key)[0])
                    if flags[i] == mode:
                        if t < 16*i and i > 0 and flags[i-1] == 1:
                            t = 16*i
                        events.append((t, key, volume))
            current[:] = sorted(events, key=lambda n: n[0])
            continue
        sources = ((0, current), (2, alternate))
        for name in ("roles", "fingers"):
            if hasattr(current, name):
                values = {k: v for mode, source in sources for k, v in getattr(source, name, {}).items()
                          if flags[int(k[0]//16)] == mode}
                setattr(current, name, values)
        if hasattr(current, "solos"):
            current.solos = {i for mode, source in sources for i in getattr(source, "solos", ())
                             if flags[i] == mode}
        current[:] = sorted((n for mode, source in sources for n in source
                             if flags[int(n[0]//16)] == mode), key=lambda n: n[0])
    return take, bars


def score(plan, sections, *, capture_kit=None, through_bar=None):
    """Arrange from immutable source bars. No global RNG or new notes on each replay."""
    from . import bass_register, bridge_theme, continuity, ending, hook_comp, pre_hook, production_mix, registers, studio_depth, verse_theme
    from . import phrase_development, phrase_direction, pocket_mix, vocal_backing
    from . import boom_pocket, country_phrasing, expression, key_answers, mandolin, song_bed, song_lead, song_pocket
    from . import director_score
    decisions = director_score.cues(plan, sections)
    focused = song_lead.active(plan)
    bed = focused and song_bed.active(plan)
    shifts = plan.get("octaves", {})
    if shifts:
        plan = T.set_octaves(plan, {})
    count = plan["loop_bars"]
    booked = bool(plan.get("songbook") and "melody" not in plan.get("edited_parts", ()))
    if booked:
        from . import songbook
        # Preserve chromatic notes and ties like a written piano-roll part.
        # The user's edits supersede this temporary protection on later plays.
        plan = dict(plan, edited_parts=[*plan.get("edited_parts", ()), "melody"])
    # A committed grid can contain the original snare lag and roll timing.
    # Don't quantize that performance a second time on its way to playback.
    written_kit = ("drums" in plan.get("edited_parts", ()) and (plan.get("design") or {}).get("version") == 2)
    written = (set(plan.get("edited_parts", ())) if (plan.get("design") or {}).get("piano_roll") == 1
               else set())
    night = after_hours.active(song_pocket.drummer(plan) if focused else plan)
    finger_bass = night and after_hours.finger_bass(plan)
    switching = beat_switch.phrased(plan)
    tracks = {p: _split(plan.get(p) or [], count, exact=written_kit and p.startswith("drum_events"),
                        downbeats=(night or switching) and p.startswith("drum_events")) for p in
              ("melody","counter","chords","bass","bass_verse","drum_events","drum_events_verse")}
    pcs = phrases.harmony(plan["chords"],count)
    if singing.modern(plan) and continuity.connected_voice(plan) and plan.get("counter"):
        tracks["counter"] = _split(continuity.topline(plan, pcs), count)
    scale = phrases.pitches(plan["root"],plan["scale"])
    breaks = studio_depth.breaks(plan, sections)
    visits = Counter()
    hooks = sum(s[0]=="Hook" for s in sections)
    output = {k: [] for k in ("melody","counter","drums","bass","chords")}
    for part in ("melody","counter","chords"):
        if guitar.active(plan,part):
            output[part] = guitar.Notes()
    if singing.modern(plan):
        output["counter"] = singing.Score()
    guitarist = guitar.soloist(plan)
    bridge = any(sec[0]=="Bridge" for sec in sections)
    gestures = hook_comp.answers(plan, sections)
    leave_space = singing.modern(plan) and interplay.space_take(plan)
    frets = None
    offset = 0
    previous = None
    chart = []
    keep_colors = ((plan.get("design") or {}).get("harmony_performance") == 1
                   and "chords" not in plan.get("edited_parts", ())
                   and not (plan.get("reference") or plan.get("sketch") or plan.get("instrument_clip")))
    reduced = (plan.get("design") or {}).get("reduced_band") == 1 and not plan.get("custom_sections")
    local = bool((plan.get("design") or {}).get("section_parts")) and not plan.get("custom_sections")
    exposed = (plan.get("design") or {}).get("exposed_sections", ()) if plan.get("custom_sections") else ()
    solo_melody = set()
    # A hidden guide should not determine the drummer's pickups or gaps.
    omitted = plan["design"].get("omit_parts", ()) if reduced else ()
    band = dict(plan, melody=[]) if "melody" in omitted else plan
    # Writing the bass in the piano roll transfers that part to the player.
    # The drummer still hears the original cues and keeps the same beat.
    guide_band = song_pocket.drummer(band) if focused else band
    written_low = guide_band is not band
    band = guide_band
    qualities = plan.get("chord_qualities") or ["auto"]
    last_chord = None
    lead_bass = focused and bass_register.active(plan)
    bass_destinations = [] if (sub_bass.low(plan) and not written_kit or lead_bass) else None
    for index,(role,size,energy,parts) in enumerate(sections):
        if through_bar is not None and len(chart) >= through_bar:
            break
        visit = visits[role]
        mask = plan["design"].get("player_edits", {}).get(f"{role}/{visit}") if focused else None
        unaccompanied = bool(index in exposed or mask) and exposed_player(plan, role, size, parts)
        added_reply = bool(mask and "counter" in mask[0] or plan.get("custom_sections") and role != "Hook")
        next_hook = index+1 < len(sections) and sections[index+1][0]=="Hook"
        visits[role] += 1
        rest = breaks[index]
        # The ranking pass only needs a prefix. Complete each four-bar
        # phrase, keeping the real section size, following chord, visits,
        # breaks and final-hook flags. No synthetic ending at the cutoff.
        bars = size
        if through_bar is not None:
            bars = min(size, 4*((through_bar-len(chart)+3)//4))
        for i in range(bars):
            # A held note drawn through a bar line lasts up to the next
            # section boundary or the requested break before a hook.
            remaining = max(0, (size-i)*16-rest)
            cut = min(16, remaining)
            bar = Bar(role,visit,i,size,role=="Hook" and visit==hooks-1 and hooks>1,next_hook,energy,cut,
                      has_chords="chords" in parts, absolute=len(chart))
            src = (i+(4 if role=="Loop B" else 0)) % count
            degree = _harmony(plan,bar,src)
            bar = replace(bar, root_pc=T.degree_pitch(plan["root"], plan["scale"], degree) % 12)
            changed = degree != plan["progression"][src%len(plan["progression"])]
            chord = tracks["chords"][src]
            keys = sorted({n[2] for n in chord})
            if changed and chord:
                keys = _voicing(plan,degree,chord,previous)
            previous = keys
            target = {k%12 for k in keys} or pcs[src] or set(T.scale_notes(plan["root"],plan["scale"]))
            if keep_colors and "chords" in parts and keys and cut:
                quality = _substitution(plan, degree) if changed else qualities[src % len(qualities)]
                guides = chord_palette.guide_tones(plan, degree, quality, last_chord)
                if guides:
                    bar = replace(bar, guides=tuple(pc for pc in guides if pc in target))
                last_chord = (degree, quality) if cut == 16 else None
            else:
                last_chord = None
            chart.append((bar, target, parts))
            if unaccompanied and "chords" not in parts and cut >= 8:
                solo_melody.add(bar.absolute)
            if "chords" in parts:
                if guitar.accompany(plan) and keys:
                    gesture = None if bed else gestures.get(len(chart)-1)
                    if gesture and guitar.feature_bar(plan, bar, guitarist, bridge):
                        gesture = None
                    notes,frets = fretboard.accompany(plan,bar,degree,keys,frets, gesture=gesture)
                    fingers = fretboard.strings(frets)
                    track = output["chords"]
                    for note in _place(notes,offset,cut):
                        track.append(note)
                        track.fingers[note[0],note[2]] = fingers.get(note[2],note[2])
                else:
                    strokes = _comp(plan,bar,chord,keys,changed,degree)
                    if bar.guides and country.enabled(plan):
                        strokes = chord_palette.piano_guides(strokes, bar, bar.root_pc)
                    if (not strokes and (reduced or local or (unaccompanied and cut >= 8))
                            and not parts & {"drums", "bass"} and keys
                            and "chords" not in plan.get("edited_parts", ())):
                        # A normal verse can drop the keys for a bar while
                        # the drums play. A solo piano carries that bar.
                        strokes = [(0, min(12., cut), m, 62) for m in songcraft.held_voicing(plan, keys)]
                    output["chords"].extend(_place(strokes, offset, remaining if "chords" in written else cut))
            verse = energy < .9 and "drums" in parts
            suffix = "_verse" if verse else ""
            hits = tracks["drum_events"+suffix][src]
            bass = tracks["bass"+suffix][src]
            if plan.get("rhythm"):
                # Resolve pickups against the actual next harmony, even across
                # an arrangement edit, a bridge, a shortened verse or a loop seam.
                if bar.last:
                    dest_index = (index+1) % len(sections)
                    dest_role, dest_size, dest_energy, dest_parts = sections[dest_index]
                    leads_to_hook = dest_index+1 < len(sections) and sections[dest_index+1][0] == "Hook"
                    dest_bar = Bar(dest_role,visits[dest_role],0,dest_size,False,leads_to_hook,dest_energy,16,
                                   has_chords="chords" in dest_parts, absolute=len(chart) if dest_index else 0)
                    dest_src = (4 if dest_role=="Loop B" else 0)%count
                else:
                    dest_role = role
                    dest_bar = Bar(role,visit,i+1,size,bar.final_hook,next_hook,energy,16,
                                   has_chords=bar.has_chords, absolute=len(chart))
                    dest_src = (src+1)%count
                dest = _harmony(plan,dest_bar,dest_src)
                if bass_destinations is not None:
                    bass_destinations.append(dest)
                # A drumless take still has a pulse. Give the bassist the
                # genre's normal cues and remove the kit from the score.
                guide = (("drums" in omitted or local and "drums" not in parts and role in ("Hook", "Verse"))
                         and "bass" in parts and not written_kit)
                # A cleared piano-roll bar must not cancel the drummer's cues.
                # The virtual root is used only to count the band in. Whatever
                # the player drew (including silence) replaces it below.
                cue = [(0, 8., 36 + bar.root_pc, 90, None)] if written_low and not bass else bass
                kit,low = rhythm.play(band,bar,hits,cue,degree,dest,guide or "drums" in parts,"bass" in parts,dest_role)
                if (guide and not low and parts == {"bass"} and bass and "bass" not in written):
                    # A returning verse drops the kick for a bar. An exposed
                    # bassist can still mark the change on the downbeat.
                    _, low = rhythm.play(band,bar,hits,bass,degree,dest,False,True,dest_role)
                if not ((reduced or local) and "chords" not in parts and ("drums" not in parts or role == "Intro")):
                    kit,low = rap.thin_rhythm(band,bar,kit,low)
                if "chords" in parts and len(low) > 1:
                    low = songcraft.bass_approach(plan, low, target, dest)
                kit = balance.hands(band, bar, kit)
                if night:
                    kit = after_hours.hands(plan, bar, kit)
                    if finger_bass:
                        low = after_hours.finger_line(plan, bar, low, target, dest, kit)
                elif plan["style"] == "rnb" and songcraft.active(plan):
                    low = after_hours.full_line(plan, bar, low, target)
                if switching:
                    low = beat_switch.releases(plan, bar, low)
                kit = production_mix.hands(band, bar, kit)
                if written_low:
                    low = list(bass) if "bass" in parts else []
                if guide:
                    kit = []
            else:
                kit, low = _rhythm(plan,bar,hits,bass,degree,changed,"drums" in parts,"bass" in parts)
            if plan.get("vocal_fit"):
                kit, low = vocal_backing.rhythm(plan, bar, kit, low)
            output["drums"].extend((offset+s,v,vol) for s,v,vol in kit)
            output["bass"].extend(_place(low, offset, remaining if "bass" in written else cut))
            lead = []
            handover = []
            feature = (guitarist in parts and guitar.feature_bar(plan,bar,guitarist,bridge))
            # On a sparse sung take, let the artist answer the opening pair
            # for one full bar. Bring the complete refrain back at the end.
            if (leave_space and not feature and not bar.final_hook and i == 2
                    and role in ("Loop", "Loop A", "Hook") and "counter" in parts):
                offset += 16
                continue
            if feature:
                track = output[guitarist]
                track.solos.add(offset//16)
                solo = guitar.solo_line(plan,bar,target,track[-1][2] if track else None)
            if parts & {"melody","melody_soft"}:
                if booked:
                    lead = songbook.line(plan, bar, tracks["melody"][src], target)
                elif focused and not feature and "melody" not in plan.get("edited_parts", ()):
                    played = output["melody"]
                    previous_lead = played[-1][2] if played and played[-1][0] >= offset-16 else None
                    lead = song_lead.line(plan, bar, tracks["melody"][src], target, parts, changed,
                                          sung=voices.active(plan), previous=previous_lead)
                    if (not voices.active(plan) and song_lead.trade(plan, bar, lead, parts)
                            and not director_score.lead_finishes(plan, bar, parts, decisions)):
                        handover, lead = song_lead.handover(plan, lead), []
                else:
                    lead = _line(plan,bar,tracks["melody"][src],scale,target,"melody")
                if (not focused and role=="Intro" and rap.automatic(plan) and not rap.steady(plan) and plan["rap"].get("intro") in ("staged","quick")
                        and "melody" not in plan.get("edited_parts",())):
                    strength=.88 if size==1 or i>=4 else .67
                    lead=[(s,d,m,_velocity(v,strength)) for s,d,m,v in tracks["melody"][src]]
                if not booked and "melody" in written and "melody_soft" in parts and "melody" not in parts:
                    # Quote the actual performance in a vocal gap without
                    # inventing pitches when the user changes the chords.
                    lead = [(s,d,m,_velocity(v,.77)) for s,d,m,v in lead] if i%4 >= 2 else []
                elif (not (booked or focused) and "melody_soft" in parts and role not in ("Pre-Hook","Verse")
                      and not reinterpret.active(plan)):
                    lead = [(s,d,m,_velocity(v,.7)) for s,d,m,v in lead] if i%4>=2 else []
                if feature and guitarist=="melody":
                    lead = solo
                elif feature and "melody" not in plan.get("edited_parts",()):
                    lead = []
                limit = remaining if "melody" in written else cut
                if (plan.get("sketch") or {}).get("instrument") and ("melody" in plan.get("edited_parts",()) or reinterpret.active(plan)):
                    # Respect a held note across a bar line, up to the section
                    # boundary or its pre-hook drum break.
                    limit = remaining
                output["melody"].extend(_place(lead,offset,limit))
            if "counter" in parts:
                notes = tracks["counter"][src]
                limit = remaining if "counter" in written else cut
                if voices.active(plan):
                    if singing.modern(plan):
                        previous_voice = None
                        if (role == "Verse" and i and output["counter"]
                                and (plan.get("design") or {}).get("phrase_rhythm") == 1):
                            # The same country singer continues across a bar
                            # line, but starts fresh after a full bar's rest.
                            t, _, m, _ = output["counter"][-1]
                            if t >= offset-16 and output["counter"].roles.get((t, m)) == "lead":
                                previous_voice = m
                        vocal = singing.arrange(plan, bar, notes, target, lead, previous=previous_voice)
                        vocal = country_phrasing.cadence(plan, bar, notes, target, vocal, feature)
                        if flow.slot(bar) or role not in songcraft.CHORUS:
                            vocal = songcraft.vocal_approach(plan, vocal, target, degree)
                        if (plan.get("design") or {}).get("night_resolution") == 1:
                            from . import night_phrasing
                            vocal = night_phrasing.arrange(plan, bar, target, degree, lead, vocal, feature)
                        else:
                            vocal = songcraft.behind_solo(plan, vocal, target, lead, feature, degree=degree)
                        output["counter"].place(vocal, offset, limit)
                    else:
                        vocal = voices.sing(plan,bar,notes,target,lead)
                        output["counter"].extend(_place(vocal,offset,cut))
                    offset += 16
                    continue
                if ("counter" in plan.get("edited_parts", ())
                        and (plan.get("design") or {}).get("version") == 2):
                    # The piano roll can deliberately harmonize with a held lead.
                    # Older files retain their original automatic gap trimming.
                    output["counter"].extend(_place(notes, offset, limit))
                    offset += 16
                    continue
                if focused and not feature:
                    replies = handover or song_lead.reply(plan, bar, notes, target, parts, changed, lead,
                                                           requested=added_reply)
                    output["counter"].extend(_place(replies, offset, cut))
                    offset += 16
                    continue
                if role in ("Bridge","Pre-Hook") and "counter" not in plan.get("edited_parts", ()):
                    notes = tracks["melody"][src] if any(plan.get("counter", ())) else []
                replies = _line(plan,bar,notes,scale,target,"counter")
                if (plan.get("treatment") and role in ("Hook","Loop","Loop A","Loop B")
                        and "counter" not in plan.get("edited_parts",())):
                    replies = replies[-1:] if i%2 else []
                if role in ("Bridge","Pre-Hook") and lead:
                    replies = [(12,2.9,phrases.nearest(notes[0][2],target),74)] if notes else []
                if (role == "Hook" and i==4 and not bar.final_hook and plan.get("counter")
                        and "counter" not in plan.get("edited_parts", ())):
                    replies = [(12,1.7,phrases.nearest(73,target),82),
                               (14,1.6,phrases.nearest(68,target),76)]
                if feature and guitarist=="counter":
                    replies = solo
                elif (role=="Hook" and visit==1 and i>=size//2 and rap.automatic(plan)
                      and not plan["rap"].get("low_break") and "counter" not in plan.get("edited_parts",())):
                    replies = []
                elif feature and "counter" not in plan.get("edited_parts",()):
                    replies = [(13,1.6,phrases.nearest(62,target),65)] if i%2 else []
                if rap.steady(plan) and "counter" not in plan.get("edited_parts",()) and guitarist!="counter":
                    if feature:
                        replies = []
                    elif role=="Hook" and lead and plan.get("counter"):
                        # Wait for the right-hand line to finish. Let the
                        # answer grow from one soft pickup into a pair.
                        replies = []
                        if i%4==3 or (bar.final_hook and i%2):
                            center = 55 if plan["sounds"]["counter"]=="live:cello" else 75
                            reply = phrases.nearest(center,target)
                            if bar.final_hook and i%4==3 and not bar.last:
                                replies = [(12,1.8,phrases.nearest(center-4,target),66),(14,1.85,reply,71)]
                            else:
                                replies = [(12,3.5,reply,69)]
                if ((plan.get("sketch") or {}).get("follow") and role=="Verse" and not lead
                        and i%4==1 and not feature and "counter" not in plan.get("edited_parts",())):
                    trailing=tracks["melody"][src]
                    if trailing:
                        center=phrases.nearest(70,target)
                        entry=min(10,max(4,round(trailing[1][0]) if len(trailing)>1 else 6))
                        replies=[(entry,3.1,center,74),(entry+4,1.65,phrases.nearest(center-4,target),67)]
                if (country.enabled(plan) and not feature and "counter" not in plan.get("edited_parts",())
                        and role in ("Verse","Hook","Pre-Hook","Loop B")):
                    replies = country.answer(plan,bar,target,lead)
                if (balance.active(plan) and (plan.get("sketch") or {}).get("follow")
                        and not feature and not lead and plan.get("counter") and plan.get("melody")
                        and "counter" not in plan.get("edited_parts", ()) and not plan.get("reference")
                        and (role in ("Bridge", "Pre-Hook") or role == "Verse" and i%4==1)):
                    replies = reinterpret.response(plan,bar,target)
                for t,d,m,v in replies:
                    if any(s<=t<s+ln for s,ln,*_ in lead):
                        continue
                    stop = min([s for s,*_ in lead if s>t]+[cut])
                    if stop-t >= .5:
                        if changed and not (feature and guitarist=="counter"):
                            m = phrases.nearest(m,target,24,108)
                        output["counter"].append((offset+t,min(d,stop-t),m,v))
            offset += 16
    if singing.modern(plan) and plan["vocal_hook"]["mode"] in ("refrain", "duet"):
        singing.refrain.leave_space(plan, output)
    sub_bass.requested_slides(plan, output["bass"], chart)
    sub_bass.phrase(plan, output["bass"], chart)
    sub_bass.connect(plan, output["bass"], chart)
    pocket_mix.releases(plan, output["bass"], output["drums"], chart)
    _finish_hands(band if written_low else plan, output, chart)
    if focused:
        song_pocket.arrange(plan, output, chart)
        if plan["design"].get("session_groove") == 1:
            from . import session_groove
            session_groove.arrange(plan, output, chart)
    if decisions and through_bar is not None:
        # Shortlist comparisons write only the bars through the next phrase.
        # Match their chart so the drummer and bassist play the same part
        # heard in the full performance.
        decisions = decisions[:len(chart)]
    if decisions and not written_kit:
        director_score.kit(plan, output, chart, decisions)
    if not written_kit and director_score.read(plan).get("drum_brief"):
        from . import director_requests
        director_requests.play(plan, output, chart, decisions)
    if local and not written_kit:
        _featured_drums(plan, sections, chart, output)
    if decisions and not written_kit and director_score.read(plan).get("releases"):
        from . import director_releases
        director_releases.kit(plan, output["drums"])
    if not written_kit and not plan.get("custom_sections") and (off := (plan.get("design") or {}).get("omit_hits")):
        output["drums"] = [hit for hit in output["drums"] if hit[1] not in off]
    edited_hooks = (plan.get("rhythm") or {}).get("hook_edits") and not written_kit
    players = {} if local and (written_kit or edited_hooks or capture_kit) else None
    rests = kit_rests(plan, sections, players=players) if local else ()
    output["drums"] = _lay_out(output["drums"], rests, players if written_kit else None)
    output["drums"] = boom_pocket.hands(plan, output["drums"])
    if edited_hooks or capture_kit:
        # Compare like with like on every visit to the sequencer. Apply
        # touch to the generated kit before replacing individual cells,
        # so the other strokes keep their accents through edits and undo.
        touch = edited_hooks and plan["rhythm"].get("hook_touch") == 1
        if touch:
            expression.perform(plan, {"drums": output["drums"]}, chart, before_edits=True)
        kit = HookKit(output["drums"], chart, rests, players)
        if edited_hooks:
            _edit_hooks(plan, output, kit, tracks)
        if capture_kit:
            if edited_hooks and not touch and kit.events is not output["drums"]:
                # Older projects apply expression after row edits. Match
                # that performance on the editor's separate original too.
                expression.perform(plan, {"drums": kit.events}, chart)
            capture_kit(kit)
    if focused:
        # One written phrase owns the foreground. Retain deliberate opt-ins
        # and expression without re-composing it after the rhythm is set.
        registers.lead(plan, output, chart)
        song_lead.resolve_pickups(plan, output["melody"], chart)
        registers.replies(plan, output)
        # A manual accompaniment may change inversion. Write the bridge
        # first so that the keyboard makes room for the featured player
        # without rewriting it when the voicing switch is toggled.
        fixed_bridge = plan["design"].get("period") == 1 and not bed
        if fixed_bridge:
            bridge_theme.arrange(plan, output, chart)
        # Preserve the user's explicit rhythm and the open-voicing control
        # when the chord pattern is written. The phrase owns its own replies.
        interplay.arrange(plan, output, chart, voices.active(plan), replies=False, voicing=not bed)
        if not bed:
            hook_comp.play_keys(plan, output, chart, gestures)
            key_answers.arrange(plan, output, chart)
        overdub = hook_harmony.write(plan, output, chart)
        # Each featured passage has one owner. These options quote the
        # actual hook in otherwise exposed bars without rewriting the loop.
        if not fixed_bridge:
            bridge_theme.arrange(plan, output, chart)
        pre_hook.arrange(plan, output, chart)
        ending.arrange(plan, output, chart)
        if overdub:
            output["counter"].extend(overdub)
            output["counter"].sort(key=lambda n: n[0])
        if voices.active(plan):
            songcraft.vocal_replies(plan, output, chart)
        songcraft.open_hook(plan, output, chart)
    else:
        expression.shape(plan, output, chart)
        songcraft.arrange(plan, output, chart)
        interplay.arrange(plan, output, chart, voices.active(plan))
        lifted = continuity.arrange(plan, output, chart)
        songcraft.vocal_replies(plan, output, chart)
        motif.arrange(plan, output, chart)
        # Write the answer before placing it on the instrument. A player
        # reaching for the next octave must not change the harmonic destination.
        phrase_development.hooks(plan, output, chart)
        registers.lead(plan, output, chart)
        verse_theme.arrange(plan, output, chart)
        phrase_direction.arrange(plan, output, chart)
        registers.replies(plan, output)
        # Choose the final harmony from the original player handover. A new
        # bridge should not revoice the hook, or vice versa.
        overdub = hook_harmony.write(plan, output, chart)
        # Keep the last note of the preceding phrase in its original octave.
        # The bridge player connects from that note in its own register.
        bridge_theme.arrange(plan, output, chart)
        pre_hook.arrange(plan, output, chart)
        ending.arrange(plan, output, chart)
        continuity.finish_bows(output, lifted)
        phrase_development.verses(plan, output, chart)
        hook_comp.play_keys(plan, output, chart, gestures)
        key_answers.arrange(plan, output, chart)
        songcraft.accompaniment(plan, output, chart)
        if overdub:
            output["counter"].extend(overdub)
            output["counter"].sort(key=lambda n: n[0])
        songcraft.open_hook(plan, output, chart)
    if (reduced and "chords" in omitted) or local:
        songcraft.exposed_line(plan, output, chart)
    elif solo_melody:
        # Keep absolute bar numbers and the actual harmony. Other rows,
        # including deliberately silent ones, remain outside this pass.
        solo_melody.difference_update(getattr(output["melody"], "solos", ()))
        solo_chart = [(bar, chord, parts if bar.absolute in solo_melody else set())
                      for bar, chord, parts in chart]
        songcraft.exposed_line(plan, output, solo_chart)
    mandolin.arrange(plan, output, chart)
    expression.perform(plan, output, chart)
    if plan.get("vocal_fit"):
        vocal_backing.arrange(plan, output, chart)
    if plan.get("humanize", .2) <= 0 and songcraft.active(plan, "studio_depth"):
        # With Humanize off the written gates are the final gates. Bound
        # them on the swung clock here so the editor, MIDI and sampler
        # share the same notes without running a player timing pass.
        from . import performance
        sw = drums.swing_for(plan)
        for part in ("melody", "counter", "chords"):
            if part in plan.get("edited_parts", ()) or part == "counter" and singing.modern(plan):
                continue
            notes = output[part]
            if notes:
                notes[:] = performance._releases(plan, part, notes, notes, sw, form=sections)
    registers.keyboards(plan, output, chart)
    if decisions and director_score.read(plan).get("bottom"):
        from . import director_bottom
        director_bottom.perform(plan, output["bass"], output["drums"], chart, decisions)
    output["bass"] = sub_bass.place(plan, output["bass"], bass_destinations)
    if lead_bass:
        output["bass"] = bass_register.place(plan, output["bass"], chart, bass_destinations)
    if bed:
        song_bed.arrange(plan, output, chart, gestures=gestures)
    if lead_bass:
        output["bass"] = bass_register.connect(plan, output["bass"], chart, output)
    if decisions:
        director_score.players(plan, output, chart, decisions)
    if shifts.get("bass") and "bass" not in plan.get("edited_parts", ()):
        output["bass"] = T.transpose_bass(output["bass"], shifts["bass"])
    for part in ("chords", "melody", "counter"):
        if not shifts.get(part) or part in plan.get("edited_parts", ()):
            continue
        track = output[part]
        shift = 12*shifts[part]
        track[:] = [(t, d, T.in_register(m+shift), v) for t, d, m, v in track]
        for name in ("roles", "fingers"):
            if hasattr(track, name):
                mapping = getattr(track, name)
                setattr(track, name, {(t, T.in_register(m+shift)): value for (t, m), value in mapping.items()})
    if plan["design"].get("country_groove") == 1:
        from . import country_player
        country_player.mark_electric(plan, output["melody"], chart)
    if plan["design"].get("voice_leading") == 1:
        from . import pedal_steel
        pedal_steel.mark_chords(plan, output, chart)
    if decisions and director_score.read(plan).get("reprise"):
        from . import director_variation
        director_variation.reprise(plan, output, chart, plan["director"]["reprise"])
    if decisions and director_score.read(plan).get("releases"):
        from . import director_releases
        director_releases.players(plan, output)
    if decisions and director_score.read(plan).get("handoffs"):
        from . import director_handoff
        director_handoff.play(plan, output, chart)
    return output, offset//16
