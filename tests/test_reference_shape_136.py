"""Synthetic energy envelopes for the new-reference-only path."""
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import reference, reference_clock, reference_shape


def _envelopes(bpm=144, fps=100., count=48, offset=.35, half=True):
    n = round((offset+count*240/bpm)*fps)+1
    rng = np.random.default_rng(1256)
    low, mid, high = np.full((3, n), .0001)
    def add(band, start, amplitude, width):
        j = round(start*fps)
        tail = band[j:j+width]
        tail += amplitude*np.exp(-3*np.arange(len(tail))/width)
    for bar in range(count):
        start = offset+bar*240/bpm
        hook = 16 <= bar < 24 or 32 <= bar < 40
        add(mid, start, 1., 40)
        if bar < 8 or bar >= 40 or 24 <= bar < 28:
            continue
        for s in ((0, 5, 11) if bar%2 else (0, 3, 6, 10)):
            t = start+s*15/bpm
            add(low,t,8 if hook else 6,27)
            add(mid,t,1.8,9)
        for s in ((8,) if half else (4, 12)):
            t = start+s*15/bpm
            add(mid,t,14.,7)
            add(high,t,4.,8)
        for s in range(0, 16, 2 if hook else 4):
            t = start+s*15/bpm
            add(high,t,rng.uniform(3.,6.) if hook else 1.,5)
    return low, mid, high


@pytest.mark.parametrize("bpm,half", [(144., True), (127., True), (93., False), (105., True)])
def test_reference_meter_bar_phase_and_recurring_hook(bpm, half):
    bands = _envelopes(bpm=bpm, half=half)
    r = reference_clock.estimate(*bands, 100.)
    assert r is not None and abs(r["bpm"]-bpm) < .08
    assert abs(.35-r["offset"]) < .030
    assert r["half"] == half
    assert 47 <= r["n_bars"] <= 48
    assert r["grids"]["kick"][0] > .4
    for s in ((8,) if half else (4, 12)):
        assert r["grids"]["snare"][s] > .5
    style, scores = reference_clock.classify(dict(r, has808=True), r, reference.classify)
    if half:
        assert style in ("trap", "melodic_trap", "drill", "rage", "pluggnb", "phonk", "detroit")
    shape = reference_shape.analyse(*bands, 100., r)
    assert json.loads(json.dumps(shape)) == shape
    assert len(shape["bars"]) == 48
    assert all(len(row) == 5 and all(type(v) is int and 0 <= v <= 7 for v in row)
               for row in shape["bars"])
    assert all(shape["bars"][i][4] == 2 for i in (2, 25, 46))
    assert shape["bars"][18][2] > shape["bars"][10][2]
    assert shape["sections"][0][:3] == [0, 8, 0]
    assert shape["sections"][-1][:3] == [40, 8, 4]
    assert [j for j, n, role, group in shape["sections"] if role == 2] == [16, 32]


def test_reference_unknown_sources_use_existing_fallback():
    rng = np.random.default_rng(27)
    for rows in (np.zeros((3, 10000)), np.ones((3, 10000)), rng.random((3, 20000)),
                 rng.random((3, 900)), np.full((3, 8000), np.nan),
                 [x*.000001 for x in _envelopes()]):
        assert reference_clock.estimate(*rows, 100.) is None
        assert reference_shape.analyse(*rows, 100., None) is None
    features = dict(grids={}, bpm=115., swing=0)
    assert reference_clock.classify(features, None, reference.classify) == reference.classify(features)


def test_a_song_changing_tempo_needs_more_than_one_clock():
    x, y = _envelopes(bpm=142.), _envelopes(bpm=118.)
    multi = [np.concatenate((a, b)) for a, b in zip(x, y)]
    assert reference_clock.estimate(*multi, 100.) is None
