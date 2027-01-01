"""Print the sound of a take into its own stems. There is no master-only layer."""
from __future__ import annotations

import numpy as np
from scipy import signal

from . import sends


def active(plan):
    config = plan.get("treatment")
    return config if config and config.get("enabled") else None


def _filter(x, sr, hz, kind, cache=None):
    # Reuse coefficients across strikes in one kit. Every strike still
    # starts with an empty filter state and retains its own waveform.
    corner = min(.94, 2*hz/sr)
    key = ("filter", kind, corner)
    sos = cache.get(key) if cache is not None else None
    if sos is None:
        sos = signal.butter(2, corner, btype=kind, output="sos").astype(np.float32)
        if cache is not None:
            cache[key] = sos
    return signal.sosfilt(sos, x, axis=0)


def hat_touch(strike, sr, velocity, position, depth, cache):
    """Tip strokes rebound faster and carry less bright stick than accents.

    Work on the recorded cymbal after the pedal and room have been chosen.
    This doesn't move a hit, add a tick or consume an extra round robin.
    """
    off = abs(position-round(position/4.)*4.) > .36
    pressure = (80.-velocity)/32. + (.23 if off else -.11)
    layer = min(4, max(0, round(pressure*depth*4)))
    if not layer:
        return strike
    key = ("tip pressure", id(strike), layer)
    if key not in cache:
        # Blend a little of the smoother body into a lighter stroke. Match
        # at DC and fade earlier instead of making another hard choke.
        weight = layer/4.
        body = _filter(strike, sr, min(5700., sr*.34), "lowpass", cache)
        touched = strike + (body-strike)*(.345*weight)
        t = np.arange(len(strike), dtype=np.float32)/sr
        touched *= np.exp(-np.maximum(t-.012, 0.)*(9.5*weight))
        cache[key] = touched
    return cache[key]


def cymbal(strike, room, sr, pressure, cache, *, group=None, original=None):
    """Ease the pedal using the same cymbal's recorded tail, without another attack."""
    if room is None:
        return strike
    key = ("cymbal", id(strike), id(room), pressure)
    if key in cache:
        return cache[key]
    tail_key = ("pedal", id(room), pressure)
    if tail_key not in cache:
        duration, decay, level = {1: (.105, .021, .27), 2: (.15, .036, .48),
                                  3: (.196, .054, .69)}[pressure]
        if group == "nightwireHat" and pressure > 1:
            # The printed attack on this kit lasts about 15 ms. Let it
            # open up further only on isolated shoulder accents.
            decay *= 1.55
            level *= 1.23
        tail = _filter(room[:round(duration*sr)], sr, 2750, "highpass", cache)
        t = np.arange(len(tail), dtype=np.float32)/sr
        # Suppress the other stick strike. Fade before the next closure.
        tail *= np.clip((t-.006)/.012, 0., 1.)*np.exp(-t/decay)
        tail *= np.clip((duration-t)/.013, 0., 1.)
        cache[tail_key] = (tail, level / max(.001, np.linalg.norm(tail)))
    tail, gain = cache[tail_key]
    combined = np.zeros(max(len(tail), len(strike)), np.float32)
    combined[:len(strike)] = strike
    energy = np.linalg.norm(strike)
    if group == "tightHat" and original is not None:
        # Recover the lower ring of the unprocessed metal on soft taps.
        # The harder the stroke, the more of the bright stick comes through.
        body_key = ("tip", id(original))
        if body_key not in cache:
            tip = _filter(original[:len(strike)], sr, 1550., "highpass", cache)
            tip *= np.exp(-np.arange(len(tip), dtype=np.float32) / (.054*sr))
            cache[body_key] = tip/max(.001, np.linalg.norm(tip))
        tip = cache[body_key]
        combined[:len(tip)] += tip*energy*(1.15, .73, .42)[pressure-1]
    combined[:len(tail)] += tail*min(1.6, energy*gain)
    # Preserve the dynamics of the original velocity layer and stick.
    combined *= min(1., energy/max(.001, np.linalg.norm(combined)))
    cache[key] = combined
    return combined


