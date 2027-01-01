"""Small deterministic score tests. No installed kit or private study required."""
import json
from types import SimpleNamespace

import numpy as np

from sib_studio.core.beatgen import director_bass_touch as touch, director_bottom
from sib_studio.core.beatgen import director_memory, director_score, drums, study_book


def test_touch_measurement():
    clock = dict(bpm=120, offset=.1, n_bars=16, grids={"kick": [1]+[0]*15})
    hits = np.arange(16)*200+10
    power = np.zeros(3300)
    for s in hits:
        power[s:s+12] = .5
    assert touch.measure(power, 100, clock) == [0, 0]
    assert touch.measure(power*.02, 100, clock) == [0, 0]
    assert touch.measure(power*0, 100, clock) is None
    assert touch.measure(np.ones_like(power), 100, clock) is None
    assert touch.measure(power[:400], 100, clock) is None
    assert touch.measure(power, 100, None) is None
    for s in hits:
        power[s-10:s] = .125
    assert touch.measure(power, 100, clock) == [1, 0]
    for s in hits:
        power[s-10:s] = .35
        power[s+19:s+35] = .46
    assert touch.measure(power, 100, clock) == [2, 2]


def test_malformed_clock_or_band():
    clock = dict(bpm=120, offset=.1, n_bars=16, grids={"kick": [1]+[0]*15})
    for obj in (True, [], {}, dict(clock, bpm="120"), dict(clock, offset=np.nan),
                dict(clock, n_bars=16.5), dict(clock, grids=None), dict(clock, grids={"kick": []}),
                dict(clock, grids={"kick": [.5]*15+[np.nan]}), dict(clock, grids={"kick": ["1"]*16})):
        assert touch.measure(np.ones(3300), 100, obj) is None
    for trace in (None, 5., [np.nan]*3300, ["1"]*3300, np.zeros((3300, 2)), [[1], [1, 2]]):
        assert touch.measure(trace, 100, clock) is None
    for fps in (None, [100], np.inf, -1):
        assert touch.measure(np.ones(3300), fps, clock) is None


def test_optional_profile():
    shape = dict(version=1, bars=[[3, 4, 4, 2, 1]]*8, sections=[[0, 8, 2, 0]])
    old = dict(style="trap", bpm=130, shape=shape, entry="cut", hat_pulse=[1, 0, 2])
    new = dict(old, bass_touch=[1, 0])
    assert director_memory.guide(new) == new
    assert director_memory.restore(json.loads(json.dumps(director_memory.export([new])))) == [new]
    rows = [old]
    assert study_book._import(rows, [new]) == 1
    assert study_book._import(rows, [old]) == 0 and rows == [new]
    d = dict(version=1, mode="pulse", bottom=[1, 2, 1])
    director_score.check(d)
    director_score.check(dict(d, bass_touch=[1, 0]))
    for bad in ([1, True], [1], [3, 0], [-1, 0], "00", [1., 0], None, {}):
        assert "bass_touch" not in director_memory.guide(dict(old, bass_touch=bad))
        try:
            director_score.check(dict(d, bass_touch=bad))
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
    try:
        director_score.check(dict(version=1, mode="pulse", bass_touch=[2, 2]))
    except ValueError:
        pass
    else:
        raise AssertionError("missing bottom")


def _plan():
    return dict(idea="trap", style="trap", density="balanced", bpm=130, seed=119,
                rhythm=dict(bass="auto", sub=True), sounds={"bass": "synth:808"},
                director=dict(version=1, staging=True, mode="pulse"), design={})


