"""Local meter, audition and reversible level proposals. No bank or devices required."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import (auto_mix, compare, director_engineer as desk,
                                     director_moves as moves, engine, mixing)


def _meter(band, power=1.e-3, start=1, stop=20):
    spectrum = np.zeros((80, 10), dtype=np.float32)
    spectrum[start:stop, band] = power
    return auto_mix.Meter(100, spectrum)


def _find(a, b):
    return list(desk._overlaps(dict(bpm=120), {"melody": a, "chords": b}, {}, 1000, []))


def test_same_counts_need_audible_simultaneous_overlap():
    lead = _meter(5)
    assert _find(lead, _meter(5))[0][1:4] == (0, "chords", 2)
    assert not _find(lead, _meter(5, start=24, stop=40))
    assert not _find(lead, _meter(6))
    assert not _find(lead, _meter(5, 1.e-4))
    assert not _find(lead, _meter(5, stop=3))
    assert not _find(_meter(5, 1.e-8), _meter(5, 1.e-8))


def test_protect_vocal_and_dont_lower_it(monkeypatch):
    monkeypatch.setattr(desk.voices, "vocal_parts", lambda plan: {"counter"})
    levels = {"melody": _meter(6), "counter": _meter(6)}
    found = list(desk._overlaps(dict(bpm=120), levels, {}, 1000, []))
    assert len(found) == 1 and found[0][2] == "melody"
    assert "vocal" in found[0][-1]


def test_kick_needs_multiple_measured_hits(monkeypatch):
    monkeypatch.setattr(desk.drums, "swing_for", lambda plan: 0.)
    levels = {"drums": _meter(0, start=0), "bass": _meter(0, start=0)}
    def check(hits):
        return list(desk._overlaps(dict(bpm=120), levels, dict(drums=hits), 1000, []))
    one = [(4, "kick", 101), (8, "hat", 86)]
    assert not check(one)
    two = one + [(12, "kick", 97)]
    assert check(two)[0][1:4] == (0, "bass", 2)
    levels["bass"] = _meter(0, 1.e-5)
    assert not check(two)


@pytest.fixture
def take(monkeypatch):
    # A preceding intro ensures the meter and the eventual ride agree
    # on absolute bar numbers, even while reviewing a four-bar loop.
    plan = dict(bpm=120, gains={}, mixer={}, sounds={}, style="trap")
    players = {"melody", "chords"}
    hook = ("Hook", 4, .9, players)
    monkeypatch.setattr(engine, "sections", lambda p: [("Intro", 4, .3, players), hook])
    monkeypatch.setattr(compare, "passages", lambda p: {"Hook": (64, hook)})
    before = {part: [(80, 15, 72, 98)] if part in players else [] for part in engine.PARTS}
    current = {part: [(16, 15, 72, 98)] if part in players else [] for part in engine.PARTS}
    monkeypatch.setattr(engine, "arrange", lambda p: (before, 8))
    monkeypatch.setattr(engine, "render_raw", lambda *args, **kwargs: ({}, current))
    monkeypatch.setattr(mixing, "apply_section_sweeps", lambda x, *args, **kwargs: x)
    def process(p, raw, events, sr, *args, **kwargs):
        y = np.zeros((8*sr, 2), np.float32)
        y[2*sr:4*sr] = .07*np.sin(2*np.pi*620*np.arange(2*sr)[:, None]/sr)
        return dict(melody=y, chords=y.copy())
    monkeypatch.setattr(engine, "process_stems", process)
    return plan


def test_check_is_reversible_and_scoped(take):
    original = deepcopy(take)
    result = desk.review(take, "Hook")
    assert result["request"] == "Lower chords 2 dB in bar 6"
    assert result["first"] == 5 and result["part"] == "Hook"
    assert take == original
    applied = moves.apply(take, result["request"])
    assert "request" not in desk.review(applied, "Hook")
    assert moves.undo(applied) == original


@pytest.mark.parametrize("changes", [dict(gains={"chords": .05}), dict(gains={"melody": 0.}),
                                      dict(mixer={"muted": ["chords"]}), dict(mixer={"solo": ["chords"]})])
def test_post_fader_and_solo_controls(take, changes):
    assert "request" not in desk.review(dict(take, **changes), "Hook")


def test_invalid_passage_and_cancel(take):
    with pytest.raises(ValueError):
        desk.review(take, "Missing")
    with pytest.raises(InterruptedError):
        desk.review(take, "Hook", cancel=lambda: True)
