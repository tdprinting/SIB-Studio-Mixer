"""Write a short topline and perform it with connected, recorded vowels."""
from bisect import bisect_left
from functools import lru_cache
from io import BytesIO
import json
from pathlib import Path
import random
from zipfile import ZipFile

import numpy as np
import soundfile as sf

from . import phrases, refrain, vocal_phrasing, duet, live_vocals, flow, vocal_takes, sends
from .drums import apply_swing, swing_for


BANK = Path(__file__).resolve().parents[2] / "data" / "vocal-phrases.zip"
MELODIC = ("runs", "harmony", "ensemble", "refrain", "duet")


def modern(plan):
    return (plan.get("vocal_hook", {}).get("version") in (2, 3)
            and plan["sounds"].get("counter") == "live:voxair")


def _neighbor(scale, note, distance):
    """Move by sung scale degrees, including through pentatonic scales."""
    index = bisect_left(scale, note)
    if index and (index == len(scale) or note-scale[index-1] <= scale[index]-note):
        index -= 1
    return scale[max(0, min(len(scale)-1, index+distance))]


def write(plan, *, vary=False):
    """Question, response, restatement and cadence. Durations in sixteenths."""
    rng = random.Random(plan["seed"] ^ 0x5A37)
    mode = plan["vocal_hook"]["mode"]
    if flow.mode(plan) and mode in MELODIC:
        return flow.topline(plan)
    if mode == "refrain":
        return refrain.write(plan, vary=vary)
    if mode == "duet":
        return duet.write(plan)
    scale = phrases.pitches(plan["root"], plan["scale"])
    pcs = phrases.harmony(plan["chords"], plan["loop_bars"])
    center = rng.choice((66, 67, 68, 69, 70))
    entry = rng.choice((0, 2, 4, 6))
    lift = rng.choice((-1, 1, 1))
    turn = rng.choice(((2, 1, 0), (0, 1, 0, -1, 0), (1, 2, 1, 0), (2, 1, -1, 0)))
    call = rng.choice(((2, 1), (0, lift), (-1, 1), (1, 2), (2, 1)))
    held = rng.choice((2.5, 3., 3.5, 4.))
    answer = rng.choice((0, 2, 3, 4))
    # A slow ballad can fit a run into half a beat. At double time use more room.
    step = min(1.55, max(.68, plan["bpm"] / 106))
    if mode == "chop":
        shift, repeat, landing = entry % 4, 3, 8
        response = (6, 9, 10)
        if vary:
            # One offbeat retrigger belongs to the whole hook. Give the
            # alternate bars a shorter pickup into their accented slice.
            timing = random.Random(plan["seed"] ^ 0x12C7)
            shift = timing.choice((0, 1, 2, 3, 4))
            repeat = timing.choice((2, 3, 3, 4))
            landing = timing.choice([s for s in (8, 10, 11, 12) if s >= shift+repeat+2])
            response = timing.choice(((4, 7, 8), (5, 8, 10), (6, 9, 10), (6, 10, 12), (7, 10, 11)))
    out = []
    for i, chord in enumerate(pcs):
        slot = i % 4
        anchor = phrases.nearest(center - (2 if slot % 2 else 0),
                                 chord or set(n % 12 for n in scale), 63, 71)
        def note(k):
            return _neighbor(scale, anchor, k) if k else anchor
        if mode == "chop":
            # A true retrigger on the offbeat, then an answering pitched slice.
            # Resolve the longer slice on a different chord tone; a single
            # scale step would often snap back onto the retriggered sample.
            landed = -lift if slot == 2 else lift
            flick = 0
            if vary:
                other = chord - {anchor % 12}
                if other and slot in (0, 2):
                    aim = phrases.nearest(anchor+landed*4, other, 60, 72)
                    if anchor in scale and aim in scale:
                        landed = scale.index(aim)-scale.index(anchor)
                flick = -lift if i == 1 else lift
                if slot == 1:
                    if abs(anchor-out[-1][2]) > 6:
                        anchor = phrases.nearest(out[-1][2], chord or {anchor%12}, 62, 71)
                    flick = 1 if anchor <= 62 else -1 if anchor >= 70 else flick
            line = ([(shift, 1.58, 0, 94), (shift+repeat, .82, 0, 78), (landing, 2.3, landed, 85)],
                    [(response[0], 1.65, 0, 83), (response[1], .8, flick, 69), (response[2], 1.55, 0, 91)],
                    [(shift, 1.58, 0, 92), (shift+repeat, .82, 0, 77), (landing, 1.6, landed, 86)],
                    [(2, .8, 1, 72), (3, .8, 1, 86), (6, 1.8, 0, 96)])[slot]
        elif slot in (0, 2):
            # A long opening tone, one passing note, then a return to the chord.
            t = entry
            a, b = call if i != 6 else (0, -lift)
            line = [(t, held, a, 88), (t+held, step, b, 80),
                    (t+held+step, 3.6, 0, 83)]
        elif slot == 1:
            # Release the previous syllable before the extra pickup on bar six.
            long_note = min(4.8, 8.5-answer) if vary and i >= 4 else 4.8
            line = [(answer, 1.5, lift, 76), (answer+1.5, long_note, 0, 88)]
            if i >= 4:
                line += [(10, 2.4, -lift, 72)]
        else:
            shape = turn if i < 4 else (1, 2, 1, 0, -1, 0)
            length = 2.25 + (len(shape)-2)*step
            line = [(2, 2.25, shape[0], 87)]
            line += [(4.25+j*step, step, k, 79+3*(j%2)) for j,k in enumerate(shape[1:-1])]
            line += [(2+length, min(4.35, 13-length), 0, 89)]
        for t, d, k, v in line:
            out.append((round(16*i+t, 5), round(d, 5), note(k), v+rng.randint(-3, 3)))
    return out


