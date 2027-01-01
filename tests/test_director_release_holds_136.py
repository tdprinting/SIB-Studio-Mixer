"""A bass rest can carry a held chord or a pickup underneath an exposed clap."""
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.beatgen import reference_releases as rr, study_book, workstation


@pytest.mark.parametrize("tail", [(-28, -3, -3), (-9, -8, -8), (-14, -14, -15), (-30, -26, -4)])
def test_a_trough_is_not_a_full_stop(tail):
    low, mid, bright = np.ones((3, 256, 10), dtype="f")
    for bar in (4, 5, 8, 9):
        at = bar*16+12
        low[at:at+4] = .02
        if bar in (4, 8):
            bright[at+1:at+4] = .02
            mid[at+1:at+4] = 10**(np.array(tail if bar == 4 else (-27, -25, -15))[:, None]/20.)
        else:
            mid[at:at+4] = .23 if bar == 5 else .12
    for gain in (.01, 1., 6.):
        args = (*(x.ravel()*gain for x in (low, mid, bright)), 80, dict(bpm=120), 16)
        study = {}
        assert rr.measure(*args, study=study) == [[4, "hand"], [5, "kit"], [8, "hand"], [9, "kit"]]
        assert study == dict(ring_through=[4, 5])
        assert rr.measure(*args) == [[4, "bass"], [5, "bass"], [8, "hand"], [9, "kit"]]


def _guide():
    return dict(style="rage", bpm=86, root=7, half=False, scale="minor",
                shape=dict(version=1, bars=[[6, 6, 4, 6, 0]]*16,
                           sections=[[0, 4, 0, 0], [4, 8, 2, 0], [12, 4, 1, 0]]),
                releases=[[4, "hand"], [5, "hand"], [8, "kit"], [9, "hand"], [13, "bass"]])


def test_study_upgrade_preserves_order_and_validates_release_bars():
    old = _guide()
    for bad in (True, [False], [4.], [], [4, 4], [5, 4], [6], [13], [[4]], ["audio.wav"]):
        assert study_book.one(dict(old, ring_through=bad)) == old
    new = dict(old, ring_through=[4, 5, 8])
    brain = SimpleNamespace(data={"guides": [old]})
    text = study_book.export_text(SimpleNamespace(data={"guides": [new]}))
    assert study_book.change(brain, "import", text) == 1
    assert study_book.change(brain, "import", text) == 0
    assert study_book.guides(brain) == [new]


def test_only_inferred_stops_yield_to_upper_players():
    def score(ref, request=""):
        p, = workstation.compose(False, seed=56773, style="rage", director="pulse",
                                 palette="session", reference=ref, length="auto_song",
                                 idea="Full rap beat, open trumpet lead, distorted synth chords. "+request)
        return dict(p["director"].get("releases", ()))

    old = _guide()
    new = dict(old, ring_through=[4, 5, 8])
    assert score(old) == dict(old["releases"])
    assert score(new) == {4: "bass", 5: "bass", 8: "bass", 9: "hand", 13: "bass"}
    assert set(score(new, "Cut the band on beat four").values()) == {"kit"}
    assert not score(new, "No bass gaps")
    assert score(new, "DJ scratch answers") == {4: "scratch", 5: "bass", 8: "bass",
                                               9: "scratch", 13: "bass"}
