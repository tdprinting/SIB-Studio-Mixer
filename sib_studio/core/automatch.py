"""Auto-Match: listen to the beat, analyse each vocal, and set up every vocal chain to fit.

What it does:
  1. Beat analysis -> key/scale, real tuning (A4 Hz), BPM + grid, loudness, spectral density.
  2. Vocal analysis -> pitch range, rapped vs sung, sibilance frequency, noise floor,
     mud/boom, brightness, level.
  3. Writes settings: SIB Tune key/scale/A4 + retune style, HPF, EQ moves relative to a
     reference rap-vocal tone curve and to how crowded the beat is in the vocal range,
     de-esser frequency, gate/noise settings, compressor threshold, BPM-synced delay/reverb,
     measured vocal level vs. beat loudness, optional timing nudge.
"""
from __future__ import annotations

import numpy as np

from . import analysis, dsp
from .pitch import detect_pitch, vocal_range, melodic_score, detect_key_from_vocal
from .analysis import key_name
from . import presets
from .effects import new_instance, REGISTRY, process_chain
from .audio_io import to_mono

# Rough tonal balance of a finished, radio-ready rap lead (dB relative to total, Welch PSD bands)
REFERENCE_VOCAL_BANDS = {
    "bass (60-250)": -9.0, "low-mid (250-500)": -8.0, "mid (500-2k)": -4.0,
    "presence (2k-5k)": -10.0, "brilliance (5k-10k)": -17.0, "air (10k-20k)": -26.0,
}


def analyze_vocal(x, sr, a4=440.0):
    tr = detect_pitch(x, sr)
    rng = vocal_range(tr)
    mel = melodic_score(tr, a4)
    bands = analysis.band_energies(x, sr)
    mono = to_mono(x)
    lv = dsp.block_level_db(mono, 512, "rms")
    active = lv[lv > -60]
    noise_floor = float(np.percentile(lv, 8)) if len(lv) else -80
    speech = float(np.percentile(active, 90)) if len(active) else -20
    # sibilance peak: spectrum of the hissiest frames between 4 and 11 kHz
    sib_freq = 6500.0
    try:
        from scipy import signal
        f, t, Z = signal.stft(mono[: sr * 120], fs=sr, nperseg=2048, noverlap=1024)
        mag = np.abs(Z)
        hi = (f > 4000) & (f < 11000)
        ratio = mag[hi].sum(axis=0) / (mag.sum(axis=0) + 1e-9)
        top = ratio > np.percentile(ratio, 95)
        if top.any():
            spec = mag[hi][:, top].mean(axis=1)
            sib_freq = float(f[hi][int(np.argmax(spec))])
    except Exception:
        pass
    vk = detect_key_from_vocal(tr, a4)
    return dict(track=tr, range=rng, melodic=mel, bands=bands, noise_floor_db=noise_floor,
                speech_level_db=speech, sibilance_hz=sib_freq, lufs=analysis.integrated_lufs(x, sr),
                vocal_key=(key_name(vk[0], vk[1]) if vk else None))


def timing_offset(vocal, beat_bpm, beat_offset_s, sr, max_ms=60.0):
    """Best global nudge (ms) to line the vocal's attacks up with the 1/16 grid."""
    env, fps = analysis.onset_envelope(vocal, sr)
    if len(env) < fps * 2 or beat_bpm <= 0:
        return 0.0, 0.0
    step = 60.0 / beat_bpm / 4
    times = np.arange(len(env)) / fps
    best, best_s, base = 0.0, -1, None
    for ms in np.arange(-max_ms, max_ms + 1, 2.0):
        o = ms / 1000.0
        ph = ((times + o - beat_offset_s) / step) % 1.0
        dist = np.minimum(ph, 1 - ph)
        s = float(np.sum(env * np.exp(-(dist / 0.12) ** 2)))
        if abs(ms) < 1e-9:
            base = s
        if s > best_s:
            best_s, best = s, ms
    gain = (best_s - base) / (base + 1e-9) if base else 0.0
    return float(best), float(gain)


def _get(chain, eid):
    for e in chain:
        if e["id"] == eid:
            return e
    return None


def _ensure(chain, eid, after=None, **params):
    e = _get(chain, eid)
    if e is None:
        e = new_instance(eid, **params)
        idx = len(chain)
        if after:
            for i, x in enumerate(chain):
                if x["id"] == after:
                    idx = i + 1
        chain.insert(idx, e)
    else:
        e["params"].update({k: v for k, v in params.items() if k in e["params"]})
    return e


