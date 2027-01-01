"""Synthetic entrance cues. No reference recordings, playback or saved settings."""
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.beatgen import director_memory, reference_entry, reference_music, study_book


def guide(**extra):
    return dict(style="trap", bpm=120, shape=dict(version=1, bars=[[4, 5, 5, 6, 0]]*8,
               sections=[[0, 4, 0, 0], [4, 4, 2, 1]]), **extra)


def synthetic(kind, bpm=120, rate=22050, hz=440, seed=42, offset=.017):
    rng = np.random.default_rng(seed)
    beat = 60/bpm
    at = offset + 16*beat
    x = np.zeros(round(rate*(at+2*beat)), dtype=np.float32)
    left = round(rate*(at-4*beat))
    t = (np.arange(left,len(x))/rate-at)/beat
    u = np.clip((t+1.35)/1.2, 0, 1)
    motion = {"rise": 4., "dive": -4.}.get(kind, 0.)*u
    if kind == "step":
        motion = 5.*(t > -.48)
    freq = hz*2**(motion/12)
    phase = np.cumsum(2*np.pi*freq/rate)
    lead = .17*(np.sin(phase)+.31*np.sin(2*phase+.7))
    if kind == "ring":
        lead *= 10**(-.88*u)
    if kind == "cut":
        lead[t > -.55] = 0
    if kind == "noise":
        lead = (.035+.08*u)*rng.standard_normal(len(t))
    if kind == "regular":
        lead *= np.exp(-12*(t%1))
    # A clear low return, except in the no-change and repeated-beat controls.
    if kind not in ("regular", "flat"):
        lead[t >= 0] = .61*np.sin(2*np.pi*63*beat*t[t >= 0])
    x[left:] = lead + .0015*rng.standard_normal(len(t))
    return x, dict(bpm=bpm, offset=offset), guide()["shape"], rate


@pytest.mark.parametrize("rate,bpm,hz", [(16000, 85, 261.), (22050, 135, 550.), (24000, 160, 690.)])
@pytest.mark.parametrize("kind", [*reference_entry.KINDS, "flat", "step", "regular", "noise"])
def test_signal(kind, rate, bpm, hz):
    x, clock, shape, _ = synthetic(kind,bpm,rate,hz)
    expected = kind if kind in reference_entry.KINDS else ""
    assert reference_entry.measure(x, clock, shape, rate) == expected
    assert reference_entry.measure(-.3*x, clock, shape, rate) == expected


def test_no_reliable_return_or_clock():
    x, clock, shape, rate = synthetic("hold")
    for bad in ({}, dict(clock,bpm=0), dict(clock,offset=-1), dict(clock,bpm=float("nan"))):
        assert reference_entry.measure(x,bad,shape) == ""
    for bad in (x[:500], np.zeros_like(x), np.full_like(x,np.nan), np.column_stack([x,x])):
        assert reference_entry.measure(bad,clock,shape,rate) == ""
    assert reference_entry.measure(x,clock,dict(shape,sections=[[0,8,1,0]])) == ""


def test_disagreement_leaves_an_open_decision():
    x, clock, shape, rate = synthetic("rise")
    second, *_ = synthetic("dive")
    song = np.zeros(40*rate, dtype=np.float32)
    song[:len(x)] = x
    song[16*rate:16*rate+len(second)] = second
    shape = dict(shape, bars=shape["bars"]*2,
                 sections=shape["sections"]+[[8,4,1,0],[12,4,2,1]])
    assert reference_entry.measure(song, clock, shape) == ""


def test_ignore_weak_or_conflicting_returns():
    assert reference_entry._consensus(["ring", None, ""]) == ""
    assert reference_entry._consensus(["cut", "cut", "hold"]) == ""
    assert reference_entry._consensus(["hold", "hold", ""]) == "hold"
    assert reference_entry._consensus(["hold", "hold", "", ""]) == ""


def test_normal_music_path_writes_only_the_category():
    x, clock, shape, _ = synthetic("dive")
    got = {}
    reference_music.analyse(x,clock,shape,0,performance=got)
    assert got.get("entry") == "dive"


def test_memory_round_trip_upgrades_only_missing_cues():
    old = guide()
    enriched = guide(entry="ring")
    for value in [None, False, 1, [], {}, "LOUD", "rise.wav", ""]:
        assert director_memory.guide(guide(entry=value)) == old
    assert "entry" not in director_memory.guide(dict(style="trap", bpm=120, entry="dive"))
    for name in reference_entry.KINDS:
        assert director_memory.guide(guide(entry=name)) == guide(entry=name)
    box = SimpleNamespace(data={"guides":[old]})
    first = study_book.export_text(box)
    enriched_text = study_book.export_text(SimpleNamespace(data={"guides":[enriched]}))
    assert study_book.change(box, "import", enriched_text) == 1
    assert study_book.change(box, "import", first) == 0
    assert study_book.change(box, "import", enriched_text) == 0
    assert study_book.guides(box) == [enriched]
