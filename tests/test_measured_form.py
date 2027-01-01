"""Measured phrases must preserve rests, individual cutoffs and played endings."""
import numpy as np

from sib_studio.core.beatgen import director, director_memory as memory
from sib_studio.core.beatgen import director_score as score, reference_shape


def _guide():
    bars = [[7, 7, 7, 7, 0] for _ in range(13)]
    bars[3] = [6, 1, 2, 3, 2]
    bars[4][-1] = bars[8][-1] = 1
    bars[9] = [5, 1, 1, 2, 2]
    bars[11] = [0, 0, 0, 1, 2]
    bars[12] = [6, 0, 0, 3, 2]
    shape = dict(version=1, bars=bars, sections=[[0, 5, 1, 0], [5, 5, 2, 0], [10, 3, 4, 0]])
    return memory.guide(dict(style="trap", bpm=145, shape=shape))


def test_explicit_study_uses_each_bar_once(monkeypatch):
    guide = _guide()
    data = dict(version=1, mode="pulse", form=director._shape(guide))
    p = dict(director=data, style="trap", seed=12, length="auto_song")
    monkeypatch.setattr(director.engine, "sections", lambda plan: score.form(plan, []))
    director._arrange(p, data, {}, guide, pinned=False)
    score.check(data)
    rows = data["parts"]
    assert len(rows) == 13
    assert [i for i, r in enumerate(rows) if r[0] == score.REST] == [3, 9, 11, 12]
    assert [i for i, r in enumerate(rows) if r[-1] < 16] == [4, 8]
    assert rows[3][1] and rows[9][1]
    director._arrange(p, data, {}, guide, pinned=True)
    assert all(r[-1] == 16 for r in data["parts"])


def test_suggestions_do_not_double_a_pause():
    pairs = memory.fingerprint(_guide())
    assert [len(rows) for _, _, rows in pairs] == [3, 3, 2]
    assert pairs[0][2][1][-1] == 0
    assert pairs[1][2][1][-1] == 0
    assert pairs[2][2][-1][-1] == 2


def test_measured_outro_respects_lane_requests_and_layout():
    data = dict(version=1, mode="lift", form=[["Outro", 2, 32]])
    p = dict(director=data)
    plain = {"chords", "melody"}
    assert score.form(p, [])[0][-1] == plain
    data.update(layout=[["Outro", 2]], parts=[[0, 0, 2, 2, 0, 16], [0, 2, 2, 2, 0, 16]])
    assert score.form(p, [])[0][-1] == plain | {"bass"}
    data["parts"][0][0] = score.SOFT
    assert score.form(p, [])[0][-1] == plain | {"drums", "bass"}
    data["layout"] = [["Verse", 2]]
    assert score.form(p, [])[0][-1] == plain


def test_ringing_bass_with_no_drums_preserves_low_weight():
    # Four-bar holds, a foot-only passage, a lone snare dropout, and a
    # high-only phrase are distinct even with identical bass envelopes.
    fps, bpm = 100, 150
    low, mid, high = np.full((3, 32*160+1), 0.001)
    for i in range(32):
        k = i*160
        for s in (0, 40, 80, 120):
            low[k+s:k+s+36] += np.linspace(7., 4., 36)
        if 8 <= i < 12:
            continue
        if 12 <= i < 16:
            mid[k+20:k+26] += 9
            continue
        if i == 18:
            continue
        high[k+20:k+24] += 3
        high[k+60:k+64] += 3
        if 20 <= i < 24:
            continue
        mid[k+80:k+86] += 15
        high[k+80:k+84] += 4
    bars, _ = reference_shape._bars([low, mid, high], fps, bpm, 0, 32, True)
    assert np.all(bars[8:12, 0] >= 5)
    assert np.flatnonzero(bars[:, 4] == 2).tolist() == [8, 9, 10, 11]
