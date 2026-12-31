"""A player left alone in a long custom section cannot hand off to a silent band."""
from collections import Counter
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import compare, engine as E, workstation


def take(idea="dark trap instrumental", seed=381, bpm=143):
    return E.make_plan(idea, seed=seed, bpm=bpm, length="auto_song", beat_vocals=False)


def form():
    return [["Intro", 2, .76, ["chords"]], ["Verse", 16, .76, ["chords"]],
            ["Hook", 8, 1., list(E.PARTS)], ["Verse", 16, .76, ["melody"]],
            ["Bridge", 6, .76, ["bass"]], ["Hook", 8, 1., list(E.PARTS)],
            ["Outro", 2, .76, ["chords"]]]


@pytest.mark.parametrize("idea,seed,bpm,chord_gaps,lead_gaps", [
    ("dark trap instrumental", 381, 143, 4, 9),
    ("boom bap rap beat", 13122, 92, 2, 9),
    ("country fiddle guitar", 304, 110, 0, 10),
    ("upbeat dance pop", 437, 123, 2, 12),
])
def test_solo_verse_changes_only_missing_bars_and_keeps_both_band_returns(
        idea, seed, bpm, chord_gaps, lead_gaps):
    p = take(idea, seed, bpm)
    old = dict(p, custom_sections=form())
    before, bars = E.arrange(old)
    q = workstation.arrange(p, form())
    assert q["design"]["exposed_sections"] == [1, 3]
    assert "exposed_sections" not in p["design"]
    after, count = E.arrange(q)
    assert bars == count == 58
    for part in ("drums", "bass", "counter"):
        assert after[part] == before[part]
    for player, start, expected in (("chords", 2, chord_gaps), ("melody", 26, lead_gaps)):
        missing = set(range(start, start + 16)) - {int(n[0] // 16) for n in before[player]}
        assert len(missing) == expected
        assert not Counter(before[player]) - Counter(after[player])
        added = Counter(after[player]) - Counter(before[player])
        assert {int(n[0] // 16) for n in added} == missing
        assert all(c == 1 and n[1] > 0 and n[0] % 16 + n[1] <= 16 for n, c in added.items())
    assert E.arrange(E.deserialize_plan(E.serializable_plan(old))) == (before, bars)
    assert E.arrange(E.deserialize_plan(E.serializable_plan(q))) == (after, bars)


def test_unrelated_edit_does_not_rewrite_an_older_solo_or_a_short_pickup():
    old = dict(take(), custom_sections=form())
    old["custom_sections"][3][3] = ["drums", "melody"]
    assert workstation.arrange(old, deepcopy(old["custom_sections"])) is old
    changed = deepcopy(old["custom_sections"])
    changed[3] = ["Verse", 2, .76, ["melody"]]
    changed[4] = ["Bridge", 6, .76, []]
    q = workstation.arrange(old, changed)
    assert "exposed_sections" not in q["design"]
    assert E.arrange(q) == E.arrange(dict(old, custom_sections=changed))
    changed = deepcopy(changed)
    changed[3] = ["Verse", 8, .76, ["chords"]]
    q = workstation.arrange(q, changed)
    assert q["design"]["exposed_sections"] == [3]
    score, _ = E.arrange(q)
    assert not any(34 * 16 <= n[0] < 40 * 16 - .08 for rows in score.values() for n in rows)
    assert not any(5 * 16 <= n[0] < 6 * 16 for n in score["chords"])


def test_edited_notes_sources_and_breaks_remain_authoritative():
    p = take()
    q = workstation.arrange(p, form())
    for field in ("songbook", "reference", "sketch", "instrument_clip", "vocal_fit"):
        source = dict(p, **{field: {"present": True}})
        assert not E.arrangement.exposed_player(source, "Verse", 16, {"melody"})
    for source in (dict(p, take="Space"), dict(p, density="original")):
        assert "exposed_sections" not in workstation.arrange(source, form())["design"]
    sung = E.voices.change(p, "answer")
    assert "exposed_sections" not in workstation.arrange(sung, form())["design"]
    written = E.apply_note_edits(q, {"chords": [(0, 2, 57, 78)], "melody": [(5, 2, 72, 81)]})
    assert E.arrange(written) == E.arrange(dict(written, design=p["design"]))
    returned = workstation.arrange(q, [["Verse", 8, .76, ["melody"]], ["Hook", 8, 1., list(E.PARTS)],
                                      ["Bridge", 8, .7, ["melody"]], ["Hook", 8, 1., list(E.PARTS)]])
    returned = dict(returned, transitions=dict(returned["transitions"], hook_drop_beats=2,
                                               final_hook_drop_beats=2))
    score, _ = E.arrange(returned)
    gaps = list(E.studio_depth.hook_rests(returned, E.sections(returned)))
    assert gaps
    for start, stop, _ in gaps:
        assert all(t >= stop or t + d <= start for t, d, *_ in score["melody"])


@pytest.mark.parametrize("part,label", [("chords", "Verse"), ("melody", "Verse 2")])
def test_audition_uses_the_same_new_notes_on_the_performance_clock(monkeypatch, part, label):
    q = workstation.arrange(take(), form())
    arranged = E.arrange(q)
    region = compare.passages(q)[label]
    start = region[0]
    captured = []

    def player(sound, notes, *args, history, offset, **kwargs):
        captured.append(list(history) + [(round(t + offset, 7), *args) for t, *args in notes])
        return np.zeros((8, 2), "f")

    monkeypatch.setattr(E.S, "render_notes", player)
    E._play_score(q, 12000, None, None, [part], arranged)
    _, local = E._play_score(q, 12000, None, None, [part], arranged, region)
    full, preview = captured
    stop = sum(n[0] < start + 64 for n in arranged[0][part])
    np.testing.assert_allclose(preview, sorted(full, key=lambda n: n[0])[:stop], atol=1e-6)
    assert {int(n[0] // 16) for n in local[part]} == set(range(4))