def beat_pocket(beat, sr):
    """Where in the spectrum the beat leaves room for a voice. Everything Auto-Match changes to make a vocal sit
    in the beat comes from this; the beat itself is never touched.

    pocket_hz   quietest spot of the beat in 1.8-5.5 kHz (smoothed over 1/3 octave): the vocal's presence
                boost goes there, so words cut through without the beat being turned down
    mud_hz      the beat's busiest spot in 180-500 Hz: the vocal is cut there, so it doesn't stack on the
                beat's low-mids (the "muddy" clash)
    mud_excess  how crowded the beat's low-mids are compared with a typical beat (dB, + = crowded)
    low_heavy   how heavy the beat's 808/bass is compared with a typical beat (dB, + = heavy)
    tilt        how bright the beat's top end is compared with a typical beat (dB, - = dark / lo-fi)
    rolloff_hz  where the beat's top end ends (99% of its energy is below this)
    """
    f, p = analysis.average_spectrum(beat, sr)
    lin = 10 ** (p / 10)
    total = lin.sum() + 1e-20

    def band(lo, hi):
        m = (f >= lo) & (f < hi)
        return float(10 * np.log10(lin[m].sum() / total + 1e-20)) if m.any() else -120.0

    def smoothed(lo, hi):
        """dB spectrum between lo and hi, averaged over a sliding 1/3 octave."""
        m = np.where((f >= lo) & (f <= hi))[0]
        out = []
        for i in m:
            w = (f >= f[i] / 2 ** (1 / 6)) & (f <= f[i] * 2 ** (1 / 6))
            out.append(10 * np.log10(lin[w].mean() + 1e-20))
        return f[m], np.array(out)

    fp, sp = smoothed(1800, 5500)
    pocket = float(fp[int(np.argmin(sp))]) if len(sp) else 3500.0
    fm, sm = smoothed(180, 500)
    mud = float(fm[int(np.argmax(sm))]) if len(sm) else 300.0
    cum = np.cumsum(lin) / total
    rolloff = float(f[min(int(np.searchsorted(cum, 0.99)), len(f) - 1)])
    # typical modern rap/trap beat balance (same Welch bands as analysis.BANDS)
    return dict(pocket_hz=pocket, mud_hz=mud,
                mud_excess=band(250, 500) - (-11.0),
                low_heavy=band(20, 250) - (-3.0),
                tilt=(band(5000, 10000) + band(10000, 20000)) / 2 - (-27.0),
                rolloff_hz=rolloff)


def active_beats(project):
    tracks = [t for t in project.beat_tracks() if not t.mute and any(not c.muted and c.length for c in t.clips)]
    return [t for t in tracks if t.solo] or tracks


def beat_signature(project):
    return sorted({c.file_id for t in active_beats(project) for c in t.clips if not c.muted})


def lock_beat(project, source):
    """Retain authored tempo/key while the same underlying beat files are in use."""
    project.analysis = dict(grid_source=source, grid_files=beat_signature(project))


def beat_mix(project):
    """Sum unmuted beat clips at their track trims, without master FX or vocals."""
    tracks = active_beats(project)
    clips = [c for t in tracks for c in t.clips if not c.muted and c.length]
    if not clips:
        return 0, np.zeros((0, 2), np.float32)
    first, last = min(c.start for c in clips), max(c.end for c in clips)
    mix = np.zeros((last - first, 2), np.float32)
    for track in tracks:
        offset, audio = project.render_track_dry(track)
        index = offset - first
        gain = np.asarray(dsp.pan_gains(track.pan), np.float32) * dsp.db_to_lin(track.volume_db)
        mix[index:index + len(audio)] += audio * gain
    return first, mix


