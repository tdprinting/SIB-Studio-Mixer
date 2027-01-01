"""Balance sustained music against the rhythm section on new automatic mixes.

The first auto-mix rides resolve individual collisions. Here a longer
meter gives a held chord and a drum hit the weight each has over a beat.
Work from the original pre-fader readings and the moves already made.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import signal

from . import auto_mix, country_trap, sends, studio_depth, voices


def listen(plan, sr, drum, bass, bass_curve):
    """Build a small rhythm reference without retaining any audio buffers."""
    if (plan.get("design") or {}).get("session_mix") != 1:
        return None
    if plan.get("style") == "country" and not country_trap.active(plan):
        return None
    if not len(drum.spectrum) or len(drum.spectrum) != len(bass.spectrum):
        return None

    # A long pad or a single isolated hit is not a pulse reference.
    kick = drum.bands(0, 3)
    strikes = kick > max(-51., float(kick.max()) - 14.)
    if np.count_nonzero(strikes[1:] & ~strikes[:-1]) < 2:
        return None
    bass_db = bass.bands(0, 3) + bass_curve
    if bass_db.max() < -51.:
        return None
    radius = max(3, round(1.2*60*sr / (drum.step * max(40., plan.get("bpm", 120)))))
    body = drum.spectrum.sum(axis=1) + bass.spectrum.sum(axis=1)*np.power(10., bass_curve/10.)
    rhythm = auto_mix._db(auto_mix._smooth(body, radius))
    # Ignore breaks and count-ins. One reference keeps a quiet opening
    # quiet and does not chase every hole between syncopated bass notes.
    playing = rhythm > max(-52., rhythm.max()-15.)
    together = playing & (auto_mix._smooth(strikes, radius) > .02) & (bass_db > bass_db.max()-20.)
    if np.count_nonzero(together) < radius:
        return None
    reference = float(np.percentile(rhythm[playing], 65))
    pulse = None
    if plan.get("director"):
        from . import director_depth
        if director_depth.stage(plan, "melody") or director_depth.stage(plan, "chords"):
            pulse = auto_mix._smooth(np.clip((rhythm-reference+16.)/12., 0., 1.), radius)
    return Balance(plan, sr, radius, reference, len(rhythm), pulse)


@dataclass
class Balance:
    plan: dict
    sr: int
    radius: int
    reference: float
    frames: int
    pulse: np.ndarray | None = None

    def trim(self, part, audio, meter, curve):
        """Update the center ride in dB. Return an optional side gain."""
        if len(curve) != self.frames or part in voices.vocal_parts(self.plan):
            return 0.
        # Body and lower presence dominate a sustained instrumental line.
        # Weight the upper pick and stick transients less heavily.
        body = meter.spectrum[:, 3:7].sum(axis=1) + .22*meter.spectrum[:, 7:].sum(axis=1)
        power = body * np.power(10., curve/10.)
        levels = auto_mix._db(auto_mix._smooth(power, self.radius))
        active = levels > max(-53., levels.max()-15.)
        if np.count_nonzero(active) < self.radius:
            return 0.

        mid, side = studio_depth.stereo_energy(audio)
        if mid < 1.e-10 or side > mid:
            return 0.
        ratio = side/mid
        # A wide accompaniment contributes on both speakers even when the
        # center-only masking meter reads low. Never boost a quiet reply.
        margin = {"melody": 13.3, "chords": 13.4, "counter": 11.5}[part]
        limit = {"melody": 6.25, "chords": 4., "counter": 2.6}[part]
        excess = levels + 10.*np.log10(1.+ratio) - self.reference + margin
        base = np.percentile(excess[active], 63)
        # Keep most of the move common to the performance so that a fill,
        # answering note or trailing echo retains its natural dynamics.
        ride = np.clip(.67*base, 0., limit)*.72 + np.clip(.67*excess, 0., limit)*.28
        if self.pulse is not None and part != "counter":
            from . import director_color
            player = director_color.player(self.plan, part)
            if player:
                # Preserve a featured intro and answers in the rests.
                # Ease a forward instrument back only under the rhythm.
                depth = 3.65 if player in director_color.BARS else 2.15
                ride += self.pulse * np.clip((excess+3.)/6., 0., 1.) * depth
        if np.max(ride) < .1:
            return 0.
        curve -= auto_mix._smooth(ride, self.radius//2)
        if sends.route(self.plan, part).room != "auto" or ratio < .0001:
            return 0.
        # Preserve the existing room and pan. Never create a synthetic
        # double from a mono source or extend a very wide recording.
        target = {"melody": .32, "chords": .58, "counter": .49}[part]
        return min(1., max(0., target/np.sqrt(ratio)-1.)) * min(1., float(np.max(ride))*.34)

    def spread(self, audio, amount):
        """Raise existing upper sides only. Keep the mono fold and written rests."""
        sos = signal.butter(2, 205., btype="highpass", fs=self.sr, output="sos").astype(np.float32)
        # Retain a short guard of the *original* side on each edge. The
        # forward/backward filter has decayed before the printed samples.
        guard = round(.028*self.sr)
        history = np.zeros(guard, np.float32)
        for i in range(0, len(audio), 65536):
            block = audio[i:i+65536]
            src = audio[i:i+len(block)+guard]
            side = (src[:, 0]-src[:, 1])*.5
            local = np.concatenate((history, side))
            history = local[len(block):len(block)+guard].copy()
            hi = signal.sosfilt(sos, local)
            hi = signal.sosfilt(sos, hi[::-1])[::-1]
            delta = hi[guard:guard+len(block)]*np.float32(amount)
            delta[(block[:, 0] == 0.) & (block[:, 1] == 0.)] = 0.
            block[:, 0] += delta
            block[:, 1] -= delta
