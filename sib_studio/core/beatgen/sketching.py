"""Turn independent sung and percussion takes into editable Beat Maker notes.

Hum and tap takes store only events. Instrument imports can optionally include
the selected audio in a beat. Source paths are never included.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

from . import drums, theory


def mono_input(audio):
    """Keep a performance when two mic channels have opposite polarity."""
    mix = audio.mean(axis=1)
    if audio.shape[1] == 2:
        left, right = audio.T
        if np.dot(mix, mix) < .1 * max(np.dot(left, left), np.dot(right, right)):
            # Use a fixed polarity across consecutive decoder blocks.
            return .5 * (left - right)
    return mix


@dataclass(frozen=True)
class Sketch:
    bpm: int
    melody: tuple = ()
    hits: tuple = ()
    phrase_bars: int = 1
    rhythm_bars: int = 1
    support: tuple = ()
    recording: dict | None = None
    source_bpm: float = 0.
    start: float = 0.
    player: str = ""
    doubles: tuple = ()

    @property
    def bars(self):
        return max(self.phrase_bars,self.rhythm_bars)


def tempo(events, default=120):
    """Fit a common subdivision across all attacks, discounting a few outliers."""
    if len(events)<3:
        return int(default)
    times = np.asarray([row[0]-events[0][0] for row in events],dtype=float)
    bpms = np.arange(55,201)
    positions = bpms[:,None]*times/15
    grid = np.rint(positions)
    error = np.minimum(.38,np.abs(positions-grid))
    # Strong quarter notes break half/double-time ties. Favor a consistent
    # subdivision over chasing a few ms of drift in a long performance.
    collision = np.mean(np.diff(grid,axis=1)==0,axis=1)
    penalty = (.55*collision + np.mean(error,axis=1)
               + .054*np.mean(grid%2!=0,axis=1) + .025*np.mean(grid%4!=0,axis=1)
               + .049*np.abs(np.log2(bpms/default)))
    return int(bpms[np.argmin(penalty)])


def _size(stop):
    return next((n for n in (1,2,4,8) if stop<=16*n),8)


def snap(bpm, sung=(), played=(), phrase_bars=0, rhythm_bars=0):
    """First onset is beat one in each take. Resolve collisions by strength."""
    if not 40<=bpm<=220 or phrase_bars not in (0,1,2,4,8) or rhythm_bars not in (0,1,2,4):
        raise ValueError("Choose 40–220 BPM and a supported number of bars.")
    if not sung and not played:
        raise ValueError("Record a melody or tap a rhythm first.")
    factor = bpm/15.
    line = {}
    for t,d,m,v in sung:
        step = round((t-sung[0][0])*factor)
        if 0<=step<16*(phrase_bars or 8) and (step not in line or v>line[step][2]):
            line[step] = (max(1,round(d*factor)),int(m),int(v))
    # Infer phrase size from the last attack. Let a held note end on the seam.
    melody_bars = phrase_bars or _size(max(line,default=0)+1)
    steps = sorted(line)
    notes = []
    for i,s in enumerate(steps):
        d,m,v = line[s]
        end = steps[i+1] if i+1<len(steps) else 16*melody_bars
        # Arrangement handles each bar separately. Re-articulate a tied note
        # across the bar line rather than silently truncating its second half.
        stop = min(s+d,end)
        while s<stop:
            next_step = min(stop,16*(1+s//16))
            notes.append((s,round(next_step-s-.12,3),m,max(30,min(120,v))))
            s = next_step
    hits = {}
    for t,voice,v in played:
        step = round((t-played[0][0])*factor)
        if voice in ("kick","snare","hat") and 0<=step<16*(rhythm_bars or 4):
            hits[step,voice] = max(hits.get((step,voice),0),min(127,max(28,int(v))))
    if not notes and not hits:
        raise ValueError("No clear notes or hits. Try again closer to the mic.")
    rhythm_bars = rhythm_bars or _size(max((s for s,v in hits),default=0)+1)
    return Sketch(int(bpm), tuple(notes), tuple((s,k,v) for (s,k),v in sorted(hits.items())),
                  melody_bars if notes else 1, rhythm_bars if hits else 1)


def _tile(rows, count, bars):
    return [(s+offset*16,*event) for offset in range(0,bars,count)
            for s,*event in rows if s+offset*16<bars*16]


def key_for(sketch, root=None, scale=None):
    """Prefer keys containing held and accented notes, with a tonic landing."""
    if sketch.support:
        from .instrument import harmony
        return harmony(sketch, root, scale)[:2]
    notes = sketch.melody
    def cost(pair):
        key, mode = pair
        pcs = theory.scale_notes(key,mode)
        chord = set(pcs[:5:2])
        score = .12*(mode=="major")
        for t,d,m,v in notes:
            weight = math.sqrt(d)*(1.35 if t%4==0 else 1)
            score += weight*(3.*(m%12 not in pcs) + .32*(m%12 not in chord))
        return score - 1.55*(notes[-1][2]%12==key) - .7*(notes[0][2]%12==key)
    options = [(k,s) for k in (range(12) if root is None else [root])
               for s in (["minor","major"] if not scale else [scale])]
    return min(options,key=cost)


def harmonize(sketch, root, scale):
    """Fit each bar's held notes and accents to a path of diatonic triads."""
    if sketch.support:
        from .instrument import harmony
        return harmony(sketch,root,scale)[2]
    pitches = theory.scale_notes(root,scale)
    chords = {d: {m%12 for m in theory.chord(root,scale,d)} for d in range(len(pitches))
              if (pitches[(d+4)%len(pitches)]-pitches[d])%12==7}
    if not chords:
        return [0,0,0,0]
    states = {None:(0.,())}
    for bar in range(max(4,sketch.phrase_bars)):
        costs = {}
        for degree,pcs in chords.items():
            local = .4*(bar==0 and degree!=0)
            for s,d,m,v in sketch.melody:
                if s//16==bar%sketch.phrase_bars:
                    # Reward long chord tones. Avoid a sustained semitone clash.
                    weight = min(6,d)*(1.4 if s%4==0 else 1)
                    local += weight*((m%12 not in pcs)+.35*((m-1)%12 in pcs or (m+1)%12 in pcs))
            costs[degree] = min((cost+local + 1.15*(prev==degree)
                                  + 2.2*(len(path)>=2 and path[-2:]==(degree,degree))
                                  - .28*(prev is not None and (degree-prev)%7 in (3,4))
                                  - .15*(degree in (0,3,4,5)), path+(degree,))
                                 for prev,(cost,path) in states.items())
        states = costs
    return list(min(states.values())[1])


