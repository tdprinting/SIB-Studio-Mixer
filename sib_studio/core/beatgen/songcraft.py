"""Shape the foreground of a generated take, in sixteenths before player timing."""
from __future__ import annotations

import re

from . import beat_switch, country_trap, drums, flow, hook_harmony, interplay, phrases, theory, verse_theme, voices


OPTIONS = {"hook_dynamics": "Develop hooks", "hook_harmony": "Harmonize the final hook",
            "hook_comp": "Vary hook accompaniment",
           "key_answers": "Phrase intro and verse chords",
           "open_hook": "Leave room for a vocal hook",
            "studio_depth": "Studio depth",
             "verse_lead": "Lead in country verses", "verse_theme": "Carry the verse melody",
             "pre_hook_changes": "Vary pre-hook chords",
             "pre_hook_theme": "Shape the pre-hook",
             "vocal_lift": "Answer the sung pre-hook",
             "bridge_theme": "Develop the bridge", "outro_theme": "Shape the ending",
             "trade_leads": "Trade melody phrases"}
CHORUS = ("Loop", "Loop A", "Loop B", "Hook")


def supported(plan):
    """Older scores have to opt in. Imported performances own their phrasing."""
    if plan.get("direction") == "switch":
        return beat_switch.supported(plan)
    if (plan.get("writing") != 1 or (plan.get("design") or {}).get("version") != 2
            or not plan.get("rhythm") or plan.get("sketch") or plan.get("instrument_clip")
            or plan.get("reference")
            or (plan.get("rap") or {}).get("phrasing") == 1
            or plan.get("sounds", {}).get("drums") == "kit:ref"):
        return False
    return bool((plan.get("playing") or {}).get("country") or flow.mode(plan)
                or plan.get("style") == "rnb" and not plan.get("direction") and plan["design"].get("night_pocket") == 1
                or plan.get("direction") in ("night", "haze"))


def available(plan, option):
    if option not in OPTIONS or not supported(plan):
        return False
    if option == "open_hook":
        return (not voices.used(plan) and any(
            plan.get(part) and part not in plan.get("edited_parts", ())
            and part not in plan["design"].get("omit_parts", ())
            for part in ("melody", "counter")))
    if option == "hook_harmony":
        return (not voices.used(plan) and bool(plan.get("counter")) and bool(plan.get("melody"))
                and not {"melody", "counter", "chords"}.intersection(plan.get("edited_parts", ()))
                and hook_harmony.can_play(plan))
    if option == "hook_comp":
        from . import hook_comp
        return hook_comp.can_play(plan)
    if option == "key_answers":
        from . import key_answers
        return key_answers.available(plan)
    if option == "verse_lead":
        return (plan["style"] == "country" and bool(plan.get("melody"))
                and not {"melody", "counter"}.intersection(plan.get("edited_parts", ()))
                and (not voices.active(plan) or plan["vocal_hook"]["mode"] in ("refrain", "harmony")))
    if option == "verse_theme":
        return verse_theme.can_play(plan)
    if option == "pre_hook_changes":
        from . import pre_hook
        return pre_hook.can_change(plan)
    if option in ("pre_hook_theme", "vocal_lift"):
        from . import pre_hook
        return pre_hook.can_play(plan, sung=option == "vocal_lift")
    if option == "bridge_theme":
        from . import bridge_theme
        return bridge_theme.can_play(plan)
    if option == "outro_theme":
        from . import ending
        return ending.can_play(plan)
    if option == "trade_leads":
        # Adding a singer parks the instrumental Counter take in vocal_hook.
        # It can still answer on Melody, leaving Counter available to sing.
        guest = (plan.get("vocal_hook") or {}).get("sound", "")
        return (voices.active(plan) and bool(plan.get("melody"))
                and not {"melody", "counter"}.intersection(plan.get("edited_parts", ()))
                and guest.startswith(("live:", "synth:")) and guest not in plan["sounds"].values())
    return True


def defaults(plan):
    """A backing beat leaves the verses open. An instrumental can carry the tune."""
    if not supported(plan):
        return ()
    result = ["hook_dynamics", "studio_depth"]
    from . import hook_comp, key_answers
    if available(plan, "hook_comp") and hook_comp.requested(plan.get("idea")):
        result.append("hook_comp")
    if available(plan, "key_answers") and key_answers.requested(plan.get("idea")):
        result.append("key_answers")
    if available(plan, "open_hook") and voices.backing(plan.get("idea")):
        result.append("open_hook")
    elif available(plan, "hook_harmony"):
        text = plan.get("idea") or ""
        requested = hook_harmony.request(text)
        feature = re.search(r"\b(?:instrumentals?|anthem|song|music|ballad)\b", text, re.I)
        # Leave room on backing tracks. Give a full instrumental a second
        # voice on the return, and vary the arrangement across generic beats.
        if requested or (requested is None and plan.get("design", {}).get("song_pocket") != 1
                         and plan.get("density") not in ("open", "original")
                         and (feature or plan.get("density") == "full" or plan["design"]["motif"] % 2)):
            result.append("hook_harmony")
    if available(plan, "verse_theme") and verse_theme.requested(plan):
        result.append("verse_theme")
    lift_text = re.sub(r"\bpre[ -]?chorus\b", "pre-hook", plan.get("idea") or "", flags=re.I)
    if (available(plan, "pre_hook_changes")
            and not re.search(r"\b(?:plain pre[ -]?hook|(?:same|repeat|simple|classic) pre[ -]?hook chords|"
                              r"(?:no|without|skip|avoid) pre[ -]?hook (?:chord )?(?:changes|turnarounds?))\b",
                              lift_text, re.I)):
        result.append("pre_hook_changes")
    from . import pre_hook
    lift = "vocal_lift" if voices.active(plan) and not pre_hook.accents(plan) else "pre_hook_theme"
    if (not plan.get("custom_sections") and available(plan, lift)
            and not re.search(r"\b(?:plain pre[ -]?hook|(?:no|without|skip|avoid) (?:a |the )?pre[ -]?hook theme)\b",
                              lift_text, re.I)):
        result.append(lift)
    if (not plan.get("custom_sections") and available(plan, "bridge_theme")
            and not re.search(r"\b(?:plain bridge|(?:no|without|skip) (?:a |the )?bridge theme)\b",
                              plan.get("idea") or "", re.I)):
        result.append("bridge_theme")
    if (available(plan, "outro_theme") and not re.search(
            r"\b(?:(?:plain|simple|one[ -]note|single[ -]note) (?:ending|outro)|"
            r"(?:no|without|skip|avoid) (?:a |the )?(?:outro|ending) (?:theme|fill|lick)|"
            r"hold (?:the )?(?:last|final) note)\b", plan.get("idea") or "", re.I)):
        result.append("outro_theme")
    if available(plan, "verse_lead"):
        text = (plan.get("idea") or "").lower()
        # A complete country tune carries its own melody. Beat requests and
        # backing tracks leave space for a singer, even with a full arrangement.
        tune = re.search(r"\b(?:song|music|ballad|tune)\b", text) and not re.search(r"\bbeats?\b", text)
        sung = re.search(r"\b(?:sung verses?|singing (?:the )?verses?|lead in (?:the )?verses?|"
                         r"verses? with vocals?)\b", text)
        hook_only = re.search(r"\b(?:(?:sung|vocal|wordless) (?:hook|refrain|chorus)|"
                              r"(?:hook|refrain|chorus) (?:vocals?|only)|instrumental verses?)\b", text)
        song = voices.active(plan) and (sung or tune and not hook_only and
                                       re.search(r"\b(?:vocals?|singer|singing)\b", text))
        solo = not voices.active(plan) and (re.search(r"\binstrumentals?\b", text) or tune)
        if (plan.get("playing") or {}).get("country") == "trap" and not re.search(
                r"\b(?:instrumentals?|lead in (?:the )?verses?)\b", text):
            # Keep the rap verse open even when a full song is requested.
            solo = False
        if (solo or song) and not voices.backing(text):
            result.append("verse_lead")
    return result


def active(plan, option="hook_dynamics"):
    if option == "hook_harmony" and active(plan, "open_hook"):
        return False
    return ((plan.get("design") or {}).get(option) == 1 and plan.get("density") != "original"
            and available(plan, option))


def sung_country(plan):
    """A country refrain defaults to held vowels and harmony, unless cuts were requested."""
    from . import tape_chops
    return (plan.get("style") == "country" and active(plan) and voices.active(plan)
            and plan["vocal_hook"].get("mode") == "refrain"
            and "counter" not in plan.get("edited_parts", ())
            and (voices.no_cuts(plan.get("idea"))
                 or not re.search(r"\b(?:chops?|chopped|stutters?)\b",
                                  tape_chops.WORDING.sub("", plan.get("idea") or ""), re.I)))


def change(plan, option, enabled):
    if not available(plan, option):
        raise ValueError("Choose a generated country song, a rap flow or an atmospheric beat.")
    design = dict(plan["design"])
    if enabled:
        design[option] = 1
    else:
        design.pop(option, None)
    return dict(plan, design=design)


def profile(plan):
    if beat_switch.supported(plan):
        return "late" if plan.get("rap") else "push"
    return ((plan.get("playing") or {}).get("country") or flow.mode(plan)
            or ("late" if plan.get("direction") == "haze" else "float"))


