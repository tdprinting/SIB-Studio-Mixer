"""Local instrument import. Detect attacks before following a changing pitch through ringing strings."""
from __future__ import annotations

import base64
from dataclasses import dataclass
import io
import os
import subprocess

import numpy as np
from scipy import ndimage, signal
import soundfile as sf

from .. import audio_io
from . import sketching, theory

RATE = 22050
MAX_SECONDS = 120
HOP = 110


def read(path, task=None, *, seconds=MAX_SECONDS):
    """Decode a bounded mono excerpt from an explicitly chosen file."""
    seconds = min(MAX_SECONDS, max(1, int(seconds)))
    def check():
        if task is not None and task.cancelled:
            raise InterruptedError

    check()
    try:
        source = sf.SoundFile(path)
    except (sf.LibsndfileError, RuntimeError):
        source = None
    if source is not None:
        with source:
            rate = source.samplerate
            if not 4000 <= rate <= 384000:
                raise ValueError("Choose audio sampled between 4 and 384 kHz.")
            blocks = []
            size = rate * seconds
            for block in source.blocks(frames=min(size, source.frames), blocksize=rate,
                                       dtype="float32", always_2d=True):
                check()
                blocks.append(sketching.mono_input(block))
            return np.concatenate(blocks) if blocks else np.empty(0), rate, source.frames > size
    exe = audio_io.find_ffmpeg()
    if not exe:
        samples, limited = audio_io.decode_memo(path, RATE, 2, seconds, task)
        return sketching.mono_input(samples), RATE, limited
    command = [exe, "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
               "-i", os.path.abspath(path), "-map", "0:a:0", "-t", str(seconds+1),
               "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        try:
            for _ in range(300):
                check()
                try:
                    data = proc.communicate(timeout=.2)[0]
                    break
                except subprocess.TimeoutExpired:
                    pass
            else:
                raise ValueError("Audio decoding timed out. Try a shorter recording.")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
    if proc.returncode or not data or len(data) % 8:
        raise ValueError("Could not decode this recording. Try exporting it as WAV.")
    samples = np.frombuffer(data, "<f4").reshape(-1, 2)
    return sketching.mono_input(samples[:RATE*seconds]), RATE, len(samples) > RATE*seconds


@dataclass(frozen=True)
class Take:
    audio: np.ndarray
    events: tuple
    evidence: np.ndarray
    tempo: float
    tuning: float
    thirds: tuple = ()

    def __bool__(self):
        return bool(self.events)


def _attacks(y):
    # Compare spectra across 15 ms. A log curve lets quieter upstrokes count.
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(y, (256, 767)), 1024)[::HOP]
    hann = np.hanning(1024).astype("f")
    flux = np.zeros(len(windows))
    for i in range(0, len(windows), 512):
        block = windows[i:i+515]
        mag = np.abs(np.fft.rfft(block*hann, axis=1)[:, 3:340])
        spec = np.log1p(4*mag)
        v = np.maximum(0.,spec[3:]-spec[:-3]).mean(axis=1)
        flux[i:i+len(v)] = v
    a = ndimage.gaussian_filter1d(flux, 1.5)
    a = np.r_[0., a]
    # A note may already be sounding at sample zero.
    threshold = max(.012, .16*np.percentile(a, 99.8))
    indices = signal.find_peaks(a, prominence=threshold, distance=20)[0]
    starts = np.maximum(0, (indices-1)*HOP)
    if len(y) > 1024 and np.std(y[:800]) > .08*np.std(y) and (not len(starts) or starts[0]>.1*RATE):
        starts = np.r_[0, starts]
        indices = np.r_[np.argmax(a[:20]), indices]
    return starts, a[indices]


def _peaks(y, a, b):
    # A short analysis window after the pick avoids the initial unpitched click.
    z = y[a+round(.032*RATE):min(b-100, a+round(.213*RATE))]
    if len(z) < 680 or np.std(z) < .002:
        return None
    amplitude = np.abs(np.fft.rfft(z*np.hanning(len(z)), 8192))
    hz = RATE/8192
    peaks = signal.find_peaks(amplitude, distance=4)[0]
    peaks = peaks[(peaks*hz>54) & (peaks*hz<3550)]
    if not peaks.size:
        return None
    peaks = peaks[amplitude[peaks].argsort()[::-1][:30]]
    high = amplitude[peaks[0]]
    # Require a narrow tonal peak. Background hiss can have many local
    # maxima in a short frame but very little energy in any one of them.
    if high < .062*len(z)*np.std(z):
        return None
    peaks = peaks[amplitude[peaks]>.046*high]
    x,mid,r = np.log(amplitude[peaks[None,:]+np.arange(-1,2)[:,None]]+1.e-9)
    freqs = hz*(peaks+.5*(x-r)/(x-2*mid+r-1.e-10))
    return 69+12*np.log2(freqs/440), amplitude[peaks]/high


