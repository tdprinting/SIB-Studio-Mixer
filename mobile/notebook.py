"""Phone adapter for the desktop writing desk."""
import json
import re
from dataclasses import asdict
from sib_studio.core import lyrics as L, writing as W, flow


def _director(q, sheet):
    """Place two proposed lines after the selected text. Check the draft at its own bar."""
    from sib_studio.core.beatgen import flow_coach as coach, verse_book, line_edit

    settings = q["director"]
    data = settings.get("map")
    if not (isinstance(data, dict) and data.get("flow") == 1 and
            isinstance(data.get("bars"), list) and 0 < len(data["bars"]) <= 256):
        data = None  # Never arrange a raw plan in the lightweight notebook.
    options = ["Verse", "Hook", "Bridge"]
    visits = {}
    form = (data or {}).get("form")
    for part in form[:256] if isinstance(form, list) else ():
        if isinstance(part, list) and len(part) == 2:
            role = coach._role(part[0])
            visits[role] = visits.get(role, 0)+1
            label = f"{role} {visits[role]}" if visits[role] > 1 else role
            if label not in options:
                options.append(label)
    row = settings["row"]
    name, header, visits = "Verse", -1, {}
    for title, index in sheet.sections:
        if index > row:
            break
        role = coach._role(title)
        number = re.search(r"(\d{1,3})\s*$", title)
        visits[role] = int(number[1]) if number else visits.get(role, 0)+1
        name = f"{role} {visits[role]}" if visits[role] > 1 else role
        if "final" in title.lower():
            name = f"Final {role}"
        header = index
    anchor = (q.get("sections") or {}).get(str(header)) if header >= 0 else None
    if anchor is None and header <= 0 and q["start"] > 1:
        anchor = q["start"]
    pos = previous = coach._num(anchor, 1, 1) - 1
    for line in sheet.lines:
        if line.index > row:
            break
        if line.index > header:
            previous, pos = pos, pos + coach._num(line.bars, 1)
    manual = settings.get("section")
    passage = settings.get("passage")
    if (data and not manual and header < 0 and anchor is None and isinstance(passage, dict)
            and type(passage.get("bar")) is int and 0 <= passage["bar"] < len(data["bars"])):
        # The audition may be the last four bars of a later, fuller hook.
        name = coach._role(passage.get("part"))
        pos, previous = passage["bar"] + pos % 4, passage["bar"] + previous % 4
        data = dict(data, form=[])
    elif manual in options and manual != name:
        name, pos, previous = manual, 0, 0
    elif anchor is not None and data:
        data = dict(data, form=[])
    text = q["text"]
    start = 0
    if len(text) > 32768:
        start = max(0, row-60)
        text = "\n".join(s[:512] for s in text.split("\n")[start:row+1])
    material = settings.get("material")
    tap = None
    if material == "line" and data and not manual and isinstance(settings.get("times"), dict):
        current = next((line.index for line in reversed(sheet.lines) if line.index <= row), -1)
        tap = coach.tap_bar(data, settings["times"].get(str(current)))
        if tap is not None:
            data, previous = dict(data, form=[]), tap
    args = dict(text=text, line_index=row-start, concept=q["concept"], section=name, material=material,
                tapped=tap is not None, take=settings.get("take"), bpm=None if data else q["bpm"], bars_per_line=q["bars"],
                theme=settings.get("theme"), scheme=W.SCHEMES[q["scheme"]])
    result = coach.suggest(data, bar=previous if material == "line" else pos, **args)
    if result["written"] and data and int(previous) != int(pos) and not material:
        draft = coach.suggest(data, bar=int(previous), **args)
        result.update(written=draft["written"], fit=draft["fit"])
    if tap is not None and not result["blocked"]:
        result["note"] += " Count from your tap. Sync the new reply separately."
    written = result.pop("written")
    if written:
        index = start + written["line_index"]
        fixed = settings.get("timed") or any(str(k).isdecimal() and len(str(k)) < 12 and int(k) > index
                                             for k in (q.get("sections") or {}))
        result["personal"] = line_edit.preview(q["text"].split("\n")[index], chart=data, section=name,
                                              bar=previous if material == "line" else int(previous), bpm=q["bpm"],
                                              bars=q["bars"], fixed=fixed, tapped=tap is not None)
    return dict(result, line_number=start+written["line_index"]+1 if written else None,
                row=row, section=name, options=options, themes=sorted(verse_book.THEMES))


def analyze(payload):
    q = json.loads(payload)
    text, line, concept = q["text"], q["line"], q["concept"]
    sheet = L.parse(text, q["start"], q["bars"], section_bars=q.get("sections"))
    if isinstance(q.get("check"), dict):
        from sib_studio.core.beatgen import section_coach
        check = q["check"]
        report = section_coach.review(sheet, line, chart=check.get("map"), bpm=q["bpm"], start=q["start"],
                                      anchors=q.get("sections"), times=check.get("times"), passage=check.get("passage"),
                                      offset=check.get("offset"))
        return json.dumps(dict(sectionCheck=report))
    if isinstance(q.get("director"), dict):
        current = next((asdict(x) for x in sheet.lines if x.index == line), None)
        return json.dumps(dict(lines=[current] if current else [], stats=L.stats(sheet, q["bpm"]),
                               director=_director(q, sheet)))
    ideas = W.suggestions(concept, text, line, W.SCHEMES[q["scheme"]])
    target = q["word"] or ideas["target"] or W.last_word(text.split("\n")[line])
    if target:
        ideas["target"] = target
        ideas["rhymes"] = W._rhymes_cached(target.lower())
    groups = {}
    for (i, a, b), group in L.rhyme_groups(text, {"internal":"all", "off":"off"}.get(q["mode"], "end"),
                                           q["mode"] == "perfect").items():
        groups.setdefault(i, []).append([a, b, group])
    issues = {}
    if any(x.syllables for x in sheet.lines):
        report = flow.analyse(text, q["bars"], q["bpm"], concept)
        for ln in report.lines:
            issues[ln.index] = [asdict(v) for v in ln.issues]
    return json.dumps(dict(lines=[asdict(x) for x in sheet.lines], ideas=ideas,
                           issues=issues, groups=groups, stats=L.stats(sheet, q["bpm"])))
