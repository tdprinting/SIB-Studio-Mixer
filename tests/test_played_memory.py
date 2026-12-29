"""Single songs and three-take comparisons should recognise the same hook."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import compare, engine as E, producer, variation
from sib_studio.core.beatgen.brain import BeatBrain


@pytest.mark.parametrize("idea,seed", [
    ("late night rap beat", 5032),
    ("dark trap instrumental", 5033),
    ("dark melodic trap with piano", 5034),
    ("west coast hip hop", 5035),
    ("dark drill beat", 5033),
    ("pop song", 5032),
])
def test_single_song_memory_hears_the_actual_hook(tmp_path, idea, seed):
    p = E.make_plan(idea, seed=seed, beat_vocals=False, flow="auto",
                    length="auto_song", environment="off")
    assert p["design"]["studio_pocket"] == 1 and not p.get("take")
    before = deepcopy(p)
    signature = variation.signature(p)
    start = compare.passages(p)["Hook"][0]
    events, _ = E.arrange(p)
    lead = [(round(t-start), m) for t, _, m, _ in events["melody"] if start <= t < start+32]
    feet = [t-start for t, voice, _ in events["drums"] if voice == "kick" and start <= t < start+32]
    assert lead
    assert signature["kick"] == feet
    assert signature["onsets"] == [t for t, _ in lead]
    assert signature["contour"] == [m-lead[0][1] for _, m in lead]
    memory = BeatBrain(str(tmp_path / "memory.json"))
    memory.remember_song(p)
    assert memory.recent_songs(p["style"]) == [signature]
    assert p == before


def test_single_song_keeps_legacy_fingerprints_and_reuses_a_supplied_performance(monkeypatch):
    p = E.make_plan("late night rap beat", seed=5032, beat_vocals=False,
                    flow="auto", length="auto_song", environment="off")
    actual = variation.signature(p)
    preview = producer._preview(p, ranking=True)[0]
    old = deepcopy(p)
    old["design"].pop("studio_pocket")

    def fail(*args, **kwargs):
        pytest.fail("A supplied hook or legacy fingerprint should not need another preview.")

    monkeypatch.setattr(producer, "_preview", fail)
    assert actual == variation.signature(p, played=preview)
    assert variation.signature(old)["onsets"] == [round(t) for t, *_ in old["melody"] if t < 32]
    assert not variation.remembers_comparison(dict(p, custom_sections=E.serialize_sections(p)))
