"""Tone and section dynamics on newly directed studio mixes only.

The six-number guide contains five per-octave band energies and an active
three-second loudness span. Never use the source's absolute listening level.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import signal

from .. import analysis, dsp


def _loud(power):
    """Apply the studio's integrated loudness gates to precomputed windows."""
    audible = power[power > 10.**((-70.+.691)/10.)]
    if not len(audible):
        return -70.
    keep = audible[audible > .1*audible.mean()]
    return float(10.*np.log10(keep.mean())-.691)


def _contrast(power):
    if len(power) < 60:
        return 0.
    short = 10.*np.log10(np.maximum(1.e-12, np.convolve(power, np.ones(30)/30., 'valid')))-.691
    playing = short[short > _loud(power)-8.]
    if len(playing) < 12:
        return 0.
    lo, hi = np.percentile(playing, (5, 95))
    return float(hi-lo)


def reference(mono, sr):
    """Small, serializable guide from an on-device mono float recording."""
    from . import finisher
    wave = np.asarray(mono)
    if wave.ndim == 2 and wave.shape[1] == 1:
        wave = wave[:, 0]
    if wave.ndim != 1 or sr < 12000 or len(wave) < 3*sr:
        return None
    # A zero-stride channel view keeps the 128 spread windows identical to
    # the print meter. The analyzer already supplies a float32 mono array.
    channel = np.asarray(wave, dtype=np.float32)[:, None]
    stereo = np.broadcast_to(channel, (len(channel), 2))
    measured = finisher._band_profile(stereo, sr, spread=True)
    if not -60. < measured["Mid"] <= 12.:
        return None
    power = analysis._window_energy(channel, sr, int(.4*sr), int(.1*sr))[:, 0]
    if not np.all(np.isfinite(power)):
        return None
    tone = [float(np.clip(value, -80., 12.)) for value in measured.values()]
    return tuple(round(value, 2) for value in (*tone, _contrast(power)))


def _balance(plan):
    director = plan.get("director")
    balance = director.get("balance") if isinstance(director, dict) else None
    if (isinstance(balance, (tuple, list)) and len(balance) == 6
            and all(type(v) in (int, float) and -80. <= v <= 12. for v in balance[:5])
            and type(balance[5]) in (int, float) and 0. <= balance[5] <= 40.
            and balance[2] > -60.):
        return balance


def targets(plan, profile):
    """Keep profile character, then follow a guide within musical limits."""
    from . import finisher
    design = (plan or {}).get("design") or {}
    if (design.get("session_mix") != 1 or design.get("mix_pass") != 1
            or not finisher.active(plan) or profile.key == "nashville_warm"):
        return None
    # Rounded robust centers for music with a pronounced rhythm section.
    # Acoustic and vocal productions keep more of their own curve.
    weight = {"modern_punch": .82, "radio_gloss": .57,
              "analog_tape": .38, "vocal_ready": .27}[profile.key]
    default = np.array(finisher._BALANCE[profile.key])
    tone = default + weight*(np.array([8.7, 4.1, 0., -5.6, -6.7])-default)
    span = 5.4 + weight*1.35
    balance = _balance(plan)
    if balance:
        # A phone source can be narrow-band. Ignore missing bands. Keep
        # any one bright, dark or bass-heavy guide from taking over the print.
        measured = np.array(balance[:5], dtype=float)
        rel = measured-measured[2]
        valid = (rel > -30.) & (measured > -79.)
        tone += valid*np.clip(rel-tone, -5., 5.)*(.36+.32*weight)
        if balance[5] > 0.:
            span += .65*(np.clip(balance[5], 3., 9.)-span)
    return (*map(float, tone), float(span))


@dataclass
class Sections:
    """Reuse one K-weighted scan for the section meter and overall span."""
    power: np.ndarray
    hop: int
    block: int
    depth: float

    def loud(self, start, end):
        first = (start+self.hop-1)//self.hop
        last = (end-self.block)//self.hop + 1
        return _loud(self.power[first:max(first, last)])

    def shape(self, ranges, levels):
        """Make an underplayed contrast by easing the approach to hooks.

        Leave already-quiet sections and full-band peaks intact. Existing
        bloom automation supplies smooth transitions and the final return.
        """
        if self.depth <= 0.:
            return
        hooks = [loud for _, _, role, loud in ranges if role == "Hook" and loud > -55.]
        if not hooks:
            return
        peak = np.median(hooks)
        for idx, (_, _, role, loud) in enumerate(ranges):
            if role not in ("Intro", "Verse", "Outro") or loud <= -55.:
                continue
            edge = role != "Verse"
            room = np.clip(loud-peak+(5.5 if edge else 3.1), 0., 2.)
            change = min(room, self.depth*(1. if edge else .73))
            levels[2*idx] -= change
            levels[2*idx+1] -= change


def sections(x, sr, target):
    """Measure only full songs. Loops and short previews keep their own shape."""
    if target is None or len(x) < 12*sr:
        return None
    block, hop = int(.4*sr), int(.1*sr)
    power = analysis._window_energy(x, sr, block, hop).sum(axis=1)
    span = _contrast(power)
    # Reserve some of the lift for the existing chorus move.
    depth = float(np.clip((target[-1]-span-.65)*.63, 0., 1.8))
    return Sections(power, hop, block, depth)


