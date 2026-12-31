"""Give the drummer a recurring answer to the band's opening accent.

All positions are in written sixteenths. The foot plays before bass is
written. The closed hat answers after the backbeat, rolls and sung notes
are known, before timing and the user's sequencer edits.
"""
from __future__ import annotations

from functools import lru_cache
import random

from . import balance, flow, production_mix, vocal_backing
from .drums import apply_swing, swing_for


# The first two choices are early answers, the rest sit beyond beat three.
# In a slow pocket, keep clear of the snare on beats two and four.
_ANSWERS = {
    "westcoast": (2, 6, 9, 10, 13, 14),
    "boombap": (3, 7, 9, 11, 13, 14),
    "melodic_trap": (5, 6, 10, 11, 12, 14),
    "trap": (3, 7, 9, 10, 11, 13),
}


def _eligible(plan, bar, *, bounce=False):
    design = plan.get("design") or {}
    if (design.get("studio_pocket") != 1 or plan.get("style") not in _ANSWERS
            or bar.role not in ("Hook", "Verse", "Loop", "Loop A", "Loop B")
            or bar.cut < 16 or plan.get("custom_sections") or plan.get("reference")
            or plan.get("sketch") or plan.get("instrument_clip") or plan.get("kit_source")
            or plan.get("direction") in ("switch", "coast") or design.get("swing_division") == 8
            or plan["sounds"].get("drums") == "kit:ref" or plan.get("density") != "balanced"
            or plan.get("take") == "Space" or (plan.get("take") == "Bounce") != bounce
            or plan["energy"] < .8
            or plan["rhythm"]["fills"] != "auto" or plan["rhythm"].get("groove_version") != 2
            or design.get("section_parts")
            or "drums" in design.get("omit_parts", ()) or design.get("omit_hits")
            or {"bass", "drums"}.intersection(plan.get("edited_parts", ()))
            or not production_mix.active(plan)):
        return False
    if plan.get("rap") and plan["style"] in ("trap", "melodic_trap"):
        return design.get("rap_pocket") == 1
    return True


@lru_cache(maxsize=128)
def _figure(style, key, seed, cell):
    """One syncopation and one response per take, independent of rerolled bass."""
    accent = flow.pair(key, seed)[0][1] if key else cell
    options = _ANSWERS[style]
    rng = random.Random(seed ^ 0x3A1C)
    # Sometimes the hand plays the very same offbeat a half bar later.
    # Otherwise answer from that style's different side of the snare.
    echo = min(14, 8 + accent)
    answer = echo if rng.randrange(4) == 0 and echo in options else rng.choice(options[2:])
    return accent, rng.choice(options[:2]), answer, rng.randrange(4)


def _response(plan):
    r = plan["rhythm"]
    return _figure(plan["style"], flow.mode(plan), r["seed"], r["cell"][0])


def phrasing(plan, bar, *, bounce=False):
    """New instrumental phrases only. Keep the original take under a fitted voice."""
    return ((plan.get("design") or {}).get("groove_phrasing") == 1
            and bar.role in ("Hook", "Verse") and not bar.last
            and (plan.get("rap") or {}).get("phrasing") == 2
            and not (plan.get("vocal_fit") or plan.get("songbook") or plan.get("vocal_hook"))
            and "bass" not in plan["design"].get("omit_parts", ())
            and (not bounce or plan["style"] in ("trap", "melodic_trap") and flow.mode(plan) is not None)
            and _eligible(plan, bar, bounce=bounce))