def _clock(times):
    """Fit short inter-attack distances so later tempo drift cannot move beat one."""
    if len(times) < 3:
        return 120.
    pairs = [times[i:]-times[:-i] for i in range(1,min(len(times),10))]
    bpms = np.arange(58,186,.25)
    score = np.zeros_like(bpms)
    for i, diffs in enumerate(pairs):
        slots = diffs[None,:]*bpms[:,None]/15.
        grid = np.rint(slots)
        err = np.abs(slots-grid)
        loss = np.minimum(.39,err) + .9*(grid==0) + .10*(grid%2!=0) + .023*(grid%4!=0)
        score += np.mean(loss,axis=1)/(i+1)
    score += .115*np.abs(np.log2(bpms/110.))
    return float(bpms[score.argmin()])


def _paired_tones(evidence):
    """Identify repeated parallel thirds with two independent fundamentals.

    A changing microphone balance can otherwise make the tracker jump between
    the two voices. Require octave support and reject rich, dense chords.
    """
    def pair(row):
        notes = [n for n in range(36,90) if row[n]>.27 and
                 not any(n-k>=30 and row[n-k]>.21 for k in (12,19,24,28))]
        if len(notes)!=2:
            return None
        a,b=notes
        if b-a in (3,4) and max(row[a+12],row[b+12])>.21:
            return a,b
    pairs=[pair(row) for row in evidence]
    if len(pairs)<4 or sum(bool(p) for p in pairs)<.8*len(pairs):
        return ()
    # Recover a weak partner only when the same pair has been heard clearly.
    known=sorted({p for p in pairs if p})
    def recover(row):
        candidates=[(a,b) for a,b in known if min(row[a],row[b])>.12]
        return max(candidates,key=lambda k:row[k[0]]+row[k[1]],default=None)
    return tuple(p or recover(row) for p,row in zip(pairs,evidence))


