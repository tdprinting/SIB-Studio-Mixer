"""Post-generation Studio Finisher: inter-stem unmasking, section bloom, adaptive mastering & report.

Runs automatically as the final pipeline stage after beat generation (when
`design["studio_finisher"] == 1` or explicitly configured in `plan["finisher"]`),
and can also be invoked standalone on any beat plan, stereo array, or WAV file:

    audio, report = finisher.finish_plan(plan, sr=44100)
    audio, report = finisher.finish_audio(raw_mix, sr, profile="nashville_warm")
    out_wav, report = finisher.finish_wav("draft.wav", "mastered.wav", profile="auto")

Legacy `.sibbeat.json` files without `studio_finisher` remain bit-identical.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
from scipy import signal

from .. import analysis, dsp


@dataclass(frozen=True)
class Profile:
    """Studio mastering target & analog polish curve for a finishing profile."""
    key: str
    label: str
    description: str
    target_lufs: float
    ceiling_db: float
    # Relative 5-band dB target offsets vs mid reference (Sub, LowMid, Mid, Presence, Air)
    spectral_target: tuple[float, float, float, float, float]
    # Gentle 3-band multiband glue ratios (low, mid, high)
    mb_ratios: tuple[float, float, float]
    mb_thresholds: tuple[float, float, float]
    # Console / tape glue saturation
    sat_mode: str
    sat_drive_db: float
    sat_mix: float
    # High-frequency harmonic sheen & sub warmth (micro-doses)
    air_exciter: float
    sub_enhance: float
    # Mastering Mid/Side upper width (> 300 Hz) and Hook/Chorus bloom
    master_width: float
    chorus_lift_db: float
    chorus_width_boost: float
    # Extra vocal-pocket Mid dip (dB, negative) for Vocal-Ready mode
    vocal_pocket_db: float = 0.0


PROFILES: dict[str, Profile] = {
    "nashville_warm": Profile(
        key="nashville_warm",
        label="Nashville Warm",
        description="Keeps the acoustic attack clear and opens up the guitars in the chorus.",
        target_lufs=-11.6,
        ceiling_db=-1.4,
        spectral_target=(+0.8, +0.2, 0.0, -1.6, -4.5),
        mb_ratios=(1.55, 1.40, 1.55),
        mb_thresholds=(-20.0, -18.0, -21.0),
        sat_mode="tape",
        sat_drive_db=2.6,
        sat_mix=0.16,
        air_exciter=0.04,
        sub_enhance=0.0,
        master_width=1.08,
        chorus_lift_db=0.85,
        chorus_width_boost=0.12,
    ),
    "radio_gloss": Profile(
        key="radio_gloss",
        label="Radio Gloss",
        description="A brighter pop mix with controlled bass and a wider chorus.",
        target_lufs=-10.8,
        ceiling_db=-1.4,
        spectral_target=(+1.8, -0.3, 0.0, -0.9, -3.2),
        mb_ratios=(1.65, 1.45, 1.70),
        mb_thresholds=(-19.5, -17.5, -20.0),
        sat_mode="tape",
        sat_drive_db=2.2,
        sat_mix=0.14,
        air_exciter=0.07,
        sub_enhance=0.05,
        master_width=1.11,
        chorus_lift_db=0.95,
        chorus_width_boost=0.14,
    ),
    "modern_punch": Profile(
        key="modern_punch",
        label="Modern Punch",
        description="Keeps kick attacks clear and brings out the upper harmonics of the 808.",
        target_lufs=-10.4,
        ceiling_db=-1.4,
        spectral_target=(+3.2, -0.4, 0.0, -1.2, -3.8),
        mb_ratios=(1.75, 1.50, 1.75),
        mb_thresholds=(-18.5, -17.5, -20.0),
        sat_mode="tube",
        sat_drive_db=2.4,
        sat_mix=0.15,
        air_exciter=0.05,
        sub_enhance=0.11,
        master_width=1.07,
        chorus_lift_db=0.80,
        chorus_width_boost=0.10,
    ),
    "analog_tape": Profile(
        key="analog_tape",
        label="Analog Tape",
        description="A warm midrange and softer high end for boom bap, lo-fi and West Coast beats.",
        target_lufs=-11.4,
        ceiling_db=-1.4,
        spectral_target=(+1.6, +0.6, 0.0, -2.0, -5.5),
        mb_ratios=(1.55, 1.45, 1.60),
        mb_thresholds=(-20.0, -18.5, -21.5),
        sat_mode="tape",
        sat_drive_db=3.4,
        sat_mix=0.22,
        air_exciter=0.0,
        sub_enhance=0.04,
        master_width=1.05,
        chorus_lift_db=0.65,
        chorus_width_boost=0.08,
    ),
    "vocal_ready": Profile(
        key="vocal_ready",
        label="Vocal-Ready",
        description="Leaves space in the center of the mix for a lead vocal.",
        target_lufs=-13.2,
        ceiling_db=-1.4,
        spectral_target=(+1.2, -0.4, 0.0, -2.2, -4.4),
        mb_ratios=(1.50, 1.40, 1.55),
        mb_thresholds=(-21.0, -19.0, -21.5),
        sat_mode="tape",
        sat_drive_db=2.0,
        sat_mix=0.12,
        air_exciter=0.03,
        sub_enhance=0.0,
        master_width=1.09,
        chorus_lift_db=0.60,
        chorus_width_boost=0.09,
        vocal_pocket_db=-1.6,
    ),
}

CHOICES: dict[str, tuple[str, str]] = {
    "auto": ("Auto (match genre)", "Automatically choose the ideal studio finishing chain for this genre and band."),
    **{k: (p.label, p.description) for k, p in PROFILES.items()},
    "off": ("Bypass (raw bus mix)", "Skip the post-generation Studio Finisher and use the basic legacy master."),
}

_BANDS = (
    ("Sub", 35.0, 95.0, 65.0),
    ("Low-Mid", 95.0, 280.0, 180.0),
    ("Mid", 280.0, 1400.0, 700.0),
    ("Presence", 1400.0, 5200.0, 2900.0),
    ("Air", 5200.0, 14500.0, 9500.0),
)


@dataclass
class MixMetrics:
    lufs: float
    true_peak_db: float
    crest_db: float
    correlation: float
    stereo_width: float
    bands_db: dict[str, float]


@dataclass
class FinishingReport:
    profile: str
    profile_label: str
    before: MixMetrics
    after: MixMetrics
    eq_moves: list[tuple[str, float, float]] = field(default_factory=list)  # (band_name, freq_hz, gain_db)
    stem_moves: list[str] = field(default_factory=list)
    chorus_bloom_db: float = 0.0
    gain_db: float = 0.0
    pre_limit_db: float = 0.0

    def summary(self) -> str:
        eq_txt = ", ".join(f"{name} {g:+.1f} dB" for name, _, g in self.eq_moves if abs(g) >= 0.25) or "flat (balanced)"
        bloom_txt = f"+{self.chorus_bloom_db:.1f} dB chorus bloom" if self.chorus_bloom_db > 0 else "no extra chorus gain"
        rides = "Peak rides · " + ", ".join(self.stem_moves) + "\n" if self.stem_moves else ""
        if self.pre_limit_db:
            rides += (f"Drum attack · {self.pre_limit_db:+.1f} dB before soft clipping, "
                      f"{self.gain_db - self.pre_limit_db:+.1f} dB into the limiter\n")
        return (
            f"Studio Finisher · {self.profile_label}\n{rides}"
            f"Loudness: {self.before.lufs:.1f} → {self.after.lufs:.1f} LUFS  |  "
            f"True Peak: {self.after.true_peak_db:.1f} dBTP  |  "
            f"Punch (Crest): {self.after.crest_db:.1f} dB\n"
            f"Stereo Width: {self.before.stereo_width:.0%} → {self.after.stereo_width:.0%}  "
            f"(Corr {self.after.correlation:+.2f})  |  {bloom_txt}\n"
            f"Adaptive EQ: {eq_txt}"
        )


# ---------------------------------------------------------------- configuration

def config(plan: dict) -> dict:
    """Return normalized finisher settings for a plan without mutating it."""
    saved = plan.get("finisher") if isinstance(plan, dict) else None
    if isinstance(saved, dict):
        profile = saved.get("profile", "auto")
        if profile not in CHOICES:
            profile = "auto"
        return {
            "profile": profile,
            "chorus_bloom": bool(saved.get("chorus_bloom", True)),
            "unmask": bool(saved.get("unmask", True)),
        }
    return {"profile": "auto", "chorus_bloom": True, "unmask": True}


def active(plan: dict) -> bool:
    """True when this plan runs through the post-generation Studio Finisher pipeline."""
    if not isinstance(plan, dict):
        return False
    saved = plan.get("finisher")
    if isinstance(saved, dict) and "profile" in saved:
        return saved["profile"] != "off"
    design = plan.get("design") or {}
    return design.get("studio_finisher") == 1


def resolve_profile(plan: dict | None, requested: str = "auto", *, style: str | None = None) -> Profile:
    """Resolve 'auto' to the studio mastering profile matched to genre & instrumentation."""
    if requested in PROFILES:
        return PROFILES[requested]
    st = (style or (plan or {}).get("style") or "").lower()
    is_anthem = bool(((plan or {}).get("rap") or {}).get("color") == "anthem")
    if st == "country":
        return PROFILES["nashville_warm"]
    if is_anthem or st in ("pop", "rnb", "pluggnb"):
        return PROFILES["radio_gloss"]
    if st in ("boombap", "lofi", "westcoast"):
        return PROFILES["analog_tape"]
    return PROFILES["modern_punch"]


def change(plan: dict, *, profile: str | None = None, chorus_bloom: bool | None = None,
           unmask: bool | None = None) -> dict:
    """Return a copy of `plan` with updated Studio Finisher settings."""
    cfg = config(plan)
    if profile is not None:
        if profile not in CHOICES:
            raise ValueError(f"Unknown Studio Finisher profile: {profile}")
        cfg["profile"] = profile
    if chorus_bloom is not None:
        cfg["chorus_bloom"] = bool(chorus_bloom)
    if unmask is not None:
        cfg["unmask"] = bool(unmask)
    design = dict(plan.get("design") or {})
    if cfg["profile"] != "off":
        design["studio_finisher"] = 1
    return dict(plan, finisher=cfg, design=design)


# ---------------------------------------------------------------- analysis

def _st(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, np.float32)
    if x.ndim == 2 and x.shape[1] == 1:
        x = x[:, 0]
    return np.stack([x, x], 1) if x.ndim == 1 else x


def _band_profile(x: np.ndarray, sr: int, *, spread=False) -> dict[str, float]:
    """Measure relative 5-band spectral energy (dB) on an active audio slice."""
    x = _st(x)
    # A master can run for several minutes. Read bounded windows across
    # the song instead of allocating a second full-length mono file.
    if len(x) < 512:
        return {name: -60.0 for name, *_ in _BANDS}
    # Cap analysis window at 18 seconds for fast desktop & mobile execution.
    max_n = int(18 * sr)
    if not spread and len(x) > max_n:
        start = (len(x) - max_n) // 2
        x = x[start:start + max_n]
    n_fft = 4096
    hop = 2048
    win = np.hanning(n_fft).astype(np.float32)
    frames = max(1, (len(x) - n_fft) // hop + 1)
    power = np.zeros(n_fft // 2 + 1, dtype=np.float64)
    if spread:
        count = min(frames, 128)
        # Stratify rather than landing a fixed interval on the same beat
        # every bar. Both ends are always represented.
        u = np.arange(count)
        points = u+(.5-(u*.618034 % 1.))*.82
        points[0], points[-1] = 0., count-1
        offsets = np.rint(points * max(0, len(x)-n_fft) / max(1, count-1)).astype(int)
    else:
        offsets = range(0, min(frames, 128)*hop, hop)
    for start in offsets:
        if spread:
            # Attribute a wide pad or cymbal to its actual band even when
            # its side information disappears on a mono fold-down.
            seg = x[start:start+n_fft, :2]
            if len(seg) < n_fft:
                seg = np.pad(seg, ((0, n_fft-len(seg)), (0, 0)))
            spec = np.fft.rfft(seg*win[:, None], axis=0)
            power += (spec.real**2 + spec.imag**2).mean(axis=1)
            continue
        seg = x[start:start+n_fft].mean(axis=1)
        if len(seg) < n_fft:
            seg = np.pad(seg, (0, n_fft - len(seg)))
        spec = np.fft.rfft(seg * win)
        power += (spec.real ** 2 + spec.imag ** 2)
    power /= max(1, min(frames, 128))
    if spread:
        power *= 2./(n_fft*np.dot(win, win))
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    out: dict[str, float] = {}
    for name, lo, hi, _ in _BANDS:
        hi_c = min(hi, sr * 0.47)
        mask = (freqs >= lo) & (freqs <= hi_c)
        # Per-octave integrated energy: flat (0 dB across bands) on pink-spectrum music!
        octaves = max(0.25, float(np.log2(max(hi_c, lo * 1.1) / lo)))
        e = float(np.sum(power[mask])) / octaves if np.any(mask) else 1e-14
        out[name] = 10.0 * np.log10(max(e, 1e-14))
    return out


def analyze_mix(audio: np.ndarray, sr: int) -> MixMetrics:
    """Measure loudness, true peak, punch (crest), stereo width, correlation, and 5-band tone."""
    x = _st(audio)
    if not len(x):
        return MixMetrics(-60.0, -60.0, 0.0, 1.0, 0.0, {name: -60.0 for name, *_ in _BANDS})
    # Report the whole print. A short grab from the middle can miss an
    # intro peak or measure a quiet bridge as if it were the whole mix.
    lufs = float(analysis.integrated_lufs(x, sr))
    tp = float(analysis.true_peak_db(x, sr))
    left = right = joint = pk = 0.
    for a in range(0, len(x), 65536):
        block = x[a:a+65536]
        l, r = block[:, 0], block[:, 1]
        left += float(np.sum(l*l, dtype=np.float64))
        right += float(np.sum(r*r, dtype=np.float64))
        joint += float(np.sum(l*r, dtype=np.float64))
        pk = max(pk, float(np.max(np.abs(block))))
    rms = np.sqrt((left+right)/(2*len(x)))
    crest = float(20.*np.log10(pk/rms)) if rms > 1e-7 else 0.
    denom = np.sqrt(left*right)
    corr = float(np.clip(joint/denom, -1., 1.)) if denom > 1e-12 else 1.
    mid_e = np.sqrt(max(0., left+right+2*joint))
    side_e = np.sqrt(max(0., left+right-2*joint))
    width = float(np.clip(2*side_e/max(mid_e+side_e, 1.e-8), 0., 1.))
    return MixMetrics(
        lufs=round(lufs, 2),
        true_peak_db=round(tp, 2),
        crest_db=round(crest, 2),
        correlation=round(corr, 3),
        stereo_width=round(width, 3),
        bands_db=_band_profile(x, sr, spread=True),
    )


# ---------------------------------------------------------------- Stage 1: Inter-stem surgical polish

def _eq(x: np.ndarray, sr: int, *bands: tuple[str, float, float, float]) -> np.ndarray:
    return dsp.eq_bands(x, sr, [dict(type=t, freq=f, gain=g, q=q, enabled=True) for t, f, g, q in bands])


def _ms_eq(a: np.ndarray, sr: int, mid_bands=(), side_bands=()) -> np.ndarray:
    a = _st(a)
    mid = ((a[:, 0] + a[:, 1]) * 0.5)[:, None]
    side = ((a[:, 0] - a[:, 1]) * 0.5)[:, None]
    if mid_bands:
        mid = _eq(mid, sr, *mid_bands)
    if side_bands:
        side = _eq(side, sr, *side_bands)
    out = np.empty((len(a), 2), np.float32)
    np.add(mid, side, out=out[:, :1])
    np.subtract(mid, side, out=out[:, 1:])
    return out


def polish_stem(part: str, audio: np.ndarray, sr: int, plan: dict, *, score: dict | None = None) -> np.ndarray:
    """Legacy per-stem unmasking for takes saved before measured automation.

    Runs inside `process_stems()` so streaming `render_mix()`, cached
    `master_from_processed()`, and `mixdown()` stay 100% bit-identical.
    """
    if not active(plan) or audio is None or not len(audio):
        return audio
    cfg = config(plan)
    if not cfg.get("unmask", True):
        return audio
    a = _st(audio)
    if part == "bass":
        # Carve a surgical kick-fundamental pocket in the bass so kick punch & bass glue cleanly.
        is_808 = plan.get("sounds", {}).get("bass", "").endswith("808")
        kick_hz = 56.0 if is_808 else 68.0
        harm_hz = 135.0 if is_808 else 780.0
        return _eq(
            a, sr,
            ("peak", kick_hz, -1.4, 2.2),
            ("peak", harm_hz, +0.9 if is_808 else +0.8, 1.3),
        )

    if part in ("chords", "counter"):
        # Compute the lead melody's exact center frequency from the arranged score
        # and carve a transparent Mid-only pocket so the lead floats effortlessly in front!
        mel_notes = (score or {}).get("melody") or plan.get("melody") or ()
        if not mel_notes:
            return a
        pitches = sorted(int(n[2]) for n in mel_notes if len(n) >= 3)
        if not pitches:
            return a
        med_midi = pitches[len(pitches) // 2]
        lead_hz = float(np.clip(440.0 * (2.0 ** ((med_midi - 69.0) / 12.0)), 320.0, 2200.0))
        # Carve gently at the lead's primary harmonic presence (2x fundamental, clamped 650–2900 Hz)
        pocket_hz = float(np.clip(lead_hz * 2.0, 650.0, min(2900.0, sr * 0.35)))
        cut = -1.6 if part == "chords" else -1.1
        side_air = +0.7 if part == "chords" else +0.5
        return _ms_eq(
            a, sr,
            mid_bands=[("peak", pocket_hz, cut, 1.25)],
            side_bands=[("highshelf", min(7500.0, sr * 0.38), side_air, 0.7)],
        )

    return a


# ---------------------------------------------------------------- Stage 2: Dynamic Section Bloom

def apply_section_bloom(x: np.ndarray, sr: int, sections: list | tuple, sps: float,
                        profile: Profile, *, is_loop: bool = False) -> tuple[np.ndarray, float]:
    """Stage 2: smooth macro-dynamic lift & stereo width bloom on Hook/Chorus sections."""
    x = _st(x)
    if is_loop or not sections or len(x) < sr or profile.chorus_lift_db <= 0.0:
        return x, 0.0

    n = len(x)
    step_s = sps * sr
    # Build piecewise target gain (dB) and side-width scale per section
    gain_db = np.zeros(n, dtype=np.float32)
    side_mul = np.ones(n, dtype=np.float32)

    hook_count = sum(1 for s in sections if s[0] == "Hook")
    hook_seen = 0
    pos = 0
    for name, bars, *_ in sections:
        a = round(pos * step_s)
        b = min(n, round((pos + bars * 16) * step_s))
        pos += bars * 16
        if b <= a:
            continue
        if name == "Hook":
            hook_seen += 1
            is_final = hook_count > 1 and hook_seen == hook_count
            g = profile.chorus_lift_db + (0.30 if is_final else 0.0)
            w = 1.0 + profile.chorus_width_boost + (0.04 if is_final else 0.0)
        elif name == "Verse":
            g = -0.45
            w = 0.95
        elif name == "Pre-Hook":
            g = -0.15
            w = 1.00
        elif name == "Bridge":
            g = -0.45
            w = 1.05
        else:
            g = 0.0
            w = 1.00
        gain_db[a:b] = g
        side_mul[a:b] = w

    # Smooth transitions with ~180 ms moving-average ramp (zero clicks, musical swell!)
    ramp = max(1, round(0.18 * sr))
    if ramp > 1 and n > ramp * 2:
        kernel = np.ones(ramp, dtype=np.float32) / ramp
        # Fast cumulative-sum box filter
        def _smooth(arr: np.ndarray) -> np.ndarray:
            pad = np.pad(arr, (ramp // 2, ramp - 1 - ramp // 2), mode="edge")
            cs = np.cumsum(pad, dtype=np.float64)
            cs = np.concatenate(([0.0], cs))
            return ((cs[ramp:] - cs[:-ramp]) / ramp).astype(np.float32)

        gain_db = _smooth(gain_db)
        side_mul = _smooth(side_mul)

    lin_gain = (10.0 ** (gain_db / 20.0))[:, None]
    mid = 0.5 * (x[:, 0] + x[:, 1])
    side = 0.5 * (x[:, 0] - x[:, 1])
    # Only widen the upper side frequencies (> 280 Hz) so low end stays rock-solid mono!
    low_side = dsp.lowpass(side[:, None], sr, 280.0, order=2)[:, 0]
    hi_side = side - low_side
    side_out = low_side + hi_side * side_mul

    out = np.empty_like(x)
    np.add(mid, side_out, out=out[:, 0])
    np.subtract(mid, side_out, out=out[:, 1])
    out *= lin_gain
    return out, float(profile.chorus_lift_db)


def _section_moves(x, sr, sections, sps, profile, *, meter=None):
    """Plan lifts against the verses we actually have, including later hooks.

    A naturally emphatic chorus can already be louder than the desired lift.
    Keep the contrast it has instead of driving the limiter even harder. The
    first/last anchor of each run defines a short ramp between sections.
    """
    ranges = []
    verses = []
    pos = 0
    for role, bars, *_ in sections:
        start = round(pos*16*sps*sr)
        pos += bars
        end = min(len(x), round(pos*16*sps*sr))
        if end <= start:
            continue
        role = "Hook" if role == "Chorus" else role
        loud = -70.
        if role in ("Intro", "Hook", "Verse", "Outro"):
            loud = meter.loud(start, end) if meter else analysis.integrated_lufs(x[start:end], sr)
        if role == "Verse" and loud > -55:
            verses.append(loud)
        ranges.append((start, end, role, loud))
    hooks = [a for a, b, role, loud in ranges if role == "Hook" and loud > -55]
    if not hooks:
        return None
    verse = np.median(verses) if verses else None
    # A loud isolated pick can give away the impact of the band entering.
    # Compare bookends to the recorded song. A quiet intro stays as played.
    hook = np.median([v for _, _, role, v in ranges if role == "Hook" and v > -55])
    edge = min(hook-2.8, verse-1.4) if verse is not None else hook-2.8
    points, levels, widths = [], [], []
    for a, b, role, loud in ranges:
        db, width = 0., 1.
        if role == "Hook" and loud > -55:
            final = len(hooks) > 1 and a == hooks[-1]
            bloom = profile.chorus_lift_db + (.30 if final else 0.)
            if verse is not None:
                # About 2–3 dB leaves room for the snare and a sung line.
                # Reduce the added level only, never flatten the performance.
                bloom = min(bloom, max(0., 2.45 + (.3 if final else 0.) - (loud-verse)))
            db = bloom
            width += profile.chorus_width_boost + (.04 if final else 0.)
        elif role in ("Bridge", "Verse"):
            db = -.35
            width = .96 if role == "Verse" else 1.04
        elif role == "Pre-Hook":
            db = -.15
        ramp = min(round(.09*sr), (b-a-1)//2)
        points.extend((a+ramp, b-1-ramp))
        if role in ("Intro", "Outro") and loud > edge:
            # A shallow, continuous pickup or release across the phrase.
            dip = max(-1.8, edge-loud)
            ends = (dip, dip*.6)
            levels.extend(ends if role == "Intro" else ends[::-1])
        else:
            levels.extend((db, db))
        widths.extend((width, width))
    if meter is not None:
        meter.shape(ranges, levels)
    if ranges[-1][1] < len(x):  # return to unity for the effect tails
        points.append(min(len(x)-1, ranges[-1][1]+round(.09*sr)))
        levels.append(0.)
        widths.append(1.)
    return points, levels, widths


def _spatial_mix(x, sr, cutoff, *, width=1., moves=None):
    """Stereo-linked level and upper side width in bounded blocks.

    Keep the filter state at block boundaries. Input is a private floating
    point master, never a cached instrument or the artist's original file.
    """
    sos = dsp.biquad_sos("lowpass", cutoff, sr)
    state = np.zeros((len(sos), 2), np.float64)
    for start in range(0, len(x), 65536):
        block = x[start:start+65536]
        mid = .5*(block[:, 0]+block[:, 1])
        side = .5*(block[:, 0]-block[:, 1])
        low, state = signal.sosfilt(sos, side, zi=state)
        low = low.astype(np.float32)
        if moves is not None:
            points, levels, widths = moves
            frame = np.arange(start, start+len(block))
            width = np.interp(frame, points, widths).astype(np.float32)
            gain = np.interp(frame, points, levels).astype(np.float32)
        side = low + (side-low)*width
        np.add(mid, side, out=block[:, 0])
        np.subtract(mid, side, out=block[:, 1])
        if moves is not None:
            block *= np.power(10., gain/20.)[:, None]


# ---------------------------------------------------------------- Stage 3: Adaptive Spectral Balance

def _active_sample(x: np.ndarray, sr: int, sections: list | tuple | None, sps: float | None,
                   is_loop: bool) -> np.ndarray:
    """Extract up to 24 s of active Hook/Verse audio for accurate mastering analysis."""
    if is_loop or not sections or not sps:
        return x[:min(len(x), int(24 * sr))]
    chunks = []
    bar = 0
    for name, bars, *_ in sections:
        a = int(bar * 16 * sps * sr)
        b = min(len(x), int((bar + bars) * 16 * sps * sr))
        if name in ("Hook", "Verse") and b > a:
            chunks.append(x[a:b])
        bar += bars
    if not chunks:
        return x[:min(len(x), int(24 * sr))]
    width = max(1, int(24 * sr / len(chunks)))
    parts = [c[max(0, (len(c) - width) // 2):max(0, (len(c) - width) // 2) + width] for c in chunks]
    cat = np.concatenate(parts, axis=0)
    return cat if len(cat) >= int(1.5 * sr) else x[:min(len(x), int(24 * sr))]


# These are centres of broad ranges in dB per octave relative to the mid band.
# They are mix decisions, not measurements of any artist's recordings. A closed
# acoustic top and a sustained 808 should not be steered to a flat pink curve.
_BALANCE = {
    "nashville_warm": (2.5, .9, 0., -7.4, -10.6),
    "radio_gloss": (3.6, .6, 0., -6.2, -9.3),
    "modern_punch": (5.2, .2, 0., -6.8, -9.4),
    "analog_tape": (2.9, 1., 0., -8.3, -12.6),
    "vocal_ready": (3.4, .5, 0., -8.2, -11.1),
}


def _tone_move(name, observed, target):
    """Return a restrained correction, leaving a healthy range untouched."""
    margin = 1.45 if name in ("Sub", "Air") else 1.
    excess = abs(target-observed)-margin
    if excess <= 0.:
        return 0.
    if observed > target:
        return -min(2., excess*.48)
    # A band that contains only room noise or dust from the samples is
    # intentional space. Do not boost it to compensate for a missing part.
    if observed < -28.:
        return 0.
    limit = 1.15 if name in ("Sub", "Air") else 1.75
    return min(limit, excess*.42)*min(1., (observed+28.)/6.)


def _adaptive_spectral_eq(x: np.ndarray, sr: int, ref_audio: np.ndarray,
                          profile: Profile, *, spread=False) -> tuple[np.ndarray, list[tuple[str, float, float]]]:
    """Stage 3: gently correct tonal imbalances against the profile's studio reference curve."""
    measured = _band_profile(ref_audio, sr, spread=spread)
    mid_ref = measured["Mid"]
    if mid_ref < -55.0:
        return x, []

    bands_to_apply = []
    moves: list[tuple[str, float, float]] = []
    for idx, (name, _, _, center_hz) in enumerate(_BANDS):
        if name == "Mid":
            continue
        if center_hz >= sr * 0.44:
            continue
        rel = measured[name] - mid_ref
        if spread:
            gain_db = _tone_move(name, rel, _BALANCE[profile.key][idx])
        else:
            # Retain the original curve for sessions saved before 1.34.
            diff = (profile.spectral_target[idx] - rel) * .40
            gain_db = float(np.clip(diff, -2., 2.))
        if abs(gain_db) < 0.25:
            continue
        if name == "Sub":
            btype, q = "lowshelf", 0.72
        elif name == "Air":
            btype, q = "highshelf", 0.70
        else:
            btype, q = "peak", 0.85
        bands_to_apply.append(dict(type=btype, freq=center_hz, gain=round(gain_db, 2), q=q, enabled=True))
        moves.append((name, center_hz, round(gain_db, 2)))

    if not bands_to_apply:
        return x, []
    return dsp.eq_bands(x, sr, bands_to_apply), moves


