"""Arrange the backing around the performed hook. All times are sixteenths.

The stored notes remain the source take. These choices run on the shared score,
so changing a singer, chord, section or kick also updates its answering part.
"""
from __future__ import annotations

from functools import lru_cache
from itertools import pairwise, product
import math

from . import beat_switch, country_trap, guitar, phrases, theory, voices
from .drums import apply_swing, swing_for


STYLES = ("rnb", "trap", "melodic_trap", "boombap", "westcoast", "lofi",
          "pluggnb", "drill", "detroit")
OPTIONS = {"replies": "Instrument replies", "voicing": "Open chord voicings",
           "turns": "Kick and bass turns"}
_HOOKS = ("Hook", "Loop", "Loop A", "Loop B")
_WARM = ("rnb", "lofi", "boombap", "westcoast")


def supported(plan):
    if plan.get("direction") == "switch":
        return beat_switch.supported(plan)
    return (plan.get("style") in STYLES and plan.get("writing") == 1
            and bool(plan.get("rhythm")) and not plan.get("reference")
            and not plan.get("sketch")
            and (plan.get("rap") or {}).get("phrasing") != 1)


def available(plan, key):
    if not supported(plan):
        return False
    edits = plan.get("edited_parts", ())
    if key == "turns":
        return ("bass" not in edits and "drums" not in edits
                and plan.get("take") != "Space" and plan.get("energy", 1.) >= .75)
    if key == "voicing":
        # A plain sustained chord has no fret assignment. Leave the guitar
        # player's picked patterns, strums and explicit written choices alone.
        held = (plan.get("chord_rhythm") == "sustain" and not guitar.accompany(plan)
                and (plan.get("guitar") or {}).get("mode") == "auto")
        return ("chords" not in edits and (held or not guitar.active(plan, "chords"))
                and (plan.get("chord_rhythm") not in ("broken", "arp")
                     or bool((plan.get("playing") or {}).get("comp"))))
    if key == "replies":
        if plan.get("custom_sections"):
            if not any(role in _HOOKS and "counter" in parts and ("melody" in parts or "melody_soft" in parts)
                       for role, _, _, parts in plan["custom_sections"]):
                return False
        elif ((plan.get("guitar") or {}).get("solo") == "on" and guitar.soloist(plan)
              and (plan["length"] == "loop" or plan["length"] == "loop8" and not voices.active(plan))):
            # The solo occupies the only section with both instruments.
            return False
        return ("melody" not in edits and "counter" not in edits
                and (plan.get("vocal_hook") or {}).get("mode") != "hum")
    return False


def active(plan, key):
    cfg = plan.get("interplay") or {}
    return cfg.get("version") == 1 and bool(cfg.get(key)) and available(plan, key)


def reply_part(plan):
    """Which instrument is answering the lead, if any?"""
    if not active(plan, "replies"):
        return None
    if voices.active(plan):
        return None if plan["vocal_hook"]["mode"] in ("answer", "chop") else "melody"
    return "counter"


def space_take(plan):
    """A generated Space take can trade a line with the person recording."""
    return (plan.get("take") == "Space" and (plan.get("design") or {}).get("version") == 2
            and not plan.get("custom_sections") and available(plan, "replies"))


def space_melody(plan):
    """End the opening pair on one chord tone, leaving room before the riff returns."""
    notes = plan["melody"]
    if voices.active(plan) or not space_take(plan):
        return notes
    # A note beginning on beat two can ring well past beat three. Shorten
    # the actual release, and save the longer answer for the second phrase.
    first = next((n for n in notes if 16 <= n[0] < 22), None)
    tones = {m % 12 for t, _, m, _ in plan["chords"] if 16 <= t < 32}
    if not first or not tones:
        return notes
    t, duration, m, v = first
    pitch = phrases.nearest(m, tones, 55, 81)
    gate = 4.5 if plan["style"] in _WARM else 3.
    held = min(max(duration, gate), 23-apply_swing(t, swing_for(plan)))
    landing = (t, round(held, 4), pitch, v)
    return [n for n in notes if n[0] < 16] + [landing] + [n for n in notes if n[0] >= 32]