def test_protect_requests():
    study = dict(music=dict(low=[2, 2, 1]), bass_touch=[2, 2])
    p = _plan()
    director_bottom.plan_line(p, study)
    assert p["director"]["bass_touch"] == [2, 2]
    p["idea"] = "Deep round 808 and short chords"
    director_bottom.plan_line(p, study)
    assert p["director"]["bass_touch"] == [2, 2]
    for idea in ("a long 808", "tight bass", "808 with runs", "static bass", "sliding sub",
                 "short, tight 808", "long deep 808s", "clipped sub", "no 808 slides"):
        p = dict(_plan(), idea=idea)
        director_bottom.plan_line(p, study)
        assert "bass_touch" not in p["director"]
    p = _plan()
    director_bottom.plan_line(p, study)
    director_bottom.plan_line(p, {})
    assert "bass_touch" not in p["director"]
    director_bottom.plan_line(p, dict(study, bass_touch=[False, 1]))
    assert "bass_touch" not in p["director"]
    p["rhythm"]["bass"] = "manual"
    director_bottom.plan_line(p, study)
    assert "bass_touch" not in p["director"]


def _play(pair, profile, *, feet=(0, 4), swing=0, role="Hook", cut=16, i=0, rests=()):
    p = _plan()
    p["director"].update(bass_touch=list(profile), releases=rests)
    bar = SimpleNamespace(role=role, last=False, i=i, cut=cut, root_pc=9, visit=0)
    notes = list(pair)
    touch.play(p, notes, [list(feet)], [(bar, (9,), {"bass", "drums"})],
               [[2, 2, 2, 2, 2, 16]], swing)
    return notes


def test_connected_release():
    pair = [(0, 3, 33, 100, None), (4, 8, 33, 88, None)]
    changed = _play(pair, (2, 1))
    assert 3 < changed[0][1] < 4-.028*130/15 and changed[1] == pair[1]
    assert changed[0][2:] == pair[0][2:]
    assert _play(pair, (1, 1)) == pair
    assert _play(pair, (2, 1), i=3) == pair
    assert _play(pair, (2, 1), role="Intro") == pair
    assert _play(pair, (2, 1), rests=[[0, "bass"]]) == pair
    assert _play(pair, (2, 1), cut=12) == pair
    assert _play(pair, (2, 1), feet=(0,)) == pair
    assert _play([pair[0], (4, 8, 33, 88, 32)], (2, 1))[0] == pair[0]


def test_answer_keeps_its_release():
    pair = [(0, 3.6, 33, 100, None), (4, 8, 33, 88, None)]
    sw = .12
    changed = _play(pair, (1, 0), swing=sw)
    a, b = changed
    assert a[1] < pair[0][1] and b[0] == 3 and b[2:] == pair[1][2:]
    assert abs(drums.apply_swing(b[0], sw)+b[1]-12) < .0001
    assert (drums.apply_swing(b[0], sw)-a[1])*15/130 > .028
    assert _play(pair, (1, 0), feet=(0, 3, 4)) == pair
    assert _play(pair, (0, 0)) == pair
    assert _play(pair, (1, 0), role="Verse") == pair
    fast = [(0, 1.6, 33, 100, None), (2, 10, 33, 88, None)]
    a, b = _play(fast, (1, 0), feet=(0, 2))
    assert a == fast[0] and b[:2] == (3, 9)
    assert _play(pair, (1, 0), swing=sw) == changed
    other = [pair[0], (4, 8, 30, 88, None)]
    assert _play(other, (1, 0)) == other
    tied = [(0, 4.3, 33, 100, None), pair[1]]
    assert _play(tied, (1, 0)) == tied


def test_manual_score_and_legacy_plan():
    p = _plan()
    p.update(root=9, scale="minor", swing=0)
    p["director"].update(bottom=[0, 1, 1])
    bar = SimpleNamespace(role="Hook", last=False, i=0, cut=16, root_pc=9, visit=0, size=4)
    pair = [(0, 3, 33, 100, None), (4, 8, 33, 88, None)]

    def perform():
        notes = list(pair)
        director_bottom.perform(p, notes, [(0, "kick", 99), (4, "kick", 99)],
                                [(bar, {9, 0, 4}, {"bass", "drums"})], [[2]*5+[16]])
        return notes

    assert perform() == pair
    p["director"]["bass_touch"] = [2, 1]
    assert perform() == _play(pair, (2, 1))
    for lane in ("bass", "drums", "chords"):
        p["edited_parts"] = [lane]
        assert perform() == pair
    p.pop("edited_parts")
    p["sounds"]["bass"] = "live:bass"
    assert perform() == pair
