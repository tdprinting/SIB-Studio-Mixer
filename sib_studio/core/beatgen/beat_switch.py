"""Half-time trap alternating with a double-time backbeat at the same tempo."""
from __future__ import annotations

import re

from . import theory


SPANS = {None: "As arranged", 4: "4 bars", 8: "8 bars", "verse": "Whole second verse"}
# These instruments can play the full chord, including written suspensions.
# Use the same stable IDs as the sound picker, saved plans and MIDI exporter.
KEYS = {
    "synth:tapekeys": "Tape Keys", "synth:prism": "Prism Pluck",
    "synth:velvet": "Velvet Brass", "synth:drift": "Drift Pad", "synth:halo": "Halo Pad",
    "live:felt": "Felt piano", "live:grand": "Grand piano", "live:stage73": "Stage 73",
    "live:strings": "Strings", "live:pizz": "Pizzicato strings",
}
CHORD_PLAYERS = frozenset(KEYS) | {"live:fmkeys", "live:organ", "live:piano", "live:clavi",
                                   "live:harp", "live:vibes", "live:cello", "live:glass",
                                   "synth:piano", "synth:epiano", "synth:pad", "synth:choir"}
_KEY_NAMES = {label.lower(): sid for sid, label in KEYS.items()}
_KEY_NAMES.update({"rhodes": "live:stage73", "piano": "live:grand", "bowed strings": "live:strings",
                   "stage73": "live:stage73", "pizzicato": "live:pizz"})
_PATCH = "|".join(map(re.escape, sorted(_KEY_NAMES, key=len, reverse=True)))
_COUNT = r"(?:4|four|8|eight|16|sixteen)[ -]bars?"
_SWITCH = r"beat[ -]switch"
_FOR = r"(?:for|over|through|throughout|lasting) (?:the )?"
_SPAN = rf"(?:{_COUNT}|(?:(?:whole|full|entire) )?(?:second verse|verse two))"
_KEY_CUE = re.compile(
    rf"\b(?P<cue>{_SWITCH}(?: {_FOR}{_SPAN})?|"
    rf"switch (?:the )?chords) (?:over )?to (?:the |an? )?"
    rf"(?P<name>{_PATCH})(?: chords?)?\b(?! (?:(?:as|on|for) (?:the )?)?"
    r"(?:lead|melody|replies|answers?|solo|counter[ -]?melody)\b)", re.I)
_DURATION = re.compile(
    rf"\b(?:(?P<before>{_COUNT}|(?:whole|full)[ -]verse|extended) {_SWITCH}|"
    rf"{_SWITCH} {_FOR}(?P<after>{_SPAN}))\b", re.I)
_COUNTED_REPEAT = re.compile(rf"\b({_COUNT}) switch\b(?! (?:the )?(?:keys|chords|lead|kit|bass)\b)", re.I)


def _counts(text):
    """A later '8 bar switch' can qualify a named beat switch in the same brief."""
    bare = split_keys(text)[0]
    if re.search(rf"\b{_SWITCH}\b", bare, re.I):
        return _COUNTED_REPEAT.sub(r"\1 beat switch", bare)
    return bare


def form_text(text):
    """A counted switch belongs inside the song. Keep any separate loop count."""
    return _DURATION.sub("beat switch", _counts(text))


def request(text):
    match = _DURATION.search(_counts(text))
    if match:
        word = (match["before"] or match["after"]).lower().replace("-", " ").split()[0]
        return {"4": 4, "four": 4, "8": 8, "eight": 8}.get(word, "verse")


def split_keys(text):
    """Reserve a named switch player without spending an opening instrument slot."""
    text = text or ""
    match = _KEY_CUE.search(text)
    if not match or not re.search(rf"\b{_SWITCH}\b", text, re.I):
        return text, None
    cue = match["cue"] if match["cue"].lower().startswith("beat") else " "
    return text[:match.start()] + cue + text[match.end():], _KEY_NAMES[match["name"].lower()]


def supported(plan):
    """Only newly written switch performances use the additional players."""
    design = plan.get("design") or {}
    return (design.get("switch_phrasing") == 1 and design.get("version") == 2
            and plan.get("direction") == "switch" and plan.get("style") in ("trap", "melodic_trap")
            and plan.get("writing") == 1 and bool(plan.get("rhythm"))
            and not (plan.get("reference") or plan.get("sketch") or plan.get("instrument_clip"))
            and plan["sounds"].get("drums") != "kit:ref")


