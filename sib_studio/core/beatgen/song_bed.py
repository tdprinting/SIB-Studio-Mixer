"""Write the chord player's part against the actual band, in sixteenths."""
from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
from itertools import combinations

from . import drums, fretboard, interplay, registers

_TWO_FOUR = ("boombap", "westcoast", "lofi", "rnb")
_BOWS = ("live:strings", "live:cello", "live:horn", "live:solo", "live:choir")
_PADS = ("synth:pad", "synth:choir", "surge:pad", "live:organ", "live:drawbar",
         "sf:0:48", "sf:0:49", "sf:0:50", "sf:0:52", "sf:0:89", "sf:0:91", "sf:0:94")
_PIANO = ("live:grand", "live:felt", "live:piano", "live:fmkeys", "live:stage73",
          "live:cp80", "live:pianet", "live:wurli", "live:c5grand", "synth:piano", "synth:epiano")


def active(plan):
    design = plan.get("design") or {}
    return (design.get("song_pocket") == 1 and not design.get("manual_comp")
            and "chords" not in plan.get("edited_parts", ()) and plan.get("density") != "original"
            and not any(plan.get(k) for k in ("reference", "sketch", "instrument_clip", "vocal_fit", "songbook"))
            and (plan.get("guitar") or {}).get("mode") != "written")


