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
        description="Dynamic, warm 90s/modern Nashville studio finish with wide acoustic stereo bloom and smooth plate sheen.",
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
        description="Commercial pop & Post Malone streaming polish: wide shimmering chorus, silky top air, tight low end.",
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
        description="Hard-hitting Trap, Melodic Trap & Drill master with phone-ready 808 definition and crisp transient snap.",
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
        description="Warm vintage console glue for Boom Bap, Lo-Fi & West Coast: fat midrange, smooth highs, gentle tape weight.",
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
        description="Open-pocket instrumental master (-13.2 LUFS) with Mid vocal carving so vocals drop straight on top.",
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

    def summary(self) -> str:
        eq_txt = ", ".join(f"{name} {g:+.1f} dB" for name, _, g in self.eq_moves if abs(g) >= 0.25) or "flat (balanced)"
        bloom_txt = f"+{self.chorus_bloom_db:.1f} dB chorus bloom" if self.chorus_bloom_db > 0 else "loop/flat dynamics"
        return (
            f"Studio Finisher · {self.profile_label}\n"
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
    return np.stack([x, x], 1) if x.ndim == 1 else x


def _band_profile(x: np.ndarray, sr: int) -> dict[str, float]:
    """Measure relative 5-band spectral energy (dB) on an active audio slice."""
    x = _st(x)
    mono = x.mean(axis=1)
    if len(mono) < 512:
        return {name: -60.0 for name, *_ in _BANDS}
    # Cap analysis window at 18 seconds for fast desktop & mobile execution.
    max_n = int(18 * sr)
    if len(mono) > max_n:
        start = (len(mono) - max_n) // 2
        mono = mono[start:start + max_n]
    n_fft = 4096
    hop = 2048
    win = np.hanning(n_fft).astype(np.float32)
    frames = max(1, (len(mono) - n_fft) // hop + 1)
    power = np.zeros(n_fft // 2 + 1, dtype=np.float64)
    for idx in range(min(frames, 128)):
        seg = mono[idx * hop:idx * hop + n_fft]
        if len(seg) < n_fft:
            seg = np.pad(seg, (0, n_fft - len(seg)))
        spec = np.fft.rfft(seg * win)
        power += (spec.real ** 2 + spec.imag ** 2)
    power /= max(1, min(frames, 128))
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
    sample = x
    if len(sample) > int(24 * sr):
        mid = len(sample) // 2
        half = int(12 * sr)
        sample = sample[max(0, mid - half):min(len(sample), mid + half)]
    try:
        lufs = float(analysis.integrated_lufs(sample, sr))
    except Exception:
        rms = float(np.sqrt(np.mean(sample ** 2)))
        lufs = 20.0 * np.log10(max(rms, 1e-8)) - 0.691
    try:
        tp = float(analysis.true_peak_db(sample, sr))
    except Exception:
        tp = 20.0 * np.log10(max(float(np.max(np.abs(sample))), 1e-8))
    rms = float(np.sqrt(np.mean(sample ** 2)))
    pk = float(np.max(np.abs(sample)))
    crest = float(20.0 * np.log10(max(pk, 1e-8) / max(rms, 1e-8))) if rms > 1e-7 else 0.0
    corr = float(dsp.correlation(sample))
    mid_sig = 0.5 * (sample[:, 0] + sample[:, 1])
    side_sig = 0.5 * (sample[:, 0] - sample[:, 1])
    mid_e = float(np.sqrt(np.mean(mid_sig ** 2)))
    side_e = float(np.sqrt(np.mean(side_sig ** 2)))
    width = float(np.clip(side_e / max(mid_e + side_e, 1e-8) * 2.0, 0.0, 1.0))
    return MixMetrics(
        lufs=round(lufs, 2),
        true_peak_db=round(tp, 2),
        crest_db=round(crest, 2),
        correlation=round(corr, 3),
        stereo_width=round(width, 3),
        bands_db=_band_profile(sample, sr),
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
    """Stage 1: deterministic per-stem unmasking & low-end pocket polish.

    Runs inside `process_stems()` so streaming `render_mix()`, cached
    `master_from_processed()`, and `mixdown()` stay 100% bit-identical.
    """
    if not active(plan) or audio is None or not len(audio):
        return audio
    cfg = config(plan)
    if not cfg.get("unmask", True):
        return audio
    if part in plan.get("edited_parts", ()):
        # Still allow gentle bass/chords unmasking, never alter user-edited stems aggressively.
        pass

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


def _adaptive_spectral_eq(x: np.ndarray, sr: int, ref_audio: np.ndarray,
                          profile: Profile) -> tuple[np.ndarray, list[tuple[str, float, float]]]:
    """Stage 3: gently correct tonal imbalances against the profile's studio reference curve."""
    measured = _band_profile(ref_audio, sr)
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
        target_rel = profile.spectral_target[idx]
        # Apply a conservative 40% gentle mastering correction, strictly clamped to ±2.0 dB
        diff = (target_rel - rel) * 0.40
        gain_db = float(np.clip(diff, -2.0, 2.0))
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

def finish_master(x: np.ndarray, sr: int, plan: dict | None, sections: list | tuple | None = None,
                  sps: float | None = None, *, target_lufs: float | None = None,
                  sweeps_applied: bool = False, return_gain: bool = False,
                  return_report: bool = False, profile_override: str | None = None,
                  chorus_bloom: bool | None = None, spectral_balance: bool = True):
    """Run the complete 4-stage Studio Finisher mastering pipeline on a summed stereo mix."""
    from . import mixing as M, studio_depth

    cfg = config(plan) if plan else {"profile": "auto", "chorus_bloom": True, "unmask": True}
    prof_key = profile_override or cfg["profile"]
    profile = resolve_profile(plan, prof_key)
    use_bloom = cfg["chorus_bloom"] if chorus_bloom is None else bool(chorus_bloom)
    is_loop = bool(plan and plan.get("length") in ("loop", "loop8") and not plan.get("custom_sections"))

    # Match loop exact length if needed (same seam safety as mixing.master)
    if plan and sections is not None and sps is not None:
        x = M.finish_length(x, sr, plan, sections, sps, final=False)
    x = dsp.remove_dc(_st(x), sr)
    x = dsp.highpass(x, sr, 26.0, order=4)

    if not sweeps_applied and plan and sections is not None and sps is not None:
        x = M.apply_section_sweeps(x, sr, plan, sections, sps)

    ref_before = _active_sample(x, sr, sections, sps, is_loop)
    before_metrics = analyze_mix(ref_before, sr)

    # Stage 2: Dynamic Section Bloom (Chorus lift + stereo bloom on full songs)
    bloom_db = 0.0
    if use_bloom and sections and sps and not is_loop:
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
    if spectral_balance:
        ref_eq = _active_sample(x, sr, sections, sps, is_loop)
        x, eq_moves = _adaptive_spectral_eq(x, sr, ref_eq, profile)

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
    if abs(profile.master_width - 1.0) > 0.005:
        mid = 0.5 * (x[:, 0] + x[:, 1])
        side = 0.5 * (x[:, 0] - x[:, 1])
        lo_s = dsp.lowpass(side[:, None], sr, 300.0, order=2)[:, 0]
        hi_s = side - lo_s
        side_out = lo_s + hi_s * profile.master_width
        x = np.empty_like(x)
        np.add(mid, side_out, out=x[:, 0])
        np.subtract(mid, side_out, out=x[:, 1])

    # Stage 5: Soft-Clip Transient Control, Hook-Weighted LUFS Calibration & True-Peak Protection
    x = dsp.soft_clipper(x, sr, drive_db=1.1, ceiling_db=-0.8)
    goal_lufs = float(target_lufs) if target_lufs is not None else profile.target_lufs
    try:
        ref_lufs = _active_sample(x, sr, sections, sps, is_loop)
        lufs_now = analysis.integrated_lufs(ref_lufs, sr)
        gain_db = float(np.clip(goal_lufs - lufs_now, -11.0, 12.0))
    except Exception:
        gain_db = 0.0

    ceiling = profile.ceiling_db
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
        ref_after = _active_sample(out, sr, sections, sps, is_loop)
        after_metrics = analyze_mix(ref_after, sr)
        report = FinishingReport(
            profile=profile.key,
            profile_label=profile.label,
            before=before_metrics,
            after=after_metrics,
            eq_moves=eq_moves,
            chorus_bloom_db=bloom_db,
            gain_db=round(gain_db, 2),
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
    pseudo_plan = {"style": style or "melodic_trap", "bpm": float(bpm or 120.0), "length": "auto_song" if sections else "loop"}
    sps = (15.0 / float(bpm)) if bpm else None
    return finish_master(
        audio, sr, pseudo_plan, sections, sps,
        target_lufs=target_lufs, sweeps_applied=True,
        return_report=True, profile_override=profile,
        chorus_bloom=chorus_bloom, spectral_balance=spectral_balance,
    )


def metrics_dict(plan: dict | None, audio: np.ndarray | None, sr: int) -> dict:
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
    for idx, (name, lo, hi, center_hz) in enumerate(_BANDS):
        db = float(m.bands_db.get(name, -60.0))
        rel = db - mid_db
        target_rel = float(prof.spectral_target[idx])
        # Map relative dB (-16..+8 dB around Mid) cleanly into [0.08, 0.96] visual bar height
        norm = float(np.clip((rel + 14.0) / 22.0, 0.06, 0.96)) if mid_db > -55.0 else 0.08
        target_norm = float(np.clip((target_rel + 14.0) / 22.0, 0.06, 0.96))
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


def ab_bypass_mix(plan: dict, unit_proc: dict, fx_stem: np.ndarray | None, sr: int, sps: float,
                  mutes=None) -> np.ndarray:
    """Fast (<0.3s) legacy/bypassed comparison master from cached unit stems for instant Before/After A/B."""
    from . import engine as E
    raw_plan = change(plan, profile="off")
    return E.master_from_processed(raw_plan, unit_proc, fx_stem, sr, sps, mutes=mutes)


def inspect_mix(plan: dict, audio: np.ndarray, sr: int) -> str:
    """Build a human-readable Studio Finisher status & mastering readout for an already-rendered mix."""
    cfg = config(plan)
    is_on = active(plan)
    prof = resolve_profile(plan, cfg["profile"])
    metrics = analyze_mix(audio, sr)
    bands_txt = "  |  ".join(f"{k}: {v:.1f} dB" for k, v in metrics.bands_db.items())
    if not is_on:
        return (
            f"Studio Finisher · Bypassed (legacy master)\n"
            f"Loudness: {metrics.lufs:.1f} LUFS  |  True Peak: {metrics.true_peak_db:.1f} dBTP  |  "
            f"Punch (Crest): {metrics.crest_db:.1f} dB\n"
            f"Stereo Width: {metrics.stereo_width:.0%}  (Corr {metrics.correlation:+.2f})\n"
            f"Spectrum: {bands_txt}"
        )
    resolved = f"{prof.label} (Auto)" if cfg["profile"] == "auto" else prof.label
    flags = []
    if cfg["chorus_bloom"]:
        flags.append(f"Chorus Bloom (+{prof.chorus_lift_db:.1f} dB / +{prof.chorus_width_boost:.0%} width)")
    if cfg["unmask"]:
        flags.append("Lead & Kick Unmasking")
    return (
        f"Studio Finisher · {resolved}\n"
        f"{prof.description}\n\n"
        f"Active Stages: {' · '.join(flags) or 'Adaptive Spectral EQ + Multiband Glue + True-Peak Limiter'}\n"
        f"Loudness: {metrics.lufs:.1f} LUFS (target {prof.target_lufs:.1f})  |  "
        f"True Peak: {metrics.true_peak_db:.1f} dBTP (ceiling {prof.ceiling_db:.1f})\n"
        f"Punch (Crest): {metrics.crest_db:.1f} dB  |  "
        f"Stereo Width: {metrics.stereo_width:.0%}  (Corr {metrics.correlation:+.2f})\n"
        f"5-Band Spectrum: {bands_txt}"
    )


def finish_plan(plan: dict, sr: int = 44100, *, profile: str | None = None,
                progress=None, mutes=None) -> tuple[np.ndarray, FinishingReport]:
    """Run the full post-generation Mix & Master Finisher pipeline on a beat plan and return (audio, report)."""
    from .. import render_dsp
    from . import engine as E, mixing as M, sounds as S

    @S.session.read_banks()
    def _run():
        target_plan = change(plan, profile=profile) if profile else (
            plan if active(plan) else change(plan, profile="auto")
        )
        if progress:
            progress("Running Studio Finisher pipeline…", 0.05)
        arranged = E.arrange(target_plan)
        sps = 15.0 / target_plan["bpm"]
        frames = int((arranged[1] * 16 * sps + 2.5) * sr)
        secs = E.sections(target_plan)
        skip = E.mix_mutes(target_plan, mutes)
        levels = target_plan.get("gains") or {}
        skip.update(k for k in (*E.PARTS, "fx") if float(levels.get(k, 1.0)) == 0.0)
        if not target_plan.get("custom_sections"):
            skip.update((target_plan.get("design") or {}).get("omit_parts", ()))

        mix = np.zeros((frames, 2), np.float32)
        for part, audio in E._iter_units(target_plan, sr, progress, None, arranged, skip=skip):
            E._add_bus(mix, audio, float(levels.get(part, 1.0)))
            del audio
        if "fx" not in skip:
            fx = M.transition_track(target_plan, secs, sps, frames, sr)
            if fx is not None:
                E._add_bus(mix, M._fit(fx, frames), float(levels.get("fx", 1.0)))
            del fx
        if progress:
            progress("Studio Finisher · spectral balance & mastering…", 0.92)
        with render_dsp.rendering():
            swept = M.apply_section_sweeps(mix, sr, target_plan, secs, sps, inplace=True)
            del mix
            return finish_master(swept, sr, target_plan, secs, sps, sweeps_applied=True, return_report=True)

    return _run()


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
