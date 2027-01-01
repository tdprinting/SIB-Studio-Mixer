"""One tempo-aware instrumental effect per take, printed on its own part."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import random
import re
import numpy as np
import soundfile as sf
from scipy import signal
from . import echo_pocket, granular, keyboard_fx, rap, resampled_chords, sends, shimmer, tape_chops, texture

NAMES = {"off":"No extra effect", "tape":"Tape drift", "dub":"Dub echo",
         "rotate":"Rotary speaker", "reverse":"Reverse pickup",
         "gate":"Rhythmic gate", "octave":"Half-speed echo",
         "slap":"Slapback", "tremolo":"Amp tremolo",
         "dusk":"Dark ducked echo", "twin":"Warm amp double", "cab":"Room amp",
         "slices":"Tape chops", "shimmer":"Shimmer reverb",
         "halfspeed":"Half-speed chords", "backwards":"Reverse chords",
         "granular":"Granular chords", **keyboard_fx.MODES}

# Lead effects leave the accompaniment dry. Chord effects leave the lead dry.
PART = {"tape":"chords", "dub":"melody", "rotate":"chords",
        "reverse":"melody", "gate":"chords", "octave":"melody",
        "slap":"melody", "tremolo":"chords",
         "dusk":"melody", "twin":"chords", "cab":"melody",
         "slices":"chords", "shimmer":"chords", "halfspeed":"chords", "backwards":"chords",
         "granular":"chords", **dict.fromkeys(keyboard_fx.MODES, "chords")}
CHORD_WINDOWS = ("slices", "shimmer", "granular", *resampled_chords.MODES)
AMOUNTS = {100: "As produced", 75: "75%", 50: "50%", 25: "25%"}
PLACEMENTS = {"all": "Whole song", "hooks": "Hooks only", "outside": "Leave verses dry",
              "verses": "Verses only", "bridge": "Bridge only", "bookends": "Intro and outro"}
_SECTIONS = {"hooks": ("Hook",), "verses": ("Verse",), "bridge": ("Bridge",),
             "bookends": ("Intro", "Outro")}
_TARGET = re.compile(
    r"\b(?P<source>instrument effects?|effects?|granular(?: freeze| texture| wash)?"
    rf"(?: {resampled_chords.SOURCE})?(?: chords?)?|shimmer(?: reverb)?|tape chops?|"
    rf"{keyboard_fx.PATTERN}|(?:reverse|half[ -]speed) chords?) (?:only )?(?P<place>(?:on|in|during|for) (?:the )?"
    r"(?P<section>hooks?|chorus(?:es)?|verses?|bridge|intro and (?:the )?outro))\b(?: only)?", re.I)
# Keep the original fallback order for styles without a dedicated pool.
_DEFAULT_POOL = tuple(name for name in PART if name not in ("dusk", "twin", "cab", *CHORD_WINDOWS, *keyboard_fx.MODES))
POOLS = {
    "country": ("slap","tremolo","tape"),
    "trap": ("octave","reverse","gate","dub"),
    "night": ("tape","dub","rotate","octave"),
    "coast": ("dub","rotate","gate","tape"),
    "haze": ("reverse","octave","dub","tape"),
    "switch": ("octave","gate","reverse","dub"),
    "story": ("tape","rotate","reverse","dub"),
    "pressure": ("gate","octave","dub","reverse"),
}


def assign(idea, roles):
    """Keep the requested sample source on the part the effect actually prints."""
    if not roles or tape_chops.requested(idea):
        return tape_chops.assign(idea, roles)
    _, grains = granular.request(idea)
    if grains:
        return tape_chops.chord_player(grains, roles)
    _, player, _ = resampled_chords.request(idea)
    if player and not shimmer.requested(idea):
        return tape_chops.chord_player(player, roles)
    return roles


def allowed(plan, mode):
    """Keep the chosen effect parked while its return or player is dry."""
    if mode not in PART:
        return mode == "off"
    send = sends.route(plan, PART[mode])
    if send.dry:
        return False
    if mode in ("dub", "dusk", "slap", "granular"):
        return send.echo
    if mode in ("reverse", "backwards"):
        return send.reverse
    if mode == "piano_room":
        return bool(send.level)
    if mode == "shimmer":
        return bool(send.level) and send.octave
    if mode in ("halfspeed", "octave"):
        return send.octave and (mode != "octave" or send.echo)
    return True


def effective(plan):
    mode = (plan.get("effect") or {}).get("mode", "off")
    return mode if allowed(plan, mode) else "off"


def placements(plan):
    """Offer only changes audible in this form, plus a previously saved choice."""
    from . import engine
    form = {s[0] for s in engine.sections(plan)}
    options = {"all", (plan.get("effect") or {}).get("placement", "all")}
    if len(form) > 1:
        options.update(key for key, roles in _SECTIONS.items() if form.intersection(roles) and form.difference(roles))
        if "Verse" in form:
            options.add("outside")
    return {k:v for k,v in PLACEMENTS.items() if k in options}


def _placement(text):
    """A section instruction belongs to its effect, not the whole chord player."""
    match = _TARGET.search(text)
    if match and not re.search(r"\b(?:no|without|skip|avoid|remove) (?:the |any )?$", text[:match.start()]):
        return {"h": "hooks", "c": "hooks", "v": "verses", "b": "bridge", "i": "bookends"}[match["section"][0]]
    if re.search(r"\b(?:keep|leave) (?:the )?verses? dry\b", text):
        return "outside"


def player_text(text):
    """'Granular chords only in hooks' should leave the drums, bass and lead in the hook."""
    return _TARGET.sub(r"\g<source> \g<place>", text)


def choose(plan, avoid=(), *, sketch=False):
    route = (plan.get("treatment") or {}).get("route")
    options = POOLS.get(route or plan.get("style"),_DEFAULT_POOL)
    strings = plan.get("sounds",{}).get("chords") in (
        "live:guitar","live:nylon","live:steelgtr","live:clean","live:jazzgtr","live:twang")
    if rap.steady(plan):
        options = ("twin" if strings else "octave","tape","dusk","reverse")
    elif plan.get("style")=="country" and strings:
        options = ("slap","twin","tremolo","tape")
    elif route=="night" or plan.get("style")=="rnb":
        options = ("dusk","tape","rotate","dub")
    recent = set(avoid)
    lead = plan.get("sounds",{}).get("melody")
    if (plan.get("guitar") or {}).get("version")==3:
        if lead=="live:twang" and "cab" not in recent:
            options = ("cab",)
        elif lead in ("live:clean","live:jazzgtr"):
            options = (*options, "cab", "cab")
    text = sends.global_effects(plan.get("idea"))
    asked = tape_chops.requested(text)
    auto = (asked is None and plan.get("palette") != "acoustic"
            and not (sketch or plan.get("sketch") or plan.get("reference"))
            and options != ("cab",) and plan.get("direction") != "switch"
            and (plan.get("direction") in ("night", "haze")
                 or rap.steady(plan) and (plan.get("rap") or {}).get("flow") in ("float", "late")))
    if auto:
        options = (*options, "slices")
    octave = shimmer.requested(text)
    grains, _ = granular.request(text)
    layer, _, omit = resampled_chords.request(text)
    # With a written refrain, favour timbre over rewriting its rhythm.
    # Keep the intentional reverse/chop/freeze requests below authoritative.
    from . import song_lead
    focused = song_lead.active(plan)
    if focused:
        auto = False
        if options != ("cab",):
            colors = ("twin", "tape", "off") if strings else ("tape", "off")
            if lead in ("live:twang", "live:clean", "live:jazzgtr"):
                colors += ("cab", "cab")
            elif plan.get("style") == "country":
                colors += ("slap",)
            elif plan.get("mood") in ("dark", "emotional", "sad", "mysterious") or route in ("night", "haze"):
                colors += ("dusk", "dusk")
            elif plan.get("style") in ("rnb", "westcoast", "lofi"):
                colors += ("rotate",)
            options = colors
    if "backwards" in omit:
        options = tuple(name for name in options if name != "reverse")
    if "halfspeed" in omit:
        options = tuple(name for name in options if name != "octave")
    if (auto and plan.get("density") != "original"
            and plan.get("sounds", {}).get("drums") != "kit:ref"
            and "chords" not in (plan.get("design") or {}).get("omit_parts", ())):
        if octave is None:
            options = (*options, "shimmer")
        if grains is None and (route in ("night", "haze") or plan.get("direction") in ("night", "haze")):
            options = (*options, "granular")
        options += tuple(name for name in resampled_chords.MODES if name not in omit)
    if re.search(r"\b(?:no|without|skip|avoid) (?:any |the )?(?:extra )?(?:instrument )?effects?\b", text, re.I):
        options = ("off",)
    elif re.search(r"\bdry (?:chords|keys|accompaniment)\b", text, re.I):
        options = tuple(name for name in options if PART.get(name) != "chords") or ("off",)
    elif choice := keyboard_fx.request(text):
        options = (choice,)
    elif asked:
        options = ("slices",)
    elif grains:
        options = ("granular",)
    elif octave:
        options = ("shimmer",)
    elif layer:
        options = (layer,)
    elif plan.get("director") and (choice := keyboard_fx.preferred(plan, text)):
        if choice not in recent and allowed(plan, choice):
            options = (choice,)
    omitted = () if plan.get("custom_sections") else (plan.get("design") or {}).get("omit_parts", ())
    if omitted:
        # Assign an automatic effect only where its source can be heard.
        # A drums-and-bass take has no instrumental send.
        options = tuple(name for name in options if PART.get(name) not in omitted) or ("off",)
    if sends.controls(plan):
        options = tuple(name for name in options if allowed(plan, name)) or ("off",)
    pool = [name for name in options if name not in recent] or list(options)
    rng = random.Random(plan["seed"] ^ 0xF137)
    mode = rng.choice(pool)
    depth = .42 if rap.steady(plan) and mode not in ("dusk","twin","cab",*CHORD_WINDOWS,*keyboard_fx.MODES) else 1.
    if focused and mode in ("slap", "dusk", "rotate", "tape", "twin"):
        depth = {"slap": .58, "dusk": .72, "rotate": .45, "tape": .55, "twin": .75}[mode]
    fx = dict(mode=mode, phase=rng.randrange(8), depth=round(depth*rng.uniform(.77,1.18),3),
              period=rng.choice([2,3,4,6]), version=1)
    if mode != "off" and (placement := _placement(text)):
        fx["placement"] = placement
    return fx


def change(plan, mode):
    if mode not in NAMES or not plan.get("effect"):
        raise ValueError("Unknown instrument effect for this take")
    return dict(plan,effect=dict(plan["effect"],mode=mode))


def set_print(plan, *, amount=None, placement=None):
    """Trim the chosen print without changing its modulation, performance or send routing."""
    fx = dict(plan.get("effect") or {})
    if not fx:
        raise ValueError("Choose a take with instrument effects.")
    for key, value, options, default in (("amount", amount, AMOUNTS, 100),
                                         ("placement", placement, PLACEMENTS, "all")):
        if value is None:
            continue
        if value not in options:
            raise ValueError("Choose an effect amount or section.")
        if value == default:
            fx.pop(key, None)
        else:
            fx[key] = value
    return dict(plan, effect=fx)


def spans(fx, sections):
    """Song-relative sixteenths. Merge adjacent sections so the effect stays continuous."""
    placement = fx.get("placement", "all")
    regions, cursor = [], 0
    for role, bars, *_ in sections:
        end = cursor+16*bars
        if (placement == "all" or role in _SECTIONS.get(placement, ())
                or placement == "hooks" and role in ("Loop", "Loop A", "Loop B")
                or placement == "outside" and role != "Verse"):
            if regions and regions[-1][1] == cursor:
                regions[-1] = (regions[-1][0], end)
            else:
                regions.append((cursor, end))
        cursor = end
    return regions


def _place(dry, out, sr, plan, fx):
    """Fade only the difference signal inside selected sections. Preserve dry samples exactly."""
    from . import engine
    level = fx.get("amount", 100)*.01
    if fx.get("placement", "all") == "all":
        if level != 1.:
            for i in range(0, len(out), 65536):
                ref = dry[i:i+65536]
                out[i:i+len(ref)] = ref+(out[i:i+len(ref)]-ref)*level
        return out
    clock = plan.get("_audition", {})
    regions = clock.get("effect_spans")
    if regions is None:
        regions = spans(fx, engine.sections(plan))
    step = 15.*sr/plan["bpm"]
    origin = round(clock.get("start", 0)*step)
    fade = max(2, round(.038*sr))
    cursor = 0
    for start, end in regions:
        a, b = round(start*step)-origin, round(end*step)-origin
        lo, hi = max(0, a), min(len(out), b)
        if hi <= lo:
            continue
        out[cursor:lo] = dry[cursor:lo]
        for i in range(lo, hi, 65536):
            j = min(i+65536, hi)
            if i >= a+fade and j <= b-fade and level == 1.:
                continue
            delta = out[i:j]-dry[i:j]
            delta *= level
            if i < a+fade or j > b-fade:
                pos = np.arange(i, j)
                edge = np.minimum(pos-a, b-1-pos)
                gain = np.sin(np.minimum(edge,fade)*(.5*np.pi/fade))**2
                delta *= gain.astype("f")[:,None]
            out[i:j] = dry[i:j]+delta
        cursor = hi
    out[cursor:] = dry[cursor:]
    return out


def _drift(a,sr,depth,phase,origin=0):
    # Bounded work buffers even for a long song. The slower transport
    # variation is shared by the channels so the mono sum stays solid.
    out = np.empty_like(a)
    for start in range(0,len(a),131072):
        idx = np.arange(start,min(start+131072,len(a)))
        t = (idx+origin)/sr
        wow = np.sin(2*np.pi*(.33+.023*phase)*t+phase)
        flutter = np.sin(2*np.pi*4.1*t+.35*wow)
        pos = np.maximum(0,idx-sr*(.0026+depth*(.00183*wow+.000085*flutter)))
        i = pos.astype(np.int64)
        frac = (pos-i).astype(np.float32)[:,None]
        out[start:start+len(i)] = a[i]+frac*(a[np.minimum(i+1,len(a)-1)]-a[i])
    return np.tanh(out*1.4).astype(np.float32)


def _pulses(a,step,effect,origin=0):
    out = np.empty_like(a)
    phase = effect["phase"]
    depth = effect["depth"]
    rotor = effect["mode"]=="rotate"
    period = effect["period"]
    # Close the gate smoothly around a syncopated repeating accent, leave a
    # floor so that the chord and its space do not disappear between beats.
    pattern = np.asarray(((1,.42,.76,1,.48,1,.56,.38), (1,.58,1,.33,.67,1,1,.48),
                          (1,.36,.83,.46,1,1,.33,.87))[phase%3],np.float32)
    for start in range(0,len(a),131072):
        x = (np.arange(start,min(start+131072,len(a)))+origin)/step
        if rotor:
            theta = np.pi*(x/period+phase*.25)+.28*np.sin(x*np.pi/32)
            pan = (.46*depth*np.sin(theta)).astype(np.float32)
            level = (1.+.19*depth*np.cos(2*theta)).astype(np.float32)
            gain = np.stack([level*(1+pan),level*(1-pan)],axis=1)
        else:
            u = x/(2 if period>2 else 1)
            i = u.astype(np.int64)
            ramp = np.minimum((u-i)*6,1.).astype(np.float32)
            env = pattern[(i-1)%8]*(1-ramp)+pattern[i%8]*ramp
            gain = (1-depth*(1-env))[:,None]
        out[start:start+len(x)] = a[start:start+len(x)]*gain
    return out


def _answer(a,sr,step,config,first_bar=0, *, clock=None):
    # Process one gesture at a time. Read only dry input, never the previous echo.
    out=a.copy()
    mode, phase = config["mode"],config["phase"]
    depth=config["depth"]
    for bar in range(int(np.ceil(len(a)/(16*step)))):
        s,e=round(16*bar*step),min(len(a),round(16*(bar+1)*step))
        if e<=s or (first_bar+bar+phase)%4==3:
            continue
        if clock is not None:
            take = clock.capture(bar, len(a))
            if take is None:
                continue
            note, pos, e = take
            if e-pos < 16 or np.max(np.abs(a[pos:e])) < .0001:
                continue
        else:
            src=a[s:e]
            peak=np.max(np.abs(src),axis=1)
            if peak.max()<.0001:
                continue
            pos=s+int(np.argmax(peak>peak.max()*.18))
        if mode=="reverse":
            # Swell from the first attack into the *same* attack.
            n=min(pos,e-pos,round(step*(3+phase%4)))
            if n<16:
                continue
            piece=a[pos:pos+n][::-1,::-1]
            tap=texture._filter(piece,sr,2600,"lowpass")
            out[pos-n:pos]+=tap*(np.hanning(n).astype(np.float32)*(.58*depth))[:,None]
            continue
        n=min(e-pos,round((3+phase%3)*step))
        if n<16:
            continue
        part=a[pos:pos+n].copy()
        fade=min(n//2,round(.019*sr))
        part[:fade]*=np.linspace(0,1,fade)[:,None]
        part[-fade:]*=np.linspace(1,0,fade)[:,None]
        if mode=="octave":
            # Interpolate, low-pass, then cross to the opposite side.
            y=np.empty((2*n,2),np.float32)
            y[::2]=part
            y[1:-1:2]=.5*(part[:-1]+part[1:])
            y[-1]=0
            tap=texture._filter(y,sr,1850,"lowpass")
            tap=texture._filter(tap,sr,105,"highpass")
            sends=[(4+phase%3,.53)]
        else:
            tap=texture._filter(part,sr,2100,"lowpass")
            tap=texture._filter(tap,sr,330,"highpass")
            delay=config["period"]
            sends=[(delay,.44),(delay*2,.26),(delay*3,.13)]
        for j,(offset,level) in enumerate(sends):
            dst=clock.frame(note+offset) if clock is not None else pos+round(offset*step)
            size=min(len(a)-dst,len(tap))
            if size>0:
                pan=np.array([1,.37] if (first_bar+bar+j+phase)%2 else [.37,1],np.float32)
                wet = tap[:size,::-1]*(pan*depth*level)
                if clock is not None:
                    if mode == "dub":
                        # The first answer leads; later repeats sit behind the next line.
                        wet *= (.78, .62, .52)[j]
                    clock.protect(wet, dst)
                out[dst:dst+size] += wet
    return out


def _echo_gain(a, sr, step):
    """Stereo-linked detector at 5 ms resolution. Only the return ducks."""
    hop = max(1, round(.005*sr))
    frames = np.arange(0, len(a), hop)
    high = np.maximum.reduceat(a, frames, axis=0)
    low = np.minimum.reduceat(a, frames, axis=0)
    peak = np.maximum(high, -low).max(axis=1)
    gain = .12 + .88/(1 + (peak/.065)**2)
    # Ramp down just before a pick attack. Recover during a short rest,
    # leaving space even when a run of notes overlaps earlier echoes.
    release = 1 - np.exp(-hop/np.clip(.58*step, .045*sr, .115*sr))
    for i in range(1, len(gain)):
        gain[i] = min(gain[i], gain[i-1] + release*(1-gain[i-1]))
    return frames, gain


def _dusk(a, sr, step, fx):
    """A dark, syncopated answer across the stereo field, with no feedback."""
    if len(a) <= round(3*step):
        return a.copy()
    frames, gain = _echo_gain(a, sr, step)
    send = texture._filter(.5*(a[:, 0]+a[:, 1]), sr, 235, "highpass")
    send = texture._filter(send, sr, 2250, "lowpass")
    # Alternate the first reflection and soften the opposite side.
    # Stagger the reflections instead of a fixed comb.
    taps = []
    for j, (steps, level, spread) in enumerate(((3,.33,.013), (5,.22,.019), (8,.14,.027))):
        side = (fx["phase"]+j) % 2
        delay = round(steps*step)
        taps.append((side, delay, level))
        taps.append((1-side, delay+round(spread*sr), .45*level))
    out = np.zeros_like(a)
    for start in range(0, len(a), 131072):
        end = min(start+131072, len(a))
        for side, delay, level in taps:
            lo = max(start, delay)
            if lo < end:
                out[lo:end, side] += send[lo-delay:end-delay]*level
        env = np.interp(np.arange(start,end), frames, gain).astype(np.float32)
        out[start:end] *= (env*fx["depth"])[:, None]
        out[start:end] += a[start:end]
    return out


def _twin(a, sr, step, fx, origin=0):
    """Two gently driven rhythm doubles around the original pick attack."""
    if not len(a):
        return a.copy()
    # Roll off boom before driving the amp, then soften the upper
    # harmonics like a small guitar speaker. Keep the dry stereo center.
    amp = texture._filter(.5*(a[:, 0]+a[:, 1]), sr, 115, "highpass")
    np.tanh(amp*2.15, out=amp)
    amp = texture._filter(amp, sr, 3750, "lowpass")
    out = a.copy()
    # Independent timing on the two sides. Scale the excursion with tempo
    # to keep pitch drift gentle even at fast tempos. No wrapped samples.
    beat = 4*step/sr
    hop = max(1, round(.005*sr))
    frames = np.arange(0, len(a)+hop, hop)
    t = (frames+origin)/sr
    for side, (delay, cycle) in enumerate(((.014, 6.3), (.024, 4.7))):
        phase = fx["phase"] + 2.1*side
        wander = min(.002, .003*beat)*np.sin(2*np.pi*t/(cycle*beat)+phase)
        wander += .00022*np.sin(2*np.pi*t*(.81+.12*side)+phase)
        source = frames - sr*(delay+wander)
        for start in range(0, len(a), 131072):
            end = min(start+131072, len(a))
            pos = np.interp(np.arange(start,end), frames, source)
            lo = max(0, int(pos[0]))
            sample = np.interp(pos, np.arange(lo,end), amp[lo:end], left=0)
            out[start:end, side] += sample.astype(np.float32)*(.155*fx["depth"])
    return out


@lru_cache(maxsize=8)
def _cabinet_ir(sr):
    """A short, rate-matched speaker response. Keep the mic's arrival time."""
    source = Path(__file__).resolve().parents[2]/"data"/"Greenback.wav"
    try:
        ir, rate = sf.read(source, dtype="float32")
    except (OSError, RuntimeError):
        return None
    ir = ir[:round(.065*rate)].copy()
    n = round(.005*rate)
    ir[-n:] *= np.linspace(1, 0, n)
    if sr != rate:
        ir = signal.resample_poly(ir, int(sr), rate)
    # Match the average midrange response across preview and export rates.
    gain = np.mean(np.abs(np.fft.rfft(ir, n=int(sr)))[220:2700])
    ir /= max(1e-5, gain)
    ir.flags.writeable = False
    return ir