def chord_colors(style, scale, progression, qualities):
    """Keep the warm extensions without a sustained flat ninth over the sub."""
    out = []
    for degree, quality in zip(progression, qualities):
        interval = theory.degree_pitch(0, scale, degree+1)-theory.degree_pitch(0, scale, degree)
        if interval == 1:
            if quality in ("9th", "sus2") or quality == "auto" and style in ("rnb", "lofi", "pluggnb"):
                quality = "7th"
            elif quality == "auto" and style in ("trap", "melodic_trap", "drill") and degree % 7 in (0, 4):
                # Auto normally suspends the third on these degrees. In
                # Phrygian let the half step move *between* chords instead.
                quality = "triad"
        out.append(quality)
    return out


def held_voicing(plan, keys):
    """Turn an arpeggio into a sustained chord without stacking its octave on the seventh."""
    if (plan.get("chord_rhythm") not in ("arp", "broken")
            or (plan.get("design") or {}).get("chord_spacing") != 1
            or not active(plan) or "chords" in plan.get("edited_parts", ())
            or not any(k+1 in keys or k+13 in keys for k in keys)):
        return keys
    # The upper root can be a deliberate passing note in a broken chord.
    # When the arranger holds the entire figure, the left hand already has
    # that root. Place each pitch class once and retain the color tone.
    unique = {}
    for m in sorted(keys):
        unique.setdefault(m % 12, m)
    shape = tuple(unique.values())
    options = interplay._voicings(shape, min(45, shape[0]), False, True)
    if not options:
        return list(shape)
    return sorted(min(options, key=lambda item: item[1])[0])


def bass_approach(plan, notes, chord, dest):
    """Resolve an automatic pickup by step without holding a flat ninth below the band."""
    if (len(notes) < 2 or not chord or plan["rhythm"]["bass"] != "auto"
            or {"bass", "drums", "chords"}.intersection(plan.get("edited_parts", ()))
            or not active(plan)):
        return notes
    if country_trap.active(plan):
        return country_trap.pickup(plan, notes, chord, dest)
    if plan["style"] == "country" and not plan["rhythm"]["sub"]:
        from . import country
        return country.connect_bass(plan, notes, chord, dest)
    t, d, m, v, slide = notes[-1]
    # An approach from above a repeated Phrygian tonic can leave two
    # adjacent low notes sounding together for an entire beat. Approach
    # from below instead, leaving short turns and actual slides intact.
    above = (plan["design"].get("modal_turns") == 1 and plan["scale"] == "phrygian"
              and dest == 0 and notes[0][2] % 12 == plan["root"] and (m-1) % 12 == plan["root"]
              and d*15/plan["bpm"] >= .24)
    if (plan["design"].get("night_resolution") == 1 and plan["design"].get("finger_bass") == 1
            and not (plan.get("fixed_harmony") or plan.get("custom_sections"))):
        # A repeated minor chord can also be iii in a major key. Approach
        # from below while the guitar's open root is still sounding.
        anchor = theory.degree_pitch(plan["root"], plan["scale"], dest) % 12
        above |= (notes[0][2] % 12 == (m-1) % 12 == anchor and anchor in chord and d*15/plan["bpm"] >= .24)
    if (t < 9 or slide is not None or d < 1.25 or m % 12 == notes[0][2] % 12
            or not above and (m+1) % 12 not in chord):
        return notes
    root = theory.degree_pitch(plan["root"], plan["scale"], dest) % 12
    previous = notes[-2][2]
    target = phrases.nearest(m, {root}, 29, 48)
    if abs(target-m) > 3:
        # A bridge pickup can be the leading tone to D3 even though the
        # actual downbeat is D2. Resolve on the incoming string when that
        # upper neighbor would rub against the seventh of the held chord.
        if not plan["design"].get("finger_bass") or not 1 <= (root-m) % 12 <= 2:
            return notes
        target = 29 + (root-29) % 12
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    # Use the other diatonic neighbor. Keep the octave close to the last
    # bass stroke, including at the bottom of the playable register.
    options = [n for n in range(max(29, target-2), min(48, target+2)+1)
               if n != target and n % 12 in scale and (n+1) % 12 not in chord
               and not (above and n % 12 == m % 12)]
    if (plan["design"].get("finger_bass") and abs(target-m) > 3 and root in chord
            and (root+1) % 12 not in chord and all(n == previous for n in options)):
        options.append(target)
    if not options:
        # At F1 the lower neighbor would be below the sub's range. Anticipate
        # the next root, or play a nearby chord tone when it is already held.
        # Keep the attack with the kick and leave the following octave intact.
        options = [n for n in range(max(29, target-5), min(48, target+5)+1)
                   if (n == target or n % 12 in chord) and (n+1) % 12 not in chord]
        if not options:
            return notes
    approach = min(options, key=lambda n: (n == previous, abs(n-target), abs(n-previous)))
    if abs(approach-previous) > 12:
        # The downbeat may fall in a different octave. Let the bass walk
        # from the previous position and change octave on the strong beat.
        approach = phrases.nearest(previous, {approach % 12}, 29, 48)
    return [*notes[:-1], (t, d, approach, v, slide)]


def _near(pitch, chord, avoid):
    return phrases.nearest(pitch, chord - {avoid % 12} or chord, 55, 81)


def _release(notes, stop, swing, bpm):
    """Keep a delayed attack on this side of the next downbeat or vocal entry."""
    out = []
    for i, (t, d, m, v) in enumerate(notes):
        end = min(stop, notes[i+1][0]) if i+1 < len(notes) else stop
        room = end - drums.apply_swing(t, swing)
        if room >= .4:
            # A late sixteenth at double time needs most of the remaining
            # subdivision. Shorten the gap before sacrificing the attack.
            gap = min(.08, max(.01, room-.05*bpm/15))
            out.append((t, round(min(d, room-gap), 4), m, v))
    return out


def _connect(notes, chord, scale, previous, low=55, high=81, *, close=False):
    """Keep the contour while smoothing large leaps and resolving long passing tones."""
    out = []
    for j, (t, d, m, v) in enumerate(notes):
        prior = out[-1][2] if out else previous
        last = j == len(notes)-1
        held = d > 2.65
        pool = chord if held or last or not j or not t % 4 else scale
        # Keep an intentional octave across a breath. Inside a phrase, favor
        # a closer inversion and recover in the opposite direction after a leap.
        if ((prior is not None and abs(m-prior) > 7) or m < low or m > high
                or held and m % 12 not in chord):
            following = None if last else notes[j+1][2]
            def cost(note):
                leap = abs(prior-note) if prior is not None else 0
                after = abs(following-note) if following is not None else 0
                return (abs(note-m)*.65 + 2.2*max(0, leap-5) + .84*max(0, after-6)
                        + 3.8*(note == prior) + 2.2*(note == following))
            candidates = [p for p in range(low, high+1) if p % 12 in pool]
            if close and prior is not None:
                # A held pickup can run almost to the downbeat. Stay
                # within a fifth even when the next pitch is much lower.
                candidates = [p for p in candidates if abs(p-prior) <= 7] or candidates
            if candidates:
                m = min(candidates, key=cost)
        out.append((t, d, m, v))
    return out


def _same_note(line, chord, scale, held):
    """A repeated target can be a tie or a short approach into the chord."""
    out = []
    for t, d, m, v in line:
        if out and m == out[-1][2] and t - out[-1][0] - out[-1][1] < 1.:
            s, length, _, w = out[-1]
            if held and t+d-s <= 9:
                out[-1] = (s, t+d-s, m, max(v, w))
                continue
            if length <= 2.1 and len(out) >= 2:
                # Walk to the intended accent without repeating either neighbor.
                last = out[-2][2]
                sign = 1 if last <= m else -1
                choices = scale - {m % 12, last % 12}
                passing = phrases.nearest(m-2*sign, choices or chord, 55, 81)
                out[-1] = (s, length, passing, max(1, w-7))
            else:
                m = _near(m + (3 if m < 66 else -3), chord, m)
        out.append((t, d, m, v))
    return out