def _parts(output, count, swing):
    """Include notes held into the next bar, especially a singer or an edited bass."""
    front, bottom = [[] for _ in range(count)], [[] for _ in range(count)]
    for part in ("bass", "melody", "counter"):
        lane = bottom if part == "bass" else front
        for t, d, key, *_ in output.get(part, ()):
            start = drums.apply_swing(t, swing)
            end = start + d
            i = max(0, int(start // 16))
            while i < count and i*16 < end:
                lane[i].append((max(0., start-i*16), min(16., end-i*16), key))
                i += 1
    return front, bottom


@lru_cache(maxsize=128)
def _grips(keys, voices):
    """One pitch per chord member. Keep close seconds out of the left hand."""
    shapes = []
    for grip in combinations(keys, voices):
        pcs = frozenset(m % 12 for m in grip)
        if len(pcs) != voices:
            continue
        cost = 2*max(0, grip[-1]-grip[0]-15)
        for low, high in zip(grip, grip[1:]):
            gap = high-low
            cost += 3*max(0, (6 if low < 50 else 4 if low < 55 else 3)-gap)
            cost += 12*(gap == 1) + 10*(gap == 2 and low < 60) + max(0, gap-10)
        cost += 10*(grip[-1]-grip[0] == 13)
        shapes.append((grip, pcs, cost))
    return shapes


def _cost(key, front, bass, start, stop):
    cost = 0.
    for a, b, other in bass:
        if a < stop and b > start:
            # A bass octave or the top of a slide can be in the piano's register.
            cost += 7*max(0, 6-(key-other)) + 7*(key-other == 13)
    for a, b, other in front:
        overlap = min(stop, b)-max(start, a)
        if overlap > 0:
            distance = abs(key-other)
            if distance in (0, 1, 13):
                cost += (9 if distance == 13 else 22) + min(5, overlap)
            elif distance == 2:
                cost += min(3, overlap)
            if key > other:
                cost += .42*min(4, overlap)
    return cost


def _voicing(keys, bar, previous, center, front, bass, start, stop, full):
    """Move the hands, keeping thirds, suspensions and an explicitly requested color."""
    root = bar.root_pc
    classes = {m % 12 for m in keys}
    guides = set(bar.guides) & classes
    anchored = any(a < stop and b > start and m % 12 == root for a, b, m in bass)
    if root in classes and not anchored:
        guides.add(root)
    # When the bass states the chord, the third and seventh can carry its
    # character without a doubled octave or a four-note stab.
    voices = min(len(classes), max(3 if full else 2, len(guides)))
    shapes = _grips(keys, voices)
    weight = {key: _cost(key, front, bass, start, stop) for key in keys}
    if previous:
        for key in keys:
            distance = min(abs(key-p) for p in previous)
            weight[key] += .6*distance - 1.6*(distance == 0)
    third = {pc for pc in classes if (pc-root) % 12 in (3, 4)}
    if not third:
        third = {pc for pc in classes if (pc-root) % 12 in (2, 5)}
    seventh = {pc for pc in classes if (pc-root) % 12 in (10, 11)}

    def cost(shape):
        grip, pcs, spacing = shape
        score = spacing + sum(weight[k] for k in grip)
        score += .68*abs(sum(grip)/len(grip)-center)
        score += 7*len(third-pcs) + 5*len(seventh-pcs)
        if not anchored:
            score += 4*(grip[0] % 12 != root)
        if previous:
            step = abs(grip[-1]-previous[-1])
            score += .75*step + 1.4*max(0, step-4)
            # The inner voice can otherwise borrow the old top note as
            # its nearest neighbour and leap a full octave under a held tune.
            low_step = abs(grip[0]-previous[0])
            score += min(12, .4*low_step + max(0, low_step-5))
        return score

    return min((row for row in shapes if guides <= row[1]), key=cost)[0]


def _cell(plan, bar, exposed, strings):
    """A two-bar figure. Keep its entrance and answer in place on every return."""
    sound = plan["sounds"]["chords"]
    style = plan["style"]
    family = plan.get("chord_rhythm", "sustain")
    odd = bar.i % 2
    quiet = bar.role == "Verse" or plan.get("take") == "Space" or plan.get("density") == "open"
    lean = plan["design"].get("lean") == 1
    ring = 11.5 if exposed else 8.5 if quiet or lean else 10.5
    late = bool(plan.get("arrangement_seed", plan.get("seed", 0)) % 2)
    ending = bar.role == "Outro" and bar.last
    if ending or sound in _BOWS or (sound in _PADS and family not in ("pulse", "stabs")):
        return "hold", 0, 12 if ending else ring, None
    # A genuine picked or swept part stays playable on its original strings.
    if strings:
        mode = (plan.get("guitar") or {}).get("mode")
        if mode == "pick" or mode == "auto" and (bar.role in ("Intro", "Bridge") or
                                                  family in ("broken", "arp") and style != "country"):
            return "pick", 0, ring, (5 if quiet else 6) if odd else 4
        family = "pulse"
    if family in ("broken", "arp"):
        if quiet and not exposed and odd:
            return "hold", 0, ring, None
        # Only one upper finger moves. No permanent low pedal under the 808.
        if family == "broken":
            return "roll", 0, ring, (6 if odd else 3) if late else (4 if odd else 6)
        return "roll", 0, ring, 4 if odd else 2
    if family in ("stabs", "syncopated", "pulse"):
        answer = 8 if family == "pulse" and not strings else 6
        if style in _TWO_FOUR:
            answer = 7 if late else 9
        if exposed:
            return "pulse", 0, ring, answer if not odd else None
        if quiet or odd:
            duration = (6 if odd else 7.5) - (1.5 if lean else 0)
            return "pulse", 3 if odd and family != "pulse" else 0, duration, None
        return "pulse", 0, max(answer+2, 9.5) if lean else 11, answer
    return "hold", 0, ring, None


def _verse_support(plan, bar, grip, bass, start, stop):
    """Let one chord tone carry an empty second half of a slow verse bar."""
    if (plan["design"].get("verse_support") != 1 or bar.role != "Verse"
            or plan.get("style") not in _TWO_FOUR or bar.cut < 16 or bar.last
            or plan.get("density") != "balanced" or plan.get("take") == "Space"
            or plan["design"].get("lean") or plan.get("custom_sections") or plan.get("vocal_hook")
            or plan.get("direction") == "switch" or len(grip) < 2 or not bass
            or any(a <= 6 and b > 11 for a, b, _ in bass)):
        return None
    end = (10.75, 12.5, 11.5, 11.25)[bar.i % 4]
    if stop >= end or _cost(grip[-1], (), bass, stop, end):
        return None
    # First let the whole grip sound. In the answering bar, save the
    # top note for beat three if the bass has already anticipated it.
    # Otherwise the chord player can lead the bass by an eighth.
    delay = None
    if bar.i % 2:
        early = any(5.5 < a < 8 for a, _, _ in bass)
        delay = 8 if start or early or plan["style"] == "rnb" else 6
    return delay, end


def _sustain(plan, bar, family, front, exposed):
    """Give each hand its own release and let the two-bar answer enter a little later."""
    if (family not in ("hold", "roll") or bar.cut < 16 or bar.role == "Outro" and bar.last
            or plan.get("chord_rhythm") == "stabs"):
        return None
    sound = plan["sounds"]["chords"]
    space = sum(b-a for a, b, _ in front) < 10
    slow = sound in _BOWS or sound in _PADS
    if not slow and not (sound in _PIANO and space):
        return None
    # Don't double the same snare cutoff on every harmony. One note
    # supports the second half of the bar while the other takes a breath.
    phase = bar.i % 4
    verse = bar.role == "Verse"
    lower = (10.5, 14.25, 11.75, 8.5) if verse else (11.75, 14.25, 14.5, 9.)
    upper = (13.75, 10., 14.5, 10.5) if verse else (14.25, 11.25, 10., 11.)
    floor = 11. if exposed else 0.
    lift = 0 if space else 1.75
    delay = 0
    if family == "hold" and space:
        early = plan.get("arrangement_seed", plan.get("seed", 0)) % 3 == 0
        delay = ((0, 4, 0, 2) if verse else (0, 4, 0, 0) if early else (2, 6, 0, 0))[phase]
    return delay, max(floor, lower[phase]-lift), max(floor, upper[phase]-lift)


def _answer(pulse, bar, pitch, start, end, front, swing, slow):
    """Echo an offbeat from the tune with one finger, at most once per pair."""
    if bar.role not in ("Intro", "Verse") or bar.i % 2 or bar.size < 2 or bar.cut < 10:
        return None
    call, reply = pulse if bar.i % 4 == 0 else pulse[::-1]
    for step in (call, reply, 6, 3):
        at = drums.apply_swing(step, swing)
        if at-start < 2 or end-at < (4.3 if slow else 2.5):
            continue
        if any(a-.95 < at < b+.4 or (a < end and b > at and abs(pitch-m) in (0, 1, 13))
               for a, b, m in front):
            continue
        return step
    return None


def _join(notes, first, offset, front, bottom, i, swing):
    """Carry a common upper note into the answering bar, never across a four-bar seam."""
    if not first or first == len(notes):
        return
    attack, _, key, _ = notes[-1]
    if attack-offset < 3.5:
        return
    t, d, prior, velocity = notes[first-1]
    onset = drums.apply_swing(t, swing)
    if prior != key or onset+d < offset-3 or t < offset-16:
        return
    arrival = drums.apply_swing(attack, swing)
    # Check the tail and pickup on the same clock as the instrument. A
    # late singer, bass slide or a different harmony can veto the tie.
    if (_cost(key, front[i-1], bottom[i-1], onset+d-offset+16, 16)
            or _cost(key, front[i], bottom[i], 0, arrival-offset)):
        return
    end = min(offset+4.25, arrival-1.2)
    notes[first-1] = t, round(end-onset, 5), prior, velocity-4
    if not front[i] and any(a < .25 for a, _, _ in bottom[i]):
        # The held bow and the bass have the downbeat. Bring the lower
        # hand back on the following eighth, keeping its original release.
        entry = offset+2
        for j in range(first, len(notes)-1):
            t, d, m, v = notes[j]
            if t == offset and d > 6:
                notes[j] = entry, round(d+offset-drums.apply_swing(entry, swing), 5), m, v


def _stroke(notes, keys, start, stop, velocity, swing, strings, fingers, bpm, front, up=False, ring=None,
            spacing_ms=None, brush=False):
    """One attack, including the pick's actual travel across a guitar grip."""
    if not keys:
        return
    if up:
        keys = keys[::-1]
    if spacing_ms is None:
        spacing_ms = 6 if up else 10
    for n, m in enumerate(keys):
        travel = 0.
        if strings:
            width = abs(strings[keys[0]]-strings[m])
            if brush:
                # Accelerate toward the top of the chord. Limit the whole
                # stroke together at fast tempos to keep the strings apart.
                span = max(1, abs(strings[keys[0]]-strings[keys[-1]]))
                u = width/span
                travel = min(.40, spacing_ms*bpm/15000*span)*u*(1+.19*(1-u))
            else:
                travel = min(.42, spacing_ms*bpm/15000*width)
        t = round(start+travel, 5)
        onset = drums.apply_swing(start, swing) + travel if brush else drums.apply_swing(t, swing)
        end = ring if ring is not None and m == keys[-1] else stop
        # A required suspension may have nowhere else to go. Let it sound,
        # then lift just that finger before the singer's resolving note.
        for a, _, lead in front:
            entry = 16*(start//16)+a
            if onset+1.5 < entry <= end+.65 and abs(m-lead) in (0, 1, 13):
                end = min(end, entry-.35-.09*(entry-onset))
        d = round(end-onset, 5)
        if d >= .35:
            fall = min(12, n*(5 if up else 3)) if brush else (4 if n else 0)
            notes.append((t, d, m, max(1, velocity-fall)))
            if strings:
                fingers[t, m] = strings[m]


def _two_guitars(bar, start, stop, grip, answer, front, low, swing, play):
    """Let the melody's moving fingers answer a held low string.

    Keep the thumb on its original pulse. A second pick can sound in a
    genuine rest or under a sustained note, with a gap from the lead pick.
    """
    if not grip or stop-start < 2:
        return False
    top = grip[-1]
    a = answer if answer is not None else (6 if bar.i%2 else 4)
    candidates = sorted({a, 2, 4, 6, 8, 10}, key=lambda s: (abs(a-s), -s))
    slot = None
    for proposed in candidates:
        actual = drums.apply_swing(proposed, swing)
        if actual-start < 2 or actual+1.5 > stop:
            continue
        if any(abs(t-actual) < 1.65 or (t < stop and end > actual and abs(m-top) in (0, 1, 11, 12, 13))
               for t, end, m in front):
            continue
        slot = proposed
        break
    thumb = next((k for k in grip if not any(
        abs(k-m) <= 1 and begin < start+1 and end > start+1.5 for begin, end, m in low+front)), grip[0])
    # A written extension takes precedence over simplifying the grip.
    played = {thumb % 12} if slot is None else {thumb % 12, top % 12}
    if any(key not in played for key in bar.guides):
        return False
    if slot is None or thumb == top:
        play((thumb,), start, stop, -4)
    else:
        play((thumb,), start, min(stop, slot+1.5), -3)
        play((top,), slot, stop, -8)
    return True


def _color_key(bar, keys, played, front, bass, swing, offset, seed):
    """A single upper chord tone can answer in the space left by the line.

    When the bass and keyboard already state the chord's root and guide
    tones, find a ninth or sixth from *this actual chart*. Rest if the
    singer took the gap. Keep the same two-bar hand pattern at each return.
    """
    if (len(played) != 2 or not bass or bar.i % 4 == 3 or bar.cut < 14
            or bar.role not in ("Hook", "Loop", "Loop A", "Loop B") or bar.last):
        return None
    side = seed % 2
    if bar.i % 2 != side and not (bar.i % 8 == 4 and bar.final_hook):
        return None
    old = {m for t, d, m, v in played}
    if len(old) < 2:
        return None
    # Keep it under one hand, in the existing register. The root is
    # already in the bass. A major seventh within the hand (F up to E
    # in Dm9) is fine. Avoid semitone clusters and doubled pitch classes.
    options = [m for m in keys if (m-bar.root_pc) % 12 in (2, 9)
               and not any(abs(m-k) % 12 in (0, 1) for k in old)
               and max(*old, m)-min(*old, m) <= 12 and m > min(old)+3]
    if not options:
        return None
    steps = ((6, 10), (10, 6), (7, 10))[(seed//7) % 3]
    for step in steps:
        at = drums.apply_swing(step, swing)
        if any(step-(t-offset) < 2 for t, d, m, v in played):
            continue
        if any(a < at+1.75 and b > at-.55 for a, b, _ in front):
            continue
        end = min(bar.cut-1., at+4., min((a-.35 for a, _, _ in front if a > at), default=16.))
        possible = [m for m in options if not _cost(m, front, bass, at, end)]
        if possible:
            return min(possible, key=lambda m: (abs(m-max(old)), m)), step, end
    return None


def _answer_comp(plan, bar, grip, fretted, play, stop, front, bottom, swing):
    """Choose a playable pick or key pattern around the actual foreground."""
    rhythm = plan.get("chord_rhythm")
    guitar = bool(fretted) or plan["sounds"]["chords"] in (
        "live:guitar", "live:steelgtr", "live:nylon", "live:clean", "live:bridgegtr")
    if (not guitar and plan["sounds"]["chords"] not in _PIANO
            or stop < 5.5 or len(grip) < 2 or bar.cut < 12 or (bar.role == "Outro" and bar.last)):
        return False
    picking = (plan.get("guitar") or {}).get("mode") if guitar else None
    broken = picking == "pick" or (picking != "strum" and rhythm in ("broken", "arp"))
    joined = plan["design"].get("voice_leading") == 1
    anthem = joined and (plan.get("rap") or {}).get("color") == "anthem"
    if not anthem and plan["style"] != "pop" and not (plan["style"] == "melodic_trap" and broken):
        return False
    hook = bar.role in ("Hook", "Loop", "Loop A", "Loop B")
    quiet = bar.role in ("Verse", "Outro", "Pre-Hook") or plan.get("density") == "open"
    seed = plan.get("arrangement_seed", plan["seed"])
    cell = (plan.get("rhythm") or {}).get("cell", ())
    accent = next((s for s in cell if 5 <= s <= 9), (6, 8, 7)[seed % 3])
    # Keep one pulse across the phrase. The first hit belongs to the low
    # hand. Reuse a drummer's accent, then rest where the singer comes in.
    if broken:
        second = 2 if accent <= 6 or seed % 2 else 4
        pulse = [0, second, accent, 10 if accent <= 8 else 12]
        if not front and not quiet and bar.i % 4 != 3:
            pulse.append(12 if pulse[-1] == 10 else 14)
    elif hook:
        pulse = [0, 4, 6, 8, 12] if accent <= 6 else [0, 4, accent, 10, 12]
    else:
        pulse = [0, 4, 8] if not bar.i % 2 else [0, 6, 10]
    if bar.i % 4 == 3 or quiet:
        pulse = [s for s in pulse if s < (9 if front else 12)]
    pulse = [s for s in pulse if s+1.15 < stop]
    last = None
    colors, covered = [], set()
    if joined and broken and front and bottom and bar.root_pc is not None:
        # If the band already plays root and fifth, let a spare finger
        # give the chord its major/minor quality on the same attack.
        covered = {pitch % 12 for a, b, pitch in front+bottom if b-a >= 1.25}
        if bar.root_pc in covered:
            colors = [k for k in grip if (k-bar.root_pc) % 12 in (3, 4) and k % 12 not in covered]
    for j, step in enumerate(pulse):
        onset = drums.apply_swing(step, swing)
        dyad = step == 0 or step == 8
        collides = any(abs(t-onset) < 1.25 for t, _, _ in front)
        # Hold the chord instead of re-picking every melody note in unison.
        if step and (collides or (quiet and j > 1 and front)):
            continue
        end = min(stop-.12, onset+(6.5 if broken else 3.65 if dyad else 2.25))
        if j == len(pulse)-1:
            end = min(stop-.12, max(end, onset+3.85))
        choices = [k for k in grip if _cost(k, front, bottom, onset, min(end, onset+1.75)) < 7.]
        if not choices:
            if step:
                continue
            choices = [min(grip, key=lambda k: _cost(k, front, bottom, onset, end))]
        if broken:
            if not step:
                tone = choices[:1 if guitar or front else 2]
            else:
                different = [k for k in choices if k != last] or choices
                top = (j + bar.i + seed) % 2
                tone = [different[-1] if top else different[(len(different)-1)//2]]
        else:
            tone = choices[:3] if dyad else choices[-2:]
        if colors:
            if (len(tone) == 1 and tone[0] % 12 in covered and tone[0] % 12 not in bar.guides
                    and colors[0] in choices and _cost(colors[0], front, bottom, onset, end) < 7.):
                tone = colors[:1]
            if colors[0] in tone:
                colors = []
        accent_v = (-4 if quiet else 0) + (0 if not step else -3 if step == accent else -7)
        # Weight is expressed in MIDI velocity, with a softer upstroke.
        play(tone, step, end, accent_v-(4 if collides else 0), up=guitar and step % 4 != 0)
        last = tone[-1]
    return True


def _modern_comp(plan, bar, grip, strings, play, stop):
    """Rhythmic guitar strumming / fingerpicking and rolling keys comping for modern studio tracks.

    Eliminates static 1-hit-per-bar block chords on Post Malone `anthem`, Pop,
    and emotional Melodic Trap while keeping legacy/unit-test tracks untouched.
    """
    if len(grip) < 2 or bar.cut < 12 or (bar.role == "Outro" and bar.last):
        return False
    design = plan.get("design") or {}
    if design.get("musical_cohesion") != 1 or design.get("lean") or plan.get("take") == "Space":
        return False
    if plan.get("vocal_hook") or plan.get("chord_rhythm") == "stabs":
        return False
    is_anthem = (plan.get("rap") or {}).get("color") == "anthem"
    style = plan.get("style")
    sound = plan["sounds"].get("chords", "")
    is_guitar = bool(strings) or sound in ("live:steelgtr", "live:guitar", "live:nylon", "live:clean", "live:bridgegtr")
    is_piano = sound in _PIANO
    if not (is_guitar or is_piano):
        return False
    if not is_anthem and not (plan.get("idea") and style in ("pop", "melodic_trap")):
        return False

    hook = bar.role in ("Hook", "Loop", "Loop A", "Loop B")
    verse = bar.role == "Verse"
    seed = plan.get("arrangement_seed", plan.get("seed", 0))
    lo, mid, hi = grip[0], grip[len(grip) // 2], grip[-1]
    upper = grip[1:] if len(grip) > 2 else grip[-1:]
    lim = min(float(bar.cut), 15.85)

    if is_anthem:
        if is_guitar:
            # Post Malone guitar-trap / pop-trap grooves:
            # Groove 0 (Circles / Better Now): fingerpicked verse -> wide driving strummed hook!
            # Groove 1 (Sunflower / Stay): shimmering 8th-note ringing arpeggio -> strum + arp lift!
            if seed % 2 == 0 and hook:
                # Continuous ringing driving pop-trap guitar strum!
                play(grip, 0.0, min(lim, 4.15), -2)
                play(grip, 4.0, min(lim, 6.15), 2)
                play(upper, 6.0, min(lim, 8.15), -9, up=True)
                play(grip, 8.0, min(lim, 10.15), -4)
                play(upper, 10.0, min(lim, 12.15), -8, up=True)
                play(grip, 12.0, min(lim, 14.25), 1)
                if not bar.last and lim >= 15.5:
                    play(upper, 14.0, lim, -11, up=True)
                return True
            # Hypnotic ringing 8th-note fingerpicked guitar arpeggio (Circles/Stay/Sunflower pocket)
            ring_root = min(lim, 7.8)
            play((lo,), 0.0, ring_root, 2 if hook else -2)
            play((mid,), 2.0, min(lim, 7.6), -6 if hook else -10)
            play((hi,), 4.0, min(lim, 9.6), -2 if hook else -6)
            play((mid,), 6.0, min(lim, 10.5), -8 if hook else -12)
            if hook:
                play(grip, 8.0, min(lim, 13.8), 1)
                play((hi,), 10.0, min(lim, 14.8), -5)
                play((mid,), 12.0, min(lim, 15.4), -6)
                if lim >= 15.5:
                    play((hi,), 14.0, lim, -9)
            else:
                play((lo,), 8.0, min(lim, 15.2), -4)
                play((hi,), 10.0, min(lim, 14.8), -8)
                play((mid,), 12.0, min(lim, 15.4), -9)
                if bar.i % 4 != 3 and lim >= 15.5:
                    play((hi,), 14.0, lim, -12)
            return True
        if is_piano:
            # Anthemic warm piano/Rhodes rhythmic comping (never 1 dead whole note!)
            if hook:
                play(grip, 0.0, min(lim, 5.8), 2)
                play(upper, 3.0, min(lim, 6.2), -7)
                play(upper, 6.0, min(lim, 8.2), -5)
                play(grip, 8.0, min(lim, 13.6), 0)
                play(upper, 11.0, min(lim, 14.4), -7)
                if lim >= 15.4:
                    play((hi,), 14.0, lim, -9)
            else:
                play(grip[:2], 0.0, min(lim, 7.6), -3)
                play((hi,), 4.0, min(lim, 8.4), -7)
                play(upper, 6.0, min(lim, 10.4), -9)
                play(grip[:2], 8.0, min(lim, 14.8), -5)
                if bar.i % 4 != 3:
                    play((hi,), 12.0, min(lim, 15.2), -8)
            return True

    if style == "pop":
        if is_guitar:
            if hook:
                play(grip, 0.0, min(lim, 4.1), 0)
                play(grip, 4.0, min(lim, 6.1), 2)
                play(upper, 6.0, min(lim, 8.1), -8, up=True)
                play(grip, 8.0, min(lim, 10.1), -2)
                play(upper, 10.0, min(lim, 12.1), -8, up=True)
                play(grip, 12.0, min(lim, 14.2), 2)
                if lim >= 15.5:
                    play(upper, 14.0, lim, -10, up=True)
            else:
                play(grip, 0.0, min(lim, 4.2), -5)
                play(upper, 4.0, min(lim, 7.8), -7)
                play(grip, 8.0, min(lim, 10.2), -6)
                play(upper, 10.0, min(lim, 12.2), -11, up=True)
                play(upper, 12.0, min(lim, 14.8), -7)
            return True
        if is_piano:
            if hook:
                play(grip, 0.0, min(lim, 3.85), 2)
                play(upper, 4.0, min(lim, 6.0), -4)
                play(upper, 6.0, min(lim, 8.0), -6)
                play(grip, 8.0, min(lim, 11.85), 0)
                play(upper, 12.0, min(lim, 14.1), -4)
                if lim >= 15.5:
                    play((hi,), 14.0, lim, -9)
            else:
                play((lo, mid), 0.0, min(lim, 7.5), -4)
                play((hi,), 4.0, min(lim, 8.2), -7)
                play(upper, 8.0, min(lim, 11.8), -5)
                if bar.i % 4 != 3:
                    play((hi,), 12.0, min(lim, 15.0), -8)
            return True

    if style == "melodic_trap" and plan.get("chord_rhythm", "auto") in ("broken", "arp", "auto"):
        # Emotional Juice WRLD / Rod Wave rolling 8th-note piano / guitar arpeggio!
        if hook or bar.role == "Intro":
            play((lo, mid), 0.0, min(lim, 7.8), 1)
            play((hi,), 2.0, min(lim, 6.5), -6)
            play((mid,), 4.0, min(lim, 8.5), -7)
            play((hi,), 6.0, min(lim, 10.5), -4)
            play((lo, mid), 8.0, min(lim, 14.8), -1)
            play((hi,), 10.0, min(lim, 14.6), -6)
            play((mid,), 12.0, min(lim, 15.2), -7)
            if bar.i % 4 != 3 and lim >= 15.5:
                play((hi,), 14.0, lim, -9)
        elif verse:
            play((lo, mid), 0.0, min(lim, 7.6), -4)
            play((hi,), 2.0, min(lim, 7.2), -9)
            play((mid,), 4.0, min(lim, 8.2), -10)
            play((lo,), 8.0, min(lim, 14.2), -6)
            play((hi,), 10.0, min(lim, 14.6), -9)
        else:
            play((lo, mid), 0.0, min(lim, 9.5), -5)
            play((hi,), 4.0, min(lim, 11.5), -8)
            play((mid,), 8.0, min(lim, 14.2), -9)
        return True
    return False


def _answer_after_lead(notes, fingers, chart, front, swing, *, compound=False):
    """Keep the chord color. Place a clashing inner voice in the next gap."""
    changed = False
    for j, (t, d, key, velocity) in enumerate(notes):
        bar = int(t//16)
        if d < 1.5 or not front[bar]:
            continue
        offset = bar*16
        start = drums.apply_swing(t, swing)-offset
        stop = start+d
        # A major seventh under a root or a ninth under a minor third
        # can be a fine chord, yet beat audibly in the same octave.
        # The same rub a ninth apart is exposed when the inner voice
        # sustains under a lead. Keep passing notes and wider colors.
        rubs = (1, 13) if compound else (1,)
        held = [(a, b) for a, b, pitch in front[bar] if abs(key-pitch) in rubs
                and min(b, stop)-max(a, start) >= 1.5]
        if not held:
            continue
        if compound and stop <= 16:
            # When the lead arrives late, the accompanist can lift the
            # offending finger. Keep the attack and all other strings.
            ring = min(a for a, _ in held)-start
            if ring >= 2.2:
                notes[j] = t, round(ring-.12, 5), key, velocity
                continue
        clear = max(b for _, b in held)
        # Don't move a solo pickup, add a new stroke, or occupy a drop.
        # Preserve the real string and the other fingers of the grip.
        at = next((s for s in range(2, 16, 2) if drums.apply_swing(s, swing) >= clear-.06), None)
        if at is None:
            continue
        onset = drums.apply_swing(at, swing)
        end = min(chart[bar][0].cut, max(stop, onset+1.5))
        if onset > stop+.55 or end-onset < 1.4 or stop > 16:
            continue
        if any((key == pitch or abs(key-pitch) in rubs) and min(b, end)-max(a, onset) > .15
               for a, b, pitch in front[bar]):
            continue
        string = fingers.get((t, key))
        comp = [(u, m) for u, _, m, _ in notes if offset <= u < offset+16 and (u, m) != (t, key)]
        if not any(u < offset+at for u, _ in comp):
            continue
        if any(u >= t and u < offset+end and (m == key or abs(u-offset-at) < .48
               or string is not None and fingers.get((u, m)) == string) for u, m in comp):
            continue
        notes[j] = (offset+at, round(end-onset, 5), key, max(1, velocity-4))
        if string is not None:
            fingers[offset+at, key] = fingers.pop((t, key))
        changed = True
    if changed:
        notes.sort(key=lambda n: n[0])


def arrange(plan, output, chart, *, gestures=None):
    """Replace only automatic chord notes. The chart and stored source loop are immutable."""
    if not active(plan) or "chords" not in output or not chart or not plan.get("chords", True):
        return
    from . import key_answers, songcraft
    from . import country_player, country_trap, guitar
    pulse = key_answers._pulse(plan) if songcraft.active(plan, "key_answers") else None
    duet = guitar.active(plan, "melody") and plan["guitar"].get("mode") in ("auto", "pick")
    bows = plan["sounds"]["chords"] in _BOWS and plan.get("style") != "country"
    slow = plan["sounds"]["chords"] in key_answers._SLOW
    phrased = (plan["design"].get("period") == 1 or plan["design"].get("voice_leading") == 1
               and (plan.get("rap") or {}).get("color") == "anthem")
    track = output["chords"]
    source = [[] for _ in chart]
    for row in track:
        index = int(row[0]//16)
        if 0 <= index < len(chart):
            source[index].append(row)
    swing = drums.swing_for(plan) if plan.get("swing") else 0.
    front, bottom = _parts(output, len(chart), swing)
    direction = (plan["design"].get("keyboard_ranges") or {}).get("chords", 0)
    low, high = registers.bounds(plan["sounds"]["chords"], (47+5*direction, 73+6*direction))
    closed = interplay.available(plan, "voicing") and not interplay.active(plan, "voicing")
    center = min(high-5, max(low+6, 58+7*direction-2*closed))
    solos = set(getattr(output.get("melody"), "solos", ())) | set(getattr(output.get("counter"), "solos", ()))
    original = getattr(track, "fingers", {})
    fretted = bool(original) or (hasattr(track, "fingers") and (plan.get("guitar") or {}).get("comp"))
    previous = None
    notes, fingers = [], {}
    # A named fill, singer or played part owns its gap. Only split a
    # strum in an automatic full-band answer, once per eight-bar phrase.
    hand = (fretted and guitar.country_acoustic(plan) and plan["guitar"]["mode"] in ("auto", "strum")
            and plan["design"].get("country_pick") == 1)
    feel = country_player.band_performance(plan) if hand else None
    rock = feel == "highway"
    shuffle = feel == "shuffle" and (plan.get("take") == "Space" or plan["density"] == "open")
    fills = None
    if (fretted and plan["design"].get("country_pick") == 1 and not plan.get("edited_parts")
            and not plan.get("vocal_hook") and not plan["design"].get("open_hook")
            and (plan.get("rhythm") or {}).get("fills") == "auto" and songcraft.active(plan)):
        fills = {idx for t, name, velocity in output.get("drums", ())
                 if velocity >= 42 and name in ("htom", "ltom", "snare", "kick", "clap")
                 for idx, _, step in (drums._slot(t, name),) if step >= 13}
    colors = (plan["design"].get("period") == 1 and plan["style"] in (*_TWO_FOUR, "pluggnb")
              and plan["sounds"]["chords"] in _PIANO and plan.get("take") != "Space"
              and plan.get("density") == "balanced" and not plan.get("vocal_hook")
              and not plan["design"].get("lean") and not plan.get("edited_parts")
              and plan.get("chord_rhythm") != "stabs" and not closed)
    ballad = (fretted and plan["design"].get("country_motion") == 1 and guitar.country_acoustic(plan)
              and plan["playing"]["country"] == "brushes" and plan["guitar"]["mode"] == "pick"
              and not plan.get("vocal_hook"))
    last_answer = -8
    for i, (bar, pcs, parts) in enumerate(chart):
        if not bar.has_chords or "chords" not in parts or not pcs or bar.cut < .5:
            previous = None
            continue
        if not bar.i:
            previous = None
        if not source[i] and (bottom[i] or front[i]):
            continue  # An existing rest has another player to carry it.
        root = bar.root_pc
        if root is None:
            root = source[i][0][2] % 12 if source[i] else min(pcs)
            bar = replace(bar, root_pc=root)
        strings = {m: original[t, m] for t, _, m, *_ in source[i] if (t, m) in original and m % 12 in pcs}
        if fretted and not strings:
            # A previous backing pattern may have skipped an entire bar. Use
            # the same fret search as the guitarist for this exposed change.
            shape = fretboard._choose(frozenset(pcs), root, 55, plan["style"] == "country",
                                      None, spaced=True, guides=bar.guides)
            strings = fretboard.strings(shape)
        keys = tuple(sorted(strings)) or tuple(m for m in range(low, high+1) if m % 12 in pcs)
        if not keys:
            continue
        exposed = not bottom[i] and sum(b-a for a, b, _ in front[i]) < 4
        family, start, length, answer = _cell(plan, bar, exposed, strings)
        if start+1 >= bar.cut:
            start = 0
        stop = min(bar.cut, start+length)
        acoustic = country_player.rhythm_guitar(plan, bar, exposed) if strings and i not in solos else None
        if acoustic:
            stop, answer, return_pick = acoustic
        sustain = _sustain(plan, bar, family, front[i], exposed)
        if sustain:
            delay, lower, upper = sustain
            stop = max(lower, upper)
        if answer and answer + (3 if family == "pick" else 1.5) >= stop:
            answer = None
        if (strings and family == "pick" and answer and not front[i] and i not in solos
                and bar.role == "Verse" and bar.cut >= 16 and not bar.last
                and plan["style"] in _TWO_FOUR
                and plan.get("density") == "balanced" and not plan.get("vocal_hook")
                and not any(b > 10 for _, b, _ in bottom[i])):
            # A short bass note and a picked chord used to lift together
            # halfway through a slow bar. Leave the two upper strings
            # ringing through beat three, lifting early before a turnaround.
            stop = max(stop, (12.5, 11., 13., 9.5)[bar.i % 4])
        full = closed or exposed or family == "pick" or (plan["style"] in ("rnb", "lofi") and not front[i])
        grip = _voicing(keys, bar, previous, center, front[i], bottom[i], start, stop, full)
        previous = grip
        peak = max((row[3] for row in source[i]), default=78)
        level = min(85, max(54, round(.72*peak + 17*bar.energy)))
        if bar.i % 4 == 3:
            level -= 4
        offset = i*16
        acoustic_hand = (acoustic and plan["design"].get("country_performance") == 1
                         and plan.get("humanize", .2) > 0
                         and (not plan.get("custom_sections") or plan.get("_audition", {}).get("generated_form")))

        def play(pitches, attack, end, accent=0, up=False, ring=None):
            spacing = None
            sweep = hand and bool(strings) and i not in solos and family in ("pulse", "hold") and len(pitches) > 1
            if sweep:
                width = abs(strings[pitches[-1]]-strings[pitches[0]])
                spacing = country_player.hand_spacing(bar, attack, up, width, plan["playing"]["country"],
                                                      rock=rock)
            elif acoustic_hand and family == "pulse" and len(pitches) > 1:
                width = abs(strings[pitches[-1]]-strings[pitches[0]])
                spacing = country_player.sweep_ms(bar, up, width)
            _stroke(notes, pitches, offset+attack, offset+min(stop, end), level+accent,
                    swing, strings, fingers, plan["bpm"], front[i], up,
                    offset+ring if ring is not None else None, spacing, sweep)

        # Vary the returning hook after choosing the grip. Its last answer
        # must not change the next inversion or undermine a featured solo.
        gesture = (gestures or {}).get(i) if i not in solos else None
        first = len(notes)
        # Reposition the top note inside the existing release. Keep the
        # low hand, the next inversion and any written strum in place.
        echo = None
        if pulse and i not in solos and not strings and len(grip) > 1:
            echo = _answer(pulse, bar, grip[-1], start, upper if sustain else stop, front[i], swing, slow)
        if (not front[i] and not (sustain or echo or gesture) and i not in solos
                and answer is None and family in ("hold", "pulse")):
            support = _verse_support(plan, bar, grip, bottom[i], start, stop)
            if support:
                damp = stop
                delay, stop = support
                if delay is None:
                    # Preserve the pick's travel across the strings.
                    play(grip, start, damp, ring=stop)
                else:
                    play(grip[:-1], start, damp)
                    play(grip[-1:], delay, stop, -10)
                continue
        picked_ballad = acoustic_hand and family == "pick" and plan["playing"]["country"] == "brushes"
        strokes = []
        opening = (ballad and bar.role == "Intro" and bar.cut >= 16 and not bottom[i] and i not in solos)
        if (opening or acoustic_hand and (family == "pulse" or picked_ballad)) and not gesture:
            strokes = country_player.backbeat(plan, bar, strings, grip, bottom[i], front[i], swing)
            if strokes and fills is not None and i not in fills and i-last_answer > 2:
                picked = country_player.crosspick(bar, strokes, bottom[i], front[i], swing)
                if picked is not strokes:
                    last_answer = i
                    strokes = picked
        elif (strings and family == "pulse" and not gesture and i not in solos
              and plan["design"].get("country_performance") == 1):
            strokes = country_trap.fingerstyle(plan, bar, grip, strings, bottom[i], front[i], swing)
        if strokes:
            stop = max(stop, max(row[2] for row in strokes))
            for stroke in strokes:
                play(*stroke, ring=country_player.treble_release(plan, bar, stroke, front[i]))
            continue
        if i not in solos:
            if phrased:
                if (not gesture and not plan["design"].get("lean") and plan.get("take") != "Space"
                        and not plan.get("vocal_hook") and plan.get("chord_rhythm") != "stabs"
                        and _answer_comp(plan, bar, grip, strings, play, stop, front[i], bottom[i], swing)):
                    continue
            elif _modern_comp(plan, bar, grip, strings, play, stop):
                continue
        # A swelling steel line leaves the attack free for a real picking
        # pattern. The two-guitar rule can otherwise silence both fingers.
        steel = acoustic_hand and plan["sounds"].get("melody") == "live:pedalsteel"
        if (duet and not steel and strings and len(front[i]) >= 2 and not gesture
                and family in ("pick", "pulse")
                and _two_guitars(bar, start, stop, grip, answer, front[i], bottom[i], swing, play)):
            continue
        if (acoustic_hand and family == "pulse" and not gesture
                and country_player.brush(bar, grip, answer, stop, front[i], bottom[i], swing, play,
                                         shuffle=shuffle, motion=plan["design"].get("country_motion") == 1)):
            continue
        if (bows and sustain and bar.role == "Verse" and bottom[i] and not bar.guides
                and not gesture and bar.i % 4 in (2, 3) and not closed):
            # Leave a full breath after the two-bar swell. A single quiet
            # string carries the change when there is no piano answer.
            if bar.i % 4 == 2:
                play(grip[-1:], 0., min(stop, 12.5), -6)
            elif not front[i]:
                if bar.i % 8 == 7 and "drums" in parts and not bar.last:
                    continue
                play(grip[:1], 0., min(stop, 7.5), -8)
            continue
        # If nobody answers the piano, let its upper finger ring across
        # beat three. Keep the bass hand short and the fourth bar clear.
        if (family == "pulse" and not answer and not front[i] and not gesture
                and plan["sounds"]["chords"] in _PIANO and plan.get("chord_rhythm") != "stabs"
                and bar.role in ("Hook", "Verse", "Loop", "Loop A", "Loop B")
                and bar.cut == 16 and not bar.last and bar.i % 4 != 3 and len(grip) > 1
                and not _cost(grip[-1], (), bottom[i], stop, 12.)):
            damp = stop
            stop = max(stop, 12. if bar.i % 2 else 10.75)
            play(grip[:-1], start, damp)
            play(grip[-1:], echo if echo is not None else start, stop, -4)
        elif echo is not None and (family != "pulse" or answer is None):
            play(grip[:-1], start, lower if sustain else stop)
            play(grip[-1:], echo, upper if sustain else stop, -4)
        elif sustain and len(grip) > 1:
            if answer:
                delay = answer + (-2 if answer > 3 else 2) if gesture else answer
            elif gesture:
                delay = 2 if gesture == "lift" else 4
            # A delayed answer must not enter directly on a sung semitone.
            if delay and any(a < delay+1.5 and b > delay and abs(lead-grip[-1]) in (0, 1, 13)
                             for a, b, lead in front[i]):
                delay = 0
            play(grip[:-1], 0, lower, -3 if bar.i % 4 == 1 else 0)
            # On the middle return the lead can finish the harmony. Lift
            # only its octave double. Both bows return for the last chorus.
            if (bows and bar.role == "Hook" and bar.visit and not bar.final_hook and bar.last
                    and bar.size >= 8 and plan["design"].get("phrase_dynamics") == 1
                    and not (delay or gesture or bar.guides or plan.get("custom_sections")
                             or plan.get("vocal_hook") or plan.get("edited_parts"))
                    and i not in solos and bottom[i] and len(front[i]) == 1):
                onset, end, top = front[i][0]
                if onset < .5 and end >= 5 and top-grip[-1] == 12:
                    continue
            play(grip[-1:], delay, upper, -4)
            if (bar.i % 4 == 1 and bar.size % 2 == 0 and i and not gesture and
                    chart[i-1][0].cut == 16 and i not in solos and i-1 not in solos):
                _join(notes, first, offset, front, bottom, i, swing)
        elif gesture and answer is None and len(grip) > 1 and stop-start >= 7 and not strings:
            play(grip[:-1], start, stop)
            delay = 2 if gesture == "lift" or stop-start < 8 else 4
            play(grip[-1:], start+delay, stop, -4)
        elif answer is None or len(grip) == 1:
            if gesture and strings and stop-start >= 5:
                stop -= 1.5
            play(grip, start, stop)
        elif family == "roll":
            if gesture and (answer > 3 or answer+3.5 < stop):
                answer += -2 if answer > 3 else 2
            play(grip[:-1], start, stop)
            play(grip[-1:], answer, stop, -4)
        elif acoustic and family == "pick":
            # Only a lower or middle string in a three-note grip can
            # answer the first thumb stroke without crossing the fingers.
            alternate = acoustic_hand and len(grip) == 3 and strings[grip[1]] <= 3
            country_player.fingerpick(grip, answer, return_pick, stop, front[i], swing, gesture, play,
                                      alternate=alternate)
        elif family == "pick":
            if gesture and answer == 6:
                answer = 5
            play(grip[:1], start, answer+1)
            play(grip[-1:], answer, stop, -3)
            if len(grip) == 3:
                third = 6 if gesture and answer == 4 else (9 if answer >= 5 else 7)
                play(grip[1:2], min(third, stop-1.5), stop, -6)
        else:
            play(grip, start, answer-(1 if exposed else 2.5))
            play(grip[-1:] if gesture or echo else grip[-2:], answer, stop, -7, up=True)
        if colors and not gesture and not echo and not strings and i not in solos:
            key = _color_key(bar, keys, notes[first:], front[i], bottom[i], swing,
                             offset, plan.get("arrangement_seed", plan["seed"]))
            if key:
                pitch, at, end = key
                stop = max(stop, end)
                play([pitch], at, end, -9)
        if family == "pick" and len(notes)-first > 1 and "bass" not in plan.get("edited_parts", ()):
            # In a partial grip the bottom string may be the bassist's
            # exact downbeat note. Let the thumb rest, keeping the other
            # fingers on their original strings and at their original times.
            t, d, thumb, _ = notes[first]
            if (thumb == grip[0] and thumb % 12 not in bar.guides and
                    any(key == thumb and a <= .5 and min(d, b)-a >= 2 for a, b, key in bottom[i])):
                del notes[first]
                del fingers[t, thumb]
    if (phrased and not plan.get("edited_parts")
            and not plan.get("vocal_hook") and not plan.get("custom_sections")):
        _answer_after_lead(notes, fingers, chart, front, swing,
                           compound=plan["design"].get("voice_leading") == 1)
    track[:] = notes
    if hasattr(track, "fingers"):
        track.fingers = fingers
