"""Find places to listen in full songs. These counts are not a quality score.

Use --seeds 8 for eight single takes per preset, or --auto --preset 28
for Night Orbit's three ranked takes. The session bank must be installed.
The audit uses principal attacks before audio rendering, excluding the
second string of a steel bend, room tails, pick noise and pitch drift.
"""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import pairwise
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sib_studio.core.beatgen import drums, engine, performance, session, workstation
from tools.audit_melodic_phrases import preset_options


def played(plan, score):
    """Measure the notes after swing, instrument changes and guitar performance."""
    output = {"drums": sorted(drums.swing_hits(score["drums"], drums.swing_for(plan)))}
    for part in ("bass", "melody", "counter", "chords"):
        rows = []
        for _, _, notes, swing, _ in performance.players(plan, part, score[part]):
            rows.extend((round(drums.apply_swing(t, swing), 5), round(d, 4), key, v) for t, d, key, v, *_ in notes)
        output[part] = sorted(rows, key=lambda n: n[0])
    return output


def _overlaps(top, bottom, minimum):
    """Flag intervals crossing a bar line and separate quick stepwise releases."""
    left = 0
    for j, (t, d, pitch, v, part) in enumerate(top):
        if d < minimum or v < 40:
            continue
        while left < len(bottom) and sum(bottom[left][:2]) <= t:
            left += 1
        for i in range(left, len(bottom)):
            u, w, key, level, *_ = bottom[i]
            if u >= t+d:
                break
            if level < 40 or min(t+d, u+w)-max(t, u) < minimum:
                continue
            step = False
            if j+1 < len(top):
                s, _, m, _, next_part = top[j+1]
                step = (part == next_part and 0 < s-t <= 4.4 and abs(pitch-m) in (1, 2)
                        and abs(m-key) % 12 != 1)
            yield abs(key-pitch), step


def _return_shape(chart, notes, counts):
    """Compare the first four bars at both ends of the song, allowing for touch.

    Count paired sixteenth positions just once even when several instruments
    double a note. The aggregate match fraction is twice the intersection
    divided by the number of occupied positions in the two passages.
    """
    starts = [i*16 for i, bar in enumerate(chart)
              if bar.role == "Hook" and bar.size >= 4 and bar.i == 0]
    if len(starts) < 2:
        return
    counts["return_pairs"] += 1
    lead = {round(t) for t, *_ in notes["melody"]}
    kick = {round(t) for t, key, v in notes["drums"] if key == "kick" and v > 26}
    snare = {round(t) for t, key, v in notes["drums"]
             if key in ("clap", "snare", "rim", "snap") and v >= 58}
    for name, onsets in (("lead", lead), ("kick", kick), ("backbeat", snare)):
        def opening(start):
            return {t-start for t in onsets if start <= t < start+64}

        first, last = opening(starts[0]), opening(starts[-1])
        counts[f"{name}_positions"] += len(first)+len(last)
        counts[f"{name}_matched"] += 2*len(first & last)
        counts[f"{name}_exact"] += int(bool(first) and first == last)


