"""Core DSP building blocks: filters, dynamics, repair, color and space.

All functions take/return float32 arrays shaped (n, ch) unless noted. Pure numpy/scipy;
numba is used automatically for the envelope loops when it is installed.
"""
from __future__ import annotations

import math
import numpy as np
from scipy import signal
from scipy.ndimage import minimum_filter1d, maximum_filter1d, uniform_filter1d
from . import render_dsp

try:
    from numba import njit  # type: ignore
except Exception:  # pragma: no cover
    njit = None

EPS = 1e-12


def jit_loop(function, **options):
    """Compile a DSP loop even when a packaged install cannot use a disk cache."""
    if njit is None:
        return function
    try:
        return njit(cache=True, **options)(function)
    except (OSError, RuntimeError):
        return njit(cache=False, **options)(function)


def db_to_lin(db):
    return np.power(10.0, np.asarray(db) / 20.0)


def lin_to_db(x):
    return 20.0 * np.log10(np.maximum(np.abs(x), EPS))


def as2d(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    return x[:, None] if x.ndim == 1 else x


# --------------------------------------------------------------------------- filters
def _biquad(kind: str, f0: float, sr: int, q: float = 0.707, gain_db: float = 0.0) -> np.ndarray:
    """RBJ cookbook biquad -> sos row."""
    f0 = float(np.clip(f0, 5.0, sr * 0.49))
    A = 10 ** (gain_db / 40.0)
    w0 = 2 * math.pi * f0 / sr
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / (2 * max(q, 1e-3))
    if kind == "lowpass":
        b = [(1 - cw) / 2, 1 - cw, (1 - cw) / 2]; a = [1 + alpha, -2 * cw, 1 - alpha]
    elif kind == "highpass":
        b = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2]; a = [1 + alpha, -2 * cw, 1 - alpha]
    elif kind == "bandpass":
        b = [alpha, 0, -alpha]; a = [1 + alpha, -2 * cw, 1 - alpha]
    elif kind == "notch":
        b = [1, -2 * cw, 1]; a = [1 + alpha, -2 * cw, 1 - alpha]
    elif kind == "peak":
        b = [1 + alpha * A, -2 * cw, 1 - alpha * A]; a = [1 + alpha / A, -2 * cw, 1 - alpha / A]
    elif kind == "lowshelf":
        sa = 2 * math.sqrt(A) * alpha
        b = [A * ((A + 1) - (A - 1) * cw + sa), 2 * A * ((A - 1) - (A + 1) * cw), A * ((A + 1) - (A - 1) * cw - sa)]
        a = [(A + 1) + (A - 1) * cw + sa, -2 * ((A - 1) + (A + 1) * cw), (A + 1) + (A - 1) * cw - sa]
    elif kind == "highshelf":
        sa = 2 * math.sqrt(A) * alpha
        b = [A * ((A + 1) + (A - 1) * cw + sa), -2 * A * ((A - 1) + (A + 1) * cw), A * ((A + 1) + (A - 1) * cw - sa)]
        a = [(A + 1) - (A - 1) * cw + sa, 2 * ((A - 1) - (A + 1) * cw), (A + 1) - (A - 1) * cw - sa]
    else:
        raise ValueError(kind)
    b = np.array(b) / a[0]
    a = np.array(a) / a[0]
    return np.concatenate([b, a])[None, :]


def biquad_sos(kind, f0, sr, q=0.707, gain_db=0.0, order=2):
    """Build SOS, with Butterworth sections for HP/LP orders 1, 4, 6 and 8."""
    if kind in ("highpass", "lowpass") and (order == 1 or order > 2):
        btype = "highpass" if kind == "highpass" else "lowpass"
        return signal.butter(order, float(np.clip(f0, 5, sr * 0.49)), btype=btype, fs=sr, output="sos")
    return _biquad(kind, f0, sr, q, gain_db)


def sosfilt(sos, x):
    x = as2d(x)
    if sos is None or len(sos) == 0:
        return x
    if render_dsp.active.get():
        y = render_dsp.filtered(x, sos)
        if y is not None:
            return y
        if len(x) > _PRINT_FRAMES:
            # SciPy promotes a full stereo track to the biquads' precision.
            # Carry that precision in the filter state and one block only.
            state = np.zeros((len(sos), 2, x.shape[1]), dtype=np.result_type(x, np.asarray(sos)))
            out = np.empty_like(x)
            for start in range(0, len(x), _PRINT_FRAMES):
                block = slice(start, start+_PRINT_FRAMES)
                out[block], state = signal.sosfilt(sos, x[block], axis=0, zi=state)
            return out
    return signal.sosfilt(sos, x, axis=0).astype(np.float32)


def highpass(x, sr, f, order=2):
    return sosfilt(biquad_sos("highpass", f, sr, order=order), x)


def lowpass(x, sr, f, order=2):
    return sosfilt(biquad_sos("lowpass", f, sr, order=order), x)


def eq_sections(bands, sr):
    """Build the active EQ cascade. Flat shelves and bells have no sections."""
    rows = []
    for b in bands:
        if not b.get("enabled", True):
            continue
        t = b["type"]
        if t in ("peak", "lowshelf", "highshelf") and abs(b.get("gain", 0.0)) < 0.01:
            continue
        rows.append(biquad_sos(t, b["freq"], sr, b.get("q", 0.707), b.get("gain", 0.0), b.get("order", 2)))
    return np.vstack(rows) if rows else None


def eq_bands(x, sr, bands):
    return sosfilt(eq_sections(bands, sr), x)


def eq_response(sr, bands, freqs):
    """Magnitude response in dB at freqs (for EQ curve display)."""
    rows = eq_sections(bands, sr)
    if rows is None:
        return np.zeros_like(freqs, dtype=float)
    _, h = signal.sosfreqz(rows, worN=np.asarray(freqs, float), fs=sr)
    return 20 * np.log10(np.maximum(np.abs(h), EPS))


# --------------------------------------------------------------------------- envelopes
def _smooth_py(target, att, rel):
    out = np.empty_like(target)
    g = target[0] if len(target) else 0.0
    for i in range(len(target)):
        t = target[i]
        c = att if t < g else rel  # gain going down (more reduction) = attack
        g = t + c * (g - t)
        out[i] = g
    return out


if njit is not None:  # pragma: no cover
    _smooth = jit_loop(_smooth_py)
else:
    _smooth = _smooth_py


def smooth_gain_db(target_db: np.ndarray, rate: float, attack_s: float, release_s: float) -> np.ndarray:
    """Asymmetric one-pole smoothing of a gain curve in dB (negative = reduction)."""
    att = math.exp(-1.0 / max(attack_s * rate, 1e-6))
    rel = math.exp(-1.0 / max(release_s * rate, 1e-6))
    target = np.ascontiguousarray(target_db, dtype=np.float64)
    if render_dsp.active.get() and not getattr(_smooth, "signatures", None):
        # Offline meters run at 1/32 rate. A few thousand control points
        # cost less than initializing the JIT on a fresh Beat Maker worker.
        return _smooth_py(target, att, rel)
    return _smooth(target, att, rel)