class Score(list):
    """Keep words and layers out of the piano roll's four-field note format."""
    def __init__(self):
        super().__init__()
        self.roles = {}

    def place(self, notes, offset, limit):
        for t, d, m, v, role in sorted(notes):
            if t < limit and d > 0:
                self.append((offset+t, round(min(d, limit-t), 5), m, v))
                self.roles[offset+t, m] = role


def _harmony(m, chord, above):
    candidates = [k for k in range(58, 77) if k % 12 in chord
                  and abs(k-m) in (3, 4, 5, 7, 8, 9) and (k > m) == above]
    return min(candidates, key=lambda k: abs(abs(m-k)-4)) if candidates else None


def arrange(plan, bar, notes, chord, lead, *, previous=None):
    """Let the lead breathe in verses. Use real counterlines only on held vowels."""
    mode = plan["vocal_hook"]["mode"]
    if "counter" in plan.get("edited_parts", ()):
        return [(*n, "cut" if mode == "chop" else "lead") for n in notes]
    from . import country, songcraft
    verse = bar.role == "Verse"
    acoustic = songcraft.sung_country(plan)
    if verse and plan.get("style") == "country" and mode in ("refrain", "harmony"):
        # The verse has its own lyric rhythm. A rest in the source hook
        # should not take a whole bar out of this singer's verse.
        if songcraft.active(plan, "verse_lead"):
            return [(*n, "lead") for n in country.verse(plan, bar, chord, previous, sung=True)]
        if acoustic or (mode == "harmony" and (plan.get("design") or {}).get("phrase_rhythm") == 1
                        and songcraft.available(plan, "verse_lead") and plan.get("density") != "original"):
            return []
    if not notes:
        return []
    if mode == "duet":
        return duet.arrange(plan, bar, notes, chord, lead)
    if bar.role == "Outro" and bar.last:
        return []
    if bar.role == "Pre-Hook" and bar.i < bar.size-2:
        return []
    if bar.role == "Intro" and bar.i < bar.size-2 and mode != "hum":
        return []
    if verse and bar.i % 4 != (1 if bar.visit else 3):
        return []
    # A short song has only two hooks. Keep the third bar of its closing
    # refrain; the mid-song rest belongs to a hook that will return.
    if (bar.role == "Hook" and bar.visit == 1 and bar.i == 2
            and not (bar.final_hook and (plan.get("design") or {}).get("version") == 2)):
        return []
    mode_cut = mode == "chop"
    group = mode in ("harmony", "ensemble", "refrain")
    # Echo a syllable on the sixteenth grid, leaving space for the MC.
    if not acoustic and mode in ("ensemble", "refrain") and (verse or (bar.role == "Hook" and bar.i == 5 and not bar.final_hook)):
        if flow.mode(plan):
            if (verse and (plan.get("design") or {}).get("sung_answers") == 1
                    and not plan.get("custom_sections") and not plan.get("vocal_fit")
                    and not {"melody", "chords"}.intersection(plan.get("edited_parts", ()))):
                return flow.verse_answer(plan, bar, notes, chord, lead)
            return flow.fragments(plan, bar, notes, chord)
        m = phrases.nearest(notes[-1][2], chord, 60, 73)
        hits = [(8, 1.72, 80), (11, .86, 73), (12, 2.3, 89)]
        if verse and not bar.visit:
            hits = hits[:2]
        return [(t, d, m, v, "cut") for t,d,v in hits]
    if verse:
        notes = notes[-2:]
    if mode in MELODIC:
        notes = vocal_phrasing.entrance(plan, bar, notes, lead)
        if not notes:
            return []
        notes = vocal_phrasing.ending(plan, bar, notes)
    if acoustic:
        notes = country.refrain(plan, bar, notes)
    if mode in MELODIC and bar.role == "Bridge" and bar.i % 4 == 0:
        # Let the backing singers enter alone beneath a suspended opening tone.
        t, _, m, v = notes[-1]
        notes = [(2, 9.5, m, round(v*.87))]
    # Move a whole run to the new harmony together, preserving its steps.
    scale = phrases.pitches(plan["root"], plan["scale"])
    shift = 0
    if mode in MELODIC and notes[-1][2] % 12 not in chord:
        dest = phrases.nearest(notes[-1][2], chord, 61, 72)
        shift = min(range(-5, 6), key=lambda k: abs(_neighbor(scale, notes[-1][2], k)-dest))
    gain = .78 if bar.role in ("Verse", "Outro") else 1.
    result = []
    for j, (t, d, m, v) in enumerate(notes):
        if shift:
            m = _neighbor(scale, m, shift)
        if d >= 2 and m % 12 not in chord and (mode not in MELODIC or j == len(notes)-1):
            m = phrases.nearest(m, chord, 60, 73)
        if any(abs(s-t) < .55 for s,*_ in lead):
            connected = j > 0 and abs(sum(notes[j-1][:2])-t) < .001
            if mode == "answer" and bar.i % 4 != 3 and not connected:
                continue
            v = round(v*.86)
        vel = round(v*gain)
        result.append((t, d, m, vel, "cut" if mode_cut else "lead"))
        if (group and not verse and bar.role not in ("Intro", "Outro")
                and d >= 3 and (bar.i % 2 or bar.final_hook or bar.role == "Bridge")):
            above = m < 65
            for top in (above, not above) if bar.final_hook and bar.i % 4 == 3 else (above,):
                other = _harmony(m, chord, top)
                if other is not None:
                    wait = 0.
                    if (vocal_takes.written(plan) or acoustic) and d > 4 and not bar.final_hook:
                        wait = min(d*.29, plan["bpm"]*.009)
                    result.append((t+wait, d*.96-wait, other, round(vel*.64), "high" if top else "low"))
    if (not acoustic and not flow.mode(plan) and mode in ("ensemble", "refrain") and not verse and bar.role not in ("Intro", "Outro", "Bridge")
            and bar.i % 4 == 1 and max(t+d for t,d,*_ in result) < 11):
        m = result[0][2]
        result += [(12, .84, m, 71, "cut"), (13, 1.62, m, 82, "cut")]
    if plan["vocal_hook"].get("version") == 3:
        return refrain.color(plan, bar, result, chord)
    return result


