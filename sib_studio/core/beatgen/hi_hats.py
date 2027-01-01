"""Phrase the hi-hat on the shared score, before applying the user's hook grid."""
from __future__ import annotations

import re

from . import balance, country_trap, flow, interplay


STYLES = {
    "auto": ("Auto", "Answer the kick with brief skips or rolls. Leave room for the singer."),
    "written": ("Original", "Use the hat pattern played by the original drummer."),
    "sparse": ("Sparse", "Keep the strongest regular stroke in each beat and leave the rest open."),
    "eighths": ("Steady eighths", "Alternate strong and soft eighth notes while the drummer is playing."),
    "sixteenths": ("Double time", "Play softer sixteenths between the eighth notes. Keep the snare and tempo in place."),
    "straight": ("No rolls", "Keep the groove and remove rapid hat subdivisions."),
    "triplets": ("Triplet rolls", "Play three strokes across an eighth note, straight even under swing."),
    "fast": ("Fast rolls", "Short runs of 32nd notes. At high swing or tempo, use triplets if the hits get too close."),
    "off": ("Off", "Mute the drummer’s open, closed and pedal hats. Keep the rest of the kit."),
}
PITCHES = {
    "flat": ("Unchanged", "Keep the kit’s tuning on every stroke."),
    "down": ("Falling", "Lower each stroke of a triplet or fast roll. Single hits and open hats stay in tune."),
    "up": ("Rising", "Start the roll low and climb back to the kit’s normal pitch on the accent."),
}
TIMINGS = {
    "auto": ("Follow groove", "Shape the offbeats in pairs of bars. Humanize controls the timing and accents."),
    "tight": ("On the grid", "Set single closed-hat offbeats exactly on the swung grid."),
    "behind": ("Behind the beat", "Let the offbeats trail the kick slightly for a more relaxed feel."),
    "ahead": ("Ahead of the beat", "Lean into the next beat without speeding up the song."),
    "written": ("Original timing", "Keep the drummer’s original hat timing and accents."),
}
_HATS = ("hat", "openhat")
_NAMES = r"(?:hi(?:gh)?[ -]?)?hats?"
_NEGATIVE = r"\b(?:no|without|avoid|skip|remove|leave out|mute) (?:any |the )?"
_PITCH = r"(?:pitch(?:ed)? (?:up|down)|pitched|downward|falling|descending|rising|ascending|upward)"
_SPEED = r"(?:fast|triplet|rolling|rapid|32nd)"
_TUNED = re.compile(rf"\b({_PITCH}) (?:{_SPEED} )?{_NAMES}\b"
                    rf"|\b{_NAMES}(?: rolls?)? (?:that |with )?({_PITCH})\b", re.I)
_NO_TUNING = re.compile(rf"{_NEGATIVE}(?:{_SPEED} )?$")
_DIRECTIONS = (
    ("sparse", r"sparse|minimal|spaced[ -]out|light"),
    ("sixteenths", r"double[ -]?time|(?:sixteenth|16th)(?:[ -]notes?|s)?"),
    ("eighths", r"steady|straight|(?:eighth|8th)(?:[ -]notes?|s)?"),
    ("triplets", r"triplets?|triplet rolls?"),
    ("fast", r"rolling|fast|rapid|stuttering|32nd(?:[ -]notes?|s)?"),
    ("written", r"classic|original"),
)


def _phrasing(pattern):
    return re.compile(rf"\b(?:(?:{pattern}) {_NAMES}|{_NAMES} (?:with |in )?(?:{pattern}))\b", re.I)


_PATTERNS = [(mode, _phrasing(pattern)) for mode, pattern in _DIRECTIONS]
_LOCAL = _phrasing("|".join(p for _, p in _DIRECTIONS) + "|hard|aggressive")
_TIMING_CUES = {
    "behind": _phrasing(r"late|laid[ -]back|dragging|(?:slightly |just )?behind (?:the )?beat"),
    "ahead": _phrasing(r"early|pushed|(?:slightly |just )?ahead of (?:the )?beat"),
    "tight": _phrasing(r"tight|quantized|on (?:the )?grid"),
}


def timing_text(text):
    """In 'hats behind the beat', beat describes placement, not song length."""
    text = text or ""
    for cue in _TIMING_CUES.values():
        text = cue.sub("hats", text)
    return text


