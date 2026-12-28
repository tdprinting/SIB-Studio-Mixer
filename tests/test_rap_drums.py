"""The rap grooves heard in playback must survive the editor, swing and MIDI."""
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import drums, engine as E, theory


STYLES = {"bay": "westcoast", "bars": "trap", "orbit": "melodic_trap", "soul": "boombap"}


def _plan(lane, seed=23, **kwargs):
    plan = E.make_plan(style=STYLES[lane], seed=seed, **kwargs)
    return dict(plan, rap={"lane": lane, "version": 1, "seed": seed})


def _bars(events, index, voice):
    return [round(s % 16, 4) for s, v, _ in events["drums"]
            if v == voice and int(s // 16) == index]


@pytest.mark.parametrize("lane", STYLES)
def test_hook_identity_replies_and_breaks(lane):
    parts = ["drums", "bass"]
    sections = [[role, 8, 1 if role == "Hook" else .76, parts]
                for role in ("Hook", "Verse", "Hook", "Verse", "Hook")]
    p = _plan(lane, custom_sections=sections, swing=.3)
    score, _ = E.arrange(p)
    kicks = [_bars(score, i, "kick") for i in range(40)]
    assert kicks[0][:2] == kicks[2][:2] and kicks[0] != kicks[1]
    assert kicks[0] != kicks[32] and kicks[8] != kicks[24]
    for a, b in ((0, 32), (8, 24)):
        def phrase(i):
            return [(s - i * 16, m) for s, _, m, *_ in score["bass"]
                    if i <= s // 16 < i + 8]
        assert phrase(a) != phrase(b)
    for i in (0, 16, 32):
        assert _bars(score, i, "crash") == [0]
    beat = "clap" if lane in ("bay", "orbit") else "snare"
    main = [round(t % 16) for t, name, v in score["drums"] if name == beat and t < 16 and v >= 85]
    assert main == ([8] if lane in ("bars", "orbit") else [4, 12])
    if lane == "orbit":
        assert [round(s) for s in _bars(score, 24, "snare")] == [4, 12]
        assert [round(s) for s in _bars(score, 28, "clap")] == [8]
        assert score["bass"][0][1] > 13
    if lane == "bay":
        assert max(d for t, d, *_ in score["bass"]) < 4.5
    if lane == "soul":
        assert any(0.08 < t % 2 < .23 for t in _bars(score, 0, "hat"))
        assert any(v < 60 for _, voice, v in score["drums"] if voice == "snare")
    stop = 12 if lane == "bars" else 16
    rest = 8 if lane in ("bars", "soul") else 4
    assert not any(stop*16-rest <= t < stop*16 for t, *_ in score["drums"] + score["bass"])
    assert all(t+d <= stop*16-rest for t, d, *_ in score["bass"] if t < stop*16)


@pytest.mark.parametrize("lane", STYLES)
def test_extreme_swing_and_rhythm_controls(lane):
    p = _plan(lane, swing=.45, humanize=1, length="loop8", glide=1,
              sounds={"bass": "synth:808"})
    modes = {mode: E.arrange(E.set_rhythm(p, "bass", mode))[0]
             for mode in ("space", "auto", "bounce", "lock")}
    kicks = [t for t, v, _ in modes["lock"]["drums"] if v == "kick"]
    assert [t for t, *_ in modes["lock"]["bass"]] == kicks
    assert len(modes["space"]["bass"]) < len(modes["auto"]["bass"]) < len(kicks)
    assert sum(d for s, d, *_ in modes["space"]["bass"]) > sum(
        d for s, d, *_ in modes["bounce"]["bass"])
    scale = set(theory.scale_notes(p["root"], p["scale"]))
    for score in modes.values():
        assert score["drums"] == modes["lock"]["drums"]
        assert all(0 <= s < 128 and 0 < v <= 127 for s, _, v in score["drums"])
        assert len({(round(t, 3), "hat" if v == "openhat" else v) for t, v, _ in score["drums"]}) == len(score["drums"])
        for s, d, note, v, glide in score["bass"]:
            assert s in kicks and 0 < v <= 127 and d > 0
            assert note % 12 in scale and 29 <= note <= 52
            assert glide is None or glide % 12 in scale and 0 < abs(glide - note) <= 12
            assert drums.apply_swing(s, .45) + d < (s // 16 + 1) * 16
        for (s, d, *_), (t, *_) in pairwise(score["bass"]):
            assert drums.apply_swing(s, .45) + d < drums.apply_swing(t, .45)
    fills = [E.arrange(E.set_rhythm(p, "fills", m))[0]["drums"]
             for m in ("off", "less", "auto", "more")]
    assert len({tuple((s, v) for s, v, _ in hits) for hits in fills}) == 4


@pytest.mark.parametrize("lane", STYLES)
def test_seeds_manual_edits_and_recall(lane):
    p = _plan(lane, length="loop", humanize=0)
    score, _ = E.arrange(p)
    assert E.pattern_for_editing(p)["bass"] == score["bass"]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == score
    bass = E.arrange(dict(p, rhythm=dict(p["rhythm"], bass_seed=42)))[0]
    kit = E.arrange(dict(p, rhythm=dict(p["rhythm"], seed=42)))[0]
    assert score["drums"] == bass["drums"] and score["bass"] != bass["bass"]
    assert score["drums"] != kit["drums"]
    custom = dict(p, edited_parts=["bass"], bass=[(3, 2, 33, 94, None)])
    assert E.arrange(custom)[0]["bass"] == custom["bass"]
    rest = E.apply_drum_grid_bars(p, drums.events_to_grid_bars([], 4))
    assert not E.arrange(rest)[0]["drums"] and not E.arrange(rest)[0]["bass"]
    legacy = dict(p, reference={"bpm": 110})
    assert E.arrange(legacy) == E.arrange(dict(legacy, rap=None))
