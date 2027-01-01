"""Tempo-synced throws and section changes printed into the originating bus."""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy import signal

from . import country_trap, drums, echo_pocket, sends, songcraft


def active(plan):
    return songcraft.active(plan, "studio_depth")


def sub_profile(plan):
    if (active(plan) and plan["sounds"]["bass"] == "synth:808"
            and "bass" not in plan.get("edited_parts", ()) and plan.get("treatment")):
        if country_trap.active(plan):
            return "float"
        if plan.get("style") != "country":
            return songcraft.profile(plan)


def glide_window(duration):
    """Seconds, measured from the start of the note, shared with MIDI."""
    span = min(.134, duration*.46)
    end = max(.001, duration-min(.016, duration*.08))
    return end-span, end


def _band(x, sr, low, high):
    sos = signal.butter(2, [low, min(high, .45*sr)], btype="bandpass",
                        fs=sr, output="sos").astype(np.float32)
    return signal.sosfilt(sos, x, axis=0)


def break_contrast(plan):
    """Leave room for a longer stop on the final return, in tempo with the take."""
    # A generated singer has its own written lead-in to the last hook.
    instrumental = ((plan.get("design") or {}).get("phrase_development") == 1
                    and not plan.get("vocal_hook"))
    pop = plan.get("style") == "pop" and instrumental
    if (plan.get("length") != "auto_song" or plan.get("custom_sections") or not (active(plan) or pop)
            or plan.get("density") == "original"
            or plan["style"] == "country" and not country_trap.active(plan)):
        return {}
    # Casting a smaller band or resting a drum on one visit must not
    # change the timing of the rest of the take.
    # At slower tempos a full beat can be nearly a second. Let the drummer
    # play through the early changes and reserve a short breath for the end.
    choice = plan["design"]["motif"] % 4
    if instrumental:
        # Keep room tone and the pickup running into most refrains. A
        # full-band stop is a special move, saved for one late return.
        rest = 0. if choice < 2 else .5 if choice == 2 or plan["bpm"] < 112 else 1.
        return (dict(hook_drop_beats=0., final_hook_drop_beats=rest)
                if rest else dict(hook_drop_beats=0.))
    if choice == 0:
        return {}
    if plan["bpm"] < 112 or choice == 1:
        return dict(hook_drop_beats=0., final_hook_drop_beats=.5)
    return dict(hook_drop_beats=.5 if choice == 2 else 0., final_hook_drop_beats=1.)


def drop_steps(plan, *, final=False):
    settings = plan.get("transitions") or {}
    beats = settings.get("hook_drop_beats", .5)
    if final:
        beats = settings.get("final_hook_drop_beats", beats)
    return max(0, round(beats*4))


def breaks(plan, sections):
    """Rest at the end of each section, in sixteenths on the song clock."""
    hooks = [i for i, row in enumerate(sections) if row[0] == "Hook"]
    result = [0]*len(sections)
    for i in hooks:
        if i and sections[i-1][0] in ("Verse", "Bridge", "Pre-Hook"):
            drop = drop_steps(plan, final=len(hooks) > 1 and i == hooks[-1])
            result[i-1] = min(drop, sections[i-1][1]*16)
    audition = plan.get("_audition", {})
    if sections and audition.get("next_hook"):
        role, bars, *_ = sections[-1]
        if audition.get("role", role) in ("Verse", "Bridge", "Pre-Hook"):
            result[-1] = min(audition.get("drop_steps", drop_steps(plan)), bars*16)
    return result


def hook_rests(plan, sections):
    """Written stops in sixteenths, including a verse audition ending at the hook."""
    offset = 0
    gaps = breaks(plan, sections)
    for i, (_, bars, _, _) in enumerate(sections):
        offset += bars*16
        if gaps[i]:
            yield offset-gaps[i], offset, i+1 == len(sections)


def close_tails(audio, sr, rests, step):
    """Close the room, delays and riser together at the written rest.

    Apply the same gain envelope to the full mix and each exported stem.
    Leave the hook attack intact apart from a very short de-click ramp.
    """
    for out_step, in_step, last in rests:
        stop = min(len(audio), round(out_step*step))
        start = len(audio) if last else min(len(audio), round(in_step*step))
        if stop >= start:
            continue
        release = min(stop, round(sr*.042), round(.52*step))
        if release:
            fade = np.cos(np.linspace(0., np.pi/2, release, dtype=np.float32))**2
            audio[stop-release:stop] *= fade[:, None]
        audio[stop:start] = 0.
        attack = min(len(audio)-start, round(sr*.0008))
        if attack:
            audio[start:start+attack] *= np.linspace(0., 1., attack, dtype=np.float32)[:, None]


