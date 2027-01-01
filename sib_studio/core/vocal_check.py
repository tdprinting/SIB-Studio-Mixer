"""Vocal Check: listens to a recorded vocal next to the beat and says what would make it sound
more finished, with one-click fixes.

It looks at five things a studio engineer checks, in this order:
  Recording  - clipping, level, background noise, hum, rumble/plosives (fix at the source if bad)
  Timing     - is the vocal consistently early/late against the beat grid? how tight is it?
  Pitch      - sung parts in key? is tuning on?
  Tone       - tonal balance vs a finished rap lead (mud, presence, air, harshness), and whether
               the beat is covering the vocal's presence range
  Mix        - level vs the beat, evenness (compression), sibilance, space (reverb/delay)

Each Tip may carry a `fix` dict that apply_fix() performs on the project (undoable by the GUI).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np

from . import analysis, dsp
from .audio_io import to_mono
from .effects import eq_bands_from_params, new_instance, REGISTRY

REF = {"bass (60-250)": -9.0, "low-mid (250-500)": -8.0, "mid (500-2k)": -4.0,
       "presence (2k-5k)": -10.0, "brilliance (5k-10k)": -17.0, "air (10k-20k)": -26.0}
AREAS = ["Recording", "Timing", "Pitch", "Tone", "Mix"]


@dataclass
class Tip:
    area: str
    severity: int           # 0 = good news, 1 = tip, 2 = should fix, 3 = problem
    title: str
    detail: str
    fix_label: str = ""
    fix: dict | None = None
    metric: str = ""


@dataclass
class VocalReport:
    track_id: str
    track_name: str
    tips: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    @property
    def score(self):
        return int(max(0, min(100, 100 - sum({0: 0, 1: 3, 2: 9, 3: 16}[t.severity] for t in self.tips))))

    @property
    def verdict(self):
        s = self.score
        return ("Release-ready" if s >= 90 else "Nearly there" if s >= 75 else "Getting there" if s >= 55
                else "Needs work")

    def fixable(self):
        return [t for t in self.tips if t.fix and t.severity >= 1]


# ------------------------------------------------------------------ helpers
def _fx(track, eid):
    return next((e for e in track.fx if e["id"] == eid and e.get("enabled", True)), None)


def _active_audio(project, track):
    """Concatenated clip audio (no silence between clips) for recording-quality checks."""
    parts = [to_mono(project.render_clip(c)) for c in track.clips if not c.muted and c.length > 0]
    return np.concatenate(parts) if parts else np.zeros(0, np.float32)


def audible_lanes(project, kind):
    return [t for t in project.audible_tracks() if t.kind == kind
            and any(c.length > 0 and not c.muted for c in t.clips)]


def _centre(track, audio):
    """Fold down the direct signal with the same pan law and fader as mixdown."""
    gl, gr = dsp.pan_gains(track.pan)
    return (audio[:, 0] * gl + audio[:, 1] * gr) * float(0.5 * dsp.db_to_lin(track.volume_db))


def _beat_window(project, start, n):
    """Beat tracks (processed, with their faders) over the vocal's span -> mono."""
    out = np.zeros(n, np.float32)
    for t in audible_lanes(project, "beat"):
        off, a = project.track_audio(t)
        s0, s1 = max(start, off), min(start + n, off + len(a))
        if s1 > s0:
            out[s0 - start:s1 - start] += _centre(t, a[s0 - off:s1 - off])
    return out


