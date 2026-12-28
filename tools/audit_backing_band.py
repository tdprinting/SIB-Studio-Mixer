"""Compare the same takes with all three backing options off and on, without rendering audio."""
import argparse
from collections import Counter
from itertools import combinations, pairwise
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sib_studio.core.beatgen import drums, engine, interplay


def from_preset(spec, seed, **settings):
    opts = {k: spec[k] for k in ("idea", "mood", "style", "progression", "chord_rhythm") if k in spec}
    for field in ("swing", "humanize", "energy", "glide"):
        if spec.get(field, -1) >= 0:
            opts[field] = spec[field]/100
    opts.update(length="auto_song", seed=seed, bpm=spec["bpm"] or None)
    return engine.make_plan(**dict(opts, **settings))


def compare_hats(seeds):
    """Count two-bar openings with the same seed, kick and backbeat on both passes."""
    total = changed = 0
    for spec in engine.BEAT_PRESETS:
        old, new = set(), set()
        for seed in range(seeds):
            plan = from_preset(spec, seed, length="loop", humanize=0)
            if not interplay.supported(plan) or not plan["rhythm"].get("hat_phrase"):
                break
            original = dict(plan, rhythm=plan["rhythm"].copy())
            original["rhythm"].pop("hat_phrase")
            a, b = (engine.arrange(p)[0] for p in (original, plan))
            swing = drums.swing_for(plan)
            for key in engine.PARTS:
                if key == "drums":
                    continue
                if a[key] != b[key]:
                    raise ValueError(f"{spec['name']} seed {seed}: {key} changed with the hats")
            if [h for h in a["drums"] if h[1] != "hat"] != [h for h in b["drums"] if h[1] != "hat"]:
                raise ValueError(f"{spec['name']} seed {seed}: another drum changed")
            def timed(score):
                return tuple(round(t, 4) for t, v, _ in drums.swing_hits(score["drums"], swing)
                             if t < 32 and v in ("hat", "openhat"))
            before, after = timed(a), timed(b)
            if any(t not in after for t in before if t % 4 == 0):
                raise ValueError(f"{spec['name']} seed {seed}: missing quarter note")
            for note, following in pairwise(b["melody"]):
                gap = drums.apply_swing(following[0], swing) - drums.apply_swing(note[0], swing)
                if note[1] > gap + .001:
                    raise ValueError(f"{spec['name']} seed {seed}: overlapping lead at {note[0]}")
            old.add(before)
            new.add(after)
            total += 1
            changed += before != after
        if old:
            print(f"{spec['name']}: {len(old)} -> {len(new)} distinct hi-hat openings", flush=True)
    print(f"{total} loops checked, {changed} openings with different hi-hat timing")


def overlap(a, b):
    return max(0., min(a[0]+a[1], b[0]+b[1])-max(a[0], b[0]))


def measure(plan):
    """Score durations are sixteenths. Count simultaneous singers just once."""
    score, bars = engine.arrange(plan)
    singing = engine.voices.active(plan)
    lead, answer = ("counter", "melody") if singing else ("melody", "counter")
    roles = getattr(score[lead], "roles", {})
    groups = [{part: [] for part in engine.PARTS} for _ in range(bars)]
    for part, notes in score.items():
        for n in notes:
            if (singing and part == lead and
                    roles.get((n[0], n[2])) in ("high", "low")):
                continue
            groups[int(n[0]//16)][part].append((n[0] % 16, *n[1:]))
    result = Counter()
    start = 0
    for name, size, _, parts in engine.sections(plan):
        section = groups[start:start+size]
        start += size
        if name not in ("Hook", "Loop", "Loop A", "Loop B"):
            continue
        if {"bass", "drums"} <= parts:
            kicks = {tuple(t for t, v, _ in b["drums"] if v == "kick") for b in section}
            bass = {tuple((t, m-b["bass"][0][2]) for t, d, m, *_ in b["bass"]) for b in section}
            result.update(sections=1, kick_patterns=len(kicks), bass_patterns=len(bass))
        for b in section:
            result["bars"] += 1
            result["seconds"] += sum(overlap(x, y) for x, y in combinations(b["chords"], 2)
                                     if abs(x[2]-y[2]) == 1)
            if not {"melody", "counter"} <= parts:
                continue
            result["exchanges"] += 1
            result["notes"] += len(b[answer])
            for t, d, *_ in b[answer]:
                result["duration"] += d
                cursor = t
                for s, length, *_ in sorted(b[lead]):
                    result["covered"] += max(0, min(t+d, s+length)-max(cursor, s))
                    cursor = max(cursor, s+length)
    return result


def report(name, samples):
    def pair(field, unit, scale=1):
        return " -> ".join(f"{scale*c[field]/c[unit]:.2f}" if c[unit] else "-" for c in samples)

    print(f"{name}: {samples[0]['bars']} bars | overlap % {pair('covered', 'duration', 100)}"
          f" | answer notes/bar {pair('notes', 'exchanges')} | adjacent 16ths/bar {pair('seconds', 'bars')}"
          f" | kick patterns {pair('kick_patterns', 'sections')} | bass patterns {pair('bass_patterns', 'sections')}")


def compare(name, plans):
    samples = [Counter(), Counter()]
    for plan in plans:
        for enabled, counts in enumerate(samples):
            counts.update(measure(interplay.switch(plan, "all", enabled)))
    report(name, samples)
    return samples


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=12, help="Number of seeds per preset, starting at zero.")
    parser.add_argument("--hats", action="store_true", help="Compare two-bar hi-hat rhythms on new four-bar loops.")
    parser.add_argument("plans", nargs="*", type=Path, help="Saved plans in place of the preset sweep.")
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("Choose at least one seed per preset.")
    if args.hats:
        if args.plans:
            parser.error("The hi-hat comparison uses generated loops. Omit saved plans.")
        compare_hats(args.seeds)
    elif args.plans:
        for path in args.plans:
            compare(path.name, [engine.load_plan_json(path)])
    else:
        # Weight by the number of played bars / notes, not the number of
        # presets. Instrumental Counter parts and sung hooks trade roles.
        totals = {"Vocal": [Counter(), Counter()], "Instrumental": [Counter(), Counter()]}
        presets = 0
        for spec in engine.BEAT_PRESETS:
            first = from_preset(spec, 0)
            if interplay.supported(first):
                presets += 1
                group = "Vocal" if engine.voices.active(first) else "Instrumental"
                pair = compare(spec["name"], (from_preset(spec, seed) for seed in range(args.seeds)))
                for total, result in zip(totals[group], pair):
                    total.update(result)
        print(f"{presets} presets, {presets*args.seeds} arrangements")
        for name, pair in totals.items():
            if pair[0]["bars"]:
                report(name, pair)
