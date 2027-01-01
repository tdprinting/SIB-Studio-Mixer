"""Bowed and blown leads, and a second acoustic take for the chorus."""
from __future__ import annotations

from dataclasses import replace
import random

import numpy as np
from scipy import signal

from . import guitar, recorded_tone, songcraft


def active(plan, part):
    return (plan.get("style") == "country" and songcraft.active(plan, "studio_depth")
            and part not in plan.get("edited_parts", ()))


def kit(plan):
    """The drummer keeps the same kit and velocity layers after a grid edit."""
    if (plan.get("style") == "country" and plan["sounds"].get("drums") in ("kit:country", "kit:brushroom")
            and songcraft.active(plan, "studio_depth")):
        return (plan.get("playing") or {}).get("country")


def phrasing(plan, part):
    """An automatic acoustic band, before grid edits or a performed take."""
    if ((plan.get("design") or {}).get("country_touch") != 1 or not active(plan, part)
            or plan.get("sketch") or plan.get("instrument_clip") or plan.get("vocal_fit")
            or plan.get("custom_sections") and not plan.get("_audition", {}).get("generated_form")
            or plan.get("humanize", .2) <= 0):
        return False
    if part == "drums":
        from . import song_lead
        feel = kit(plan)
        return ((feel == "brushes" or feel == "train" and song_lead.active(plan))
                and not (plan.get("rhythm") or {}).get("hook_edits"))
    return part in ("melody", "counter") and plan["sounds"].get(part) in ("live:solo", "live:harmonica")


def _pressure(seconds, strength, fiddle, linked, continuing, velocity):
    """Shape a bow or a breath. Leave fast passing notes to the recording."""
    if seconds <= .32 or not strength:
        return ()
    amount = min(1., strength * 1.8) * min(1., (seconds-.32)/.44)
    # A joined note carries its energy into the next stroke. Leave the
    # biggest release for the last breath of the phrase. Heavier accents
    # speak near the frog of the bow, softer ones rise through the middle.
    onset = .06 if linked else .16 if fiddle else .24
    front = velocity >= 89
    end = .12 if continuing else .38 if fiddle else .49
    dips = (onset, 0. if front else .055, .065 if front else 0.,
            end * (.48 if front or not fiddle else .27), end)
    return tuple(1.-amount*x for x in dips)


def envelope(pressure, position):
    """The same control points drive sampler gain and MIDI expression."""
    return np.interp(position, (0., .24, .52, .79, 1.), pressure)


def midi_pressure(msgs, channel, first, duration, pressure, rate):
    if duration < 2:
        return
    ticks = np.arange(0, duration, max(1, round(.014*rate)))
    values = np.rint(127*envelope(pressure, ticks/duration)).astype(int)
    last = None
    for tick, value in zip(ticks, values):
        if value != last:
            msgs.append((first+int(tick), 0, bytes([0xB0 | channel, 11, value])))
            last = value
    msgs.append((first+duration, 1, bytes([0xB0 | channel, 11, 127])))


