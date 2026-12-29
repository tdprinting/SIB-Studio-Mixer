"""Timing and attack clearance for generated lead returns only."""
from __future__ import annotations

from bisect import bisect_left

import numpy as np

from . import drums


def enabled(plan):
    return ((plan.get("design") or {}).get("echo_pocket") == 1
            and plan.get("style") != "country" and plan.get("density") != "original"
            and "melody" not in plan.get("edited_parts", ())
            and not (plan.get("reference") or plan.get("sketch") or plan.get("instrument_clip")))


class LeadClock:
    """Local score, absolute rounding. Never treat a ringing bar as a new pick."""

    def __init__(self, plan, sr, score):
        self.step = 15.*sr/plan["bpm"]
        self.offset = plan.get("_audition", {}).get("start", 0)
        self.origin = round(self.offset*(15./plan["bpm"])*sr)
        self.swing = drums.swing_for(plan)
        self.notes = sorted({t for t, d, _, v, *_ in score["melody"] if d > 0 and v > 0})
        self.attacks = [self.frame(t) for t in self.notes]
        # Leave the onset clear through the player's small push/pull. Include
        # a straight repeat just ahead of the late subdivision in this dip.
        lead = round(min(.080*sr, max(.035*sr, self.swing*self.step+.012*sr)))
        fade = round(.025*sr)
        hold = round(.035*sr)
        release = round(min(.11*sr, .6*self.step))
        self.before = lead+fade
        self.gain = np.interp(np.arange(self.before+hold+release),
                              [0, fade, self.before+hold, self.before+hold+release],
                              [1., .19, .19, 1.]).astype(np.float32)

    def frame(self, t):
        return round(drums.apply_swing(self.offset+t, self.swing)*self.step)-self.origin

    def capture(self, bar, size):
        """One attack, stopping before a new note, bar or the lead's own delay."""
        i = bisect_left(self.notes, bar*16)
        if i == len(self.notes) or self.notes[i] >= (bar+1)*16:
            return None
        t = self.notes[i]
        stop = min(size, self.frame((bar+1)*16), self.frame(t+2.5))
        if i+1 < len(self.attacks):
            stop = min(stop, self.attacks[i+1])
        return t, self.attacks[i], stop

    def protect(self, audio, start=0, *, direct=None):
        """Dip only the wet component. Overlapping attacks share one gain floor."""
        after = len(self.gain)-self.before
        for i in range(0, len(audio), 65536):
            block = audio[i:i+65536]
            a, b = start+i, start+i+len(block)
            first = bisect_left(self.attacks, a-after+1)
            last = bisect_left(self.attacks, b+self.before)
            if first == last:
                continue
            gain = np.ones(len(block), np.float32)
            for j in range(first, last):
                at = self.attacks[j]-self.before
                lo, hi = max(a, at), min(b, at+len(self.gain))
                segment = gain[lo-a:hi-a]
                np.minimum(segment, self.gain[lo-at:hi-at], out=segment)
            if direct is None:
                block *= gain[:, None]
            else:
                ref = direct[i:i+len(block)]
                block += (ref-block)*(1.-gain[:, None])
