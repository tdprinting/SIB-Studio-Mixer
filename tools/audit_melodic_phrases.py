"""Reproducible phrase checks on fresh single takes, independent of the audio mixer.

Run with the session bank installed. Exact echoes and melodic leaps are
diagnostics for auditioning seeds. They can be musically intentional.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sib_studio.core.beatgen import phrases, registers, theory, workstation


STYLES = ("trap", "melodic_trap", "rnb", "boombap", "lofi", "pop", "drill", "westcoast", "country")


def inspect(plan):
    melody = plan["melody"]
    low, high = registers.lead_bounds(plan["sounds"]["melody"])
    scale = set(theory.scale_notes(plan["root"], plan["scale"]))
    chords = phrases.harmony(plan["chords"], 8)

    def cell(bar):
        start = 16*bar
        return [(t-start, k) for t, _, k, _ in melody if start <= t < start+32]

    outside = overlaps = passing = misses = 0
    for j, (t, d, k, _) in enumerate(melody):
        outside += int(k % 12 not in scale or not low <= k <= high)
        n = melody[j+1] if j+1 < len(melody) else None
        overlaps += int(d <= 0 or t+d > (n[0] if n else 128)+.001)
        if k % 12 not in chords[int(t//16)]:
            passing += 1
            if (not n or n[0]-t > 4 or abs(k-n[2]) not in (1, 2)
                    or n[2] % 12 not in chords[int(n[0]//16)]):
                misses += 1
    return dict(echo=cell(0) == cell(4), notes=len(melody), outside=outside,
                overlaps=overlaps, nonchord=passing, unresolved=misses)


def survey(style, start, count):
    rows, charts = [], set()
    for seed in range(start, start+count):
        mood = "dark" if style in ("trap", "drill", "melodic_trap") else None
        p, = workstation.compose(False, style=style, mood=mood, length="loop8", seed=seed)
        charts.add(tuple(p["progression"]))
        rows.append(inspect(p))
    totals = {k: sum(r[k] for r in rows) for k in rows[0]}
    review = [start+i for i, r in enumerate(rows) if r["outside"] or r["overlaps"] or r["unresolved"]]
    return dict(style=style, start=start, takes=count, charts=len(charts), **totals, review=review)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=80)
    parser.add_argument("--start", type=int, default=52950)
    parser.add_argument("--styles", choices=STYLES, nargs="+", default=STYLES)
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("Provide at least one seed.")
    for style in args.styles:
        print(json.dumps(survey(style, args.start, args.seeds)), flush=True)


if __name__ == "__main__":
    main()