def apply(plan, sketch):
    """Preserve the performance in the existing piano roll and step editor."""
    from . import engine
    p = dict(plan, sketch={"version":1, "melody_bars":sketch.phrase_bars if sketch.melody else 0,
                           "drum_bars":sketch.rhythm_bars if sketch.hits else 0})
    if sketch.hits:
        # Preserve each performed lane. Supply only missing drum voices.
        supplied = {v for s,v,vel in sketch.hits}
        rows = _tile(sketch.hits,sketch.rhythm_bars,4)
        auto = engine.arrange(dict(p,length="loop",custom_sections=None))[0]["drums"]
        for t,v,vel in auto:
            voice = {"clap":"snare","rim":"snare","openhat":"hat","shaker":"hat"}.get(v,v)
            if (voice not in supplied and voice in {"kick","snare","hat"} and
                    round(t)<64 and abs(t-round(t))<.2):
                rows.append((round(t),voice,vel))
        p = engine.apply_drum_grid_bars(p,drums.events_to_grid_bars(rows,4))
        p["fixed_harmony"] = True
    if sketch.melody:
        if sketch.support:
            p["sketch"].update(instrument=True, source_bpm=sketch.source_bpm,follow=1)
            p["fixed_harmony"] = True
            if sketch.recording:
                p["instrument_clip"] = sketch.recording
        p["melody"] = _tile(sketch.melody,sketch.phrase_bars,p["loop_bars"])
        if sketch.player and not sketch.recording:
            from . import reinterpret
            p["sketch"].update(rebuild=1, player=sketch.player)
            if sketch.doubles:
                p["sketch"]["doubles"] = [list(pair) for pair in sketch.doubles]
            p["melody"] = reinterpret.hook(p)
        else:
            p["edited_parts"] = sorted(set(p.get("edited_parts",()))|{"melody"})
        engine._fit_lines(p,refit=False)
    return p


def guide(sketch, sr=24000):
    """Dry preview of the transcription before the producer adds parts."""
    step = 15*sr/sketch.bpm
    out = np.zeros(round(16*sketch.bars*step),np.float32)
    rng = np.random.default_rng(7)
    notes = _tile(sketch.melody,sketch.phrase_bars,sketch.bars)
    if sketch.recording:
        from .instrument import render
        out = render(sketch.recording,notes,step/sr,len(out)/sr,sr)[:len(out),0].copy()
        notes = ()
    elif sketch.player:
        from . import sounds
        preview = "live:grand" if sketch.player=="band" else sketch.player
        if sounds.available(preview):
            upper = dict(sketch.doubles)
            notes = sorted(notes+[(s,d,upper[s%(16*sketch.phrase_bars)],round(v*.8))
                                  for s,d,m,v in notes if s%(16*sketch.phrase_bars) in upper])
            played = sounds.render_notes(preview, notes, step/sr, len(out)/sr, sr, 0.)
            out = played[:len(out)].mean(axis=1)
            out *= .7/max(.01,float(np.max(np.abs(out))))
            notes = ()
    for s,d,m,v in notes:
        start = round(s*step)
        seg = out[start:start+round(d*step)]
        t = np.arange(len(seg))/sr
        phase = 2*np.pi*440*2**((m-69)/12)*t
        env = np.minimum(1,t/.006)*np.minimum(1,(len(seg)/sr-t)/.025)*np.exp(-2*t)
        seg += .36*v/100*env*(np.sin(phase)+.25*np.sin(2*phase))
    for s,voice,v in _tile(sketch.hits,sketch.rhythm_bars,sketch.bars):
        start = round(s*step)
        seg = out[start:start+round(.27*sr)]
        t = np.arange(len(seg))/sr
        if voice=="kick":
            x = np.sin(2*np.pi*(70*t+1.8*(1-np.exp(-55*t))))*np.exp(-16*t)
        else:
            noise = rng.standard_normal(len(t))
            x = (.2*np.diff(noise,prepend=0)*np.exp(-55*t) if voice=="hat" else
                 (.27*noise+.32*np.sin(2*np.pi*190*t))*np.exp(-23*t))
        seg += .55*v/100*x
    return np.clip(out,-.92,.92), sr