def perform(plan, score):
    """Use the same swing, microtiming and note lengths for MIDI and audio."""
    from . import studio_depth
    sw = swing_for(plan)
    rng = random.Random(plan["vocal_hook"].get("seed", plan["seed"]) ^ 0xB0A7)
    strength = plan.get("humanize", .2) if "counter" not in plan.get("edited_parts", ()) else 0.
    tps = plan["bpm"]/15.
    protect = studio_depth.active(plan) and "counter" not in plan.get("edited_parts", ())
    events = []
    for index, (t,d,m,v) in enumerate(score):
        role = getattr(score, "roles", {}).get((t,m), "lead")
        start = apply_swing(t, sw)
        end = apply_swing(t+d, sw)
        if role in ("high", "low"):
            drift = (.013 + rng.random()*.016) * tps * min(1., strength*5)
        elif role == "reply":
            drift = tps*min(1., strength*4)*rng.uniform(.012, .027)
        elif role == "cut":
            drift = 0.
        else:
            drift = strength*tps*rng.uniform(.006, .042)
        drift = min(drift, .25*d)
        if protect:
            # In heavy swing an odd sixteenth can become half as long.
            # Spend less of a short vowel on timing drift. For chopped
            # syllables use the remaining fraction of the grid cell first.
            if role == "cut" and end-start < .048*tps:
                following = score[index+1][0] if index+1 < len(score) else t+1.
                stop = apply_swing(min(following, int(t)+1), sw)
                end = max(end, min(start+.048*tps, stop-.01))
            drift = min(drift, max(0., end-start-.066*tps))
        events.append((start+drift, max(.01, end-start-drift), m, v, role))
    return sorted(events), 0., True

