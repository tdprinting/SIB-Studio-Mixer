"""Learn only audible differences among the three Auto Producer takes.

One ballot may favour the drums of one take and phrasing of another.
Only signed choices are committed. The plans and their labels stay out
of the lesson and its single-step undo record.
"""
from __future__ import annotations

from copy import deepcopy
import math

from . import director_taste as taste, drums, sounds, study_band

_GROUPS = {**taste._FAMILIES, "players": study_band._PARTS}
_NAMES = {**taste.FOCUS, "players": "Instrument choices"}
_PARTS = {"drums": "kit", "bass": "bass", "melody": "lead", "counter": "reply", "chords": "chords"}


def _heard(plan):
    from . import engine
    score, width = taste.played(plan)
    muted = engine.mix_mutes(plan)
    if not plan.get("custom_sections"):
        muted.update((plan.get("design") or {}).get("omit_parts", ()))
    for part in engine.PARTS:
        if part in muted or not (plan.get("gains") or {}).get(part, 1.):
            score[part] = []
    traits = taste.describe(plan, score, width)
    if not (score["counter"] or score["melody"]):
        traits.pop("verse", None)
        traits.pop("lift", None)
    band = study_band.learn(plan, [score]) or {}
    return traits, band.get("players", {})


def _counter(table, name, key):
    row = table.get(name) if isinstance(table, dict) else None
    x = row.get(key) if isinstance(row, dict) else None
    return x if type(x) is int and -8 <= x <= 8 else 0


def _taste(memory, style):
    row = memory.style_stats(style) if hasattr(memory, "style_stats") else {}
    t = row.get("taste") if isinstance(row, dict) else None
    return t if isinstance(t, dict) else {}


def affinity(memory, plan, score):
    """A soft preference among playable drafts. Never override the instrument chooser."""
    if not memory:
        return 0.
    table = _taste(memory, plan["style"]).get("players")
    if not isinstance(table, dict) or not table:
        return 0.
    values = [math.tanh(.43*_counter(table, k, plan["sounds"][k])) for k in _PARTS
              if k in table and score.get(k) and k in plan["sounds"]]
    return .93*sum(values)/max(1., math.sqrt(len(values)))


def favourites(memory, style):
    table = _taste(memory, style).get("players")
    if not isinstance(table, dict):
        return ""
    labels = []
    for part in _PARTS:
        row = table.get(part)
        if not isinstance(row, dict) or not row:
            continue
        best = max(row, key=lambda sid: _counter(table, part, sid))
        if (n := _counter(table, part, best)) > 0 and study_band.clean(
                dict(version=1, players={part: best})):
            labels.append((n, sounds.label(best)))
    return " · ".join(label for n, label in sorted(labels, reverse=True)[:2])


def _differences(plans):
    if not isinstance(plans, (list, tuple)) or len(plans) != 3:
        raise ValueError("Generate three Auto Producer takes to compare them.")
    style = plans[0]["style"]
    if style not in drums.STYLES or any(p["style"] != style for p in plans):
        raise ValueError("Use three takes in one genre. You can still rate this take on its own.")
    traits, players = zip(*map(_heard, plans))
    differences = {}
    for group, keys in _GROUPS.items():
        pool = players if group == "players" else traits
        changes = {k: [row[k] for row in pool] for k in keys
                   if all(k in row for row in pool) and len({row[k] for row in pool}) > 1}
        if changes:
            differences[group] = changes
    return differences


def _labels(changes, group):
    def label(k, v):
        if group == "players":
            return _PARTS[k]+" · "+sounds.label(v)
        return taste._WORDS[k][v]
    return [", ".join(label(k, options[i]) for k, options in changes.items()) for i in range(3)]