def _instrumental(plan, bar, chord, line, scale, previous):
    """Recall the opening accent, leave a breath and develop the second four."""
    if not line or bar.role not in CHORUS or not chord or flow.slot(bar) == 0:
        # Keep the opening bar in the editor, every hook and the source take
        # identical. The following seven bars develop that same cue.
        return line
    if (plan["style"] == "rnb" and not plan.get("direction") and plan["loop_bars"] == 4
            and not bar.visit and bar.i < 4):
        # An expanded four-bar R&B loop is the opening call. Develop its
        # repeat, keeping the approved four bars intact when building a song.
        return line
    sound = plan["sounds"]["melody"]
    if sound == "live:banjo":  # the five-string roll already has a right hand
        return line
    key = profile(plan)
    slow = key in ("brushes", "late", "float") or sound == "live:pedalsteel"
    country = plan["style"] == "country"
    sparse = plan.get("take") == "Space" or plan.get("density") == "open"
    drive = plan.get("take") == "Bounce" or plan.get("density") == "full"
    i = flow.slot(bar)
    seed = plan["arrangement_seed"]
    # Keep the opening riff recognizable, including its shared kick accent.
    # On the answer, the player releases early for the next singer or instrument.
    notes = _same_note(line, chord, scale, slow or country and not drive)
    limit = bar.cut
    if i % 2:
        limit = min(limit, (8 if sparse else 10 if slow else 12) + (1 if drive else 0))
        if bar.final_hook and bar.last:
            limit = min(bar.cut, 13.5)
        elif (sparse and bar.role == "Hook" and len(notes) == 1 and notes[0][0] == 8
              and plan.get("rap") and beat_switch.reprise(plan)):
            # A delayed, held answer can begin right on the half-time clap.
            # Let it sound briefly before the player on beat four replies.
            limit = min(bar.cut, 10.5)
        notes = [n for n in notes if n[0] < limit-.6]
        if (not notes and country and bar.final_hook and i == 3 and not sparse
                and plan["design"].get("country_cadence") == 1 and limit >= 9):
            # The returning solo quotation can start after the slow player's
            # cutoff. Anticipate it by one beat and keep the fill on beat four.
            t, d, m, v = line[-1]
            notes = [(min(t-4, 6), d, m, v)]
        if slow and len(notes) > 2 and not drive:
            # Hold the destination instead of picking every subdivision.
            notes = [notes[0], notes[-1]]
            t, _, m, v = notes[0]
            notes[0] = (t, notes[1][0]-t-.25, m, v)
        if notes:
            t, d, m, v = notes[-1]
            if i in (3, 7) or slow:
                m = phrases.nearest(m, chord, 55, 81)
                d = min(limit-t-.22, max(d, 5.6 if slow else 3.6))
            notes[-1] = (t, d, m, max(1, v-(3 if slow else 1)))
    elif key == "push" and i in (2, 4, 6) and len(notes) >= 3:
        # Keep the piano double on the first call. Answer with a different
        # ending on either side of the half-time clap.
        a, b = notes[-2:]
        if i == 2 and not drive or i == 4 and sparse:
            t, d, m, v = a
            notes[-2:] = [(t, min(6., b[0]+b[1]-t), phrases.nearest(m, chord, 55, 81), v)]
        elif i == 4:
            # Anticipate the second half, leaving the first kick exposed.
            notes = notes[1:]
        else:
            start, _, m, v = b
            t = min(13, max(9, start+(-1 if (seed+bar.visit) % 2 else 2)))
            if t-a[0] >= 1.6:
                notes[-1] = (t, min(2.6, limit-t-.31), _near(m, chord, a[2]), min(112, v+6))
            if notes[0][2] == notes[1][2]:
                t, d, m, v = notes[1]
                pool = scale - {m % 12, notes[2][2] % 12}
                notes[1] = (t, d, phrases.nearest(m+2, pool or chord, 57, 80), max(1, v-9))
    elif i == 4 and not drive and len(notes) >= 3:
        # The return starts with the *second* accent in a late-entry beat.
        # A country chorus picks the high string and lets it ring instead.
        if key == "late" or (key == "float" and (bar.visit + seed) % 2):
            notes = notes[1:]
        elif country or slow:
            t, _, m, v = notes[-2]
            goal = phrases.nearest(m+2, chord, 55, 79)
            notes[-2:] = [(t, min(7.65, limit-t-.25), goal, min(110, v+5))]
    elif i == 6 and len(notes) > 1 and not sparse:
        # Carry the contour to a different chord member before the cadence.
        # Respect the instrument's upper range and the original hook register.
        first = notes[0][2]
        direction = 1 if first < 71 else -1
        target = _near(first+direction*3, chord, first)
        delta = target-first
        if abs(delta) <= 5:
            # A shuffled downstroke can ring until a very late upstroke.
            # Keep the strong beats of the transposed line on the changes;
            # leave the offbeats free to pass through the rest of the scale.
            shuffle = key == "shuffle" and plan["design"].get("country_harmony") == 1
            notes = [(t, d, phrases.nearest(m+delta, chord if j in (0, len(notes)-1)
                                             or shuffle and t % 4 == 0 else scale, 55, 81), min(112, v+3))
                     for j, (t, d, m, v) in enumerate(notes)]
    elif i == 2 and slow and len(notes) >= 3 and not drive:
        # Let the room finish the call. The first two attacks remain the cue.
        t, _, m, v = notes[1]
        notes = [notes[0], (t, min(6.6, limit-t-.2), phrases.nearest(m, chord, 55, 81), v)]
    modal = plan["design"].get("modal_turns") == 1
    fingered = (plan["design"].get("finger_bass") == 1 and plan["design"].get("harmony_performance") == 1)
    if i == 6 and (modal or fingered) and "chords" not in plan.get("edited_parts", ()):
        # Transposing the answer can turn a small return into a tritone
        # down to the flat ninth and back. Use a chord member within a
        # fourth of the outer notes. Leave passing steps and grace notes alone.
        for j in range(1, len(notes)-1):
            t, d, m, v = notes[j]
            outer = notes[j-1][2]
            if (outer == notes[j+1][2] and (abs(outer-m) >= 4 or fingered and d*15/plan["bpm"] >= .28)
                    and d >= 1.5
                    and m % 12 not in chord and (m-1) % 12 in chord):
                choices = [k for k in range(max(55, outer-5), min(81, outer+5)+1)
                           if k % 12 in chord and (k-outer)*(m-outer) > 0]
                if choices:
                    notes[j] = (t, d, min(choices, key=lambda k: abs(m-k)), v)
    notes = _same_note(notes, chord, scale, not drive)
    if (fingered and plan["design"].get("night_resolution") == 1 and not plan.get("fixed_harmony")
            and "chords" not in plan.get("edited_parts", ()) and bar.visit and len(notes) > 2):
        # On a returning phrase the upper neighbour of the fifth can
        # become a long slide into the seventh instead of resolving back.
        # Give the fifth to the melody as the bass comes up to meet it.
        for j in range(1, len(notes)-1):
            t,d,m,v = notes[j]
            if (m % 12 not in chord and (m-1) % 12 in chord and (m-bar.root_pc) % 12 == 8
                    and notes[j+1][2] == m+2 and m < notes[j-1][2] <= m+5 and d*15/plan["bpm"] >= .3):
                notes[j] = t,d,m-1,v
    if country or i in (2, 4, 6, 7):
        notes = _connect(notes, chord, scale, previous, 60 if sound == "live:harmonica" else 55,
                          79 if country else 81)
    swing = drums.swing_for(plan)
    if (i % 2 and (fingered and bar.visit or flow.mode(plan) and i % 4 == 3)
            and plan["design"].get("harmony_performance") == 1 and not plan.get("fixed_harmony")
            and plan["scale"] in ("major", "minor") and "chords" not in plan.get("edited_parts", ())):
        notes = phrases.resolve_neighbor(notes, chord, swing, plan["bpm"])
    elif (plan["design"].get("night_pocket") == 1 and plan["scale"] in ("major", "minor")
          and not plan.get("fixed_harmony") and "chords" not in plan.get("edited_parts", ())):
        # A transposed answer can introduce a new upper neighbor even when
        # the written opening stayed on chord tones.
        notes = phrases.resolve_neighbor(notes, chord, swing, plan["bpm"], root=bar.root_pc)
    return _release(notes, limit, swing, plan["bpm"])