@lru_cache(maxsize=1)
def _index():
    with ZipFile(BANK) as z:
        return json.loads(z.read("index.json"))


# Keep all 36 short mono takes available between renders and layer exports.
@lru_cache(maxsize=36)
def _recording(key):
    with ZipFile(BANK) as z:
        y, rate = sf.read(BytesIO(z.read(key+".flac")), dtype="float32")
    return y, rate, np.asarray(_index()["recordings"][key]["pitch"])


def _line(notes, step, take=None, *, connected=False):
    """Pitch path for one breath. Ease through the join instead of retriggering."""
    start = notes[0][0]
    ends = [(t+d-start)*step for t,d,*_ in notes]
    clipped = notes[0][4] == "cut"
    tail = .008 if clipped else min(.13, ends[-1]*.27)
    duration = ends[-1]+tail
    clock = np.arange(0., duration+.002, .002)
    pitch = np.full_like(clock, float(notes[0][2]))
    dynamics = np.full_like(clock, float(notes[0][3]))
    if not clipped and take is None:
        pitch -= .52*np.maximum(0., 1-clock/min(.095, duration*.42))**2
    if notes[0][4] == "reply":
        # This voice takes a little longer to open up. Ease off before the lead returns.
        age = clock / duration
        dynamics *= .84 + .19*np.sin(np.pi * np.minimum(1., age*1.08))
        pitch += .38*np.maximum(0., 1-clock/min(.13, duration*.47))**2
    for n in range(1, len(notes)):
        t, d, m, v, _ = notes[n]
        _, prior, prev, vel, _ = notes[n-1]
        width = min(.119, min(d, prior)*step*.71)
        if connected:
            # Change pitch promptly in a run. Only lean into a long
            # resolution. The approach starts just before the written note.
            width = min(width, .048 + .006*abs(m-prev), min(d, prior)*step*.46)
            if d*step > .40 and prior*step > .22:
                width = min(.105, width*1.38)
        ramp = np.clip((clock-(t-start)*step)/width+.46, 0., 1.)
        ease = ramp*ramp*(3-2*ramp)
        pitch += (m-prev)*ease
        dynamics += (v-vel)*ease
    if take is not None and not clipped:
        live_vocals.contour(notes, step, clock, pitch, dynamics, duration, tail, take)
    elif not clipped:
        pitch -= .69*np.clip((clock-ends[-1])/tail, 0., 1.)**2
        # Bloom gently only once a note settles. Fast passing tones stay straight.
        for t, d, m, v, role in notes:
            age = clock-(t-start)*step
            fade = np.clip((age-.24)/.33, 0., 1.) * np.clip((d*step+.025-age)/.1, 0., 1.)
            pitch += .135*fade*np.sin(2*np.pi*(5.18+.1*(m%5))*age)
            dynamics += fade*(1.1-4.8*np.clip(age, 0., 1.))
    return clock, pitch, dynamics, duration, tail