def inflect(plan, part, notes, strength):
    """Use the same slow scoop, slur and vibrato curves in MIDI and audio."""
    from . import performance
    name = plan["sounds"][part]
    if (name not in ("live:solo", "live:harmonica") or part not in ("melody", "counter")
            or not active(plan, part)):
        return notes
    fiddle = name == "live:solo"
    step = 15./plan["bpm"]
    breathe = phrasing(plan, part)
    from . import country_lines
    feel = (plan.get("playing") or {}).get("country")
    natural = (breathe or feel == "trap" and plan.get("humanize", .2) > 0) and country_lines.enabled(plan)
    detached = .315 if feel == "brushes" else .36
    touch_at = performance.expression(plan, part, plan["arrangement_seed"] ^ (0x1D78 if fiddle else 0xA67))
    played = []
    for i, (t, d, m, v, *_) in enumerate(notes):
        # The bow can arrive just ahead of the written downbeat.
        rng = touch_at(round(t))
        # The sampler plays these instruments monophonically. Match that
        # on a pitch-bending MIDI channel before sending the next gesture.
        if i+1 < len(notes):
            d = min(d, max(.025, notes[i+1][0]-t-.008/step))
        seconds = d*step
        linked = False
        bend = speed = depth = 0.
        if played:
            s, length, old, *_ = played[-1]
            linked = (t-s-length)*step < .09 and 0 < abs(m-old) <= 5
            if linked and seconds > .145:
                # A bow change or a harmonica draw begins close to the
                # previous pitch, then settles quickly on the new note.
                bend = max(-.84, min(.84, (old-m)*(.26 if fiddle else .19))) * strength
                speed = min(seconds*.32, (.047 if fiddle else .066) + .008*abs(old-m))
        if not linked and seconds > .35:
            bend = (-.31 if fiddle else -.55)*strength*rng.uniform(.63, 1.15)
            speed = min(seconds*.28, .079 if fiddle else .117)
        if seconds > .39:
            depth = (.075 if fiddle else .055)*strength*rng.uniform(.78, 1.21)
        # Higher reeds speak at a lower breath pressure. Back off before
        # choosing the sample so the MIDI and the played draw agree.
        if natural and not fiddle and m > 70:
            v = max(1, v-min(11, m-70))
        pressure = ()
        if breathe:
            joining = (i+1 < len(notes) and (notes[i+1][0]-t-d)*step < .09
                       and 0 < abs(m-notes[i+1][2]) <= 5)
            pressure = _pressure(seconds, strength, fiddle, linked, joining, v)
        mode = "slur" if linked else "bow" if fiddle else "draw"
        if natural and fiddle:
            # The sustained soloist already plays vibrato. Keep it, leaving
            # just a little movement when the bow changes direction.
            depth *= .24
            bend *= .58
            if (feel == "brushes" and plan["design"].get("country_release") == 1
                    and .225 <= seconds < detached and not linked
                    and (i+1 == len(notes) or (notes[i+1][0]-t)*step >= .54)):
                # A detached bow in a slow ballad has time to speak. Keep
                # its written length and leave the next quick pickup short.
                v = max(1, v-4)
            elif seconds < detached and (not linked or seconds < .25):
                mode = "spiccato"
                bend = speed = depth = 0.
                pressure = ()
                d = min(d, .205/step)
            elif not linked and v >= 86:
                mode = "accent"
        touch = guitar.Touch(-1, mode, bend, speed, depth, rng.uniform(4.65, 5.68),
                             expressive=True, pressure=pressure)
        played.append((t, d, m, v, touch))
    return played