def switch(plan, key, enabled):
    """Absent settings mean the original arrangement, including in older files."""
    if not supported(plan) or (key != "all" and not available(plan, key)):
        raise ValueError("This backing option is unavailable for the current take.")
    result = dict(plan)
    cfg = dict(result.pop("interplay", {}))
    for option in OPTIONS if key == "all" else (key,):
        if enabled:
            cfg[option] = True
        else:
            cfg.pop(option, None)
    if any(cfg.get(k) for k in OPTIONS):
        result["interplay"] = dict(cfg, version=1)
    return result


def kick_accents(plan):
    """Timing and strength of the lead the drummer learned this groove from."""
    guide = plan["rhythm"].get("kick_guide")
    if guide is not None:
        return guide
    return ((t, d, v) for t, d, _, v in plan["melody"])


def kick_turn(plan, bar, kit, limit, next_role):
    """Keep the opening two-bar kick figure, then vary its last accent.

    Return the new accent separately so the bass player can approach the
    next harmony on it. Never fill a stop, a drummer's fill or a bass break.
    """
    if (not active(plan, "turns") or bar.role not in (*_HOOKS, "Verse")
            or limit < 11 or not any(v == "kick" for _, v, _ in kit)):
        return kit, None
    i = bar.i + (4 if bar.role == "Loop B" else 0)
    if i % 4 != 3 and (i % 8 != 5 or bar.role == "Verse" and not bar.visit):
        return kit, None
    if bar.role == "Verse" and not bar.visit and i < 4:
        return kit, None

    # Let the first lyric enter over a breath. Keep the hats and backbeat.
    early = [h for h in kit if h[1] != "kick" or h[0] < 9]
    if not any(v == "kick" for _, v, _ in early):
        return kit, None
    if bar.last and next_role == "Verse" and bar.role == "Hook":
        return early, None

    seed = plan["rhythm"]["seed"]
    warm = plan["style"] in _WARM
    choices = (10, 14, 11, 13) if warm else (11, 14, 10, 12, 13)
    turn = (seed // 11 + i // 2 + bar.visit + (bar.role == "Verse")) % len(choices)
    last = max(t for t, v, _ in early if v == "kick")
    swing = swing_for(plan)
    accents = [t for t, v, _ in early if v in ("clap", "snare", "rim")]
    candidates = [t for t in choices[turn:] + choices[:turn]
                  if apply_swing(t, swing) < limit - 1.2
                  and apply_swing(t, swing) - apply_swing(last, swing) >= 1.8
                  and all(abs(t-s) > .3 for s in accents)]
    if not candidates:
        return kit, None
    # Echo an offbeat from the original lead in the second half of the hook.
    src = i % plan["loop_bars"]
    lead = {round(t % 16) for t, *_ in kick_accents(plan) if t // 16 == src}
    t = next((s for s in candidates if i % 8 == 5 and s in lead), candidates[0])
    velocity = max(v for _, name, v in early if name == "kick")
    gain = .79 if bar.role == "Verse" else .92 if bar.final_hook else .86
    return sorted([*early, (t, "kick", max(1, round(velocity * gain)))]), t


def bass_turn(plan, low, pickup, degree, dest, limit):
    """Answer the main bass note, resolving by step or sliding into the next root."""
    if pickup is None or not low or plan["rhythm"]["bass"] != "auto":
        return low
    swing = swing_for(plan)
    onset = apply_swing(pickup, swing)
    before = [(t, round(min(d, onset-apply_swing(t, swing)-.12, pickup-t-.12), 4), m, v, g)
              for t, d, m, v, g in low if t < pickup]
    if not before:
        return low
    root = before[0][2]
    seed = plan["rhythm"].get("bass_seed", plan["rhythm"]["seed"])
    shift = min(60, max(-12, 12 * ((root-29)//12)))

    def pitch(d, near):
        pc = theory.degree_pitch(plan["root"], plan["scale"], d) % 12
        return phrases.nearest(near, {pc}, max(24, 29+shift), min(108, 52+shift))

    # Both rhythm players start a bar on the lowest root from F1 up, plus
    # any octave shift. The root closest to the last note may be an octave
    # above that downbeat, which makes a descending slide jump at the seam.
    target = pitch(dest, 29+shift)
    direction = 1 if target <= root else -1
    note = pitch(dest+direction, target)
    other = pitch(dest-direction, target)
    if abs(note-target) > 3 or (note == root and abs(other-target) <= 3):
        note = other
    # The stored rhythm owns the articulation, just like the main bass line.
    # Recasting the same take with a different instrument keeps the score.
    sub = plan["rhythm"]["sub"]
    glide = None
    gap = limit - onset
    if sub and gap >= 1.8 and (seed * 31 + pickup * 17 + dest * 13) % 100 < 100*plan["glide"]:
        note = pitch(degree, target+7)
        if 0 < abs(note-target) <= 12:
            glide = target
    gate = .55 if plan.get("take") == "Bounce" else .94 if glide else .76
    duration = round(min(gap * gate, 4.5 if sub else 3.2), 4)
    return [*before, (pickup, duration, note, max(1, round(before[0][3]*.88)), glide)]


def resolve_slides(low, bars, loop, *, connect=False, requested=False, swing=0.):
    """Reconcile slides after octave folding, including the last pickup of a loop."""
    for j, (t, d, m, velocity, glide) in enumerate(low):
        if glide is None:
            continue
        # Keep passing slides within a bar. If a pickup targets the pitch
        # class of the next downbeat, land in the octave that actually plays.
        following, _, root, *_ = low[(j+1) % len(low)]
        edge = (int(t//16)+1)*16
        if following == edge or loop and edge == 16*bars and following == 0:
            if requested and t%16 >= 9 and apply_swing(t, swing)+d >= edge-1.5:
                # A drill pickup can start on the fifth. Resolve that
                # gesture just like a drop from the octave, even at a seam.
                if m == root:
                    m += 12 if root <= 40 else -12
                glide = root
            elif t%16 >= 9 and root % 12 == glide % 12:
                glide = root
            elif connect and t%16 >= 4 and t+d >= edge-(1.8 if d >= 8 else 1.5) and m-glide == 12:
                # Resolve a long octave fall straight into the next kick.
                # Short drops with a rest are independent bass gestures.
                glide = root
        m = theory.in_register(m, glide-12, glide+12)
        low[j] = t, d, m, velocity, glide if m != glide else None


def _rests(notes, cut, guard):
    """Take the union first: harmony and the answer can outlast a lead note."""
    cursor = 0.
    for t, d, *_ in sorted(notes):
        if t-guard > cursor:
            yield cursor, t-guard
        cursor = max(cursor, t+d+guard)
    if cursor < cut:
        yield cursor, cut


def _sustain(line, player, chord, kicks, cut, swing):
    """Let a quiet consonant note ring out of a long vowel into the next rest."""
    end = max(t+d for t, d, *_ in line)
    held = [n for n in line if n[1] >= 3 and n[0]+n[1] >= end-.4]
    if not held:
        return []
    # Wait until every singer has settled. Avoid doubling a harmony singer
    # or putting a second against either voice in the closing chord.
    latest = max(t for t, *_ in line)
    starts = [s for s in (12, 10, 14, 8) if latest+.8 <= s <= end-1.2]
    if not starts:
        return []
    start = next((t for t in starts if t in kicks), starts[0])
    voices = [m for t, d, m, _ in line if t+d > start]
    center = player[0][2]
    options = [n for n in range(max(24, center-8), min(108, center+8)+1)
               if n % 12 in chord and all(abs(n-m) % 12 in (3, 4, 5, 7, 8, 9) for m in voices)]
    if not options:
        return []
    pitch = min(options, key=lambda m: abs(m-center))
    duration = min(5., cut-apply_swing(start, swing)-.45)
    return [(start, round(duration, 4), pitch, 68)] if duration > 1.5 else []


def _interval(line, start):
    """Hear the last two attacks before the gap. Simultaneous harmonies are one attack."""
    top = {}
    for t, _, pitch, velocity in line:
        if t not in top or velocity > top[t][1]:
            top[t] = pitch, velocity
    times = sorted(top)
    call = [t for t in times if t < start]
    if not call:
        # A pickup before the call anticipates its opening interval.
        call = times[:2]
    return top[call[-1]][0]-top[call[-2]][0] if len(call) >= 2 else 0


def _under_accents(player, line, guard, *, clear_pair=False):
    """Keep the original riff when the singer only contributes answers or chops."""
    result = []
    for t, d, m, v in player:
        # An overlapping attack is still part of the riff. Let it through
        # more quietly unless it would rub against a nearby sung pitch.
        overlap = [k for s, length, k, _ in line if s-guard < t < s+length+guard]
        if overlap:
            if result and any(abs(k-m) <= 1 for k in overlap):
                continue
            v = round(v*.73)
            d = min(d, 2.5)
        next_voice = min((s for s, *_ in line if s > t+guard), default=None)
        if next_voice is not None:
            d = min(d, max(.55, next_voice-t-guard))
        if clear_pair and any(abs(k-m) in (1, 13) and min(t+d, s+length)-max(t,s) >= .95
                              for s,length,k,_ in line):
            # The singer's two notes were chosen as a pair. Let the
            # instrumental accent decay before it obscures either syllable.
            d = min(d, .84)
            v = round(v*.84)
        result.append((t, round(d, 4), m, v))
    return result


def _reply_beats(starts, kicks, seed, i, bar, warm):
    """Give the two halves a common pickup and the repeat its own cadence."""
    # Every candidate already clears the surrounding attacks. Choose a
    # rhythmic shape as a unit instead of always adding another eighth.
    pick = seed + (i % 4)//2 * (seed//11) + 3*bar.visit
    if i % 8 == 7:
        pick += 1 + seed//5
    patterns = ((0, 3), (1, 3), (0, 2, 5), (0, 4), (2, 4), (0, 2)) if warm else (
        (0, 2, 4), (1, 3, 5), (0, 3), (0, 2, 5), (2, 4), (0, 3, 5))
    shape = patterns[pick % len(patterns)]
    if i % 4 != 3 and not bar.final_hook:
        shape = shape[:2]
    if pick % 3 == 0:
        foot = next((s for s in starts[:3] if s in kicks), None)
        if foot is not None:
            shape = tuple(t-shape[0]+foot-starts[0] for t in shape)
    beats = [starts[0]+t for t in shape if starts[0]+t in starts]
    return beats or [starts[0]]


def _answer(plan, bar, chord, line, player, kicks, sung, pickup):
    """Quote the contour of the call in one real rest, reserving the next attack."""
    if not line or not player or bar.role not in _HOOKS:
        return player
    if not sung and bar.i == 1 and bar.role != "Loop B" and not bar.final_hook and space_take(plan):
        # Let the artist take this first response. Counter returns for
        # the fourth-bar cadence and can play the full closing hook.
        return []
    swing = swing_for(plan)
    guard = min(.8, max(.3, plan["bpm"] * .004))
    from . import songcraft
    if sung and plan["vocal_hook"]["mode"] in ("answer", "chop"):
        return _under_accents(player, line, guard, clear_pair=(
            plan["vocal_hook"]["mode"] == "answer" and songcraft.active(plan)))
    # A bowed or blown note needs time for the recorded attack to speak.
    sound = plan["sounds"]["melody" if sung else "counter"]
    slow = sound in ("live:clarinet", "live:horn", "live:cello", "live:solo", "live:strings",
                      "live:brass", "live:trumpet", "live:flute", "live:sax", "live:harmonica")
    minimum = max(.92, plan["bpm"] * (.0095 if slow else .0064))
    shaped = (not sung and (plan.get("design") or {}).get("phrase_rhythm") == 1
              and songcraft.active(plan) and "chords" not in plan.get("edited_parts", ()))
    if shaped:
        # A lead attack on an odd sixteenth arrives late. Count its gate from
        # that moment so the instrument answering it doesn't jump the gun.
        played = [(apply_swing(t, swing), d) for t,d,*_ in line]
        minimum = max(minimum, plan["bpm"] * (.0108 if slow else .0073))
    else:
        played = line
    windows = []
    for start, stop in _rests(played, bar.cut, guard):
        # An instrumental counter answers after the lead, never before its call.
        if not sung and start == 0:
            continue
        starts = [t for t in range(math.ceil(start), math.ceil(stop))
                  if stop - apply_swing(t, swing) >= minimum]
        if starts:
            windows.append((starts, stop))
    i = bar.i + (4 if bar.role == "Loop B" else 0)
    if (sung and i % 4 == 0 and plan.get("take") != "Space"
            and not any(len(starts) > 1 for starts, _ in windows)):
        sustain = _sustain(line, player, chord, kicks, bar.cut, swing)
        if sustain:
            return sustain
    if not windows:
        return []
    # A pickup carries into the next bar. Otherwise prefer a gap after the call.
    opening = sung and (i % 4 == 0 or pickup is not None)

    def score(window):
        starts, _ = window
        if pickup is not None and starts[0] == 0:
            return 20
        return len(starts) + 2*(opening == (starts[0] == 0))

    starts, stop = max(windows, key=score)
    seed = (plan.get("design") or {}).get("reply_seed", plan.get("arrangement_seed", plan["seed"]))
    start = starts[0]
    if not opening:
        # Reuse the same short syncopation on the next call. A late answer
        # can lean on a kick without consuming the last beat of a longer rest.
        if len(starts) >= 4 and (seed//5 + i) % 4 == 0:
            start = starts[1]
        else:
            start = next((s for s in starts[:2] if s in kicks or s % 2 == 0), start)
    room = stop - start
    warm = plan["style"] in _WARM
    spacing = 3 if warm and room >= 5 and (seed+i) % 2 else 2
    beats = [start]
    if (room >= spacing + 1.1 and not opening and plan.get("take") != "Space"
            and start+spacing in starts):
        beats.append(start+spacing)
        if (bar.final_hook or i % 4 == 3) and start+spacing+2 in starts:
            beats.append(start+spacing+2)
    natural = (plan.get("design") or {}).get("performance") == 2 and sung
    picked = natural and (sound in guitar.SOUNDS or sound == "live:harp")
    if picked and opening and i % 4 == 0 and room >= 5.5 and start+2 in starts:
        # A two-note pickup before the singer comes in. Reserve the end of
        # the gap for the last pluck to decay.
        beats = [start, start+2]
    if shaped and plan.get("take") != "Space" and len(starts) > 1:
        beats = _reply_beats(starts, kicks, seed, i, bar, warm)
        start = beats[0]

    # Echo the last interval in the player's register. Turn it back toward a
    # chord tone on the fourth bar, even when a chord was changed in the editor.
    contour = _interval(line, start)
    sign = (1 if contour > 0 else -1) if contour else (1 if seed % 2 else -1)
    if i % 4 == 3 or bar.visit == 1:
        sign = -sign
    center = player[0][2]
    if pickup is not None and start == 0:
        # Resolve the previous bar's pickup before the next syllable.
        choices = chord - {pickup % 12} or chord
        first = phrases.nearest(pickup, choices, max(24, center-12), min(108, center+12))
    else:
        # Give each instrumental answer a recognizable starting register.
        # The singer's backing stays in the register of the original riff.
        offset = 0 if sung else (0, -3, 2, 0)[seed % 4]
        first = phrases.nearest(center+offset, chord, 24, 108)
    result = []
    pitch = first
    tails = ()
    if (shaped and plan["design"].get("line_spacing") == 1 and plan.get("humanize")
            and not plan.get("custom_sections")):
        from . import performance
        tails = performance.held_lead(plan, line, swing)
    for j, t in enumerate(beats):
        if j:
            others = chord - {pitch % 12} or chord
            aim = pitch + sign*min(5, max(3, abs(contour))) if j == 1 else first
            pitch = phrases.nearest(aim, others, max(24, first-12), min(108, first+12))
        if tails:
            # A harp damper or a piano pedal can still be down in a
            # written rest. Answer with a different note of the same chord.
            at = apply_swing(t, swing)
            held = [m for a,b,m in tails if a <= at and b-at >= .18*plan["bpm"]/15]
            if any(abs(m-pitch) in (1, 13) for m in held):
                choices = [k for k in range(max(24, pitch-7), min(108, pitch+7)+1)
                           if k % 12 in chord and all(abs(k-m) not in (0, 1, 13) for m in held)
                           and (not result or 0 < abs(k-result[-1][2]) <= 7)]
                pitch = min(choices, key=lambda k: abs(k-pitch), default=pitch)
                if not j:
                    first = pitch
        end = beats[j+1] if j+1 < len(beats) else stop
        gap = min(end-t, apply_swing(end, swing)-apply_swing(t, swing), end-apply_swing(t, swing))
        gate = .96 if gap <= 1.25 else .84 if j == len(beats)-1 else .72
        held = min(4.8 if warm else 3.5, gap * gate)
        if picked:
            held = min(5.8, gap*(.96 if j+1 < len(beats) else .88))
        vel = (82 if sung else 74) + (4 if t in kicks else 0) - 6*j + 3*bar.final_hook
        vel += ((seed//13 + 3*i + 2*j) % 7) - 3
        if t == 15:
            vel -= 10
        result.append((t, round(held, 4), pitch, vel))
    return result


def _connect(previous, line):
    """Keep a quick answer close to the preceding note without changing its contour."""
    if not previous or not line:
        return line
    t, duration, key, _ = previous[-1]
    jump = line[0][2] - key
    if abs(jump) < 10 or 16+line[0][0]-t-duration > 12:
        return line
    shift = -12 if jump > 0 else 12
    if not all(24 <= m+shift <= 108 for _, _, m, _ in line):
        return line
    return [(t, d, m+shift, v) for t, d, m, v in line]


@lru_cache(maxsize=1024)
def _voicings(keys, floor, resolution, spaced=False):
    """Candidate octave placements of the *same* chord tones in the chosen register."""
    center = sum(keys)/len(keys)
    choices = [[n for n in (m-12, m, m+12) if floor <= n <= 108 and abs(n-center) <= 16]
               for m in keys]
    shapes = []
    for placement in product(*choices):
        if len(set(placement)) < len(keys):
            continue
        if resolution and placement[-1]-placement[-2] != keys[-1]-keys[-2]:
            # A moving ninth and its resolution are the same voice.
            continue
        notes = sorted(placement)
        width = notes[-1]-notes[0]
        drift = abs(sum(notes)/len(notes)-center)
        if width > 23 or drift > 7:
            continue
        # Keep the extensions, but spread seconds apart in the low midrange.
        cost = .28*drift + .18*abs(width-4.5*(len(keys)-1-resolution))
        cost += .33*max(0, 49-notes[0]) + .4*max(0, width-19) + .9*max(0, notes[-1]-76)
        if spaced:
            # A major seventh inverted above its neighbor becomes a flat
            # ninth. Keep the color tone and change which hand carries it.
            # An octave inversion that removes the lead's unison can put
            # the rub inside the chord for an entire bar. Prefer the unison.
            cost += 34*sum(m+13 in notes for m in notes)
            cost += 4*sum(a < 49 and b-a == 3 for a,b in pairwise(notes))
        for a, b in pairwise(notes):
            if resolution and (a, b) == placement[-2:]:
                continue
            if b-a == 1:
                # A held cluster persists through the entire vocal phrase.
                # It is usually less intrusive to let one passing note rub.
                cost += 30
            elif b-a == 2:
                cost += 4 if a < 59 else 1.2
            elif b-a > 9:
                cost += .4*(b-a-9)
        shapes.append((placement, cost))
    return shapes


def _voice(chords, foreground, previous, *, strum=False, repeat_strums=False, spaced=False,
           octave_reply=None):
    """Favor smooth connecting voices and separate held notes from the topline."""
    keys = tuple(sorted({m for _, _, m, _ in chords}))
    # A pianist can hold the low root under several right-hand voicings.
    # Keep it in place and optimize only the upper notes of the chord.
    pedal = None
    # Inversions can put the left hand above F3. When its octave sits a
    # semitone above the seventh, let the right hand open that interval
    # without moving the bass or treating it as a duplicate chord tone.
    if (keys and keys[0]+12 in keys
            and (keys[0] < 54 or spaced and not strum and
                 (keys[0]+11 in keys or any(m+1 in keys or m+13 in keys for m in keys[1:])))):
        pedal = keys[0]
        keys = keys[1:]
    # A single picked note over a pedal is an arpeggio, even if both
    # hands land together on beat one. Keep its melodic intervals intact.
    attacks = [round(t) for t, _, k, _ in chords if k != pedal]
    if not 2 <= len(keys) <= 5 or len(set(attacks)) == len(attacks):
        return chords, previous
    if strum:
        if pedal is not None:
            return chords, previous
        if len(set(attacks)) != 1:
            # A guitarist can hold one inversion through several down/up
            # strokes. Only move complete grips; leave picked notes alone.
            if not repeat_strums:
                return chords, previous
            strokes = {}
            for t, _, m, _ in chords:
                strokes.setdefault(round(t), []).append(m)
            if any(tuple(sorted(stroke)) != keys for stroke in strokes.values()):
                return chords, previous
    # Some R&B chords hold the root while the top descends at the second
    # attack. Never mistake two successive notes for a simultaneous cluster.
    resolution = (len(keys) >= 4 and keys[-1]-keys[-2] <= 3
                  and max(t+d for t, d, m, _ in chords if m == keys[-1])
                  <= min(t for t, _, m, _ in chords if m == keys[-2]))
    if not resolution and len({m % 12 for m in keys}) != len(keys):
        return chords, previous
    costs = {key: {} for key in keys}
    if spaced and octave_reply is not None:
        # An inverted major seventh can sit a semitone below an octave
        # reply from the sub. An add9 only a tone above it can also
        # obscure the held part of a glide. Keep both in the right hand
        # when there is room below the singer.
        for key in keys:
            costs[key][octave_reply-1] = 14.
            costs[key][octave_reply+1] = 14.
            costs[key][octave_reply-2] = 4.
            costs[key][octave_reply+2] = 4.
    if spaced and pedal is not None:
        # The left hand is still sounding when the right strikes again.
        # Inverting the top notes must not put a flat ninth on that pedal.
        for key in keys:
            costs[key][pedal+13] = 34.
    for t, d, key, _ in chords:
        if key == pedal:
            continue
        for s, length, pitch, _ in foreground:
            overlap = min(t+d, s+length) - max(t, s)
            if overlap < .6:
                continue
            for note in (key-12, key, key+12):
                distance = abs(note-pitch)
                if distance <= 2 or spaced and distance == 13:
                    penalty = 1.45 if distance == 13 else (1.25 if abs(t-s) < .28 else .65, 2.6, .16)[distance]
                    costs[key][note] = costs[key].get(note, 0.) + min(6., overlap)*penalty

    if previous:
        # Most shapes share their keys. Compute each possible connection once.
        high = max(previous)
        for m in keys:
            for n in (m-12, m, m+12):
                costs[m][n] = costs[m].get(n, 0.) + .22*min(abs(n-b) for b in previous)

    def cost(item):
        notes, penalty = item
        if previous:
            penalty += .25 * abs(high-max(notes))
        return penalty + sum(costs[m].get(n, 0.) for m, n in zip(keys, notes))

    # Do not introduce another bass note or double a fingertip onto the pedal.
    floor = min(keys[0], max(45, pedal+5) if pedal is not None else 45)
    placement, _ = min(_voicings(keys, floor, resolution, spaced), key=cost, default=(keys, 0))
    # On a single sustained guitar stroke the chronological order is the
    # pick direction. Keep that stroke and its dynamics across the inversion.
    mapping = dict(zip(keys, sorted(placement) if strum else placement))
    return [(t, d, mapping.get(m, m), v) for t, d, m, v in chords], placement


def arrange(plan, score, chart, sung, *, replies=True, voicing=True):
    """Use the final, section-specific lines. Keep guitar fingering and singer roles."""
    crossover = country_trap.active(plan)
    new_score = (plan.get("design") or {}).get("version") == 2 and (supported(plan) or crossover)
    manual_rhythm = {"drums", "bass"}.intersection(plan.get("edited_parts", ()))
    if not manual_rhythm and (new_score or active(plan, "turns")):
        from . import production_mix
        loop = plan["length"] in ("loop", "loop8") and not plan.get("custom_sections")
        auto = plan["rhythm"]["bass"] == "auto"
        requested = auto and plan["design"].get("slide_request") == 1 and plan["density"] != "original"
        connect = requested or auto and (crossover or production_mix.turns(plan) or beat_switch.phrased(plan))
        resolve_slides(score["bass"], len(chart), loop, connect=connect, requested=requested,
                       swing=swing_for(plan))
    replies = replies and active(plan, "replies")
    voicing = voicing and active(plan, "voicing")
    strum = guitar.active(plan, "chords")
    if not (replies or voicing):
        return
    from . import arrangement, songcraft, sub_bass
    spacing = voicing and songcraft.active(plan) and not (
        {"melody", "counter"}.intersection(plan.get("edited_parts", ())))
    player = "melody" if sung else "counter"
    lanes = {}
    for key in ("melody", "counter", "chords", "drums"):
        groups = [[] for _ in chart]
        for t, *args in score[key]:
            groups[int(t//16)].append((t % 16, *args))
        lanes[key] = groups
    previous = None
    for index, (bar, chord, parts) in enumerate(chart):
        melody, counter = lanes["melody"][index], lanes["counter"][index]
        if (replies and melody and "counter" in parts and index not in getattr(score["melody"], "solos", ())
                and index not in getattr(score["counter"], "solos", ())):
            kicks = {t for t, name, _ in lanes["drums"][index] if name == "kick"}
            call, response = (counter, melody) if sung else (melody, counter)
            if (not sung and not response and bar.role in _HOOKS and bar.i % 4 == 1
                    and (bar.final_hook or bar.role.startswith("Loop")) and plan.get("take") != "Space"):
                # A second exchange on the return, only when Counter is in
                # the arrangement. Use its written register, even after transposing.
                response = plan["counter"][:1]
            pickup = None
            if sung and bar.i and lanes[player][index-1]:
                t, d, m, _ = lanes[player][index-1][-1]
                if t >= 13 and t+d >= 15.3:
                    pickup = m
            answer = _answer(plan, bar, chord, call, response, kicks, sung, pickup)
            if (bar.i and bar.role in _HOOKS and call and answer
                    and (not sung or plan["vocal_hook"]["mode"] not in ("answer", "chop"))):
                answer = _connect(lanes[player][index-1], answer)
            lanes[player][index] = answer
        if voicing and lanes["chords"][index]:
            front = lanes["melody"][index] + lanes["counter"][index]
            repeated = strum and spacing and (bar.role in _HOOKS or
                        (plan.get("design") or {}).get("chord_spacing") == 1)
            octave = None
            if spacing and "bass" in parts and plan["design"].get("ring_clearance") == 1:
                src = (bar.i + 4*(bar.role == "Loop B")) % plan["loop_bars"]
                degree = arrangement._harmony(plan, bar, src)
                octave = sub_bass.octave_reply(plan, theory.degree_pitch(plan["root"], plan["scale"], degree))
            lanes["chords"][index], previous = _voice(
                lanes["chords"][index], front, previous, strum=strum,
                repeat_strums=repeated, spaced=spacing, octave_reply=octave)
    for part, changed in ((player, replies), ("chords", voicing)):
        if changed:
            score[part][:] = [(16*i+t, *args) for i, group in enumerate(lanes[part])
                              for t, *args in group]