def analyze_backing(project, off, beat):
    locked = project.analysis.get("grid_source")
    files = set(project.analysis.get("grid_files", []))
    if not locked or not files or not set(beat_signature(project)).issubset(files):
        return analysis.analyze_beat(beat, project.sr), None
    sr = project.sr
    k = analysis.KeyResult(project.key_root, project.key_scale.title(), 1.)
    bands = analysis.band_energies(beat, sr)
    result = analysis.BeatAnalysis(
        bpm=project.bpm, beat_offset_s=project.beat_offset_s - off / sr, a4_hz=project.a4,
        tuning_cents=float(1200 * np.log2(project.a4 / 440.)),
        key=dict(root=k.root, scale=k.scale, name=k.name, relative=k.relative, confidence=1., candidates=[]),
        lufs=analysis.integrated_lufs(beat, sr), peak_db=float(dsp.lin_to_db(np.abs(beat).max())),
        duration_s=len(beat)/sr, band_energy_db=bands,
        vocal_pocket_density=bands.get("presence (2k-5k)", -30) - bands.get("bass (60-250)", -10))
    return result, dict(grid_source=locked, grid_files=sorted(files))


def _measure_chain(project, track, vocal, offset):
    """Measure a representative active passage with inserts and pan, before the fader."""
    sr = project.sr
    size = min(len(vocal), sr * 6)
    if size < .4 * sr or any(fx["id"] not in REGISTRY or fx["id"] == "vst3" for fx in track.fx):
        return None
    starts = list(range(0, len(vocal) - size + 1, size)) + [len(vocal) - size]
    start = max(starts, key=lambda i: np.mean(np.abs(vocal[i:i+size:8])))
    excerpt = vocal[start:start + size].copy()
    if not track.fx_bypass:
        excerpt = process_chain(excerpt, sr, track.fx, project.ctx(), start=offset + start)
    excerpt *= np.asarray(dsp.pan_gains(track.pan), np.float32)
    measured = analysis.integrated_lufs(excerpt, sr)
    if np.isfinite(measured) and measured > -65.:
        return float(measured), float(dsp.lin_to_db(np.max(np.abs(excerpt))))
    return None


AUTO_STUDIO = "Studio / Choose by voice and role"