def windows(plan, sections, part):
    """Per written bar, bounds for player timing and echoes in sixteenths."""
    spans = []
    stops = {end: stop for stop, end, _ in hook_rests(plan, sections)}
    floor = 0
    for _, bars, _, parts in sections:
        end = (len(spans)+bars)*16
        stop = stops.get(end, end)
        enabled = part in parts or part == "melody" and "melody_soft" in parts
        spans.extend([(floor, stop if enabled else 0)]*bars)
        # Allow an anticipated downbeat between two playing sections, but
        # never leak that attack into a previous mute or an arranged break.
        if not enabled or stop < end:
            floor = end
    return spans


def chord_windows(plan, sr, size, score):
    """Frame ranges for effects that borrow only the current bar's chord."""
    from . import engine
    sections = engine.sections(plan)
    limits = windows(plan, sections, "chords")
    swing = drums.swing_for(plan)
    clock = plan.get("_audition", {})
    offset = clock.get("start", 0)
    origin = round(offset*(15./plan["bpm"])*sr)
    step = 15.*sr/plan["bpm"]
    starts = {}
    if score is not None:
        for t, *_ in score["chords"]:
            starts.setdefault(int(t//16), drums.apply_swing(t, swing))
    cursor = 0
    for role, bars, _, parts in sections:
        for local in range(bars):
            bar = cursor+local
            if "chords" not in parts or score is not None and bar not in starts:
                continue
            begin = max(16*bar, starts.get(bar, 16*bar))
            end = min(16*(bar+1), limits[bar][1])
            first = max(0, round((offset+begin)*step)-origin)
            stop = min(size, round((offset+end)*step)-origin)
            if stop-first >= .12*sr:
                yield role, clock.get("local", 0)+local, bar, first, stop
        cursor += bars


def _phrase_end(audio, sr, plan, score, step, sections=()):
    """Let one played attack answer across the stereo field in a real rest."""
    melody = score["melody"]
    if not melody:
        return
    swing = drums.swing_for(plan)
    key = songcraft.profile(plan)
    country = plan["style"] == "country"
    # A short filtered slap for country. The rap player gets a dotted or
    # straight repeat, followed by a darker reflection on the opposite side.
    delay = (.092*sr/step if country else {"float": 6, "late": 5, "push": 3, "swing": 3}[key])
    pocket = echo_pocket.enabled(plan)
    offset = plan.get("_audition", {}).get("start", 0)
    origin = round(offset*(15./plan["bpm"])*sr) if pocket else 0
    spacing = 16 if key == "push" else 32
    last = -spacing
    jobs = []
    limits = windows(plan, sections, "melody")
    singing = []
    if plan.get("vocal_hook"):
        from . import refrain
        voice = refrain.audible(plan, score.get("counter", ()))
        singing = [(drums.apply_swing(t, swing), drums.apply_swing(t+d, swing))
                   for t, d, m, _ in voice]
    cursor = 0
    for i, (t, d, *_) in enumerate(melody):
        if (t-last < spacing or d < .7 or int(t//16) in getattr(melody, "solos", ())):
            continue
        onset = drums.apply_swing(t, swing)
        # Swing each destination independently. A swung pickup can answer on
        # a straight beat, and its second repeat may be swung again.
        first = drums.apply_swing(t+delay, swing) if pocket else onset+delay
        second = drums.apply_swing(t+2*delay, swing) if pocket else onset+delay*2
        gap = first-onset if pocket else delay
        following = (drums.apply_swing(melody[i+1][0], swing) if i+1 < len(melody)
                     else len(audio)/step)
        if limits:
            following = min(following, limits[int(t//16)][1])
        # Keep the original pluck under the singer, but keep the returning
        # echo out of the next word. Include held harmonies and swung endings.
        while cursor < len(singing) and singing[cursor][1] <= first:
            cursor += 1
        if cursor < len(singing):
            following = min(following, singing[cursor][0])
        if following-onset < max(d+1.1, gap+1.4):
            continue
        # Never repeat a half note over the start of another line. The
        # minimum attack and tail fades also handle notes at a loop edge.
        a = max(0, round((offset+onset)*step)-origin if pocket else round(onset*step))
        width = min(round((min(d+.43, 2.8) if not country else min(d+.25, 2.1))*step),
                    round((following-onset-gap-.24)*step), len(audio)-a)
        if width < .055*sr:
            continue
        if d > gap+1. and not country:
            continue
        later = not country and following-onset >= (second-onset if pocket else delay*2)+width/step+.3
        last = t
        src = _band(audio[a:a+width].mean(axis=1), sr, 325, 3300 if country else 2800)
        rise, fall = min(width//4, round(.009*sr)), min(width//2, round(.105*sr))
        src[:rise] *= np.linspace(0., 1., rise, dtype=np.float32)
        src[-fall:] *= np.linspace(1., 0., fall, dtype=np.float32)**2
        gain = .15 if country else .36 if key in ("late", "float") else .265
        if pocket:
            gain *= .72
        if plan.get("vocal_hook"):
            gain *= .68
        dest = round((offset+first)*step)-origin if pocket else round(first*step)
        side = (int((t+offset)//spacing)+plan["arrangement_seed"]) % 2
        jobs.append((dest, src, gain, side))
        if later:
            dest = round((offset+second)*step)-origin if pocket else round(second*step)
            jobs.append((dest, _band(src, sr, 380, 1850), .48*gain, 1-side))
    # All captures come from the dry performance. Never sample an earlier throw.
    for start, src, gain, side in jobs:
        dst = audio[start:start+len(src)]
        dst[:, side] += src[:len(dst)]*gain
        dst[:, 1-side] += src[:len(dst)]*(gain*.19)


def arrivals(plan, sections):
    """Coordinate the chord and cymbal pickups over successive choruses.

    Each pair is (relative chord level, length, cymbal level, length).
    The intro can hand off to the drums without announcing a full chorus.
    """
    if ((plan.get("design") or {}).get("studio_pocket") != 1 or not active(plan)
            or plan.get("custom_sections") or plan.get("vocal_fit") or plan.get("sketch")
            or plan.get("reference") or plan.get("instrument_clip")):
        return {}
    hooks = [i for i, section in enumerate(sections) if section[0] == "Hook"]
    if len(hooks) < 2:
        return {}
    seed = plan.get("arrangement_seed", plan["seed"])
    # Keep a signature for this arrangement. The quiet entrance leaves
    # the last fill exposed. Save the longest swell for a single visit.
    air = (0., 0., .42, .375)
    keys = (.88, 1., .28, .5)
    kit = (.34, .5, .93, 1.)
    close = (.63, .75, .62, .625)
    first, last = ((kit, keys), (close, kit), (keys, close))[seed % 3]
    result = {}
    if len(sections) > 1 and sections[0][0] == "Intro":
        result[1] = air
    for visit, i in enumerate(hooks):
        if i == 0:
            continue
        if i == hooks[-1]:
            result[i] = last
        elif not visit:
            result[i] = close if sections[i-1][0] == "Intro" and first == kit else first
        else:
            result[i] = air if visit % 2 else close
    return result


def _swell(audio, sr, plan, sections, step):
    """Reverse the arriving chord into its own pickup. Honor explicit dropouts."""
    from . import director_handoff
    if director_handoff.active(plan, sections):
        return
    key = songcraft.profile(plan)
    pos = 0
    previous = None
    gaps = breaks(plan, sections)
    pickups = arrivals(plan, sections)
    for i, (role, bars, _, parts) in enumerate(sections):
        start = round(pos*step)
        pos += 16*bars
        if (role in ("Hook", "Loop B") and previous and "chords" in parts
                and "chords" in previous[2] and previous[0] != "Hook" and start < len(audio)):
            end = start-round(gaps[i-1]*step)
            beats = {"float": 6., "push": 2., "swing": 3., "late": 7.}[key]
            gain, length, _, _ = pickups.get(i, (1., 1., 1., 1.))
            n = min(round(step*beats*length), end-previous[1],
                    round(bars*16*step), len(audio)-start)
            if n >= .115*sr:
                chord = _band(audio[start:start+n], sr, 265, 2300)
                env = np.linspace(0., 1., n, dtype=np.float32)**1.45
                k = min(n, round(.032*sr))
                env[-k:] *= np.linspace(1., 0., k, dtype=np.float32)
                audio[end-n:end] += chord[::-1, ::-1] * (env[:, None]*(.51*gain))
        previous = role, start, parts


@lru_cache(maxsize=4)
def tracking_room(sr, slow):
    """A short common room with dim, unequal early reflections at the two mics."""
    from .. import dsp
    tail = dsp.make_reverb_ir(sr, decay_s=1.98 if slow else 1.22, predelay_ms=21., damping=.68,
                              size=.52, width=1.08)
    taps = ((.011, .63), (.018, -.44), (.032, .36), (.045, -.23), (.061, .17))
    delays = (.005, .008, -.004, .006, -.009)
    for (lag, level), shift in zip(taps, delays):
        tail[round(sr*lag), 0] += level
        tail[round(sr*(lag+shift)), 1] += level*.94
    # Compensate for the quiet convolution return before the normal
    # expression duck. Do not change the level of the direct instrument.
    tail *= 3.25 if slow else 2.665
    tail.setflags(write=False)
    return tail


def acoustic_room(audio, sr):
    """A pair of short, dark early reflections behind the direct country voice."""
    out = audio.copy()
    left, right = round(.074*sr), round(.102*sr)
    sos = signal.butter(2, [310, min(.45*sr, 3650)], btype="bandpass",
                        fs=sr, output="sos").astype(np.float32)
    state = np.zeros((len(sos), 2), np.float32)
    for i in range(0, len(audio), sr*2):
        mono = audio[i:i+sr*2].mean(axis=1)
        reflected, state = signal.sosfilt(sos, mono, zi=state)
        for ch, lag, gain in ((0, left, .111), (1, right, .092)):
            dst = out[i+lag:i+lag+len(mono), ch]
            dst += gain*reflected[:len(dst)]
    return out


def center_bass(side, sr):
    """Remove only low side energy, with zero phase shift at the crossover."""
    # Subtracting a causal low-pass from its input can *amplify* stereo
    # content near the cutoff. Use matched forward/backward filters and
    # only one channel of scratch space, including on long arrangements.
    sos = signal.butter(2, 123., "highpass", fs=sr, output="sos").astype(np.float32)
    out = signal.sosfilt(sos, side)
    return signal.sosfilt(sos, out[::-1])[::-1]


def stereo_energy(audio):
    """Summed mid and side energy on the same scale, using bounded scratch space."""
    mid = side = 0.
    for i in range(0, len(audio), 131072):
        left, right = audio[i:i+131072].T
        m, s = left+right, left-right
        mid += float(np.dot(m, m))
        side += float(np.dot(s, s))
    return mid, side


def focus(audio, part):
    """Limit excess stereo spread on a printed instrument, keeping the mono sum.

    Some close/room recordings are already very wide. Follow them with a
    single width adjustment for the whole take, so the room can still open
    up in a chorus and a sustained bow never wanders as its level changes.
    """
    # RMS of Side relative to Mid. Keep a soloist nearer center stage.
    limit = {"melody": .62, "counter": .85, "chords": .82}[part]
    mid, side = stereo_energy(audio)
    if side <= limit**2*mid or mid < 1.e-12:
        return
    # Never discard a near-opposite-polarity recording altogether.
    trim = .5*(1.-max(.24, limit*np.sqrt(mid/side)))
    for i in range(0, len(audio), 131072):
        left, right = audio[i:i+131072].T
        delta = (left-right)*np.float32(trim)
        left -= delta
        right += delta


def _reflections(audio, sr, plan, sections, step):
    """Open the sides above the vocal fundamentals as the chorus arrives.

    Two slowly drifting reflections retain a stable direct center. Work in
    small blocks, preserving both the filter history and modulation phase.
    """
    key = songcraft.profile(plan)
    wet = {"float": .37, "late": .43, "push": .24, "swing": .30}[key] * sends.route(plan, "chords").level
    if plan.get("density") == "open":
        wet *= .82
    sos = signal.butter(2, [310, min(.45*sr, 4600)], btype="bandpass",
                        fs=sr, output="sos").astype(np.float32)
    state = np.zeros((len(sos), 2), np.float32)
    phase = (plan["arrangement_seed"] % 17)*.37
    origin = round(plan.get("_audition", {}).get("start", 0)*step)
    history = np.zeros(round(.041*sr)+2, np.float32)
    edges, gains = [], []
    bar = 0
    for role, bars, _, _ in sections:
        amount = 1. if role in songcraft.CHORUS else .34 if role == "Verse" else .61
        edges.extend((round((bar*16+1)*step), round(((bar+bars)*16-1)*step)))
        gains.extend((amount, amount))
        bar += bars
    if not edges:
        return
    for a in range(0, len(audio), sr*3):
        block = audio[a:a+sr*3]
        filtered, state = signal.sosfilt(sos, block.mean(axis=1), zi=state)
        src = np.concatenate((history, filtered))
        clock = np.arange(len(block), dtype=np.float64)
        absolute = clock+a
        level = np.interp(absolute, edges, gains).astype(np.float32)*wet
        clock += len(history)
        for side, (offset, rate, lag) in enumerate(((.017, .25, 0.), (.027, .19, 2.1))):
            delay = sr*(offset+.0027*np.sin(phase+lag+(absolute+origin)*(2*np.pi*rate/sr)))
            values = np.interp(clock-delay, np.arange(len(src)), src).astype(np.float32)
            block[:, side] += values*level
        history = src[-len(history):].copy()


def print_space(audio, sr, plan, part, score, sections):
    if (not active(plan) or part not in ("melody", "chords") or part in plan.get("edited_parts", ())
            or not score.get(part) or not len(audio)):
        return audio
    step = 15.*sr/plan["bpm"]
    send = sends.route(plan, part)
    if part == "melody":
        if not send.echo:
            return audio
        y = audio.copy()
        _phrase_end(y, sr, plan, score, step, sections)
        return y
    if plan["style"] == "country" or not (send.reverse or send.level):
        return audio
    y = audio.copy()
    if send.reverse:
        _swell(y, sr, plan, sections, step)
    if send.level:
        _reflections(y, sr, plan, sections, step)
    return y
