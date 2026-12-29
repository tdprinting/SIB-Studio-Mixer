"""Keep generated boom-bap eighths laid back within the shared swing clock."""
from __future__ import annotations

from . import balance


def supported(plan):
    rap = plan.get("rap") or {}
    design = plan.get("design") or {}
    drummer = (rap.get("lane") == "soul" and rap.get("phrasing") == 2 if rap
               else plan.get("direction") == "story")
    return (plan.get("style") == "boombap" and drummer
            and design.get("version") == 2 and (plan.get("rhythm") or {}).get("groove_version") == 2
            and balance.automatic(plan) and not plan.get("sketch") and not plan.get("instrument_clip")
            and plan.get("sounds", {}).get("drums") != "kit:ref" and not plan.get("kit_source")
            and design.get("swing_division") != 8 and design.get("hat_timing") in (None, "auto")
            and design.get("hat_style") in (None, "auto"))


def hands(plan, hits):
    """After kit rests and before hook edits, narrow only the drummer's written lag."""
    if (not hits or (plan.get("design") or {}).get("boom_pocket") != 1
            or not supported(plan) or not plan["swing"]):
        return hits
    # rap_drums._hands places both hats directly. The story drummer adds
    # genres.tops' delay only to closed hats, over an already humanized
    # source. Match those source offsets at arrangement._split precision;
    # zero covers the drummer's straight fill before the added delay.
    story = not plan.get("rap")
    push = .47 * plan["swing"]
    offsets = {0.}
    if story:
        pattern = (plan.get("playing") or {}).get("pattern")
        if pattern not in range(4):
            return hits
        push = (.34 + .06*pattern) * plan["swing"]
        offsets.update(round(t-round(t), 5) for key in ("drum_events", "drum_events_verse")
                       for t, k, _ in plan.get(key, ()) if k in ("hat", "openhat") and round(t) % 4 == 2)

    # The story player stacks two offsets. Ease those toward 18 ms on the
    # flat part of the swing curve, retaining the source's small differences.
    # The soul player has one deliberate delay; keep it up to 30 ms.
    steps_per_ms = plan["bpm"] / 15000
    half = min(.095, 18*steps_per_ms) / 2
    together = (4 + 4*plan["humanize"]) * steps_per_ms
    feet = {t for t, voice, _ in hits if voice == "kick" and t % 4 == 2}
    out = []
    for t, voice, velocity in hits:
        step = round(t)
        lag = t-step
        extra = 0 if story and voice == "openhat" else push
        if (voice in ("hat", "openhat") and step % 4 == 2 and lag > 0
                and round(lag-extra, 5) in offsets):
            delay = min(lag, 30*steps_per_ms)
            if story and lag > half:
                delay = half*(2-half/lag)
            if step in feet:
                delay = min(delay, together)
            # Store the pre-swing position. Invert the rising segment of
            # drums.apply_swing so the soul player's delay is heard once.
            if delay > .1:
                delay = .1 + (delay-.1)*.8/(.8+plan["swing"])
            if delay < lag:
                t = round(step+delay, 5)
        out.append((t, voice, velocity))
    return sorted(out, key=lambda hit: hit[0])
