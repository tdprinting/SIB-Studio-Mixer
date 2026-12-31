"""Leave room for a lead without changing the tune, tempo or player edits."""
from __future__ import annotations

import numpy as np

from .drums import apply_swing, swing_for
from . import country_trap


DENSITY = {"open": "Spacious", "balanced": "Balanced", "full": "Full", "original": "Original"}
CYMBALS = ("hat", "openhat", "ride", "pedal", "crash", "shaker", "cabasa")
BACK = ("snare", "clap", "rim", "snap")


def active(plan):
    return plan.get("density") in ("balanced", "open", "full")


def automatic(plan):
    return active(plan) and not plan.get("reference") and "drums" not in plan.get("edited_parts", ())


def _accents(plan, bar):
    if not (plan.get("sketch") or {}).get("follow") or bar.role not in ("Hook", "Loop", "Loop A", "Loop B"):
        return {}
    source = (bar.i + 4 * (bar.role == "Loop B")) % plan["loop_bars"]
    return {round(t % 16): v for t, _, _, v in plan["melody"] if t // 16 == source}


def feet(plan, bar, kit):
    """Resolve collisions *after* the clip and turnaround writers, before writing bass."""
    if not automatic(plan) or plan["style"] in ("jersey", "country", "latin_trap"):
        return kit
    kicks = [n for n in kit if n[1] == "kick"]
    if not kicks:
        return kit
    r = plan["rhythm"]
    lead = _accents(plan, bar)
    sparse = plan["density"] == "open" or plan.get("take") == "Space"
    # Keep the downbeat and the signature first syncopation. A pickup from
    # another writer must not create a second kick immediately beside either.
    def priority(note):
        t, _, vel = note
        return (t == 0, t in lead, t in r["cell"], vel, -t)

    keep = []
    swing = swing_for(plan)
    for t, _, _ in sorted(kicks, key=priority, reverse=True):
        at = apply_swing(t, swing)
        # A step-15 pickup can run straight into the *next* kick, especially
        # with swing at double-time tempos. Reserve it for explicit fills.
        if at >= 15 and (r["fills"] != "more" or (16-at)*15000/plan["bpm"] < 90):
            continue
        if any(abs(t-k) < 1.75 or abs(at-apply_swing(k, swing))*15000/plan["bpm"] < 90 for k in keep):
            continue
        if sparse and len(keep) >= 3 and bar.role != "Pre-Hook":
            continue
        keep.append(t)
    selected = {t: max(n for n in kicks if n[0] == t) for t in keep}
    return sorted([n for n in kit if n[1] != "kick"] + list(selected.values()))


def hands(plan, bar, kit):
    """Play one cymbal per stroke. Trade embellishments with the lead in phrases."""
    if not kit or not automatic(plan):
        return kit
    r = plan["rhythm"]
    lead = _accents(plan, bar)
    sparse = plan["density"] == "open" or plan.get("take") == "Space"
    exposed = bar.role in ("Bridge", "Intro", "Outro") or (bar.role == "Verse" and bar.i < 4)
    restrained = r["fills"] != "more" and plan["density"] != "full"
    train = (plan.get("playing") or {}).get("country") == "train"
    from . import country_player
    shuffle = (sparse and (plan.get("playing") or {}).get("country") == "shuffle"
               and not r.get("hook_edits") and swing_for(plan) >= .1
               and country_player.band_performance(plan) == "shuffle")
    from .rap import steady
    # In the steady half-time arrangement the quarter-note hat is the
    # reference pulse throughout, including on the first beat of a hook.
    if steady(plan) and any(t == 0 and v == "hat" for t, v, _ in kit):
        kit = [h for h in kit if h[1] != "crash" or h[0] != 0]
    # Reuse a rest on alternating bars, move the answer when the section returns.
    seed = r["seed"] + bar.visit + bar.phrase
    gap = (2, 10, 6, 14)[(seed + 2 * (bar.i % 2)) % 4]
    kicks = {round(t) for t, v, _ in kit if v == "kick"}
    both = {round(t) for t,v,w in kit if v in BACK and w >= 62} & kicks
    out, cymbals, back = [], [], []
    for t, voice, vel in sorted(kit, key=lambda n: (
            n[1] == "crash", n[1] in ("hat", "ride", "openhat"), n[2]), reverse=True):
        step = round(t)
        weak = abs(t-step) < .24 and step % 4 != 0
        if voice in CYMBALS:
            if any(abs(t-u) < .28 for u in cymbals):
                continue
            if restrained and step in both and voice in ("hat", "pedal", "shaker", "cabasa") and not train:
                if weak or plan["style"] in ("pop", "country", "afro"):
                    continue
            if weak and restrained and voice in ("hat", "shaker", "cabasa", "pedal"):
                # Do not pull the first hit out of a triplet or roll.
                roll = any(v == voice and .28 <= abs(u-t) < 1.25 for u, v, _ in kit)
                # A quiet shuffle has only two upbeat strokes in the whole
                # bar. Its pickup into three is the only audible swing when
                # the lead rests. The second pickup may yield to the fill.
                pickup = shuffle and voice == "hat" and step == 6 and step not in kicks
                if not (roll or pickup) and (step == gap and (exposed or sparse or len(lead) >= 4)
                        or sparse and exposed and step % 2 == 0
                        or step in lead and step in kicks and len(lead) >= 4):
                    continue
            cymbals.append(t)
        elif voice in BACK:
            if any(abs(t-u) < .22 for u in back):
                continue
            ghost = weak and vel < 66 and not train
            if ghost and restrained and (step in kicks or step in lead or sparse
                    or r["fills"] == "off" or (exposed and not bar.last)):
                continue
            if voice == "rim" and weak and restrained and len(lead) >= 4 and not bar.last:
                continue
            back.append(t)
        elif voice in ("perc", "deadpluck") and restrained and (step in lead or sparse and exposed):
            continue
        out.append((t, voice, vel))
    return sorted(out)


def calibrate(audio, sr, plan, part):
    """Trim sustained loudness outliers. One gain per performance preserves accents."""
    if not active(plan) or part not in ("drums", "bass", "chords", "melody", "counter"):
        return
    if part == "counter" and (not (plan.get("sketch") or {}).get("follow") or plan.get("vocal_hook")):
        return
    natural = plan["style"] == "country" and not country_trap.rhythm_bus(plan, part)
    nashville_mix = natural and (plan.get("design") or {}).get("studio_mix") == 1 and (
        (plan.get("playing") or {}).get("country") not in ("brushes", "train"))
    nashville_90s = nashville_mix and (plan.get("design") or {}).get("nashville_90s") == 1
    if nashville_90s:
        target = {"drums": -17.0, "bass": -18.2, "chords": -22.2, "melody": -20.5, "counter": -22.5}[part]
    elif nashville_mix:
        target = {"drums": -17.2, "bass": -18.5, "chords": -22.8, "melody": -19.5, "counter": -25.0}[part]
    else:
        target = {"drums": -20 if natural else -15.5, "bass": -21 if natural else -17,
                  "chords": -26 if natural else -25, "melody": -26.5 if natural else -22.5,
                  "counter": -29.5}[part]
    block = max(1, sr // 10)
    body = audio[:len(audio)//block*block]
    if not len(body):
        return
    frames = body.reshape(len(body)//block, -1)
    energy = np.einsum("ij,ij->i", frames, frames) / frames.shape[1]
    peak = float(energy.max())
    if peak < 1.e-8:
        return
    loud = 10 * np.log10(np.percentile(energy[energy > peak * .01], 85))
    # Never amplify noise or defeat a soft kit. Give quiet leads a little help.
    if nashville_mix:
        limit = {"drums": 6.0, "bass": 3.0, "chords": 1.0, "melody": 4.0, "counter": 5.0}[part]
    else:
        limit = {"melody": 2.6, "counter": 4., "chords": 1.5 if natural else 0.}.get(part, 0.)
    audio *= 10 ** (float(np.clip(target-loud, -8.5, limit)) / 20)


def make_room(audio, sr, plan, part, events, sps):
    """Lower accompaniment only during played phrases, with a soft lead-in and recovery."""
    from . import production_mix, refrain, studio_depth
    modern = production_mix.active(plan)
    layers = bool(plan.get("vocal_hook") and studio_depth.active(plan))
    behind_voice = (modern and part == "melody" and plan.get("vocal_hook")
                    and plan["sounds"].get("counter") == "live:voxair"
                    and "melody" not in plan.get("edited_parts", ())
                    and (layers or "lead" not in plan["vocal_hook"].get("muted", ())))
    if not active(plan) or not behind_voice and part not in ("chords", "counter"):
        return
    if part == "counter" and (plan.get("vocal_hook") or "counter" in plan.get("edited_parts", ())):
        return
    if part == "chords" and "chords" in plan.get("edited_parts", ()):
        return
    # Build the detector on a 100 Hz control clock, including held notes
    # that cross bars. No full-length sidechain or resynthesis per fader move.
    stride = max(1, round(sr / 100))
    size = (len(audio) + stride - 1) // stride
    detector = np.zeros(size, np.float32)
    swing = swing_for(plan)
    scale = sr * sps / stride
    sources = ("melody", "counter") if part == "chords" else ("counter",) if behind_voice else ("melody",)
    for source in sources:
        notes = events.get(source, ())
        vocal = layers and source == "counter"
        if vocal:
            # Keep ducking for the voices still in the mix. A muted singer
            # can supply a sample to a chop without leaving a hole in the band.
            notes = refrain.audible(plan, notes)
        for t, d, _, v, *_ in notes:
            i = max(0, round(apply_swing(t, swing) * scale))
            stop = round(apply_swing(t+d, swing)*scale) if vocal else i+round(d*scale)
            end = min(size, max(i+3, stop))
            strength = min(1., v / 91.) * (.74 if source == "counter" and not behind_voice else 1.)
            if i >= end:
                continue
            seg = detector[i:end]
            np.maximum(seg, strength, out=seg)
    if not detector.any():
        return
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    release = min(24, max(12, round(1.45 * scale)))
    env = maximum_filter1d(detector, release+1, origin=release//2-2)
    env = uniform_filter1d(env, release, origin=release//2-3)
    depth = {"open": 5.2, "balanced": 3.25, "full": 1.65}[plan["density"]]
    if plan["style"] == "country":
        depth *= .68
    if part == "counter":
        depth += 1.5
    if modern and part == "chords":
        depth *= .65
    if behind_voice:
        depth = 2.35
    gains = 10 ** (-depth * env / 20)
    # Linear interpolation in blocks bounds scratch storage on long projects.
    alpha = np.arange(stride, dtype=np.float32) / stride
    for i in range(0, size, 1024):
        g = gains[i:i+1025]
        if len(g) <= 1024:
            g = np.append(g, g[-1])
        curve = (g[:-1,None] + np.diff(g)[:,None] * alpha).ravel()
        segment = audio[i*stride:i*stride+len(curve)]
        if modern and part in ("melody", "chords") and segment.shape[1] == 2:
            # Clear a place in the centre, leaving the instrument's stereo
            # reflections audible through the note. Only the mid signal moves.
            mid = (segment[:, 0]+segment[:, 1])*.5
            segment += (mid*(curve[:len(segment)]-1.))[:, None]
        else:
            segment *= curve[:len(segment), None]