# High-pass corner (Hz), then damping (per second). Keep the actual
# brush or wooden tip behind the initial metal transient.
_HAT_MICS = {"dryroom": (1800, 20), "softroom": (2050, 19), "melodic_trap": (2300, 16)}


def hit(x, voice, sr, config, rr, cache, acoustic):
    """Keep real strikes, shorten the room and shape their attacks separately."""
    if voice not in ("kick","snare","clap","rim","hat","openhat","perc","shaker"):
        return x
    # session.hit and synth_hit retain their sources in the same per-render cache.
    color = config.get("recorded_kit") if not acoustic else None
    close = bool(color and config.get("close_mics"))
    hand_kit = config.get("hand_kit")
    palm = voice == "clap" and bool(hand_kit)
    key = ("hit",voice,id(x),rr,color,close,hand_kit)
    if key in cache:
        return cache[key]
    route, tone = config["route"],config["tone"]
    hard = route in ("pressure","switch","trap")
    soft = route in ("night","coast")
    # A palm and snare in the same round robin must not double exactly
    # the same synthetic noise waveform under two different microphones.
    salt = 0x434C4150 if palm else 0
    rng = np.random.default_rng((config["seed"]+rr*1531+tone*73+salt) % 2**32)
    sec = {"kick":.26,"clap":.23,"snare":.24,"rim":.16,"hat":.11,"openhat":.34}.get(voice,.22)
    y = np.zeros(round(sr*sec),np.float32)
    n = min(len(y),len(x))
    y[:n] = x[:n]
    t = np.arange(len(y),dtype=np.float32)/sr
    if voice=="kick":
        # Avoid a second long bass note underneath the actual 808. Leave
        # the beater and a small amount of air from the original recording.
        if acoustic:
            y *= np.exp(-t*9)
        else:
            body = _filter(y,sr,43,"highpass", cache) if color else None
            y = _filter(y,sr,132,"highpass", cache) * np.exp(-t*24)
            base = (58,62,53,66)[tone] + (3 if hard else -3)
            phase = 2*np.pi*(base*t + (2.3 if hard else 1.6)*(1-np.exp(-t*85)))
            core = (np.sin(phase)+.19*np.sin(2*phase)*np.exp(-t*28))
            core *= np.minimum(1,t*1900)*np.exp(-t*(22 if hard else 16))
            if color:
                # Preserve the original beater, drum tuning and mic position.
                # Leave room for the 808 by damping the drum after the attack.
                decay = {"float": 14, "swing": 10, "late": 17, "push": 22}[color]
                damp = np.exp(-np.maximum(0, t-.021)*decay)
                y = np.tanh(body*damp*1.12 + y*.18 + core*(.48 if hard else .36))
            else:
                y = np.tanh(core*(1.55 if hard else 1.29)+y*(.6 if soft else 1.05))
    elif voice in ("clap","snare","rim"):
        y = _filter(y,sr,320 if voice!="snare" else 240 if route=="pressure" else 185,"highpass", cache)
        decay = (21 if voice=="rim" else 10) if color else (32 if voice=="rim" else 16)
        y *= np.exp(-t*decay)
        if not acoustic:
            # Overlapping palm strikes give the clap a close, asymmetric front.
            noise = rng.standard_normal(len(t)).astype(np.float32)
            snap = _filter(_filter(noise,sr,(900,1200,750,1500)[tone],"highpass", cache),
                           sr,6900 if hard else 4700,"lowpass", cache)
            if color:
                snap *= .34 if color in ("float", "swing") else .48
            spread = (.004,.006,.009,.005)[tone] * (.5 if route=="pressure" else 1.15)
            if voice=="rim":
                snap *= np.exp(-t*155)
                y = y*.97 + snap*.18
            else:
                env = np.zeros_like(t)
                for j,level in enumerate((.84,.54,1.)):
                    dt = t-j*spread
                    decay = 80 if route=="pressure" else 28 if route=="haze" else 43
                    env += level*(dt>=0)*np.exp(-np.maximum(0,dt)*(164 if j<2 else decay))
                # The hard kit's lower shell is very loud. Layer a little
                # more wire on its original attack, without doubling the hit.
                wire = .48 if close and hard and voice=="snare" else .255 if hard else .195
                if close and route == "haze":
                    # The slap mic is mostly an initial spike. Let the later
                    # palms open out under it before raising the fader.
                    if voice == "clap":
                        wire *= 1. + 1.85*np.minimum(1., t/.012)
                    else:
                        wire *= 1.47
                if palm and color:
                    wire *= .73
                y = y*(1.04 if voice=="snare" else .87)+snap*env*wire
                if route=="pressure":
                    y += .29*np.sin(t*2*np.pi*(215+tone*12))*np.exp(-t*56)
            y = np.tanh(y*1.4)
    else:
        short = voice=="hat"
        if close and short:
            # Let the recorded stick speak through a very short first spike.
            # The room mic already has the natural decay of a closed cymbal.
            corner, rate = _HAT_MICS.get(hand_kit, (3050, 21) if hard else (3650, 34))
            y = _filter(y,sr,corner,"highpass", cache)
            y *= np.exp(-t*rate)
            y = .24*np.tanh(y/.24)
        else:
            y = _filter(y,sr,4100 if short else 440,"highpass", cache)
            y *= np.exp(-t*(51 if short else 14 if voice!="openhat" else 11))
        if short and not acoustic and not color:
            grit = _filter(rng.standard_normal(len(t)).astype(np.float32),sr,7200,"highpass", cache)
            y += grit*np.exp(-t*(99+rr*7))*(.18 if hard else .105)
    y[-max(2,sr//300):] *= np.linspace(1,0,max(2,sr//300))
    cache[key] = np.ascontiguousarray(y,dtype=np.float32)
    return cache[key]


def sub(midi, duration, velocity, sr, glide, drive, config):
    """One phase-continuous voice. Give a long pedal an audible upper octave."""
    if config.get("sub_voice"):
        from . import sub_bass
        return sub_bass.render(midi, duration, velocity, sr, glide, drive, config)
    route, tone = config["route"], config["tone"]
    hard = route in ("pressure","switch","trap")
    n = max(8,round((duration+.028)*sr))
    t = np.arange(n)/sr
    hz = 440*2**((midi-69)/12.)
    freq = hz*(1+(.47 if hard else .20)*np.exp(-t*74))
    profile = config.get("sub_profile")
    if profile:
        # Let the kit supply the click. Start near the played pitch and
        # keep the fundamental steady through long half-time notes.
        snap = {"float": .085, "late": .13, "swing": .11, "push": .25}[profile]
        freq = hz*(1+snap*np.exp(-t*86))
    if glide is not None:
        span = min(.117,duration*.42)
        amount = np.clip((t-duration+span+.014)/max(.001,span),0,1)
        if profile:
            from .studio_depth import glide_window
            start, end = glide_window(duration)
            amount = np.clip((t-start)/(end-start), 0., 1.)
        freq *= 2**((glide-midi)/12.*(.5-.5*np.cos(amount*np.pi)))
    phase = np.cumsum(freq)*(2*np.pi/sr)
    bite = .35 if drive is None else drive
    bite *= {"night":.51,"pressure":1.35,"switch":1.15}.get(route,1.)
    second = (.22,.29,.19,.25)[tone] * (.67+bite)
    body = np.sin(phase)+second*np.sin(phase*2+.32)+(.047+.07*bite)*np.sin(phase*3)
    env = np.minimum(t/(.003 if hard else .008),1.)
    env *= np.exp(-t*(2.1 if route=="pressure" else 1.25 if hard else .69))
    if profile:
        # A narrow upper voice gives low notes some pitch on small speakers.
        # Relax its edge after the transient; don't put another layer below it.
        low = float(np.clip((83-hz)/42, 0, 1))
        edge = (.74+.26*np.exp(-t*7))*(.65+bite)
        body += low*edge*(.122*np.sin(phase*3)+.063*np.sin(phase*4+.32)+.044*np.sin(phase*5))
        rate = {"float": .46, "late": .58, "swing": .91, "push": 1.18}[profile]
        attack = .005 if profile == "push" else .012
        env = np.minimum(t/attack, 1.)*np.exp(-rate*t)
        env *= .88+.12*np.exp(-t*25)
    env *= np.minimum(1,np.maximum(0,(duration+.027-t)/.048))
    y = np.tanh(body*(.92+.86*bite))
    if profile:
        # Keep a hint of the note on speakers that roll off below 200 Hz.
        # Reinforce the existing even partials in phase. Fade them out as
        # a slide reaches the higher octave, including on the way back down.
        weight = np.clip((94.-freq)/42., 0., 1.)*(.81+.19*np.exp(-t*5.))
        y += weight*(.02*np.sin(4*phase+.4) + .037*np.sin(6*phase+.4)
                     + .026*np.sin(8*phase+.4))
    y = y*env*(velocity/127.)**1.15
    return np.broadcast_to(y.astype(np.float32)[:,None],(n,2))


def _bloom(a, sr, seconds, seed, *, partitioned=False):
    """Diffuse the played tone into two different, dark stereo tails."""
    mono = a.mean(axis=1)
    rng = np.random.default_rng(seed % 2**32)
    t = np.arange(int(sr*seconds),dtype=np.float32)/sr
    window = np.minimum(1,t/.095)*np.exp(-t*(4.8/seconds))
    ir = rng.standard_normal((len(t),2)).astype(np.float32)*window[:,None]
    ir = _filter(_filter(ir,sr,240,"highpass"),sr,2400,"lowpass")
    ir /= np.sqrt(np.sum(window**2))
    # Early diffuse reflections behind the dry center image.
    if partitioned and len(a) >= 262144:
        from .. import render_dsp
        return render_dsp.room(mono[:, None], ir)
    wet = signal.oaconvolve(mono[:,None],ir,axes=0)[:len(a)]
    return wet.astype(np.float32,copy=False)


def _shadow(a, step, amount, reverse, first_bar=0):
    """Resample the player's own phrase down an octave, resetting on each bar."""
    # A two-beat fragment becomes a four-beat texture. Separate windowed
    # fragments keep every chord change in time without a time stretcher.
    frames = max(4,round(step*16))
    for i in range(int(np.ceil(len(a)/(step*16)))):
        start = round(i*step*16)
        seg = a[start:start+frames]
        n = len(seg)
        if n<8:
            continue
        source = seg[:(n+1)//2,::-1].copy()
        if reverse and (first_bar+i)%2:
            source = source[::-1]
        left = np.arange(n)//2
        right = np.minimum(left+1,len(source)-1)
        grain = source[left]
        grain[1::2] = .5*(grain[1::2]+source[right[1::2]])
        env = np.sin(np.linspace(0.,np.pi,n))**2
        seg += grain*(env.astype(np.float32)*amount)[:,None]
    return a


def _sustain(a, step, seed, route, first_bar=None):
    """Turn a short chord into a held sound using pieces of its own recording."""
    rng = np.random.default_rng(seed % 2**32)
    length = round(16*step)
    # Use the ringing part of a strike. Stagger and slightly detune stereo
    # grains with different phases, leaving the attack of the player intact.
    size = max(16,round(1.35*step))
    win = np.hanning(size).astype(np.float32)
    phase = np.arange(size,dtype=np.float32)
    sustain = np.zeros((length,2),np.float32)
    env = np.sqrt(np.maximum(0.,np.hanning(length).astype(np.float32)))
    for bar in range(int(len(a)/(16*step))+1):
        lo = round(bar*16*step)
        part = a[lo:lo+length]
        if len(part)<length:
            break
        # Locate the first strong attack instead of assuming it falls on beat one.
        peak = np.max(np.abs(part))
        if peak<1e-6:
            continue
        start = np.argmax(np.max(np.abs(part),axis=1)>peak*.4)+size//7
        if start+size*2>=length:
            continue
        if first_bar is not None:
            # Each bar of a new arrangement owns its grain choices, even
            # when the earlier bars are outside the audition or edited.
            rng = np.random.default_rng([seed % 2**32, first_bar + bar])
        wave = part[start:start+size*2].mean(1)
        sustain.fill(0.)
        for t in range(start,length-size,size//3):
            for channel in range(2):
                rate = (.5 if route=="switch" and channel==1 else 1.)*rng.uniform(.994,1.006)
                idx = phase*rate + rng.uniform(.01,.55)*size
                i = idx.astype(np.int32)
                grain = wave[i]+(idx-i)*(wave[i+1]-wave[i])
                sustain[t:t+size,channel] += grain*win
        level = min(2.4,peak*.28/(np.max(np.abs(sustain))+1e-7))
        part += sustain*(env*level)[:,None]
    return a


def print_part(a, sr, plan, part, *, lead_clock=None):
    """Per-genre print before the normal stem EQ, sends, levels and vocal space."""
    c = active(plan)
    bus = sends.route(plan, part)
    if not c or bus.dry or not np.any(a):
        return a
    route,tone = c["route"],c["tone"]
    step = 15*sr/plan["bpm"]
    first_bar = plan.get("_audition", {}).get("start", 0)//16
    keys = part=="chords"
    lead = part=="melody"
    # The resampled chord already supplies a moving layer. Pitching it
    # down twice would fill the bass player's register.
    from . import motion
    resampled = keys and motion.effective(plan) in ("halfspeed", "backwards")
    def room(direct, source, decay, amount, offset=9):
        if not bus.level:
            return direct
        decay *= {"close": .58, "hall": 1.36}.get(bus.room, 1.)
        tail = _bloom(source, sr, decay, c["seed"]+offset, partitioned=bus.duck)
        if bus.duck:
            sends.duck_return(tail, direct, sr, plan["bpm"], .38 if keys else .5)
        level = amount*c["air"]*bus.level
        # The diffuse return belongs to this call. Fold it into the dry
        # signal one block at a time, keeping the caller's take untouched.
        if len(tail) > 65536 and np.result_type(direct, tail, level) == tail.dtype:
            for i in range(0, len(tail), 65536):
                block = tail[i:i+65536]
                block[:] = direct[i:i+len(block)] + block*level
            return tail
        return direct + tail*level
    dark = route in ("night","haze","story")
    # Preserve dry/raw stem ownership, including after a partial edit.
    freq = {"night":1380,"story":3050,"coast":1720,"switch":1980,
            "pressure":2950,"haze":2100,"trap":2750}[route]
    cutoff = freq*(.83,1.25,1.,1.45)[tone]*(.73 if keys else 1.)
    played = ((plan.get("design") or {}).get("performance") == 2
              and part not in plan.get("edited_parts", ())
              and plan["sounds"].get(part, "").startswith("live:"))
    sound = plan["sounds"].get(part)
    if part == "counter":
        from . import vocal_takes
        if vocal_takes.active(plan):
            # Keep the close mic clear. Only the repeats take the dark EQ.
            return _filter(a, sr, min(sr*.43, 11700), "lowpass")
    from . import guitar, song_lead
    focused = song_lead.active(plan) and part not in plan.get("edited_parts", ())
    if guitar.active(plan,part):
        from . import rap
        if rap.steady(plan):
            direct = _filter(a,sr,(5900 if lead else 6300) if played else (3300 if lead else 4900),"lowpass")
            if lead and plan["sounds"][part] in ("live:clean","live:jazzgtr"):
                # Round brief pick peaks before the stem's level detector.
                # The sustain can then come forward without raising the peak.
                # Keep the transient and the player's changing pick pressure
                # intact on spacious arrangements.
                direct = np.tanh(direct*(1.35 if focused and played else 2.4))
            if focused and dark and lead:
                return room(direct, direct, 1.83, .55)
            return room(direct, direct, 1.15, .39)
        # Leave the pick and the moving pitch audible in the darker treatments.
        direct = _filter(a,sr,min(sr*.43,5700 if lead else 4600),"lowpass")
        if focused and lead and dark:
            return room(direct, direct, 1.5, .38)
        return room(direct, direct, .65, .13)
    if plan["sounds"].get(part)=="live:stage73":
        # Let the recorded tine strike through. The Rhodes already has a
        # full lower register, so avoid doubling this part down an octave.
        direct = _filter(a,sr,max(cutoff,3700),"lowpass")
        return room(direct, direct, 1.35, .4)
    if sound in ("synth:tapekeys", "synth:prism", "synth:drift", "synth:silk", "synth:halo", "synth:velvet",
                 "synth:vapor", "synth:alloy", "live:felt"):
        # These patches already contain moving doubles. Keep the attack
        # clear, with just the darker partials feeding the stereo return.
        air = {"synth:tapekeys": .26, "synth:prism": .34, "synth:drift": .19,
               "synth:silk": .29, "synth:velvet": .22, "synth:halo": .16, "live:felt": .39,
               "synth:alloy": .28, "synth:vapor": .24}[sound]
        send = _filter(a, sr, cutoff, "lowpass")
        return room(a, send, 1.48 if keys else 1.1, air)
    if played and sound in ("live:harp", "live:piano", "live:grand", "live:strings", "live:cello"):
        # Keep the mechanical sound of the attack on the direct channel.
        # Only the reflections lose their upper partials in the dark room.
        pluck = sound == "live:harp"
        bowed = sound in ("live:strings", "live:cello")
        if focused and bowed and keys and plan.get("design", {}).get("bow_lines"):
            # An orchestral section behind one close-miked player. Keep
            # the changing finger pressure and lose the high bow scrape.
            direct = _filter(a, sr, 1680 if dark else 2380, "lowpass")
            return room(direct, direct, 2.18 if dark else 1.6, .62)
        direct = _filter(a, sr, 5100 if bowed else 9700 if pluck else 7600, "lowpass")
        send = _filter(direct, sr, cutoff, "lowpass")
        if keys and not bowed and not resampled and bus.octave and bus.level:
            send = _shadow(send, step, .30, route == "haze" and bus.reverse, first_bar)
        return room(direct, send, 1.54 if pluck else 1.23, .50 if keys else .31)
    a = _filter(a,sr,cutoff,"lowpass")
    if keys and plan["sounds"][part] in ("live:pizz","live:kalimba","live:vibes","live:harp",
                                         "live:marimba","live:balafon"):
        from . import studio_depth
        a = _sustain(a,step,c["seed"],route if bus.octave else None,first_bar if studio_depth.active(plan) else None)
    if (keys or lead) and not resampled and bus.octave and route in ("haze","switch","night","trap"):
        amount = .68 if keys else .34
        a = _shadow(a,step,amount,bus.reverse and route in ("switch","haze"),first_bar)
    if keys or (lead and route!="coast"):
        decay = (1.42 if dark else .83) if keys else (.94 if dark else .59)
        width = .62 if keys else .33
        if route in ("haze","story","night"):
            width *= 1.48
        elif route=="pressure":
            width *= .68
        a = room(a, a, decay, width, 1 if keys else 19)
    if lead and bus.echo and route in ("haze","coast","night","switch","trap"):
        # Feed a narrow slice of the lead to the opposite side once.
        n = int(step*(3 if route in ("night","coast") else 6))
        if 0<n<len(a):
            tap = _filter(a[:-n,::-1],sr,1300,"lowpass")
            if lead_clock is not None:
                # This fixed tap also feeds the lead effect and ping-pong bus.
                # Keep its stereo character behind the scored answer.
                tap *= .4
                lead_clock.protect(tap, n)
            a[n:] += tap*np.array([.075,.255],np.float32)
    return a
