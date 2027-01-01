"""Exercise the phone's JSON worker adapter without a browser or microphone."""
import json

from mobile import notebook


def query(**settings):
    chart = dict(flow=1, bpm=144, style="melodic_trap", mood="sad",
                 form=[["Verse", 4], ["Hook", 4], ["Verse", 4], ["Hook", 4]],
                 bars=[[65, 256, 21845, 0, 0]] * 16)
    director = dict(map=chart, row=6, take=0)
    director.update(settings)
    return dict(text="[Verse]\nFirst\n[Hook]\nAgain\n[Verse]\n{2} Last 🌙 line\n\n[Hook]\nAgain", line=6,
                concept="family", start=1, bars=1, bpm=96, scheme=0, word="", mode="end",
                sections={"7": 15}, director=director)


def run(payload):
    return json.loads(notebook.analyze(json.dumps(payload)))


def test_phone_director_follows_verse_number_section_anchor_and_line_spans():
    item = run(query())
    pair = item["director"]
    assert len(pair["themes"]) == 20 and "Hook 2" in pair["options"]
    assert pair["theme"] == "Family" and pair["section"] == "Verse 2"
    assert pair["bar"] == 11 and pair["half_time"] and pair["bpm"] == 144
    assert pair["line_number"] == 6 and "2 bars" in pair["fit"]
    assert item["stats"]["lines"] == 4
    assert run(query(row=7))["director"]["bar"] == 15
    assert run(query(section="Hook 2"))["director"]["bar"] == 13
    for lane, events in enumerate(pair["placements"]):
        assert len(events) == pair["syllables"][lane]
        assert all(p["bar"] == lane+11 for p in events)


def test_phone_director_skips_full_report_and_never_submits_raw_plans(monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("Unexpected full analysis")
    monkeypatch.setattr(notebook.flow, "analyse", unexpected)
    monkeypatch.setattr(notebook.W, "suggestions", unexpected)
    takes = set()
    for n in range(5):
        result = run(query(map={"design": {}, "bpm": 180}, take=n, theme="Pain"))["director"]
        assert result["bpm"] == 96 and "practice" in result["note"]
        assert result["theme"] == "Pain"
        takes.add(tuple(result["lines"]))
    assert len(takes) == 5


def test_phone_director_large_paste_and_regular_tabs():
    q = query()
    q["text"] = "a"*33000 + "\n[Verse 2]\n{2} Cold rain on the overpass\n"
    q["line"] = q["director"]["row"] = 3
    pair = run(q)["director"]
    assert pair["bar"] == 11 and pair["line_number"] == 3
    q.pop("director")
    q.update(text="", line=0)
    ordinary = run(q)
    assert "director" not in ordinary
    assert {"ideas", "issues", "stats", "groups", "lines"} <= ordinary.keys()
