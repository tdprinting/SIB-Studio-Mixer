"""Private, portable Director studies. Use the same rules on both platforms."""
from __future__ import annotations

from copy import deepcopy
import json

from . import director_memory as memory

MAX_BYTES = 512*1024


def guides(brain):
    return memory.library(brain.data.get("guides")) if brain is not None else []


def export_text(brain):
    rows = guides(brain)
    if not rows:
        raise ValueError("Save a whole-song study before exporting.")
    return json.dumps(memory.export(rows), separators=(",", ":"), allow_nan=False)


def import_text(text):
    if not isinstance(text, (str, bytes)) or len(text) > MAX_BYTES:
        raise ValueError("Choose a SIB study file under 512 KB.")
    try:
        if isinstance(text, bytes):
            text = text.decode("utf-8-sig")
        if len(text.encode("utf-8")) > MAX_BYTES:
            raise ValueError
        doc = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Choose a valid .sibstudy.json file.") from exc
    return memory.restore(doc)


def one(features):
    rows = memory.library([features])
    if not rows:
        raise ValueError("Use a complete song with steady drums and distinct sections, up to 8 minutes and 256 bars.")
    return rows[0]


def preview(row):
    """Describe study cues only. The writer can vary the actual performance."""
    row = one(row)
    shape = row["shape"]
    bars = len(shape["bars"])
    minutes, seconds = divmod(round(240*bars/row["bpm"]), 60)
    names = ("Intro", "Verse", "Hook", "Bridge", "Outro")
    parts = [f"{names[k]} {size}" for _, size, k, _ in shape["sections"]]
    form = " → ".join(parts[:4]) + (" …" if len(parts) > 4 else "")
    roles = {r for _, _, r, _ in shape["sections"]}
    if not {1, 2} <= roles or any(n > 128 for _, n, *_ in shape["sections"]):
        form += " · Groove only"
    lines = [f"{bars} bars (~{minutes}:{seconds:02}) · {form}"]
    feel = []
    if row.get("half"):
        feel.append("Half-time")
    if row.get("swing", 0) >= .12:
        feel.append("Swing")
    traits = memory._traits(row)
    if "feet" in traits:
        beat = ("On-beat", "Syncopated", "Offbeat")[traits["push"]]
        feel.append(("Sparse", beat, "Busy")[traits["feet"]] + " kick")
    if any(row.get("grids", {}).get("hat", [])):
        feel.append(("Light", "Steady", "Busy")[traits["top"]] + " hats")
    # The measured 16-slot grid cannot on its own establish fast rolls.
    runs = {2: "Doubles", 3: "Triplets", 4: "4-hit rolls", 6: "6-hit rolls", 8: "8-hit rolls"}
    feel.extend(dict.fromkeys(runs[n] for _, _, n, _ in row.get("hat_groups", [])))
    if "pace" in traits:
        feel.append(("One-chord vamp", "Two chords", "Moving chords")[traits["pace"]])
    if row.get("intro"):
        count = row["intro"][0]
        feel.append(f"Intro · about {count} {'attacks' if count > 1 else 'attack'} per bar")
    if row.get("upper_touch"):
        feel.append("Short high accents")
    if row.get("entry"):
        feel.append({"dive": "Falling pickup", "rise": "Rising pickup", "hold": "Held notes before hooks",
                     "ring": "Ringing pickup", "cut": "Pause before hooks"}[row["entry"]])
    if row.get("recall"):
        feel.append("Returning opening phrase")
    if row.get("releases"):
        feel.append("Bass rests on beat 4")
    if "root" in row:
        key = memory.theory.key_name(row["root"], row["scale"])
        feel.append(key + (" (uncertain)" if row.get("uncertain_key") else ""))
    elif row.get("uncertain_key"):
        feel.append("Key uncertain")
    if feel:
        lines.append(" · ".join(feel))
    if row.get("ensemble"):
        from . import study_band
        lines.append(study_band.describe(row["ensemble"]))
    return "\n".join(lines)


def _selected(rows, number, expected):
    if type(number) is not int or not 1 <= number <= len(rows):
        raise ValueError("Choose an available study number.")
    row = rows[number-1]
    if expected is not None and row != expected:
        raise ValueError("The study list changed. Choose the study again.")
    return row


def known(rows, item):
    """A second pass over the same audio must keep the curated score.

    Match the measured clock, movement and complete grid. A genre, tempo
    or common drum pattern alone is never enough to identify a recording.
    """
    if item in rows:
        return True
    if not item.get("grids") or len(item["grids"]) < 2 or not item.get("shape"):
        return False
    for old in rows:
        if old.get("bpm") != item.get("bpm") or old.get("grids") != item["grids"]:
            continue
        if old.get("shape") == item["shape"]:
            return True
        # A curated ending can leave off a reverb tail or recut a boundary.
        # Require a detailed grid, the measured kit and matching bar movement.
        if (not item.get("kit_profile") or item["kit_profile"] != old.get("kit_profile")
                or len({x for grid in item["grids"].values() for x in grid}) < 10):
            continue
        a, b = old["shape"]["bars"], item["shape"]["bars"]
        if abs(len(a)-len(b)) <= 6 and sum(x == y for x, y in zip(a,b)) >= .75*max(len(a), len(b)):
            return True
    return False


