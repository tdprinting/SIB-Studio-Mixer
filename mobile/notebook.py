"""Phone adapter for the desktop writing desk."""
import json
from dataclasses import asdict
from sib_studio.core import lyrics as L, writing as W, flow


def analyze(payload):
    q = json.loads(payload)
    text, line, concept = q["text"], q["line"], q["concept"]
    sheet = L.parse(text, q["start"], q["bars"], section_bars=q.get("sections"))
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