def _receipt(memory, style):
    """Do not roll a later opinion or a different genre back with this one."""
    t = _taste(memory, style)
    record = t.get("last_pick")
    if (not isinstance(record, dict) or not memory.data.get("ratings")
            or record.get("rating") != memory.data["ratings"]):
        return
    changes = record.get("changes")
    if not isinstance(changes, list) or not 1 <= len(changes) <= 3*sum(map(len, _GROUPS.values())):
        return
    seen = set()
    for row in changes:
        if not isinstance(row, list) or len(row) != 5:
            return
        table, field, key, old, new = row
        if not all(isinstance(v, str) for v in row[:3]):
            return
        if table == "players":
            if not study_band.clean(dict(version=1, players={field:key})):
                return
        elif (table != "performance" or field not in taste._WORDS
              or key not in [str(i) for i in range(len(taste._WORDS[field]))]):
            return
        if (type(new) is not int or not -8 <= new <= 8
                or old is not None and (type(old) is not int or not -8 <= old <= 8)
                or abs(new-(old or 0)) != 1 or not isinstance(t.get(table), dict)
                or not isinstance(t[table].get(field), dict) or t[table][field].get(key) != new
                or (table, field, key) in seen):
            return
        seen.add((table, field, key))
    return changes


def _overview(plans, memory, differences):
    from . import country
    style = plans[0]["style"]
    bands = country.take_labels(plans)
    # Take names come from the producer, never from imported project titles.
    labels = []
    for i, plan in enumerate(plans):
        name = plan.get("take")
        label = name if name in ("Hook", "Space", "Bounce") else "Take "+str(i+1)
        labels.append(label+(" · "+bands[i] if i in bands else ""))
    rows = [dict(key=group, title=_NAMES[group], choices=_labels(values, group))
            for group, values in differences.items()]
    return dict(style=style, genre=drums.STYLES[style]["name"], takes=labels, rows=rows,
                count=memory.data["ratings"], undo=bool(_receipt(memory, style)))


def review(plans, memory):
    return _overview(plans, memory, _differences(plans))


def _apply(t, differences, picks):
    if (not isinstance(picks, dict) or not picks or not picks.keys() <= differences.keys()
            or not all(type(x) is int and 0 <= x < 3 for x in picks.values())):
        raise ValueError("Pick a take for at least one category.")
    changes = []
    for group, index in picks.items():
        table = "players" if group == "players" else "performance"
        prefs = t.setdefault(table, {})
        if not isinstance(prefs, dict):
            raise ValueError("Cannot use these preferences. Reset ratings to start over.")
        for field, values in differences[group].items():
            winner = str(values[index])
            row = prefs.setdefault(field, {})
            if not isinstance(row, dict):
                raise ValueError("Cannot use these preferences. Reset ratings to start over.")
            # Two other takes sharing a sound count as one alternative.
            for key in dict.fromkeys(map(str, values)):
                n = _counter(prefs, field, key)
                value = min(8, max(-8, n+(1 if key == winner else -1)))
                if n != value:
                    changes.append([table, field, key, n if key in row else None, value])
                    row[key] = value
    if not changes:
        raise ValueError("These preferences are already at full strength.")
    return changes


def _undo(t, changes):
    for table, field, key, old, new in changes:
        row = t[table][field]
        if old is None:
            row.pop(key, None)
        else:
            row[key] = old
        if not row:
            del t[table][field]
        if not t[table]:
            del t[table]
    del t["last_pick"]


def teach(plans, memory, picks, expected, *, undo=False, persist=False):
    """Recompute from the current takes. Labels from a client are never votes."""
    differences = _differences(plans)
    form = _overview(plans, memory, differences)
    if expected != form:
        raise ValueError("The takes or your ratings changed. Compare them again.")
    style = form["style"]
    before = memory.data
    updated = deepcopy(before)
    row = updated["styles"].setdefault(style, {})
    if not isinstance(row, dict) or not isinstance(row.get("taste", {}), dict):
        raise ValueError("Cannot use these preferences. Reset ratings to start over.")
    t = row.setdefault("taste", {})
    if undo:
        if not (changes := _receipt(memory, style)):
            raise ValueError("No comparison to undo for this genre.")
        _undo(t, changes)
        updated["ratings"] -= 1
        if not t:
            del row["taste"]
        if not row:
            del updated["styles"][style]
    else:
        changes = _apply(t, differences, picks)
        updated["ratings"] += 1
        t["last_pick"] = dict(rating=updated["ratings"], changes=changes)
    memory.data = updated
    try:
        if persist:
            memory.save()
    except (OSError, ValueError, TypeError):
        memory.data = before
        raise
    return _overview(plans, memory, differences)