def _compare_phrases(voice, beat, sr):
    """Use the same active 100 ms blocks for both sides. No splicing through words."""
    from scipy.fft import rfft, rfftfreq

    hop = round(sr * .1)
    if len(voice) < 4 * hop:
        return {}

    def levels(x):
        return analysis._window_energy(x[:, None], sr, hop, hop)[:, 0]

    def active(z):
        live = z[z > 1e-6]  # -60 dB floor
        return z > max(1e-6, np.percentile(live, 95) * .02 if len(live) else 0)

    v, b = levels(voice), levels(beat)
    indices = np.flatnonzero(active(v))
    # A loud instrumental break must not close the beat gate under the verse.
    indices = indices[active(b[indices])]
    if len(indices) < 4:
        return {}
    gap = float(10 * np.log10(v[indices].mean() / b[indices].mean()))
    result = dict(vocal_vs_beat_lu=gap, overlap_s=round(len(indices) * hop / sr, 1))
    # Sample throughout the performance with bounded FFT memory.
    if len(indices) > 160:
        indices = indices[np.linspace(0, len(indices) - 1, 160, dtype=int)]
    window = np.hanning(hop).astype(np.float32)
    hz = rfftfreq(hop, 1 / sr)
    band = (hz >= 2000) & (hz < 5000)

    def presence(x):
        frames = x[:len(v) * hop].reshape(-1, hop)[indices]
        spectrum = rfft(frames * window, axis=1)
        return 2 * np.mean(np.sum(np.abs(spectrum[:, band]) ** 2, axis=1)) / (hop * (window @ window))

    vp, bp = presence(voice), presence(beat)
    if min(vp, bp) > 1e-7:  # avoid reporting a ratio of two noise floors
        result["presence_gap"] = float(10 * np.log10(vp / bp))
    return result


def _clip_runs(x, thr=0.99, run=3):
    hot = np.abs(x) >= thr
    if not hot.any():
        return 0
    d = np.diff(np.concatenate([[0], hot.astype(np.int8), [0]]))
    starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    return int(np.sum((ends - starts) >= run))