CTRL_BLOCK = 32
_PRINT_FRAMES = CTRL_BLOCK * 4096


def block_level_db(x_mono: np.ndarray, block: int = CTRL_BLOCK, mode: str = "peak") -> np.ndarray:
    n = len(x_mono)
    nb = int(np.ceil(n / block))
    pad = nb * block - n
    m = np.pad(np.abs(x_mono), (0, pad)).reshape(nb, block)
    if mode == "rms":
        lv = np.sqrt(np.mean(m * m, axis=1))
    else:
        lv = m.max(axis=1)
    return lin_to_db(lv)


def _control_chunks(gain_db_ctrl, n, block=CTRL_BLOCK):
    """Interpolate on the global clock, including half blocks at either end."""
    centers = (np.arange(len(gain_db_ctrl)) + 0.5) * block
    for start in range(0, n, _PRINT_FRAMES):
        end = min(n, start+_PRINT_FRAMES)
        yield slice(start, end), np.interp(np.arange(start, end), centers, gain_db_ctrl).astype(np.float32)


def expand_ctrl(gain_db_ctrl: np.ndarray, n: int, block: int = CTRL_BLOCK) -> np.ndarray:
    if render_dsp.active.get() and n > _PRINT_FRAMES:
        result = np.empty(n, dtype=np.float32)
        for region, values in _control_chunks(gain_db_ctrl, n, block):
            result[region] = values
        return result
    centers = (np.arange(len(gain_db_ctrl)) + 0.5) * block
    return np.interp(np.arange(n), centers, gain_db_ctrl).astype(np.float32)


def _detector(x, sidechain=None):
    sc = as2d(x if sidechain is None else sidechain)
    if sc.shape[1] == 2:
        return np.maximum(np.abs(sc[:, 0]), np.abs(sc[:, 1]))
    if sc.shape[1] == 1:
        return np.abs(sc[:, 0])
    return np.max(np.abs(sc), axis=1)


# --------------------------------------------------------------------------- dynamics
def compressor(x, sr, threshold_db=-18.0, ratio=4.0, attack_ms=10.0, release_ms=80.0,
               knee_db=6.0, makeup_db=0.0, auto_makeup=False, mix=1.0, sidechain=None,
               detector="peak", return_gr=False):
    x = as2d(x)
    printing = render_dsp.active.get() and len(x) > _PRINT_FRAMES
    if printing:
        # Bound the scratch space for long beats. Keep one continuous
        # control-rate envelope, even with an external key.
        key = x if sidechain is None else as2d(sidechain)
        lv = np.concatenate([block_level_db(_detector(key[i:i+_PRINT_FRAMES]), mode=detector)
                             for i in range(0, len(key), _PRINT_FRAMES)])
    else:
        lv = block_level_db(_detector(x, sidechain), mode=detector)
    over = lv - threshold_db
    gr = np.zeros_like(lv)
    k = max(knee_db, 0.0)
    if k > 0:
        mid = (over > -k / 2) & (over < k / 2)
        gr[mid] = (1 / ratio - 1) * (over[mid] + k / 2) ** 2 / (2 * k)
    hi = over >= k / 2
    gr[hi] = (1 / ratio - 1) * over[hi]
    rate = sr / CTRL_BLOCK
    gr = smooth_gain_db(gr, rate, attack_ms / 1000.0, release_ms / 1000.0)
    makeup = makeup_db
    if auto_makeup:
        makeup += -threshold_db * (1 - 1 / ratio) * 0.5
    if printing:
        out = np.empty_like(x)
        for region, reduction in _control_chunks(gr, len(x)):
            wet = x[region] * db_to_lin(reduction+makeup)[:, None]
            out[region] = wet if mix == 1. else wet * mix + x[region] * (1-mix)
    else:
        g = db_to_lin(expand_ctrl(gr, len(x)) + makeup)[:, None]
        wet = x * g
        out = (wet * mix + x * (1 - mix)).astype(np.float32)
    if return_gr:
        return out, gr
    return out


def gate_expander(x, sr, threshold_db=-45.0, ratio=4.0, range_db=-40.0, attack_ms=1.0,
                  hold_ms=60.0, release_ms=120.0):
    """Downward expander/gate (ratio >= 20 behaves like a gate)."""
    x = as2d(x)
    lv = block_level_db(_detector(x))
    rate = sr / CTRL_BLOCK
    hold_blocks = max(1, int(hold_ms / 1000 * rate))
    lv_held = maximum_filter1d(lv, size=hold_blocks * 2 + 1)
    under = np.minimum(lv_held - threshold_db, 0.0)
    gr = np.maximum(under * (ratio - 1), range_db)
    # closing the gate (more reduction) uses release; opening uses attack
    gr = smooth_gain_db(gr, rate, release_ms / 1000.0, attack_ms / 1000.0)
    return (x * db_to_lin(expand_ctrl(gr, len(x)))[:, None]).astype(np.float32)


def _limit_curve(need, sr, release_ms):
    full = len(need) // CTRL_BLOCK * CTRL_BLOCK
    blk = need[:full].reshape(-1, CTRL_BLOCK).min(axis=1)
    if full < len(need):
        blk = np.append(blk, need[full:].min())
    gdb = lin_to_db(blk)
    gdb = smooth_gain_db(gdb, sr / CTRL_BLOCK, 0.0001, release_ms / 1000.0)
    return minimum_filter1d(gdb, size=3)


def limiter(x, sr, ceiling_db=-1.0, release_ms=60.0, lookahead_ms=3.0, input_gain_db=0.0):
    x = as2d(x)
    gain, ceil = db_to_lin(input_gain_db), db_to_lin(ceiling_db)
    la = max(1, int(lookahead_ms / 1000 * sr))
    if render_dsp.active.get() and len(x) > _PRINT_FRAMES:
        # Look both ways at every join. Carry the per-frame ceiling through
        # the release pass, without a full double-precision stereo copy.
        need = np.empty(len(x), dtype=np.result_type(x, gain, ceil))
        for start in range(0, len(x), _PRINT_FRAMES):
            end = min(len(x), start+_PRINT_FRAMES)
            first = max(0, start-la)
            peak = _detector(x[first:end+la]) * gain
            limit = np.minimum(1., ceil / np.maximum(peak, EPS))
            need[start:end] = minimum_filter1d(limit, size=2*la+1)[start-first:end-first]
        gdb = _limit_curve(need, sr, release_ms)
        out = np.empty_like(x)
        for region, reduction in _control_chunks(gdb, len(x)):
            g = np.minimum(db_to_lin(reduction), need[region])
            out[region] = np.clip(x[region] * gain * g[:, None], -ceil, ceil)
        return out
    x = x * gain
    peak = np.max(np.abs(x), axis=1)
    need = np.minimum(1.0, ceil / np.maximum(peak, EPS))
    need = minimum_filter1d(need, size=2 * la + 1)
    gdb = _limit_curve(need, sr, release_ms)
    g = db_to_lin(expand_ctrl(gdb, len(x)))
    g = np.minimum(g, need)  # guarantee the ceiling
    out = x * g[:, None]
    return np.clip(out, -ceil, ceil).astype(np.float32)