# ---------------------------------------------------------------- Stage 4 & 5: Master Polish & Limiting

def _drum_master(plan):
    """Keep a stable bus through fader rides, individual edits and A/B checks."""
    from . import director_rhythm, voices
    d = plan.get("director")
    return (isinstance(d, dict) and d.get("version") == 1 and d.get("pocket") == 2
            and d.get("mode") != "classic" and not d.get("preserve")
            and plan.get("style") in director_rhythm._STYLES
            and plan.get("flow") != "classic"
            and not any(plan.get(k) for k in ("vocal_fit", "vocal_hook", "reference",
                                             "instrument_clip", "songbook", "sketch"))
            and not voices.vocal_parts(plan))


def _split_gain(x, gain_db, ceiling, drive):
    """Share planned makeup across the oversampled knee and the final limiter.

    When the limiter takes several dB off every kick, the sustained note
    underneath can emerge louder than the kick itself. Allow a brief crest
    to round over first. Keep sustained levels lower and avoid chasing one
    stray peak. Use the same small programme sample as the loudness meter.
    """
    if gain_db <= 0. or not len(x):
        return gain_db, 0.
    # Bound the extra memory and work even on a long unsectioned render.
    window = x[::max(1, (len(x)+131071)//131072)]
    peaks = np.max(np.abs(window), axis=1)
    body, crest = 20.*np.log10(np.maximum(np.percentile(peaks, (99., 99.9)), 1.e-9))
    excess = crest + drive + gain_db - ceiling
    room = min(10.5, -1.7-body-drive, 2.7-crest-drive)
    if excess <= 0. or room <= 0.:
        return gain_db, 0.
    # A small reserve reduces sustained distortion when the kick is tall.
    # The two stages together must never add more than the requested gain.
    total = max(0., gain_db - min(1.4, .32*excess))
    return float(total), float(min(total, room))


def finish_master(x: np.ndarray, sr: int, plan: dict | None, sections: list | tuple | None = None,
                  sps: float | None = None, *, target_lufs: float | None = None,
                  sweeps_applied: bool = False, return_gain: bool = False,
                  return_report: bool = False, profile_override: str | None = None,
                  chorus_bloom: bool | None = None, spectral_balance: bool = True):
    """Run the complete 4-stage Studio Finisher mastering pipeline on a summed stereo mix."""
    from . import auto_mix, mixing as M, studio_depth

    measured = plan is None or auto_mix.supported(plan)
    cfg = config(plan) if plan else {"profile": "auto", "chorus_bloom": True, "unmask": True}
    prof_key = profile_override or cfg["profile"]
    profile = resolve_profile(plan, prof_key)
    use_bloom = cfg["chorus_bloom"] if chorus_bloom is None else bool(chorus_bloom)
    guide = None
    if measured and plan and (plan.get("design") or {}).get("session_mix") == 1:
        from . import session_finish
        guide = session_finish.targets(plan, profile)
    is_loop = bool(plan and plan.get("length") in ("loop", "loop8") and not plan.get("custom_sections"))

    # Match loop exact length if needed (same seam safety as mixing.master)
    if plan and sections is not None and sps is not None:
        x = M.finish_length(x, sr, plan, sections, sps, final=False)
    x = dsp.remove_dc(_st(x), sr)
    x = dsp.highpass(x, sr, 26.0, order=4)

    if not sweeps_applied and plan and sections is not None and sps is not None:
        x = M.apply_section_sweeps(x, sr, plan, sections, sps)

    if return_report:
        before_metrics = analyze_mix(x, sr)

    # Stage 2: Dynamic Section Bloom (Chorus lift + stereo bloom on full songs)
    bloom_db = 0.0
    if use_bloom and sections and sps and not is_loop:
        if measured:
            meter = session_finish.sections(x, sr, guide) if guide else None
            moves = _section_moves(x, sr, sections, sps, profile, meter=meter)
            if moves is not None:
                _spatial_mix(x, sr, 280., moves=moves)
                bloom_db = max(moves[1])
        else:
            x, bloom_db = apply_section_bloom(x, sr, sections, sps, profile, is_loop=is_loop)

    # Phase-coherent mono bass tightening (< 115 Hz)
    mid = (x[:, 0] + x[:, 1]) * 0.5
    side_raw = (x[:, 0] - x[:, 1]) * 0.5
    if plan and studio_depth.active(plan):
        side = studio_depth.center_bass(side_raw, sr)
    else:
        side = side_raw - dsp.lowpass(side_raw[:, None], sr, 115.0, order=4)[:, 0]
    x = np.empty((len(mid), 2), dtype=np.float32)
    np.add(mid, side, out=x[:, 0])
    np.subtract(mid, side, out=x[:, 1])
    del mid, side, side_raw

    # Stage 3: Adaptive 5-Band Spectral Balance EQ
    eq_moves: list[tuple[str, float, float]] = []
    if spectral_balance and not measured:
        ref_eq = _active_sample(x, sr, sections, sps, is_loop)
        x, eq_moves = _adaptive_spectral_eq(x, sr, ref_eq, profile)
        del ref_eq

    # Optional Vocal-Ready extra Mid vocal pocket carve
    if profile.vocal_pocket_db < 0.0:
        x = _ms_eq(x, sr, mid_bands=[("peak", min(2400.0, sr * 0.35), profile.vocal_pocket_db, 0.9)])

    # Stage 4: Analog Studio Bus Polish (3-Band Multiband Glue + Console/Tape Saturation + Sheen + M/S Width)
    mb_bands = [
        dict(threshold_db=profile.mb_thresholds[0], ratio=profile.mb_ratios[0], attack_ms=28.0, release_ms=135.0, gain_db=0.0),
        dict(threshold_db=profile.mb_thresholds[1], ratio=profile.mb_ratios[1], attack_ms=22.0, release_ms=115.0, gain_db=0.0),
        dict(threshold_db=profile.mb_thresholds[2], ratio=profile.mb_ratios[2], attack_ms=14.0, release_ms=90.0, gain_db=0.0),
    ]
    x = dsp.multiband_compressor(x, sr, low_xover=185.0, high_xover=min(3800.0, sr * 0.38), bands=mb_bands)

    if profile.sub_enhance > 0.0:
        x = dsp.bass_enhancer(x, sr, freq=88.0, drive_db=9.0, amount=profile.sub_enhance)
    if profile.sat_mix > 0.0:
        x = dsp.saturation(x, sr, drive_db=profile.sat_drive_db, mode=profile.sat_mode, mix=profile.sat_mix)
    if profile.air_exciter > 0.0 and sr >= 22050:
        x = dsp.exciter(x, sr, freq=min(4800.0, sr * 0.35), drive_db=7.5, amount=profile.air_exciter)

    # Mastering Mid/Side upper width polish (> 300 Hz only, preserving rock-solid low end)
    if measured and abs(profile.master_width-1.) > .005:
        _spatial_mix(x, sr, 300., width=profile.master_width)
    elif abs(profile.master_width - 1.0) > 0.005:
        mid = 0.5 * (x[:, 0] + x[:, 1])
        side = 0.5 * (x[:, 0] - x[:, 1])
        lo_s = dsp.lowpass(side[:, None], sr, 300.0, order=2)[:, 0]
        hi_s = side - lo_s
        side_out = lo_s + hi_s * profile.master_width
        x = np.empty_like(x)
        np.add(mid, side_out, out=x[:, 0])
        np.subtract(mid, side_out, out=x[:, 1])
        del mid, side, lo_s, hi_s, side_out

    # Include the sub enhancer, saturation, compressor and upper width
    # in the reading. A naturally bright kit rarely needs more air.
    if spectral_balance and measured:
        if guide:
            x, eq_moves = session_finish.equalize(x, sr, guide)
            if not is_loop and profile.vocal_pocket_db >= 0. and not plan.get("vocal_fit"):
                from . import voices
                if not voices.vocal_parts(plan):
                    detail = session_finish.center_detail(x, sr, guide)
                    if detail:
                        eq_moves.append(("Center detail up to", 1800., detail))
                    if prof_key == "auto" and cfg["unmask"]:
                        upper = session_finish.upper_detail(x, sr, guide, plan)
                        if upper:
                            eq_moves.append(("Upper detail up to", *upper))
        else:
            x, eq_moves = _adaptive_spectral_eq(x, sr, x, profile, spread=True)

    # Stage 5: Soft-Clip Transient Control, Hook-Weighted LUFS Calibration & True-Peak Protection
    punch = (guide and prof_key == "auto" and cfg["unmask"] and target_lufs is None
             and sr >= 12000 and _drum_master(plan))
    drive, ceiling, early = 1.1, profile.ceiling_db, 0.
    if not punch:
        x = dsp.soft_clipper(x, sr, drive_db=drive, ceiling_db=-0.8)
    goal_lufs = float(target_lufs) if target_lufs is not None else profile.target_lufs
    try:
        if measured and (not sections or not sps or is_loop):
            # The start of a WAV can be entirely silent. Measure the actual
            # programme with the loudness gate before applying a gain.
            ref_lufs = x
        else:
            ref_lufs = _active_sample(x, sr, sections, sps, is_loop)
        lufs_now = analysis.integrated_lufs(ref_lufs, sr)
        gain_db = float(np.clip(goal_lufs - lufs_now - (drive if punch else 0.), -11.0, 12.0))
        if punch:
            gain_db, early = _split_gain(ref_lufs, gain_db, ceiling, drive)
    except Exception:
        gain_db = 0.0
    finally:
        ref_lufs = None

    if punch:
        x = dsp.soft_clipper(x, sr, drive_db=drive+early, ceiling_db=-0.8)
    if early:
        x = dsp.limiter(x, sr, ceiling_db=ceiling, input_gain_db=gain_db-early,
                        lookahead_ms=1.2, release_ms=78.)
    else:
        x = dsp.limiter(x, sr, ceiling_db=ceiling, input_gain_db=gain_db)
    x = np.asarray(x, np.float32)

    if plan and M.smooth_print(plan):
        M.smooth_loop(x, sr)
    else:
        x = dsp.apply_fade(x, fade_in=int(0.0006 * sr), fade_out=int((0.001 if is_loop else 0.05) * sr))

    if plan is None or (plan.get("design") or {}).get("print_dynamics") == 1:
        M._true_peak_finish(x, sr)
    else:
        peak = analysis.true_peak_db(x, sr)
        if peak > ceiling:
            x *= 10 ** ((ceiling - peak) / 20)
    out = np.asarray(x, np.float32)

    if return_report:
        after_metrics = analyze_mix(out, sr)
        report = FinishingReport(
            profile=profile.key,
            profile_label=profile.label,
            before=before_metrics,
            after=after_metrics,
            eq_moves=eq_moves,
            chorus_bloom_db=bloom_db,
            gain_db=round(gain_db, 2),
            pre_limit_db=round(early, 2),
        )
        if return_gain:
            return out, gain_db, report
        return out, report
    return (out, gain_db) if return_gain else out


# ---------------------------------------------------------------- Standalone Tool APIs

def finish_audio(audio: np.ndarray, sr: int, profile: str = "auto", *,
                 style: str | None = None, bpm: float | None = None,
                 sections: list | tuple | None = None, chorus_bloom: bool = True,
                 spectral_balance: bool = True, target_lufs: float | None = None) -> tuple[np.ndarray, FinishingReport]:
    """Standalone tool: finish and master any raw stereo audio buffer into a ready-to-go instrumental."""
    if not len(audio) or audio.ndim not in (1, 2) or (audio.ndim == 2 and audio.shape[1] not in (1, 2)):
        raise ValueError("Choose a non-empty mono or stereo recording.")
    if profile not in (*PROFILES, "auto"):
        raise ValueError("Choose a Studio Finisher profile or Auto.")
    pseudo_plan = {"style": style or "melodic_trap", "bpm": float(bpm or 120.0),
                   "length": "auto_song", "design": {"mix_pass": 1, "print_dynamics": 1}}
    sps = (15.0 / float(bpm)) if bpm else None
    return finish_master(
        audio, sr, pseudo_plan, sections, sps,
        target_lufs=target_lufs, sweeps_applied=True,
        return_report=True, profile_override=profile,
        chorus_bloom=chorus_bloom, spectral_balance=spectral_balance,
    )


def metrics_dict(plan: dict | None, audio: np.ndarray | None, sr: int, *, moves=()) -> dict:
    """Return JSON-serializable mastering telemetry & normalized 5-band spectrum for Desktop/Mobile UI."""
    cfg = config(plan) if plan else {"profile": "auto", "chorus_bloom": True, "unmask": True}
    is_on = active(plan) if plan else True
    prof = resolve_profile(plan, cfg["profile"])
    cur_key = cfg["profile"] if (is_on or (plan and plan.get("finisher"))) else "off"

    if audio is not None and len(audio):
        m = analyze_mix(audio, sr)
    else:
        m = MixMetrics(-60.0, -60.0, 0.0, 1.0, 0.0, {name: -60.0 for name, *_ in _BANDS})

    mid_db = m.bands_db.get("Mid", -30.0)
    band_rows = []
    targets = (_BALANCE[prof.key] if not plan or (plan.get("design") or {}).get("mix_pass") == 1
               else prof.spectral_target)
    if plan and (plan.get("design") or {}).get("session_mix") == 1:
        from . import session_finish
        targets = session_finish.targets(plan, prof) or targets
    for idx, (name, lo, hi, center_hz) in enumerate(_BANDS):
        db = float(m.bands_db.get(name, -60.0))
        rel = db - mid_db
        target_rel = float(targets[idx])
        norm = float(np.clip((rel + 22.) / 33., .06, .96)) if mid_db > -55.0 else .08
        target_norm = float(np.clip((target_rel + 22.) / 33., .06, .96))
        hz_lbl = f"{int(lo)}–{int(hi)} Hz" if hi < 1000 else f"{int(lo) if lo < 1000 else f'{lo/1000:.1f}k'}–{hi/1000:.1f}k"
        band_rows.append({
            "name": name,
            "hz": hz_lbl,
            "centerHz": center_hz,
            "db": round(db, 1),
            "relDb": round(rel, 1),
            "norm": round(norm, 3),
            "targetNorm": round(target_norm, 3),
        })

    return {
        "active": bool(is_on),
        "autoMix": bool((plan or {}).get("design", {}).get("mix_pass") == 1),
        "stemMoves": list(moves) if is_on and cfg["unmask"] else [],
        "profile": cur_key,
        "resolved": prof.key,
        "resolvedLabel": prof.label,
        "description": prof.description,
        "chorusBloom": bool(cfg["chorus_bloom"]),
        "unmask": bool(cfg["unmask"]),
        "targetLufs": prof.target_lufs,
        "ceilingDb": prof.ceiling_db,
        "chorusLiftDb": prof.chorus_lift_db,
        "chorusWidthBoost": round(prof.chorus_width_boost * 100),
        "lufs": round(m.lufs, 1),
        "truePeakDb": round(m.true_peak_db, 1),
        "crestDb": round(m.crest_db, 1),
        "stereoWidth": round(m.stereo_width * 100),
        "correlation": round(m.correlation, 2),
        "bands": band_rows,
    }


def match_before(audio, metrics, target_lufs):
    """Match a *private* Before preview to the displayed print, within headroom.

    Changes neither saved gain nor exports. Match downward freely but don't
    limit the original again to make a louder comparison.
    """
    if (not isinstance(target_lufs, (int, float)) or not -55 < target_lufs < 0
            or metrics["lufs"] <= -55.):
        return
    change = round(max(-14., min(4., target_lufs-metrics["lufs"], -1.5-metrics["truePeakDb"])), 1)
    if abs(change) < .1:
        return
    audio *= 10.**(change/20.)
    for key in ("lufs", "truePeakDb"):
        metrics[key] = round(metrics[key]+change, 1)
    for row in metrics["bands"]:
        row["db"] = round(row["db"]+change, 1)
    metrics["monitorTrimDb"] = change


def ab_bypass_mix(plan: dict, unit_proc: dict, fx_stem: np.ndarray | None, sr: int, sps: float,
                  mutes=None, samples=None) -> np.ndarray:
    """Bypass the full finishing chain. Old unit caches can include printed EQ."""
    from . import auto_mix, engine as E
    raw_plan = change(plan, profile="off")
    if not auto_mix.supported(plan) and active(plan) and config(plan)["unmask"]:
        return E.render_mix(raw_plan, sr, samples=samples, mutes=mutes)
    return E.master_from_processed(raw_plan, unit_proc, fx_stem, sr, sps, mutes=mutes)


def inspect_mix(plan: dict, audio: np.ndarray, sr: int, *, moves=(), readings=None) -> str:
    """Show the measurements already collected by the render worker where available."""
    data = readings or metrics_dict(plan, audio, sr, moves=moves)
    cfg = config(plan)
    lines = []
    if active(plan):
        label = data["resolvedLabel"]
        lines.append("Studio Finisher · " + (f"{label} (Auto)" if cfg["profile"] == "auto" else label))
        lines.append(data["description"])
        changes = data.get("stemMoves") or moves
        if cfg["unmask"] and data["autoMix"]:
            if changes:
                lines.append("Peak gain changes · " + " · ".join(changes))
            else:
                lines.append("Auto mix found no level changes to make.")
        elif cfg["unmask"]:
            lines.append("Kick and lead unmasking is on.")
        if cfg["chorus_bloom"] and plan.get("length") not in ("loop", "loop8"):
            lines.append("Chorus bloom is on.")
        lines.append(f"Active sections aim for {data['targetLufs']:.1f} LUFS with a {data['ceilingDb']:.1f} dBTP ceiling.")
    else:
        lines.append("Studio Finisher · Bypassed")
    lines.extend((
        "",
        f"Loudness {data['lufs']:.1f} LUFS  ·  True peak {data['truePeakDb']:.1f} dBTP",
        f"Crest factor {data['crestDb']:.1f} dB  ·  Stereo width {data['stereoWidth']}%  ·  Correlation {data['correlation']:+.2f}",
        "  |  ".join(f"{b['name']} {b['db']:.1f} dB" for b in data["bands"]),
    ))
    return "\n".join(lines)


def finish_plan(plan: dict, sr: int = 44100, *, profile: str | None = None,
                progress=None, mutes=None) -> tuple[np.ndarray, FinishingReport]:
    """Use the same streaming signal path as playback, including mix automation."""
    from . import engine as E
    target = change(plan, profile=profile) if profile else (
        plan if active(plan) else change(plan, profile="auto")
    )
    if not active(target):
        raise ValueError("Select a mastering profile to run the Studio Finisher.")
    return E.render_mix(target, sr, progress=progress, mutes=mutes, return_report=True)


def finish_wav(in_path: str | Path, out_path: str | Path | None = None, *,
               profile: str = "auto", style: str | None = None,
               target_lufs: float | None = None, spectral_balance: bool = True) -> tuple[Path, FinishingReport]:
    """Standalone CLI/file tool: master an existing WAV file through the Studio Finisher pipeline."""
    import soundfile as sf

    src = Path(in_path)
    dst = Path(out_path) if out_path else src.with_name(src.stem + "_mastered.wav")
    audio, sr = sf.read(str(src), dtype="float32", always_2d=True)
    finished, report = finish_audio(
        audio, int(sr), profile=profile, style=style,
        chorus_bloom=False, spectral_balance=spectral_balance, target_lufs=target_lufs,
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(dst), finished, int(sr), subtype="PCM_24")
    return dst, report


def _cli(argv: list[str] | None = None) -> int:
    import argparse
    import soundfile as sf

    parser = argparse.ArgumentParser(
        prog="sib-finisher",
        description="SIB Studio Finisher: post-generation mix & master finishing pipeline for beats and WAVs.",
    )
    parser.add_argument("input", help="Input .wav or .sibbeat.json file")
    parser.add_argument("-o", "--output", help="Output mastered .wav path (defaults to *_mastered.wav)")
    parser.add_argument("-p", "--profile", default="auto", choices=list(CHOICES),
                        help="Mastering profile (default: auto)")
    parser.add_argument("--style", default=None, help="Optional genre hint for WAV auto-profile selection")
    parser.add_argument("--lufs", type=float, default=None, help="Optional target LUFS override")
    args = parser.parse_args(argv)

    src = Path(args.input)
    if src.suffix.lower() == ".json" or src.name.lower().endswith(".sibbeat.json"):
        from . import engine as E
        plan = E.load_plan_json(str(src))
        audio, report = finish_plan(plan, sr=44100, profile=args.profile)
        dst = Path(args.output) if args.output else src.with_name(src.stem.replace(".sibbeat", "") + "_mastered.wav")
        sf.write(str(dst), audio, 44100, subtype="PCM_24")
    else:
        dst, report = finish_wav(src, args.output, profile=args.profile, style=args.style, target_lufs=args.lufs)
    print(f"Wrote: {dst}")
    print(report.summary())
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