def _window(pitch, clock, f0, key, rests=()):
    """Match the contour of a whole phrase to a continuous piece of a real take."""
    interval = _index()["interval"]
    times = np.linspace(0., clock[-1], 19)
    ideal = np.interp(times, clock, pitch)
    # Prefer small transpositions and recordings moving in the same direction.
    starts = np.arange(0, max(1, len(f0)-int(clock[-1]/interval)), 9)
    if key in ("na", "la", "meh"):
        starts = np.array([0])
    if rests:
        offsets = starts*interval
        before = np.searchsorted(rests, offsets-.028)
        after = np.searchsorted(rests, offsets+clock[-1]+.028)
        # Prefer a continuous vowel even if the pitch needs a little more
        # correction. On a very long line take the least interrupted window.
        count = after-before
        starts = starts[count == count.min()]
    path = starts[:,None] + (times/interval)[None,:]
    delta = ideal - f0[np.minimum(path.astype(int), len(f0)-1)]
    cost = np.mean(delta**2, axis=1) + .55*np.var(delta, axis=1)
    return starts[np.argmin(cost)]*interval


def _vowel(notes, step, sr, key, natural=False, take=None):
    clock, pitch, vel, duration, tail = _line(notes, step, take)
    y, rate, f0 = _recording(key)
    pos = _window(pitch, clock, f0, key)
    # Integrate the *relative* playback speed against the moving source pitch.
    # Refine the map on a 2 ms grid, then interpolate the original audio once.
    available = (len(y)-1)/rate
    x = np.arange(len(f0))*_index()["interval"]
    path = pos + clock
    for pass_no in range(5):
        if natural and pass_no == 4 and notes[0][4] != "cut":
            pitch = refrain.detailed_pitch(pitch, x, f0, path)
        delta = pitch-np.interp(path, x, f0)
        speed = np.exp2(np.clip(delta, -10, 10)/12.)
        path[1:] = pos+np.cumsum(.001*(speed[:-1]+speed[1:]))
    if path[-1] > available and key in ("na", "turn", "run", "eh", "la", "meh"):
        return _vowel(notes, step, sr, "air" if key == "run" else "open", natural, take)
    duration = min(duration, np.interp(available, path, clock))
    t = np.arange(round(sr*duration))/sr
    idx = np.minimum(np.interp(t, clock, path)*rate, len(y)-1.001)
    i = idx.astype(np.intp)
    mono = y[i] + (y[i+1]-y[i])*(idx-i)
    if not len(mono):
        return mono
    # Smooth the natural change of level between registers, keeping breaths intact.
    rms = float(np.sqrt(np.mean(mono**2)))
    mono *= np.clip(.14/max(rms, .001), .5, 2.4)
    mono *= np.interp(t, clock, vel/115.)**1.28
    cut = notes[0][4] == "cut"
    attack = min(.006 if cut else .021 if key in ("na", "la") else .055, duration*.29)
    release = min(.023 if cut else tail+.07, duration*.40)
    mono *= np.sin(np.minimum(1.,t/attack)*np.pi/2)**2
    mono *= np.sin(np.minimum(1.,(t[-1]-t)/release)*np.pi/2)**2
    return mono.astype(np.float32)


