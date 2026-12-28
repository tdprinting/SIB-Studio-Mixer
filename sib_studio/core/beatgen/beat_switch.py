"""Half-time trap alternating with a double-time backbeat at the same tempo."""
from __future__ import annotations


def supported(plan):
    """Only newly written switch performances use the additional players."""
    design = plan.get("design") or {}
    return (design.get("switch_phrasing") == 1 and design.get("version") == 2
            and plan.get("direction") == "switch" and plan.get("style") in ("trap", "melodic_trap")
            and plan.get("writing") == 1 and bool(plan.get("rhythm"))
            and not (plan.get("reference") or plan.get("sketch") or plan.get("instrument_clip"))
            and plan["sounds"].get("drums") != "kit:ref")


def phrased(plan):
    """A programmed grid, manual sub, or explicit busy pattern owns the rhythm."""
    from . import production_mix
    return (supported(plan) and production_mix.active(plan) and plan["density"] != "full"
            and plan["rhythm"].get("fills") != "more"
            and not {"drums", "bass"}.intersection(plan.get("edited_parts", ())))


def double_time(plan, bar):
    """The orbit arrangement switches for four bars before returning to half-time."""
    if supported(plan):
        if bar.role == "Loop":
            return bar.i >= max(1, bar.size // 2)
        if bar.role in ("Loop A", "Loop B"):
            return bar.role == "Loop B"
        if plan["length"] == "short" and not plan.get("custom_sections") and bar.role == "Hook":
            # This form has a single verse, so use the returning chorus.
            return bar.visit > 0
    rap = plan.get("rap")
    if rap:
        return (rap.get("lane") == "orbit" and rap.get("version") == 1 and bar.role == "Verse"
                and bar.visit > 0 and bar.i < 4)
    return plan.get("direction") == "switch" and bar.visit > 0 and bar.role in ("Verse", "Hook")


def harmony(plan, bar):
    """A related chord center for the new backbeat. Recall the hook in its home key."""
    if bar.role != "Verse" or not bar.visit or bar.i % 8 >= 4 or not double_time(plan, bar):
        return None
    if plan["scale"] not in ("major", "minor"):
        from . import chord_palette
        if (plan["design"].get("modal_turns") == 1 and plan["scale"] in chord_palette.MODAL_TURNS
                and not {"bass", "drums"}.intersection(plan.get("edited_parts", ()))):
            return chord_palette.modal_turn(plan, bar)
        return None
    # All routes use the original scale. Let the new bass establish the
    # change before moving the two upper voices over the last two bars.
    paths = ((5, 5, 3, 4), (3, 3, 5, 6), (2, 6, 5, 4), (5, 6, 3, 4)) if plan["scale"] == "minor" else (
        (5, 5, 1, 4), (3, 3, 5, 4), (1, 5, 3, 4), (5, 2, 3, 4))
    choices = [row for row in paths if row[0] != plan["progression"][0]]
    idx = (plan["arrangement_seed"] // 11 + bar.i//8 + bar.visit) % len(choices)
    return choices[idx][bar.i % 4]


def feet(plan, bar):
    """A two-bar answer on either side of the snare. The downbeat announces the switch."""
    seed = plan["rhythm"]["seed"]
    # The foot anticipates beat two or follows it, leaving beats two and
    # four to the snare. Vary the reply independently of the first accent.
    first = (3, 5, 6, 7)[seed % 4]
    late = (9, 10, 11)[(seed//4 + bar.phrase) % 3]
    if bar.i % 2:
        middle = (2, 3, 6, 7)[(seed//12 + bar.i//8 + bar.visit) % 4]
        end = (10, 11, 13, 14)[(seed//7 + bar.phrase + bar.visit) % 4]
        steps = (0, middle, end)
    else:
        steps = (0, first, late)
        if bar.i % 4 == 2 and bar.role == "Verse" and not plan.get("rap"):
            # Leave one empty downbeat under the second line.
            steps = (2, late) if first < 5 else (2, first, late)
    if plan.get("take") == "Space" or plan["density"] == "open" or plan["energy"] < .76:
        return (steps[0], steps[-1] if bar.i % 2 else steps[1])
    if (bar.final_hook or plan.get("take") == "Bounce") and steps[-1] <= 11:
        return (*steps, 14)
    return steps


def releases(plan, bar, low):
    """Keep the first sub broad. Lighter answers make the meter change audible."""
    if (not low or plan["rhythm"]["bass"] != "auto" or not plan["rhythm"]["sub"]
            or plan.get("take") in ("Space", "Bounce") or not phrased(plan)
            or bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B")):
        return low
    fast = double_time(plan, bar)
    notes = []
    for i, (t, d, pitch, v, glide) in enumerate(low):
        if glide is None:
            if fast:
                # Let the fast snare speak through a release, then answer
                # with a shorter sub. Leave a longer anchor on odd bars.
                if i:
                    d = min(d, 3.4 if t < 9 else 2.6)
                elif bar.i % 2:
                    d = min(d, 7.6)
                else:
                    d = min(d, 10.5 if not bar.i else 6.6)
            elif i and bar.i % 4 in (1, 3):
                d = min(d, 4.25)
            elif not i and bar.i % 4 == 2 and t < 5:
                d = min(d, 7.72 - t)
        notes.append((t, d, pitch, v, glide))
    return notes