def deesser(x, sr, freq=6500.0, threshold_db=-28.0, max_reduction_db=8.0, mode="split",
            attack_ms=0.5, release_ms=40.0, listen=False, auto=True, return_gr=False):
    """Split-band de-esser. auto=True sets the threshold from the material itself."""
    x = as2d(x)
    sc_sos = biquad_sos("highpass", freq, sr, order=4)
    high = sosfilt(sc_sos, x)
    lv = block_level_db(np.max(np.abs(high), axis=1))
    full = block_level_db(np.max(np.abs(x), axis=1))
    if auto:
        active = lv[full > np.percentile(full, 40)] if np.any(full > -60) else lv
        thr = float(np.percentile(active, 85)) if len(active) else threshold_db
        thr = thr + (threshold_db + 28.0)  # user threshold acts as an offset in auto mode
    else:
        thr = threshold_db
    # only treat frames where highs dominate (sibilant) vs. normal bright frames
    sib_ratio = lv - full
    over = np.maximum(lv - thr, 0.0) * np.clip((sib_ratio + 12.0) / 8.0, 0.0, 1.0)
    gr = -np.minimum(over, max_reduction_db)
    gr = smooth_gain_db(gr, sr / CTRL_BLOCK, attack_ms / 1000, release_ms / 1000)
    g = db_to_lin(expand_ctrl(gr, len(x)))[:, None]
    if listen:
        y = high * (1 - g)
    elif mode == "wide":
        y = x * g
    else:
        y = (x - high) + high * g
    y = y.astype(np.float32)
    return (y, gr) if return_gr else y


def vocal_rider(x, sr, target_db=-18.0, max_boost_db=6.0, max_cut_db=6.0, speed_ms=150.0,
                gate_db=-50.0):
    """Automatic gain riding: pushes quiet words up and loud words down toward a target."""
    x = as2d(x)
    lv = block_level_db(np.max(np.abs(x), axis=1), mode="rms")
    rate = sr / CTRL_BLOCK
    w = max(1, int(0.05 * rate))
    lv = 10 * np.log10(np.maximum(uniform_filter1d(10 ** (lv / 10), size=w), EPS))
    gain = np.clip(target_db - lv, -max_cut_db, max_boost_db)
    gain[lv < gate_db] = 0.0
    gain = smooth_gain_db(gain, rate, speed_ms / 1000, speed_ms / 1000)
    return (x * db_to_lin(expand_ctrl(gain, len(x)))[:, None]).astype(np.float32)


def multiband_compressor(x, sr, low_xover=200.0, high_xover=4000.0, bands=None):
    """3-band compressor. bands = [dict(threshold_db, ratio, gain_db) * 3]."""
    x = as2d(x)
    bands = bands or [dict(threshold_db=-24, ratio=3, gain_db=0)] * 3
    lp1 = sosfilt(signal.butter(4, low_xover, "lowpass", fs=sr, output="sos"), x)
    rest = x - lp1
    hp2 = sosfilt(signal.butter(4, min(high_xover, .49*sr), "highpass", fs=sr, output="sos"), rest)
    # Both crossover filters have finished with the private remainder.
    rest -= hp2
    out = np.zeros_like(x)
    for part, b in zip((lp1, rest, hp2), bands):
        wet = compressor(part, sr, b["threshold_db"], b["ratio"], b.get("attack_ms", 10),
                         b.get("release_ms", 100))
        gain = db_to_lin(b.get("gain_db", 0.0))
        if render_dsp.active.get() and len(x) > _PRINT_FRAMES and np.ndim(gain) == 0:
            # Preserve the multiply/add precision and order without a
            # full-length double precision temporary for each band.
            for start in range(0, len(x), _PRINT_FRAMES):
                block = slice(start, start+_PRINT_FRAMES)
                out[block] += wet[block] * gain
        else:
            out += wet * gain
        del wet
    return out