def play(name, events, sr, frames, index, stroke, sample, *, first=0):
    """Overlap only the ends of joined bows or breaths, with smooth releases."""
    out = np.zeros((frames, 2), np.float32)
    counts, sources = {}, {}
    fiddle = name == "solo"
    for i, (t, m, v, d, touch) in enumerate(events):
        start = round(t*sr)
        if start >= frames or d <= 0 or v <= 0:
            continue
        short = fiddle and touch.mode == "spiccato" and bool(index.get("fiddle_short"))
        group = "fiddle_short" if short else name
        root = min(index[group], key=lambda k: (abs(k-m), k))
        hard = v >= 76 if short else v >= (99 if fiddle else 86) or touch.mode == "accent"
        file = stroke(group, root, hard, counts, index)
        if i < first:
            continue
        key = (file, recorded_tone.shift(file, m-root))
        wave = sample(*key, sr)
        if key not in sources:
            # The detached notes are aligned and matched over their first
            # 150 ms. A sustain meter would mostly measure the room tail.
            sources[key] = (0, 1., 1.) if short else recorded_tone.prepare(wave, sr, name)
        trim, level, support = sources[key]
        wave = wave[trim:]
        linked = i+1 < len(events) and events[i+1][4].mode == "slur"
        tail = .17 if fiddle else .122
        stop = min(frames, start+round((d+tail)*sr))
        if i+1 < len(events):
            stop = min(stop, round((events[i+1][0]+(.041 if linked else .005))*sr))
        if stop-start > len(wave) and round((d+.05)*sr) > len(wave):
            wave = recorded_tone.sustain(wave, sr, stop-start)
        n = min(stop-start, len(wave))
        if n < 4:
            continue
        # _warp may share the cached recording when the gesture is flat.
        y = guitar._warp(wave, touch, n, sr) * (level*(v/112.)**1.19)
        onset = .003 if short else .039 if touch.mode == "slur" else .013
        ramp = min(n//3, max(2, round(sr*onset)))
        y[:ramp] *= np.linspace(0., 1., ramp, dtype=np.float32)[:, None]
        bloom = min(n, round(.47*sr))
        y[:bloom] *= np.linspace(support, 1., bloom, dtype=np.float32)[:, None]
        if touch.pressure:
            position = np.arange(n, dtype=np.float32)/max(1., d*sr)
            y *= envelope(touch.pressure, position).astype(np.float32)[:, None]
        fade = min(n//2, max(round((.046 if linked else .022)*sr), n-round(d*sr)))
        y[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)[:, None]
        # The recording can cover the whole written note but end partway
        # through its release. Leave the rest of the tail silent.
        out[start:start+n] += y
    return out


def band_performance(plan):
    """Only fresh performances. Imported sources and manual forms own their timing."""
    if ((plan.get("design") or {}).get("country_groove") == 1
            and plan.get("humanize", .2) > 0 and not plan["design"].get("lean")):
        from . import country_lines
        if country_lines.enabled(plan):
            return plan["playing"]["country"]


def mark_electric(plan, score, chart):
    """Resolve a picked phrase on a chord tone. Never fill the rest with new notes."""
    if (not isinstance(score, guitar.Notes) or not score
            or plan["sounds"].get("melody") not in ("live:twang", "live:clean", "live:bridgegtr")
            or band_performance(plan) not in ("highway", "radio", "porch", "shuffle")
            or not active(plan, "melody") or plan.get("vocal_hook")
            or "chords" in plan.get("edited_parts", ()) or plan["guitar"].get("mode") == "written"):
        return
    from . import theory
    cfg = plan["guitar"]
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    step = 15./plan["bpm"]
    last = -99
    notes = sorted(score)
    for i, (t, d, m, *_) in enumerate(notes):
        j = int(t//16)
        if j in score.solos or not 55 <= m <= 81 or t-last < 36 or not 0 <= j < len(chart):
            continue
        bar, pcs, _ = chart[j]
        if (not bar.has_chords or bar.root_pc is None or d*step < .306
                or m % 12 not in pcs or t % 16+2 > bar.cut
                or i+1 < len(notes) and (notes[i+1][0]-t-d)*step < .11):
            continue
        prev, hold, source = notes[i-1][:3] if i else (-9, 0, m)
        gap, distance = (t-prev-hold)*step, source-m
        # A small gap is a fresh pick from the previous fret. Keep the
        # intervening silence. Truly connected notes already have a slur.
        if (cfg["slides"] and 0 < abs(distance) <= 3 and .071 < gap < .385
                and source % 12 in scale and t % 16 >= 4 and int(prev//16) == j):
            score.landings[t, m] = ("slide", distance)
        else:
            # Approach a minor third from the second by one fret. The
            # major third and fifth take a whole step from the scale.
            target = (m-bar.root_pc) % 12
            below = 1 if target == 3 else 2
            if (not cfg["bends"] or d*step < .395 or target not in (3, 4, 7)
                    or (m-below) % 12 not in scale or t % 16 < 4 and not 0 < abs(distance) <= 4):
                continue
            score.landings[t, m] = ("bend", -below)
        last = t


def rhythm_guitar(plan, bar, exposed):
    """Let the acoustic ring behind beat three, with a breath at each turnaround.

    Return the release, the second stroke and, for fingerpicking, the
    returning finger. The chord player still owns the grip and string map.
    """
    band = (plan.get("playing") or {}).get("country")
    cfg = plan.get("guitar") or {}
    if (plan.get("style") != "country" or plan["design"].get("country_touch") != 1
            or band not in ("brushes", "porch", "shuffle", "train", "highway", "radio")
            or not cfg.get("comp") or cfg.get("mode") not in ("pick", "strum", "auto")
            or plan["sounds"]["chords"] not in ("live:guitar", "live:steelgtr", "live:nylon")
            or bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B") or bar.cut < 16):
        return None
    phase = bar.i % 4
    light = plan.get("take") == "Space" or plan.get("density") == "open" or plan["design"].get("lean")
    quiet = light or bar.role == "Verse"
    short = band in ("train", "highway", "radio")
    stop = (13.75, 14.5, 13.25, 11.5)[phase]
    if not exposed:
        stop -= (.75 if quiet else 0.) + (.75 if short else 0.)
    if cfg["mode"] == "pick":
        # Space out the three existing plucks. The middle string comes
        # back with the alternating bass, then lingers under the singer.
        later = phase == 1 and not light
        return stop, 6 if later else 4, 10 if later else 8
    # A return sweep catches the treble strings on alternate bars. Keep
    # the verse to the downstroke alone and let the heel lift naturally.
    sweep = not phase % 2 and (exposed or not quiet)
    return stop, (10 if band == "shuffle" else 8) if sweep else None, None


def sweep_ms(bar, up, width):
    """Let the opening chord bloom, then come back across the treble more quickly."""
    # These are mostly two-string grips. Limit the whole sweep on a wider
    # shape so the upper notes still belong to the same stroke.
    if up:
        return min(12., 20./max(1, width))
    return min((21., 24., 18., 26.)[bar.i % 4], 32./max(1, width))


def hand_spacing(bar, beat, up, width, band, *, rock=False):
    """Milliseconds per string. The bass stroke leads a quicker treble return."""
    # Keep the opening of each phrase recognizable. Let the hand relax
    # on the way into a change, then tighten it for a fast snare roll.
    span = (24., 39., 47., 51., 54.)[min(4, max(0, width-1))]
    pace = (1., 1.08, .92, 1.12)[bar.i % 4]
    if bar.role == "Outro":
        pace *= 1.15
    elif bar.role == "Pre-Hook" or bar.final_hook:
        pace *= .92
    if band in ("train", "trap"):
        pace *= .82
    if up:
        pace *= .58
    elif beat:
        pace *= .88
    if rock:
        # Open the chord with a wider sweep, especially on the bass side.
        return min(72., span*pace*(1.22 if up else 1.36))/max(1, width)
    return min(58., span*pace)/max(1, width)


def _brush_strings(strings, chord, grip, available, count):
    """Prefer adjacent strings in the existing hand shape, near the arranged voicing."""
    best, chosen = (), ()
    for i in range(len(chord)):
        run = []
        for m in chord[i:i+count]:
            if m not in available or (run and strings[m]-strings[run[-1]] > 1):
                break
            run.append(m)
        if run:
            score = len(run), len(set(run).intersection(grip)), len({m % 12 for m in run}), run[-1]
            if score > best:
                best, chosen = score, tuple(run)
    return chosen


_PORCH_DOWNSTROKE_END = 8.35


def backbeat(plan, bar, strings, grip, low, front, swing):
    """Share beats one and three with the bass. Give a fill the end of the phrase."""
    from . import drums
    band = plan["playing"]["country"]
    pattern = (band == "brushes" and plan["design"].get("country_motion") == 1
               and (plan.get("guitar") or {}).get("mode") == "pick" and not plan.get("vocal_hook"))
    opening = pattern and bar.role == "Intro" and not low
    if (not plan.get("rhythm") or not songcraft.active(plan, "studio_depth")
            or plan.get("density") != "balanced" or plan.get("take") == "Space"
            or plan["design"].get("lean") or (not low and not opening) or len(strings) < 3
            or band not in ("porch", "train", "shuffle", "radio", "highway", "brushes")):
        return []
    chord = tuple(sorted(strings, key=strings.__getitem__))
    if len(set(strings.values())) != len(chord) or tuple(sorted(strings)) != chord:
        return []
    full = bar.role != "Verse"
    phase = bar.i % 4
    turn = phase == 3 or bar.last
    side = plan["design"]["motif"] % 3
    strokes = []

    def safe(m, t, length):
        end = t + length
        return (not any(a < end and b > t and abs(m-key) in (0, 1, 11, 13) for a, b, key in front)
                and not any(a < end and b > t and (abs(m-key) < 4 or m-key in (11, 13))
                            for a, b, key in low))

    def thumb(at, alternate=False):
        sounding = next((key % 12 for a, b, key in low if a <= at+.5 < b), bar.root_pc)
        prefer = (bar.root_pc+7) % 12 if alternate else bar.root_pc
        choices = [m for m in chord if strings[m] <= 3 and m <= 57 and safe(m, at, 3)]
        if choices:
            prior = strokes[0][0] if alternate and strokes else ()
            if pattern:
                # Let the bass player keep the bottom octave. On three the
                # thumb alternates to the fifth or an available inner root.
                if alternate:
                    choices = [m for m in choices if m < chord[-1]
                               and m % 12 in (prefer, bar.root_pc)] or choices
                m = min(choices, key=lambda k: (k in prior, k % 12 != prefer, k % 12 != sounding, k))
            else:
                m = min(choices, key=lambda k: (2*(k % 12 != sounding)+(k % 12 != prefer), k in prior, k))
            strokes.append(((m,), at, at+3.4, -6 if alternate else -1, False))

    def pick():
        """Alternate two bass strings under a two-bar reply on the top strings."""
        if turn or len(chord) < (3 if pattern else 4):
            return []
        flip = (plan["design"]["motif"] + phase) % 2
        # A singer or lead gets the strong beat. Keep the same hand across the
        # pattern and let the fingers move between the thumb strokes.
        thumb(0)
        thumb(8, alternate=True)
        if len(strokes) != 2:
            return []
        bottom = {n[0][0] for n in strokes}
        top = [m for m in chord if strings[m] >= 2 and m > max(bottom)]
        if not top or (len(top) < 2 and not pattern):
            return []
        # Hold the thumb on its own string until just before it moves again.
        for i, (keys, t, _, accent, up) in enumerate(strokes):
            strokes[i] = (keys, t, t+(6.8 if not i else 6.35), accent-2, up)

        def treble(at, strong, high, end):
            onset = drums.apply_swing(at, swing)
            previous = strokes[-1][0] if len(strokes) > 2 else ()
            candidates = [m for m in top if m not in previous and safe(m, onset, min(2., end-onset))]
            if not candidates:
                return
            used = {keys[0] % 12 for keys, *_ in strokes}
            required = set(bar.guides)-used if pattern else ()
            m = min(candidates, key=lambda m: (m % 12 not in required, m % 12 in used,
                                                 m not in grip, -m if high else m))
            close = any(abs(a-onset) < .75 for a, _, _ in front)
            accent = (-6 if strong else -12) - (5 if close else 0)
            strokes.append(((m,), at, end, accent, False))

        answer = 6 if phase == 1 else 4
        if not front and phase == 2:
            treble(2, False, False, 7.6)
        if pattern and any(abs(a-answer) < .8 for a, _, _ in front):
            # The fingers can take the adjacent eighth while the thumb
            # stays put, even with a moving steel line over the chord.
            other = 10-answer
            if all(abs(a-other) >= .8 for a, _, _ in front):
                answer = other
        treble(answer, True, not flip, 11.7)
        if len(front) < 3 or not phase:
            treble(10 if flip else 12, False, bool(flip), 15.4)
        minimum = 3 if pattern else 4
        return sorted(strokes, key=lambda stroke: stroke[1]) if len(strokes) >= minimum else []

    def brush(at, end, accent, up=False, light=False):
        t = drums.apply_swing(at, swing)
        if t+.95 > end:
            return
        close = any(abs(a-t) < .7 for a, _, _ in front)
        count = 2 if light else 3 if close or not full or up else 4
        available = {m for m in chord if m >= 48 and safe(m, t, min(2, end-t))}
        shape = _brush_strings(strings, chord, grip, available, count)
        if shape and (len(shape) >= 2 or not close):
            # Let more strings carry the chord without increasing the accent.
            weight = 4*max(0, len(shape)-2) + (5 if close else 0)
            strokes.append((shape, at, end, accent-weight, up))

    if (plan.get("design") or {}).get("nashville_strum") == 1 and band in ("porch", "radio"):
        # Authentic continuous Nashville rolling acoustic guitar strumming (D - D U - U D U):
        # Every stroke rings smoothly into the next stroke (zero robotic mid-bar mute gaps!),
        # with crisp Verse-vs-Chorus dynamic bloom so the Chorus jumps wider & fuller!
        if full:
            brush(0, 4.15, -4)
            brush(4, 6.15, 0)
            brush(6, 8.15, -10, up=True, light=True)
            brush(8, 10.15, -6)
            brush(10, 12.15, -10, up=True, light=True)
            brush(12, 14.25 if not turn else 14.8, -1)
            if not turn and not bar.last:
                brush(14, 15.9, -12, up=True, light=True)
        else:
            # Lighter, palm-guided verse strumming leaving warm open space for vocals.
            brush(0, 4.15, -10)
            brush(4, 6.15, -6)
            brush(6, 8.15, -16, up=True, light=True)
            brush(8, 10.15, -12)
            brush(10, 12.15, -15, up=True, light=True)
            brush(12, 14.25 if not turn else 14.8, -7)
            if not turn and not bar.last and bar.i % 4 != 3:
                brush(14, 15.85, -18, up=True, light=True)
        if set(bar.guides).issubset({m % 12 for shape, *_ in strokes for m in shape}) and len(strokes) >= 3:
            return sorted(strokes, key=lambda stroke: stroke[1])
        strokes = []

    if band == "brushes":
        mode = plan["guitar"]["mode"]
        if mode == "pick" or mode == "auto" and not full:
            strokes = pick()
        elif not turn:
            brush(0, 9.65, -4)
            if len(front) < 3:
                brush(10 if phase == 1 else 8, 15.5, -12, up=True, light=True)
    elif band in ("porch", "train", "shuffle"):
        if turn:
            return []
        if full or not phase % 2:
            thumb(0)
        # One soft return stroke in the second bar when there is room.
        # The train snare is already playing those subdivisions.
        tuck = phase == 1 and full and band != "train" and len(front) < 3
        hold = _PORCH_DOWNSTROKE_END if band == "porch" else 7.5
        brush(4, 5.8 if tuck else hold, -4 if full else -7)
        if tuck:
            brush(6, 8.7, -18, up=True, light=True)
        elif full and phase == 2 and band != "train":
            thumb(8, alternate=True)
        light = (not full and phase % 2) or (band == "train" and phase == 0)
        brush(12, 15.65 if band == "porch" else 15.05, -10 if phase == 2 else -7,
              up=phase == 1 and side == 0, light=light)
    elif band == "highway" and band_performance(plan):
        if turn and not full:
            return []
        # Keep the wrist moving in eighths, missing strings on the way
        # back down. Let the upper pair ring over the next bass stroke.
        if turn:
            brush(0, 9.8, -4)
        elif (phase+side) % 2 == 0:
            brush(0, 5.77 if full else 9.75, -6)
            if full:
                # A lead figure or a bass pickup already marks the turn.
                # Save the last downstroke for a gap in both lines.
                reply = len(front) < 2 and not any(a >= 11 for a, _, _ in low)
                brush(6, 11.8 if reply else 12.85, -17, up=True, light=True)
                if reply:
                    brush(12, 15.25, -10, light=bool(front))
            elif not any(9 <= t < 12 for t, _, _ in front):
                brush(10, 13.75, -19, up=True, light=True)
        else:
            thumb(0)
            brush(4, 9.65 if full else 10.15, -5 if full else -10)
            if full and len(front) < 3:
                brush(10, 14.5, -17, up=True, light=True)
            elif not full and not front and phase == 2:
                brush(12, 15.25, -18, light=True)
    elif not full and turn:
        return []
    elif (phase+side) % 2 and not turn:
        thumb(0)
        brush(4, 9.65, -6)
        if full:
            brush(10 if band == "radio" else 12, 15.3, -10, up=True, light=True)
    else:
        # A longer chord, with the treble strings anticipating the return.
        brush(0, 10.5 if turn else 9.65 if side == 0 else 7.65, -3)
        if full and phase == 0 and band == "highway" and side:
            brush(8, 11.6, -6, up=True)
            if len(front) < 3:
                brush(12, 14.75, -12, light=True)
        elif not turn:
            brush(10 if side == 0 or band == "radio" else 8, 14.8, -8, up=True, light=True)
    # Keep all required thirds, sevenths and suspensions. The regular
    # voicing wins whenever a shortened stroke would lose one.
    if not set(bar.guides).issubset({m % 12 for shape, *_ in strokes for m in shape}):
        return []
    return strokes


def treble_release(plan, bar, stroke, front):
    """Keep the last string ringing over beat three of a relaxed porch strum."""
    shape, beat, end, _, up = stroke
    if (plan["design"].get("country_release") != 1 or (plan.get("playing") or {}).get("country") != "porch"
            or up or beat != 4 or end != _PORCH_DOWNSTROKE_END or len(shape) < 2 or bar.cut < 16
            or not guitar.country_acoustic(plan)):
        return None
    # Only the normal downstroke can ring. Shortened strums make space
    # for the returning pick. Stop early when a lead shares the register.
    top = shape[-1]
    stop = (11.4, 10.1, 10.8, 9.7)[bar.i % 4]
    for a, b, key in front:
        if b > end and a < stop and abs(top-key) in (0, 1, 11, 12, 13):
            stop = min(stop, a-.5)
    return stop if stop > end else None


def crosspick(bar, strokes, low, front, swing):
    """Separate a late brush into picked strings without adding notes."""
    from . import drums
    if (not strokes or bar.role not in ("Hook", "Verse") or bar.i % 8 not in (5, 6)
            or bar.last or bar.cut < 16 or not low or any(t > 9.5 for t, _, _ in low)):
        return strokes
    shape, beat, end, accent, up = strokes[-1]
    if beat not in (4, 8, 10, 12) or not 2 <= len(shape) <= 4:
        return strokes
    # Let a call finish before touching the treble strings. If the lead
    # overlaps the stroke, keep the original short brush under it.
    if any(b > beat-.4 for _, b, _ in front):
        return strokes
    # A three-string roll can run from two to three. Split a later
    # double stop over the snare. The final upstroke uses the drummer's
    # swing clock and has to release in time to change grips.
    if beat == 4:
        times = (6, 8) if len(shape) >= 3 else (8,)
    else:
        times = (14,) if beat == 12 else (12,)
    last = drums.apply_swing(times[-1], swing)
    end = min(15.75, max(end, last+1.25))
    if end-last < .65:
        return strokes
    # The chord renderer reverses an upstroke. Detach the low string
    # from an upstroke and the high string from a downstroke.
    split = len(times)
    held = shape[split:] if up else shape[:-split]
    picked = shape[:split][::-1] if up else shape[-split:]
    response = [(held, beat, end, accent+2, up)]
    for pitch, t in zip(picked, times):
        start = drums.apply_swing(t, swing)
        if any(a < end and b > start and (abs(pitch-m) < 4 or pitch-m in (11, 13))
               for a, b, m in low):
            return strokes
        response.append(((pitch,), t, end, accent+(2 if t == 12 else -1), False))
    return [*strokes[:-1], *response]


def brush(bar, grip, answer, stop, front, bass, swing, play, *, shuffle=False, motion=False):
    """Share the backbeat with the bass, reusing only the written strings."""
    from . import drums
    phase = bar.i % 4
    if len(grip) < 2 or stop < 9:
        return False
    # A complete sixth chord over a sustained root can wait for beat
    # two. Keep a seventh, suspension or an incomplete grip on beat one.
    sixth = (motion and shuffle and not front and phase == 0 and bar.guides
             and set(bar.guides) == {(bar.root_pc+9) % 12} <= {m % 12 for m in grip}
             and any(a < .5 and b > 4 and m % 12 == bar.root_pc for a, b, m in bass))
    if shuffle and not answer and not bar.last and swing >= .1 and (not bar.guides or sixth):
        # The bass owns one and three. Brush beat two, then let the top
        # string fall on the late eighth of the next bar. Split the same
        # grip so a sparse take stays as light as the player asked for.
        at = drums.apply_swing(6, swing)
        release = min(stop, 11.9) if phase == 1 else 8.6 if phase == 0 else 7.4
        room = not any(3.45 <= a < at+.6 or (a < release and b > 4 and abs(m-k) in (0, 1, 11, 13))
                       for a, b, k in front for m in grip)
        if phase != 3 and room and any(a < .5 and b > 4 for a, b, _ in bass):
            if phase == 1:
                play(grip[:-1], 4, 7.6, -5)
                play(grip[-1:], 6, release, -7, up=True)
            else:
                play(grip, 4, release, -5)
            return True
    if answer:
        # Two repeated pairs can give us a thumb, a brush and a reply.
        if phase != 0 or len(grip) != 2 or answer < 8:
            return False
    elif phase == 2:
        # Leave the downbeat open only when the bass can carry it.
        if not any(a < .5 and b > 3 for a, b, _ in bass):
            return False
    elif phase != 1:
        return False
    for step in ((4,) if answer else (4, 6)):
        at = drums.apply_swing(step, swing)
        if any(abs(start-at) < .5 or (start < at+2 and end > at and abs(pitch-m) in (0, 1, 13))
               for start, end, pitch in front for m in grip):
            continue
        if answer:
            play(grip[:1], 0, 3.45)
            play(grip, step, answer-1, -3)
            play(grip[1:], answer, stop, -8)
        elif phase == 1:
            play(grip[:1], 0, min(6.25, at+1.5))
            play(grip[1:], step, stop, -3, up=step == 6)
        else:
            play(grip, step, stop, -2, up=step == 6)
        return True
    return False


def fingerpick(grip, answer, reply, stop, front, swing, gesture, play, *, alternate=False):
    """Keep the thumb in time. Change fingers to avoid picking a sung note."""
    from . import drums
    high, inner = grip[-1:], grip[1:-1]
    if alternate:
        reply = 8
    if len(grip) == 3 and front:
        # Only the two existing fingers move. Prefer the normal roll when
        # the tune leaves room. A held fiddle note can reverse its order.
        def conflicts(pair):
            a, b, top, middle = pair
            # Let the thumb land with the bass on three. A clashing
            # melody can still move it or ask the treble finger to reply.
            cost = 2*(b != 8) + 2*(middle != inner) if alternate else 0
            for t, pitch in ((a, top[0]), (b, middle[0])):
                step = drums.apply_swing(t, swing)
                for start, end, key in front:
                    if start <= step+1.5 and end > step and abs(pitch-key) in (0, 1, 13):
                        cost += 10*min(1., end-step)
                    if abs(step-start) < .75:
                        cost += 1
            return cost

        first = (4, 6) if answer == 4 else (6, 4)
        second = (8, 10) if reply == 8 else (10, 8)
        options = [(a, b, top, middle) for a in first for b in second if b+2 <= stop
                   for top, middle in ((high, inner), (inner, high))]
        answer, reply, high, inner = min(options, key=conflicts)
    # Returning hooks vary their damping, leaving both onsets in place.
    lift = .75 if gesture == "lift" else 0.
    close = .75 if gesture == "close" else 0.
    thumb = alternate and reply == 8 and inner == grip[1:-1]
    play(grip[:1], 0, 6.25 if thumb else 7.5)
    play(high, answer, stop-1.5+lift if inner else stop-close, -6 if thumb else -5)
    play(inner, reply, stop-close, -3 if thumb else -9)


def doubles(plan):
    return (active(plan, "chords") and guitar.accompany(plan)
            and plan["sounds"]["chords"] in ("live:guitar", "live:steelgtr", "live:nylon"))


def double(audio, notes, plan, sections, sr, *, window=None):
    """Double the played upper strings with a different recorded guitar.

    Both microphones belong to the chord stem and play the same MIDI notes.
    Use short section buffers to avoid keeping a second full song in memory.
    """
    from . import session
    if (not notes or not doubles(plan) or not session.installed()
            or len(notes[0]) < 5 or not isinstance(notes[0][4], guitar.Touch)):
        return
    other = "guitar" if plan["sounds"]["chords"] == "live:steelgtr" else "steelgtr"
    if other not in session._players():
        return
    step = 15./plan["bpm"]
    rng = random.Random(plan["arrangement_seed"] ^ 0x31B8)
    offset = visit = 0
    begin, stop = window if window is not None else (0., float("inf"))
    for role, bars, _, parts in sections:
        lo = offset
        offset += 16*bars
        if lo >= stop:
            break
        if role not in songcraft.CHORUS or "chords" not in parts:
            continue
        start = max(0, round((lo-begin)*step*sr))
        end = min(len(audio), round((min(stop, offset)-begin)*step*sr))
        second = []
        last = -10
        for t, d, m, v, touch in notes:
            # A downstroke may lead the beat by a few milliseconds.
            if not lo <= t+.05 < offset or m < 50 or touch.mode == "mute":
                continue
            if t-last > .5:
                delay = rng.uniform(.009, .026)
            last = t
            at = max(0., (t-lo)*step + delay + rng.uniform(-.003, .003))
            velocity = max(1, min(112, round(v*rng.uniform(.84, 1.09))))
            second.append((at, m, velocity, d*step*rng.uniform(.76, .98),
                           replace(touch, noise="", soft=velocity < 65)))
        if not second:
            continue
        if end-start < 4:
            # Earlier hooks still advance the player's delay and dynamics.
            visit += 1
            continue
        second.sort(key=lambda e: e[0])
        first = 0
        if window:
            shift = max(0., (round(begin*step*sr)-round(lo*step*sr))/sr)
            first = sum(at < shift for at, *_ in second)
            second = [(max(0., at-shift), *rest) for at, *rest in second if at < (stop-lo)*step]
        layer = session.play(other, second, sr, end-start, expressive=True, first=first)
        # Leave the thumb and bass centered. Blend the second player's pick
        # on the right, opening up on later choruses and the B half of loops.
        sos = signal.butter(2, min(.9, 2*173/sr), "highpass", output="sos").astype(np.float32)
        right = signal.sosfilt(sos, layer.mean(axis=1))
        original = audio[start:end]
        ref = np.sqrt(np.mean(original**2))
        level = np.sqrt(np.mean(right**2))
        if min(ref, level) < 1.e-6:
            continue
        amount = .54 if visit or role == "Loop B" else .46
        if plan.get("take") == "Space":
            amount *= .73
        right *= float(np.clip(ref/level, .55, 2.1))*amount
        fade = min(len(right)//2, round(.042*sr))
        edge = np.linspace(0., 1., fade, dtype=np.float32)
        right[:fade] *= edge
        right[-fade:] *= edge[::-1]
        original[:, 0] += right*.12
        original[:, 1] += right
        visit += 1