def available(plan):
    """A programmed kit or a hand-built section order owns its backbeat."""
    return (supported(plan) and plan.get("length") in ("auto_song", "song", "verse_first", "bridge_switch")
            and plan.get("density") != "original" and not plan.get("custom_sections")
            and "drums" not in plan.get("edited_parts", ())
            and "drums" not in plan["design"].get("omit_parts", ()))


def span(plan):
    value = (plan.get("design") or {}).get("switch_span")
    if value in (4, 8, "verse") and available(plan):
        return value


def change(plan, bars):
    """Choose a second-verse groove without replacing the take or moving the hook."""
    if not available(plan) or bars not in SPANS:
        raise ValueError("Choose a full beat-switch song with automatic drums.")
    design = dict(plan["design"])
    if bars is None:
        design.pop("switch_span", None)
    else:
        design["switch_span"] = bars
    return dict(plan, design=design)


def key_choices(plan):
    """One fader for both keyboard sounds. A guitar grip stays with its guitarist."""
    if (not available(plan) or "chords" in plan["design"].get("omit_parts", ())
            or "chords" in plan.get("edited_parts", ()) or plan["sounds"]["chords"] not in CHORD_PLAYERS):
        return ()
    from . import session
    acoustic = plan.get("palette") == "acoustic"
    recorded = session.installed()
    return tuple(sid for sid in KEYS if sid != plan["sounds"]["chords"] and
                 (recorded if sid.startswith("live:") else not acoustic))