def _hum(x, sr):
    """-> (base_hz, strength_db) if mains hum (50/60 Hz + harmonics) sticks out."""
    if len(x) < sr:
        return None
    from scipy import signal
    f, p = signal.welch(x[: sr * 60], fs=sr, nperseg=sr // 2)     # 2 Hz resolution
    db = 10 * np.log10(p + 1e-20)
    best = None
    for base in (50.0, 60.0):
        lifts = []
        for h in (1, 2, 3):
            i = int(np.argmin(np.abs(f - base * h)))
            nb = np.r_[db[max(0, i - 12):max(0, i - 4)], db[i + 4:i + 12]]
            lifts.append(db[i] - np.median(nb) if len(nb) else 0)
        s = float(np.mean(lifts))
        if s > 12 and (best is None or s > best[1]):
            best = (base, s)
    return best


def _level_spread(x, sr):
    lv = dsp.block_level_db(x, int(sr * 0.4), "rms")
    act = lv[lv > np.max(lv) - 30] if len(lv) else lv
    if len(act) < 5:
        return 0.0
    return float(np.percentile(act, 95) - np.percentile(act, 10))


def _sibilance(x, sr):
    from scipy import signal
    f, t, Z = signal.stft(x[: sr * 90], fs=sr, nperseg=2048, noverlap=1024)
    mag = np.abs(Z) ** 2
    hi = mag[(f > 5000) & (f < 10000)].sum(axis=0)
    mid = mag[(f > 300) & (f < 3000)].sum(axis=0) + 1e-12
    loud = mag.sum(axis=0) > np.percentile(mag.sum(axis=0), 40)
    if not loud.any():
        return 0.0, 6500.0
    r = 10 * np.log10(hi[loud] / mid[loud] + 1e-12)
    peak = float(np.percentile(r, 97))
    frames = loud.copy()
    frames[loud] = r >= np.percentile(r, 95)
    band = (f > 4000) & (f < 11000)
    hz = float(f[band][int(np.argmax(mag[band][:, frames].mean(axis=1)))]) if frames.any() else 6500.0
    return peak, hz


# ------------------------------------------------------------------ the check
def check_vocal(project, track, progress=None):
    sr = project.sr
    rep = VocalReport(track.id, track.name)
    tips = rep.tips
    say = progress or (lambda *_: None)
    raw = _active_audio(project, track)
    if len(raw) < sr or not np.any(np.abs(raw) > 1e-5):
        tips.append(Tip("Recording", 3, "Nothing to listen to yet", "Record (or import) at least a few seconds "
                        "of vocal on this track first."))
        return rep
    # ---------------- recording quality
    say("Checking the recording…", 0.1)
    peak = float(np.max(np.abs(raw)))
    clips = _clip_runs(raw)
    lv = dsp.block_level_db(raw, 512, "rms")
    act = lv[lv > -60]
    speech = float(np.percentile(act, 90)) if len(act) else -60.0
    floor = float(np.percentile(lv, 8)) if len(lv) else -90.0
    rep.metrics.update(peak_db=dsp.lin_to_db(peak), speech_db=speech, noise_db=floor)
    if clips >= 3:
        tips.append(Tip("Recording", 3, f"Clipping in the recording ({clips} spots)",
                        "The mic signal hit the top and got squared off. That crunch can't be undone by mixing. "
                        "Turn the interface gain down so your loudest words peak around -10 to -6 dB, and re-record "
                        "those lines (punch in with P). Can't re-record? The De-Clipper rebuilds the peaks.",
                        "Add De-Clipper", None if _fx(track, "declip") else dict(type="add_fx", fx="declip"),
                        metric=f"peak {dsp.lin_to_db(peak):.1f} dB"))
    elif peak > 0.97:
        tips.append(Tip("Recording", 1, "Recording peaks right at the top",
                        "No clipping found, but there's no headroom. Next session, back the gain off a little."))
    if speech < -30:
        gain = float(np.clip(-18 - speech, 3, 24))
        tips.append(Tip("Recording", 2, "Recorded quietly",
                        f"Your voice averages {speech:.0f} dB. Effects work better on a healthy level; this raises the "
                        f"clips by {gain:.0f} dB (noise comes up too, so a louder take is better next time).",
                        f"Raise clips +{gain:.0f} dB", dict(type="clip_gain", db=round(gain, 1)),
                        metric=f"{speech:.0f} dB"))
    snr = speech - floor
    if -56 < floor < -32 and 8 < snr < 38:
        sev = 3 if floor > -42 else 2
        has_nr = _fx(track, "noise_reduction")
        tips.append(Tip("Recording", sev, "Background noise between words" + (" (noise reduction is on)" if has_nr else ""),
                        f"The quiet parts sit at {floor:.0f} dB: room noise, fan or hiss. It gets louder once the "
                        "vocal is compressed. " + ("Raise the reduction a bit." if has_nr else
                                                    "This adds Noise Reduction and a gentle gate."),
                        "Reduce noise", dict(type="noise", floor=floor), metric=f"floor {floor:.0f} dB"))
    hum = _hum(raw, sr)
    if hum and not _fx(track, "hum_remover"):
        tips.append(Tip("Recording", 2, f"Electrical hum at {hum[0]:.0f} Hz",
                        "A mains buzz (cables, lights, laptop charger). Hum Remover notches it and its harmonics.",
                        "Remove hum", dict(type="add_fx", fx="hum_remover", params=dict(base_hz=hum[0])),
                        metric=f"+{hum[1]:.0f} dB"))
    # ---------------- processed vocal (what you actually hear)
    say("Rendering the vocal with its effects…", 0.3)
    off, proc = project.track_audio(track)
    pm = _centre(track, proc) if len(proc) else np.zeros(1, np.float32)
    if not np.any(np.abs(pm) > 1e-5):
        tips.append(Tip("Mix", 2, "No vocal in the centre", "Check the fader, inserts and mono playback before adjusting EQ."))
        return rep
    beat = _beat_window(project, off, len(pm))
    has_beat = float(np.max(np.abs(beat))) > 1e-4 if len(beat) else False
    # ---------------- timing
    say("Checking timing against the beat…", 0.45)
    bpm = float(project.bpm or 0)
    if has_beat and bpm > 0 and project.analysis:
        from .automatch import timing_offset
        dry_off, dry = project.render_track_dry(track)
        ms, gain = timing_offset(dry, bpm, project.beat_offset_s - dry_off / sr, sr)
        rep.metrics["timing_ms"] = ms
        if abs(ms) >= 10 and gain > 0.04:
            late = ms < 0
            tips.append(Tip("Timing", 2, f"Vocal sits about {abs(ms):.0f} ms {'late' if late else 'early'}",
                            "Your words land consistently " + ("behind" if late else "ahead of") + " the beat grid. "
                            f"Sliding the whole vocal {abs(ms):.0f} ms puts the attacks in the pocket. (Laid-back on "
                            "purpose? Then leave it.)", f"Nudge {'earlier' if late else 'later'} {abs(ms):.0f} ms",
                            dict(type="nudge", ms=ms), metric=f"{ms:+.0f} ms"))
        else:
            tips.append(Tip("Timing", 0, "Timing sits in the pocket",
                            "No overall push or drag against the beat.", metric=f"{ms:+.0f} ms"))
    elif not project.analysis:
        tips.append(Tip("Timing", 1, "Beat not analysed yet", "Analyse the beat (Auto-Match > Listen to beat) so "
                        "timing, key and delay times can be checked.", "Analyse beat", dict(type="analyse")))
    # ---------------- pitch
    say("Listening to pitch…", 0.6)
    try:
        from .pitch import detect_pitch, melodic_score
        tr = detect_pitch(raw[: sr * 120], sr)
        mel = float(melodic_score(tr, project.a4))
    except Exception:
        tr, mel = None, 0.0
    rep.metrics["melodic"] = mel
    tune = _fx(track, "sib_tune")
    if mel >= 0.35 and not tune and not project.checklist.get("_pitch_edited"):
        style = "Melodic rap" if mel > 0.6 else "Natural"
        tips.append(Tip("Pitch", 2, "Sung parts aren't tuned",
                        f"This take has melody in it ({mel * 100:.0f}% melodic). Tuning to the beat's key makes "
                        f"held notes sit with the music. '{style}' is a good start; fine-tune notes in the Pitch page.",
                        f"Tune: {style}", dict(type="tune", style=style), metric=f"{mel * 100:.0f}% melodic"))
    elif tune:
        tips.append(Tip("Pitch", 0, "Tuning is on", "SIB Tune is locking the vocal to the key."))
    # ---------------- tone
    say("Comparing the tone to a finished vocal…", 0.75)
    bands = analysis.band_energies(pm, sr)
    diff = {k: bands[k] - v for k, v in REF.items()}
    rep.metrics["bands"] = bands
    equalizers = [e["params"] for e in track.fx if e["id"] == "eq" and e.get("enabled", True)]
    if any(params.get("bands") is not None for params in equalizers):
        review_freqs = np.minimum([3500.0, 12000.0], sr * .49)
        curve = [band for params in equalizers for band in eq_bands_from_params(params)]
        pres_now, air_now = dsp.eq_response(sr, curve, review_freqs)
    else:
        params = equalizers[0] if equalizers else {}
        pres_now, air_now = float(params.get("presence_gain", 0)), float(params.get("air_gain", 0))
    if diff["low-mid (250-500)"] > 3:
        cut = float(np.clip(diff["low-mid (250-500)"], 2, 6))
        tips.append(Tip("Tone", 2, "Muddy / boxy low-mids",
                        "Too much 250–500 Hz makes a vocal sound like it's in a cardboard box and clouds the beat's "
                        f"bass. Cutting about {cut:.0f} dB around 300 Hz cleans it up.",
                        f"Cut mud −{cut:.0f} dB", dict(type="eq", mud=-cut), metric=f"+{diff['low-mid (250-500)']:.1f} dB"))
    if diff["bass (60-250)"] > 4:
        tips.append(Tip("Tone", 1, "Boomy low end",
                        "Proximity boom or rumble under the voice. A higher high-pass (~120 Hz) leaves the low end "
                        "to the 808 and kick.", "High-pass at 120 Hz", dict(type="eq", hpf=120.0),
                        metric=f"+{diff['bass (60-250)']:.1f} dB"))
    has_exc = _fx(track, "exciter") is not None
    if diff["presence (2k-5k)"] < -3 and pres_now >= 6 and not has_exc:
        tips.append(Tip("Tone", 1, "Still dull after the EQ boost",
                        "The presence EQ is already high. An exciter adds bite by creating new harmonics instead.",
                        "Add exciter", dict(type="add_fx", fx="exciter"), metric=f"{diff['presence (2k-5k)']:.1f} dB"))
    elif diff["presence (2k-5k)"] < -3 and pres_now < 6:
        boost = float(np.clip(-diff["presence (2k-5k)"], 2, 5))
        tips.append(Tip("Tone", 2, "Dull – lacks presence",
                        "2–5 kHz is where words become clear and cut through. Boosting it brings the vocal forward "
                        "without turning it up.", f"Boost presence +{boost:.0f} dB", dict(type="eq", presence=boost),
                        metric=f"{diff['presence (2k-5k)']:.1f} dB"))
    if diff["air (10k-20k)"] < -15 and not has_exc and not (diff["presence (2k-5k)"] < -3 and pres_now >= 6):
        tips.append(Tip("Tone", 1, "Recording has no top end",
                        "There's almost nothing above 10 kHz (cheap mic, low sample rate or heavy noise reduction). "
                        "EQ can't boost what isn't there; an exciter can synthesise some sparkle.",
                        "Add exciter", dict(type="add_fx", fx="exciter"), metric=f"{diff['air (10k-20k)']:.1f} dB"))
    elif diff["air (10k-20k)"] < -5 and air_now < 5:
        tips.append(Tip("Tone", 1, "Missing air on top",
                        "A gentle shelf above 10 kHz gives the expensive, polished sheen.", "Add air +3 dB",
                        dict(type="eq", air=3.0), metric=f"{diff['air (10k-20k)']:.1f} dB"))
    say("Checking level, dynamics and space…", 0.88)
    shared = _compare_phrases(pm, beat, sr) if has_beat else {}
    rep.metrics.update(shared)
    if shared:
        gap = shared["vocal_vs_beat_lu"]
        presence = shared.get("presence_gap")
        lead = track.role in ("Lead", "Hook")
        target = 0.0 if lead else -6.0
        delta = target - gap
        if abs(delta) > (3 if lead else 4):
            # Suggest one small, audible move. An extreme mismatch needs a gain-stage check.
            new = round(float(np.clip(track.volume_db + np.clip(delta, -3, 3), -60, 12)), 1)
            change = 0 < abs(new - track.volume_db) <= 3.05
            tips.append(Tip("Mix", 2 if abs(delta) > 6 else 1,
                            f"{track.role} may be too {'quiet' if delta > 0 else 'loud'} against the beat",
                            f"During {shared['overlap_s']:.1f} s of shared phrases the centre mix reads {gap:+.1f} LU. "
                            "Try a small fader move and replay the same line. Check the words and drum punch together.",
                            f"Set fader to {new:+.1f} dB" if change else "",
                            dict(type="volume", db=new) if change else None, metric=f"{gap:+.1f} LU"))
        elif lead and presence is not None and presence < -3 and presence < gap - 2:
            # A level mismatch alone is not evidence for a spectral cut.
            beats = audible_lanes(project, "beat")
            bt = beats[0] if len(beats) == 1 else None
            carve = bt is not None and not bt.fx_bypass and not _fx(bt, "beat_carve")
            tips.append(Tip("Tone", 1, "Check whether the beat masks consonants",
                            f"The beat leads by {-presence:.1f} dB in 2–5 kHz while the words play. "
                            "Loop a busy line and compare it in mono. " +
                            ("Try a vocal-triggered dip on the beat." if carve else
                             "Check the backing inserts and lower the competing sound first."),
                            "Enable Beat Carve" if carve else "",
                            dict(type="beat_carve", track=bt.id) if carve else None, metric=f"{presence:+.1f} dB"))
        else:
            tips.append(Tip("Mix", 0, "Level during shared phrases", "Direct vocal against the beat in mono.",
                            metric=f"{gap:+.1f} LU"))
    spread = _level_spread(pm, sr)
    rep.metrics["level_spread_db"] = spread
    comp = _fx(track, "compressor")
    if spread > 13:
        tips.append(Tip("Mix", 2, "Level jumps around",
                        f"Loud and quiet words differ by about {spread:.0f} dB, so some words vanish under the beat. "
                        "Compression (plus a vocal rider) evens it out – the core of a pro vocal sound.",
                        "Even it out", dict(type="compress", spread=spread), metric=f"{spread:.0f} dB"))
    elif spread < 4 and comp:
        tips.append(Tip("Mix", 1, "Might be over-compressed",
                        "Almost no level movement left; it can sound flat and tiring. Try a lower ratio or less "
                        "makeup.", metric=f"{spread:.0f} dB"))
    sib, sib_hz = _sibilance(pm, sr)
    rep.metrics["sibilance"] = sib
    if sib > 2 and not _fx(track, "deesser"):
        tips.append(Tip("Mix", 2, "Harsh S sounds",
                        f"The 'S' and 'T' sounds spike around {sib_hz / 1000:.1f} kHz. A de-esser tames them only "
                        "when they happen.", "Add de-esser", dict(type="add_fx", fx="deesser",
                                                                 params=dict(freq=round(sib_hz, -2))),
                        metric=f"{sib:+.0f} dB"))
    sends = track.sends or {}
    wet = max(sends.values()) if sends else -60
    if wet <= -40 and not track.send_automation and not _fx(track, "reverb") and not _fx(track, "delay"):
        tips.append(Tip("Mix", 1, "Completely dry",
                        "A little shared reverb glues the vocal to the beat. Keep the lead subtle (around -16 dB send).",
                        "Add reverb send", dict(type="send", bus="reverb", db=-16.0 if track.role == "Lead" else -10.0)))
    # ---------------- role & layer separation (lead vs doubles / ad-libs)
    if track.role in ("Lead", "Hook"):
        if abs(track.pan) > 0.1:
            tips.append(Tip("Mix", 2, f"{track.role} is panned off-centre ({track.pan:+.0%})",
                            "Keep the main lead and hook anchored dead centre so the vocal stays focused and "
                            "hits equally hard in headphones, cars and club speakers.",
                            "Centre pan", dict(type="pan", pan=0.0), metric=f"pan {track.pan:+.0%}"))
    elif track.role in ("Double", "Ad-lib", "Harmony"):
        if abs(track.pan) < 0.15:
            # pick the less crowded side among existing backing layers
            others_pan = [o.pan for o in project.vocal_tracks() if o is not track and o.role in ("Double", "Ad-lib", "Harmony")]
            side = -1.0 if sum(1 for v in others_pan if v > 0.1) > sum(1 for v in others_pan if v < -0.1) else 1.0
            target_pan = side * (0.55 if track.role == "Ad-lib" else 0.35)
            tips.append(Tip("Mix", 2, f"{track.role} is stacked dead centre over the lead",
                            f"Panning {track.role.lower()}s off-centre ({target_pan:+.0%}) opens the middle for the "
                            "lead vocal and gives the mix studio width.",
                            f"Pan to {abs(target_pan):.0%} {'R' if target_pan > 0 else 'L'}",
                            dict(type="pan", pan=round(target_pan, 2)), metric="centre"))
        hpf_hz = 0.0
        for params in equalizers:
            if params.get("bands") is not None:
                for b in eq_bands_from_params(params):
                    if b.get("type") == "highpass" and b.get("enabled", True):
                        hpf_hz = max(hpf_hz, float(b.get("freq", 0.0)))
            elif params.get("hpf_on", True):
                hpf_hz = max(hpf_hz, float(params.get("hpf_freq", 0.0)))
        want_hpf = 200.0 if track.role == "Ad-lib" else 170.0
        if hpf_hz < want_hpf - 30:
            tips.append(Tip("Tone", 1, f"{track.role} carries extra low end",
                            f"High-passing {track.role.lower()}s around {want_hpf:.0f} Hz clears room for the lead "
                            "vocal's warmth and keeps the low-mids crisp.",
                            f"High-pass at {want_hpf:.0f} Hz", dict(type="eq", hpf=want_hpf),
                            metric=f"HPF {hpf_hz:.0f} Hz" if hpf_hz else "no HPF"))
        if (track.role == "Ad-lib" and float(sends.get("delay", -60.0)) <= -40
                and not track.send_automation.get("delay") and not _fx(track, "delay")):
            tips.append(Tip("Mix", 1, "Ad-libs have no delay bounce",
                            "A tempo-synced delay send lets ad-libs echo into the gaps between bars and sit deeper "
                            "behind the lead.",
                            "Add delay send (-10 dB)", dict(type="send", bus="delay", db=-10.0)))
    if not equalizers and not comp:
        tips.insert(0, Tip("Mix", 2, "No vocal chain yet",
                           "There's no EQ or compressor on this track. Auto-Match builds a full chain matched to the beat; "
                           "check again afterwards for finer tips.", "Run Auto-Match", dict(type="automatch")))
    if track.fx_bypass:
        for tip in tips:
            if tip.fix and tip.fix["type"] in ("eq", "compress", "noise", "tune", "add_fx", "automatch"):
                tip.fix = None
                tip.fix_label = ""
        tips.append(Tip("Mix", 1, "Vocal inserts are bypassed", "Switch the rack on and listen before editing the chain."))
    say("Done", 1.0)
    order = {a: i for i, a in enumerate(AREAS)}
    tips.sort(key=lambda t: (t.severity == 0, order.get(t.area, 9), -t.severity))
    return rep


# ------------------------------------------------------------------ fixes
def apply_fix(project, track, fix):
    """Perform a Tip's fix on the project model. Returns a short description, or '' if the GUI
    has to do it (analyse / automatch need the app's own flows)."""
    t = fix["type"]
    chain = track.fx

    def ensure(eid, after=None, **params):
        e = next((x for x in chain if x["id"] == eid and x.get("enabled", True)
                  and (eid != "eq" or x["params"].get("bands") is None)), None)
        if e is None:
            e = new_instance(eid)
            if eid == "eq":
                # Apply coaching corrections in their own initially flat insert.
                e["params"].update(hpf_on=False, mud_gain=0.0, nasal_gain=0.0, presence_gain=0.0, air_gain=0.0)
            idx = len(chain)
            if after:
                for i, x in enumerate(chain):
                    if x["id"] in after:
                        idx = i + 1
            chain.insert(idx, e)
        e["enabled"] = True
        e["params"].update({k: v for k, v in params.items() if k in e["params"]})
        return e

    if t == "clip_gain":
        for c in track.clips:
            c.gain_db = float(c.gain_db or 0) + fix["db"]
        return f"Raised {len(track.clips)} clip(s) by {fix['db']:+.0f} dB"
    if t == "noise":
        nr = next((x for x in chain if x["id"] == "noise_reduction"), None)
        if nr is not None:
            nr["enabled"] = True
            nr["params"]["reduction_db"] = min(24.0, float(nr["params"].get("reduction_db", 12)) + 4)
        else:
            chain.insert(0, new_instance("noise_reduction", reduction_db=12.0 if fix["floor"] < -48 else 16.0))
        ensure("gate", after=("noise_reduction", "hum_remover"), threshold_db=round(fix["floor"] + 6, 1), range_db=-18.0)
        return "Noise reduction + gentle gate on"
    if t == "add_fx":
        eid = fix["fx"]
        early = {"declip": (), "hum_remover": ("noise_reduction",), "deplosive": ("noise_reduction", "hum_remover")}
        if eid in early:
            e = next((x for x in chain if x["id"] == eid), None)
            if e is None:
                chain.insert(0, new_instance(eid, **fix.get("params", {})))
            else:
                e["enabled"] = True
                e["params"].update(fix.get("params", {}))
        else:
            ensure(eid, after=("compressor", "eq"), **fix.get("params", {}))
        return f"Added {REGISTRY[eid].name if hasattr(REGISTRY[eid], 'name') else eid}"
    if t == "nudge":
        n = int(round(fix["ms"] / 1000.0 * project.sr))
        for c in track.clips:
            if c.start + n < 0:                 # can't go before 0:00: trim the head instead
                cut = min(-(c.start + n), c.length - 1)
                c.src_in += cut
                c.length -= cut
                c.start = 0
            else:
                c.start += n
        return f"Moved the vocal {fix['ms']:+.0f} ms"
    if t == "tune":
        from .pitch_edit import style_params
        e = ensure("sib_tune")
        e["params"].update(style_params(fix["style"]))
        return f"SIB Tune: {fix['style']}"
    if t == "eq":
        e = ensure("eq", after=("gate", "noise_reduction", "deplosive", "hum_remover", "sib_tune", "eq"))
        p = e["params"]
        if "mud" in fix:
            p["mud_gain"] = float(np.clip(p.get("mud_gain", 0) + fix["mud"], -12, 12))
            p["mud_freq"] = 300.0
        if "hpf" in fix:
            p["hpf_on"], p["hpf_freq"] = True, max(float(p.get("hpf_freq", 90)), fix["hpf"])
        if "presence" in fix:
            p["presence_gain"] = float(np.clip(p.get("presence_gain", 0) + fix["presence"], -12, 12))
        if "air" in fix:
            p["air_gain"] = float(np.clip(p.get("air_gain", 0) + fix["air"], -12, 12))
        return "EQ adjusted"
    if t == "beat_carve":
        bt = project.track(fix["track"])
        if (bt is None or bt.fx_bypass or _fx(bt, "beat_carve")
                or [x.id for x in audible_lanes(project, "beat")] != [bt.id]):
            return ""
        e = next((x for x in bt.fx if x["id"] == "beat_carve"), None)
        if e is None:
            bt.fx.append(new_instance("beat_carve"))
        else:
            e["enabled"] = True
        project.invalidate(bt)
        return "Beat Carve on the beat"
    if t == "compress":
        ratio = 4.0 if fix["spread"] < 18 else 6.0
        ensure("compressor", after=("eq", "sib_tune", "gate"), threshold_db=-24.0, ratio=ratio, attack_ms=8.0,
               release_ms=90.0, auto_makeup=True)
        ensure("vocal_rider", after=("compressor",), target_db=-18.0)
        return f"Compressor ({ratio:.0f}:1) + vocal rider"
    if t == "volume":
        track.volume_db = fix["db"]
        return f"Fader set to {fix['db']:+.1f} dB"
    if t == "pan":
        track.pan = float(np.clip(fix["pan"], -1.0, 1.0))
        if abs(track.pan) < 0.01:
            return "Panned to centre"
        return f"Panned {abs(track.pan):.0%} {'R' if track.pan > 0 else 'L'}"
    if t == "send":
        if track.send_automation.get(fix["bus"]):
            return ""
        track.sends = dict(track.sends or {})
        track.sends[fix["bus"]] = fix["db"]
        return f"{fix['bus'].title()} send at {fix['db']:+.0f} dB"
    return ""          # analyse / automatch: handled by the GUI