def _fill_rhythm(plan, bar, start, stop, instrument, seed, swing):
    """Play a short pickup or a longer answer in the space the lead actually left."""
    i = flow.slot(bar)
    # Bring the first pickup back in bar six. Give the cadence a separate
    # ending instead of playing the same three quick plucks at every gap.
    tag = seed + bar.visit + (seed//7 if i % 4 == 3 else 0) + 2*bar.final_hook
    pace = profile(plan)
    if instrument == "live:pedalsteel":
        cells = ((0, 3), (0, 4), (1,), (0,), (0, 3), (2,))
        minimum = 1.85
    elif instrument == "live:banjo" and pace == "train":
        cells = ((0, 1, 2), (0, 2), (0, 1, 3), (1, 2), (0, 2, 3), (0, 2, 4))
        minimum = .72
    elif pace == "brushes":
        cells = ((0, 3), (0, 2), (1, 3), (0, 3, 5), (0, 4), (2, 4))
        minimum = 1.5
    else:
        cells = ((0, 2), (0, 2, 4), (1, 3), (0, 3, 5), (2, 4), (0, 3))
        minimum = 1.35
    cell = cells[tag % len(cells)]
    if i == 3 and stop-start >= 6 and instrument != "live:pedalsteel":
        # Leave the high string ringing or end with a short third pluck.
        cell = ((0, 2, 4), (0, 3), (1, 3, 5), (0, 2), (2, 4), (0, 3, 5))[seed//13 % 6]
    if plan.get("take") == "Space" or plan.get("density") == "open":
        cell = cell[:1]
    beats = [start+t for t in cell if stop-drums.apply_swing(start+t, swing) >= minimum]
    return beats or [start]


def _country_pickup(plan, bar, chord, line):
    """Keep a passing flat ninth brief over the root or alternating fifth."""
    if (len(line) < 3 or bar.root_pc is None or plan["design"].get("country_cadence") != 1
            or plan.get("fixed_harmony") or "chords" in plan.get("edited_parts", ())):
        return line
    swing = drums.swing_for(plan)
    sec = 15/plan["bpm"]
    result = list(line)
    for j in range(1, len(line)-1):
        t, d, m, v = line[j]
        u, _, dest, _ = line[j+1]
        if m % 12 in chord or dest % 12 not in chord or d*sec < .23 or u-t-d > .7:
            continue
        interval = (m-bar.root_pc) % 12
        # When a fiddle answers over a minor chord, the sixth can hang
        # against the alternating fifth on beat three. Keep the step down
        # and play it as a pickup. Follow the chart, so a bass edit doesn't
        # move the bow or change what the user heard in the audition.
        if interval != 1 and not (plan["design"].get("country_suspensions") == 1
                                  and interval == 8 and dest == m-1 and 8 <= t < 12):
            continue
        # A shuffle upstroke can be twice the length of the following note.
        # Keep the accents on either side, including an offbeat destination.
        for step in (1., 1.5, .75, .5):
            pick = u-step
            room = u - drums.apply_swing(pick, swing)
            if pick > t and .075 <= (room-.08)*sec <= .19:
                result[j] = (pick, round(room-.08, 4), m, v)
                break
    return result


def _country_reply(plan, bar, chord, line, player, scale, sung):
    """Answer a sung or picked line with a two- or three-note country fill."""
    if not player or not line or not chord or bar.cut < 4:
        return player
    if bar.role not in (*CHORUS, "Verse", "Pre-Hook", "Intro", "Outro", "Bridge"):
        return player
    mode = profile(plan)
    sparse = plan.get("take") == "Space" or plan.get("density") == "open"
    i = flow.slot(bar)
    if sparse and i % 4 == 1 and not bar.final_hook:
        return []
    # Reserve enough time for the consonant, bow change and room decay.
    guard = max(.45, plan["bpm"]*.006)
    swing = drums.swing_for(plan)
    played = []
    for t, d, *_ in line:
        onset = drums.apply_swing(t, swing)
        end = drums.apply_swing(t+d, swing) if sung else onset+d
        played.append((onset, end-onset))
    windows = []
    for first, stop in interplay._rests(played, bar.cut, guard):
        if not first and not sung and stop < 5:
            continue
        start = next((t for t in range(16) if drums.apply_swing(t, swing) >= first), None)
        if start is not None and stop-drums.apply_swing(start, swing) >= 1.45:
            windows.append((start, stop))
    if not windows:
        return []
    start, stop = max(windows, key=lambda pair: pair[1]-pair[0]+int(pair[0] > 0))
    if start % 2 and stop-start > 3.6:
        start += 1
    if not start and i % 2 and stop > 6:
        start += 2
    if stop-start > 8 and bar.role != "Bridge":
        start = max(start, int(stop-7)//2*2)
    room = stop-start
    seed = plan["design"].get("reply_seed", plan["arrangement_seed"])
    instrument = plan["sounds"]["melody" if sung else "counter"]
    fast = mode == "train" or instrument in ("live:banjo", "live:twang")
    roll = instrument == "live:banjo" and mode == "train" and room >= 2.7 and not sparse
    pace = 1 if roll else 3 if mode == "brushes" and not fast and room > 5.4 else 2
    count = 1
    if not sparse and room >= pace+(1.1 if fast else 1.35):
        count += 1
    if not sparse and room >= 2*pace+(.75 if roll else 1.5) and (fast or i % 4 == 3 or bar.final_hook):
        count += 1
    if instrument == "live:pedalsteel":
        # Give a volume-pedal entrance time to bloom between sung phrases.
        count = 2 if room >= 4.5 and not sparse else 1
        pace = 3 if room >= 6 else 2
    beats = [start + pace*j for j in range(count)]
    if plan["design"].get("phrase_rhythm") == 1:
        beats = _fill_rhythm(plan, bar, start, stop, instrument, seed, swing)
        start, count = beats[0], len(beats)
    # Echo the actual interval on the way down. Vary its direction with
    # the returning phrase. The last note always belongs to the chord.
    sign = -1 if interplay._interval(line, start) >= 0 else 1
    if (bar.visit+i//2+seed//3) % 2:
        sign = -sign
    center = player[0][2] + (0, -2, 2, 4)[(seed+bar.visit) % 4]
    goal = phrases.nearest(center, chord, 59, 78)
    first = _near(goal-sign*(4 if count < 3 else 5), chord, goal)
    pitches = [goal] if count == 1 else [first, goal]
    if count == 3:
        near = scale - {goal % 12, first % 12}
        pitches.insert(1, phrases.nearest((first+goal)/2, near or chord, 57, 80))
        if ((country_trap.active(plan) or plan["design"].get("country_harmony") == 1)
                and pitches[1] == goal+1 and pitches[1] % 12 not in chord):
            # Give the bass its kick, then pick the upper neighbour just
            # before the landing. Preserve both ends of the reply.
            landing = drums.apply_swing(beats[2], swing)
            length = landing-drums.apply_swing(beats[1], swing)
            pickup = beats[2]-1
            room = landing-drums.apply_swing(pickup, swing)
            if length >= .24*plan["bpm"]/15 and room >= .08+.06*plan["bpm"]/15:
                beats = [beats[0], pickup, beats[2]]
    result = []
    for j, (t, m) in enumerate(zip(beats, pitches)):
        end = j+1 == count
        gate = min(5.8 if mode == "brushes" else 4.4, stop-t-.14) if end else beats[j+1]-t-.09
        v = (81 if sung else 78) + 4*bar.final_hook - 6*(count == 3 and j == 1)
        if bar.role in ("Verse", "Intro", "Outro"):
            v -= 9
        result.append((t, gate, m, v))
    return _release(_country_pickup(plan, bar, chord, result), stop, swing, plan["bpm"])


def phrygian_turn(line, root, chord, bpm):
    """Let the flat second speak briefly above a held root, then resolve.

    Durations of instrumental notes already refer to the played clock.
    A grace note keeps its attack; a held ending settles on a chord tone.
    The same rule applies to the written call and to later verse quotes.
    """
    if not line or root not in chord or (root+1) % 12 in chord:
        return line
    result = []
    for j, (t, d, m, v) in enumerate(line):
        if (m-1) % 12 == root and d*15/bpm >= .19:
            previous = result[-1][2] if result else None
            end = line[j+1][2] if j+1 < len(line) else None
            if end is not None and 0 < abs(end-m) <= 2:
                # Allow a little extra decay for a harp or ringing key.
                d = round(.148*bpm/15, 4)
            else:
                choices = [n for n in range(max(55,m-5), min(81,m+5)+1)
                           if n % 12 in chord and n not in (previous, end)]
                if choices:
                    m = min(choices, key=lambda n: (abs(n-m), n))
                else:
                    d = round(.148*bpm/15, 4)
        result.append((t, d, m, v))
    return result


def passing_turn(line, root, chord, swing, bpm):
    """Keep a descending slur connected; a rising pickup gets a shorter attack."""
    if not line or root not in chord:
        return line
    resolved = phrases.resolve_neighbor(line, chord, swing, bpm, root=root)
    return phrygian_turn(resolved, root, chord, bpm)


def _modal_fill(line, chord, bpm):
    """A picked fill can sustain into the alternating fifth on beat three."""
    result = []
    for t,d,m,v in line:
        if m % 12 not in chord and (m-1) % 12 in chord and d*15/bpm >= .175:
            # Keep the pitch, even on the characteristic flattened second.
            # The player damps the string before the bass comes forward.
            d = round(.135*bpm/15, 4)
        result.append((t, d, m, v))
    return result


def _passing_length(t, swing, bpm):
    """Longest subdivision up to 200 ms between two sung attacks."""
    onset = drums.apply_swing(t, swing)
    return next((d for d in (1.5, 1., .75, .5)
                 if drums.apply_swing(t+d, swing)-onset <= .2*bpm/15), .5)


def modal_pickups(plan, notes):
    """Fit sustained pickups to the mode before arranging vocal harmonies.

    Keep the opening, the piano roll and every chorus in agreement. Use
    the chord as written so a different bass performance can't move a
    singer. A short Phrygian second still has its characteristic pull.
    """
    if (not notes or not supported(plan) or plan.get("density") == "original"
            or {"chords", "counter"}.intersection(plan.get("edited_parts", ()))):
        return notes
    harmony = phrases.harmony(plan["chords"], plan["loop_bars"])
    swing = drums.swing_for(plan)
    diatonic = plan["design"].get("vocal_pickups") == 1
    slow_duet = (plan.get("vocal_hook") or {}).get("duet_cue") is not None
    country_mode = (plan["style"] == "country" and plan["design"].get("modal_turns") == 1
                    and not plan.get("fixed_harmony"))
    out = list(notes)
    for i in range(len(out)-1):
        t, d, m, v = out[i]
        u, length, dest, velocity = out[i+1]
        if t//16 != u//16 or dest == m:
            continue
        chord = harmony[int(t//16)]
        if m % 12 in chord or (m-1) % 12 not in chord:
            continue
        held = drums.apply_swing(t+d, swing)-drums.apply_swing(t, swing)
        if held < max(1.25 if diatonic or slow_duet or country_mode else 1.8, .24*plan["bpm"]/15):
            continue
        progression = plan["progression"]
        degree = progression[int(t//16) % len(progression)]
        root = theory.degree_pitch(plan["root"], plan["scale"], degree)
        if diatonic:
            # On a ballad even a dotted sixteenth can hang over the bass
            # for 300 ms. Protect the quick notes of a run and the written
            # fourth resolving to the third; the bassist hears that cue.
            # A country bassist alternates the root and fifth. Only prepare
            # the fifth if the singer holds across beat three. A pickup above
            # the root follows the actual verse or bridge chord below.
            if plan["style"] == "country":
                if (m-root) % 12 != 8 or t % 16 + d < 8 + .24*plan["bpm"]/15:
                    continue
            elif (m-root) % 12 != 1:
                continue
        previous = out[i-1][2] if i and out[i-1][0]//16 == t//16 else None
        if dest == m-1:
            if country_mode and (m-root) % 12 in (1, 8):
                # A country duet often breathes between the pickup and
                # the run. Keep the breath and the rhythm of the run. On
                # connected syllables give the time back to the arrival.
                anchor = t if (m-root) % 12 == 1 else max(t, 16*(t//16)+8)
                short = anchor-t + _passing_length(anchor, swing, plan["bpm"])
                if d > short:
                    out[i] = (t, short, m, v)
                    if abs(t+d-u) < .001:
                        out[i+1] = (round(t+short, 5), round(length+d-short, 5), dest, velocity)
                continue
            # Sing the appoggiatura, then settle into the sustained vowel
            # sooner. A turn from the root to its neighbour and back keeps
            # all three notes, the opening attack and the final release.
            turn = (not diatonic and previous == dest and (m-root) % 12 == 1
                    and abs(sum(out[i-1][:2])-t) < .001)
            run = (plan["design"].get("night_resolution") == 1 and (m-root) % 12 == 1
                   and not plan.get("fixed_harmony") and not plan.get("custom_sections"))
            if (abs(t+d-u) < .001 and (run or (previous is None or turn)
                    and (i+2 == len(out) or out[i+2][0]//16 != t//16))):
                short = min(d, _passing_length(t, swing, plan["bpm"]))
                out[i] = (t, short, m, v)
                out[i+1] = (round(t+short, 5), round(length+d-short, 5), dest, velocity)
            elif slow_duet and previous is None and (m-root) % 12 == 1 and u > t+d:
                # An isolated pickup before a run has its own breath. Leave
                # the run on the beat and release the vowel into that rest.
                out[i] = (t, min(d, _passing_length(t, swing, plan["bpm"])), m, v)
            continue
        pitch = phrases.sung_pickup(m, dest, previous, chord)
        if country_mode and pitch == m and (m-root) % 12 == 8:
            # In a 5–b6–b7–b6–5 turn, moving the sixth onto a chord tone
            # would repeat the previous syllable. Take a breath above the
            # alternating fifth, leaving the quick run on its own clock.
            anchor = max(t, 16*(t//16)+8)
            d = min(d, anchor-t+_passing_length(anchor, swing, plan["bpm"]))
        out[i] = (t, d, pitch, v)
    return out


def vocal_approach(plan, notes, chord, degree):
    """Land a long sung pickup on a consonance before the next syllable.

    The singer follows the written root, so a new bass fill or a muted stem
    cannot transpose the hook. A passing flat ninth is expressive; a vowel
    held there for most of a beat can obscure a minor chord underneath it.
    """
    if (len(notes) < 2 or not chord or not active(plan)
            or (plan.get("vocal_hook") or {}).get("mode") == "answer"
            or {"chords", "counter"}.intersection(plan.get("edited_parts", ()))):
        return notes
    root = theory.degree_pitch(plan["root"], plan["scale"], degree) % 12
    if root not in chord or (root+1) % 12 in chord:
        return notes
    result = list(notes)
    # A held offbeat on a shuffle can last almost half as long again as
    # written. The singer swings both ends of each syllable. Keep short
    # turns intact even when the previous syllable had a longer hold.
    modal = plan["design"].get("modal_turns") == 1
    diatonic = plan["design"].get("vocal_pickups") == 1
    slow_duet = modal and (plan.get("vocal_hook") or {}).get("duet_cue") is not None
    minimum = 1.25 if diatonic or slow_duet else 1.8 if modal else 2.4
    played = modal or plan["design"].get("swing_division") == 8 or diatonic
    swing = drums.swing_for(plan) if played else 0.
    for i, (t, d, m, v, role) in enumerate(notes):
        if role not in ("lead", "reply"):
            continue
        # A new pre-hook or bridge chord can put a held fourth or flat
        # sixth a semitone above the alternating third or fifth. Preserve
        # the suspension until beat three, just as in the source chorus.
        band = plan["design"].get("country_harmony") == 1
        sixth = ((diatonic or modal) and (m-root) % 12 == 8
                 and (plan.get("playing") or {}).get("country") != "trap")
        alternate = (band and ((m-root) % 12 == 5 or sixth) and m % 12 not in chord
                     and (m-1) % 12 in chord and drums.apply_swing(t+d, swing) >= 8 + .24*plan["bpm"]/15)
        if not alternate and (m-root) % 12 != 1:
            continue
        held = drums.apply_swing(t+d, swing)-drums.apply_swing(t, swing) if played else d
        if held < max(minimum, .24*plan["bpm"]/15):
            continue
        # Retain the cadence, the direction into it and any existing third
        # or sixth. Do not turn two slurred syllables into a repeated note.
        following = next((j for j, (u, _, _, _, r) in enumerate(notes) if r == role and u > t), None)
        if following is None or (notes[following][2] == m and not modal):
            continue
        dest = notes[following][2]
        previous = next((n for _, _, n, _, r in reversed(result[:i]) if r == role), None)
        stack = [n for j, (u, w, n, _, _) in enumerate(result)
                 if i != j and min(u+w, t+d)-max(u, t) > .05]
        # A bridge can transpose a neighbor into a flat ninth. Move the
        # resolution forward under the same harmony if both intervals sing.
        turn = (modal and previous == dest and dest == m-1 and
                all(abs(dest-k) in (3, 4, 5, 7, 8, 9, 12) for k in stack))
        if turn or ((diatonic or slow_duet or sixth) and dest == m-1 and (alternate or held < 2.4) and not stack):
            # On a bridge the singer can be approaching a different root
            # from the written hook. Lean into that same note sooner while
            # keeping the entire breath and its end in place.
            u, w, n, level, _ = result[following]
            anchor = max(t, 8) if alternate else t
            short = anchor-t + _passing_length(anchor, swing, plan["bpm"])
            if n == dest and -.001 <= u-t-d <= .25 and d > short:
                result[i] = (t, short, m, v, role)
                result[following] = (round(u+short-d, 5), round(w+d-short, 5), dest, level, role)
                continue
        if alternate and dest == m-1:
            continue
        if (diatonic and held < 2.4 and plan["style"] == "country" and not (band and i == 0 and dest > m)
                and (d < 2.4 or sum(r == role for *_, r in notes) > 2)):
            # Leave short three-note turns intact. A held offbeat followed
            # by just the landing can still be a full syllable on a shuffle.
            continue
        # On a reharmonized bridge, a held vowel and the short pickup
        # following it can both land a semitone above the new root. Give
        # the held note to a chord tone; keep the pickup and its timing.
        options = [k for k in range(max(56, m-3), min(77, m+3)+1) if k % 12 in chord
                   and (dest == m or (dest-k)*(dest-m) > 0) and abs(dest-k) <= max(5, abs(dest-m))
                   and (not played or previous is None or
                        k != previous and abs(k-previous) <= max(5, abs(m-previous)))
                   and all((k-n)*(m-n) > 0 and abs(k-n) in (3, 4, 5, 7, 8, 9) for n in stack)]
        if options:
            pitch = min(options, key=lambda k: (abs(k-m)+max(0, abs(dest-k)-3), abs(dest-k)))
            result[i] = (t, d, pitch, v, role)
    return result


def _harmony_window(note, held, swing):
    """Let a backing singer enter after a passing fret or lift before a held one."""
    t, d, pitch, v, role = note
    clashes = [(a, length) for a, length, k in held if abs(k-pitch) in (1, 13)]
    # Choose boundaries on the written clock. The guitar swings only its
    # pick, while both ends of a sung vowel follow the swing curve.
    ticks = [t, *(i/4 for i in range(int(t*4)+1, int((t+d)*4)+1) if i/4 < t+d), t+d]
    clock = [(u, drums.apply_swing(u, swing)) for u in ticks]
    windows = []
    for start, end in interplay._rests(clashes, clock[-1][1], .25):
        inside = [(u, at) for u, at in clock if start <= at <= end]
        if len(inside) > 1 and inside[-1][1]-inside[0][1] >= 1.1:
            windows.append((inside[-1][1]-inside[0][1], inside[0][0], inside[-1][0]))
    if not windows:
        return t, 0., pitch, v, role
    _, first, last = max(windows)
    return first, round(last-first, 5), pitch, v, role


def behind_solo(plan, notes, chord, lead, feature, *, degree=None):
    """Let a held vocal answer harmonize with the featured instrument."""
    if (not notes or not lead or not chord or not active(plan)
            or {"melody", "counter", "chords"}.intersection(plan.get("edited_parts", ()))):
        return notes
    mode = plan["vocal_hook"]["mode"]
    if not feature and mode not in ("hum", "chop"):
        return notes
    # Keep written answer pairs intact. A featured guitar solo, hum or
    # rhythmic vocal cut can instead take priority over the vowel pitch.
    sw = drums.swing_for(plan)
    held = [(drums.apply_swing(t, sw), d, m) for t, d, m, _ in lead]
    result = list(notes)
    for i, (t, d, m, v, role) in enumerate(notes):
        if d < 1.1:
            continue
        start, stop = drums.apply_swing(t, sw), drums.apply_swing(t+d, sw)
        sounding = [k for a, length, k in held if min(a+length, stop)-max(a, start) >= 1.05]
        if not any(abs(m-k) in (1, 13) for k in sounding):
            continue
        # Keep the singer on the same side of every simultaneous harmony.
        # Prefer a third or sixth to a unison and keep a grace note connected.
        stack = [n for j, (u, w, n, _, _) in enumerate(result)
                 if i != j and min(u+w, t+d)-max(u, t) > .05]
        neighbors = [n for u, w, n, _, r in result if r == role
                     and (abs(u+w-t) < .12 or abs(t+d-u) < .12)]
        def fits(n, leap=5):
            return (all(abs(n-k) not in (1, 13) for k in sounding)
                    and all((n-k)*(m-k) > 0 and abs(n-k) in (3, 4, 5, 7, 8, 9) for k in stack)
                    and all(abs(n-k) <= max(leap, abs(m-k)) for k in neighbors))
        register = range(max(57, m-5), min(77, m+5)+1)
        choices = [n for n in register if n % 12 in chord and fits(n)]
        if not choices and feature and degree is not None and len(chord) == 4:
            # A four-note ninth leaves out its fifth. A held singer can
            # supply it when neither the seventh nor the ninth fits the
            # solo and the other singer. Leave the keyboard shell alone.
            def pc(i):
                return theory.degree_pitch(plan["root"], plan["scale"], degree+i) % 12
            fifth = pc(4)
            if (fifth-pc(0)) % 12 == 7 and {pc(i) for i in (0, 2, 6, 8)} == chord:
                # A slow answer can drop a fifth into a held harmony. Keep
                # the tighter interval for quick slurs and passing notes.
                reach = 7 if d >= 4 and plan["vocal_hook"].get("duet_cue") else 5
                choices = [n for n in register if n % 12 == fifth and fits(n, reach)]
        if choices:
            def cost(n):
                return (abs(n-m) + sum(3 if n == k else 1 if abs(n-k) == 2 else 0 for k in sounding)
                        + sum(2 if n == k else .5*abs(n-k) for k in neighbors))
            result[i] = (t, d, min(choices, key=cost), v, role)
        elif feature and role in ("low", "high") and plan["design"].get("harmony_performance") == 1:
            result[i] = _harmony_window(result[i], held, sw)
    return [n for n in result if n[1] > 0]


def accompaniment(plan, score, chart):
    """Follow the final replies, after inversions, voicings and singer handovers."""
    if (not active(plan) or not score["chords"]
            or {"chords", "melody", "counter"}.intersection(plan.get("edited_parts", ()))):
        return
    fretted = bool(getattr(score["chords"], "fingers", None))
    if plan["sounds"]["chords"] == "live:strings" and plan["chord_rhythm"] not in ("stabs", "pulse"):
        from . import continuity
        if continuity.active(plan):
            # The bow player chooses its own interval and needs time to
            # speak. A keyboard-style early release would clip the attack.
            return
    broken = (plan.get("chord_rhythm") in ("broken", "arp")
              and (plan.get("design") or {}).get("chord_spacing") == 1)
    # The sequenced country arpeggio has its own picking accents. Leave
    # those unisons intact while still damping sustained dissonances.
    written_picking = (plan["style"] == "country" and not fretted
                       and plan.get("chord_rhythm") in ("broken", "arp")
                       and not (plan.get("playing") or {}).get("comp"))
    if plan["style"] == "country":
        if not fretted and plan["design"].get("harmony_performance") != 1:
            return
    elif plan.get("direction") == "night" or (plan.get("design") or {}).get("chord_spacing") == 1:
        if not (fretted or broken or interplay.active(plan, "voicing")):
            return
    else:
        return
    from . import performance
    ringing = plan["design"].get("ring_clearance") == 1
    # With Humanize off there is no player sustain to project. Swing
    # still moves the written attacks, independently of ring clearance.
    humanized = plan.get("humanize", .2) > 0
    performed = plan["design"].get("harmony_performance") == 1 and (ringing or not humanized)
    sw = drums.swing_for(plan) if performed else 0.
    # A swing offset followed by the guitarist's late release can leave
    # even a sixteenth sounding under a ballad pickup for a quarter second.
    ninth_limit = 1.2
    timed = performed and plan["design"].get("inner_releases") == 1
    if timed and plan["style"] == "rnb":
        # At ballad tempos a written sixteenth can last a quarter of a
        # second before sustain. Allow room for the pianist's pedal lift.
        ninth_limit = min(ninth_limit, .17*plan["bpm"]/15)
    elif performed and fretted:
        ninth_limit = min(ninth_limit, .20*plan["bpm"]/15)
    # The bass can carry the downbeat when a country singer leans a
    # semitone above a low open string. Keep an exposed thumb line intact.
    supported_bars = ({int(t//16) for t, d, *_ in score["bass"] if t % 16 == 0 and d >= 3}
                      if ringing and fretted and plan["style"] == "country" and voices.active(plan)
                      and "bass" not in plan.get("edited_parts", ()) else set())
    front = [[] for _ in chart]
    solos = set()
    for part in ("melody", "counter"):
        line = score[part]
        if ringing:
            solos.update(getattr(line, "solos", ()))
            line = performance.ringing_line(plan, part, line)
        sung = performed and part == "counter" and voices.active(plan)
        for t, d, m, v in line:
            at = drums.apply_swing(t, sw)
            if sung:
                d = drums.apply_swing(t+d, sw)-at
            front[int(t//16)].append((at-16*int(t//16), d, m, v))
    chords = score["chords"]
    if timed and plan["style"] == "rnb":
        # Start with the earliest entrance. Otherwise a late melody can
        # release a key first and hide its sustain under an earlier vowel.
        for voices_in_bar in front:
            voices_in_bar.sort()
    sustained = performance.ringing_line(plan, "chords", chords) if ringing else chords
    sung_keys = (not fretted and performed and (plan["style"] == "rnb" or timed and broken) and voices.active(plan)
                 and plan["design"].get("line_spacing") == 1)
    for j, (t, d, m, v) in enumerate(chords):
        i = int(t//16)
        # Solo markers protect the soloist. The inner voices of a keyboard
        # chord or guitar grip can still release beneath the solo.
        # A low thumb note is normally the foundation. In a solo with a
        # bass player, even that string can be damped under a held ninth.
        if not front[i]:
            continue
        # The low third of a guitar grip is an inner voice when the
        # guitarist already has a lower string ringing under the singer.
        inner_string = (m < 49 and performed and fretted and voices.active(plan)
                        and any(u//16 == i and u <= t < u+w-1.2 and k < m
                                for u,w,k,_ in chords[max(0,j-6):j]))
        # A low fifth under a singer can lift while the pianist holds
        # the root in the right hand. Protect an exposed left-hand root.
        inner_key = (sung_keys and m < 49 and m % 12 != chart[i][0].root_pc
                     and any(abs(t-u) < .35 and w >= 3 and k % 12 == chart[i][0].root_pc
                             for u,w,k,_ in chords[max(0,j-5):j+6]))
        if (m < 49 and not (inner_string or inner_key) and i not in supported_bars
                and (i not in solos or "bass" not in chart[i][2])):
            # An exposed bass note anchors a solo. A later thumb stroke
            # under a sung pickup can be brushed if a treble string is
            # already carrying the chord.
            if not (performed and fretted and i not in solos and t % 16 >= 2 and voices.active(plan)):
                continue
            ringing_above = any(u <= t < u+w-1.2 and k >= 50 and u//16 == i
                                for u,w,k,_ in chords[max(0,j-7):j])
            # A fingerpicked high string can also take over from the
            # thumb on the very next sixteenth beneath a sustained voice.
            follows = (plan["design"].get("vocal_pickups") == 1 and any(
                0 < u-t <= 1.2 and k >= 50 and u//16 == i and w >= 1.2 for u,w,k,_ in chords[j+1:j+4]))
            if not (ringing_above or follows):
                continue
        start = t % 16
        if performed:
            # Strummed notes share the swing of the first pick even if the
            # brush spans several milliseconds on either side of the beat.
            anchor = round(start) if fretted and humanized else start
            start += drums.apply_swing(anchor, sw)-anchor
        level = 1.
        extra = sustained[j][1]-d
        for u, length, pitch, _ in front[i]:
            held = min(start+d+extra, u+length) - max(start, u)
            if held <= 0:
                continue
            if abs(pitch-m) == 13 and held > ninth_limit:
                # Keep an expressive passing ninth. When both players
                # sustain it, let the inner voice give way to the lead.
                if u > start+.85:
                    d = min(d, round(max(.66, u-start-.12-extra), 4))
                else:
                    level = min(level, .72)
                    # A late restrike below a note already ringing for a
                    # beat needs a shorter brush at ballad tempos. Keep the
                    # color on the downbeat and damp just the inner key.
                    limit = 1.1
                    if timed and plan["style"] == "rnb":
                        limit = min(limit, max(.60, .158*plan["bpm"]/15))
                    if performed and plan["sounds"]["chords"] in ("live:strings", "live:cello"):
                        # A bow rings beyond the written gate. Let the ninth
                        # speak on the downbeat and lift beneath a sung third.
                        limit = min(limit, max(.66, .16*plan["bpm"]/15))
                    if performed and start-u >= 4:
                        limit = min(limit, max(.66, .135*plan["bpm"]/15.))
                    d = min(limit, d)
                extra = 0.
            elif not written_picking and pitch == m and m >= 55 and abs(start-u) < .36:
                level = min(level, .68)
            elif abs(pitch-m) == 1 and held > (.65 if timed and plan["style"] == "rnb" else .9):
                # Keep the grip. Brush the passing note if the lead is already
                # sounding, otherwise lift just before its entrance.
                if u > start+.6:
                    # At double time the last string of a wide strum needs
                    # time for its pick attack before the hand can damp it.
                    brush = max(.46, .052*plan["bpm"]/15) if performed and fretted else .46
                    d = min(d, round(max(brush, u-start-.12-extra), 4))
                else:
                    level = min(level, .59)
                    d = min(.82, d)
                extra = 0.
        chords[j] = (t, d, m, max(1, round(v*level)))


def arrange(plan, score, chart):
    """Work only on generated players. Preserve solo markers and singer roles."""
    develop = active(plan)
    carry = active(plan, "verse_lead")
    if (not develop and not carry) or not plan.get("melody"):
        return
    edits = plan.get("edited_parts", ())
    if "melody" in edits or "counter" in edits:
        return
    country = plan["style"] == "country"
    sung = voices.active(plan)
    quotes = (develop and not country and plan["design"].get("phrase_rhythm") == 1
              and "chords" not in edits)
    phrygian = (quotes and plan["design"].get("modal_turns") == 1 and plan["scale"] == "phrygian"
                 and not plan.get("fixed_harmony"))
    night = plan["design"].get("night_resolution") == 1 and plan["style"] == "rnb"
    neighbor = (quotes and plan["design"].get("line_spacing") == 1 and (flow.mode(plan) or night)
                and plan["scale"] != "phrygian" and not plan.get("fixed_harmony")
                and not plan.get("custom_sections"))
    modal_country = (country and develop and plan["design"].get("modal_turns") == 1
                     and not plan.get("fixed_harmony") and "chords" not in edits)
    reprise = develop and beat_switch.reprise(plan)
    if sung and not country and not quotes:
        # The rap singer has dedicated handovers in interplay and continuity.
        return
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    lanes = {}
    solos = set()
    for part in ("melody", "counter"):
        solos.update(getattr(score[part], "solos", ()))
        groups = [[] for _ in chart]
        for t, *row in score[part]:
            groups[int(t//16)].append((t % 16, *row))
        lanes[part] = groups
    from . import country as country_band, motif
    for index, (bar, chord, parts) in enumerate(chart):
        if index in solos or not parts & {"melody", "melody_soft"}:
            continue
        line = lanes["melody"][index]
        answer = lanes["counter"][index]
        prior = lanes["melody"][index-1] if index and bar.i else []
        previous = prior[-1][2] if prior else None
        if carry and bar.role == "Verse" and not sung:
            line = country_band.verse(plan, bar, chord, previous)
            lanes["melody"][index] = line
        elif quotes and bar.role == "Verse" and line and not answer:
            lanes["melody"][index] = motif.verse(plan, bar, chord, line)
        elif develop and not sung:
            line = _instrumental(plan, bar, chord, line, scale, previous)
            if (country and line and bar.role in CHORUS and flow.slot(bar)
                    and plan["design"].get("country_cadence") == 1
                    and plan["sounds"]["melody"] != "live:banjo"):
                    low = 60 if plan["sounds"]["melody"] == "live:harmonica" else 55
                    line = country_band.chorus_notes(line, prior, chord, low)
                    line = _country_pickup(plan, bar, chord, line)
            lanes["melody"][index] = line
        if (phrygian or neighbor) and (bar.role == "Verse" or bar.role in CHORUS and flow.slot(bar)):
            phrase = lanes["melody"][index]
            lanes["melody"][index] = (
                phrygian_turn(phrase, plan["root"], chord, plan["bpm"]) if phrygian else
                passing_turn(phrase, bar.root_pc, chord, drums.swing_for(plan), plan["bpm"]))
        if reprise and bar.role == "Hook":
            lanes["melody"][index] = beat_switch.answer(plan, bar, lanes["melody"][index], prior, chord, scale)
        if modal_country:
            lanes["melody"][index] = line = _modal_fill(line, chord, plan["bpm"])
        if country and not sung and (carry if bar.role == "Verse" else develop):
            from . import country_phrasing
            earlier = lanes["melody"][index-2] if bar.i >= 2 else []
            lanes["melody"][index] = line = country_phrasing.answer(plan, bar, chord, line, earlier)
        if not country or "counter" not in parts or not (develop or carry and bar.role == "Verse"):
            continue
        if sung:
            if carry and answer and bar.role == "Verse" and bar.i % 4 in (1, 3):
                line = line or [plan["melody"][0]]
            lanes["melody"][index] = _country_reply(plan, bar, chord, answer, line, scale, True)
            if (bar.role == "Hook" and not bar.i and index and chart[index-1][0].role == "Pre-Hook"
                    and plan["design"].get("reply_register") == 1 and index-1 not in solos
                    and "chords" not in edits and not plan.get("custom_sections")):
                from . import registers
                registers.pickup(plan, lanes["melody"][index-1], lanes["melody"][index])
        elif line and (bar.role in CHORUS or carry and bar.role == "Verse") and flow.slot(bar) % 2 and plan.get("counter"):
            source = answer or [plan["counter"][0]]
            lanes["counter"][index] = _country_reply(plan, bar, chord, line, source, scale, False)
        if modal_country:
            part = "melody" if sung else "counter"
            lanes[part][index] = _modal_fill(lanes[part][index], chord, plan["bpm"])
    for part in ("melody", "counter") if country and not sung else ("melody",):
        score[part][:] = [(i*16+t, *args) for i, group in enumerate(lanes[part])
                          for t, *args in group]


def exposed_line(plan, score, chart):
    """Carry the tune across bars which normally depend on a backing part."""
    if set(plan.get("edited_parts", ())).intersection(("melody", "counter")):
        return
    occupied = {int(t//16) for notes in score.values() for t, *_ in notes}
    if len(occupied) == len(chart):
        return
    # Use a fragment of this take on the same harmony. Keep scheduled
    # replies, syllables and any deliberately empty custom sections.
    sources = {}
    changed = set()
    for i, (bar, chord, parts) in enumerate(chart):
        if i in occupied or bar.cut < 2 or parts & {"bass", "chords", "drums"} or not chord:
            continue
        part = "melody" if {"melody", "melody_soft"} & parts else "counter"
        if part == "counter" and part not in parts:
            continue
        if part not in sources:
            source = plan.get(part) or plan.get("melody", ())
            grouped = [[] for _ in range(plan["loop_bars"])]
            for t, d, m, v in source:
                grouped[int(t//16) % len(grouped)].append((t % 16, d, m, v))
            sources[part] = [line for line in grouped if line]
        phrases_ = sources[part]
        if not phrases_:
            continue
        line = phrases_[(bar.i + bar.visit) % len(phrases_)]
        start = line[0][0]
        notes = []
        for t, d, m, v in line[:2 if bar.i % 2 else 3]:
            t -= start
            if t >= bar.cut-1 or notes and t-notes[-1][0] < 1.5:
                continue
            key = phrases.nearest(m, chord, 57, 76)
            if notes and key == notes[-1][2] and len(chord) > 1:
                key = phrases.nearest(m, chord - {key % 12}, 57, 76)
            notes.append((t, max(d, 3.), key, max(44, round(.84*v))))
        if notes:
            t, d, m, v = notes[-1]
            notes[-1] = (t, max(5., d), m, v)
        for t, d, m, v in _release(notes, bar.cut, drums.swing_for(plan), plan["bpm"]):
            score[part].append((16*i+t, d, m, v))
            if hasattr(score[part], "roles"):
                score[part].roles[16*i+t, m] = "cut" if plan["vocal_hook"]["mode"] == "chop" else "lead"
            changed.add(part)
    for part in changed:
        score[part].sort(key=lambda row: row[0])


def _pickup(line, backing, chord, offset, swing, stop, *, flexible=False, eighths=False):
    """Move the end of an early answer behind the vocal, in the same key and register."""
    targets = [(m, d, v) for t, d, m, v in line if m % 12 in chord]
    if not targets:
        return []
    last = targets[-1][0]
    if len(targets) > 1 and 0 < abs(targets[-2][0]-last) <= 5:
        targets = targets[-2:]
    else:
        targets = targets[-1:]
    # If a late kick already marks the pickup, land with the rhythm
    # section. Otherwise the player can come back in on beat four.
    landing = next((round(t-offset) for t, _, _, _ in backing
                    if 10 <= round(t-offset) <= 13), 12)
    # A syncopated inner voice can anticipate the handover by a
    # sixteenth. Let a slow R&B answer settle on the eighth-note grid.
    if eighths:
        landing = 2*round(landing/2)
    if flexible:
        backing = [(drums.apply_swing(t, swing), d, m, v) for t,d,m,v in backing]
    def place(at):
        answer = []
        for (m, d, v), step in zip(reversed(targets), (at, at-2)):
            start = offset + drums.apply_swing(step, swing)
            room = offset + (stop if not answer else at) - start - .32
            # Only quote pitches that are clear of sustained inner voices at
            # the new position. Never change a guitar grip to make space.
            for t, length, pitch, _ in backing:
                if abs(pitch-m) in (1, 13) and t+length > start:
                    room = min(room, t-start-.18)
            if room < 1.:
                break
            answer.append((offset+step, round(min(d, room, 3.5), 4), m, max(1, v-5)))
        return answer[::-1]
    best = place(landing)
    if flexible and len(best) < len(targets):
        # A late key change can occupy the bass pickup. Try the adjacent
        # eighths before dropping either end of the guide's cadence.
        for at in sorted((8, 10, 12, 14), key=lambda n: (abs(n-landing), abs(n-12))):
            if at != landing:
                option = place(at)
                if len(option) > len(best):
                    best = option
                if len(best) == len(targets):
                    break
    return best


def _overdub_windows(plan, bar, slot):
    """Choose a call and the space for its answer, in steps within each bar."""
    short = slot and not bar.final_hook
    if plan["design"].get("backing_windows") != 1:
        return (6 if short else 8), 9
    # Keep the same hand-off through the first two hooks. The answer
    # always leaves at least a bar between the two players. A long call
    # gets a later reply. Space takes keep the largest gap.
    if plan.get("take") == "Space" or plan.get("density") == "open":
        return (6 if short else 8), 10
    seed = plan["arrangement_seed"]
    if plan["style"] == "country":
        shapes = ((7, 8), (8, 10), (9, 10), (8, 9), (9, 9), (7, 9))
    else:
        shapes = ((7, 8), (8, 8), (8, 9), (9, 10), (10, 10), (8, 11))
    call, reply = shapes[(seed//5+seed//13+slot//4) % len(shapes)]
    return (max(6, call-2) if short else call), reply


def open_hook(plan, score, chart):
    """Quote the hook, then let the players answer between overdub lines.

    Apply this after voicing and phrasing so the cue, the rhythm section
    and every part outside the hook are the same when the guide comes back.
    A missing backing part must never turn a solo passage into empty bars.
    """
    if not active(plan, "open_hook"):
        return
    swing = drums.swing_for(plan)
    backing = {}
    for part in ("bass", "chords"):
        for note in score[part]:
            backing.setdefault(int(note[0]//16), []).append(note[:4])
    supported_bars = set(backing)
    cues, last, lines = {}, {}, {}
    for part in ("melody", "counter"):
        supported_bars.difference_update(getattr(score[part], "solos", ()))
        for note in score[part]:
            i, step = divmod(note[0], 16)
            i = int(i)
            last[i] = max(step, last.get(i, 0))
            if part == "melody":
                cues.setdefault(i, step)
                lines.setdefault(i, []).append(note)
    windows = {}
    delayed = {}
    for i, (bar, chord, _) in enumerate(chart):
        if bar.role not in CHORUS or i not in supported_bars:
            continue
        # A specific motif spans two bars. Let the full call speak once
        # before opening the arrangement for the singer's answer.
        director = plan.get("director") or {}
        if (bar.i < 2 and (director.get("opening") or director.get("riff"))
                and not plan.get("custom_sections") and "melody" not in plan.get("edited_parts", ())):
            continue
        slot = flow.slot(bar)
        # Keep the recognizable first gesture, including a late entrance.
        # Restate it more briefly on the second line until the final hook.
        if slot % 4 == 0:
            stop, _ = _overdub_windows(plan, bar, slot)
            start = 0
            stop = max(stop, cues.get(i, 0)+3.5)
            # A two-note call may start late. Keep its interval audible
            # in the first phrase while preserving a whole beat of rest
            # before the open second bar. Later calls stay shorter.
            if slot == 0 and plan["design"].get("song_pocket") == 1 and len(lines.get(i, ())) >= 2:
                second = lines[i][1][0] % 16
                if second <= 10 and second-cues[i] <= 6:
                    stop = max(stop, min(12., drums.apply_swing(second, swing)+2.))
        elif slot % 4 == 2:
            # A whole breath before the turnaround; let an existing pickup
            # through on beat four. Open the answer up on the last visit.
            start, stop = (8 if bar.final_hook else 12), 16
        else:
            start = 6 if slot % 4 == 3 else _overdub_windows(plan, bar, slot)[1]
            stop = 16
            if (slot % 4 == 3 and last.get(i, 0) < start and i in lines
                    and not {"melody", "counter"}.intersection(plan.get("edited_parts", ()))):
                # Many first hooks have no Counter. Keep a real cadence
                # even if the guide played its whole answer on beats 1–2.
                delayed[i] = _pickup(lines[i], backing[i], chord, i*16, swing, bar.cut,
                                     flexible=plan["design"].get("backing_windows") == 1,
                                     eighths=plan["style"] == "rnb" and plan["design"].get("studio_pocket") == 1)
        windows[i] = start, min(stop, bar.cut)
    for part in ("melody", "counter"):
        if part in plan.get("edited_parts", ()):
            continue
        kept = []
        for note in score[part]:
            t, d, m, v = note
            i = int(t//16)
            if part == "melody" and i in delayed:
                kept.extend(delayed.pop(i))
                continue
            window = windows.get(i)
            if not window:
                kept.append(note)
                continue
            start, stop = window
            local = t % 16
            if local < start:
                continue
            room = stop - drums.apply_swing(local, swing)
            if room >= d:
                kept.append(note)
            elif room >= .85:
                kept.append((t, round(room-.1, 4), m, v))
        score[part][:] = kept


def vocal_replies(plan, score, chart):
    """A rap hook can breathe between answers, even under stacked vocal cuts."""
    if (not active(plan) or plan["style"] == "country" or not voices.active(plan)
            or not interplay.active(plan, "replies")
            or plan["vocal_hook"]["mode"] in ("hum", "chop")):
        return
    answer = plan["vocal_hook"]["mode"] == "answer"
    high = (plan["design"].get("lead_register") == 1
            and plan["sounds"]["melody"] in ("live:glass", "live:ocarina"))
    if answer and plan["design"].get("harmony_performance") != 1:
        return
    singing = [[] for _ in chart]
    for t, d, pitch, _ in score["counter"]:
        singing[int(t//16)].append((t, d, pitch))
    track = score["melody"]
    solos = getattr(track, "solos", ())
    swing = drums.swing_for(plan)
    result = []
    key = profile(plan)
    projected = track
    if not answer and plan["design"].get("ring_clearance") == 1:
        from . import performance
        projected = performance.ringing_line(plan, "melody", track)
    for j, (t, d, m, v) in enumerate(track):
        index = int(t//16)
        bar = chart[index][0]
        lines = singing[index]
        if index in solos or not lines:
            result.append((t, d, m, v))
            continue
        on = drums.apply_swing(t, swing)
        if answer or bar.role not in CHORUS:
            # Keep the quiet riff underneath a sung pickup. Release it before
            # a voice moves a semitone away; if the singer is already there,
            # leave that syllable exposed. Check all the harmony singers too.
            extra = projected[j][1]-d
            end = on+d
            for attack, length, pitch in lines:
                start = drums.apply_swing(attack, swing)
                finish = drums.apply_swing(attack+length, swing)
                # The high soloist may play the neighbouring octave. Clear
                # the sung entrance before placing that part in its range.
                adjacent = abs(pitch-m) in (1, 13) or high and (pitch-m) % 12 in (1, 11)
                if (adjacent and min(end+extra, finish)-max(on, start) > .85
                        or not answer and pitch == m and abs(on-start) < .4):
                    if answer and start <= on:
                        # In call-and-response mode the instrumentalist still
                        # leads. Keep a short pick on an existing vowel.
                        end = min(end, on+.76)
                        continue
                    # A shorter pick also gets a shorter natural release.
                    # Leave the written gate alone when its existing margin
                    # already covers the scaled ringing time.
                    target = start-.26
                    ring = extra*max(0., min(1., (target-on)/d)) if d else 0.
                    end = min(end, target-(ring if ring > .26 else 0.))
                    extra = 0.
            if end == on+d:
                result.append((t, d, m, v))
            elif end-on >= .65:
                result.append((t, round(end-on, 4), m, v))
            continue
        # A long sung vowel may already have an intentional, consonant
        # backing note. Let it through, but never double the syllable attack.
        if any(abs(on-drums.apply_swing(a, swing)) < .4 for a, *_ in lines):
            continue
        i = flow.slot(bar)
        quiet = plan.get("density") == "open" or plan.get("take") == "Space"
        if i in (1, 5) and not bar.final_hook and (quiet or key in ("float", "late") and i == 1):
            # One of the two singers gets the whole line. On the last
            # refrain bring back the missing answer with a firmer attack.
            continue
        next_entry = min((drums.apply_swing(a, swing) for a, *_ in lines if a > t),
                         default=(index+1)*16)
        length = min(d, next_entry-on-.26, (index+1)*16-t-.08)
        if length >= (.95 if key in ("late", "float") else .48):
            level = 1.07 if bar.final_hook else .89 if i in (2, 6) else 1.
            result.append((t, round(length, 4), m, min(127, max(1, round(v*level)))))
    track[:] = result
