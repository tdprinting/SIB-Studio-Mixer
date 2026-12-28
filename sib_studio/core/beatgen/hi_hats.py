"""Phrase the hi-hat on the shared score, before applying the user's hook grid."""
from __future__ import annotations

import re

from . import balance, flow, interplay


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


def style_text(text):
    """Keep 'double time hats' local to the cymbals, even in a half-time song."""
    return _LOCAL.sub(" ", _TUNED.sub("hats", text or ""))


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
    return (plan.get("style") in ("trap", "melodic_trap", "rnb")
            and (plan.get("design") or {}).get("version") == 2
            and (plan.get("rhythm") or {}).get("groove_version") == 2
            and plan.get("sounds", {}).get("drums") != "kit:ref"
            and "drums" not in plan.get("edited_parts", ())
            and "drums" not in plan["design"].get("omit_parts", ())
            and not plan.get("instrument_clip") and interplay.supported(plan))


def style(plan):
    mode = (plan.get("design") or {}).get("hat_style")
    return mode if mode in STYLES and available(plan) and plan.get("density") != "original" else "written"


def change(plan, mode):
    if mode not in STYLES or not available(plan) or plan.get("density") == "original":
        raise ValueError("Choose a generated trap or R&B drum part.")
    return dict(plan, design=dict(plan["design"], hat_style=mode))


def can_tune(plan):
    return (available(plan) and plan.get("density") != "original"
            and style(plan) in ("auto", "written", "triplets", "fast"))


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
    if auto:
        from . import production_mix
        if (not production_mix.active(plan) or plan["density"] != "balanced"
                or plan.get("take") == "Space" or plan["energy"] < .8
                or plan["rhythm"]["fills"] != "auto" or verse and bar.i < 4
                or any(abs(t-round(t)) > .15 for t, _, _ in hats)):
            return hats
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
    kicks = {round(t) for t, name, _ in kit if name == "kick"}
    early = (2, 6)[seed % 2]
    late = (10, 14)[(seed//3) % 2]
    before = (bar.visit + bar.phrase + seed//7 + int(bar.role == "Loop B")) % 2
    order = [early, late, 8-early, 24-late] if before else [late, early, 24-late, 8-early]
    if bar.last and bar.cut == 16:
        order = [14, 10, 6, 2]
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
    else:
        if mode != "auto":
            hats = [h for h in hats if abs(h[0]-round(h[0])) < .15]
        if mode != "straight":
            hats = _reply(plan, mode, bar, hats, kit, sung)
    if hats is original or hats == original:
        return kit
    return sorted([h for h in kit if h[1] not in _HATS]+hats, key=lambda h: h[0])