# --------------------------------------------------------------------------- repair
def noise_reduction(x, sr, reduction_db=12.0, sensitivity=1.5, profile=None, smoothing=0.5,
                    n_fft=2048, return_profile=False):
    """Spectral gating noise reduction (like Audition's Noise Reduction).

    profile: optional (n_fft//2+1,) magnitude noise print; otherwise learned from the
    quietest 10% of frames.
    """
    x = as2d(x)
    if not len(x):
        return (x, np.zeros(n_fft // 2 + 1)) if return_profile else x
    hop = n_fft // 4
    win = "hann"
    out = np.zeros_like(x)
    floor = db_to_lin(-abs(reduction_db))
    learned = None
    padded = np.pad(x, ((0, max(0, n_fft - len(x))), (0, 0))) if len(x) < n_fft else x
    for c in range(x.shape[1]):
        _, _, Z = signal.stft(padded[:, c], fs=sr, window=win, nperseg=n_fft, noverlap=n_fft - hop,
                              boundary="even", padded=True)
        mag = np.abs(Z)
        if profile is None:
            energy = mag.sum(axis=0)
            if mag.shape[1] > 10:
                idx = energy <= np.percentile(energy, 10)
                prof = np.mean(mag[:, idx], axis=1)
            else:
                prof = np.mean(mag, axis=1)
        else:
            prof = np.asarray(profile)
        learned = prof
        ratio = mag / (prof[:, None] * sensitivity + EPS)
        mask = np.clip((ratio - 1.0) / 1.0, 0.0, 1.0)
        # smooth mask across time & frequency to avoid musical noise
        k_t = max(1, int(1 + smoothing * 6))
        mask = uniform_filter1d(mask, size=k_t, axis=1)
        mask = uniform_filter1d(mask, size=3, axis=0)
        gain = floor + (1 - floor) * mask
        _, y = signal.istft(Z * gain, fs=sr, window=win, nperseg=n_fft, noverlap=n_fft - hop,
                            boundary=True)
        y = y[: len(x)]
        out[: len(y), c] = y
    if return_profile:
        return out.astype(np.float32), learned
    return out.astype(np.float32)


def capture_noise_profile(x, sr, n_fft=2048):
    x = as2d(x).mean(axis=1)
    if len(x) < n_fft:
        x = np.pad(x, (0, n_fft - len(x)))
    _, _, Z = signal.stft(x, fs=sr, nperseg=n_fft, noverlap=n_fft * 3 // 4)
    return np.mean(np.abs(Z), axis=1)


def hum_remover(x, sr, base_hz=60.0, harmonics=6, q=30.0):
    rows = [biquad_sos("notch", base_hz * (k + 1), sr, q=q) for k in range(harmonics)
            if base_hz * (k + 1) < sr / 2.2]
    return sosfilt(np.vstack(rows), x) if rows else as2d(x)


def declick(x, sr, sensitivity=6.0, max_click_ms=2.0):
    """Rebuild brief impulsive regions in their affected channels."""
    from .repair import find_clicks, repair_audio

    return repair_audio(x, find_clicks(x, sr, sensitivity, max_click_ms), "click")


def declip(x, sr, threshold=0.97, max_run_ms=6.0, output_db=-3.0):
    """Rebuild verified flat peaks, then apply the insert's output trim."""
    from .repair import find_clipping, repair_audio

    y = repair_audio(x, find_clipping(x, sr, threshold, max_run_ms), "clip")
    return y * np.float32(db_to_lin(output_db)) if output_db else y


def deplosive(x, sr, freq=150.0, sensitivity_db=10.0, max_reduction_db=12.0):
    """Tames 'p'/'b' pops: ducks the sub band when it bursts relative to the mids."""
    x = as2d(x)
    sos = signal.butter(4, freq, "lowpass", fs=sr, output="sos")
    low = sosfilt(sos, x)
    rest = x - low
    lv_low = block_level_db(np.max(np.abs(low), axis=1), mode="rms")
    lv_mid = block_level_db(np.max(np.abs(rest), axis=1), mode="rms")
    excess = (lv_low - lv_mid) - (-sensitivity_db + 10.0)
    gr = -np.clip(excess, 0.0, max_reduction_db)
    gr = smooth_gain_db(gr, sr / CTRL_BLOCK, 0.001, 0.06)
    g = db_to_lin(expand_ctrl(gr, len(x)))[:, None]
    return (rest + low * g).astype(np.float32)


# --------------------------------------------------------------------------- color
def _oversampled(fn, x, factor=2):
    # Pointwise waveshapers only. Overlap covers both resampling filters' impulse
    # responses and bounds scratch memory on multi-minute stems.
    out = np.empty_like(x, dtype=np.float32)
    block = 131072
    for a in range(0, len(x), block):
        b = min(a + block, len(x))
        start, stop = max(0, a - 32), min(len(x), b + 32)
        up = signal.resample_poly(x[start:stop], factor, 1, axis=0)
        down = signal.resample_poly(fn(up), 1, factor, axis=0)
        out[a:b] = down[a - start:b - start]
    return out


def saturation(x, sr, drive_db=6.0, mode="tape", mix=0.4, tone=0.0, output_db=0.0):
    x = as2d(x)
    d = db_to_lin(drive_db)

    def shaper(s):
        s = s * d
        if mode == "tube":
            y = np.where(s >= 0, np.tanh(s), np.tanh(s * 0.7) / 0.7 * 0.9)
            y = y + 0.05 * s * s * np.sign(s) * 0  # even harmonics come from asymmetry above
        elif mode == "hard":
            y = np.clip(s, -1, 1)
        elif mode == "warm":
            y = s / (1 + np.abs(s))
        else:  # tape
            y = np.tanh(s)
        return y / max(np.tanh(d), 1e-3)

    wet = render_dsp.shaped(x, mode, d, max(np.tanh(d), 1e-3)) if mode in ("tape", "tube") else None
    if wet is None:
        wet = _oversampled(shaper, x)
    if tone:
        wet = eq_bands(wet, sr, [dict(type="highshelf", freq=4000, gain=tone, q=0.7)])
    if render_dsp.active.get() and len(x) > _PRINT_FRAMES:
        gain = db_to_lin(output_db)
        for i in range(0, len(x), _PRINT_FRAMES):
            block = slice(i, i+_PRINT_FRAMES)
            wet[block] = (x[block] * (1 - mix) + wet[block] * mix) * gain
        return wet
    y = x * (1 - mix) + wet * mix
    return (y * db_to_lin(output_db)).astype(np.float32)


def exciter(x, sr, freq=3500.0, drive_db=12.0, amount=0.25):
    x = as2d(x)
    hp = highpass(x, sr, freq, order=4)
    harm = np.tanh(hp * db_to_lin(drive_db)) - hp * 0.0
    harm = highpass(harm, sr, freq, order=2)
    return (x + harm * amount).astype(np.float32)


def bitcrush(x, sr, bits=10, downsample=2, mix=1.0):
    x = as2d(x)
    q = 2 ** (bits - 1)
    y = np.round(x * q) / q
    if downsample > 1:
        y = np.repeat(y[::downsample], downsample, axis=0)[: len(x)]
    return (x * (1 - mix) + y * mix).astype(np.float32)


def telephone(x, sr, low=400.0, high=3400.0, drive_db=6.0):
    y = highpass(lowpass(x, sr, high, order=4), sr, low, order=4)
    return saturation(y, sr, drive_db, "hard", 0.5)


# --------------------------------------------------------------------------- space
import functools as _functools


@_functools.lru_cache(maxsize=32)
def _cached_reverb_ir(sr: int, decay_s: float, predelay_ms: float, damping: float,
                      size: float, width: float, early: float, seed: int):
    rng = np.random.default_rng(seed)
    length = int(sr * min(decay_s * 1.5 + 0.1, 8.0))
    t = np.arange(length) / sr
    ir = np.zeros((length, 2), np.float32)
    # late tail: noise with exponential decay (-60 dB at decay_s)
    env = np.exp(-6.9078 * t / max(decay_s, 0.05))
    fade_in = np.clip(t / (0.02 + 0.06 * size), 0, 1)
    for c in range(2):
        n = rng.standard_normal(length) * env * fade_in
        # frequency-dependent decay: highs die faster
        hi = highpass(n, sr, 3000)[:, 0]
        lo = n - hi
        hi_env = np.exp(-6.9078 * t / max(decay_s * (1.0 - 0.8 * damping), 0.05))
        ir[:, c] = lo + hi * (hi_env / np.maximum(env, EPS))
    # decorrelation / width
    mid = ir.mean(axis=1, keepdims=True)
    ir = mid + (ir - mid) * width
    # early reflections
    taps = rng.uniform(0.005, 0.06 * (0.5 + size), 12)
    for i, tap in enumerate(sorted(taps)):
        k = int(tap * sr)
        if k < length:
            ir[k, i % 2] += early * (0.8 ** i) * (1 if i % 3 else -1)
    pd = int(predelay_ms / 1000 * sr)
    ir = np.vstack([np.zeros((pd, 2), np.float32), ir])
    ir /= np.sqrt(np.sum(ir ** 2) / 2 + EPS)
    out = ir.astype(np.float32)
    out.setflags(write=False)
    return out


def make_reverb_ir(sr, decay_s=1.2, predelay_ms=25.0, damping=0.5, size=0.7, width=1.0,
                   early=0.3, seed=7):
    return _cached_reverb_ir(
        int(sr), round(float(decay_s), 3), round(float(predelay_ms), 2),
        round(float(damping), 3), round(float(size), 3), round(float(width), 3),
        round(float(early), 3), int(seed),
    ).copy()


def reverb(x, sr, decay_s=1.2, predelay_ms=25.0, damping=0.5, size=0.7, width=1.0,
           mix=0.15, low_cut=250.0, high_cut=9000.0, early=0.3, ir=None, wet_only=False, duck=0.0,
           partitioned=False):
    x = as2d(x)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    if ir is None:
        ir = _cached_reverb_ir(
            int(sr), round(float(decay_s), 3), round(float(predelay_ms), 2),
            round(float(damping), 3), round(float(size), 3), round(float(width), 3),
            round(float(early), 3), 7,
        )
    src = highpass(lowpass(x, sr, high_cut), sr, low_cut)
    if partitioned and len(src) >= 262144:
        wet = render_dsp.room(src, ir)
    else:
        wet = np.zeros_like(x)
        for c in range(2):
            wet[:, c] = signal.fftconvolve(src[:, c], ir[:, c])[: len(x)]
    del src
    wet *= 0.25
    duck = float(np.clip(duck, 0.0, 1.0))
    if duck > 0.0 and len(x) > 0:
        det = np.max(np.abs(x), axis=1)
        lv = block_level_db(det, CTRL_BLOCK, "rms")
        over = np.maximum(0.0, lv - (-32.0))
        target_db = -np.minimum(18.0 * duck, over * (0.75 * duck))
        gr_db = smooth_gain_db(target_db, sr / CTRL_BLOCK, 0.012, 0.220)
        wet = wet * db_to_lin(expand_ctrl(gr_db, len(x), CTRL_BLOCK))[:, None]
    return _mix_return(x, wet, mix, 0. if wet_only else 1 - mix * 0.5)


def _mix_return(x, wet, level, direct):
    """Reuse the private wet buffer on multi-minute prints."""
    if render_dsp.active.get() and len(x) > _PRINT_FRAMES and wet.dtype == np.float32:
        for i in range(0, len(x), _PRINT_FRAMES):
            block = slice(i, i+_PRINT_FRAMES)
            wet[block] = x[block]*direct + wet[block]*level if direct else wet[block]*level
        return wet
    if not direct:
        return (wet * level).astype(np.float32)
    return (x * direct + wet * level).astype(np.float32)


def note_to_seconds(bpm: float, division: str) -> float:
    beat = 60.0 / max(bpm, 1.0)
    table = {"1/1": 4, "1/2": 2, "1/2D": 3, "1/4": 1, "1/4D": 1.5, "1/4T": 2 / 3, "1/8": 0.5,
             "1/8D": 0.75, "1/8T": 1 / 3, "1/16": 0.25, "1/16D": 0.375, "1/32": 0.125}
    return beat * table.get(division, 1.0)


def delay(x, sr, time_ms=None, bpm=None, division="1/4", feedback=0.3, mix=0.15,
          ping_pong=True, low_cut=300.0, high_cut=6000.0, repeats=8, wet_only=False, duck=0.0):
    x = as2d(x)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    t = (time_ms / 1000.0) if time_ms else note_to_seconds(bpm or 90, division)
    D = max(1, int(t * sr))
    n = len(x)
    wet = np.zeros_like(x)
    tap = highpass(lowpass(x, sr, high_cut), sr, low_cut)
    g = 1.0
    for k in range(1, repeats + 1):
        off = D * k
        if off >= n or g < 1e-3:
            break
        seg = tap[: n - off]
        if ping_pong:
            ch = (k - 1) % 2
            if seg.shape[1] == 2:
                wet[off:, ch] += ((seg[:,0] + seg[:,1]) * .5) * g
            else:
                wet[off:, ch] += seg.mean(axis=1) * g
        else:
            wet[off:] += seg * g
        del seg
        g *= feedback
        tap = lowpass(tap, sr, high_cut * 0.9) if k < 4 else tap
    del tap
    duck = float(np.clip(duck, 0.0, 1.0))
    if duck > 0.0 and n > 0:
        det = np.max(np.abs(x), axis=1)
        lv = block_level_db(det, CTRL_BLOCK, "rms")
        over = np.maximum(0.0, lv - (-32.0))
        target_db = -np.minimum(18.0 * duck, over * (0.75 * duck))
        gr_db = smooth_gain_db(target_db, sr / CTRL_BLOCK, 0.010, 0.180)
        wet = wet * db_to_lin(expand_ctrl(gr_db, n, CTRL_BLOCK))[:, None]
    return _mix_return(x, wet, mix, 0. if wet_only else 1.)


def _fractional_delay(x1d, delay_samples):
    n = len(x1d)
    idx = np.arange(n) - np.maximum(delay_samples, 0.)
    return np.interp(idx, np.arange(n), x1d, left=0.0, right=0.0).astype(np.float32)


def doubler(x, sr, voices=2, detune_cents=8.0, delay_ms=18.0, spread=0.8, mix=0.5, seed=3):
    """Artificial double-tracking: slightly delayed, detuned, wandering copies panned wide."""
    x = as2d(x)
    mono = x.mean(axis=1)
    n = len(mono)
    rng = np.random.default_rng(seed)
    out = np.zeros((n, 2), np.float32)
    t = np.arange(n) / sr
    for v in range(voices):
        rate = rng.uniform(0.15, 0.4)
        phase = rng.uniform(0, 2 * np.pi)
        # pitch deviation ~ derivative of delay: d(delay)/dt = cents -> ratio
        depth_s = (2 ** (detune_cents / 1200) - 1) / (2 * np.pi * rate)
        base = (delay_ms / 1000) * rng.uniform(0.7, 1.3)
        d = (base + depth_s * np.sin(2 * np.pi * rate * t + phase)) * sr
        cp = _fractional_delay(mono, d)
        pan = spread * (1 if v % 2 == 0 else -1) * (1.0 - 0.3 * (v // 2))
        l = math.cos((pan + 1) * math.pi / 4)
        r = math.sin((pan + 1) * math.pi / 4)
        out[:, 0] += cp * l
        out[:, 1] += cp * r
    out /= max(1, voices) ** 0.5
    dry = x if x.shape[1] == 2 else np.repeat(x, 2, axis=1)
    return (dry + out * mix).astype(np.float32)


def chorus(x, sr, rate_hz=0.8, depth_ms=3.0, delay_ms=12.0, mix=0.3):
    x = as2d(x)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    t = np.arange(len(x)) / sr
    out = x.copy()
    for c, ph in ((0, 0.0), (1, np.pi / 2)):
        d = (delay_ms + depth_ms * np.sin(2 * np.pi * rate_hz * t + ph)) / 1000 * sr
        out[:, c] = x[:, c] * (1 - mix) + _fractional_delay(x[:, c], d) * mix
    return out.astype(np.float32)


def stereo_width(x, width=1.0):
    x = as2d(x)
    if x.shape[1] == 1:
        return x
    if render_dsp.active.get() and len(x) > _PRINT_FRAMES:
        out = np.empty((len(x), 2), dtype=np.float32)
        for start in range(0, len(x), _PRINT_FRAMES):
            block = slice(start, start+_PRINT_FRAMES)
            left, right = x[block, 0], x[block, 1]
            mid, side = (left+right)/2, (left-right)/2*width
            out[block, 0], out[block, 1] = mid+side, mid-side
        return out
    m = (x[:, 0] + x[:, 1]) / 2
    s = (x[:, 0] - x[:, 1]) / 2 * width
    return np.stack([m + s, m - s], axis=1).astype(np.float32)


def pan_gains(pan: float) -> tuple[float, float]:
    """Constant-power pan law (-3 dB centre), pan in [-1, 1]."""
    p = (np.clip(pan, -1, 1) + 1) * math.pi / 4
    return math.cos(p) * math.sqrt(2), math.sin(p) * math.sqrt(2)


# --------------------------------------------------------------------------- general pitch / time
def phase_vocoder_stretch(x1d, rate, n_fft=2048, hop=512):
    """Time-stretch by 'rate' (>1 = faster/shorter) with identity phase locking."""
    f, t, Z = signal.stft(x1d, nperseg=n_fft, noverlap=n_fft - hop, boundary="even")
    n_frames = Z.shape[1]
    steps = np.arange(0, n_frames - 1, rate)
    omega = 2 * np.pi * hop * np.arange(Z.shape[0]) / n_fft
    phase = np.angle(Z[:, 0])
    out = np.zeros((Z.shape[0], len(steps)), complex)
    for i, s in enumerate(steps):
        k = int(s)
        frac = s - k
        a, b = Z[:, k], Z[:, min(k + 1, n_frames - 1)]
        mag = (1 - frac) * np.abs(a) + frac * np.abs(b)
        out[:, i] = mag * np.exp(1j * phase)
        dphi = np.angle(b) - np.angle(a) - omega
        dphi -= 2 * np.pi * np.round(dphi / (2 * np.pi))
        phase = phase + omega + dphi
    _, y = signal.istft(out, nperseg=n_fft, noverlap=n_fft - hop, boundary=True)
    return y.astype(np.float32)


def time_stretch(x, sr, rate):
    x = as2d(x)
    if abs(rate - 1.0) < 1e-4:
        return x
    chans = [phase_vocoder_stretch(x[:, c], rate) for c in range(x.shape[1])]
    n = min(len(c) for c in chans)
    return np.stack([c[:n] for c in chans], axis=1)


def pitch_shift_general(x, sr, semitones):
    """Pitch shift for full mixes/beats (phase vocoder + resample, keeps length)."""
    x = as2d(x)
    if abs(semitones) < 1e-3:
        return x
    ratio = 2 ** (semitones / 12.0)
    st = time_stretch(x, sr, 1.0 / ratio)
    from math import gcd
    up, down = 1000, int(round(1000 * ratio))
    g = gcd(up, down)
    y = signal.resample_poly(st, up // g, down // g, axis=0)
    n = len(x)
    if len(y) < n:
        y = np.vstack([y, np.zeros((n - len(y), y.shape[1]))])
    return y[:n].astype(np.float32)


# --------------------------------------------------------------------------- utility
def normalize_peak(x, target_db=-1.0):
    x = as2d(x)
    pk = float(np.max(np.abs(x))) if x.size else 0.0
    if pk < 1e-9:
        return x
    return (x * (db_to_lin(target_db) / pk)).astype(np.float32)


def remove_dc(x, sr):
    return highpass(x, sr, 10.0)


def apply_fade(x, fade_in=0, fade_out=0, shape="log"):
    x = as2d(x).copy()
    n = len(x)

    def curve(m):
        t = np.linspace(0, 1, m, dtype=np.float32)
        if shape == "linear":
            return t
        if shape == "exp":
            return t ** 2
        if shape == "scurve":
            return 0.5 - 0.5 * np.cos(np.pi * t)
        return np.sqrt(t)  # "log"-ish / equal power

    if fade_in > 0:
        m = min(int(fade_in), n)
        x[:m] *= curve(m)[:, None]
    if fade_out > 0:
        m = min(int(fade_out), n)
        x[n - m:] *= curve(m)[::-1, None]
    return x


# --------------------------------------------------------------------------- v1.1 additions
GRAPHIC_FREQS = [31, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
THIRD_OCTAVE = [25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250,
                1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000]


def graphic_eq(x, sr, freqs, gains, q=1.4):
    bands = [dict(type="peak", freq=f, gain=g, q=q) for f, g in zip(freqs, gains) if f < sr * 0.45 and abs(g) > 0.05]
    return eq_bands(x, sr, bands) if bands else as2d(x)


def band_levels(x, sr, freqs=THIRD_OCTAVE):
    """Average level per 1/3-octave band in dB (for Match EQ)."""
    from scipy import signal as sg
    mono = as2d(x).mean(axis=1)
    n = 8192
    if len(mono) < n:
        mono = np.pad(mono, (0, n - len(mono)))
    f, p = sg.welch(mono, fs=sr, nperseg=n)
    out = []
    for fc in freqs:
        lo, hi = fc / 2 ** (1 / 6), fc * 2 ** (1 / 6)
        m = (f >= lo) & (f < hi)
        out.append(float(10 * np.log10(np.mean(p[m]) + 1e-20)) if np.any(m) else -120.0)
    return np.array(out)


def match_eq_curve(src, ref, sr, max_db=8.0, smooth=1):
    """Gains (dB per 1/3-octave band) that move src's tonal balance toward ref's."""
    a, b = band_levels(src, sr), band_levels(ref, sr)
    diff = (b - b.mean()) - (a - a.mean())
    valid = (a > -100) & (b > -100)
    diff[~valid] = 0
    if smooth:
        k = np.ones(3) / 3
        diff = np.convolve(np.pad(diff, 1, mode="edge"), k, mode="valid")
    return np.clip(diff, -max_db, max_db).round(2).tolist()


def time_varying_allpass(x1d, coeffs):
    """First-order allpass with a per-sample coefficient array (used by the phaser)."""
    y = np.empty_like(x1d)
    xp = yp = 0.0
    for i in range(len(x1d)):
        a = coeffs[i]
        v = -a * x1d[i] + xp + a * yp
        xp, yp = x1d[i], v
        y[i] = v
    return y


if njit is not None:  # pragma: no cover
    time_varying_allpass = jit_loop(time_varying_allpass)


def phaser(x, sr, rate_hz=0.5, depth=0.8, stages=4, fmin=300.0, fmax=3000.0, feedback=0.3, mix=0.5):
    x = as2d(x)
    n = len(x)
    t = np.arange(n) / sr
    out = np.zeros_like(x)
    for c in range(x.shape[1]):
        lfo = 0.5 + 0.5 * np.sin(2 * np.pi * rate_hz * t + c * np.pi / 2)
        fc = fmin * (fmax / fmin) ** (lfo * depth)
        w = np.tan(np.pi * np.minimum(fc, sr * .49) / sr)
        a = ((w - 1) / (w + 1)).astype(np.float64)
        y = x[:, c].astype(np.float64)
        stage_in = y
        for _ in range(int(stages)):
            if njit is not None:
                stage_in = time_varying_allpass(stage_in, a)
            else:  # block-wise coefficient updates with scipy (no per-sample Python loop)
                from scipy import signal as sg
                B = 512
                res = np.empty_like(stage_in)
                zi = np.zeros(1)
                for b0 in range(0, n, B):
                    ab = float(a[b0])
                    seg, zi = sg.lfilter([-ab, 1.0], [1.0, -ab], stage_in[b0:b0 + B], zi=zi)
                    res[b0:b0 + B] = seg
                stage_in = res
        out[:, c] = (y * (1 - mix) + (y * 0.5 + stage_in * 0.5 + feedback * stage_in * 0.25) * mix)
    return out.astype(np.float32)


def flanger(x, sr, rate_hz=0.25, depth_ms=2.0, delay_ms=1.5, feedback=0.4, mix=0.5):
    x = as2d(x)
    t = np.arange(len(x)) / sr
    out = np.zeros_like(x)
    for c in range(x.shape[1]):
        d = (delay_ms + depth_ms * (0.5 + 0.5 * np.sin(2 * np.pi * rate_hz * t + c * 0.5))) / 1000 * sr
        y = _fractional_delay(x[:, c], d)
        if feedback:
            y = y + feedback * _fractional_delay(y, d)
        out[:, c] = x[:, c] * (1 - mix * 0.5) + y * mix * 0.7
    return out.astype(np.float32)


def tremolo(x, sr, rate_hz=4.0, depth=0.8, shape="sine", autopan=False, bpm=None, division=None):
    x = as2d(x)
    if bpm and division:
        rate_hz = 1.0 / note_to_seconds(bpm, division)
    t = np.arange(len(x)) / sr
    ph = 2 * np.pi * rate_hz * t
    if shape == "square":
        lfo = (np.sin(ph) >= 0).astype(np.float32)
        lfo = uniform_filter1d(lfo, size=max(1, int(0.003 * sr)))
    elif shape == "triangle":
        lfo = 2 * np.abs(((rate_hz * t) % 1.0) - 0.5)
    else:
        lfo = 0.5 + 0.5 * np.sin(ph)
    if autopan:
        if x.shape[1] == 1:
            x = np.repeat(x, 2, axis=1)
        pan = (lfo * 2 - 1) * depth
        p = (pan + 1) * np.pi / 4
        return np.stack([x[:, 0] * np.cos(p) * np.sqrt(2), x[:, 1] * np.sin(p) * np.sqrt(2)], axis=1).astype(np.float32)
    g = 1 - depth + depth * lfo
    return (x * g[:, None]).astype(np.float32)


def transient_shaper(x, sr, attack_db=4.0, sustain_db=0.0, speed=1.0):
    x = as2d(x)
    printing = render_dsp.active.get() and len(x) > _PRINT_FRAMES
    if printing:
        blk = np.concatenate([block_level_db(_detector(x[i:i+_PRINT_FRAMES]))
                              for i in range(0, len(x), _PRINT_FRAMES)])
    else:
        blk = block_level_db(_detector(x))
    r = sr / CTRL_BLOCK
    f = smooth_gain_db(blk, r, 0.001 / speed, 0.03 / speed)
    s = smooth_gain_db(blk, r, 0.03 / speed, 0.25 / speed)
    diff = np.clip(f - s, 0, 24) / 24.0           # 0..1 how "transient" this moment is
    gain = diff * attack_db + (1 - diff) * sustain_db * np.clip((blk + 60) / 60, 0, 1)
    if printing:
        out = np.empty_like(x)
        for block, values in _control_chunks(gain, len(x)):
            out[block] = x[block] * db_to_lin(values)[:, None]
        return out
    return (x * db_to_lin(expand_ctrl(gain, len(x)))[:, None]).astype(np.float32)


def dynamic_eq(x, sr, freq=3000.0, q=1.5, threshold_db=-30.0, max_cut_db=6.0, attack_ms=5.0,
               release_ms=80.0, boost=False):
    """Band that only cuts (or boosts) when it gets loud - tames harshness without dulling."""
    x = as2d(x)
    band = sosfilt(biquad_sos("bandpass", freq, sr, q), x)
    lv = block_level_db(np.max(np.abs(band), axis=1), mode="rms")
    over = np.clip(lv - threshold_db, 0, None)
    g = np.minimum(over * 0.6, max_cut_db)
    g = smooth_gain_db(-g, sr / CTRL_BLOCK, attack_ms / 1000, release_ms / 1000)
    g = expand_ctrl(g, len(x))
    if boost:
        g = -g
    # apply as a variable-depth peak filter: blend between dry and a fully cut copy
    full = eq_bands(x, sr, [dict(type="peak", freq=freq, gain=-max_cut_db if not boost else max_cut_db, q=q)])
    depth = np.clip(np.abs(g) / max(max_cut_db, 1e-6), 0, 1)[:, None]
    return (x + (full - x) * depth).astype(np.float32)


def soft_clipper(x, sr, drive_db=3.0, ceiling_db=-0.5, mix=1.0):
    x = as2d(x)
    c = db_to_lin(ceiling_db)
    d = db_to_lin(drive_db)

    def clip(s):
        s = s * d / c
        return np.where(np.abs(s) < 0.5, s, np.sign(s) * (0.5 + 0.5 * np.tanh((np.abs(s) - 0.5) * 2))) * c
    wet = render_dsp.shaped(x, "clip", d, c)
    if wet is None:
        wet = _oversampled(clip, x, 4)
    if render_dsp.active.get() and len(x) > _PRINT_FRAMES:
        for start in range(0, len(x), _PRINT_FRAMES):
            block = slice(start, start+_PRINT_FRAMES)
            wet[block] = x[block]*(1 - mix) + np.clip(wet[block], -c, c)*mix
        return wet
    wet = np.clip(wet, -c, c)
    return (x * (1 - mix) + wet * mix).astype(np.float32)


def bass_enhancer(x, sr, freq=100.0, drive_db=12.0, amount=0.3):
    """808 / sub harmonics: makes low end audible on phones and laptops."""
    x = as2d(x)
    low = lowpass(x, sr, freq, order=4)
    harm = np.tanh(low * db_to_lin(drive_db))
    harm = highpass(lowpass(harm, sr, freq * 6, order=2), sr, freq * 1.5, order=2)
    return (x + harm * amount).astype(np.float32)


def vocal_remover(x, sr, keep_below_hz=150.0, amount=1.0):
    """Centre-channel cancel for beats that still have a vocal (keeps the bass)."""
    x = as2d(x)
    if x.shape[1] < 2:
        return x
    low = lowpass(x, sr, keep_below_hz, order=4)
    hi = x - low
    side = (hi[:, 0] - hi[:, 1]) / 2
    mid = (hi[:, 0] + hi[:, 1]) / 2 * (1 - amount)
    return (low + np.stack([mid + side, mid - side], axis=1)).astype(np.float32)


def tape_stop(x, sr, curve=2.0):
    """Slows the audio to a halt over its length (beat-stop effect)."""
    x = as2d(x)
    n = len(x)
    rate = (1 - np.linspace(0, 1, n)) ** max(curve, 0.1)
    pos = np.cumsum(rate)
    pos = pos - pos[0]
    out = np.stack([np.interp(pos, np.arange(n), x[:, c]) for c in range(x.shape[1])], axis=1)
    return apply_fade(out, 0, int(0.01 * sr)).astype(np.float32)


def tape_start(x, sr, curve=2.0):
    return tape_stop(x[::-1], sr, curve)[::-1].copy()


def stutter(x, sr, bpm, division="1/16", fade_ms=3.0):
    """Repeats the first slice (one note value) across the selection - trap stutter edit."""
    x = as2d(x)
    n = max(64, int(note_to_seconds(bpm, division) * sr))
    if n >= len(x):
        return x
    chunk = apply_fade(x[:n], int(fade_ms / 1000 * sr), int(fade_ms / 1000 * sr), "linear")
    reps = int(np.ceil(len(x) / n))
    return np.tile(chunk, (reps, 1))[: len(x)].astype(np.float32)


def filter_sweep(x, sr, kind="lowpass", f_start=18000.0, f_end=400.0, q=0.9, block=512):
    """Time-varying filter across the selection (classic intro/drop sweep)."""
    from scipy import signal as sg
    x = as2d(x).astype(np.float64)
    n = len(x)
    out = np.zeros_like(x)
    zi = None
    nb = int(np.ceil(n / block))
    for b in range(nb):
        f = f_start * (f_end / f_start) ** (b / max(nb - 1, 1))
        sos = biquad_sos(kind, f, sr, q)
        if zi is None:
            zi = np.zeros((sos.shape[0], 2, x.shape[1]))
        seg = x[b * block:(b + 1) * block]
        y, zi = sg.sosfilt(sos, seg, axis=0, zi=zi)
        out[b * block:(b + 1) * block] = y
    return out.astype(np.float32)


def spectral_attenuate(x, sr, t0, t1, f0, f1, gain_db=-30.0, n_fft=2048, feather=2):
    """Turn down a time x frequency box (Audition-style spectral repair).
    t0/t1 in samples relative to x, f0/f1 in Hz."""
    from scipy import signal as sg
    x = as2d(x)
    first, last = max(0, round(t0)), min(len(x), round(t1))
    f0, f1 = max(0.0, f0), min(sr / 2, f1)
    out = x.copy()
    if first >= last or f0 >= f1 or gain_db == 0 or not np.any(x[first:last]):
        return out
    # Keep the FFT frequency grid but never ask scipy to overlap more samples
    # than a short clip contains. Pad the smallest inputs for a valid window.
    n_fft = max(4, int(n_fft))
    win = min(n_fft, max(4, len(x)))
    overlap = win - max(1, win // 4)
    freq = np.fft.rfftfreq(n_fft, 1 / sr)
    band = ((freq >= f0) & (freq <= f1)).astype(np.float32)
    if not band.any():
        band[np.argmin(abs(freq - (f0 + f1) / 2))] = 1
    if feather:
        band = uniform_filter1d(band, size=feather * 2 + 1)
        band /= band.max()
    gain = 1 + (float(db_to_lin(gain_db)) - 1) * band
    fade = min(round(.003 * sr), (last - first) // 4) if feather else 0
    ramp = np.linspace(0, 1, fade, dtype=np.float32)
    for c in range(x.shape[1]):
        audio = x[:, c] if len(x) >= win else np.pad(x[:, c], (0, win - len(x)))
        _, _, z = sg.stft(audio, fs=sr, nperseg=win, nfft=n_fft, noverlap=overlap, boundary="even")
        z *= gain[:, None]
        _, y = sg.istft(z, fs=sr, nperseg=win, nfft=n_fft, noverlap=overlap, boundary=True)
        # Keep exact sample boundaries, including boxes shorter than one hop.
        delta = y[first:last] - x[first:last, c]
        if fade and first:
            delta[:fade] *= ramp
        if fade and last < len(x):
            delta[-fade:] *= ramp[::-1]
        out[first:last, c] += delta
    return out


def spectrogram_db(x, sr, n_fft=1024, max_frames=2000):
    from scipy import signal as sg
    x = as2d(x)
    n_fft = max(4, int(n_fft))
    if not len(x):
        f = np.fft.rfftfreq(n_fft, 1 / sr)
        return f, np.empty(0), np.empty((len(f), 0), np.float32)
    win = min(n_fft, max(4, len(x)))
    hop = min(win, max(1, win // 4, (len(x) + max_frames - 1) // max_frames))
    if len(x) < win:
        x = np.pad(x, ((0, win - len(x)), (0, 0)))
    # Preserve a sound present on only one channel or out of phase in stereo.
    magnitude = None
    for c in range(x.shape[1]):
        if c and np.array_equal(x[:, 0], x[:, c]):
            continue
        f, t, z = sg.stft(x[:, c], fs=sr, nperseg=win, nfft=n_fft, noverlap=win - hop)
        magnitude = np.abs(z) if magnitude is None else np.maximum(magnitude, np.abs(z))
    return f, t, 20 * np.log10(magnitude + 1e-9)


def correlation(x):
    x = as2d(x)
    if x.shape[1] < 2 or len(x) < 2:
        return 1.0
    l, r = x[:, 0], x[:, 1]
    d = np.sqrt(np.sum(l * l) * np.sum(r * r))
    return float(np.sum(l * r) / d) if d > 1e-12 else 1.0