def _bounce(plan, bar, kit):
    """Answer the repeated last eighth earlier, keeping the call and the number of kicks."""
    slot = flow.slot(bar)
    if slot not in (2, 4, 6) or not phrasing(plan, bar, bounce=True):
        return kit
    # The first four verse bars introduce the player. Trade the answer
    # between bars five and three each time the eight-bar phrase returns.
    if bar.role == "Verse":
        if slot != (2 if (bar.visit + bar.i//8) % 2 else 4):
            return kit
    elif slot == 4 or not bar.final_hook and slot != (6 if bar.visit % 2 else 2):
        return kit
    feet = [h for h in kit if h[1] == "kick"]
    if len(feet) < 3 or feet[0][0] != 0 or feet[-1][0] != 14 or feet[-2][0] >= 8:
        return kit
    # On the final hook trade the offbeat answer for a kick on four.
    # Never displace an intentional double or a backbeat.
    target = min(12, max(10, _response(plan)[2]))
    if bar.final_hook and slot == 6:
        target = 10 if target == 12 else 12
    swing = swing_for(plan)
    if (apply_swing(target, swing)-apply_swing(feet[-2][0], swing) < 1.99
            or any(abs(t-target) < .4 and k in balance.BACK for t, k, _ in kit)):
        return kit
    return sorted((target, k, v) if k == "kick" and t == 14 else (t, k, v)
                  for t, k, v in kit)


def ghost_phase(plan, bar):
    """Return the preferred side of a verse pickup, or None for an unadorned bar."""
    if (bar.role != "Verse" or bar.i < 4 or not phrasing(plan, bar)
            or plan["rhythm"].get("soft_snare")):
        return None
    seed = plan["rhythm"]["seed"]
    phase = (seed//17 + bar.phrase + bar.visit) % 2
    return phase if bar.i % 4 == 1 + phase else None


def _ghost(plan, bar, kit):
    """One quiet hand stroke in a four-bar verse, away from the kick and the lyric."""
    phase = ghost_phase(plan, bar)
    if phase is None:
        return kit
    back = [(t, v) for t, name, v in kit if name in balance.BACK]
    feet = [t for t, name, _ in kit if name == "kick"]
    if not feet or not back or any(v < 65 for _, v in back):
        return kit
    # The two-and-four player ghosts the second backbeat. In half time
    # the reply sits either side of three. Use the same swung subdivision
    # as the foot and leave the other hand's rolls and timing independent.
    anchor, level = back[-1]
    near = round(anchor)
    if near not in (8, 12) or abs(anchor-near) > .16:
        return kit
    swing = swing_for(plan)
    for delta in ((-1, 1) if phase else (1, -1)):
        target = near + delta
        at = apply_swing(target, swing)
        if (min(abs(at-apply_swing(t, swing)) for t in feet) < .85
                or abs(at-apply_swing(anchor, swing))*15/plan["bpm"] < .065):
            continue
        voice = "rim" if plan["style"] == "westcoast" else "snare"
        touch = max(38, min(56, round(level * (.48 if delta < 0 else .42))))
        return sorted([*kit, (target, voice, touch)])
    return kit


def backbeat_phrase(plan, bar, kit, cut):
    """Keep the half-time anchor. Vary its weight and answer it with the other hand."""
    design = plan.get("design") or {}
    # A fitted song has its own dynamics under the vocal. On an extended
    # instrumental return the drummer can open up again.
    tail = vocal_backing.after_take(plan)
    instrumental = tail is not None and bar.absolute - bar.i >= tail
    if (not kit or cut < 16 or design.get("studio_pocket") != 1
            or plan["style"] not in ("trap", "melodic_trap")
            or (plan.get("rap") or {}).get("phrasing") != 2
            or bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B")
            or (not instrumental and (plan.get("density") != "balanced"
                                       or plan.get("custom_sections") or plan.get("vocal_fit")))
            or plan.get("density") == "original"
            or plan.get("reference") or plan.get("sketch") or plan.get("instrument_clip")
            or plan["sounds"].get("drums") == "kit:ref" or "drums" in plan.get("edited_parts", ())
            or plan.get("direction") == "switch" or design.get("omit_hits")
            or plan["rhythm"].get("soft_snare") or not production_mix.active(plan)):
        return kit
    # A stack or a double-time pattern already has its own emphasis.
    # Ghost strokes and grace notes keep their original player and level.
    accents = [i for i, (t, name, v) in enumerate(kit) if name in balance.BACK and v >= 70]
    if len(accents) != 1:
        return kit
    i = accents[0]
    t, name, strength = kit[i]
    if abs(t - 8.) > .16 or strength < 82 or name not in ("clap", "snare"):
        return kit
    seed = plan["rhythm"]["seed"]
    slot = flow.slot(bar)
    verse = bar.role == "Verse"
    # State beat three clearly in bar one. The lighter stroke lands in
    # another bar of the second four. Keep this independent of kick edits.
    reply = 1 + (seed // 11 + bar.visit + bar.i // 8 + slot // 4) % 3
    weight = 1.
    if slot % 4 == reply:
        weight = .77 if verse else .86
    elif slot % 4 == 0:
        weight = 1.035
    elif slot % 4 == 3:
        weight = .92 if verse else 1.02
    if slot == 7 and bar.final_hook:
        weight = 1.055
    # Use one kit voice at a time. Explicit snare, clap, rim or layer
    # choices still own the final pass in backbeat.play.
    hand = (seed // 8 + bar.visit + bar.i // 8) % 4
    answer = (1, 2, 5, 6)[hand] if verse else (3, 7, 3, 6)[hand]
    if slot == answer or (bar.final_hook and slot == 7):
        name = "snare" if name == "clap" else "clap"
    result = list(kit)
    result[i] = (t, name, min(127, max(72, round(strength * weight))))
    return result


def shape(plan, bar, kit, cut, next_role):
    """Trade a kick between the two halves of a verse and recall it in the hook."""
    if (not kit or cut < 16 or bar.last
            or bar.i == bar.size-2 and next_role == "Hook" and bar.role == "Verse"):
        return kit
    if plan.get("take") == "Bounce":
        return _bounce(plan, bar, kit)
    if not _eligible(plan, bar):
        return kit
    i = flow.slot(bar)
    verse = bar.role == "Verse"
    final = bar.final_hook and i in (4, 6) and phrasing(plan, bar)
    if not final and i not in ((1, 2, 5, 6) if verse else (2, 6)):
        return kit
    feet = [h for h in kit if h[1] == "kick"]
    # A missing downbeat, the signature pair, and written doubles are
    # deliberate. Never fill in a drummer's break or compete with a slide.
    if not feet or feet[0][0] != 0 or len(feet) > 2:
        return kit
    cue, early, answer, color = _response(plan)
    swing = swing_for(plan)
    phase = (color + bar.visit + bar.i // 8) % 4
    if final:
        # The final hook often repeats the same two feet four times.
        # Move one answer across the backbeat, recall the original
        # syncopation two bars later and echo it softly in the gap.
        if len(feet) != 2 or not 2 <= feet[1][0] <= 7:
            return kit
        target = answer if i == 4 else min(14, feet[1][0] + 8)
        result = [h for h in kit if h != feet[1]] if i == 4 else kit
    elif i in (1, 5):
        # On the reprise, invert which bar carries the spoken reply.
        if i == 5 and bar.visit:
            return kit  # the turnaround writer owns the approach here
        if i != (5 if phase == 0 else 1):
            return kit
        target = early if phase == 1 else answer
        # An isolated tap has a softer attack than another downbeat.
        result = [h for h in kit if h[1] != "kick" or h[0] == 0]
    else:
        # Keep the first two kicks of the call. A syncopated answer can
        # follow its second stroke, with an open bar on the opposite pass.
        if (i == 2) != (phase % 2 == 0) or bar.final_hook:
            return kit
        if flow.mode(plan) == "push" or len(feet) != 2 or feet[1][0] > 7:
            return kit
        target = answer
        result = kit
    if (target == feet[-1][0] or any(abs(t-target) < .4 and k in balance.BACK
                                    for t, k, _ in kit)
            or any(abs(apply_swing(t, swing) - apply_swing(target, swing)) < 1.99
                   for t, k, _ in result if k == "kick")):
        return kit
    gain = .82 if target == cue + 8 else .74
    if final:
        gain = .86 if i == 4 else .73
    return sorted([*result, (target, "kick", max(1, round(feet[0][2] * gain)))])


def hands(plan, bar, kit, sung):
    """Pass one accent between the foot and the closed hat. Leave rolls whole."""
    if not kit or not _eligible(plan, bar):
        return kit
    if not sung:
        kit = _ghost(plan, bar, kit)
    # Trap's explicit Original setting also owns older takes without a
    # hat style. Boom bap and West Coast use their own drummer instead.
    if plan["style"] in ("trap", "melodic_trap") and plan["design"].get("hat_style") != "auto":
        return kit
    verse = bar.role == "Verse"
    slot = flow.slot(bar)
    if not verse and slot == 0:
        return kit
    cue, early, answer, color = _response(plan)
    phase = (bar.visit + slot // 4 + color // 2) % 2
    # The first verse lets the kick carry a whole line. Answer on the
    # other side of the snare, then echo the pickup on each return.
    target = (early, answer, cue, answer)[slot % 4]
    if phase and slot % 4 in (1, 2):
        target = early if target >= 8 else answer
    hats = [h for h in kit if h[1] == "hat"]
    if len(hats) < 2 or any(a < target + 1 and b > target for a, b in sung):
        return kit
    # Only move an isolated weak eighth. Keep quarter pulses, open hats,
    # ghost notes and the triplet or straight fill at the end of the bar.
    def isolated(hit):
        return (not (slot % 4 == 3 and hit[0] >= 13.7)
                and round(hit[0]) % 4 == 2 and abs(round(hit[0])-hit[0]) < .23
                and all(other == hit or abs(other[0]-hit[0]) > 1.35 for other in hats))

    weak = [h for h in hats if isolated(h)]
    on_foot = any(round(t) == target and key == "kick" for t, key, v in kit)
    if on_foot and len(hats) > 3 and (verse or phase):
        # The same answer in the low end needs no top doubled over it.
        return [h for h in kit if h not in weak or round(h[0]) != target]
    if any(abs(t-target) < .85 or k != "hat" and abs(t-target) < 1.25
           for t, k, _ in kit if k != "kick"):
        return kit
    # No extra grace notes attached to a roll, even with a swung sixteenth.
    if any(abs(t-target) < 1.5 and abs(t-round(t)) > .23 for t, _, _ in hats):
        return kit
    if not weak and (not verse or slot % 4 != 1):
        return kit
    source = min(weak, key=lambda h: (h[2], abs(target-h[0]))) if weak else None
    velocity = min(86, round(max(v for t, k, v in hats) * (.82 if verse else .94)))
    return sorted([h for h in kit if h != source] + [(target, "hat", max(1, velocity))])
