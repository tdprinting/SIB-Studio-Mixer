"""The offline lyric coach hears the arranged notes without rendering audio."""
from copy import deepcopy
import json

import pytest

from sib_studio.core import lyrics
from sib_studio.core.beatgen import engine, flow_coach as coach, verse_book, workstation


def grid(kick=0, lead=None, swing=0.):
    def mask(*indices):
        return sum(1 << n for n in indices)
    row = [mask(kick), mask(4, 12), mask(2, 6, 10, 14), 0, 0]
    if lead is not None:
        row[3:] = mask(lead), mask(*range(lead, lead+4))
    return dict(flow=1, bpm=92, style="trap", form=[["Verse", 4]],
                bars=[row]*4, swing=[0., swing, 0., swing])


def test_the_map_travels_without_private_data_or_the_audio_engine(monkeypatch):
    p, = workstation.compose(False, seed=1209, style="trap", length="auto_song",
                             root=1, scale="minor", mood="dark", bpm=138)
    before = deepcopy(p)
    data = coach.snapshot(p)
    result = coach.suggest(p, concept="family")
    assert p == before
    packed = json.dumps(data, allow_nan=False)
    assert len(packed) < 6000 and not ({"idea", "title", "reference", "text"} & data.keys())
    score, bars = engine.arrange(p)
    assert bars == len(data["bars"])
    for t, kind, v in score["drums"]:
        if kind == "kick" and v >= 45:
            bar, step = divmod(round(t), 16)
            assert data["bars"][bar][0] & (1 << step)
    first = 0
    for role, size, *_ in engine.sections(p):
        if role == "Verse":
            break
        first += size
    assert result["bar"] == first+1 and result["start_s"] == pytest.approx(240*first/138, abs=.0001)
    assert result["half_time"] and result["bars_per_line"] == 2
    monkeypatch.setattr(engine, "arrange", lambda _: pytest.fail("snapshot asked the engine to arrange again"))
    assert result == coach.suggest(json.loads(packed), concept="family")


def test_stress_follows_an_offbeat_kick_and_moves_out_of_a_lead_attack():
    def stresses(data):
        result = coach.suggest(data, concept="family")
        return {p["step"] for p in result["placements"][0] if p["stress"]}
    assert 7 in stresses(grid(7)) - stresses(grid(0))
    assert 10 in stresses(grid(0)) - stresses(grid(0, 10))
    assert "beat 1 open" in coach.suggest(grid(0, 10))["note"]


def test_swing_changes_the_clock_without_relabeling_a_syllable():
    dry = coach.suggest(grid(), concept="family")
    swung = coach.suggest(grid(swing=.3), concept="family")
    assert not dry["half_time"] and dry["bars_per_line"] == 1
    assert any(p["step"]%2 for p in dry["placements"][0])
    for one, two in zip(dry["placements"], swung["placements"]):
        for a, b in zip(one, two):
            assert a["word"] == b["word"] and a["step"] == b["step"] and a["beat"] == b["beat"]
            assert b["time"] == pytest.approx(a["time"]+(.3*15/92 if a["step"]%2 else 0.), abs=.00011)


def test_section_offsets_numbered_visits_and_final_hook():
    s = grid()
    s["form"] = [["Hook", 4], ["Verse", 8], ["Hook", 4], ["Verse", 4], ["Hook", 4]]
    s["bars"] *= 6
    assert coach.suggest(s, section="Verse", bar=2)["bar"] == 7
    assert coach.suggest(s, section="Verse 2")["bar"] == 17
    assert coach.suggest(s, section="Final Chorus")["bar"] == 21
    assert coach.suggest(s, section="Hook 2")["bar"] == 13


def test_current_line_uses_the_editors_span_and_rhyme_target():
    text = "[Verse]\nI looked up at the sky\nThe train rolled past the gate\n{2} I never asked you why\nToo late"
    result = coach.suggest(grid(), text=text, line_index=3, scheme="Two lines up (ABAB)")
    assert "sky" in result["rhyme"] and "why" in result["rhyme"]
    line = result["written"]
    assert line["line_index"] == 3 and line["bars"] == 2
    assert len(line["placements"]) == line["syllables"] == lyrics.line_syllables("I never asked you why")
    assert line["placements"][-1]["step"] >= 16
    assert "slant rhyme" in coach.suggest(grid(), text="Stay in sight\nI wish you were mine")["rhyme"]
    assert "on purpose" in coach.suggest(grid(), text="I want time\nGive me time")["rhyme"]
    assert "Split" in coach.suggest(grid(), text="{4} "+"too many words "*40)["fit"]


@pytest.mark.parametrize("section", ["Hook", "Verse"])
def test_ordered_syllables_and_take_choices_without_a_song_or_dictionary(section, monkeypatch):
    monkeypatch.setattr(lyrics, "_DICT", {})
    rows = [coach.suggest(None, concept="love", style="rnb", section=section, take=i) for i in range(5)]
    assert len({tuple(r["lines"]) for r in rows}) == 5
    for result in rows:
        assert "practice grid" in result["note"] and result["written"] is None
        assert result["cue"] and result["fit"]
        for i, (n, line) in enumerate(zip(result["syllables"], result["placements"])):
            assert len(line) == n == lyrics.line_syllables(result["lines"][i])
            assert any(p["stress"] for p in line)
            assert all(p["accent"] in ("beat", "gap") for p in line)
            assert all(i*16 <= p["step"] < (i+1)*16 for p in line)
            assert all(a["time"] < b["time"] for a, b in zip(line, line[1:]))


def test_bad_text_does_not_escape_into_the_display_and_overflow_gets_help():
    s = grid()
    s.update(bars=[[float("nan"), None, -1, {}, "x"]], swing=["bad"]*4, form=[["Loop", 1]])
    result = coach.suggest(s, text="<script> "+"pressure "*10000, concept="<script>love</script>",
                           section="<img>", bpm=float("inf"), bar=-1, take=-1)
    encoded = json.dumps(result, allow_nan=False)
    assert "<" not in encoded and len(encoded) < 9000
    assert result["theme"] == "Love" and "splitting" in result["fit"]
    assert not result["written"]["placements"]
    assert coach.suggest(None, theme="Night", concept="family")["theme"] == "Night"
    assert coach.suggest(None, mood="hopeful")["theme"] == "Hope"
    assert tuple(coach.suggest(None, style="country", theme="Night")["lines"]) == verse_book.pairs(
        "Night", "country", "verse")[0]