def _phrases(events, step, linked=False):
    """Rests, re-articulations and overlaps end a syllable. Harmony has its own breath."""
    line = []
    for note in events:
        t, d, m, v, role = note
        if line:
            prev, held, last = line[-1][:3]
            gap = (t-prev-held)*step
            if ((role != "lead" and not linked) or m == last or abs(m-last) > 5 or not -.015 <= gap <= .044
                    or (t+d-line[0][0])*step > 3.4):
                yield line
                line = []
        line.append(note)
    if line:
        yield line


def _breathe(out, pos, sr, key, strength):
    y, rate, _ = _recording(key)
    n = min(pos-round(.034*sr), round(.34*sr))
    if n <= 0:
        return
    t = np.arange(n)/sr
    idx = (.024+t)*rate
    data = np.interp(idx, np.arange(len(y)), y)
    data *= np.sin(np.linspace(0., np.pi, n))**2
    end = pos-round(.034*sr)
    out[end-n:end] += (data*(.118*strength))[:,None]


def throw_slots(plan):
    """The singer prints a few of her own syllables into the raw Counter take."""
    hook = plan.get("vocal_hook") or {}
    feel = flow.mode(plan)
    if (not feel or hook.get("mode") not in MELODIC or not hook.get("live") or "lead" in hook.get("muted", ())
            or not vocal_phrasing.supports(plan, "live")):
        return ()
    bus = sends.route(plan, "counter")
    if not bus.octave and feel != "swing":
        return ()
    return tuple(i for i in range(4) if (kind := flow.throw_kind(feel, i)) and getattr(bus, kind))