def _cabinet(a, sr, fx):
    """A gently driven mono amp with two early room reflections."""
    wet = min(.94, .84*fx["depth"])
    if wet <= 0 or not len(a):
        return a
    amp = texture._filter(.5*(a[:, 0]+a[:, 1]), sr, 130, "highpass")
    np.tanh(amp*1.8, out=amp)
    ir = _cabinet_ir(sr)
    if ir is not None:
        amp = signal.oaconvolve(amp, ir)[:len(a)]
    amp = texture._filter(amp, sr, 3650, "lowpass")
    amp *= .57*wet
    out = a*(1-wet)
    out += amp[:, None]
    for side, ms in enumerate((13, 24)):
        delay = max(1,round(ms*.001*sr))
        out[delay:, side] += amp[:-delay]*(.14 if not side else .105)
    return out


def process(a,sr,plan,part, *, score=None):
    fx=plan.get("effect") or {}
    mode=effective(plan)
    if PART.get(mode)!=part or (plan.get("treatment") and not texture.active(plan)):
        return a
    out = _print(a, sr, plan, mode, fx, score)
    if out is not a and ("amount" in fx or "placement" in fx):
        return _place(a, out, sr, plan, fx)
    return out


def _print(a, sr, plan, mode, fx, score):
    if mode == "slices":
        return tape_chops.process(a, sr, plan, fx, score)
    if mode == "shimmer":
        return shimmer.process(a, sr, plan, fx, score)
    if mode == "granular":
        return granular.process(a, sr, plan, fx, score)
    if mode in resampled_chords.MODES:
        return resampled_chords.process(a, sr, plan, fx, score)
    step=15*sr/plan["bpm"]
    offset = plan.get("_audition", {}).get("start", 0)
    origin = round(offset*step)
    if mode in keyboard_fx.MODES:
        return keyboard_fx.process(a, sr, mode, fx, plan["bpm"], origin)
    if mode=="cab":
        return _cabinet(a,sr,fx)
    if mode=="dusk":
        return _dusk(a,sr,step,fx)
    if mode=="twin":
        return _twin(a,sr,step,fx,origin)
    if mode=="tape":
        return _drift(a,sr,fx["depth"],fx["phase"],origin)
    if mode=="slap":
        out = a.copy()
        delay = round(sr*(.082+.006*fx["phase"]))
        if len(a)>delay:
            out[delay:] += texture._filter(a[:-delay,::-1],sr,3100,"lowpass")*(.24*fx["depth"])
        return out
    if mode=="tremolo":
        out = np.empty_like(a)
        for start in range(0,len(a),131072):
            t = (np.arange(start,min(start+131072,len(a)))+origin)/step
            pulse = 1-.16*fx["depth"]*(1-np.cos(2*np.pi*t/fx["period"]+fx["phase"]))
            out[start:start+len(t)] = a[start:start+len(t)]*pulse.astype(np.float32)[:,None]
        return out
    if mode in ("rotate","gate"):
        return _pulses(a,step,fx,origin)
    clock = None
    if mode in ("dub", "octave") and echo_pocket.enabled(plan) and score is not None and "melody" in score:
        clock = echo_pocket.LeadClock(plan, sr, score)
    return _answer(a,sr,step,fx,offset//16,clock=clock)