def analyze(audio, sr, task=None):
    x = np.asarray(audio, dtype=np.float32)
    if x.ndim == 2:
        x = sketching.mono_input(x)
    if x.ndim != 1 or not 4000 <= sr <= 384000 or len(x)<sr*.22:
        raise ValueError("Choose a longer instrument recording.")
    x = np.nan_to_num(x[:MAX_SECONDS*sr])
    y = audio_io.resample(x, sr, RATE).ravel()
    y = signal.sosfilt(signal.butter(2,52,fs=RATE,btype="highpass",output="sos"),y).astype("f")
    y /= max(float(np.max(np.abs(y))), .0005)
    starts, levels = _attacks(y)
    observations = []
    for i, (a,b) in enumerate(zip(starts, [*starts[1:],len(y)])):
        if task is not None and task.cancelled:
            raise InterruptedError
        result = _peaks(y,a,b)
        if result is not None:
            observations.append((a,levels[i],*result))
    if not observations:
        raise ValueError("No pitched notes found. Try a closer, clearer instrument recording.")
    # Estimate tuning from all detected peaks, including the held strings.
    tune = np.angle(sum(np.sum(w*np.exp(2j*np.pi*m)) for _,_,m,w in observations))/(2*np.pi)
    evidence = np.zeros((len(observations),128))
    for i, (_,_,m,w) in enumerate(observations):
        np.maximum.at(evidence[i], np.rint(m-tune).astype(int), w)
    # Prefer a fundamental over a louder octave. Penalize a ringing drone
    # present in nearly every attack if there is a strong moving inner voice.
    scores = evidence.copy()
    for k, weight in ((12,.35),(19,.25),(24,.16),(28,.10)):
        scores[:, :-k] += weight*evidence[:,k:]
        scores[:, k:] *= 1.-.64*np.minimum(1.,evidence[:,:-k]*3)
    scores *= np.minimum(1.,evidence*5)
    common = np.mean(evidence>.18,axis=0)
    chroma = evidence[:,36:84].reshape(-1,4,12).max(axis=1)
    drone = np.mean(chroma>.2,axis=0)
    if len(observations)>=5:
        # Look for motion between the strings of a chord, including when
        # an open string dominates multiple octaves of the spectrum.
        moving = np.max(chroma[:,drone<.8],axis=1,initial=0)
        if (np.median((chroma>.2).sum(axis=1)) >= 3 or
                (np.max(drone)>.93 and np.median(moving)>.6)):
            scores *= 1.-.87*np.clip((drone[np.arange(128)%12]-.78)/.17,0,1)
            scores *= 1.-.42*np.clip((common-.72)/.21,0,1)
            scores[:,76:] *= .48
            # Strings often ring louder at the octave than at the fundamental.
            scores[:,48:76] += .55*evidence[:,48:76]*(1.-drone[np.arange(48,76)%12]**4)
    scores[:,:30] = scores[:,90:] = 0
    # Follow one voice across adjacent attacks. A new unambiguous pitch
    # always wins, even on a leap or after a rest.
    pitch = np.argmax(scores, axis=1)
    if len(scores)>1:
        candidates = np.argsort(scores, axis=1)[:,-7:]
        paths = np.zeros_like(candidates)
        best = scores[0,candidates[0]]
        for i in range(1,len(scores)):
            jump = np.abs(candidates[i,:,None]-candidates[i-1,None,:])
            transition = np.minimum(.71,.057*jump)
            if observations[i][0]-observations[i-1][0] > RATE:
                transition *= .55
            cost = best[None,:]-transition
            paths[i] = cost.argmax(axis=1)
            local = scores[i,candidates[i]]
            best = cost.max(axis=1)+np.where(local>0,local,-2.)
        j = best.argmax()
        for i in reversed(range(len(scores))):
            pitch[i] = candidates[i,j]
            j = paths[i,j]
    selected = np.where(scores.max(axis=1)>.065)[0]
    if not len(selected):
        raise ValueError("No clear instrument notes. Try a recording with less background noise.")
    # Ignore very quiet handling noises around a take. A release can also
    # create a spectral peak without another pick or key press.
    rms = [np.std(y[a:a+round(.14*RATE)]) for a,*_ in observations]
    floor = .065*np.percentile(rms,80)
    kept = []
    for i in selected:
        a = observations[i][0]
        if rms[i]<floor:
            continue
        if kept and a-observations[kept[-1]][0]<.205*RATE:
            prior = kept[-1]
            same = evidence[prior]@evidence[i] > .87*np.linalg.norm(evidence[prior])*np.linalg.norm(evidence[i])
            before = np.std(y[max(0,a-900):a])
            after = np.std(y[a+500:a+1550])
            if same and after<.92*before:
                continue
        kept.append(i)
    selected = np.asarray(kept or selected, dtype=int)
    times = np.array([observations[i][0] for i in selected])/RATE
    # Discard isolated low handling noise after the player stops.
    if len(times)>5:
        gap = np.flatnonzero(np.diff(times)>max(1.8,4*np.median(np.diff(times))))
        if gap.size and gap[-1]>=len(times)-5:
            cut = gap[-1]+1
            if np.max(pitch[selected[cut:]]) < np.median(pitch[selected[:cut]])-17:
                times,selected = times[:cut],selected[:cut]
    power = np.array([observations[i][1] for i in selected])
    pairs = _paired_tones(evidence[selected])
    for j,pair in enumerate(pairs):
        if pair:
            pitch[selected[j]] = pair[0]
    peak = max(.001,np.percentile(power,92))
    bpm = _clock(times)
    events = []
    for j, i in enumerate(selected):
        start = times[j]
        stop = times[j+1] if j+1<len(times) else len(y)/RATE
        # Keep rests. End the note once the level has fallen for several frames.
        z = y[round(start*RATE):round(stop*RATE)]
        energy = np.mean(z[:len(z)//441*441].reshape(-1,441)**2, axis=1)
        tail = np.flatnonzero(energy>max(1.e-6,.006*max(energy,default=0)))
        if tail.size:
            stop = min(stop,start+(tail[-1]+2)*.02)
        events.append((float(start), float(stop-start), int(pitch[i]),
                       int(round(50+61*min(1.,power[j]/peak)))))
    return Take(y,tuple(events),evidence[selected],bpm,float(tune),pairs)


def _fit_grid(times, tempo):
    # Find the local beat near the global estimate. Prefer the eighth note
    # when a strum lands a little ahead of it.
    bpms = np.linspace(tempo*.948,tempo*1.052,81)
    pos = bpms[:,None]*times/15
    grid = np.rint(pos)
    error = np.mean(np.abs(pos-grid)+.18*(grid%2!=0),axis=1)
    error += .34*np.abs(bpms/tempo-1.)
    j = np.argmin(error)
    return float(bpms[j]), float(error[j])


def starts(take, bars):
    """Return the most stable phrase and alternative entrance indices."""
    times = np.array([t for t,*_ in take.events])
    duration = bars*240/take.tempo
    locations = [0]
    # Follow long performances in short sections. Use nearby actual attacks
    # for the choices, never a cut in the middle of a strum.
    unit = 60/take.tempo
    gaps = np.diff(times,append=times[-1])
    for target in np.arange(times[0]+8*unit, times[-1], 8*unit):
        distance = abs(times-target)/unit
        # Prefer the beginning of a repeated long-short pattern over a pickup.
        i = int(np.argmin(distance-.42*np.minimum(2.,gaps/unit)
                          -.32*np.minimum(2.,np.roll(gaps,-1)/unit)))
        if i > locations[-1] and times[i]-times[locations[-1]] > .5:
            locations.append(i)
    def cost(i):
        offsets = times[i:]-times[i]
        block = offsets[offsets<duration-.07]
        _, err = _fit_grid(block, take.tempo)
        remaining = times[-1]+take.events[-1][1]-times[i]
        density = len(block)/bars
        return (err + max(0.,1.-remaining/duration)*2 + .08/max(.25,density)
                + 1.5*max(0., .92-block[-1]/duration)
                - .026*min(3.,gaps[i:i+2].sum()/unit))
    return min(locations,key=cost),locations


def _pick_start(audio, t, duration):
    """Locate a clear transient inside the spectrum frame used for pitch."""
    first = round(t*RATE)
    width = round(.001*RATE)
    block = audio[first:first+round(min(.055, duration)*RATE)]
    frames = len(block)//width
    if frames < 12:
        return first
    peaks = np.max(np.abs(block[:frames*width].reshape(frames, width)), axis=1)
    peak = peaks.max()
    # A pitch window can start 30 ms before the actual pick. Move past
    # quiet lead-in only on a sharp rise, retaining the player's attack
    # and six milliseconds for the short de-click fade in render().
    edge = int(np.argmax(peaks > .20*peak))
    if (5 <= edge <= 42 and peaks[:edge-4].max() < .13*peak
            and peaks[edge:edge+7].max() > .5*peak):
        return first + max(0, edge-6)*width
    # Preserve the existing overlap on ringing strings and gradual attacks.
    return round((t+(.009 if t > .02 else 0.))*RATE)


def _pack(take, indices, melody, bars):
    # Only store the requested passage. No filename, other takes or absolute
    # timestamps enter a saved beat. Notes-only is the default.
    # Adjacent slices share the same cut even when the pick was refined.
    edges = {}
    for i in indices:
        t, duration, *_ = take.events[i]
        edges[round(t*RATE)] = _pick_start(take.audio, t, duration)

    def onset(t):
        return edges.get(round(t*RATE), round((t+(.009 if t>.02 else 0.))*RATE))

    start = onset(take.events[indices[0]][0])
    stops = []
    rows = []
    for i,(step,d,p,v) in zip(indices,melody):
        t,duration,*_ = take.events[i]
        left = max(0, onset(t)-start)
        end = min(len(take.audio)-start,onset(t+duration)-start,
                  left+round(4*RATE))
        stops.append(end)
        rows.append([step, int(left), int(end),p,v])
    buffer = io.BytesIO()
    sf.write(buffer,take.audio[start:start+max(stops)],RATE,format="FLAC",subtype="PCM_16")
    return dict(audio=base64.b64encode(buffer.getvalue()).decode("ascii"),
                slices=rows, bars=bars, tuning=round(take.tuning,4), enabled=True)


def suggest(take, indices):
    """Conservative timbre hint from independent string pitches and note decay."""
    pitches = [take.events[i][2] for i in indices]
    if len(pitches)<3 or not 40 <= np.median(pitches) <= 82:
        return "band"
    # A ringing open string plus a changing fretted note is a stronger
    # hint than spectral brightness, which varies with phone placement.
    frames = take.evidence[indices,36:84].reshape(-1,4,12).max(axis=1)
    persistent = (frames>.24).mean(axis=0)
    drone = int(persistent.argmax())
    moving = len({m%12 for m in pitches})>1
    if (moving and persistent[drone]>.8 and
            np.mean([m%12!=drone for m in pitches])>.5 and
            np.median((frames>.21).sum(axis=1))>=2):
        return "live:steelgtr"
    ratios = []
    for i in indices:
        start,d,*_ = take.events[i]
        if d<.26:
            continue
        a = round(start*RATE)
        x = take.audio[a:a+round(.24*RATE)]
        ratios.append(np.std(x[round(.18*RATE):])/max(.001,np.std(x[round(.04*RATE):round(.1*RATE)])))
    if len(ratios)>=3 and np.median(ratios)<.69:
        return "live:nylon" if np.median((frames>.2).sum(axis=1))<3 else "live:piano"
    return "band"


def build(take, *, index=None, bpm=None, bars=0, keep=False, played=(), rhythm_bars=0,
          source_bpm=None, player="auto", clean=True):
    """Snap at source speed, then let the artist set any playback tempo."""
    if not bars:
        seconds = take.events[-1][0]-take.events[0][0]
        bars = sketching._size(round(seconds*take.tempo/15)+1)
    if bars not in (1,2,4,8) or not 0 <= (index or 0) < len(take.events):
        raise ValueError("Choose a start and a phrase of 1, 2, 4 or 8 bars.")
    if index is None:
        index = starts(take,bars)[0]
    zero = take.events[index][0]
    times = np.array([t-zero for t,*_ in take.events[index:]])
    rate = source_bpm or _fit_grid(times[times < bars*240/take.tempo],take.tempo)[0]
    target = round(bpm or rate)
    if not 40 <= target <= 220 or not 40 <= rate <= 220:
        raise ValueError("Choose 40–220 BPM.")
    positions = {}
    # Use local residuals for flowing takes. A slow tempo change should
    # not shift every following backbeat by a whole subdivision.
    residual = 0.
    if len(times)>3:
        intervals = np.diff(times[times < bars*240/rate])*rate/15
        eighths = len(intervals) and np.mean(abs(intervals/2-np.rint(intervals/2))<.21)>.72
    else:
        eighths = False
    for j,t in enumerate(times):
        exact = float(t*rate/15) - residual
        pos = round(exact)
        if eighths and abs(exact-2*round(exact/2)) < .81:
            pos = 2*round(exact/2)
        if source_bpm is None:
            residual += .43*(exact-pos)
        if pos >= 16*bars:
            break
        i = index+j
        if pos not in positions or take.events[i][3] > take.events[positions[pos]][3]:
            positions[pos] = i
    steps = list(positions)
    melody = []
    for j,(s,i) in enumerate(positions.items()):
        t,d,m,v = take.events[i]
        available = (steps[j+1] if j+1<len(steps) else 16*bars)-s
        duration = min(available,max(1,round(d*rate/15)))
        # Preserve the onset, even for notes which ring into another bar.
        melody.append((int(s),round(duration-.08,3),m,v))
    hits = sketching.snap(target, played=played,rhythm_bars=rhythm_bars) if played else None
    record = _pack(take,list(positions.values()),melody,bars) if keep else None
    if record and clean:
        record["cleanup"] = 1
    doubles = tuple((step,take.thirds[i][1]) for step,i in positions.items()
                    if take.thirds and take.thirds[i])
    # Energy below the melody helps distinguish tonics from passing notes.
    e = take.evidence[list(positions.values())]
    chroma = e[:,36:84].reshape(-1,4,12)
    support = chroma.max(axis=1) + .65*chroma[:,:2].max(axis=1)
    if keep:
        player = ""
    elif player=="auto":
        player = suggest(take,list(positions.values()))
    return sketching.Sketch(target,tuple(melody),hits.hits if hits else (),bars,
        hits.rhythm_bars if hits else 1, tuple(map(tuple,support.tolist())),record,
        round(rate,2),round(zero,3),player,doubles)


def harmony(sketch, root, scale):
    """Use the recorded chord tones and moving line in the key and chord choices."""
    support = np.asarray(sketch.support)
    weight = np.array([min(6.,d)*v for _,d,m,v in sketch.melody])
    energy = np.average(support,axis=0,weights=weight)
    upper = dict(sketch.doubles)
    if root is None or not scale:
        def cost(pair):
            k,mode = pair
            notes = theory.scale_notes(k,mode)
            fit = 1.9*energy[notes].sum()+energy[notes[:5:2]].sum()+1.55*energy[k]
            for (t,_,m,_),w in zip(sketch.melody,weight/weight.sum()):
                fit += w*(2.8*(m%12 in notes)+.34*(m%12==k))
                if t in upper:
                    fit -= 9*w*((upper[t]%12 not in notes)+(m%12 not in notes))
            return -fit
        root,scale = min(((k,mode) for k in (range(12) if root is None else [root])
                          for mode in ([scale] if scale else ["minor","major"])),key=cost)
    notes = theory.scale_notes(root,scale)
    progression = []
    for bar in range(max(4,sketch.phrase_bars)):
        mask = np.array([s//16==bar%sketch.phrase_bars for s,*_ in sketch.melody])
        if not mask.any():
            progression.append(progression[-1] if progression else 0)
            continue
        local = np.average(support[mask],axis=0,weights=weight[mask])
        def score(degree):
            pcs = [m%12 for m in theory.chord(root,scale,degree)]
            value = local[pcs].sum()+.13*local[pcs[0]]+.12*(degree==0)
            for j in np.flatnonzero(mask):
                m = sketch.melody[j][2]%12
                value += weight[j]/weight[mask].sum()*(1.15*(m in pcs)+.30*(m==pcs[0]))
                t = sketch.melody[j][0]
                if t in upper:
                    value += weight[j]/weight[mask].sum()*1.6*(upper[t]%12 in pcs)
            return value
        options = [i for i in range(len(notes)) if (notes[(i+4)%len(notes)]-notes[i])%12==7]
        progression.append(max(options or [0],key=score))
    return root,scale,progression


def replies(plan):
    """Quote the player's accents where a sustained hook leaves no written rests.

    Verses mute the first two bars of each four-bar call. The arranger also
    checks these answers against the lead, so the full hook stays clear.
    """
    from . import phrases
    result = []
    rng = theory.new_rng(plan["seed"]+31)
    register = rng.randint(68,74)
    for bar,pcs in enumerate(phrases.harmony(plan["chords"],plan["loop_bars"])):
        if bar%4 >= 2 or not pcs:
            continue
        base = 16*bar
        notes = [(t-base,m,v) for t,d,m,v in plan["melody"] if base<=t<base+16]
        if not notes:
            continue
        # Leave space at the top of the vocal line. Echo two pick accents,
        # then resolve to the closest chord tone in the following bar.
        accents = [(t,m,v) for t,m,v in notes if 4<=t<=13]
        if not accents:
            accents = [(8,*notes[0][1:])]
        turn = -1 if (bar//4+plan["seed"])%2 else 1
        for j,(t,m,v) in enumerate(accents[:2]):
            target = register+turn*((0,4) if bar%2==0 else (4,-2))[j]
            pitch = phrases.nearest(target+m-notes[0][1], pcs)
            stop = accents[1][0] if not j and len(accents)>1 else 15.5
            result.append((base+t,min(stop-t-.1,4.8 if not j else 3.6),pitch,round(v*.78)))
    return result


def _sustain(x, count):
    """Protect the pick attack. Lengthen the ringing part with aligned, overlapping grains."""
    if len(x)>=count:
        return x[:count].copy()
    width = min(round(.055*RATE),len(x)//4)
    if width<80:
        return np.pad(x,(0,count-len(x)))
    # Choose a phase-aligned repeat within the sustain, not the pick attack.
    end = len(x)-width
    start = max(int(.40*len(x)),end-round(.26*RATE))
    last = end-max(width,round(.042*RATE))
    if last<=start:
        return np.pad(x,(0,count-len(x)))
    region = x[start:last+width]
    corr = signal.correlate(region,x[end:],mode="valid",method="fft")
    squares = np.r_[0.,np.cumsum(region.astype(float)**2)]
    corr /= np.sqrt(np.maximum(1.e-9,squares[width:]-squares[:-width]))
    anchor = start+int(np.argmax(corr))
    length = end-anchor
    fade = np.linspace(0.,1.,width,dtype=np.float32)
    loop = x[anchor:end].copy()
    loop[:width] = (1.-fade)*x[end:]+fade*loop[:width]
    extension = np.resize(loop,count-end)
    extension *= np.exp(-np.arange(len(extension))/(.61*RATE))
    return np.concatenate([x[:end],extension])


def _polish(y):
    """Reduce low handling rumble, brittle highs and hiss between attacks."""
    high = signal.butter(2,65,fs=RATE,btype="highpass",output="sos")
    tone = signal.sosfilt(high,y)
    smooth = signal.sosfilt(signal.butter(1,5700,fs=RATE,output="sos"),tone)
    tone = .38*tone+.62*smooth
    envelope = np.sqrt(np.maximum(0.,ndimage.uniform_filter1d(tone*tone,round(.036*RATE))))
    threshold = max(1.e-6,np.percentile(envelope,92)*.035)
    gain = .20+.80*np.clip(envelope/threshold,0,1)
    return (tone*gain).astype("f")


def _unpack(clip):
    if clip.get("bars") not in (1,2,4,8) or len(clip["audio"])>6000000:
        raise ValueError("Invalid instrument clip.")
    raw = base64.b64decode(clip["audio"],validate=True)
    with sf.SoundFile(io.BytesIO(raw)) as f:
        if (f.format!="FLAC" or f.channels!=1 or f.samplerate!=RATE or
                not 1<=f.frames<=MAX_SECONDS*RATE):
            raise ValueError("Invalid instrument audio.")
        y = f.read(dtype="float32")
    if clip.get("cleanup"):
        y = _polish(y)
    slices = {}
    for step,a,b,m,v in clip["slices"]:
        if not (0<=a<b<=len(y) and 0<=m<=127 and 0<v<=127 and 0<=step<16*clip["bars"]):
            raise ValueError("Invalid instrument slice.")
        slices[step] = (y[a:b],m,v)
    if not slices:
        raise ValueError("Missing instrument slices.")
    if clip.get("cleanup"):
        # Compress differences between strokes, without lifting near-silence
        # or removing the dynamics of the note's own attack and decay.
        levels = [float(np.std(x[:round(.20*RATE)])) for x,_,_ in slices.values()]
        median = max(.0001,float(np.median(levels)))
        for key,rms in zip(slices,levels):
            x,m,v=slices[key]
            level = np.clip((median/max(.0001,rms))**.62,.69,1.72)
            slices[key] = (np.tanh(x*np.float32(level)),m,v)
    return slices


def render(clip, notes, step, seconds, sr, swing=0., sections=(), *, window=None):
    """Map recorded attacks on the full score, optionally printing a window in steps."""
    from .drums import apply_swing
    slices = _unpack(clip)
    size = clip["bars"]*16
    # Each section restarts the written phrase, even after a short intro.
    bars = [i+(4 if role=="Loop B" else 0) for role,n,*_ in sections for i in range(n)]
    y = np.zeros(int((seconds+2.5)*sr),np.float32)
    cache = {}
    origin = round(window[0]*step*sr) if window is not None else 0
    for t,d,m,v,*_ in notes:
        if window is not None and t >= window[1]:
            continue
        # Round both ends on the original clock before cropping. A slice
        # can still be ringing at the splice, especially after a held key.
        first = round(apply_swing(t,swing)*step*sr)-origin
        last = round(apply_swing(t+d,swing)*step*sr)-origin
        count = min(len(y)-first,last-first+round(.024*sr))
        if first+count <= 0 or count < 4 or first < 0 and window is None:
            continue
        bar, offset = divmod(int(round(t)),16)
        location = (16*(bars[bar] if 0 <= bar < len(bars) else bar)+offset)%size
        if location not in slices:
            location = min(slices,key=lambda k: (abs(m-slices[k][1]),abs(location-k)))
        source,pitch,strength = slices[location]
        key = location,m,count
        if key not in cache:
            ratio = 2**(np.clip(m-pitch-clip.get("tuning",0.),-24.,24.)/12)
            speed = RATE*ratio/sr
            x = _sustain(source, int(np.ceil(count*speed))+1)
            part = np.interp(np.arange(count)*speed,np.arange(len(x)),x).astype(np.float32)
            onset = min(count//3,round(.005*sr))
            release = min(count//3,round(.047*sr))
            part[:onset] *= np.sin(np.linspace(0,np.pi/2,onset))**2
            part[-release:] *= np.cos(np.linspace(0,np.pi/2,release))**2
            # Keep the original dynamic contrasts. Only scale score edits.
            if len(cache)<128:
                cache[key] = part
        else:
            part = cache[key]
        y[max(0, first):first+count] += part[max(0, -first):]*(v/strength)
    return np.column_stack((y,y))