def render(plan, events, step, seconds, sr, only=None, *, window=None):
    """The singer, backing voices and chopped answers share the Counter stem."""
    out = np.zeros((int((seconds+2.5)*sr), 2), np.float32)
    mode = plan["vocal_hook"]["mode"]
    natural = plan["vocal_hook"].get("version") == 3
    feel = flow.mode(plan) if mode in MELODIC and "counter" not in plan.get("edited_parts", ()) else None
    expressive = (plan["vocal_hook"].get("syllables")
                  and vocal_phrasing.supports(plan, "syllables"))
    live = plan["vocal_hook"].get("live") and vocal_phrasing.supports(plan, "live")
    throws = throw_slots(plan)
    performed = vocal_takes.active(plan)
    muted = refrain.muted_layers(plan)
    source = []
    seed = plan["vocal_hook"].get("seed", plan["seed"])
    amount = min(1., 4.*plan.get("humanize", .2))
    start, stop = window if window is not None else (0., float("inf"))
    origin = round(start*step*sr)
    previous = -origin
    # A chop can come from a singer up to sixteen bars earlier. Only
    # reconstruct those earlier vowels when the selected passage uses cuts.
    sources = set()
    if window and natural and "cut" not in muted and only in (None, "cut"):
        sources = {(int(t//16)*16, m) for t, _, m, v, role in events
                   if role == "cut" and v > 0 and start <= t < stop}
    roles = ("lead", "reply", "low", "high", "cut") if mode == "duet" else ("lead", "low", "high", "cut")
    for role in roles:
        layer = refrain.layer(role)
        audible = layer not in muted and (only is None or layer == only)
        # A muted lead is still a source for the chopped replies.
        if not audible and not (role in ("lead", "reply") and natural and only in (None, "cut")):
            continue
        notes = [e for e in events if e[4] == role and e[3] > 0 and e[0] < stop]
        linked = layer in ("harmony", "reply") and natural
        if linked:
            notes = refrain.join(notes, step)
        for j, line in enumerate(_phrases(notes, step, linked)):
            t, d, m, v, _ = line[0]
            pos = round(t*step*sr)-origin
            if pos >= len(out):
                continue
            if pos < 0:
                if role == "lead":
                    previous = round((line[-1][0]+line[-1][1])*step*sr)-origin
                needed = (role in ("lead", "reply") and sources and
                          any(u-256 <= s < u and abs(k-pitch) <= 4
                              for s, _, k, *_ in line for u, pitch in sources))
                if not needed and line[-1][0]+line[-1][1] <= start:
                    continue
            pan, level = 0., 1.
            slot = (seed+int(t//16)) % 4
            singer = "f5" if role == "lead" else "f3" if seed%3 else "f8"
            if role == "cut":
                # Retrigger the same slice within each bar. Pan the echoes, not the lead.
                key = "la" if m <= 64 else "na" if slot != 1 or m < 69 else "meh"
                pan, level = ((-.32 if j%2 else .34), .81)
            elif role == "reply":
                key, pan, level = ("soft" if seed%3 else "alto"), .19, .99
            elif role == "low":
                use_alto = seed%3 if mode == "duet" else slot%2
                key, pan, level = ("alto" if use_alto else "soft"), -.56, .88
            elif role == "high":
                key, pan, level = "high", .56, .85
            elif feel:
                key, singer = flow.voice(feel, slot)
            elif natural:
                key = refrain.vowel(line, slot, mode)
            elif mode == "hum":
                key = "air" if slot%2 else "hush"
            elif len(line) >= 4:
                key = ("turn", "run", "eh", "run")[slot]
            elif mode == "answer":
                key = ("na", "round", "open", "air")[slot]
            else:
                key = ("hush", "air", "open", "round")[slot]
            if pos >= 0 and audible and role == "lead" and amount and "counter" not in plan.get("edited_parts", ()):
                gap = (pos-previous)/sr
                if expressive:
                    # Save the audible intake for a long pause or phrase boundary.
                    if gap > 2.7 or (gap > .82 and j%4 == 0):
                        _breathe(out, pos, sr, "inhale" if (j//4+seed)%2 else "breath",
                                 amount*min(.82, .43+.1*gap)*(.48 if performed else 1.))
                elif gap > .65 and (j%3 == 0 or gap > 3):
                    _breathe(out, pos, sr, "inhale" if j%2 else "breath", amount)
                previous = round((line[-1][0]+line[-1][1])*step*sr)-origin
            y = refrain.slice_lead(source, line[0], step, sr) if natural and role == "cut" else None
            take = live_vocals.identity(seed, line) if live and role != "cut" else None
            if performed and role != "cut":
                key, singer = vocal_takes.casting(plan, role, seed, line)
                y = vocal_takes.sing(line, step, sr, key, take)
            elif y is None:
                y = _vowel(line, step, sr, key, natural, take)
            y = y[:len(out)-pos]
            if expressive and (role == "lead" or (live and role == "reply")):
                articulate = vocal_takes.articulate if performed else vocal_phrasing.articulate
                y = articulate(y, line, step, sr, j+seed, mode, singer if live else None)
            if natural and role in ("lead", "reply"):
                refrain._capture(source, line, y, step, sr)
            if not audible:
                continue
            if pos < 0:
                # A joined harmony can straddle the start of the window.
                # Earlier cut sources stay silent on the dry track.
                if line[-1][0]+line[-1][1] <= start:
                    continue
                y, pos = y[-pos:], 0
            elif role == "lead" and int(t//16) % 4 in throws:
                flow.throw(out, y, pos, feel, sr, step, int(t//16))
            out[pos:pos+len(y), 0] += y*(level*(1.-pan)**.5)
            out[pos:pos+len(y), 1] += y*(level*(1.+pan)**.5)
    return out
