"""Listen to an existing beat: tempo, key, swing, where the drums land, the chords, and cut its drum hits out.

The result drives "make a new beat like this one": same feel and sounds, new chords, melody and pattern.
"""
from __future__ import annotations

import hashlib

import numpy as np
from scipy import signal

from .. import analysis
from . import drums as D, reference_clock, reference_shape, session_finish
from . import theory as T

TSR = 22050
HOP = 256
MAX_SECONDS = 480
MAX_BARS = 256


def _mono(x):
    x = np.asarray(x, np.float32)
    return x.mean(axis=1) if x.ndim == 2 else x


def _audio(x, sr):
    """Resample whole seconds with overlap, without a full-rate mono copy."""
    if sr == TSR and x.ndim == 1:
        return _mono(x)
    y = np.empty((len(x)*TSR+sr-1)//sr, np.float32)
    for second in range(0, (len(x)+sr-1)//sr, 12):
        start = max(0, second-1)
        part = _mono(x[start*sr:(second+13)*sr])
        if sr != TSR:
            part = signal.resample_poly(part, TSR, sr)
        region = y[second*TSR:(second+12)*TSR]
        edge = (second-start)*TSR
        region[:] = part[edge:edge+len(region)]
    return y


def _spectra(x, sr, size, hop):
    """Hann windows centered exactly like analysis.beat_stft, in small tiles."""
    n = 1 + (len(x)+hop-1)//hop
    half = size//2
    # scipy frames before striding by hop. Keep even the logical window
    # view below 1 GiB for Pyodide's 32-bit NumPy.
    width = max(1, min(512, (1 << 30)//(size*x.itemsize*hop)))
    for start in range(0, n, width):
        stop = min(start+width, n)
        a, b = start*hop-half, (stop-1)*hop+half
        part = np.pad(x[max(0, a):b], (max(-a, 0), max(b-len(x), 0)))
        f, _, z = signal.stft(part, fs=sr, nperseg=size, noverlap=size-hop,
                              padded=False, boundary=None)
        yield slice(start, stop), f, np.abs(z)


def _energies(m):
    """Store a frame's five measurements, never the full spectrum."""
    frames = 1 + (len(m)+HOP-1)//HOP
    energies = np.empty((5, frames), np.float32)
    for tile, f, s in _spectra(m, TSR, 1024, HOP):
        if tile.start == 0:
            summed = np.zeros(len(f), np.float64)
        summed += s.sum(axis=1, dtype=np.float64)
        for j, (lo, hi) in enumerate(((30, 120), (180, 4000), (7000, 11000))):
            energies[j, tile] = _band_energy(s, f, lo, hi)
        energies[3, tile] = s[(f >= 30) & (f < 120)].mean(axis=0)
        energies[4, tile] = s[(f >= 1500) & (f < 8000)].mean(axis=0)
    return energies, f, summed/frames


def _flux(energy):
    values = np.maximum(np.diff(energy, prepend=energy[:1]), 0)
    return values/(values.max()+1e-9)


def _key_excerpt(m):
    """Include late harmonies without building a second long spectrogram."""
    if len(m) <= 60*TSR:
        return m
    starts = np.linspace(0, len(m)-10*TSR, 6, dtype=int)
    return np.concatenate([m[i:i+10*TSR] for i in starts])


def kit_id(samples, sr):
    """Identify the actual imported hits, without saving audio or a file path."""
    if not samples:
        return None
    digest = hashlib.blake2b(digest_size=16)
    digest.update(f"{sr}:{samples.get('808_midi', '')}".encode())
    for voice in sorted(samples):
        if voice.endswith("_midi"):
            continue
        # Make matching independent of float container, memory layout and
        # sub-LSB differences between decoders.
        hit = np.asarray(samples[voice], dtype=np.float32)
        pcm = np.rint(np.clip(hit, -1., 1.)*32767).astype("<i2")
        digest.update(f":{voice}:{pcm.size}:".encode())
        digest.update(pcm.tobytes())
    return digest.hexdigest()


def _band_energy(S, f, lo, hi):
    m = (f >= lo) & (f < hi)
    return np.log1p(S[m] * 50).sum(axis=0)


def _band_flux(S, f, lo, hi):
    energy = _band_energy(S, f, lo, hi)
    return _flux(energy), energy


def _peaks(flux, min_gap_s, k=1.4):
    fr = TSR / HOP
    thr = np.convolve(flux, np.ones(int(fr * 0.5)) / int(fr * 0.5), mode="same") * k + 0.06
    idx, _ = signal.find_peaks(flux, height=thr, distance=max(1, int(min_gap_s * fr)))
    return idx / fr


def _grid(times, bpm, offset, n_bars, swing_out=None):
    step = 60.0 / bpm / 4
    counts = np.zeros(16)
    devs = []
    for t in times:
        pos = (t - offset) / step
        s = int(round(pos))
        if s < 0:
            continue
        dev = pos - s
        counts[s % 16] += 1
        if swing_out is not None and s % 2 == 1 and abs(dev) < 0.45:
            devs.append(dev)
        elif swing_out is not None and s % 2 == 0 and 0.15 < dev < 0.5:
            devs.append(dev - 0.0)
    if swing_out is not None:
        swing_out.append(float(np.clip(np.median(devs), 0, 0.5)) if len(devs) > 8 else 0.0)
    return list(np.clip(counts / max(1, n_bars), 0, 1).round(3))


def classify(features):
    """-> (best style, {style: score})."""
    scores = {}
    g = features["grids"]
    for sid, st in D.STYLES.items():
        tg = st["grids"]
        s = 0.0
        for v, w in (("kick", 1.0), ("snare", 1.4), ("hat", 0.6)):
            a = np.array(g.get(v, [0] * 16))
            b = np.array(tg.get(v, [0] * 16))
            if v == "snare":
                a = np.maximum(a, np.array(g.get("clap", [0] * 16)))
                b = np.maximum(b, np.array(tg.get("clap", [0] * 16)))
            s += w * float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
        lo, hi = st["bpm"]
        bpm = features["bpm"]
        s += 1.0 if lo - 3 <= bpm <= hi + 3 else -min(abs(bpm - lo), abs(bpm - hi)) / 20
        s -= abs(features.get("swing", 0) - st["swing"]) * 2
        s += 0.5 if bool(features.get("has808")) == st["has808"] else -0.3
        scores[sid] = round(s, 3)
    best = max(scores, key=scores.get)
    return best, scores


def analyse(x, sr, progress=None, *, kit=True):
    """Return compact measurements and optional original-rate mono kit hits.

    Limit analysis to the first eight minutes. Never infer an ending for
    truncated input. kit=False never cuts or stores source audio.
    """
    rep = progress or (lambda *a: None)
    sr = int(sr)
    if sr < 4000 or sr > 384000 or len(x) < 4*sr:
        raise ValueError("Choose at least four seconds of music with a clear pulse.")
    full = len(x) <= MAX_SECONDS*sr
    x = np.asarray(x[:MAX_SECONDS*sr])
    if x.ndim not in (1, 2) or x.ndim == 2 and not x.shape[1]:
        raise ValueError("Choose a mono or stereo recording.")
    rep("Finding tempo and key…", .05)
    m = _audio(x, sr)
    if not np.isfinite(m).all() or max(m.max(), -m.min()) < .0001:
        raise ValueError("Choose music with a clear pulse.")
    excerpt, rate = (x, sr) if len(x) <= 15*sr else (_key_excerpt(m), TSR)
    tuning = analysis.detect_tuning(excerpt, rate)
    key = analysis.detect_key(excerpt, rate, tuning)
    root, scale = key.root, key.scale
    rep("Finding the drums…", 0.3)
    bands, f, spectrum = _energies(m)
    low_e, mid_e, high_e, thump, noise = bands
    low, mid, high = map(_flux, bands[:3])
    hats = _peaks(high, 0.045, k=1.2)
    fr = TSR / HOP
    dur = len(x)/sr
    clock = reference_clock.estimate(low_e, mid_e, high_e, fr)
    if clock:
        bpm, offset = clock["bpm"], clock["offset"]
    else:
        bpm, _, offset = analysis.detect_tempo(m[:60*TSR], TSR)
        if bpm <= 0:
            raise ValueError("No steady beat found. Try a section with clearer drums.")
    # every low or mid hit, then sort kick vs snare by spectral balance (thump vs bright noise)
    cand = sorted(list(_peaks(low, 0.09)) + list(_peaks(mid, 0.09)))
    merged = []
    for tm in cand:
        if not merged or tm - merged[-1] > 0.03:
            merged.append(tm)
    kicks, snares = [], []
    for tm in merged:
        i = int(tm * fr)
        el = thump[i:i+4].mean()
        eh = noise[i:i+4].mean()
        if el > 6.0 * eh:
            kicks.append(tm)
        elif high[min(len(high) - 1, i)] > 0.08 or eh > el:
            snares.append(tm)
        else:
            kicks.append(tm)
    kicks = np.array(kicks)
    if clock:
        grids, swing = clock["grids"], clock["swing"]
        n_bars, density = clock["n_bars"], clock["hat_density"]
    else:
        # Keep the short recording workflow, including its half-time check.
        if bpm < 100 and len(hats)/max(1, dur) > 5.*bpm/60/2:
            bpm *= 2
        n_bars = max(1, int((dur-offset)/(240./bpm)))
        sw = []
        grids = dict(kick=_grid(kicks, bpm, offset, n_bars), snare=_grid(snares, bpm, offset, n_bars),
                     hat=_grid(hats, bpm, offset, n_bars, sw))
        grids["clap"] = [0.0]*16
        swing = sw[0] if sw else 0.
        density = round(len(hats)/n_bars, 1)
    # 808: low end that keeps ringing after the kick
    rep("Listening to the bass…", 0.55)
    sustain = []
    for k in kicks[:200]:
        i0 = int(k * fr)
        i1, i2 = i0 + int(0.15 * fr), i0 + int(0.4 * fr)
        if i2 < len(low_e):
            sustain.append(low_e[i1:i2].mean() / (low_e[i0:i0 + 3].mean() + 1e-9))
    has808 = bool(sustain) and float(np.median(sustain)) > 0.55
    bass_midi = None
    if has808:
        fm = (f >= 28) & (f <= 110)
        spec = spectrum[fm]
        bass_hz = float(f[fm][int(np.argmax(spec))])
        bass_midi = int(round(69 + 12 * np.log2(max(bass_hz, 20) / 440)))
    rep("Reading the chords…", 0.7)
    shape = observation = None
    returns, performance = [], {}
    if clock and full and n_bars <= MAX_BARS:
        shape = reference_shape.analyse(low_e, mid_e, high_e, fr, clock)
        if shape:
            from . import reference_music
            observation = reference_music.analyse(m, clock, shape, tuning, returns=returns,
                                                performance=performance)
            if observation and observation[2] >= .075:
                root, scale = observation[:2]
    prog = _progression(m, bpm, offset, root, scale)
    cent = float((spectrum*f).sum() / (spectrum.sum()+1e-9))
    tone = "bright" if cent > 2600 else "warm" if cent > 1400 else "dark"
    feats = dict(bpm=round(bpm, 1), offset=round(offset, 4), root=int(root), scale=scale,
                 key_name=analysis.key_name(root, scale), tuning=float(tuning), swing=round(swing, 3),
                 grids=grids, hat_density=density, has808=has808,
                 bass_midi=bass_midi, progression=prog, brightness=round(cent), tone=tone,
                 duration=round(dur, 1), n_bars=n_bars)
    feats["style"], feats["style_scores"] = reference_clock.classify(feats, clock, classify)
    feats["half"] = clock["half"] if clock else D.STYLES[feats["style"]]["hats"] in ("trap", "drill")
    rep("Listening for section changes…", .81)
    if shape:
        feats["shape"] = shape
        feats.update(performance)
        if returns:
            feats["recall"] = returns
        if sr >= 16000:
            from . import reference_detail, reference_dynamics, reference_intro, reference_releases
            if intro := reference_intro.measure(m, clock, shape):
                feats["intro"] = intro
            if gaps := reference_releases.measure(thump, mid_e, noise, fr, clock, len(shape["bars"]), study=feats):
                feats["releases"] = gaps
            if steady := reference_detail.pulse(high_e, fr, clock):
                feats["hat_pulse"] = steady
            from . import director_bass_touch
            if touch := director_bass_touch.measure(thump, fr, clock):
                feats["bass_touch"] = touch
            if groups := reference_detail.measure(high_e, fr, clock):
                feats["hat_groups"] = groups
            if profile := reference_dynamics.measure(m, clock):
                feats["kit_profile"] = profile
        if observation:
            feats.update(music=observation[3], uncertain_key=observation[2] < .075)
    balance = session_finish.reference(m, TSR)
    if balance:
        feats["balance"] = balance
    samples = {}
    if kit:
        rep("Cutting out drum sounds…", .9)
        samples = extract_hits(x, sr, dict(kick=kicks, snare=snares, hat=hats), low_e, fr)
    if kit and has808:
        smp = _extract_808(x, sr, kicks, low_e, fr)
        if smp is not None:
            detected_midi = _detect_808_midi(smp, sr)
            if detected_midi is not None:
                bass_midi = detected_midi
                feats["bass_midi"] = bass_midi
            samples["808"] = smp
            samples["808_midi"] = bass_midi or 36
    feats["kit"] = sorted(k for k in samples if not k.endswith("_midi"))
    if feats["kit"]:
        feats["kit_id"] = kit_id(samples, sr)
    rep("Done", 1.0)
    return feats, samples


def _progression(m, bpm, offset, root, scale):
    """Most common 4-bar chord loop as scale degrees."""
    scale = scale.lower()
    tsr2 = 11025
    y = signal.resample_poly(m, 1, 2)
    f = np.fft.rfftfreq(4096, 1./tsr2)
    t = np.arange(1+(len(y)+1023)//1024)*1024/tsr2
    keep = (f > 70) & (f < 2000)
    pcs = (np.round(12 * np.log2(f[keep] / 440.0)) + 9) % 12
    C = np.zeros((12, len(t)))
    for tile, _, values in _spectra(y, tsr2, 4096, 1024):
        spectrum = values[keep]
        for pc in range(12):
            C[pc, tile] = spectrum[pcs == pc].sum(axis=0)
    bar_s = 240.0 / bpm
    nb = int((t[-1] - offset) / bar_s)
    degs = []
    sc = T.SCALES.get(scale, T.SCALES["minor"])
    for b in range(max(0, nb)):
        sel = (t >= offset + b * bar_s) & (t < offset + (b + 1) * bar_s)
        if not sel.any():
            continue
        v = C[:, sel].mean(axis=1)
        v = v / (v.sum() + 1e-9)
        best, bs = 0, -1
        for d in range(7):
            tri = [(root + sc[(d + k) % 7]) % 12 for k in (0, 2, 4)]
            s = v[tri[0]] * 1.3 + v[tri[1]] + v[tri[2]]
            if s > bs:
                best, bs = d, s
        degs.append(best)
    if len(degs) < 4:
        return [0, 5, 3, 4] if scale == "major" else [0, 5, 6, 4]
    counts = {}
    for i in range(0, len(degs) - 3, 4):
        k = tuple(degs[i:i + 4])
        counts[k] = counts.get(k, 0) + 1
    return list(max(counts, key=counts.get))


def extract_hits(mono, sr, onsets, low_e, fr):
    """Pick the cleanest example of each drum (least overlap with other sounds) and cut it out."""
    out = {}
    spec = dict(kick=(0.42, None, 9000), snare=(0.32, 140, None), hat=(0.09, 4500, None))
    for voice, times in onsets.items():
        if not len(times):
            continue
        length, hp, lp = spec[voice]
        best, bscore = None, -1e9
        for tm in list(times)[:300]:
            i = int((tm - 0.004) * sr)
            j = i + int(length * sr)
            if i < int(0.06 * sr) or j >= len(mono):
                continue
            seg = _mono(mono[i:j])
            pre = _mono(mono[i-int(.05*sr):i])
            clean = -np.log10((np.sqrt((pre ** 2).mean()) + 1e-6) / (np.sqrt((seg ** 2).mean()) + 1e-6))
            tail = seg[len(seg) // 2:]
            decay = -np.log10((np.sqrt((tail ** 2).mean()) + 1e-6) / (np.sqrt((seg[:len(seg) // 4] ** 2).mean()) + 1e-6))
            score = clean + 0.5 * decay
            if score > bscore:
                best, bscore = seg.copy(), score
        if best is None:
            continue
        if hp:
            best = signal.sosfilt(signal.butter(2, min(hp, sr*.45), "high", fs=sr, output="sos"), best)
        if lp:
            best = signal.sosfilt(signal.butter(2, min(lp, sr*.45), "low", fs=sr, output="sos"), best)
        n = len(best)
        fade = np.ones(n)
        fo = int(n * 0.35)
        fade[-fo:] = np.linspace(1, 0, fo) ** 2
        fade[:int(0.001 * sr)] = np.linspace(0, 1, int(0.001 * sr))
        best = (best * fade).astype(np.float32)
        out[voice] = best / (np.abs(best).max() + 1e-9) * 0.9
    # Do NOT alias out["clap"] = out["snare"]: when trap patterns trigger snare + clap on step 8,
    # identical arrays cause +6 dB phase-locked doubling. Leaving "clap" absent lets render_drums
    # layer SIB's synthesized clap cleanly alongside the extracted snare.
    return out


def _detect_808_midi(seg, sr):
    """Estimate the fundamental MIDI note of an extracted 808 one-shot from its sustain body."""
    i0 = min(len(seg) // 4, int(0.045 * sr))
    i1 = min(len(seg), int(0.45 * sr))
    body = np.asarray(seg[i0:i1], np.float64)
    if len(body) < 512 or float(np.abs(body).max()) < 1e-4:
        return None
    body = body * np.hanning(len(body))
    n_fft = max(16384, 1 << int(np.ceil(np.log2(len(body) * 4))))
    spec = np.abs(np.fft.rfft(body, n=n_fft))
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    mask = (freqs >= 26.0) & (freqs <= 118.0)
    idxs = np.flatnonzero(mask)
    if not len(idxs):
        return None
    rel_pk = int(np.argmax(spec[idxs]))
    k = int(idxs[rel_pk])
    # Parabolic interpolation on log-magnitude for sub-bin accuracy
    if 1 <= k < len(spec) - 1:
        a, b, c = np.log(spec[k - 1] + 1e-12), np.log(spec[k] + 1e-12), np.log(spec[k + 1] + 1e-12)
        denom = a - 2.0 * b + c
        delta = 0.5 * (a - c) / denom if abs(denom) > 1e-12 else 0.0
        f_pk = (k + float(np.clip(delta, -0.5, 0.5))) * sr / n_fft
    else:
        f_pk = float(freqs[k])
    if f_pk <= 20.0:
        return None
    return int(round(69 + 12.0 * np.log2(f_pk / 440.0)))


def _extract_808(mono, sr, kicks, low_e, fr):
    best, bs = None, -1
    for k in kicks[:200]:
        i0 = int(k * fr)
        i2 = i0 + int(0.8 * fr)
        if i2 >= len(low_e):
            continue
        s = low_e[i0 + int(0.2 * fr):i2].mean() / (low_e[i0:i0 + 3].mean() + 1e-9)
        if s > bs:
            bs, best = s, k
    if best is None:
        return None
    i = max(0, int((best - 0.003) * sr))
    seg = _mono(mono[i:i + int(1.4 * sr)])
    if len(seg) < sr // 2:
        return None
    # 400 Hz 4th-order lowpass strips chord/snare bleed while preserving 808 upper harmonics
    seg = signal.sosfilt(signal.butter(4, min(400.0, sr * 0.45), "low", fs=sr, output="sos"), seg)
    # Snap start to first positive zero-crossing within 4 ms to prevent onset clicks
    zc_win = min(len(seg) - 1, int(0.004 * sr))
    for z in range(zc_win):
        if seg[z] <= 0.0 < seg[z + 1]:
            seg = seg[z:]
            break
    n = len(seg)
    fi = max(1, int(0.0015 * sr))
    fo = max(1, int(0.3 * n))
    env = np.ones(n, np.float32)
    env[:fi] = np.linspace(0.0, 1.0, fi, dtype=np.float32)
    env[-fo:] = np.linspace(1.0, 0.0, fo, dtype=np.float32)
    seg = seg * env
    return (seg / (np.abs(seg).max() + 1e-9) * 0.9).astype(np.float32)
