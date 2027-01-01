"""Turn a learned subdivision into a small response from the upper hand.

Only called on open, automatic kit bars. The metrical cell is recurring,
the pressure and the answer change over the phrase. This is before the
grid edits, choke pass or MIDI export.
"""
from __future__ import annotations


def figures(plan, grid, back, seed, fast):
    d = plan["director"]
    if d.get("hat_groups"):
        return d["hat_groups"]
    # Keep the simpler pockets. Only volunteer a flourish when an
    # unscored, faster upper hand already has a marked accent to develop.
    if (d.get("groove") or not fast or seed % 6 in (0, 3, 5)
            or d.get("mode") == "space" or sum(grid) < 1.5):
        return ()
    steps = [s for s in range(2, 15, 2) if s not in back]
    accent = max(steps, key=grid.__getitem__)
    if grid[accent] < .25:
        return ()
    return ((accent, 2, (3, 4, 3, 4, 6)[seed//9 % 5], 4),)


def place(row, groups, bar, back, stop, bpm, swing, seed):
    tips = [(t, k, v) for t, k, v in row if k in ("hat", "openhat")]
    if not groups or not tips or bar.last:
        return row
    verse = bar.role == "Verse"
    # Avoid doubling any existing ornamental turn. The main bright
    # accent of the bar is still the performer, even on a rapid roll.
    rapid = [i for i, (_, _, count, _) in enumerate(groups) if count > 4]
    for index, (start, span, count, period) in enumerate(groups):
        if start+span > stop or verse and (period > 2 or bar.i < 2):
            continue
        # Change the response on the second visit. Slow figures can live
        # in the verse, but a buzz needs room around a backbeat to breathe.
        every = max(2 if count > 4 else 1, period)*(2 if verse else 1)
        phase = (index+(bar.visit%2 if every > 2 else 0))%every
        if count > 4 and len(rapid) > 1:
            # Both places share one hand. Giving each its own off-bar
            # would turn two occasional flourishes into a continuous buzz.
            phase = bar.visit % 2 if verse else 0
            gaps = [max(2, groups[j][3])*(2 if verse else 1) for j in rapid]
            if min(gaps) == max(gaps):
                if index != rapid[(bar.i//every+bar.visit) % len(rapid)]:
                    continue
            elif any(gap > every and (bar.i-phase) % gap == 0 for gap in gaps):
                continue
        if (bar.i-phase)%every or start == 0 and any(v == "crash" for _, v, _ in row):
            continue
        if span == 4 and swing > .14:
            continue
        # Never race the pedal or ask a closed hat to turn into a drone.
        # Use an easier complete figure at high tempo or deep swing.
        if count >= 6 and (span/count)*(1.-1.25*swing)*15/bpm < .034:
            count = 4
        if count == 4 and (span/count)*(1.-1.25*swing)*15/bpm < .034:
            count = 3
        if span == 1 and swing > .24:
            continue
        other = [(t, k, v) for t, k, v in tips if t < start-.07 or t >= start+span-.07]
        if (len(other)+count > (10 if verse else 13) or
                any(abs(t-round(t)) > .14 for t, _, _ in other)):
            continue
        accents = [v for t, _, v in tips if start-.07 <= t < start+span-.07]
        level = max(50, min(83, max(accents or [max(v for _, _, v in tips)])))
        level *= .85 if verse else .95 if count >= 6 else 1.
        flip = (seed//23+bar.i//2+bar.visit+index)%2
        # A measured roll on a backbeat leaves the accent to the hand.
        if count == 2:
            curve = (1., .61) if not flip else (.90, .74)
        elif count == 3:
            curve = (1., .63, .81) if not flip else (.87, .57, 1.)
        elif count == 4:
            curve = (1., .61, .72, .55) if not flip else (.84, .64, .57, .88)
        else:
            curve = (1., .56, .67, .78, .54, .48, .60, .49)[:count]
            if flip:
                curve = curve[::-1]
        result = [hit for hit in row if hit[1] not in ("hat", "openhat")]
        result.extend(other)
        for j, velocity in enumerate(curve):
            t = start+span*j/count
            if t in back:
                velocity *= .69
            result.append((t, "hat", max(26, round(level*velocity))))
        return result
    return row
