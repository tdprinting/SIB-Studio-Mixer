"""Real-time effects: SIB's effects running block by block while audio plays.

Every effect in effects.py processes a whole take at once. The classes here do the same maths a few
hundred samples at a time, carrying their state (filter memories, envelopes, delay lines, reverb tails)
from one block to the next, so a long take played through them sounds the same as the offline render
(the tests check this), and a knob change is heard on the very next block.

Thread model (lock-free): the GUI thread calls ``LiveRack.update`` with the new chain. Each processor
turns its settings into a ready-made config object (filter coefficients, impulse responses...) right
there, and the audio thread swaps it in at the start of its next block. Only the audio thread touches
processing state.

Two modes:
  * "track": playback of recorded tracks. Effects may look ahead (gate hold, limiter) because the
    future audio is known; the rack reports the extra latency and the player reads ahead to match.
  * "input": live microphones (what a singer hears in their headphones). No look-ahead, and two extra
    effects become available: a fast live version of SIB Tune and the pitch shifter.

Effects that need the whole take at once (noise reduction, de-click, breath control, the full SIB Tune,
normalize, mastering, sidechain carving) are not live. On a track they are rendered first ("prefix") and
everything after the last of them runs live (see ``split_chain``).
"""
from __future__ import annotations

from collections import deque
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
import math
from threading import Lock
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy import signal
from scipy import fft as _sfft
from scipy.ndimage import minimum_filter1d, uniform_filter1d

from . import dsp, transport
from .automation import InsertEnvelope, blend_insert
from .effects import (REGISTRY, METERED_INSERTS, eq_bands_from_params, resolve_key, vocal_enhancer_bands,
                      DIVISIONS)  # noqa: F401
from .eq import output_db as eq_output_db
from .analysis import SCALES

try:
    from numba import njit  # type: ignore
except Exception:  # pragma: no cover
    njit = None

CB = dsp.CTRL_BLOCK


# ----------------------------------------------------------------------------- building blocks
def _smooth_from_py(target, att, rel, g):
    out = np.empty_like(target)
    for i in range(len(target)):
        t = target[i]
        c = att if t < g else rel
        g = t + c * (g - t)
        out[i] = g
    return out


_smooth_from = dsp.jit_loop(_smooth_from_py, nogil=True) if njit is not None else _smooth_from_py


class Smooth:
    """dsp.smooth_gain_db with its state kept between blocks."""
    __slots__ = ("g",)

    def __init__(self):
        self.g = None

    def __call__(self, target, rate, attack_s, release_s):
        if not len(target):
            return np.asarray(target, np.float64)
        att = math.exp(-1.0 / max(attack_s * rate, 1e-6))
        rel = math.exp(-1.0 / max(release_s * rate, 1e-6))
        t = np.ascontiguousarray(target, dtype=np.float64)
        if self.g is None:
            self.g = float(t[0])
        out = _smooth_from(t, att, rel, self.g)
        self.g = float(out[-1])
        return out


class Expand:
    """dsp.expand_ctrl across blocks: the first samples of a block blend from the previous block's
    last control value, like the offline version does inside one long array."""
    __slots__ = ("prev",)

    def __init__(self):
        self.prev = None

    def __call__(self, ctrl, n):
        centers = (np.arange(len(ctrl)) + 0.5) * CB
        if self.prev is None:
            xs, ys = centers, ctrl
        else:
            xs = np.concatenate([[-0.5 * CB], centers])
            ys = np.concatenate([[self.prev], ctrl])
        self.prev = float(ctrl[-1])
        return np.interp(np.arange(n), xs, ys).astype(np.float32)


def _filter_sos(coefficients, state, samples):
    """Transposed direct form II, with double-precision state between blocks."""
    out = np.empty(samples.shape, dtype=np.float32)
    for i in range(samples.shape[0]):
        for ch in range(samples.shape[1]):
            value = np.float64(samples[i, ch])
            for section in range(coefficients.shape[0]):
                b0, b1, b2, _, a1, a2 = coefficients[section]
                filtered = b0 * value + state[section, 0, ch]
                state[section, 0, ch] = b1 * value - a1 * filtered + state[section, 1, ch]
                state[section, 1, ch] = b2 * value - a2 * filtered
                value = filtered
            out[i, ch] = value
    return out


_filter_sos_live = dsp.jit_loop(_filter_sos, nogil=True) if njit is not None else None


class SOS:
    """Streaming SOS filter with a reusable state array and a SciPy fallback."""
    __slots__ = ("sos", "zi")

    def __init__(self, sos=None):
        self.sos = None
        self.zi = None
        self.set(sos)

    def set(self, sos):
        if sos is None or len(sos) == 0:
            self.sos, self.zi = None, None
            return
        sos = np.ascontiguousarray(sos, dtype=np.float64)
        if self.sos is None or self.sos.shape != sos.shape:
            self.zi = None
        self.sos = sos

    def reset(self):
        self.zi = None

    def __call__(self, x):
        if self.sos is None:
            return x
        if self.zi is None or self.zi.shape[2] != x.shape[1]:
            self.zi = np.zeros((self.sos.shape[0], 2, x.shape[1]))
        if _filter_sos_live is not None:
            return _filter_sos_live(self.sos, self.zi, np.ascontiguousarray(x))
        y, self.zi = signal.sosfilt(self.sos, x, axis=0, zi=self.zi)
        return y.astype(np.float32)


class DelayLine:
    """Delays audio by a fixed number of samples (keeps dry signals in line with look-ahead paths)."""
    __slots__ = ("L", "buf")

    def __init__(self, L=0):
        self.L = int(L)
        self.buf = None

    def set(self, L):
        if int(L) != self.L:
            self.L = int(L)
            self.buf = None

    def reset(self):
        self.buf = None

    def __call__(self, x):
        if self.L <= 0:
            return x
        if self.buf is None or self.buf.shape[1] != x.shape[1]:
            self.buf = np.zeros((self.L, x.shape[1]), np.float32)
        z = np.concatenate([self.buf, x])
        self.buf = z[len(x):].copy()
        return z[: len(x)]


class History:
    """Rolling window of the most recent samples (for modulated delays: chorus, flanger, doubler)."""
    __slots__ = ("H", "buf")

    def __init__(self, H):
        self.H = int(H)
        self.buf = None

    def push(self, x):
        """-> (window, start offset) where window = [last H samples, x] and x starts at index H."""
        if self.buf is None or self.buf.shape[1:] != x.shape[1:]:
            self.buf = np.zeros((self.H,) + x.shape[1:], np.float32)
        z = np.concatenate([self.buf, x])
        self.buf = z[-self.H:].copy() if len(z) >= self.H else np.concatenate(
            [np.zeros((self.H - len(z),) + x.shape[1:], np.float32), z])
        return z


def _frac_read(window, start, delays):
    """dsp._fractional_delay for one block: window holds history then the block (block at `start`)."""
    n = len(delays)
    # A large modulation depth must not read past the current sample.
    pos = start + np.arange(n) - np.maximum(delays, 0.)
    return np.interp(pos, np.arange(len(window)), window, left=0.0, right=0.0).astype(np.float32)