def style_text(text):
    """Keep 'double time hats' local to the cymbals, even in a half-time song."""
    return _LOCAL.sub(" ", _TUNED.sub("hats", timing_text(text)))


def timing_request(text):
    for mode, cue in _TIMING_CUES.items():
        for match in cue.finditer(text or ""):
            if not re.search(_NEGATIVE + r"$", text[:match.start()], re.I):
                return mode


def pitch_request(text):
    text = " ".join((text or "").lower().split())
    for match in _TUNED.finditer(text):
        if not _NO_TUNING.search(text[:match.start()]):
            word = match[1] or match[2]
            return "up" if word in ("rising", "ascending", "upward") or word.endswith(" up") else "down"


def request(text):
    text = " ".join((text or "").lower().split())
    pitch = pitch_request(text)
    text = _TUNED.sub(lambda m: m[0].replace(m[1] or m[2], "").strip(), text)
    if (re.search(_NEGATIVE+rf"(?:{_NAMES} )?(?:fast |triplet )?rolls?\b", text)
            or re.search(_NEGATIVE+rf"(?:{_SPEED}|double[ -]?time) {_NAMES}\b", text)):
        return "straight"
    if re.search(_NEGATIVE+_NAMES+r"\b", text) or re.search(rf"\b{_NAMES} off\b", text):
        return "off"
    for mode, pattern in _PATTERNS:
        if pattern.search(text):
            return mode
    if re.search(r"\btriplet (?:hat )?rolls?\b", text):
        return "triplets"
    if pitch or re.search(rf"\b{_NAMES} rolls?\b", text):
        return "fast"


def available(plan):
    return ((plan.get("style") in ("trap", "melodic_trap", "rnb") and interplay.supported(plan)
             or country_trap.active(plan))
            and (plan.get("design") or {}).get("version") == 2
            and (plan.get("rhythm") or {}).get("groove_version") == 2
            and plan.get("sounds", {}).get("drums") != "kit:ref"
            and "drums" not in plan.get("edited_parts", ())
            and "drums" not in plan["design"].get("omit_parts", ())
            and not plan.get("instrument_clip"))


def style(plan):
    mode = (plan.get("design") or {}).get("hat_style")
    return mode if mode in STYLES and available(plan) and plan.get("density") != "original" else "written"


def change(plan, mode):
    if mode not in STYLES or not available(plan) or plan.get("density") == "original":
        raise ValueError("Choose a generated trap or R&B drum part.")
    return dict(plan, design=dict(plan["design"], hat_style=mode))


def can_time(plan):
    return available(plan) and plan.get("density") != "original" and style(plan) != "off"


def timing(plan):
    mode = (plan.get("design") or {}).get("hat_timing")
    return mode if mode in TIMINGS and can_time(plan) else "written"


def performed_timing(plan, pattern):
    mode = timing(plan)
    # A request for straight eighths or sixteenths keeps its pulse. A
    # separate, explicit timing choice can still push or relax those strokes.
    if mode == "auto" and (pattern in ("straight", "eighths", "sixteenths")
                           or plan["rhythm"]["fills"] == "off"):
        return "written"
    return mode


def change_timing(plan, mode):
    if mode not in TIMINGS or not can_time(plan):
        raise ValueError("Choose a generated hi-hat pattern first.")
    design = dict(plan["design"])
    if mode == "written":
        design.pop("hat_timing", None)
    else:
        design["hat_timing"] = mode
    return dict(plan, design=design)


# Milliseconds at full Humanize. The first bar sets up a pickup and the
# second answers it on the other side of the backbeat. The downbeats stay put.
_FEEL = {
    "float": ((15, 7, 18, 5), (8, 16, 6, 12)),
    "late": ((8, 16, 4, 12), (15, 5, 12, 3)),
    "swing": ((21, 9, 15, 5), (12, 19, 6, 14)),
    "push": ((-5, -11, 3, -7), (-9, 2, -6, -12)),
}


