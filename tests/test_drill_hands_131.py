"""Leave a clear beat three with a shorter answer across a pair of bars."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import arrangement, engine as E, production_mix, rhythm, session


def song(seed=8392, **options):
    return E.make_plan("UK drill with hard sliding subs, icy piano and a dark string line",
                       style="drill", length="auto_song", bpm=142, seed=seed, root=6, scale="minor",
                       beat_vocals=False, environment="off", **options)


def legacy(p):
    return dict(p, design={k: v for k, v in p["design"].items() if k != "drill_hands"})


@pytest.mark.parametrize("role", ["Verse", "Hook", "Loop"])
def test_hands_retain_anchor_subdivisions_and_only_one_reply(role):
    p = song()
    hits = [(0, "kick", 119), (6, "hat", 84), (8.03, "snare", 112), (10, "kick", 108),
            (11, "hat", 94), (12, "snare", 109), (13, "snare", 68), (13.75, "snare", 78),
            (14, "snare", 112), (14.5, "snare", 95), (15.25, "snare", 104)]
    roll = [(3+k*2/3, "hat", 61+k*10) for k in range(3)]
    current = deepcopy(hits)
    answers = []
    for i in range(2):
        bar = arrangement.Bar(role, 0, i, 4, False, False, 1., 16)
        result = rhythm._drill_hands(p, bar, hits+roll, 16)
        assert all(h in result for h in roll + [hits[j] for j in (0, 2, 3)])
        answers.extend(h for h in result if h[1] == "snare" and h[0] > 10)
    assert len(answers) == 1
    assert answers[0][0] in (12, 14)
    assert 60 <= answers[0][2] <= (69 if role == "Verse" else 85)
    assert current == hits


@pytest.mark.parametrize("seed", [8391, 8392, 8394])
def test_short_drill_response_keeps_the_low_end_and_midi_clock(seed, tmp_path):
    p = song(seed)
    previous = legacy(p)
    before, after = (E.arrange(t)[0] for t in (previous, p))
    assert E.score_changes(before, after) == {"drums"}
    assert [h for h in before["drums"] if h[1] == "kick"] == [h for h in after["drums"] if h[1] == "kick"]
    assert any(n[4] is not None for n in after["bass"])
    old, new = [[h for h in row["drums"] if h[1] in rhythm.BACK and abs(h[0] % 16-8) < .16]
                for row in (before, after)]
    assert old == new and len(new) >= 20
    assert production_mix.balance_hats(p) and not production_mix.balance_hats(previous)
    recalled = E.deserialize_plan(E.serializable_plan(p))
    assert E.arrange(recalled)[0] == after
    E.write_midi(p, tmp_path/"written.mid")
    E.write_midi(recalled, tmp_path/"recalled.mid")
    assert (tmp_path/"written.mid").read_bytes() == (tmp_path/"recalled.mid").read_bytes()


def test_fixed_patterns_and_fill_requests_own_their_hits():
    p = song()
    step = E.pattern_for_editing(p)["drum_grid_bars"]
    for bar in step:
        for i in (8, 12, 14):
            bar["snare"][i].update(on=True, vel=114, div=1)
    edited = E.apply_drum_grid_bars(p, step, hooks_only=False)
    assert E.arrange(edited) == E.arrange(legacy(edited))
    full = dict(p, rhythm=dict(p["rhythm"], fills="more"))
    assert E.arrange(full) == E.arrange(legacy(full))
    for opts in (dict(density="original"), dict(density="full"), dict(flow="classic"),
                 dict(reference={"kit":True,"bpm":142})):
        assert not song(**opts)["design"].get("drill_hands")


def test_drill_kit_choices_leave_a_pinned_kit_alone():
    assert set(session.kit_choices("drill", None)) == {"drill","nightwire","dustcut","wideclap"}
    for k in session.kit_choices("drill", None):
        assert song(sounds={"drums":"kit:"+k})["sounds"]["drums"] == "kit:"+k
    assert song(palette="acoustic")["sounds"]["drums"] == "kit:drill"