def auto_match(project, style=None, vocal_track_ids=None, prominence_lu=1.5, tune_mode="auto",
               apply_timing=False, fit_to_beat=True, log=None, carve=None):
    """Set up every vocal so it blends into the beat. The beat is analysed but never changed: all the fitting
    (key, tuning, EQ pocket, tone, level, space, timing) happens on the vocals. Returns a report dict.
    `carve` is accepted for old callers and ignored (Auto-Match no longer adds Beat Carve to the beat)."""
    say = log or (lambda m: None)
    sr = project.sr
    report = {"beat": None, "vocals": [], "changes": []}
    beats = active_beats(project)
    beat_lufs = -14.0
    pocket = None
    if beats:
        say("Listening to the beat…")
        off, beat = beat_mix(project)
        if not np.any(np.abs(beat) > .0001):
            beats = []
    if beats:
        ba, grid = analyze_backing(project, off, beat)
        project.bpm = ba.bpm or project.bpm
        project.beat_offset_s = ba.beat_offset_s + off / sr
        project.key_root = ba.key["root"]
        project.key_scale = ba.key["scale"]
        project.a4 = ba.a4_hz
        project.analysis = {**ba.to_dict(), **(grid or {})}
        if grid:
            report["changes"].append(f"Kept the {grid['grid_source']} key and tempo across {len(beats)} beat tracks.")
        beat_lufs = ba.lufs
        report["beat"] = ba.to_dict()
        report["changes"].append(
            f"Beat: {ba.key['name']} (confidence {ba.key['confidence']:.0%}), {ba.bpm:.1f} BPM, "
            f"tuned to A4 = {ba.a4_hz:.1f} Hz ({ba.tuning_cents:+.0f} cents), {ba.lufs:.1f} LUFS")
        if fit_to_beat:
            pocket = beat_pocket(beat, sr)
            report["pocket"] = pocket
            report["changes"].append(
                f"Beat left as it is. Its open pocket for a voice is around {pocket['pocket_hz']:.0f} Hz; its low-mids "
                f"are busiest around {pocket['mud_hz']:.0f} Hz; its top end is "
                + ("dark/lo-fi" if pocket["tilt"] < -4 else "bright" if pocket["tilt"] > 4 else "balanced") + ".")
        if any(e["id"] == "beat_carve" and e.get("enabled", True) for b in beats for e in b.fx):
            report["changes"].append("Note: the beat still has Beat Carve on from before. Auto-Match no longer adds "
                                     "it; turn it off in the beat's FX Rack if you want the beat completely untouched.")
    else:
        report["changes"].append("No beat found - add a beat track first for key/BPM matching.")

    targets = [t for t in project.vocal_tracks() if t.clips and (vocal_track_ids is None or t.id in vocal_track_ids)]
    for t in targets:
        say(f"Analysing {t.name}…")
        off, v = project.render_track_dry(t)
        if len(v) < .15 * sr or np.max(np.abs(v)) < .001:
            report["changes"].append(f"{t.name} skipped. No clear recording to measure.")
            continue
        va = analyze_vocal(v, sr, project.a4)
        tr = va.pop("track")
        info = {k: v_ for k, v_ in va.items()}
        info["name"] = t.name
        changes = []
        if float(np.max(np.abs(v))) >= .995:
            changes.append("Possible clipping in the recording. Lower input gain for the next take.")
        chain_style = style or presets.ROLE_STYLE.get(t.role, "Clean Rap Lead")
        if style == AUTO_STUDIO:
            chain_style = presets.studio_style(t.role, va["melodic"] > .55)
        studio = chain_style in presets.STUDIO_RACKS
        color, placement = presets.STUDIO_RACKS.get(chain_style, (None, t.role))
        level_role = placement if t.role == "Lead" else t.role
        backing = level_role in ("Harmony", "Ad-lib", "Double")
        if style is not None or not t.fx:
            t.fx = presets.style_chain(chain_style)
            t.fx_bypass = False
            changes.append(f"Loaded '{chain_style}' chain")
        # --- tuning
        tune = _get(t.fx, "sib_tune")
        if tune is not None:
            tp = tune["params"]
            tp.update(key="Auto (from beat)", scale="Auto (from beat)", a4=0.0)
            mode = tune_mode
            if mode == "auto" and studio and not report["beat"] and not project.analysis.get("grid_source"):
                mode = "off"
            if mode == "auto" and style is None and (report["beat"] or project.analysis.get("grid_source")):
                mode = "melodic" if va["melodic"] > 0.55 else "rap"
            elif mode == "auto" and style is None:
                mode = "off"
            if mode == "hard":
                tp.update(retune_ms=0.0, humanize=0.0, flex_cents=0.0, amount=100.0)
            elif mode == "melodic":
                tp.update(retune_ms=18.0, humanize=25.0, flex_cents=10.0, amount=100.0)
            elif mode == "rap":
                tp.update(retune_ms=45.0, humanize=30.0, flex_cents=30.0, amount=70.0)
            if mode == "off":
                tune["enabled"] = False
            elif mode in ("hard", "melodic", "rap"):
                tune["enabled"] = True
            if va["range"]:
                tp["fmin"] = float(np.clip(va["range"]["low_hz"] * 0.7, 50, 250))
                tp["fmax"] = float(np.clip(va["range"]["high_hz"] * 1.4, 400, 1500))
            if tune.get("enabled", True):
                changes.append(f"SIB Tune follows {key_name(project.key_root, project.key_scale)} at "
                               f"A4={project.a4:.1f} Hz ({mode}).")
            else:
                changes.append("Pitch correction off.")
        # --- EQ relative to reference + beat masking
        eq = _get(t.fx, "eq")
        if eq is not None and eq["params"].get("bands") is not None:
            changes.append("Kept the custom Pro EQ curve")
        elif eq is not None:
            ep = eq["params"]
            b = va["bands"]
            if va["range"]:
                ep["hpf_freq"] = float(np.clip(va["range"]["low_hz"] * 0.75, 70, 140 if t.role == "Lead" else 220))
            mud = b.get("low-mid (250-500)", -8) - REFERENCE_VOCAL_BANDS["low-mid (250-500)"]
            ep["mud_gain"] = float(np.clip(-1.5 - mud * 0.6, -6, 0))
            pres = b.get("presence (2k-5k)", -10) - REFERENCE_VOCAL_BANDS["presence (2k-5k)"]
            push = 0.0
            if report["beat"]:
                dens = report["beat"]["vocal_pocket_density"]
                push = float(np.clip((dens + 18) * 0.12, 0, 2.0))
            ep["presence_gain"] = float(np.clip(2.0 - pres * 0.6 + push, -2, 6))
            air = b.get("air (10k-20k)", -26) - REFERENCE_VOCAL_BANDS["air (10k-20k)"]
            ep["air_gain"] = float(np.clip(2.5 - air * 0.4, 0, 6))
            boom = b.get("bass (60-250)", -9) - REFERENCE_VOCAL_BANDS["bass (60-250)"]
            ep["low_shelf_gain"] = float(np.clip(-boom * 0.5, -6, 2)) if boom > 2 else 0.0
            changes.append(f"EQ: HPF {ep['hpf_freq']:.0f} Hz, mud {ep['mud_gain']:+.1f} dB, presence "
                           f"{ep['presence_gain']:+.1f} dB, air {ep['air_gain']:+.1f} dB")
            if pocket:
                # fit the vocal into the gaps the beat leaves, instead of pushing the beat out of the way
                ep["presence_freq"] = float(np.clip(pocket["pocket_hz"], 1800, 5500))
                ep["mud_freq"] = float(np.clip(pocket["mud_hz"], 180, 500))
                ep["mud_gain"] = float(np.clip(ep["mud_gain"] - max(0.0, pocket["mud_excess"]) * 0.4, -7, 0))
                hpf_cap = 160 if t.role in ("Lead", "Hook") else 240
                ep["hpf_freq"] = float(np.clip(ep["hpf_freq"] + np.clip(pocket["low_heavy"] * 4, 0, 30), 70, hpf_cap))
                ep["air_gain"] = float(np.clip(ep["air_gain"] + pocket["tilt"] * 0.25, 0, 6))
                fit = (f"presence boost moved to {ep['presence_freq']:.0f} Hz (the beat's open spot), "
                       f"low-mid cut at {ep['mud_freq']:.0f} Hz where the beat is busiest")
                if pocket["rolloff_hz"] < 13000:
                    # dark / lo-fi beat: roll the vocal's top end off to match, so it sounds recorded in the same room
                    ep["lpf_on"] = True
                    ep["lpf_freq"] = float(np.clip(pocket["rolloff_hz"] * 1.35, 9000, 18000))
                    fit += f", top end softened above {ep['lpf_freq']:.0f} Hz to match the beat's tone"
                else:
                    ep["lpf_on"] = False
                changes.append("Fit to beat: " + fit)
            if studio and backing:
                ep["hpf_freq"] = max(145., ep["hpf_freq"])
                ep["presence_gain"] = min(1., ep["presence_gain"] - 1.5)
                ep["air_gain"] = min(3., ep["air_gain"])
        # --- de-esser at the singer's own sibilance
        de = _get(t.fx, "deesser")
        if de is not None:
            de["params"]["freq"] = float(np.clip(va["sibilance_hz"] * 0.85, 4500, 9500))
            changes.append(f"De-esser tuned to {de['params']['freq']:.0f} Hz")
        # --- noise
        nr = _get(t.fx, "noise_reduction")
        if nr is not None:
            snr = va["speech_level_db"] - va["noise_floor_db"]
            nr["enabled"] = 9 < snr < 55 and va["noise_floor_db"] < -32
            nr["params"]["reduction_db"] = float(np.clip(18 - (snr - 30) * 0.3, 4, 18))
            if studio:
                nr["params"]["reduction_db"] = min(8., nr["params"]["reduction_db"])
            changes.append(f"Noise floor {va['noise_floor_db']:.0f} dB (SNR {snr:.0f} dB) -> "
                           + (f"noise reduction {nr['params']['reduction_db']:.0f} dB" if nr["enabled"] else "noise reduction off"))
        # --- compressor threshold relative to performance level
        comps = [e for e in t.fx if e["id"] == "compressor"]
        if comps:
            comps[0]["params"]["threshold_db"] = float(np.clip(va["speech_level_db"] - 8, -40, -6))
            if len(comps) > 1:
                comps[1]["params"]["threshold_db"] = float(np.clip(va["speech_level_db"] - 16, -50, -10))
            if not studio:
                changes.append(f"Compressor threshold {comps[0]['params']['threshold_db']:.1f} dB")
        rider = _get(t.fx, "vocal_rider")
        if rider is not None:
            rider["params"]["target_db"] = float(np.clip(va["speech_level_db"] - 4, -30, -10))
            if studio and comps:
                # Bring quiet sources into the rider's working range without lifting pauses excessively.
                peak = float(dsp.lin_to_db(np.max(np.abs(v))))
                lift = float(np.clip(min(-18. - va["speech_level_db"], -4. - peak), -10., 15.))
                if abs(lift) >= .5:
                    t.fx.insert(t.fx.index(rider), new_instance("gain", gain_db=lift))
                    changes.append(f"Input trim {lift:+.1f} dB ahead of the rider.")
                rider["params"]["target_db"] = float(np.clip(va["speech_level_db"] + lift - 2., -23., -16.))
                comps[0]["params"]["threshold_db"] = rider["params"]["target_db"] - 4.
                changes.append(f"Vocal rider target {rider['params']['target_db']:.1f} dB, compression starts at {comps[0]['params']['threshold_db']:.1f} dB.")
        # --- time-based FX locked to tempo
        rev = _get(t.fx, "reverb")
        if rev is not None and project.bpm:
            beat_s = 60.0 / project.bpm
            rev["params"]["decay_s"] = float(np.clip(beat_s * (1.6 if t.role == "Lead" else 2.4), 0.5, 3.0))
            rev["params"]["predelay_ms"] = float(np.clip(beat_s / 16 * 1000, 10, 60))
            if studio:
                beats_long = {"focus": 1.1, "double": 1., "cloud": 4., "answer": 3.}.get(color, 2.5)
                rev["params"]["decay_s"] = float(np.clip(beat_s * beats_long, .42, 2.8))
                rev["params"]["predelay_ms"] *= .55 if backing else 1.
            changes.append(f"Reverb decay {rev['params']['decay_s']:.2f}s / pre-delay {rev['params']['predelay_ms']:.0f} ms (from {project.bpm:.0f} BPM)")
        dl = _get(t.fx, "delay")
        if dl is not None:
            dl["params"]["sync"] = dl["params"].get("sync", True)
        # --- level vs beat
        role_off = {"Lead": 0., "Hook": -.5, "Double": -8., "Ad-lib": -10., "Harmony": -9.}.get(level_role, 0.)
        target_lufs = (beat_lufs + prominence_lu if beats else -18.) + role_off
        say(f"Checking processed level on {t.name}…")
        measured = _measure_chain(project, t, v, off)
        if measured:
            wet_lufs, peak_db = measured
            t.volume_db = float(np.clip(target_lufs - wet_lufs, -24., min(12., -1. - peak_db)))
            info.update(processed_lufs=wet_lufs, target_lufs=target_lufs, trim_db=t.volume_db)
            changes.append(f"Processed passage {wet_lufs:.1f} LUFS. Fader {t.volume_db:+.1f} dB for about "
                           f"{wet_lufs + t.volume_db:.1f} LUFS, allowing for peaks.")
        else:
            changes.append("Kept the fader. No reliable processed level measurement.")
        # --- timing
        if report["beat"]:
            ms, gain = timing_offset(v, project.bpm, project.beat_offset_s - off / sr, sr)
            info["timing_offset_ms"] = ms
            if abs(ms) >= 6 and gain > 0.08:
                if apply_timing:
                    shift = int(ms / 1000 * sr)
                    for c in t.clips:
                        c.start = max(0, c.start + shift)
                    changes.append(f"Timing: nudged the take {ms:+.0f} ms to lock to the grid")
                else:
                    changes.append(f"Timing: take is about {ms:+.0f} ms off the grid (enable 'Nudge timing' to fix)")
        info["changes"] = changes
        report["vocals"].append(info)
        report["changes"].extend(f"{t.name}: {c}" for c in changes)
        project.invalidate(t)
    project.invalidate()
    project.dirty = True
    return report


def format_report(rep) -> str:
    lines = ["SIB Auto-Match report"]
    b = rep.get("beat")
    if b:
        lines += [f"{b['key']['name']}   ·   {b['bpm']:.1f} BPM   ·   {b['lufs']:.1f} LUFS",
                  f"Beat peak {b['peak_db']:.1f} dBFS   ·   A4 {b['a4_hz']:.2f} Hz", ""]
    for v in rep.get("vocals", []):
        r = v.get("range")
        lines.append(f"[{v['name']}]")
        if r:
            lines.append(f"  Range {r['low_note']} - {r['high_note']} (centre {r['median_note']}), "
                         f"{'sung/melodic' if v['melodic'] > 0.55 else 'rapped'} ({v['melodic']:.2f})")
        if v.get("vocal_key"):
            lines.append(f"  Melody alone suggests: {v['vocal_key']}")
        for c in v.get("changes", []):
            lines.append(f"  - {c}")
        lines.append("")
    if rep.get("vocals"):
        lines.extend(c for c in rep.get("changes", []) if "skipped." in c)
    else:
        lines.extend(c for c in rep.get("changes", []))
    return "\n".join(lines)
