"""The Director listens to performed notes. Saved music never requires its memory."""
from copy import deepcopy
import json

import pytest

from mobile import studio
from sib_studio.core.beatgen import (brain, director, director_memory, director_score, director_taste as taste,
                                     engine, producer, study_book, workstation)


def song(seed=518503, **args):
    options = dict(style="trap", director="auto", idea="dark piano hook", seed=seed, length="auto_song")
    options.update(args)
    return workstation.compose(False, **options)[0]


def guide():
    rows = [[6, 5, 6, 7, 0] for _ in range(28)]
    return dict(style="trap", root=2, scale="minor", bpm=144, half=True,
                shape=dict(version=1, bars=rows,
                           sections=[[0, 4, 0, 0], [4, 4, 2, 1], [8, 12, 1, 2], [20, 4, 2, 1], [24, 4, 4, 0]]),
                music=dict(pace="pair", accents=[1, 0, 0, 2]*8),
                grids={name: [float(i in hits) for i in range(16)]
                       for name, hits in (("kick", (0, 3, 10)), ("clap", (8,)), ("snare", (8,)),
                                          ("hat", (0, 4, 8, 12)))})


@pytest.mark.parametrize("style,shape,count", [
    ("trap", "rising", 2), ("melodic_trap", "leaping", 3), ("boombap", "falling", 4),
    ("westcoast", "stepwise", 5), ("rnb", "repeated note", 6),
])
def test_requested_opening_survives_the_arrangement(style, shape, count):
    p = song(style=style, idea=f"full song, {count}-note {shape} piano hook")
    heard, _ = producer._preview(p)
    pitches = [n[2] for n in heard["melody"] if n[0] < 32]
    assert len(pitches) == count
    step, line = pitches[1]-pitches[0], pitches[-1]-pitches[0]
    assert {"rising": min(step, line) > 0, "falling": max(step, line) < 0,
            "repeated note": not step, "leaping": step >= 4, "stepwise": 0 < abs(step) <= 2}[shape]
    assert not engine.voices.active(p) and p["ambience"]["scene"] == "off"


@pytest.mark.parametrize("label", ["Hook", "Space", "Bounce"])
def test_shortlist_performance_equals_finished_clock(label):
    for style in ("trap", "melodic_trap", "boombap"):
        p = producer._take(song(style=style, seed=528), label)
        assert producer._preview(p, ranking=True) == producer._preview(p)


def test_four_bar_studied_hook_is_editable_without_changing_the_verse():
    p = song(reference=guide())
    assert p["loop_bars"] == 8 and engine.can_edit_hooks(p)
    grid = deepcopy(engine.pattern_for_editing(p)["drum_grid_bars"])
    assert len(grid) == 4
    cell = grid[1]["kick"][5]
    old = cell["on"]
    cell.update(on=not old, vel=104)
    q = engine.apply_drum_grid_bars(p, grid, hooks_only=True)
    assert engine.pattern_for_editing(q)["drum_grid_bars"][1]["kick"][5]["on"] != old
    def verse(s):
        return [v for v in engine.arrange(s)[0]["drums"] if 8*16 <= v[0] < 20*16]
    assert verse(q) == verse(p)
    reopened = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(q))))
    assert engine.arrange(q) == engine.arrange(reopened)


def test_private_study_can_inform_harmony_without_overwriting_user_charts(tmp_path):
    data = brain.BeatBrain(str(tmp_path/"memory.json"))
    study_book.change(data, "save", guide())
    p = song(brain=data, scale="minor", bpm=144, progression=[0, 5, 3, 6])
    assert p["progression"][:4] == [0, 5, 3, 6] and "vamp" not in p["director"]
    session = director.Session("auto", dict(idea="night drive", brain=data))
    assert any(session.harmony("trap", 144, "minor", seed, "auto_song", {}) for seed in range(10))
    assert set(session.vamps.values()) == {"pair"}
    for style in ("country", "afro"):
        assert not session.harmony(style, 144, "minor", 10, "auto_song", {})
    direct = song(idea="one chord dark trap beat", scale="minor", bpm=144, brain=data)
    assert direct["director"]["vamp"] == "pedal" and set(direct["progression"]) == {0}
    moving = song(idea="trap beat with moving harmony", scale="minor", bpm=144, brain=data)
    assert "vamp" not in moving["director"]
    assert director_memory.study(dict(style="trap", bpm=144, seed=12), data)["style"] == "trap"


