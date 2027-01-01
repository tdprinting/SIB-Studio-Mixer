"""Filtered verse handoffs and ringing 808s belong to the written performance."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    director, director_bottom, director_score, director_story, drums, engine,
    reference_music, workstation,
)


def song(text, seed=536):
    bars = [[6, 6, 5, 6, 0] for _ in range(24)]
    ref = dict(style="trap", bpm=126, root=5, scale="minor",
               music=dict(pace="pair", low=[1, 2, 2]),
               shape=dict(version=1, bars=bars,
                          sections=[[0, 4, 0, 0], [4, 8, 1, 0], [12, 8, 2, 1], [20, 4, 3, 0]]))
    return workstation.compose(False, director="auto", seed=seed, style="trap", length="auto_song",
                               idea="Full trap. Stage 73 chords, piano lead and deep 808. "+text,
                               reference=ref)[0]


@pytest.mark.parametrize("text", ["Filtered verses", "Distant keys under the verse", "Muffle the verses"])
def test_keyboard_plays_a_small_reprise(text):
    p = song(text)
    d = p["director"]
    assert d["staging"]["kind"] == "distant"
    assert [4, 4, "distant"] in d["staging"]["cues"]
    assert [4, 8] in d["breaks"]
    events, bars = engine.arrange(p)
    assert bars == 24
    assert 4 <= len([n for n in events["chords"] if 64 <= n[0] < 128]) <= 12
    assert not any(64 <= n[0] < 128 for n in events["counter"])
    saved = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(p))))
    assert engine.arrange(saved) == (events, bars)


def test_no_filter_and_bass_led_verse_stay_available():
    assert "story" not in director.brief("No filtered verses")
    assert director.brief("Bass led verses")["story"] == "bass"
    assert not song("Filtered verses with a dry mix")["director"].get("breaks")
    assert not director_story.clean(dict(kind="distant", version=1, cues=[[1, 4, "distant"]]), 4)


def test_continuous_bottom_estimate_survives_a_sliding_note():
    bass = np.zeros((12, 8, 12))
    bass[:, :4, 0] = 1
    for t in range(4, 8):
        bass[:, t, t] = .8
    assert reference_music.low_gestures(bass.reshape(-1, 12)) == [0, 2, 2]
    bass[:, 4:] = 0
    assert reference_music.low_gestures(bass.reshape(-1, 12)) == [0, 1, 2]


@pytest.mark.parametrize("swing", [0., .24, .42])
def test_release_reaches_for_the_next_attack_without_changing_pickups_or_rests(swing):
    b = SimpleNamespace(last=False, role="Hook", i=1)
    notes = [(16, 2.1, 31, 96, None), (19, 4.3, 31, 94, None),
             (28, 1.7, 43, 96, 31), (32, 8., 31, 94, None)]
    old = list(notes)
    director_bottom._release(notes, [0, 1, 2], b, 7, 16, 16, swing)
    assert notes[1][1] > 6
    assert notes[2:] == old[2:]
    for n, m, prev in zip(notes, notes[1:], old):
        assert n[0] == prev[0] and n[2:] == prev[2:]
        assert drums.apply_swing(n[0], swing)+n[1] < drums.apply_swing(m[0], swing)
    for i, last, cut in [(0, True, 16), (3, False, 16), (1, False, 14)]:
        b.i, b.last = i, last
        take = old.copy()
        director_bottom._release(take, [0, 1, 2], b, 7, 16, cut, swing)
        assert take == old


def test_explicit_note_length_and_invalid_recipe():
    assert song("Long 808")["director"]["sustain"] == 1
    assert "sustain" not in song("Tight bass")["director"]
    for value in [0, 2, True, .5, [1]]:
        with pytest.raises(ValueError, match="sustain"):
            director_score.check(dict(version=1, mode="pulse", bottom=[2, 2, 1], sustain=value))
