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


def full_songs(start, count):
    """Check the written hook, then count prolonged minor seconds in the actual arrangement."""
    from itertools import combinations
    from sib_studio.core.beatgen import engine

    def rubs(a, b):
        # Both players' attacks can be out of order inside a strum.
        other = sorted(b)
        clashes = left = 0
        for t, d, m, *_ in sorted(a):
            while left < len(other) and sum(other[left][:2]) <= t:
                left += 1
            for i in range(left, len(other)):
                u, w, k, *_ = other[i]
                if u >= t+d:
                    break
                if abs(k-m) == 1 and min(t+d, u+w)-max(t, u) >= 1.5:
                    clashes += 1
        return clashes

    totals, review = {}, []
    for run in range(count):
        for i, row in enumerate(workstation.PRESETS):
            preset = {**workstation.PRESET_DEFAULTS, **row}
            # Same settings as the phone's preset comparison.
            seed = start+113*run+i
            opts = dict(idea=row["idea"], seed=seed, beat_vocals=False, environment="off", palette="session",
                        vocal_pocket=True, density="balanced", length="auto_song")
            for k in ("style", "mood", "emotion", "arc", "flow", "progression", "chord_rhythm", "bpm"):
                if preset[k]:
                    opts[k] = preset[k]
            for k in ("humanize", "glide", "swing", "drive", "energy"):
                if preset[k] >= 0 and not (k == "energy" and preset[k] == 100):
                    opts["bass_drive" if k == "drive" else k] = preset[k]/100
            plan, = workstation.compose(False, **opts)
            score, _ = engine.arrange(plan)
            row_stats = inspect(plan)
            row_stats["sustained_minor_seconds"] = sum(rubs(score[a], score[b])
                                       for a, b in combinations(("melody", "chords", "counter"), 2))
            if any(row_stats[k] for k in ("outside", "overlaps", "unresolved", "sustained_minor_seconds")):
                review.append({"name": row["name"], "seed": seed, **row_stats})
            for key, value in row_stats.items():
                totals[key] = totals.get(key, 0)+value
    return dict(takes=count*len(workstation.PRESETS), start=start, **totals, review=review)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--presets", action="store_true", help="Arrange all presets with each seed offset.")
    parser.add_argument("--seeds", type=int, default=80)
    parser.add_argument("--start", type=int, default=52950)
    parser.add_argument("--styles", choices=STYLES, nargs="+", default=STYLES)
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("Provide at least one seed.")
    if args.presets:
        print(json.dumps(full_songs(args.start, args.seeds)), flush=True)
        return
    for style in args.styles:
        print(json.dumps(survey(style, args.start, args.seeds)), flush=True)


if __name__ == "__main__":
    main()