def offbeats(plan, mode, bar, kit):
    """Perform single closed eighths after all rolls, before sequencer edits."""
    if mode == "written" or not kit or bar.role not in ("Hook", "Verse", "Loop", "Loop A", "Loop B"):
        return kit
    from . import songcraft
    amount = plan["humanize"]
    if mode == "auto" and amount <= 0:
        return kit
    seed = plan["rhythm"]["seed"]
    side = (seed//23 + bar.i + bar.visit) % 2
    profile = songcraft.profile(plan)
    phrase = _FEEL.get(profile, _FEEL["float"])[side]
    accent = (seed//11 + bar.phrase + bar.visit + 2*side) % 4
    kicks = {round(t) for t,k,_ in kit if k == "kick"}
    hands = [t for t,k,_ in kit if k in balance.CYMBALS + balance.BACK]
    out = []
    for t, name, v in kit:
        step = round(t)
        # Leave complete rolls, split-hand triplets and open/closed chokes
        # untouched. The entire figure uses one swing and tuning decision.
        if (name == "hat" and step % 4 == 2 and abs(t-step) <= .075 and step+.1 < bar.cut
                and not any(0 < abs(u-t) < .86 for u in hands)):
            beat = step//4
            if mode == "tight":
                lag = 0.
            elif mode == "auto":
                lag = phrase[beat]*amount
                if step in kicks:
                    lag *= .35
                v = max(1, min(127, v + round(amount*(12 if beat == accent else -4))))
            else:
                lag = (9. if mode == "behind" else -6.) + amount*(phrase[beat]-8)*.16
            # The sequencer assigns anticipations up to .08 steps to the
            # next cell. Stay within that cell and the flat part of the swing
            # curve even at high tempo, including across an edit and reload.
            t = round(step + max(-.065, min(.095, lag*plan["bpm"]/15000.)), 5)
        out.append((t, name, v))
    return sorted(out, key=lambda hit: hit[0])


ROLL_STYLES = ("auto", "written", "triplets", "fast")


def can_tune(plan):
    return (available(plan) and plan.get("density") != "original"
            and style(plan) in ROLL_STYLES)


def tuning(plan):
    """The pitch of a committed roll stays with its strokes, like the kit microphone."""
    pitch = (plan.get("design") or {}).get("hat_pitch")
    if pitch not in PITCHES or plan.get("density") == "original":
        return "flat"
    if "drums" in plan.get("edited_parts", ()):
        return "flat" if plan.get("sounds", {}).get("drums") == "kit:ref" else pitch
    return pitch if can_tune(plan) else "flat"


def change_pitch(plan, pitch):
    if pitch not in PITCHES or not can_tune(plan):
        raise ValueError("Choose a trap or R&B hi-hat pattern that allows rolls.")
    return dict(plan, design=dict(plan["design"], hat_pitch=pitch))


def roll_pitches(events, swing, pitch):
    """Map played times to semitones. Identify complete rolls on the unswung grid."""
    from . import drums
    if pitch not in ("up", "down"):
        return {}
    groups = {}
    for i, (t, name, _) in enumerate(events):
        if name == "hat":
            groups.setdefault(2*int((t+.04)//2), []).append((t, i))
    played = drums.swing_hits(events, swing)
    result = {}
    for start, group in groups.items():
        group.sort()
        # A drummer plays three or four strokes in an eighth. A sequencer
        # roll can fit the same gesture into a single sixteenth instead.
        for width, offset in ((2, start), (1, start), (1, start+1)):
            hits = [(t,i) for t,i in group if offset-.04 <= t < offset+width-.04]
            n = len(hits)
            if n not in (3, 4) or any(abs(t-offset-width*j/n) > .04 for j,(t,_) in enumerate(hits)):
                continue
            shifts = (0, -3, -7) if n == 3 else (0, -2, -5, -9)
            if pitch == "up":
                shifts = shifts[::-1]
            for (_, i), shift in zip(hits, shifts):
                if shift:
                    result[played[i][0]] = shift
            if width == 2:
                break
    return result


def _pulse(bar, hats, kit, sung, double):
    """Keep written entrances, exits and other cymbals. Accent the quarter note."""
    out = []
    existing = {round(t): (t, name, v) for t, name, v in hats if abs(t-round(t)) < .15}
    accents = [v for t, _, v in hats if not round(t) % 4] or [v for _, _, v in hats]
    strong = max(42, min(88, round(sum(accents)/len(accents))))
    for step in range(0, 16, 1 if double else 2):
        if step < hats[0][0]-.15 or step > hats[-1][0]+.15 or step >= bar.cut:
            continue
        if step in existing:
            out.append(existing[step])
        elif (not any(abs(t-step) < .35 and voice in balance.CYMBALS for t, voice, _ in kit)
              and not any(a-.18 <= step < b+.12 for a,b in sung)):
            vel = strong*(.84, .51, .68, .59)[step % 4]
            if any(abs(t-step) < .28 and voice in balance.BACK for t, voice, _ in kit):
                vel *= .72
            out.append((step, "hat", round(vel)))
    return out


def _sixteenth_dynamics(plan, bar, hats, kit):
    """Phrase a requested sixteenth-note line without changing the player's grid."""
    if ((plan.get("design") or {}).get("stick_motion") != 1
            or plan.get("vocal_fit") or plan.get("sketch") or plan.get("reference")
            or "drums" in plan.get("edited_parts", ()) or len(hats) < 6):
        return hats
    # Repeat a two-bar motion. Across the next four bars answer on the
    # other side of the snare. A pickup can lean into a syncopated kick.
    seed = plan["rhythm"]["seed"]
    side = (bar.i + bar.visit + seed//11) % 2
    turn = (bar.phrase + bar.visit + seed//7) % 2
    pickup = (7 if side else 11) if turn else (3 if side else 13)
    back = {round(t) for t, v, w in kit if v in balance.BACK and w >= 60}
    kicks = {round(t) for t, v, w in kit if v == "kick" and w >= 76}
    out = []
    for t, name, velocity in hats:
        step = round(t)
        if name == "hat" and step % 4:
            after = step-1 in back
            lift = step == pickup or (step % 2 and step+1 in kicks and step > 1)
            if step % 2:
                amount = .58 if after else 1.21 if lift else .74 if step % 4 == 1 else .88
                if bar.role == "Verse" and not lift:
                    amount *= .86
            else:
                answer = (step//4+side) % 2
                amount = .83 if step-2 in back else 1.04 if answer else .89
            velocity = max(1, min(127, round(velocity*amount)))
        out.append((t, name, velocity))
    return out


def _turnaround(plan, bar, hats, kit, sung, kicks):
    """Resolve a written hat triplet without moving the backbeat or splitting hands."""
    for t, name, _ in hats:
        start = 2*int(t//2)
        if name != "hat" or abs(t-start-2/3) > .001 or start+2 > bar.cut:
            continue
        group = [h for h in kit if start-.15 <= h[0] < start+1.85
                 and h[1] in balance.CYMBALS+balance.BACK]
        if len(group) not in (2, 3) or any(
                voice != "hat" or abs(s-start-j*2/3) > .001
                for j, (s, voice, _) in enumerate(group, 3-len(group))):
            continue
        if any(a < start+2 and b > start for a,b in sung):
            continue
        # The pocket can leave just the last two thirds. Swing would then
        # push both toward the snare. Keep the rest and play one soft pickup
        # on the drummer's sixteenth, which will receive swing exactly once.
        if len(group) == 2:
            figure = [(start+1, "hat", round((group[0][2]+group[1][2])/2))]
        else:
            # Give the two four-bar endings different lengths. Leave the
            # full roll on one pass, and let the last eighth breathe on the
            # other. An intervening kick also calls for straight sixteenths.
            side = (plan["rhythm"]["seed"]//13 + bar.visit + flow.slot(bar)//4) % 2
            ending = start == 14 and (bar.i % 4 == 3 or bar.last)
            if start+1 not in kicks and (not ending or side or bar.final_hook):
                continue
            figure = group[:1]
            if start+1 in kicks or flow.mode(plan) not in ("float", "late") or plan.get("take") == "Bounce":
                figure.append((start+1, "hat", max(1, round(group[0][2]*.62))))
        return [h for h in hats if h not in group]+figure
    return hats


def _reply(plan, mode, bar, hats, kit, sung, *, pickup=False, width=2):
    """An eighth-note gesture with a repeat, an answer and a phrase ending."""
    if (bar.role not in ("Loop", "Loop A", "Loop B", "Hook", "Verse")
            or len(hats) < 2 or bar.cut < 8 or plan["rhythm"]["fills"] == "off"
            or plan["rhythm"]["fills"] == "less" and not bar.last):
        return hats
    auto = mode == "auto"
    verse = bar.role == "Verse"
    rnb = plan["style"] == "rnb"
    seed = plan["rhythm"]["seed"]
    slot = flow.slot(bar)
    bounce = plan.get("take") == "Bounce"
    phrased = (auto and (plan.get("design") or {}).get("hat_phrases") == 1
               and plan["style"] in ("trap", "melodic_trap", "rnb"))
    kicks = {round(t) for t, name, _ in kit if name == "kick"}
    if auto:
        from . import production_mix
        if (not production_mix.active(plan) or plan["density"] != "balanced"
                or plan.get("take") == "Space" or plan["energy"] < .8
                or plan["rhythm"]["fills"] != "auto" or verse and bar.i < 4):
            return hats
        if any(abs(t-round(t)) > .15 for t, _, _ in hats):
            return _turnaround(plan, bar, hats, kit, sung, kicks) if phrased else hats
        # Leave the first call intact. A short answer returns four bars
        # later, moving to the other side of the snare on a later visit.
        answer = 1+(seed//11)%2
        if slot % 4 != answer and not ((bar.final_hook or bounce) and slot % 4 == 3):
            return hats
        if verse and (bar.phrase+bar.visit+seed) % 2:
            return hats
    elif not (pickup or bar.last or slot % 2 or plan["rhythm"]["fills"] == "more"):
        return hats

    # Give the roll an empty eighth to itself. Stay inside the drummer's
    # entrance and the written cutoff, including half-bar dropouts.
    early = (2, 6)[seed % 2]
    late = (10, 14)[(seed//3) % 2]
    before = (bar.visit + bar.phrase + seed//7 + int(bar.role == "Loop B")) % 2
    order = [early, late, 8-early, 24-late] if before else [late, early, 24-late, 8-early]
    if bar.last and bar.cut == 16:
        order = [14, 10, 6, 2]
    elif phrased:
        # Lead into the actual clap, then answer it on the next pass.
        # Use the hand score so this follows both half and double time.
        back = {round(t) for t, voice, _ in kit if voice in balance.BACK
                and abs(t-round(t)) < .16 and round(t) in (4, 8, 12)}
        order.sort(key=lambda t: (t+(2 if before else -2) not in back, t not in kicks))
    elif auto:
        order.sort(key=lambda t: t not in kicks and t+1 not in kicks)
    else:
        order.sort(key=lambda t: t+2 != 8 and t+2 != 12)
    if pickup:
        order += [12, 4, 8, 0]
    for start in order:
        end = start+width
        if start < hats[0][0]-.1 or end > bar.cut or start > hats[-1][0]+.15:
            continue
        # A roll leading *into* a syllable ends at least half a step
        # before it. Leave the full margin on a normal answering roll.
        if any(a < end+(0 if pickup else .08) and b > start-.15 for a,b in sung):
            continue
        if any(start-.35 < t < end-.15 and name != "hat" and name in balance.BACK+balance.CYMBALS
               for t,name,_ in kit):
            continue
        hit = [h for h in hats if start-.1 <= h[0] < end-.1]
        if width == 1 and not hit:
            continue
        if auto and (len(hit) > 1 or not hit and len(hats) > 5):
            continue
        # Don't rush a first stroke against a delayed sixteenth.
        if any(start-1.1 < t < start-.1 for t, _, _ in hats):
            continue
        strength = min(79, max(58, hit[0][2] if hit else 67))
        if verse or plan.get("take") == "Space":
            strength = round(.85*strength)
        if auto:
            if rnb or verse or not bounce and flow.mode(plan) in ("swing", "float") and not bar.final_hook:
                count = 2
            else:
                count = 3 if (seed//5+bar.visit+bar.phrase) % 3 else 4
        else:
            count = 3 if mode == "triplets" else 4
        # At the fastest tempos, max swing would compress the final
        # pair below 30 ms. A straight triplet stays distinct.
        if count == 4 and (.5-.5*plan["swing"])*15/plan["bpm"] < .030:
            count = 3
        # Don't put the last straight third a few milliseconds either
        # side of a swung kick. Let the same foot and hand land together.
        if phrased and count == 3 and start+1 in kicks:
            count = 2
        if width == 1:
            # A single swung cell is useful at slow duet tempos. Keep a
            # clear gap to a following snare, and never cross a cut.
            from . import drums
            if 15/plan["bpm"]/count < .030:
                count = 3
            last = drums.apply_swing(start+(count-1)/count, drums.swing_for(plan))
            if 15/plan["bpm"]/count < .030 or last >= bar.cut:
                continue
        figures = {2: ((1., .65), (.7, 1.)),
                   3: ((1., .58, .76), (.72, .57, 1.)),
                   4: ((1., .54, .76, .52), (.7, .53, .79, 1.))}
        accents = figures[count][(seed//13+bar.visit+slot//4+int(bar.last)) % 2]
        if phrased and any(name in balance.BACK and abs(t-end) < .16 for t,name,_ in kit):
            # A decrescendo gives the next snare the strongest attack.
            accents = {2: (1., .58), 3: (1., .74, .5), 4: (1., .8, .64, .48)}[count]
        roll = [(round(start+width*j/count, 4), "hat", round(strength*v)) for j,v in enumerate(accents)]
        return [h for h in hats if h not in hit]+roll
    return hats


def vocal_pickups(plan, mode, chart, bars, sung):
    """Find one breath in a four-bar hook if singing filled both usual answers."""
    if mode not in ("triplets", "fast") or plan["rhythm"]["fills"] not in ("auto", "more"):
        return
    for i, (bar, _, _) in enumerate(chart):
        if bar.role not in ("Hook", "Loop", "Loop A", "Loop B") or bar.i % 4:
            continue
        stop = i+min(4, bar.size-bar.i)
        if not any(sung[i:stop]) or any(
                name == "hat" and abs(t-round(t)) > .15
                for kit in bars[i:stop] for t, name, _ in kit):
            continue
        # Try the space after the third call first. Leave the original
        # entrance, ending and any open cymbal or hand fill in place.
        for width in (2, 1):
            for j in (i+2, i, i+3, i+1):
                if j >= stop:
                    continue
                kit = bars[j]
                hats = [hit for hit in kit if hit[1] in _HATS]
                figure = _reply(plan, mode, chart[j][0], hats, kit, sung[j], pickup=True, width=width)
                if figure is hats:
                    continue
                bars[j] = sorted([h for h in kit if h[1] not in _HATS]+figure, key=lambda h: h[0])
                break
            else:
                continue
            break


def touch(plan):
    """Amount of dynamic stick colour on unedited, recorded kit performances."""
    design = plan.get("design") or {}
    if (design.get("period") != 1 or not pressure(plan) or "drums" in plan.get("edited_parts", ())
            or plan.get("palette") != "session" or design.get("hat_style", "auto") != "auto"
            or plan.get("treatment") and not plan["treatment"].get("enabled")):
        return 0.
    intensity = 1. if plan["style"] in ("boombap", "lofi", "rnb", "westcoast") else .78
    return intensity*min(1., max(0., plan.get("humanize", .2)/.34))


def pressure(plan):
    """Use the recorded cymbal's wash only on newly produced drum kits."""
    design = plan.get("design") or {}
    return (design.get("hat_pressure") == 1 and not plan.get("custom_sections")
            and not plan.get("reference") and not plan.get("sketch") and not plan.get("kit_source")
            and plan.get("density") != "original" and plan["sounds"].get("drums") != "kit:ref"
            and design.get("hat_style") not in ("written", "off")
            and "openhat" not in design.get("omit_hits", ()) and not design.get("section_parts"))


def pedal_moves(clock, step, feel, seed):
    """Choose light, leaning or released strokes before slicing a pad or excerpt."""
    result = {}
    hats = sorted((t, key, v) for t, key, v in clock if key in ("hat", "openhat", "pedal"))
    for i, (t, key, v) in enumerate(hats):
        if key != "hat" or v < 44:
            continue
        gap = (hats[i+1][0]-t)*step if i+1 < len(hats) else 1.
        previous = (t-hats[i-1][0])*step if i else 1.
        if gap < .115 or previous < .082:
            continue  # play through rolls with the pedal down
        bar, slot = divmod(round(t), 16)
        # Mark a recurring off-beat in each two-bar cell. Leave the foot
        # lighter on the final stroke before space, then close on the one.
        accent = (6, 10, 12, 14)[(seed+bar % 2) % 4]
        loose = v >= 68 or slot == accent or gap >= .41 and slot >= 6
        amount = 2 if loose else 1
        if loose and (slot == accent or slot >= 12 and bar % 2 or feel == "swing" and v >= 80):
            amount = 3
        if feel == "push" and gap < .24:
            amount = max(1, amount-1)
        result[t] = min(amount, 1 if gap < .16 else 2 if gap < .21 else 3)
    return result


def _lean(plan, bar, hats, kit):
    """Shift one accent off the quarter and let it lead the foot into an answer."""
    from . import drumcraft
    bounce = plan.get("take") == "Bounce"
    if (plan["style"] not in ("trap", "melodic_trap") or bar.i % 4 not in (1, 2)
            or bar.role == "Verse" and bar.i < 4 or len(hats) < 4
            or any(voice != "hat" for _, voice, _ in hats)
            or not drumcraft.phrasing(plan, bar, bounce=bounce)):
        return hats
    # One answer per four bars. On the repeat, shift the breath to the
    # other side of the backbeat. Keep fast rolls and downbeats intact.
    seed = plan["rhythm"]["seed"]
    turn = (seed//19 + bar.visit + bar.phrase) % 2
    if bar.i % 4 != 1+turn:
        return hats
    singles = {round(t): (t, v) for t, _, v in hats
               if v >= 43 and abs(t-round(t)) < .08 and all(
                   t == u or abs(t-u) > 1.25 for u, *_ in hats)}
    feet = [round(t) for t, name, _ in kit if name == "kick"]
    if not feet:
        return hats
    order = (10, 14, 6, 2) if turn else (6, 2, 14, 10)
    options = [step for step in order if step in singles and step not in feet
               and (step//8*8 + 4) in singles and not any(
                   abs(t-step) < .85 and k in balance.BACK for t, k, _ in kit)]
    if not options:
        return hats
    step = min(options, key=lambda t: not any(k-t in (1, 2) for k in feet))
    quarter = (step//8)*8 + 4
    at, v = singles[step]
    beat, weight = singles[quarter]
    # Trade the emphasis between the two sticks. The hook can let a
    # real open cymbal ring for an eighth before the next pedal closure.
    loose = (bounce and bar.role == "Hook" and step in (2, 10)
             and step+2 in singles and (seed//31+bar.visit+bar.phrase) % 2 == 0)
    accent = min(86, max(v+9, weight-3))
    result = []
    for t, voice, level in hats:
        if t == at:
            voice, level = ("openhat", round(.82*accent)) if loose else (voice, accent)
        elif t == beat:
            level = max(32, round(level*.74))
        result.append((t, voice, level))
    return result


def play(plan, mode, bar, kit, sung):
    if mode == "written" or not kit:
        return kit
    if mode == "off":
        return [h for h in kit if h[1] not in (*_HATS, "pedal")]
    original = hats = [h for h in kit if h[1] in _HATS]
    if not hats:
        return kit
    if mode == "sparse":
        keep = {}
        for h in hats:
            # A triplet is straight only while it is whole. Isolating its
            # loudest grace note would swing it into the next downbeat.
            if abs(h[0]-round(h[0])) >= .15:
                continue
            beat = int((h[0]+.08)//4)
            if beat not in keep or keep[beat][2] < h[2]:
                keep[beat] = h
        hats = list(keep.values())
    elif mode in ("eighths", "sixteenths"):
        hats = _pulse(bar, hats, kit, sung, mode == "sixteenths")
        if mode == "sixteenths":
            hats = _sixteenth_dynamics(plan, bar, hats, kit)
    else:
        if mode != "auto":
            hats = [h for h in hats if abs(h[0]-round(h[0])) < .15]
        if mode != "straight":
            hats = _reply(plan, mode, bar, hats, kit, sung)
        if mode == "auto" and not sung:
            hats = _lean(plan, bar, hats, kit)
    if hats is original or hats == original:
        return kit
    return sorted([h for h in kit if h[1] not in _HATS]+hats, key=lambda h: h[0])
