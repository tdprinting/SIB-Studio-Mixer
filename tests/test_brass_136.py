"""A brass request shapes the existing horn player and no other track."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import arrangement, director_brass as brass, drums


def band():
    public = {name: [0.]*16 for name in ("kick", "snare", "clap", "hat")}
    for t in (0, 6, 14):
        public["kick"][t] = .74
    public["snare"][8] = .90
    public["hat"] = [.33, 0]*8
    p = dict(idea="Syncopated short brass stabs, open trumpet lead and short keys",
             style="trap", seed=7103, bpm=138, swing=0., density="balanced",
             sounds=dict(melody="live:brass", counter="live:sax", chords="live:stage73"),
             director=dict(version=1, signature="brass", mode="lift", half=True, groove=public))
    events = dict(melody=[], chords=[], drums=[], counter=[], bass=[])
    rows, chart = [], []
    for i in range(8):
        t = i*16
        chart.append((arrangement.Bar("Hook", 0, i, 8, False, False, 1., 16, absolute=i),
                      {0, 3, 7, 10}, set(events)))
        rows.append([3, 3, 2, 2, 2, 16])
        events["drums"] += [(t+s, "kick", 93) for s in (0, 6, 14)]
        events["drums"].append((t+8, "snare", 91))
        events["chords"].append((t, 3., 55, 65))
        events["bass"].append((t, 7., 36, 95, None))
        if i%4 == 3:
            events["counter"].append((t+2, 5., 67, 81))
        elif i%2:
            events["melody"].append((t, 6., 67, 81))
        else:
            events["melody"] += [(t, 1.8, 72, 89), (t+2, 3.8, 70, 79), (t+6, 4.1, 67, 77)]
    return p, events, chart, rows


def test_horn_request_needs_both_a_patch_and_a_positive_request():
    p, *_ = band()
    assert brass.requested(p)
    for idea in ("Trumpet lead and short piano chords", "Sustained horns", "No stabs, brass lead",
                 "No short brass stabs", "Syncopated drums with trumpet", "Keep the melody, brass hits"):
        assert not brass.requested(dict(p, idea=idea))
    for name in ("live:horn", "live:brass", "live:trumpet", "sf:0:61", "synth:velvet"):
        assert brass.requested(dict(p, style="drill", sounds={"melody": name}, idea="horn stabs"))
    assert not brass.requested(dict(p, sounds={"melody": "live:strings"}))
    assert not brass.requested(dict(p, style="country"))


def test_same_two_bar_call_leaves_space_for_the_answer():
    p, out, chart, rows = band()
    old = deepcopy(out)
    again = deepcopy(out)
    brass.apply(p, out, chart, rows)
    brass.apply(p, again, chart, rows)
    assert out == again
    assert all(out[k] == old[k] for k in old if k != "melody")
    notes = out["melody"]
    assert 3*len(old["melody"]) <= len(notes) <= 6*7
    assert all(int(t//16)%4 != 3 and 0 < d <= 1.4 and 53 <= m <= 77 and 1 <= v <= 119
               for t, d, m, v in notes)
    first = [t for t, *_ in notes if t < 16]
    assert first == [t-32 for t, *_ in notes if 32 <= t < 48]
    assert {0, 6, 14} <= set(first) and 8 not in first
    assert len({v for _, _, _, v in notes}) >= 4


@pytest.mark.parametrize("bpm", [52, 91, 138, 188, 220])
def test_counted_call_cutoff_and_swing(bpm):
    p, out, chart, rows = band()
    p.update(swing=.38, bpm=bpm, rhythm=dict(groove_version=2))
    p["director"]["opening"] = 4
    old = [n for n in out["melody"] if n[0] < 32]
    rows[2][-1] = 9
    out["counter"].append((16*4+10, 5, 79, 72))
    brass.apply(p, out, chart, rows)
    heard = [n for n in out["melody"] if n[0] < 32]
    assert [(t, m) for t, _, m, _ in heard] == [(t, m) for t, _, m, _ in old]
    swing = drums.swing_for(p)
    for t, d, m, v in out["melody"]:
        assert max(t, drums.apply_swing(t, swing))+d <= 16*int(t//16)+rows[int(t//16)][-1]
        assert not 74 <= t < 79


def test_inactive_or_protected_performances_are_exact():
    p, out, chart, rows = band()
    for change in (dict(director={}), dict(director=dict(version=1)),
                   dict(director={**p["director"], "mode": "classic"}),
                   dict(reference=True), dict(custom_sections=True), dict(sketch=True),
                   dict(instrument_clip=True), dict(vocal_hook=True), dict(songbook=True),
                   dict(edited_parts=["melody"]), dict(density="original"),
                   dict(design={"player_edits": {"Hook/0": [["melody"], []]}}),
                   dict(sounds={"melody": "live:sax"})):
        score = deepcopy(out)
        brass.apply({**p, **change}, score, chart, rows)
        assert score == out
    rows[0][3] = 0
    chart[1][2].remove("melody")
    original = deepcopy(out)
    brass.apply(p, out, chart, rows)
    assert [n for n in out["melody"] if n[0] < 32] == [n for n in original["melody"] if n[0] < 32]


def test_horn_chords_stay_in_their_lane_and_keep_voicings():
    p, out, chart, rows = band()
    p["sounds"].update(chords="live:horn", melody="live:piano")
    before = deepcopy(out)
    brass.apply({**p, "design": {"manual_comp": True}}, out, chart, rows)
    assert out == before
    brass.apply(p, out, chart, rows)
    assert out["melody"] == before["melody"]
    assert [(n[0], n[2]) for n in out["chords"]] == [(n[0], n[2]) for n in before["chords"]]
    assert out["chords"] != before["chords"]