def assess(chart, score, performance_notes, bpm):
    """Inspect first bass roots, close handoffs, sustained intervals and drum cues."""
    unit = bpm/15  # sixteenths per second
    counts = Counter(takes=1, bars=len(chart))
    low = {}
    for t, d, note, v, slide in score["bass"]:
        low.setdefault(int(t//16), (note, slide))
    for left, right in pairwise(score["bass"]):
        if right[0]-left[0]-left[1] < 16:
            gap = abs((left[4] if left[4] is not None else left[2])-right[2])
            counts["bass_transitions"] += 1
            counts["bass_leaps_over_octave"] += int(gap > 12)
            counts["bass_step_wraps"] += int(gap in (10, 11))
            counts["bass_octaves"] += int(gap == 12)
    for i, (key, slide) in low.items():
        if i-1 not in low or slide is not None or low[i-1][1] is not None:
            continue
        a, b = chart[i-1].root_pc, chart[i].root_pc
        if a is not None and b is not None and (a-b) % 12 in (1, 2, 10, 11):
            counts["neighboring_roots"] += 1
            counts["octave_wraps"] += int(abs(key-low[i-1][0]) >= 10)

    notes = performance_notes
    _return_shape(chart, notes, counts)
    front = sorted((t, d, key, v, part) for part in ("melody", "counter")
                   for t, d, key, v in notes[part])
    for name in ("chords", "bass"):
        for distance, step in _overlaps(front, notes[name], .18*unit):
            counts[f"{name}_overlaps"] += 1
            if distance % 12 == 1:
                counts[f"{name}_half_steps"] += 1
                counts[f"{name}_step_away"] += int(step)
    for (t, d, key, _, part), (u, _, note, _, voice) in pairwise(front):
        if part != voice and -.02*unit <= u-t-d <= .35*unit:
            counts["handoffs"] += 1
            counts["wide_handoffs"] += int(abs(note-key) >= 10)
    hook = next((i for i, bar in enumerate(chart) if bar.role == "Hook" and bar.size >= 4), None)
    if hook is not None:
        start = hook*16
        phrase = [n for n in score["melody"] if start <= n[0] < start+64]
        lead = [t for t, d, *_ in phrase if 2 <= t % 16 <= 13 and t % 4 and d >= 1.4]
        counts["openings"] += 1
        counts["opening_attacks"] += len(phrase)
        # Quick motion on one instrument. A long rest leaves two separate
        # gestures even if the second one starts on the next scale tone.
        heard = [n for n in notes["melody"] if start-.20 <= n[0] < start+63.80]
        counts["stepwise_openings"] += int(any(
            abs(m-n) in (1, 2) and u-t <= 4.4 and -.02*unit <= u-t-d <= .35*unit
            for (t, d, m, _), (u, _, n, _) in pairwise(heard)))
        counts["backbeat_bars"] += len({int((t-start+.2)//16) for t, k, v in score["drums"]
                                        if start-.2 <= t < start+63.8 and k in ("clap", "snare", "rim", "snap")
                                        and v >= 58})
        if len(lead) >= 2:
            counts["syncopated_openings"] += 1
            # Written cues, allowing for a small performance offset. A
            # backbeat is not evidence that the kick shared a melody cue.
            hits = [(t, k) for t, k, _ in score["drums"] if start-.2 <= t < start+64
                    and any(abs(t-u) < .22 for u in lead)]
            counts["shared_kick"] += int(any(k == "kick" for _, k in hits))
            calls = [t for t in lead if t+32 in lead or t-32 in lead]
            if calls:
                counts["recurring_offbeats"] += 1
                counts["recurring_with_kick"] += int(any(
                    k == "kick" and any(abs(t-u) < .22 for u in calls) for t, k in hits))
            counts["shared_hat_or_kick"] += int(any(k in ("hat", "openhat", "kick") for _, k in hits))
    return counts


def inspect(plan):
    capture = []
    score, bars = engine.arrange(plan, capture_kit=capture.append)
    chart = [bar for bar, _, _ in capture[0].chart]
    assert len(chart) == bars
    return assess(chart, score, played(plan, score), plan["bpm"])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--start", type=int, default=570017)
    cli.add_argument("--seeds", type=int, default=1)
    cli.add_argument("--preset", type=int, choices=range(len(workstation.PRESETS)), nargs="+")
    cli.add_argument("--auto", action="store_true", help="Include all three ranked variations.")
    args = cli.parse_args()
    if args.seeds < 1:
        cli.error("Choose at least one seed.")
    if not session.installed():
        cli.error("Install the session sound bank before comparing preset performances.")
    totals, cases = Counter(), []
    for slot in range(args.seeds):
        for i in args.preset or range(len(workstation.PRESETS)):
            row = workstation.PRESETS[i]
            seed = args.start + max(100, len(workstation.PRESETS))*slot + i
            for plan in workstation.compose(args.auto, **preset_options(row, seed)):
                result = inspect(plan)
                totals.update(result)
                cases.append(dict(preset=row["name"], seed=seed, take=plan.get("take"), **result))
    print(json.dumps(dict(totals=totals, cases=cases), ensure_ascii=True))


if __name__ == "__main__":
    main()