def _import(rows, items):
    """Upgrade matching studies in place. Explicitly different cues stay separate."""
    optional = {"hat_pulse", "ensemble", "releases", "ring_through", "intro", "recall",
                "upper_touch", "entry", "bass_touch"}

    def extends(new, old):
        return (old.keys() <= new.keys() and new.keys()-old.keys() <= optional
                and all(new[k] == v for k, v in old.items()))

    # Reserve exact matches first. Two takes in one export may differ only
    # by a learned cue. Each existing slot can account for just one take.
    free = [i for i, old in enumerate(rows) if old not in items]
    missing = [item for item in items if item not in rows]
    # An existing study can be compatible with several new variants. Keep
    # the closest match unless another card has no other place to go.
    options = []
    for item in missing:
        options.append(sorted((i for i in free if extends(rows[i], item) or extends(item, rows[i])),
                              key=lambda i: (len(rows[i]) < len(item), abs(len(rows[i])-len(item)))))
    owners = {}

    def place(n, visited):
        for i in options[n]:
            if i in visited:
                continue
            visited.add(i)
            if i not in owners or place(owners[i], visited):
                owners[i] = n
                return True
        return False

    # At most 48 cards. Find the matches before writing any upgrades.
    for n in sorted(range(len(missing)), key=lambda j: len(options[j])):
        place(n, set())
    targets = {n: i for i, n in owners.items()}
    changed = 0
    for n, item in enumerate(missing):
        if n not in targets:
            rows.append(item)
        elif extends(item, rows[targets[n]]):
            rows[targets[n]] = item
        else:
            continue  # Already have the richer version.
        changed += 1
    return changed


def change(brain, op, value=None, *, persist=False):
    """Commit only completed, validated changes. Never evict another study."""
    rows = guides(brain)
    before = brain.data
    after = dict(before)
    added = 0
    if op == "take":
        from . import take_study
        item = take_study.read(value)
        if item in rows:
            return 0
        if len(rows) >= memory.LIMIT:
            raise ValueError("There is room for 48 studies. Export your studies before clearing space.")
        after["guides"] = [*rows, item]
        added = 1
    elif op in ("save", "import", "library"):
        items = (import_text(value) if op == "import" else [one(value)] if op == "save"
                 else memory.library(value))
        if op == "import":
            added = _import(rows, items)
        else:
            fresh = []
            for row in items:
                if not known(rows, row) and not known(fresh, row):
                    fresh.append(row)
            added = len(fresh)
            rows.extend(fresh)
        if len(rows) > memory.LIMIT:
            raise ValueError("There is room for 48 studies. Export your studies before clearing space.")
        if not added:
            return 0
        after["guides"] = rows
    elif op == "remove":
        if not isinstance(value, dict):
            raise ValueError("Choose a study to forget.")
        number = value.get("number")
        _selected(rows, number, value.get("expected") or {})
        del rows[number-1]
        if rows:
            after["guides"] = rows
        else:
            after.pop("guides", None)
    elif op == "forget":
        after.pop("guides", None)
    elif op == "reset":
        brain.load_data(None)
        after = brain.data
        if before.get("mix_preferences"):
            after["mix_preferences"] = deepcopy(before["mix_preferences"])
        if rows:
            after["guides"] = rows
    else:
        raise ValueError("Choose a study action.")
    brain.data = after
    if persist:
        try:
            brain.save()
        except (OSError, ValueError, TypeError):
            brain.data = before
            raise
    return added


def pin(options, brain, number, *, expected=None, players=True):
    """Choose a guide before composition, independently of ratings or a seed."""
    rows = guides(brain)
    # Older callers supply only a number. Both selectors pass their snapshot.
    selected = _selected(rows, number, expected)
    if options.get("director") not in ("auto", *memory.MODES):
        raise ValueError("Choose a Beat Director mode to use a saved study.")
    if (options.get("length") not in (None, "", "auto_song")
            or options.get("density") == "original" or options.get("direction") == "switch"
            or any(options.get(k) for k in ("theme_id", "sketch", "reference", "custom_sections"))
            or (options.get("sounds") or {}).get("drums") == "kit:ref"):
        raise ValueError("Choose a full automatic song without another recording or Songbook theme to use a study.")
    if not players and "ensemble" in selected:
        selected = {k: v for k, v in selected.items() if k != "ensemble"}
    options.update(reference=selected, length="auto_song", use_ref_tempo=True)