def center_detail(x, sr, target):
    """Lift quiet upper harmonics between drum hits on the private master.

    Return the maximum dynamic EQ setting for the finishing report.
    """
    if sr < 16000 or len(x) < sr*3:
        return 0.
    n = 1 << round(np.log2(sr*.09))
    bins = np.searchsorted(np.fft.rfftfreq(n, 1./sr), (230, 950, 2000, 4200))
    # Estimate the sustained center independently of the stereo room.
    # Sparse clap and hat peaks can dominate a full-band average.
    win = np.hanning(n).astype(np.float32)
    win *= np.sqrt(2./(n*np.dot(win, win)))
    count = min(384, 2*len(x)//n)
    u = np.arange(count)
    points = np.rint((u+.95*(u*.618034 % 1.))*(len(x)-n)/count).astype(int)
    powers = []
    for a in points:
        center = (x[a:a+n, 0]+x[a:a+n, 1])*.5
        p = np.abs(np.fft.rfft(center*win))**2
        powers.append([p[i:j].sum() for i, j in zip(bins, bins[1:])])
    power = np.asarray(powers)
    body = float(power[:, :2].mean(axis=0).sum())
    if body < 1.e-6:
        return 0.
    clipped = np.minimum(power, np.percentile(power, 90, axis=0))
    _, edge, detail = 10.*np.log10(np.maximum(clipped.mean(axis=0)/body, 1.e-12))
    # The typical 2–4.2 kHz level sits about 17 dB below the musical body
    # after clipping the loudest tenth of each band. Require a dip against
    # both the body and the adjacent octave. Fade out for missing bands.
    lack = min(edge-5.5, -17.+.45*(target[3]+5.6))-detail
    gain = round(float(np.clip(lack*.84, 0., 3.8)*np.clip((detail+35.)/6., 0., 1.)), 2)
    if gain < .3:
        return 0.
    from scipy.ndimage import uniform_filter1d
    # A zero-phase bandpass includes the transition from a note to its
    # upper harmonics. Keep original samples either side of each block.
    # The 16 ms local power backs the boost off over strong attacks.
    sos = signal.butter(2, [970., 3380.], btype="bandpass", fs=sr, output="sos").astype(np.float32)
    guard = round(.018*sr)
    history = np.zeros(guard, np.float32)
    threshold = .23*body
    amount = 10.**(gain/20.)-1.
    for a in range(0, len(x), 65536):
        block = x[a:a+65536]
        src = x[a:a+len(block)+guard]
        center = .5*(src[:, 0]+src[:, 1])
        local = np.concatenate((history, center))
        history = local[len(block):len(block)+guard].copy()
        band = signal.sosfilt(sos, local)
        band = signal.sosfilt(sos, band[::-1])[::-1]
        energy = uniform_filter1d(band*band, round(.016*sr))
        add = (band*(amount*threshold/(threshold+energy)))[guard:guard+len(block)]
        add[(block[:, 0] == 0.) & (block[:, 1] == 0.)] = 0.
        block += add[:, None]
    return gain


def upper_detail(x, sr, target, plan):
    """Bring up weak harmonics between strikes on the private stereo bus."""
    import re
    from scipy.ndimage import uniform_filter1d, maximum_filter1d
    director = plan.get("director")
    if (sr < 22050 or len(x) < 3*sr or not isinstance(director, dict)
            or director.get("mode") == "classic" or director.get("version") != 1
            or not (director.get("staging") or director.get("band"))
            or plan.get("lofi") or plan.get("vocal_hook") or plan.get("kit_source")
            or plan.get("embedded_kit") or (plan.get("treatment") or {}).get("enabled") is False
            or re.search(r"\b(?:dark(?:er)?|lo[ -]?fi|dusty|muffled|(?:no|less|soft) (?:treble|highs|brightness))\b",
                         plan.get("idea") or "", re.I)):
        return

    # Sample both channels after the existing EQ. The loudest tenth of a
    # band can consist entirely of snare attacks, even in a very dull bed.
    n = 1 << round(np.log2(sr*.043))
    win = np.hanning(n).astype(np.float32)
    win *= np.sqrt(2./(n*np.dot(win, win)))
    bins = np.searchsorted(np.fft.rfftfreq(n, 1./sr), (230, 2000, 4200, 7600, 11000))
    count = min(384, 2*len(x)//n)
    u = np.arange(count)
    points = np.rint((u+.95*(u*.618034 % 1.))*(len(x)-n)/count).astype(int)
    powers, lines = [], []
    for a in points:
        p = np.abs(np.fft.rfft(x[a:a+n].T*win, axis=1))**2
        stereo = .5*(p[0]+p[1])
        powers.append([stereo[i:j].sum() for i, j in zip(bins, bins[1:])])
        top = stereo[bins[1]:bins[-1]]
        lines.append(top.max()/max(1.e-16, top.mean()))
    power = np.asarray(powers)
    playing = power[:, 0] > max(1.e-8, np.percentile(power[:, 0], 90)*.01)
    active = power[playing]
    if len(active) < 20 or active[:, 0].mean() < 1.e-6:
        return
    # Steady broadband noise has little movement or pitch definition.
    quiet, loud = np.percentile(active[:, 1:].sum(axis=1), (20, 80))
    if loud < 2.5*quiet and np.median(np.asarray(lines)[playing]) < 14.:
        return
    body = float(active[:, 0].mean())
    upper = np.minimum(active[:, 1:], np.percentile(active[:, 1:], 90, axis=0))
    observed = 10.*np.log10(np.maximum(upper.mean(axis=0)/body, 1.e-12))

    # Robust typical levels relative to 230 Hz–2 kHz. Use a valid guide's
    # tilt to select the missing octave, without matching its loudness.
    guide = _balance(plan)
    mid, top = target[3:5]
    if guide and min(guide[3:5]) > max(-79., guide[2]-30.):
        mid, top = guide[3]-guide[2], guide[4]-guide[2]
    tilt = np.clip([mid+5.6, top+6.7, top+6.7], -8., 8.)
    expected = np.array([-17.8, -16.5, -21.2])+.9*tilt
    need = np.clip(expected-observed-.45, 0., 8.)*np.clip((observed+42.)/10., 0., 1.)
    presence, air = need[0], .54*need[1]+.46*need[2]
    gain = round(float(min(5., max(presence, air)*.84)), 2)
    if gain < .6:
        return
    lo = 1700.+1450.*max(0., 1.-presence)
    hi = min(.454*sr, 10100.-5200.*max(0., 1.-air/2.8))
    sos = signal.butter(2, [lo, hi], btype="bandpass", fs=sr, output="sos").astype(np.float32)
    guard = round(.026*sr)
    history = np.zeros((guard, 2), np.float32)
    amount = 10.**(gain/20.)-1.
    for a in range(0, len(x), 65536):
        block = x[a:a+65536]
        local = np.concatenate((history, x[a:a+len(block)+guard]))
        history = local[len(block):len(block)+guard].copy()
        band = signal.sosfilt(sos, local, axis=0)
        band = signal.sosfilt(sos, band[::-1], axis=0)[::-1]
        # Link the stereo gain. Back off around strikes and isolated clicks.
        # A second gate rejects near-silence. Smooth before removing overlap.
        power = .5*(band[:, 0]**2+band[:, 1]**2)
        above = np.maximum(uniform_filter1d(power, round(.015*sr)),
                           .07*maximum_filter1d(power, round(.012*sr)))
        total = uniform_filter1d(.5*(local[:, 0]**2+local[:, 1]**2), round(.032*sr))
        limit = np.minimum(.095*body, .16*total)
        move = limit**2/(limit**2+above**2+1.e-22)
        move *= np.clip((above/body-.00004)/.00022, 0., 1.)
        s = slice(guard, guard+len(block))
        amount_now = uniform_filter1d(move, round(.008*sr))[s]*amount
        delta = band[s]*amount_now[:, None]
        delta[block == 0.] = 0.
        block += delta
    return round(float(np.sqrt(lo*hi))), gain


def equalize(x, sr, target):
    """Balance the private post-polish stereo bus before the limiter."""
    from . import finisher
    measured = finisher._band_profile(x, sr, spread=True)
    if measured["Mid"] < -55.:
        return x, []
    relative = np.asarray(list(measured.values()))-measured["Mid"]
    delta = np.asarray(target[:5])-relative
    centers = (65., 160., 610., 3100., min(8100., .37*sr))
    # When several independent bands all read low, let a crowded middle
    # recede instead of lifting both extremes. Never fill an empty band.
    valid = [i for i in (0, 1, 3, 4)
             if relative[i] > -28. and centers[i] < .44*sr and (i != 4 or sr >= 18000)]
    middle = (float(np.clip((1.-np.median(delta[valid]))*.55, -2., 0.))
              if len(valid) >= 3 else 0.)
    filters, moves = [], []
    for i, (name, _, _, _) in enumerate(finisher._BANDS):
        if i == 2:
            gain = middle
        elif i in valid:
            # The center cut has already closed part of every gap.
            diff = delta[i]+middle
            distance = max(0., abs(diff)-(1.35 if i in (0, 4) else .95))
            gain = float(np.clip(np.sign(diff)*distance*.53, -2., (1.1, 2., 0., 2.1, 2.)[i]))
            if gain > 0:
                gain *= min(1., (relative[i]+28.)/5.)
        else:
            continue
        if abs(gain) < .22:
            continue
        kind = {0: "lowshelf", 4: "highshelf"}.get(i, "peak")
        hz, gain = centers[i], round(float(gain), 2)
        filters.append(dsp.biquad_sos(kind, hz, sr, .72 if i in (0, 4) else .88, gain))
        moves.append((name, hz, gain))
    if filters:
        sos = np.vstack(filters)
        state = np.zeros((len(sos), 2, 2), np.float64)
        for i in range(0, len(x), 65536):
            block = x[i:i+65536]
            block[:], state = signal.sosfilt(sos, block, axis=0, zi=state)
    return x, moves