def test_targeted_votes_are_reversible_and_local(tmp_path):
    f = str(tmp_path/"brain.json")
    store = brain.BeatBrain(f)
    study_book.change(store, "save", guide())
    before = study_book.export_text(store)
    p = song()
    hint = store.rate(p, True, focus="groove")
    restored = brain.BeatBrain(f)
    assert restored.data == store.data and hint
    prefs = taste.preferences(restored, "trap")
    assert {"feet", "push"} <= set(prefs) <= set(taste._FAMILIES["groove"])
    assert not taste.preferences(restored, "rnb")
    assert not restored.confidence("trap") and not restored.progressions(style="trap")
    assert not restored.favourite_sound("melody", style="trap")
    score, width = taste.played(p)
    traits = taste.describe(p, score, width)
    assert taste.score_traits(prefs, traits) > 0
    assert study_book.export_text(restored) == before
    assert not restored.rate(p, False, focus="groove")
    assert not taste.preferences(restored, "trap")
    assert not restored.summary()["top_styles"]
    for _ in range(10):
        restored.rate(p, False, focus="hook")
    prefs = taste.preferences(restored, "trap")
    assert taste.score_traits(prefs, traits) < 0
    assert min(min(v) for v in prefs.values()) == -8
    assert "feet" not in prefs and "motion" in prefs


def test_played_grid_handles_rolls_and_anticipation():
    score = {"drums": [(0., "hat", 88), (.33, "hat", 58), (.66, "hat", 65), (15.97, "snap", 104)]}
    grids = taste.drum_grids(score, 32)
    assert grids["hat"][0] == .5 and grids["clap"][0] == .5
    assert sum(grids["hat"]) == sum(grids["clap"]) == .5


def test_whole_vote_hears_edits_and_failure_rolls_back(tmp_path, monkeypatch):
    from sib_studio.core.beatgen import director_moves
    p = director_moves.apply(song(), "mute drums in the hooks")
    memory = brain.BeatBrain(str(tmp_path/"brain.json"))
    memory.rate(p, True)
    assert not any(memory.grids(p["style"])["kick"])
    snapshot = deepcopy(memory.data)
    def fail():
        raise OSError("Full disk")
    monkeypatch.setattr(memory, "save", fail)
    with pytest.raises(OSError):
        memory.rate(p, False)
    with pytest.raises(ValueError):
        memory.rate(p, False, focus="not an option")
    assert memory.data == snapshot


def test_phone_and_pc_rate_same_played_phrase_and_seed_skips_taste(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "TMP", tmp_path)
    memory = brain.BeatBrain(str(tmp_path/"pc.json"))
    options = dict(idea="full song, dark trap drums", style="trap", seed=56, length="auto_song", director="auto")
    p, = studio.compose(dict(options=options))
    answer = studio.handle(dict(action="rate", focus="space", liked=True,
                                plan=json.loads(json.dumps(engine.serializable_plan(p)))))
    hint = memory.rate(p, True, focus="space")
    assert answer["hints"] == hint
    assert answer["memory"]["styles"] == memory.data["styles"]
    study_book.change(memory, "save", guide())
    q, = studio.compose(dict(options=options), memory)
    assert q["director"] == p["director"]
    assert engine.arrange(q) == engine.arrange(p)


def test_invalid_performance_versions_and_forged_memory():
    for value in (False, 1, 2.0, [], "2"):
        with pytest.raises(ValueError):
            director_score.check(dict(version=1, mode="pulse", pocket=value))
    class Example:
        def style_stats(self, style):
            return {"taste": {"performance": {"push": {"0": 2000, "1": True, "2": "8"},
                                               "lift": [], "spam": {"0": 5}}}}
    assert not taste.preferences(Example(), "trap")
