"""Ease long automatic sub notes where the kick has lost its dynamic contrast."""
from __future__ import annotations

import numpy as np


def _eligible(plan):
    from . import director_depth
    d = plan.get("director")
    if (not isinstance(d, dict) or d.get("pocket") != 2 or d.get("mode") == "classic"
            or not isinstance(d.get("staging"), dict) or d["staging"].get("version") != 1
            or plan.get("palette") != "session" or plan.get("kit_source") or plan.get("embedded_kit")
            or (plan.get("sounds") or {}).get("bass") != "synth:808"
            or {"drums", "bass"}.intersection(plan.get("edited_parts", ()))
            or (plan.get("rhythm") or {}).get("bass") != "auto"
            or any(isinstance(row, dict) and "kick" in row
                   for row in (plan.get("rhythm") or {}).get("hook_edits", ()))):
        return False
    return bool(director_depth.stage(plan, "bass"))


def release(plan, sr, kit, bass, curve):
    """Add a slow pre-fader ride in dB, then let the music meter hear that ride."""
    if sr < 12000 or len(curve) < 8 or not _eligible(plan):
        return
    from . import auto_mix

    # Read the actual low drum peaks. A clap and a held tom are poor references.
    kick = kit.bands(0, 2)
    strikes = (kick >= np.roll(kick, 1)) & (kick > np.roll(kick, -1))
    strikes[0] = True
    strikes[-1] = False
    strikes &= (kick > max(-50., float(kick.max())-11.)) & (kick >= kit.active()-6.)
    if np.count_nonzero(strikes) < 3:
        return
    radius = max(3, round(120*sr/(kit.step*max(40., plan["bpm"]))))
    high = float(np.percentile(kick[strikes], 75))
    # Measure the player after any fast sidechain and existing masking moves.
    # A short note or bass pickup should still stand out above a quiet bed.
    bed = bass.spectrum[:, :2].sum(axis=1)*np.power(10., curve/10.)
    held = auto_mix._db(auto_mix._smooth(bed, radius))
    touch = auto_mix._smooth(strikes, radius)*radius
    playing = (touch > .2) & (held > max(-50., high-15.))
    if np.count_nonzero(playing) < radius:
        return
    # The low stem must leave room for the kick after the bus compressor
    # and limiter. About eleven dB over the held note at this pre-fader
    # meter still leaves an audible sustained fundamental on the print.
    excess = held-high+10.75
    center = float(np.percentile(excess[playing], 65))
    if center <= .3:
        return
    # Make a single level decision across the take. Ease it out toward
    # rests and bass solos with a slower envelope than the kick sidechain.
    protect = np.clip((excess+5.)/5., 0., 1.)
    pulse = np.clip(auto_mix._smooth(strikes, 2*radius)*radius*1.9, 0., 1.)
    amount = min(2.85, center*.65)
    curve -= amount*auto_mix._smooth(protect*pulse, radius)