def choose_keys(plan, requested, parsed, *, automatic):
    """Exchange a struck chord for a sustained one, or answer a pad with a short attack."""
    if not requested and not automatic:
        return None
    blocked = set(parsed.get("excluded_sounds", ()))
    blocked.update(parsed.get("excluded_players", {}).get("chords", ()))
    choices = set(key_choices(plan)) - blocked
    if requested:
        return requested if requested in choices else None
    if (not choices or plan.get("fixed_harmony") or plan.get("palette") != "session"
            or re.search(r"\b(?:same (?:sounds?|instruments?|keys|piano)|drums? only|"
                         r"no (?:new |different )?(?:keys|instruments?|sounds?))\b", plan["idea"], re.I)):
        return None
    choices.difference_update(plan["sounds"].values())
    choices.discard((plan.get("vocal_hook") or {}).get("sound"))
    if plan["sounds"]["chords"] in ("live:strings", "live:cello", "live:organ",
                                    "synth:drift", "synth:halo", "synth:velvet"):
        pool = ("live:felt", "synth:tapekeys", "synth:prism", "live:stage73")
    else:
        pool = ("synth:velvet", "synth:halo", "live:strings", "synth:drift")
    candidates = [sid for sid in pool if sid in choices]
    if candidates:
        return candidates[(plan["arrangement_seed"] // 19) % len(candidates)]


def change_keys(plan, sid):
    choices = key_choices(plan)
    if not choices or (sid is not None and sid not in choices):
        raise ValueError("Choose an available chord sound for the second verse.")
    design = dict(plan["design"])
    if sid is None:
        design.pop("switch_keys", None)
    else:
        design["switch_keys"] = sid
    return dict(plan, design=design)


def key_window(plan):
    """A player and written step range. The hook always gets its original sound back."""
    sid = (plan.get("design") or {}).get("switch_keys")
    if not sid or sid not in key_choices(plan):
        return None
    from . import engine
    offset = visits = 0
    for role, bars, _, parts in engine.sections(plan):
        if role == "Verse":
            visits += 1
            if visits == 2 and {"chords", "drums"} <= set(parts):
                length = span(plan) or (4 if plan.get("rap") else "verse")
                count = bars if length == "verse" else min(bars, length)
                return sid, offset, offset+16*count
        offset += bars*16


def phrased(plan):
    """A programmed grid, manual sub, or explicit busy pattern owns the rhythm."""
    from . import production_mix
    return (supported(plan) and production_mix.active(plan) and plan["density"] != "full"
            and plan["rhythm"].get("fills") != "more"
            and not {"drums", "bass"}.intersection(plan.get("edited_parts", ())))


def double_time(plan, bar):
    """Return to the original pocket after the chosen number of bars."""
    if supported(plan):
        if plan["length"] == "auto_song" and not plan.get("custom_sections"):
            count = plan["design"].get("verse_count")
            if count == 1 or count == 3 and bar.role == "Verse" and bar.visit >= 2:
                return False
        if length := span(plan):
            return bar.role == "Verse" and bar.visit == 1 and (length == "verse" or bar.i < length)
        if bar.role == "Loop":
            return bar.i >= max(1, bar.size // 2)
        if bar.role in ("Loop A", "Loop B"):
            return bar.role == "Loop B"
        if plan["length"] == "short" and not plan.get("custom_sections") and bar.role == "Hook":
            # This form has a single verse, so use the returning chorus.
            return bar.visit > 0
    rap = plan.get("rap")
    if rap:
        return (rap.get("lane") == "orbit" and rap.get("version") == 1 and bar.role == "Verse"
                and bar.visit > 0 and bar.i < 4)
    return plan.get("direction") == "switch" and bar.visit > 0 and bar.role in ("Verse", "Hook")


def vamp(scale, progression, seed):
    """Reserve a diminished chord for passing motion, never a repeated sub note."""
    unstable = 1 if scale == "minor" else 6
    if scale not in ("minor", "major") or unstable not in progression:
        return progression
    result = list(progression)
    for i, degree in enumerate(progression):
        if degree != unstable:
            continue
        neighbors = {progression[i-1], progression[(i+1) % len(progression)]}
        if i and unstable not in neighbors and unstable not in result[:i]:
            continue
        # Keep the repeated rhythm and prefer a chord that shares two notes
        # with the displaced triad. In an alternating vamp, let the first
        # diminished chord resolve and answer it with a different change.
        options = [n for n in ((unstable+2) % 7, (unstable-2) % 7) if n not in neighbors]
        result[i] = options[seed % len(options)] if options else 4
    return result


def held_degree(plan, bar, src):
    """Stretch a verse to half the harmonic rhythm without losing its answer."""
    prog = plan["progression"]
    start = src - bar.i % 4
    a, b, c, d = (prog[(start+i) % len(prog)] for i in range(4))
    weak = {"major": 6, "minor": 1}.get(plan["scale"])
    # A single passing ii° still needs its resolution. Play the written pair.
    if weak in (a, c):
        return prog[src % len(prog)]
    if a == c:
        # Doubling the odd bars of A–B–A–B or A–A–A–B would erase B,
        # sometimes holding the same 808 for seven consecutive bars.
        c = next((n for n in (d, b) if n not in (a, weak)), None)
        if c is None:
            return prog[src % len(prog)]
    return a if bar.i % 4 < 2 else c


def reprise(plan):
    """An unedited instrumental hook announces the return to half time."""
    from . import songcraft, voices
    return ((plan.get("design") or {}).get("switch_return") == 1
            and not {"melody", "counter", "chords"}.intersection(plan.get("edited_parts", ()))
            and not voices.used(plan) and songcraft.active(plan))


def join_calls(notes, swing, bpm):
    """Keep the pitches of a short call together when the patch drops an octave."""
    from . import drums, registers
    # Moving just the last note back can leave a fast ninth at the bottom
    # of the keyboard. Pick octaves for the connected figure as a whole.
    start = 0
    while start < len(notes):
        end = start+1
        leap = False
        while end < len(notes):
            t, d, m, _ = notes[end-1]
            u, _, k, _ = notes[end]
            if (t//16 != u//16 or
                    drums.apply_swing(u, swing)-drums.apply_swing(t, swing)-d >= .24*bpm/15):
                break
            leap |= abs(k-m) > 7
            end += 1
        if leap:
            registers._place(notes, start, end, 55, 81)
        start = end


def closing_call(plan, source, chord):
    """Recall the opening pickup and leave space for the outro."""
    from . import phrases
    target = phrases.nearest(plan["melody"][0][2], chord, 60, 81)
    t, d, m, v = source[0]
    if ((plan.get("design") or {}).get("lead_cadence") == 1 and len(source) == 2
            and source[-1][2] == target):
        # With a written two-note cadence, hold its resolution alone on
        # the short final reprise. The kick now starts the bar by itself.
        landing = source[-1][0]
        return [(landing, 13.5-landing, target, 96)]
    if len(source) > 1:
        # On a four-bar reprise a turn back to the original pitch can
        # otherwise repeat the entire first hook. Let the kick speak alone
        # and pick up the inside note of the turn on its original accent.
        if len(source) < 3 or source[-1][2] != target:
            return
        t, d, m, v = source[-2]
    pickup = [s for s, *_ in plan["melody"] if s < 16]
    step = max(3., min(6., pickup[1]-pickup[0])) if len(pickup) >= 2 else 4.
    landing = t+step
    if landing > 10 or len(chord) < 2:
        return
    # State the original pitch on the original accent whenever it has
    # somewhere to go. Otherwise approach the landing from a chord tone.
    if m == target or abs(m-target) > 7:
        m = phrases.nearest(target-2, chord-{target % 12}, max(55,target-7), min(81,target+7))
    return [(t, min(d, step-.3), m, v), (landing, 13.5-landing, target, 96)]


def held_cadence(plan, source, chord):
    """Answer a long rap call on its own pickup or on the second bar's accent."""
    from . import phrases
    if len(plan["melody"]) < 2:
        return source
    first, second = plan["melody"][:2]
    pickup = first[0] % 8
    echo = next((t-16 for t, *_ in plan["melody"] if 16 <= t <= 22), 2)
    spacing = max(3, min(6, round(second[0]-first[0])))
    turn = plan["design"]["motif"] % 5
    target = phrases.nearest(first[2], chord, 55, 81)
    if turn == 0 or len(chord) < 2:
        # A sustained answer lets the drums finish the phrase on their own.
        return [(echo, 13.5-echo, target, 95)]
    start = (pickup, echo, pickup, 2)[turn-1]
    step = (spacing, spacing, 4, 6)[turn-1]
    end = min(10, start+step)
    if (plan.get("design") or {}).get("lead_cadence") == 1:
        if (start, end) == tuple(t for t, *_ in source):
            end = end-2 if end-start >= 5 else end+2
    elif start == 0 and end == 6:
        end = 4  # the first chorus already used beats one and two-and
    # Invert the opening turn on the way back to the starting pitch.
    direction = 1 if second[2] >= first[2] else -1
    aim = target+direction*min(5, max(2, abs(second[2]-first[2])))
    approach = phrases.nearest(aim, chord-{target % 12}, max(55, target-7), min(81, target+7))
    return [(start, min(end-start-.35, source[0][1]), approach, 88),
            (end, 13.5-end, target, 98)]


def answer(plan, bar, line, previous, chord, scale):
    """Connect a quick reply and save dissonance for the short passing attack."""
    from . import drums, songcraft
    if not line or not bar.i:
        return line
    sw = drums.swing_for(plan)
    bpm = plan["bpm"]
    prior = None
    if previous:
        t, d, m, _ = previous[-1]
        if 16+drums.apply_swing(line[0][0], sw)-drums.apply_swing(t, sw)-d < .26*bpm/15:
            prior = m
    if ((prior is not None and abs(line[0][2]-prior) > 7) or
            any(abs(a[2]-b[2]) > 7 for a,b in zip(line, line[1:]))):
        line = songcraft._connect(line, chord, scale, prior, close=True)
    # A flattened ninth against a long 808 or keyboard can be a brief
    # pickup. Keep its subdivision and let the resolution ring instead.
    result = []
    for t, d, m, v in line:
        if m % 12 not in chord and (m-1) % 12 in chord and d*15/bpm > .17:
            d = round(.15*bpm/15, 4)
        result.append((t, d, m, v))
    return result


def harmony(plan, bar):
    """A related chord center for the new backbeat. Recall the hook in its home key."""
    if bar.role != "Verse" or not bar.visit or not double_time(plan, bar):
        return None
    if bar.i % 8 >= 4:
        if not span(plan) or {"bass", "drums"}.intersection(plan.get("edited_parts", ())):
            return None
        # Answer the four-bar departure with a tonic pedal and a new turn.
        # A modal answer lands on the same characteristic chord as the
        # bridge. The second time through, move off the pedal a bar sooner.
        paths = {
            "minor": ((0, 0, 5, 6), (0, 0, 3, 4), (0, 2, 5, 4), (0, 6, 3, 6)),
            "major": ((0, 0, 3, 4), (0, 0, 1, 4), (0, 5, 3, 4), (0, 3, 1, 4)),
            "phrygian": ((0, 0, 3, 1), (0, 0, 5, 1), (0, 6, 3, 1), (0, 3, 6, 1)),
            "dorian": ((0, 0, 1, 3), (0, 0, 6, 3), (0, 6, 1, 3), (0, 2, 6, 3)),
            "harmonic minor": ((0, 0, 5, 4), (0, 0, 3, 4), (0, 5, 3, 4), (0, 3, 5, 4)),
        }.get(plan["scale"])
        if not paths or (plan["scale"] not in ("major", "minor") and not plan["design"].get("modal_turns")):
            return None
        idx = (plan["arrangement_seed"]//17 + bar.i//8) % 2 + 2*(bar.i//8 % 2)
        return paths[idx][bar.i % 4]
    if plan["scale"] not in ("major", "minor"):
        from . import chord_palette
        if (plan["design"].get("modal_turns") == 1 and plan["scale"] in chord_palette.MODAL_TURNS
                and not {"bass", "drums"}.intersection(plan.get("edited_parts", ()))):
            return chord_palette.modal_turn(plan, bar)
        return None
    # All routes use the original scale. Let the new bass establish the
    # change before moving the two upper voices over the last two bars.
    paths = ((5, 5, 3, 4), (3, 3, 5, 6), (2, 6, 5, 4), (5, 6, 3, 4)) if plan["scale"] == "minor" else (
        (5, 5, 1, 4), (3, 3, 5, 4), (1, 5, 3, 4), (5, 2, 3, 4))
    choices = [row for row in paths if row[0] != plan["progression"][0]]
    idx = (plan["arrangement_seed"] // 11 + bar.i//8 + bar.visit) % len(choices)
    return choices[idx][bar.i % 4]


def _verse_answer(plan, bar, keys):
    """Answer the sub in bar seven and leave bar eight to the rapper."""
    if (bar.i % 8 != 6 or bar.last or plan.get("rap") or not supported(plan)
            or plan["design"].get("switch_answer") != 1 or plan.get("custom_sections")
            or plan.get("density") == "original" or double_time(plan, bar)):
        return None
    from . import songcraft
    # The ordinary verse writer and the half-time treatment both take
    # a rest here. State the new harmony once, then let it decay through
    # the following drum break. Keep the chart's extensions in the grip.
    shape = sorted(songcraft.held_voicing(plan, keys))
    turn = (plan["arrangement_seed"]//7 + bar.i//8 + bar.visit) % 4
    pickup = (3, 6, 2, 5)[turn]
    quiet = plan.get("take") == "Space" or plan["density"] == "open"
    pad = plan["sounds"]["chords"] in ("live:strings", "live:cello", "synth:drift",
                                      "synth:halo", "synth:velvet", "synth:pad")
    end = 15.5 if pad else 14.25
    # One gesture for a slow attack. On keys let the upper voice
    # answer after the clap, with a variation the next eight bars.
    notes = [(pickup, end-pickup, m, 68 if quiet else 73) for m in shape]
    if not (quiet or pad) and len(shape) >= 2:
        at = (10, 11, 9, 10)[turn]
        pitch = shape[-1 if turn % 2 == 0 else -2]
        notes = [(t, at-t-.65 if m == pitch else d, m, v) for t,d,m,v in notes]
        notes.append((at, end-at, pitch, 64))
    return theory.play_chords(notes, plan["sounds"]["chords"], plan["humanize"], plan["bpm"])


def comp(plan, bar, keys):
    """Answer the snare with a partial chord, then sustain the return over it."""
    if (bar.role != "Verse" or not plan["playing"]["comp"]
            or (plan.get("guitar") or {}).get("mode") == "written"
            or not plan["design"].get("hook_dynamics")):
        return None
    if not bar.visit or not span(plan) or not double_time(plan, bar):
        return _verse_answer(plan, bar, keys)
    # Sound every written pitch class. On a repeated strike the lower
    # voice can hold while the right hand answers the previous accent.
    tones = sorted({k % 12: k for k in sorted(keys, reverse=True)}.values())
    if len(tones) < 2:
        return None
    turn = (plan["arrangement_seed"]//13 + bar.i//8) % 4
    slot = bar.i % 4
    soft = plan.get("take") == "Space" or plan.get("density") == "open"
    answer = bar.phrase % 2
    if answer:
        a = (7, 9, 6, 10)[(turn+slot) % 4]
        hits = [(0, 13.3 if slot != 3 else 9.5, tones[:1], 79),
                (0, a-.75, tones[1:], 72)]
        if slot in (0, 2) or not soft and slot == 1:
            hits.append((a, min(4.3, 14-a), tones[-min(2, len(tones)-1):], 69))
    else:
        a = (6, 7, 5, 6)[(turn+slot//2) % 4]
        hits = [(0, 3.55 if not slot % 2 else 4.45, tones, 83 if slot == 0 else 77)]
        if slot in (0, 2) or not soft and slot == 1:
            hits.append((a, 2.2, tones[-2:], 68))
        if slot in (0, 3) and not soft:
            hits.append((10, 1.64 if slot == 3 else 2.87, tones[:2], 74))
    notes = [(t, d, pitch, v) for t, d, grip, v in hits for pitch in grip]
    return theory.play_chords(notes, plan["sounds"]["chords"], plan["humanize"], plan["bpm"])


def feet(plan, bar):
    """A two-bar answer on either side of the snare. The downbeat announces the switch."""
    seed = plan["rhythm"]["seed"]
    # The foot anticipates beat two or follows it, leaving beats two and
    # four to the snare. Vary the reply independently of the first accent.
    first = (3, 5, 6, 7)[seed % 4]
    late = (9, 10, 11)[(seed//4 + bar.phrase) % 3]
    answer = span(plan) and bar.role == "Verse" and bar.phrase % 2
    if answer:
        # Leave the first half of the answer open, then put an extra kick
        # between the backbeats when the figure comes around again.
        first = (2, 3, 5, 6)[(seed//9+bar.phrase) % 4]
    if bar.i % 2:
        middle = (2, 3, 6, 7)[(seed//12 + bar.i//8 + bar.visit) % 4]
        end = (10, 11, 13, 14)[(seed//7 + bar.phrase + bar.visit) % 4]
        steps = (0, middle, end)
    else:
        steps = (0, first, late)
        if bar.i % 4 == 2 and bar.role == "Verse" and not plan.get("rap"):
            # Leave one empty downbeat under the second line.
            steps = (2, late) if first < 5 else (2, first, late)
    if plan.get("take") == "Space" or plan["density"] == "open" or plan["energy"] < .76:
        return (steps[0], steps[-1] if bar.i % 2 else steps[1])
    if answer and not bar.i % 4:
        return (0, late)
    if (bar.final_hook or plan.get("take") == "Bounce") and steps[-1] <= 11:
        return (*steps, 14)
    return steps


def releases(plan, bar, low):
    """Keep the first sub broad. Lighter answers make the meter change audible."""
    if (not low or plan["rhythm"]["bass"] != "auto" or not plan["rhythm"]["sub"]
            or plan.get("take") in ("Space", "Bounce") or not phrased(plan)
            or bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B")):
        return low
    fast = double_time(plan, bar)
    notes = []
    for i, (t, d, pitch, v, glide) in enumerate(low):
        if glide is None:
            if fast:
                # Let the fast snare speak through a release, then answer
                # with a shorter sub. Leave a longer anchor on odd bars.
                if i:
                    d = min(d, 3.4 if t < 9 else 2.6)
                elif bar.i % 2:
                    d = min(d, 7.6)
                else:
                    d = min(d, 10.5 if not bar.i else 6.6)
            elif i and bar.i % 4 in (1, 3):
                d = min(d, 4.25)
            elif not i and bar.i % 4 == 2 and t < 5:
                d = min(d, 7.72 - t)
        notes.append((t, d, pitch, v, glide))
    return notes
