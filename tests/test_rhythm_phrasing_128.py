"""Musical regressions on the events actually played by the drum and bass renderers."""
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import engine as E, flow, production_mix, variation


def make(key, seed):
    return E.make_plan(style="melodic_trap", flow=key, seed=seed, bpm=140,
                       root=8, scale="minor", density="balanced", swing=.10,
                       length="loop8", idea="dark trap with a sung refrain")


def kicks(score):
    return [t for t, name, _ in score["drums"] if name == "kick"]


def test_the_four_feels_have_audibly_different_replies():
    early, late, short, long = 0, 0, 0, 0
    for seed in range(16):
        for key in flow.MODES:
            p = make(key, seed)
            assert production_mix.phrasing(p)
            score = E.arrange(p)[0]
            k = kicks(score)
            assert all(t-s >= 1.75 for s,t in pairwise(k))
            assert all(t in k and d > 0 for t,d,*_ in score["bass"])
            assert variation.signature(p)["kick"] == [t for t in k if t < 32]
            reply = [t-16 for t in k if 16 <= t < 32]
            if key == "float":
                assert reply == [0]
                long += any(t == 16 and d > 12 for t,d,*_ in score["bass"])
            if key == "late":
                assert 2 <= reply[0] <= 6
            if key == "swing":
                assert reply[-1] in (11, 13)
                short += any(16 < t < 32 and d < 3 for t,d,*_ in score["bass"])
            if key == "push":
                third = [t-32 for t in k if 32 <= t < 48]
                if len(third) == 3:
                    early += third[-1] < 8
                    late += third[1] > 8
                    notes = [m for t,_,m,*_ in score["bass"] if 32 <= t < 48]
                    assert notes[-2] == notes[-1]
    assert min(early, late) >= 2 and min(long, short) >= 12


@pytest.mark.parametrize("key", flow.MODES)
def test_older_takes_and_user_controls_keep_their_parts(key, tmp_path):
    p = make(key, 510)
    old = dict(p, design=dict(p["design"]))
    del old["design"]["rhythm_phrasing"]
    assert not production_mix.phrasing(old)
    assert E.arrange(production_mix.change(old, False)) == E.arrange(production_mix.change(p, False))
    for settings in (dict(density="full"), dict(take="Bounce"), dict(edited_parts=["bass"]),
                     dict(edited_parts=["drums"]), dict(rhythm=dict(p["rhythm"], fills="more"))):
        assert E.arrange(dict(p, **settings)) == E.arrange(dict(old, **settings))
    for plan in (p, old):
        path = tmp_path / "phrase.sibbeat.json"
        E.save_plan_json(plan, path)
        saved = E.load_plan_json(path)
        assert E.arrange(saved) == E.arrange(plan)
        assert production_mix.phrasing(E.reroll(saved, "drums")) == production_mix.phrasing(plan)