class _Impulse:
    """Shared, immutable impulse samples. Each convolver owns its stream history."""

    def __init__(self, samples):
        self.samples = dsp.as2d(samples)
        self.samples.setflags(write=False)

    @lru_cache(maxsize=48)
    def partitions(self, block, start, stop):
        ir = self.samples[start:stop]
        count = max(1, (len(ir) + block - 1) // block)
        padded = np.zeros((count, block, ir.shape[1]), np.float32)
        padded.reshape(count * block, ir.shape[1])[:len(ir)] = ir
        nonzero = np.flatnonzero(np.abs(padded).max(axis=(1, 2)) > 1e-9)
        if not len(nonzero):
            nonzero = np.array([0])
        spectra = _sfft.rfft(padded[nonzero], n=2 * block, axis=1)
        dense = len(nonzero) == count
        plan = np.ascontiguousarray(spectra[::-1]) if dense else spectra
        plan.setflags(write=False)
        nonzero.setflags(write=False)
        return count, dense, nonzero, plan


def _partition_width(width, frames):
    if frames % width == 0:
        return width
    common = math.gcd(frames, 512)
    return common if common >= 16 else frames


class PConv:
    """Uniformly partitioned overlap-save convolution: long impulse responses (reverb, echo) with no
    added latency. Empty partitions (the gaps between echoes) are skipped.

    Speed: single-precision FFTs (scipy.fft keeps float32 -> complex64, half the memory traffic of numpy's
    complex128, and still ~100 dB below the signal), and when every partition is used (a reverb tail) the
    spectra history is a doubled ring buffer, so the multiply-add reads one contiguous slice instead of
    gathering a copy of the whole history every block."""

    def __init__(self, B=512):
        self.B = int(B)
        self.ir = None
        self.spectra = None    # dense IR spectra are reversed to pair with the contiguous history slice
        self.idx = None        # their partition numbers
        self.dense = False
        self.span = None
        self.P = 0
        self.fdl = None        # frequency-domain delay line of input spectra, 2P long (doubled ring)
        self.pos = 0
        self.prev = None

    def ensure(self, n):
        """The partition size must divide the block size; re-partition once if the device uses odd blocks."""
        width = _partition_width(self.B, n)
        if width != self.B:
            self.B = width
            self.fdl = None
            if self.ir is not None:
                self.set_ir(self.ir, self.start, self.stop)

    def set_ir(self, ir, start=0, stop=None):
        impulse = ir if isinstance(ir, _Impulse) else _Impulse(ir.copy())
        count, dense, indices, spectra = impulse.partitions(self.B, start, stop)
        if count != self.P or (self.fdl is not None and self.fdl.shape[1] != self.B + 1):
            self.fdl = None
        self.ir, self.start, self.stop = impulse, start, stop
        self.P, self.dense, self.idx, self.spectra = count, dense, indices, spectra
        # Pre-delay often leaves just the first few partitions silent.
        # Keep the original summation order even when the active region
        # starts after block zero (its spectra are in ascending order).
        self.span = None
        if not dense and int(indices[-1]-indices[0])+1 == len(indices):
            self.span = count-int(indices[0]), count-int(indices[-1])-1

    def reset(self):
        if self.fdl is not None:
            self.fdl.fill(0)
            self.prev.fill(0)
        self.pos = 0

    def __call__(self, x):
        B, P = self.B, self.P
        n, ch = x.shape
        if self.fdl is None or self.fdl.shape[2] != ch:
            self.fdl = np.zeros((2 * P, B + 1, ch), np.complex64)
            self.prev = np.zeros((2 * B, ch), np.float32)
            self.pos = 0
        same_ch = ch == self.spectra.shape[2]
        out_ch = max(ch, self.spectra.shape[2])
        out = np.empty((n, out_ch), np.float32)
        for s in range(0, n, B):
            blk = x[s:s + B]
            m = len(blk)
            self.prev[B:B + m] = blk
            if m < B:
                self.prev[B + m:] = 0
            X = _sfft.rfft(self.prev, axis=0)
            self.prev[:B] = self.prev[B:]
            self.pos = pos = (self.pos + 1) % P
            self.fdl[pos] = X
            self.fdl[pos + P] = X
            if self.dense:
                # X(t-j) lives at pos+P-j, so the newest P spectra are fdl[pos+1 : pos+P+1] (oldest first),
                # which pair with H reversed: one contiguous read, no gather
                sel = self.fdl[pos + 1:pos + P + 1]
            elif self.span is not None:
                first, stop = self.span
                sel = self.fdl[pos+first:pos+stop:-1]
            else:
                sel = self.fdl[(pos - self.idx) % P]
            acc = np.einsum("kfc,kfc->fc", sel, self.spectra) if same_ch else (sel * self.spectra).sum(axis=0)
            y = _sfft.irfft(acc, n=2 * B, axis=0)[B:]
            out[s:s + m] = y[:m]
        return out


class TwoStageConv:
    """Zero-latency convolution for long, dense impulse responses (reverb tails), ~5x less work than one
    uniform partitioning.

    head: the first 2*L2 samples of the IR, small B-sample partitions, run every block (no latency).
    tail: the rest, big L2-sample partitions (L2 = 8*B), run once every L2 samples. The tail's contribution
    starts 2*L2 samples after the input that causes it, so a chunk finished now is needed one chunk from
    now: there is time to compute it with no added latency. Output = head + tail, identical (to float
    precision) to convolving with the whole IR."""

    def __init__(self, B=512, factor=8):
        self.B, self.factor = int(B), int(factor)
        self.phase = 0
        self.head = PConv(self.B)
        self.tail = None
        self.ir = None
        self._clear_tail()

    def _clear_tail(self):
        self.tin = None       # input collected for the current tail chunk
        # Start with virtual silence before the input to spread tail FFTs across track blocks.
        self.fill = (self.phase % self.factor) * self.B
        self.fut = None       # future tail output, ring of 3 chunks indexed by absolute sample time
        self.n = self.fill

    @property
    def L2(self):
        return self.B * self.factor

    def ensure(self, n):
        width = _partition_width(self.B, n)
        if width != self.B:
            self.B = width
            if self.ir is not None:
                self.set_ir(self.ir)

    def set_ir(self, ir):
        self.ir = ir if isinstance(ir, _Impulse) else _Impulse(ir.copy())
        h = 2 * self.L2
        self.head.B = self.B
        self.head.set_ir(self.ir, stop=h)
        if len(self.ir.samples) > h:
            if self.tail is None or self.tail.B != self.L2:
                self.tail = PConv(self.L2)
                self._clear_tail()
            self.tail.set_ir(self.ir, start=h)
        else:
            self.tail = None
            self._clear_tail()

    def reset(self):
        self.head.reset()
        if self.tail is not None:
            self.tail.reset()
        self._clear_tail()

    def __call__(self, x):
        y = self.head(x)
        if self.tail is None:
            return y
        n, ch = x.shape
        L2 = self.L2
        out_ch = y.shape[1]
        if self.tin is None or self.tin.shape[1] != ch or self.fut.shape[1] != out_ch:
            self.tin = np.zeros((L2, ch), np.float32)
            self.fut = np.zeros((3 * L2, out_ch), np.float32)
        R3 = 3 * L2
        s = 0
        while s < n:
            m = min(n - s, L2 - self.fill)
            # play the tail output due now, then free that slot of the ring
            i0 = self.n % R3
            idx = (i0 + np.arange(m)) % R3 if i0 + m > R3 else slice(i0, i0 + m)
            y[s:s + m] += self.fut[idx]
            self.fut[idx] = 0.0
            self.tin[self.fill:self.fill + m] = x[s:s + m]
            self.fill += m
            self.n += m
            s += m
            if self.fill == L2:                 # a chunk is complete: its tail output starts one chunk from now
                z = self.tail(self.tin)
                start = (self.n + L2) % R3
                if start + L2 <= R3:
                    self.fut[start:start + L2] += z
                else:
                    k = R3 - start
                    self.fut[start:] += z[:k]
                    self.fut[:L2 - k] += z[k:]
                self.fill = 0
        return y


def _ov_up_k(buf, Hp, n, up):
    """Polyphase upsample: out[i*up + r] = sum_k buf[i + Lp-1 - k] * Hp[k, r] (same as the numpy path)."""
    Lp = Hp.shape[0]
    ch = buf.shape[1]
    out = np.zeros((n * up, ch))
    for i in range(n):
        for k in range(Lp):
            for c in range(ch):
                v = buf[i + Lp - 1 - k, c]
                for r in range(up):
                    out[i * up + r, c] += v * Hp[k, r]
    return out


def _ov_down_k(buf, hd, m_out, up):
    """FIR + decimate: out[j] = sum_l buf[j*up + l] * hd[l]."""
    L = hd.shape[0]
    ch = buf.shape[1]
    out = np.zeros((m_out, ch), np.float32)
    for j in range(m_out):
        for c in range(ch):
            acc = 0.0
            for l in range(L):
                acc += buf[j * up + l, c] * hd[l]
            out[j, c] = acc
    return out


_ov_up = dsp.jit_loop(_ov_up_k, nogil=True) if njit is not None else None
_ov_down = dsp.jit_loop(_ov_down_k, nogil=True) if njit is not None else None


class Oversampler:
    """Streaming version of the resample_poly up/down pair used by saturation and the soft clipper.
    Same Kaiser filters; the output is the offline result delayed by ``latency`` (20) samples."""

    def __init__(self, up):
        self.up = int(up)
        hl = 10 * self.up
        L = 2 * hl + 1
        h = signal.firwin(L, 1.0 / self.up, window=("kaiser", 5.0))
        self.hd = h[::-1].copy()
        Lp = int(math.ceil(L / self.up))
        hp = np.zeros(Lp * self.up)
        hp[:L] = h * self.up
        self.Hpoly = hp.reshape(Lp, self.up)        # Hpoly[k, r] = h_up[k*up + r]
        self.Lp, self.L = Lp, L
        self.latency = 2 * hl // self.up
        self.xh = None
        self.zh = None

    def reset(self):
        self.xh = self.zh = None

    def upsample(self, x):
        n, ch = x.shape
        if self.xh is None or self.xh.shape[1] != ch:
            self.xh = np.zeros((self.Lp - 1, ch))
        buf = np.concatenate([self.xh, x])
        self.xh = buf[n:].copy()
        if _ov_up is not None:                  # compiled loop: ~10x faster than the window/einsum path
            return _ov_up(np.ascontiguousarray(buf, np.float64), self.Hpoly, n, self.up)
        W = sliding_window_view(buf, self.Lp, axis=0)[..., ::-1]     # W[i, c, k] = x[i - k]
        out = np.einsum("ick,kr->irc", W, self.Hpoly)
        return out.reshape(n * self.up, ch)

    def downsample(self, y):
        m, ch = y.shape
        if self.zh is None or self.zh.shape[1] != ch:
            self.zh = np.zeros((self.L - 1, ch))
        buf = np.concatenate([self.zh, y])
        self.zh = buf[m:].copy()
        if _ov_down is not None:
            return _ov_down(np.ascontiguousarray(buf, np.float64), self.hd, (len(buf) - self.L) // self.up + 1, self.up)
        W = sliding_window_view(buf, self.L, axis=0)[:: self.up]       # (m/up, ch, L)
        return (W @ self.hd).astype(np.float32)


def _levels(x, mode="peak"):
    if len(x) % CB:
        return dsp.block_level_db(np.max(np.abs(x), axis=1), mode=mode)
    windows = np.abs(x.reshape(len(x) // CB, CB, x.shape[1]))
    if mode == "rms":
        peaks = windows.max(axis=2)
        return dsp.lin_to_db(np.sqrt(np.mean(peaks * peaks, axis=1)))
    return dsp.lin_to_db(np.max(windows, axis=(1, 2)))


# ----------------------------------------------------------------------------- processor base
class Proc:
    metering = False
    reduction_db = 0.0
    """One live effect. Subclasses implement configure (pure: settings -> config), apply (swap a config
    in, on the audio thread), clear (forget processing state) and run (process one block)."""
    latency = 0
    analysis = False            # True for effects that want prime() (auto thresholds)

    def __init__(self, sr, params, ctx, live_input=False):
        self.sr = int(sr)
        self.live_input = bool(live_input)
        self.n = 0              # samples processed since the track start (LFO phase)
        self.init_state()
        self.apply(self.configure(params, ctx))

    # --- to override
    def init_state(self):
        pass

    def configure(self, p, ctx):
        return dict(p=p)

    def apply(self, c):
        self.__dict__.update(c)

    def clear(self):
        pass

    def run(self, x):
        return x

    # --- framework
    def reset(self, pos=0):
        self.clear()
        self.n = int(pos)

    def process(self, x):
        y = self.run(x)
        self.n += len(x)
        return y

    def prime(self, x):
        pass


def _stereo(y):
    y = dsp.as2d(y)
    return np.repeat(y, 2, axis=1) if y.shape[1] == 1 else y


def _mixd(dry, wet, mix):
    if mix >= 0.999:
        return wet
    return dry * (1 - mix) + wet * mix


# ----------------------------------------------------------------------------- filters (exact)
_rows = dsp.eq_sections


def _graphic(freqs, gains, q, sr):
    return _rows([dict(type="peak", freq=f, gain=g, q=q) for f, g in zip(freqs, gains)
                  if f < sr * 0.45 and abs(g) > 0.05], sr)


SOS_ROWS = {
    "filter": lambda sr, p: dsp.biquad_sos(p["type"], p["freq"], sr, p["q"], 0, int(p["order"])),
    "notch": lambda sr, p: np.vstack([dsp.biquad_sos("notch", f, sr, p["q"]) for f in
                                      [p["f1"]] + ([p["f2"]] if p["f2_on"] else []) + ([p["f3"]] if p["f3_on"] else [])]),
    "hum_remover": lambda sr, p: (np.vstack(r) if (r := [dsp.biquad_sos("notch", float(p["base_hz"]) * (k + 1), sr, q=p["q"])
                                                           for k in range(int(p["harmonics"]))
                                                           if float(p["base_hz"]) * (k + 1) < sr / 2.2]) else None),
    "graphic_eq": lambda sr, p: _graphic(dsp.GRAPHIC_FREQS, [p[f"g{f}"] for f in dsp.GRAPHIC_FREQS], p["q"], sr),
    "match_eq": lambda sr, p: (_graphic(dsp.THIRD_OCTAVE[: len(p.get("curve") or [])],
                                        [c * p["amount"] / 100.0 for c in (p.get("curve") or [])], 4.3, sr)
                               if p.get("curve") else None),
    "tone": lambda sr, p: _rows([dict(type="lowshelf", freq=p["bass_freq"], gain=p["bass_db"], q=0.7),
                                 dict(type="highshelf", freq=p["treble_freq"], gain=p["treble_db"], q=0.7)], sr),
}


class SosFx(Proc):
    kind = "eq"

    def init_state(self):
        self.f = SOS()

    def configure(self, p, ctx):
        return dict(sos=SOS_ROWS[self.kind](self.sr, p))

    def apply(self, c):
        self.f.set(c["sos"])

    def clear(self):
        self.f.reset()

    def run(self, x):
        return self.f(x)


def _sos_class(kind):
    return type(f"Live_{kind}", (SosFx,), {"kind": kind})


class ParametricEQ(Proc):
    def init_state(self):
        self.current = None
        self.previous = None
        self.remaining = 0
        self.ramp = np.linspace(0, 1, max(2, round(self.sr * .015)), dtype=np.float32)[:, None]

    def configure(self, p, ctx):
        trim = np.float32(dsp.db_to_lin(eq_output_db(p)))
        return dict(cascade=SOS(_rows(eq_bands_from_params(p), self.sr)), trim=trim)

    def apply(self, c):
        next_filter, trim = c["cascade"], c["trim"]
        if self.current is not None:
            current_filter, current_trim = self.current
            if trim == current_trim and np.array_equal(next_filter.sos, current_filter.sos):
                return
            self.previous = self.current
            self.remaining = len(self.ramp)
        self.current = next_filter, trim

    @staticmethod
    def _filter(pair, x):
        cascade, trim = pair
        y = cascade(x)
        return y if trim == 1.0 else y * trim

    def clear(self):
        self.current[0].reset()
        self.previous = None
        self.remaining = 0

    def run(self, x):
        y = self._filter(self.current, x)
        if not self.remaining:
            return y
        n = min(len(x), self.remaining)
        offset = len(self.ramp) - self.remaining
        ramp = self.ramp[offset:offset + n]
        before = self._filter(self.previous, x[:n])
        if y is x:
            y = y.copy()
        y[:n] = before * (1 - ramp) + y[:n] * ramp
        self.remaining -= n
        if not self.remaining:
            self.previous = None
        return y


class VocalEnhancer(SosFx):
    def configure(self, p, ctx):
        return dict(sos=_rows(vocal_enhancer_bands(p["mode"]), self.sr), mix=p["amount"] / 100.0)

    def apply(self, c):
        super().apply(c)
        self.mix = c["mix"]

    def run(self, x):
        wet = self.f(x)
        return _mixd(x, wet, self.mix) if self.mix else x


class Gain(Proc):
    def configure(self, p, ctx):
        return dict(g=float(dsp.db_to_lin(p["gain_db"])))

    def run(self, x):
        return x * self.g


class Width(Proc):
    def run(self, x):
        return dsp.stereo_width(x, self.p["width"])


class Identity(Proc):
    pass


class ChannelTools(Proc):
    def init_state(self):
        self.dc = SOS()

    def configure(self, p, ctx):
        return dict(p=p, sos=dsp.biquad_sos("highpass", 10.0, self.sr, order=2))

    def apply(self, c):
        self.p = c["p"]
        self.dc.set(c["sos"])

    def clear(self):
        self.dc.reset()

    def run(self, x):
        p = self.p
        y = self.dc(x) if p["dc"] else x
        if p["invert"]:
            y = -y
        if p["mono"]:
            y = np.repeat(y.mean(axis=1, keepdims=True), 2, axis=1)
        if p["swap"]:
            y = y[:, ::-1]
        return y


class VocalRemover(Proc):
    def init_state(self):
        self.lp = SOS()

    def configure(self, p, ctx):
        return dict(sos=dsp.biquad_sos("lowpass", p["keep_below_hz"], self.sr, order=4), amount=p["amount"] / 100.0)

    def apply(self, c):
        self.lp.set(c["sos"])
        self.amount = c["amount"]

    def clear(self):
        self.lp.reset()

    def run(self, x):
        low = self.lp(x)
        hi = x - low
        side = (hi[:, 0] - hi[:, 1]) / 2
        mid = (hi[:, 0] + hi[:, 1]) / 2 * (1 - self.amount)
        return (low + np.stack([mid + side, mid - side], axis=1)).astype(np.float32)


# ----------------------------------------------------------------------------- dynamics
class CompCore:
    """dsp.compressor, streaming."""

    def __init__(self, sr):
        self.sr = sr
        self.sm, self.ex = Smooth(), Expand()
        self.set()

    def set(self, threshold_db=-18.0, ratio=4.0, attack_ms=10.0, release_ms=80.0, knee_db=6.0, makeup_db=0.0,
            auto_makeup=False, mix=1.0, detector="peak"):
        self.thr, self.ratio, self.att, self.rel = threshold_db, ratio, attack_ms, release_ms
        self.knee, self.mix, self.detector = max(knee_db, 0.0), mix, detector
        self.makeup = makeup_db + (-threshold_db * (1 - 1 / ratio) * 0.5 if auto_makeup else 0.0)

    def clear(self):
        self.sm.g = None
        self.ex.prev = None

    def __call__(self, x, meter=None):
        lv = _levels(x, self.detector)
        over = lv - self.thr
        gr = np.zeros_like(lv)
        k = self.knee
        if k > 0:
            mid = (over > -k / 2) & (over < k / 2)
            gr[mid] = (1 / self.ratio - 1) * (over[mid] + k / 2) ** 2 / (2 * k)
        hi = over >= k / 2
        gr[hi] = (1 / self.ratio - 1) * over[hi]
        gr = self.sm(gr, self.sr / CB, self.att / 1000.0, self.rel / 1000.0)
        if meter is not None:
            meter.reduction_db = max(0.0, -float(gr.min(initial=0.0)))
        g = dsp.db_to_lin(self.ex(gr, len(x)) + self.makeup)[:, None]
        return (x * g * self.mix + x * (1 - self.mix)).astype(np.float32)


class Compressor(Proc):
    def init_state(self):
        self.c = CompCore(self.sr)

    def configure(self, p, ctx):
        return dict(args=(p["threshold_db"], p["ratio"], p["attack_ms"], p["release_ms"], p["knee_db"],
                          p["makeup_db"], p["auto_makeup"], p["mix"] / 100.0, p["detector"]))

    def apply(self, c):
        self.c.set(*c["args"])

    def clear(self):
        self.c.clear()

    def run(self, x):
        return self.c(x, self if self.metering else None)


class Gate(Proc):
    """dsp.gate_expander. On tracks the hold window looks ahead like the offline version (the rack
    reports the latency); on a live mic it only holds after the word, so nothing is delayed."""

    def init_state(self):
        self.sm, self.ex, self.dl = Smooth(), Expand(), DelayLine()
        self.hist = None

    def configure(self, p, ctx):
        rate = self.sr / CB
        h = max(1, int(p["hold_ms"] / 1000 * rate))
        return dict(p=p, h=h, latency=0 if self.live_input else h * CB)

    def apply(self, c):
        if c.get("h") != getattr(self, "h", None):
            self.hist = None
        self.__dict__.update(c)
        self.dl.set(self.latency)

    def clear(self):
        self.sm.g = None
        self.ex.prev = None
        self.dl.reset()
        self.hist = None

    def run(self, x):
        p, h = self.p, self.h
        lv = _levels(x)
        w = (h + 1) if self.live_input else (2 * h + 1)        # window in control blocks
        if self.hist is None:
            self.hist = np.full(w - 1, -240.0)
        z = np.concatenate([self.hist, lv])
        self.hist = z[len(lv):]
        held = sliding_window_view(z, w).max(axis=1)
        under = np.minimum(held - p["threshold_db"], 0.0)
        gr = np.maximum(under * (p["ratio"] - 1), p["range_db"])
        gr = self.sm(gr, self.sr / CB, p["release_ms"] / 1000.0, p["attack_ms"] / 1000.0)
        xd = self.dl(x)
        return (xd * dsp.db_to_lin(self.ex(gr, len(x)))[:, None]).astype(np.float32)


class Limiter(Proc):
    """dsp.limiter with true look-ahead (latency = look-ahead time)."""

    def init_state(self):
        self.sm, self.ex, self.dl = Smooth(), Expand(), DelayLine()
        self.nh = None

    def configure(self, p, ctx):
        la = max(1, int(p["lookahead_ms"] / 1000 * self.sr))
        return dict(gin=float(dsp.db_to_lin(p["input_db"])), ceil=float(dsp.db_to_lin(p["ceiling_db"])),
                    rel=p["release_ms"], la=la, latency=la)

    def apply(self, c):
        if c["la"] != getattr(self, "la", None):
            self.nh = None
        self.__dict__.update(c)
        self.dl.set(self.la)

    def clear(self):
        self.sm.g = None
        self.ex.prev = None
        self.dl.reset()
        self.nh = None

    def run(self, x):
        x = x * self.gin
        n, la = len(x), self.la
        need = np.minimum(1.0, self.ceil / np.maximum(np.max(np.abs(x), axis=1), dsp.EPS))
        if self.nh is None:
            self.nh = np.ones(2 * la)
        z = np.concatenate([self.nh, need])
        self.nh = z[n:]
        need_d = minimum_filter1d(z, size=2 * la + 1)[la:la + n]
        if n % CB:
            need_d = np.pad(need_d, (0, -n % CB), constant_values=1.0)
        blk = need_d.reshape(-1, CB).min(axis=1)
        gdb = self.sm(dsp.lin_to_db(blk), self.sr / CB, 0.0001, self.rel / 1000.0)
        g = np.minimum(dsp.db_to_lin(self.ex(gdb, n)), need_d[:n])
        xd = self.dl(x)
        return np.clip(xd * g[:, None], -self.ceil, self.ceil).astype(np.float32)


class DeEsser(Proc):
    """dsp.deesser. The automatic threshold follows a rolling view of the material (primed from the
    whole track when one is available), since a live stream has no 'whole file' to measure."""
    analysis = True
    HIST_S = 30.0
    MIN_WINDOWS = 50

    def init_state(self):
        self.hp, self.sm, self.ex = SOS(), Smooth(), Expand()
        keep = int(self.HIST_S * self.sr / CB)
        self._history = np.empty((2, max(1, keep)))
        self._history_pos = self._history_size = 0
        self.thr_auto = None
        self._since = 0
        self.analysis_offset = 0
        self._primed = None

    def configure(self, p, ctx):
        return dict(p=p, sos=dsp.biquad_sos("highpass", p["freq"], self.sr, order=4),
                    thr_user=p["threshold_db"] - 28.0)

    def apply(self, c):
        new_f = getattr(self, "p", {}).get("freq") != c["p"]["freq"]
        self.p, self.thr_user = c["p"], c["thr_user"]
        self.hp.set(c["sos"])
        if new_f:
            # The old band's levels cannot set a threshold for the new one.
            self._history_pos = self._history_size = self._since = 0
            self._primed = None
            self.thr_auto = None

    def clear(self):
        self.hp.reset()
        self.sm.g = None
        self.ex.prev = None

    @classmethod
    def _auto_thr(cls, lv, full):
        if len(lv) < cls.MIN_WINDOWS:
            return None
        active = lv[full > np.percentile(full, 40)] if np.any(full > -60) else lv
        return float(np.percentile(active, 85)) if len(active) else None

    def prime(self, x):
        """Measure a representative stretch of the input (called off the audio thread)."""
        x = _stereo(x)
        freq = self.p["freq"]
        hi = dsp.sosfilt(dsp.biquad_sos("highpass", freq, self.sr, order=4), x)
        lv, full = _levels(hi), _levels(x)
        self._primed = (freq, lv, full, self._auto_thr(lv, full))

    def _remember(self, lv, full):
        capacity = self._history.shape[1]
        count = min(len(lv), capacity)
        if not count:
            return
        pos = self._history_pos
        first = min(count, capacity - pos)
        last = count - first
        for row, values in zip(self._history, (lv, full)):
            latest = values[-count:]
            row[pos:pos + first] = latest[:first]
            row[:last] = latest[first:]
        self._history_pos = (pos + count) % capacity
        self._history_size = min(self._history_size + count, capacity)

    def run(self, x):
        p = self.p
        primed = self._primed
        if primed is not None:
            self._primed = None
            # A background measurement may finish after a frequency edit.
            if primed[0] == p["freq"]:
                _, primed_lv, primed_full, self.thr_auto = primed
                self._history_pos = self._history_size = 0
                self._remember(primed_lv, primed_full)
                self._since = self.analysis_offset
        high = self.hp(x)
        lv, full = _levels(high), _levels(x)
        if p["auto"]:
            warming = self._history_size < self.MIN_WINDOWS
            self._remember(lv, full)
            self._since += len(x)
            # Analyze as soon as we have enough data. A steady signal can
            # yield no active windows, so retry at the regular cadence.
            if self._history_size >= self.MIN_WINDOWS and (warming or self._since > self.sr // 4):
                self._since = 0
                t = self._auto_thr(*self._history[:, :self._history_size])
                if t is not None:
                    if self.thr_auto is None:
                        self._since = self.analysis_offset
                    self.thr_auto = t
            thr = (self.thr_auto if self.thr_auto is not None else -28.0) + (self.thr_user + 28.0)
        else:
            thr = self.thr_user
        over = np.maximum(lv - thr, 0.0) * np.clip((lv - full + 12.0) / 8.0, 0.0, 1.0)
        gr = -np.minimum(over, p["max_reduction_db"])
        gr = self.sm(gr, self.sr / CB, 0.0005, 0.040)
        if self.metering:
            self.reduction_db = max(0.0, -float(gr.min(initial=0.0)))
        g = dsp.db_to_lin(self.ex(gr, len(x)))[:, None]
        if p["listen"]:
            return (high * (1 - g)).astype(np.float32)
        if p["mode"] == "wide":
            return (x * g).astype(np.float32)
        return ((x - high) + high * g).astype(np.float32)


class VocalRider(Proc):
    def init_state(self):
        self.sm, self.ex, self.dl = Smooth(), Expand(), DelayLine()
        self.ph = None

    def configure(self, p, ctx):
        w = max(1, int(0.05 * self.sr / CB))
        d = 0 if self.live_input else (w - 1 - w // 2)
        return dict(p=p, w=w, d=d, latency=d * CB)

    def apply(self, c):
        if c["w"] != getattr(self, "w", None):
            self.ph = None
        self.__dict__.update(c)
        self.dl.set(self.latency)

    def clear(self):
        self.sm.g = None
        self.ex.prev = None
        self.dl.reset()
        self.ph = None

    def run(self, x):
        p, w = self.p, self.w
        lv = _levels(x, "rms")
        pw = 10 ** (lv / 10)
        if self.ph is None:
            self.ph = np.full(w - 1, pw[0] if len(pw) else 0.0)
            self.history_blocks = w - 1 if self.live_input else 0
        z = np.concatenate([self.ph, pw])
        # Match the offline centered window's reflected left edge. Do not
        # seed the long gain smoother from the look-ahead padding.
        skip = min(len(pw), max(0, self.d - self.history_blocks))
        missing = w - 1 - self.history_blocks
        if missing and skip < len(pw):
            z[:missing] = z[missing:2*missing][::-1]
        self.history_blocks = min(w - 1, self.history_blocks + len(pw))
        self.ph = z[len(pw):]
        cs = np.concatenate([[0.0], np.cumsum(z)])
        mean = (cs[w:] - cs[:-w]) / w
        lv_s = 10 * np.log10(np.maximum(mean, dsp.EPS))
        gain = np.clip(p["target_db"] - lv_s, -p["max_cut_db"], p["max_boost_db"])
        gain[lv_s < p["gate_db"]] = 0.0
        gain[:skip] = 0.
        gain[skip:] = self.sm(gain[skip:], self.sr / CB, p["speed_ms"] / 1000, p["speed_ms"] / 1000)
        xd = self.dl(x)
        return (xd * dsp.db_to_lin(self.ex(gain, len(x)))[:, None]).astype(np.float32)


class Multiband(Proc):
    def init_state(self):
        self.lp, self.hp = SOS(), SOS()
        self.comps = [CompCore(self.sr) for _ in range(3)]

    def configure(self, p, ctx):
        bands = [(p["low_thr"], p["low_ratio"], p["low_gain"]), (p["mid_thr"], p["mid_ratio"], p["mid_gain"]),
                 (p["high_thr"], p["high_ratio"], p["high_gain"])]
        return dict(lp=signal.butter(4, p["low_x"], "lowpass", fs=self.sr, output="sos"),
                    hp=signal.butter(4, min(p["high_x"], .49*self.sr), "highpass", fs=self.sr, output="sos"), bands=bands)

    def apply(self, c):
        self.lp.set(c["lp"])
        self.hp.set(c["hp"])
        self.gains = []
        for comp, (thr, ratio, g) in zip(self.comps, c["bands"]):
            comp.set(thr, ratio, 10, 100)
            self.gains.append(float(dsp.db_to_lin(g)))

    def clear(self):
        self.lp.reset()
        self.hp.reset()
        for c in self.comps:
            c.clear()

    def run(self, x):
        lp1 = self.lp(x)
        rest = x - lp1
        hp2 = self.hp(rest)
        mid = rest - hp2
        out = np.zeros_like(x)
        for part, comp, g in zip((lp1, mid, hp2), self.comps, self.gains):
            out += comp(part) * g
        return out.astype(np.float32)


class Deplosive(Proc):
    def init_state(self):
        self.lp, self.sm, self.ex = SOS(), Smooth(), Expand()

    def configure(self, p, ctx):
        return dict(p=p, sos=signal.butter(4, p["freq"], "lowpass", fs=self.sr, output="sos"))

    def apply(self, c):
        self.p = c["p"]
        self.lp.set(c["sos"])

    def clear(self):
        self.lp.reset()
        self.sm.g = None
        self.ex.prev = None

    def run(self, x):
        p = self.p
        low = self.lp(x)
        rest = x - low
        excess = (_levels(low, "rms") - _levels(rest, "rms")) - (-p["sensitivity_db"] + 10.0)
        gr = -np.clip(excess, 0.0, p["max_reduction_db"])
        gr = self.sm(gr, self.sr / CB, 0.001, 0.06)
        return (rest + low * dsp.db_to_lin(self.ex(gr, len(x)))[:, None]).astype(np.float32)


class Transient(Proc):
    def init_state(self):
        self.f, self.s, self.ex = Smooth(), Smooth(), Expand()

    def clear(self):
        self.f.g = self.s.g = None
        self.ex.prev = None

    def run(self, x):
        p = self.p
        lv = np.max(np.abs(x), axis=1)
        n = len(lv)
        nb = int(math.ceil(n / CB))
        blk = dsp.lin_to_db(np.pad(lv, (0, nb * CB - n)).reshape(nb, CB).max(axis=1))
        r, sp = self.sr / CB, p["speed"]
        f = self.f(blk, r, 0.001 / sp, 0.03 / sp)
        s = self.s(blk, r, 0.03 / sp, 0.25 / sp)
        diff = np.clip(f - s, 0, 24) / 24.0
        gain = diff * p["attack_db"] + (1 - diff) * p["sustain_db"] * np.clip((blk + 60) / 60, 0, 1)
        return (x * dsp.db_to_lin(self.ex(gain, n))[:, None]).astype(np.float32)


class DynamicEQ(Proc):
    def init_state(self):
        self.bp, self.pk, self.sm, self.ex = SOS(), SOS(), Smooth(), Expand()

    def configure(self, p, ctx):
        return dict(p=p, bp=dsp.biquad_sos("bandpass", p["freq"], self.sr, p["q"]),
                    pk=_rows([dict(type="peak", freq=p["freq"], gain=-p["max_cut_db"], q=p["q"])], self.sr))

    def apply(self, c):
        self.p = c["p"]
        self.bp.set(c["bp"])
        self.pk.set(c["pk"])

    def clear(self):
        self.bp.reset()
        self.pk.reset()
        self.sm.g = None
        self.ex.prev = None

    def run(self, x):
        p = self.p
        lv = _levels(self.bp(x), "rms")
        g = np.minimum(np.clip(lv - p["threshold_db"], 0, None) * 0.6, p["max_cut_db"])
        g = self.ex(self.sm(-g, self.sr / CB, p["attack_ms"] / 1000, p["release_ms"] / 1000), len(x))
        full = self.pk(x) if self.pk.sos is not None else x
        depth = np.clip(np.abs(g) / max(p["max_cut_db"], 1e-6), 0, 1)[:, None]
        return (x + (full - x) * depth).astype(np.float32)


# ----------------------------------------------------------------------------- colour
def _shaper(mode, d):
    td = max(math.tanh(d), 1e-3)
    if mode == "tube":
        return lambda s: np.where(s * d >= 0, np.tanh(s * d), np.tanh(s * d * 0.7) / 0.7 * 0.9) / td
    if mode == "hard":
        return lambda s: np.clip(s * d, -1, 1) / td
    if mode == "warm":
        return lambda s: (s * d) / (1 + np.abs(s * d)) / td
    return lambda s: np.tanh(s * d) / td


class SatCore:
    """dsp.saturation, streaming (2x oversampled, 20 samples of latency)."""
    latency = 20

    def __init__(self, sr):
        self.sr = sr
        self.os, self.tone, self.dl = Oversampler(2), SOS(), DelayLine(20)
        self.set()

    def set(self, drive_db=6.0, mode="tape", mix=0.4, tone=0.0, output_db=0.0):
        self.fn = _shaper(mode, float(dsp.db_to_lin(drive_db)))
        self.mix, self.out = mix, float(dsp.db_to_lin(output_db))
        self.tone.set(_rows([dict(type="highshelf", freq=4000, gain=tone, q=0.7)], self.sr) if tone else None)

    def clear(self):
        self.os.reset()
        self.tone.reset()
        self.dl.reset()

    def __call__(self, x):
        wet = self.os.downsample(self.fn(self.os.upsample(x)))
        if self.tone.sos is not None:
            wet = self.tone(wet)
        xd = self.dl(x)
        return ((xd * (1 - self.mix) + wet * self.mix) * self.out).astype(np.float32)


class Saturation(Proc):
    latency = 20

    def init_state(self):
        self.s = SatCore(self.sr)

    def configure(self, p, ctx):
        return dict(args=(p["drive_db"], p["mode"], p["mix"] / 100.0, p["tone"], p["output_db"]))

    def apply(self, c):
        self.s.set(*c["args"])

    def clear(self):
        self.s.clear()

    def run(self, x):
        return self.s(x)


class Telephone(Proc):
    latency = 20

    def init_state(self):
        self.lp, self.hp, self.s, self.dl = SOS(), SOS(), SatCore(self.sr), DelayLine(20)

    def configure(self, p, ctx):
        return dict(lp=dsp.biquad_sos("lowpass", p["high"], self.sr, order=4),
                    hp=dsp.biquad_sos("highpass", p["low"], self.sr, order=4), drive=p["drive_db"], mix=p["mix"] / 100.0)

    def apply(self, c):
        self.lp.set(c["lp"])
        self.hp.set(c["hp"])
        self.s.set(c["drive"], "hard", 0.5)
        self.mix = c["mix"]

    def clear(self):
        for f in (self.lp, self.hp, self.s, self.dl):
            (f.reset if hasattr(f, "reset") else f.clear)()

    def run(self, x):
        y = self.s(self.hp(self.lp(x)))
        return _mixd(self.dl(x), y, self.mix).astype(np.float32)


class TubeComp(Proc):
    latency = 20

    def init_state(self):
        self.c, self.s, self.dl = CompCore(self.sr), SatCore(self.sr), DelayLine(20)

    def configure(self, p, ctx):
        return dict(p=p)

    def apply(self, c):
        p = c["p"]
        self.c.set(p["threshold_db"], p["ratio"], p["attack_ms"], p["release_ms"], 8.0, 0, True)
        self.s.set(p["drive_db"], "tube", 0.5)
        self.mix = p["mix"] / 100.0

    def clear(self):
        self.c.clear()
        self.s.clear()
        self.dl.reset()

    def run(self, x):
        return _mixd(self.dl(x), self.s(self.c(x)), self.mix).astype(np.float32)


class SoftClipper(Proc):
    latency = 20

    def init_state(self):
        self.os, self.dl = Oversampler(4), DelayLine(20)

    def configure(self, p, ctx):
        return dict(c=float(dsp.db_to_lin(p["ceiling_db"])), d=float(dsp.db_to_lin(p["drive_db"])), mix=p["mix"] / 100.0)

    def clear(self):
        self.os.reset()
        self.dl.reset()

    def run(self, x):
        c, d = self.c, self.d

        def clip(s):
            s = s * d / c
            return np.where(np.abs(s) < 0.5, s, np.sign(s) * (0.5 + 0.5 * np.tanh((np.abs(s) - 0.5) * 2))) * c
        wet = np.clip(self.os.downsample(clip(self.os.upsample(x))), -c, c)
        return (self.dl(x) * (1 - self.mix) + wet * self.mix).astype(np.float32)


class Exciter(Proc):
    def init_state(self):
        self.h1, self.h2 = SOS(), SOS()

    def configure(self, p, ctx):
        return dict(h1=dsp.biquad_sos("highpass", p["freq"], self.sr, order=4),
                    h2=dsp.biquad_sos("highpass", p["freq"], self.sr, order=2),
                    d=float(dsp.db_to_lin(p["drive_db"])), a=p["amount"] / 100.0)

    def apply(self, c):
        self.h1.set(c["h1"])
        self.h2.set(c["h2"])
        self.d, self.a = c["d"], c["a"]

    def clear(self):
        self.h1.reset()
        self.h2.reset()

    def run(self, x):
        return (x + self.h2(np.tanh(self.h1(x) * self.d)) * self.a).astype(np.float32)


class BassEnhancer(Proc):
    def init_state(self):
        self.lp, self.lp2, self.hp2 = SOS(), SOS(), SOS()

    def configure(self, p, ctx):
        f = p["freq"]
        return dict(lp=dsp.biquad_sos("lowpass", f, self.sr, order=4), lp2=dsp.biquad_sos("lowpass", f * 6, self.sr),
                    hp2=dsp.biquad_sos("highpass", f * 1.5, self.sr), d=float(dsp.db_to_lin(p["drive_db"])),
                    a=p["amount"] / 100.0)

    def apply(self, c):
        self.lp.set(c["lp"])
        self.lp2.set(c["lp2"])
        self.hp2.set(c["hp2"])
        self.d, self.a = c["d"], c["a"]

    def clear(self):
        for f in (self.lp, self.lp2, self.hp2):
            f.reset()

    def run(self, x):
        harm = self.hp2(self.lp2(np.tanh(self.lp(x) * self.d)))
        return (x + harm * self.a).astype(np.float32)


class Lofi(Proc):
    def init_state(self):
        self.hold = None

    def clear(self):
        self.hold = None

    def run(self, x):
        p = self.p
        q = 2 ** (int(p["bits"]) - 1)
        y = np.round(x * q) / q
        ds = int(p["downsample"])
        if ds > 1:
            n = len(y)
            idx = self.n + np.arange(n)
            starts = (idx % ds) == 0
            last = np.where(starts, np.arange(n), -1)
            last = np.maximum.accumulate(last)
            held = np.empty_like(y)
            ok = last >= 0
            held[ok] = y[last[ok]]
            held[~ok] = self.hold if self.hold is not None else y[0]
            y = held
            self.hold = y[-1].copy()
        mix = p["mix"] / 100.0
        return (x * (1 - mix) + y * mix).astype(np.float32)


# ----------------------------------------------------------------------------- space
_IR_CACHE: dict = {}
_IR_CACHE_LOCK = Lock()


def _cached(key, fn):
    with _IR_CACHE_LOCK:
        hit = _IR_CACHE.get(key)
    if hit is not None:
        return hit
    made = _Impulse(fn())
    with _IR_CACHE_LOCK:
        if len(_IR_CACHE) >= 24:
            _IR_CACHE.pop(next(iter(_IR_CACHE)))
        return _IR_CACHE.setdefault(key, made)


class Reverb(Proc):
    """dsp.reverb is a convolution, so the live version convolves with the very same impulse response."""

    def init_state(self):
        self.lp, self.hp, self.cv = SOS(), SOS(), TwoStageConv(512)
        self.duck_sm = Smooth()
        self.duck_ex = Expand()

    def configure(self, p, ctx):
        pd = p["predelay_ms"]
        if p["sync_predelay"] and ctx.get("bpm"):
            pd = dsp.note_to_seconds(ctx["bpm"], "1/16") * 250.0
        key = ("rev", self.sr, round(p["decay_s"], 3), round(pd, 2), round(p["damping"], 3), round(p["size"], 3),
               round(p["width"], 3), round(p["early"], 3))
        ir = _cached(key, lambda: dsp.make_reverb_ir(self.sr, p["decay_s"], pd, p["damping"], p["size"],
                                                     p["width"], p["early"]))
        duck = float(np.clip(p.get("duck", 0.0) / 100.0, 0.0, 1.0))
        return dict(ir=ir, key=key, mix=p["mix"] / 100.0, wet_only=bool(p.get("wet_only", False)), duck=duck,
                    lp=dsp.biquad_sos("lowpass", p["high_cut"], self.sr), hp=dsp.biquad_sos("highpass", p["low_cut"], self.sr))

    def apply(self, c):
        if c["key"] != getattr(self, "key", None):
            self.cv.set_ir(c["ir"])
        self.key, self.mix, self.wet_only, self.duck = c["key"], c["mix"], c["wet_only"], c["duck"]
        self.lp.set(c["lp"])
        self.hp.set(c["hp"])

    def clear(self):
        self.lp.reset()
        self.hp.reset()
        self.cv.reset()
        self.duck_sm.g = None
        self.duck_ex.prev = None

    def run(self, x):
        self.cv.ensure(len(x))
        wet = self.cv(self.hp(self.lp(x))) * 0.25
        if self.duck > 0.0 and len(x):
            det = np.max(np.abs(x), axis=1)
            lv = dsp.block_level_db(det, CB, "rms")
            over = np.maximum(0.0, lv - (-32.0))
            target_db = -np.minimum(18.0 * self.duck, over * (0.75 * self.duck))
            gr_db = self.duck_sm(target_db, self.sr / CB, 0.012, 0.220)
            wet = wet * dsp.db_to_lin(self.duck_ex(gr_db, len(x)))[:, None]
        if self.wet_only:
            return (wet * self.mix).astype(np.float32)
        return (x * (1 - self.mix * 0.5) + wet * self.mix).astype(np.float32)


class Delay(Proc):
    """dsp.delay is linear (filtered, decaying echoes), so it also becomes a convolution with its own
    impulse response (worked out once per setting by running the offline delay on a click)."""

    def init_state(self):
        self.cv = PConv(512)
        self.duck_sm = Smooth()
        self.duck_ex = Expand()

    def configure(self, p, ctx):
        bpm = ctx.get("bpm") or 90.0
        t = (p["time_ms"] / 1000.0) if not p["sync"] else dsp.note_to_seconds(bpm, p["division"])
        D = max(1, int(t * self.sr))
        fb = p["feedback"] / 100.0
        ping = bool(p["ping_pong"])
        key = ("dly", self.sr, D, round(fb, 4), ping, round(p["low_cut"], 1), round(p["high_cut"], 1))

        def make():
            k, g = 0, 1.0
            while k < 8 and g >= 1e-3:
                k += 1
                g *= fb
            L = D * max(k, 1) + int(0.25 * self.sr)
            imp = np.zeros((L, 2), np.float32)
            imp[0] = [1.0, 1.0] if ping else [1.0, 0.0]
            h = dsp.delay(imp, self.sr, None if p["sync"] else p["time_ms"], bpm, p["division"], fb, 1.0, ping,
                          p["low_cut"], p["high_cut"], wet_only=True)
            if not ping:
                h = h[:, :1]
            nz = np.flatnonzero(np.max(np.abs(h), axis=1) > 1e-7)
            return h[: (nz[-1] + 1) if len(nz) else 1]
        ir = _cached(key, make)
        duck = float(np.clip(p.get("duck", 0.0) / 100.0, 0.0, 1.0))
        return dict(ir=ir, key=key, ping=ping, mix=p["mix"] / 100.0, wet_only=bool(p.get("wet_only", False)), duck=duck)

    def apply(self, c):
        if c["key"] != getattr(self, "key", None):
            self.cv.set_ir(c["ir"])
        self.key, self.ping, self.mix, self.wet_only, self.duck = (
            c["key"], c["ping"], c["mix"], c["wet_only"], c["duck"]
        )

    def clear(self):
        self.cv.reset()
        self.duck_sm.g = None
        self.duck_ex.prev = None

    def run(self, x):
        self.cv.ensure(len(x))
        src = x.mean(axis=1, keepdims=True) if self.ping else x
        wet = self.cv(src)
        if wet.shape[1] == 1:
            wet = np.repeat(wet, 2, axis=1)
        if self.duck > 0.0 and len(x):
            det = np.max(np.abs(x), axis=1)
            lv = dsp.block_level_db(det, CB, "rms")
            over = np.maximum(0.0, lv - (-32.0))
            target_db = -np.minimum(18.0 * self.duck, over * (0.75 * self.duck))
            gr_db = self.duck_sm(target_db, self.sr / CB, 0.010, 0.180)
            wet = wet * dsp.db_to_lin(self.duck_ex(gr_db, len(x)))[:, None]
        if self.wet_only:
            return (wet * self.mix).astype(np.float32)
        return (x + wet * self.mix).astype(np.float32)


class Chorus(Proc):
    def init_state(self):
        self.h = History(int(0.06 * self.sr) + 4)

    def clear(self):
        self.h.buf = None

    def run(self, x):
        p = self.p
        n = len(x)
        t = (self.n + np.arange(n)) / self.sr
        z = self.h.push(x)
        start = self.h.H
        out = x.copy()
        mix = p["mix"] / 100.0
        for c, ph in ((0, 0.0), (1, np.pi / 2)):
            d = (p["delay_ms"] + p["depth_ms"] * np.sin(2 * np.pi * p["rate_hz"] * t + ph)) / 1000 * self.sr
            out[:, c] = x[:, c] * (1 - mix) + _frac_read(z[:, c], start, d) * mix
        return out


class Flanger(Proc):
    def init_state(self):
        H = int(0.025 * self.sr) + 4
        self.hx, self.hy = History(H), History(H)

    def clear(self):
        self.hx.buf = self.hy.buf = None

    def run(self, x):
        p = self.p
        n = len(x)
        t = (self.n + np.arange(n)) / self.sr
        zx = self.hx.push(x)
        start = self.hx.H
        y = np.empty_like(x)
        ds = []
        for c in range(2):
            d = (p["delay_ms"] + p["depth_ms"] * (0.5 + 0.5 * np.sin(2 * np.pi * p["rate_hz"] * t + c * 0.5))) / 1000 * self.sr
            ds.append(d)
            y[:, c] = _frac_read(zx[:, c], start, d)
        zy = self.hy.push(y)
        out = np.empty_like(x)
        mix, fb = p["mix"] / 100.0, p["feedback"]
        for c in range(2):
            yy = y[:, c] + (fb * _frac_read(zy[:, c], start, ds[c]) if fb else 0.0)
            out[:, c] = x[:, c] * (1 - mix * 0.5) + yy * mix * 0.7
        return out


class Doubler(Proc):
    def init_state(self):
        self.h = History(int(0.25 * self.sr))

    def configure(self, p, ctx):
        rng = np.random.default_rng(3)
        voices = []
        for v in range(int(p["voices"])):
            rate = rng.uniform(0.15, 0.4)
            phase = rng.uniform(0, 2 * np.pi)
            depth_s = (2 ** (p["detune_cents"] / 1200) - 1) / (2 * np.pi * rate)
            base = (p["delay_ms"] / 1000) * rng.uniform(0.7, 1.3)
            pan = p["spread"] * (1 if v % 2 == 0 else -1) * (1.0 - 0.3 * (v // 2))
            voices.append((rate, phase, depth_s, base, math.cos((pan + 1) * math.pi / 4), math.sin((pan + 1) * math.pi / 4)))
        return dict(voices=voices, mix=p["mix"] / 100.0, norm=max(1, int(p["voices"])) ** 0.5)

    def clear(self):
        self.h.buf = None

    def run(self, x):
        n = len(x)
        mono = x.mean(axis=1)
        z = self.h.push(mono[:, None])[:, 0]
        start = self.h.H
        t = (self.n + np.arange(n)) / self.sr
        out = np.zeros((n, 2), np.float32)
        for rate, phase, depth_s, base, l, r in self.voices:
            d = (base + depth_s * np.sin(2 * np.pi * rate * t + phase)) * self.sr
            cp = _frac_read(z, start, d)
            out[:, 0] += cp * l
            out[:, 1] += cp * r
        out /= self.norm
        return (x + out * self.mix).astype(np.float32)


class Tremolo(Proc):
    def configure(self, p, ctx):
        rate = p["rate_hz"]
        if p["sync"] and ctx.get("bpm"):
            rate = 1.0 / dsp.note_to_seconds(ctx["bpm"], p["division"])
        return dict(p=p, rate=rate)

    def run(self, x):
        p, rate, sr = self.p, self.rate, self.sr
        n = len(x)
        if p["shape"] == "square":
            w = max(1, int(0.003 * sr))
            t = (self.n - w + np.arange(n + 2 * w)) / sr
            lfo = (np.sin(2 * np.pi * rate * t) >= 0).astype(np.float32)
            lfo = uniform_filter1d(lfo, size=w)[w:w + n]
        else:
            t = (self.n + np.arange(n)) / sr
            if p["shape"] == "triangle":
                lfo = 2 * np.abs(((rate * t) % 1.0) - 0.5)
            else:
                lfo = 0.5 + 0.5 * np.sin(2 * np.pi * rate * t)
        depth = p["depth"]
        if p["mode"] == "auto-pan":
            pp = ((lfo * 2 - 1) * depth + 1) * np.pi / 4
            return np.stack([x[:, 0] * np.cos(pp) * np.sqrt(2), x[:, 1] * np.sin(pp) * np.sqrt(2)], axis=1).astype(np.float32)
        return (x * (1 - depth + depth * lfo)[:, None]).astype(np.float32)


def _tv_allpass_py(x, a, st):
    y = np.empty_like(x)
    xp, yp = st[0], st[1]
    for i in range(len(x)):
        v = -a[i] * x[i] + xp + a[i] * yp
        xp, yp = x[i], v
        y[i] = v
    st[0], st[1] = xp, yp
    return y


_tv_allpass = dsp.jit_loop(_tv_allpass_py) if njit is not None else _tv_allpass_py


class Phaser(Proc):
    def init_state(self):
        self.st = None

    def clear(self):
        self.st = None

    def run(self, x):
        p = self.p
        n, sr = len(x), self.sr
        stages = int(p["stages"])
        if self.st is None or self.st.shape[:2] != (2, stages):
            self.st = np.zeros((2, stages, 2))
        t = (self.n + np.arange(n)) / sr
        out = np.zeros_like(x)
        mix, fb = p["mix"] / 100.0, p["feedback"]
        for c in range(2):
            lfo = 0.5 + 0.5 * np.sin(2 * np.pi * p["rate_hz"] * t + c * np.pi / 2)
            fc = p["fmin"] * (p["fmax"] / p["fmin"]) ** (lfo * p["depth"])
            w = np.tan(np.pi * np.minimum(fc, sr * .49) / sr)
            a = ((w - 1) / (w + 1)).astype(np.float64)
            y = x[:, c].astype(np.float64)
            s = y
            for k in range(stages):
                s = _tv_allpass(np.ascontiguousarray(s), a, self.st[c, k])
            out[:, c] = y * (1 - mix) + (y * 0.5 + s * 0.5 + fb * s * 0.25) * mix
        return out.astype(np.float32)


class VST3(Proc):
    """A third-party VST3 plugin, run block by block (its own state carries over)."""

    def init_state(self):
        self.pl = None
        self.sig = None

    def configure(self, p, ctx):
        return dict(p=p)

    def apply(self, c):
        p = c["p"]
        sig = (p.get("path"), p.get("plugin_name"), p.get("state"))
        if sig != self.sig:
            self.sig = sig
            self.pl = None
            try:
                from . import plugins
                if p.get("path") and plugins.available():
                    self.pl = plugins.load(p["path"], p.get("plugin_name", ""), p.get("state", ""))
            except Exception:
                self.pl = None
        self.mix = p.get("mix", 100.0) / 100.0
        self.out = float(dsp.db_to_lin(p.get("output_db", 0.0)))

    def clear(self):
        try:
            if self.pl is not None:
                self.pl.reset()
        except Exception:
            pass

    def run(self, x):
        if self.pl is None:
            return x
        try:
            a = np.ascontiguousarray(x.T, dtype=np.float32)
            y = self.pl.process(a, float(self.sr), reset=False)
            y = _stereo(np.asarray(y, np.float32).T)
            if len(y) != len(x):
                y = y[: len(x)] if len(y) > len(x) else np.vstack([y, np.zeros((len(x) - len(y), 2), np.float32)])
            return _mixd(x, y * self.out, self.mix).astype(np.float32)
        except Exception:
            return x


# ----------------------------------------------------------------------------- live pitch (mic only)
def _yin(frame, sr, fmin, fmax, thresh=0.15):
    """-> (f0 Hz or 0, period samples or 0)."""
    W = len(frame)
    half = W // 2
    tmin = max(2, int(sr / fmax))
    tmax = min(half - 1, int(sr / fmin) + 1)
    if tmax <= tmin + 2:
        return 0.0, 0.0
    x = frame.astype(np.float64)
    nfft = 1 << int(math.ceil(math.log2(2 * W)))
    F = np.fft.rfft(x, nfft)
    G = np.fft.rfft(x[:half], nfft)
    r = np.fft.irfft(F * np.conj(G), nfft)[:half]
    cs = np.concatenate([[0.0], np.cumsum(x * x)])
    e0 = cs[half]
    etau = cs[half:half + half] - cs[:half]
    d = e0 + etau - 2 * r
    d[0] = 0.0
    cm = np.cumsum(d[1:])
    dp = np.ones(half)
    dp[1:] = d[1:] * np.arange(1, half) / np.maximum(cm, 1e-12)
    seg = dp[tmin:tmax]
    below = np.flatnonzero(seg < thresh)
    if len(below):
        i = below[0]
        while i + 1 < len(seg) and seg[i + 1] < seg[i]:
            i += 1
    else:
        i = int(np.argmin(seg))
        if seg[i] > 0.35:
            return 0.0, 0.0
    tau = tmin + i
    if 1 <= tau < half - 1:
        a, b, c = dp[tau - 1], dp[tau], dp[tau + 1]
        den = a - 2 * b + c
        if abs(den) > 1e-12:
            tau = tau + 0.5 * (a - c) / den
    return sr / tau, tau


class LiveTune(Proc):
    """Fast auto-tune for headphone monitoring: pitch found every few milliseconds (YIN) and corrected
    with a pitch-synchronous delay-line shifter (about 5-15 ms of delay). The recorded take stays dry
    and gets the full-quality SIB Tune afterwards."""
    HOP = 128
    NB = 16384

    def init_state(self):
        self.buf = np.zeros(self.NB, np.float32)
        self.wp = self.NB            # absolute index of the next sample to write
        self.rp = float(self.NB - 64)
        self.shift = 0.0
        self.target_note = None
        self.T = int(0.01 * self.sr)
        self._idx = np.arange(self.NB)

    def configure(self, p, ctx):
        fixed = None
        if "semitones" in p:                     # the pitch shifter: a fixed shift, no detection
            fixed = p["semitones"] + p.get("cents", 0.0) / 100.0
            return dict(fixed=fixed, pcs=None, a4=440.0, retune=0.0, amount=1.0, transpose=0.0,
                        fmin=60.0, fmax=900.0, mix=1.0, hyst=0.2)
        root, scale = resolve_key(p, ctx)
        a4 = p["a4"] if p["a4"] > 0 else ctx.get("a4", 440.0)
        pcs = sorted({(root + i) % 12 for i in SCALES.get(scale, SCALES["Chromatic"])})
        return dict(fixed=None, pcs=pcs, a4=float(a4), retune=p["retune_ms"], amount=p["amount"] / 100.0,
                    transpose=float(p["transpose"]), fmin=p["fmin"], fmax=p["fmax"], mix=p["mix"] / 100.0,
                    hyst=p["hysteresis"] / 100.0)

    def clear(self):
        self.init_state()

    def _target(self, f0):
        midi = 69 + 12 * math.log2(f0 / self.a4)
        if self.target_note is not None and abs(midi - self.target_note) < 0.5 + self.hyst:
            n = self.target_note
        else:
            base = int(math.floor(midi))
            cands = [m for m in range(base - 6, base + 7) if m % 12 in self.pcs]
            n = min(cands, key=lambda m: abs(m - midi)) if cands else round(midi)
            self.target_note = n
        return (n - midi) * self.amount + self.transpose

    def _hop(self, x):
        H = len(x)
        # write
        self.buf = np.roll(self.buf, -H)
        self.buf[-H:] = x
        self.wp += H
        base = self.wp - self.NB
        # analyse
        if self.fixed is not None:
            tgt = self.fixed
            T = int(0.012 * self.sr)
        else:
            frame = self.buf[-2048:]
            rms = float(np.sqrt(np.mean(frame[-1024:] ** 2)))
            f0, tau = _yin(frame, self.sr, self.fmin, self.fmax) if rms > 0.003 else (0.0, 0.0)
            if f0 > 0:
                tgt = self._target(f0)
                T = int(round(tau))
            else:
                tgt = self.transpose
                self.target_note = None
                T = int(0.012 * self.sr)
            if self.retune > 0:
                a = math.exp(-H / (self.retune / 1000.0 * self.sr))
                tgt = tgt + a * (self.shift - tgt)
        self.shift = tgt
        self.T = max(16, T)
        r = 2.0 ** (self.shift / 12.0)
        # keep the read pointer between lo and hi samples behind "now", jumping whole periods
        lo = 48.0
        hi = lo + 2.0 * self.T
        start_now = self.wp - H              # input index that lines up with output sample 0
        d0 = start_now - self.rp
        d_end = d0 + H * (1.0 - r)
        jump = 0.0
        if d_end < lo:
            jump = -math.ceil((lo - d_end) / self.T) * self.T
        elif d0 > hi + self.T:
            jump = math.floor((d0 - hi) / self.T) * self.T
        k = np.arange(H)
        new = self.rp + jump + r * k
        y = np.interp(new - base, self._idx, self.buf)
        if jump:
            xf = min(H, max(32, self.T))
            old = np.minimum(self.rp + r * k[:xf], start_now + k[:xf] - 3)
            yo = np.interp(old - base, self._idx, self.buf)
            w = np.linspace(0.0, 1.0, xf)
            y[:xf] = yo * (1 - w) + y[:xf] * w
            self.rp = self.rp + jump
        self.rp += r * H
        return y.astype(np.float32)

    def run(self, x):
        mono = x.mean(axis=1)
        out = np.empty(len(mono), np.float32)
        for s in range(0, len(mono), self.HOP):
            out[s:s + self.HOP] = self._hop(mono[s:s + self.HOP])
        wet = np.repeat(out[:, None], 2, axis=1)
        return _mixd(x, wet, self.mix).astype(np.float32)


# ----------------------------------------------------------------------------- registry
LIVE = {
    "eq": ParametricEQ, "filter": _sos_class("filter"), "notch": _sos_class("notch"),
    "hum_remover": _sos_class("hum_remover"), "graphic_eq": _sos_class("graphic_eq"),
    "match_eq": _sos_class("match_eq"), "tone": _sos_class("tone"), "vocal_enhancer": VocalEnhancer,
    "gain": Gain, "stereo": Width, "channel_tools": ChannelTools, "audition_fx": Identity,
    "vocal_remover": VocalRemover,
    "compressor": Compressor, "gate": Gate, "limiter": Limiter, "deesser": DeEsser, "vocal_rider": VocalRider,
    "multiband": Multiband, "deplosive": Deplosive, "transient": Transient, "dynamic_eq": DynamicEQ,
    "tube_comp": TubeComp,
    "saturation": Saturation, "telephone": Telephone, "soft_clipper": SoftClipper, "exciter": Exciter,
    "bass_enhancer": BassEnhancer, "lofi": Lofi,
    "reverb": Reverb, "delay": Delay, "chorus": Chorus, "flanger": Flanger, "doubler": Doubler,
    "tremolo": Tremolo, "phaser": Phaser, "vst3": VST3,
}
LIVE_INPUT_ONLY = {"sib_tune": LiveTune, "pitch_shift": LiveTune}


def is_live(effect_id, mode="track"):
    if mode == "input" and effect_id == "vst3":
        return False
    return effect_id in LIVE or (mode == "input" and effect_id in LIVE_INPUT_ONLY)


def can_print_input(chain):
    """Printed effects need a known, fixed latency for the take to stay aligned."""
    return all(e["id"] not in LIVE_INPUT_ONLY and is_live(e["id"], mode="input")
               for e in chain if e.get("enabled", True))


def split_chain(chain):
    """Index j where the live part of a track's chain starts: every enabled effect from j on can run in
    real time; the effects before it are rendered first (j = 0 when the whole chain is live)."""
    j = 0
    for i, e in enumerate(chain):
        if e.get("enabled", True) and e.get("id") in REGISTRY and e.get("id") not in LIVE:
            j = i + 1
    return j


def _params(inst):
    d = REGISTRY[inst["id"]]
    return {**d.defaults(), **inst.get("params", {})}


@dataclass(frozen=True, slots=True, eq=False)
class _ProcessorPlan:
    uid: str | int
    effect: str
    processor: Proc
    params: dict
    envelope: InsertEnvelope | None = None
    dry_delay: DelayLine | None = None
    config: dict | None = None


def live_budget(chains, focus=None, armed=(), sr=48000, *, shared=()):
    """Choose wet renders after reserving work on shared buses and monitored inputs."""
    def cost(chain):
        return sum(3 if e["id"] in {"reverb", "vst3", "chorus", "doubler", "deesser"} else 1
                   for e in chain if e.get("enabled", True) and is_live(e["id"]))

    costs = {tid: weight for tid, chain in chains if (weight := cost(chain))}
    budget = (22 if sr <= 48000 else 11) - sum(cost(chain) for chain in shared)
    if sum(costs.values()) <= budget:
        return frozenset()
    keep = set()
    for tid in sorted(costs,key=lambda k:(k!=focus,k not in armed)):
        if not keep or costs[tid]<=budget:
            keep.add(tid)
            budget-=costs[tid]
    return frozenset(costs.keys()-keep)


class LiveRack:
    """Publish settings as one plan, then adopt it on the processing thread at a block boundary."""

    def __init__(self, sr, chain, ctx=None, mode="track"):
        self.sr, self.mode = int(sr), mode
        self._planned = self._active = ()
        self._latency = 0
        self._alignment = ()
        self._context = {}
        self._resets = deque(maxlen=1)
        self.update(chain, ctx or {})
        self.prepare_block()

    def update(self, chain, ctx=None):
        ctx = ctx or {}
        old = {step.uid: step for step in self._planned}
        new = []
        for inst in chain:
            eid = inst.get("id")
            if not inst.get("enabled", True) or eid not in REGISTRY or not is_live(eid, self.mode):
                continue
            envelope = InsertEnvelope.compile(inst.get("automation"), self.sr) if self.mode != "input" else None
            if envelope is not None and envelope.always_dry:
                continue
            cls = LIVE.get(eid) or LIVE_INPUT_ONLY.get(eid)
            u = inst.get("uid") or id(inst)
            values = _params(inst)
            prev = old.get(u)
            new_plugin = eid == "vst3" and prev is not None and any(
                values[k] != prev.params.get(k) for k in ("path", "plugin_name", "state"))
            if prev is not None and prev.effect == eid and not new_plugin:
                same_params = ctx == self._context and values == prev.params
                if same_params and envelope == prev.envelope:
                    new.append(prev)
                    continue
                pr = prev.processor
                values = prev.params if same_params else deepcopy(values)
                # An envelope edit can arrive before the worker adopts the previous
                # knob change. Carry its config through to the next block.
                config = prev.config if same_params else pr.configure(values, ctx)
                dry_delay = (prev.dry_delay or DelayLine()) if envelope is not None else None
                new.append(_ProcessorPlan(u, eid, pr, values, envelope, dry_delay, config))
            else:
                values = deepcopy(values)
                pr = cls(self.sr, values, ctx, live_input=(self.mode == "input"))
                dry_delay = DelayLine() if envelope is not None else None
                new.append(_ProcessorPlan(u, eid, pr, values, envelope, dry_delay))
        self._context = dict(ctx)
        plan = tuple(new)
        if plan != self._planned:
            self._planned = plan

    @property
    def revision(self):
        """Identity of the submitted effect settings, for matching prepared audio."""
        return self._planned

    @property
    def latency(self):
        return self._latency

    @property
    def alignment(self):
        return self._alignment

    @property
    def needs_analysis(self):
        return any(step.processor.analysis for step in self._planned)

    def __len__(self):
        return len(self._planned)

    def request_reset(self, pos=0):
        """Any thread: forget tails/envelopes before the next block (after a jump in the song)."""
        self._resets.append(int(pos))

    def reset(self, pos=0, *, track_index=None):
        for step in self._active:
            pr = step.processor
            if track_index is not None:
                if isinstance(pr, Reverb):
                    pr.cv.phase = track_index
                elif isinstance(pr, DeEsser):
                    pr.analysis_offset = (track_index % 8) * (pr.sr // 32)
            pr.reset(pos)
            # Each downstream LFO receives audio delayed by the inserts ahead
            # of it. Keep its phase on the source samples it actually hears.
            pos -= pr.latency
            if step.dry_delay is not None:
                step.dry_delay.reset()

    def prepare_block(self):
        """Commit pending processor changes before reading this block's latency."""
        plan = self._planned
        if plan is not self._active:
            old = {step.uid: step.config for step in self._active}
            # Preserve the input clock when a new insert joins a playing rack.
            pos = self._active[0].processor.n if self._active else 0
            for step in plan:
                if step.config is not None and step.config is not old.get(step.uid):
                    step.processor.apply(step.config)
                step.processor.n = pos
                pos -= step.processor.latency
                if step.dry_delay is not None:
                    step.dry_delay.set(step.processor.latency)
            self._active = plan
            self._latency = sum(step.processor.latency for step in plan)
            self._alignment = tuple((step.uid, step.processor.latency, step.dry_delay) for step in plan
                                    if step.processor.latency)
        if self._resets:
            self.reset(self._resets.pop())
        return self.latency

    def process(self, x):
        self.prepare_block()
        return self.process_prepared(x)

    def process_prepared(self, x, position=0, loop=None):
        """Run the exact chain whose latency was read by the producer."""
        y = x
        remaining = self.latency
        for step in self._active:
            dry = y
            y = step.processor.process(y)
            if y.shape[1] == 1:
                y = np.repeat(y, 2, axis=1)
            remaining -= step.processor.latency
            if step.envelope is not None:
                dry = step.dry_delay(dry)
                start = transport.advance(position, remaining, loop)
                if loop is None or start + len(y) <= loop[1]:
                    y = blend_insert(dry, y, step.envelope.gain(start, len(y)))
                else:
                    result = np.empty_like(y)
                    offset = 0
                    for p, n, _ in transport.block(start, len(y), loop).spans:
                        span = slice(offset, offset + n)
                        result[span] = blend_insert(dry[span], y[span], step.envelope.gain(p, n))
                        offset += n
                    y = result
        if not np.all(np.isfinite(y)):
            y = np.nan_to_num(y, nan=0.0, posinf=0.0, neginf=0.0)
        return y

    def process_metered(self, x, uid, position=0, loop=None):
        """Measure one active insert using its existing detector envelope."""
        step = next((step for step in self._active if step.uid == uid and step.effect in METERED_INSERTS), None)
        if step is None:
            return self.process_prepared(x, position, loop), None
        processor = step.processor
        processor.metering = True
        try:
            return self.process_prepared(x, position, loop), processor.reduction_db
        finally:
            processor.metering = False

    def has_meter(self, uid):
        return any(step.uid == uid and step.effect in METERED_INSERTS for step in self._planned)

    def prime(self, excerpt, ctx=None, *, start=0, automation=None):
        """Off the audio thread: give auto-threshold effects (the de-esser) a representative stretch of
        the audio they will receive, by running the effects before them offline on an excerpt."""
        if not self.needs_analysis:
            return
        from .effects import process_chain
        y = _stereo(excerpt)
        chain_so_far = []
        for step in self._planned:
            pr = step.processor
            if pr.analysis:
                try:
                    pr.prime(process_chain(y, self.sr, chain_so_far, ctx or {}, start=start) if chain_so_far else y)
                except Exception:
                    pass
            chain_so_far.append({"uid": step.uid, "id": step.effect, "enabled": True, "params": step.params,
                                 "automation": automation.get(step.uid) if automation else None})


def excerpt(x, sr, seconds=20.0, pieces=10):
    """A short montage spread across a long take (for LiveRack.prime)."""
    x = dsp.as2d(x)
    n = len(x)
    want = int(seconds * sr)
    if n <= want:
        return x
    L = want // pieces
    starts = np.linspace(0, n - L, pieces).astype(int)
    return np.concatenate([x[s:s + L] for s in starts])
