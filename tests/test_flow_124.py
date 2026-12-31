"""The singer, drummer and bassist must be playing the same saved song."""
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import (engine as E, flow, producer, refrain, singing,
                                     variation, sketching)


def take(key, seed=277, **options):
    preset = next(p for p in E.BEAT_PRESETS if p.get("flow") == key)
    args = {k: preset[k] for k in ("idea", "flow", "style", "bpm", "mood", "chord_rhythm")}
    args.update(seed=seed, length="loop8", scale="minor", root=5)
    return E.make_plan(**dict(args, **options))


@pytest.mark.parametrize("key", flow.MODES)
def test_eight_bar_phrase_has_a_shared_accent_and_develops(key):
    openings, drum_parts = set(), set()
    for seed in range(16):
        p = take(key, seed)
        assert flow.mode(p) == key
        assert len(p["progression"]) == 8
        singer = p["counter"]
        assert all(0 < d <= 16 - t % 16 for t,d,*_ in singer)
        assert all(a[0]+a[1] <= b[0]+1e-5 for a,b in pairwise(singer))
        opening = tuple(t for t,*_ in singer if t < 32)
        openings.add(opening)
        assert opening != tuple(t-64 for t,*_ in singer if 64 <= t < 96)
        ev, bars = E.arrange(E.set_rhythm(p, "bass", "lock"))
        kicks = [t for t,v,_ in ev["drums"] if v == "kick"]
        assert [n[0] for n in ev["bass"]] == kicks
        assert all(b-a >= 1.75 for a,b in pairwise(kicks))
        assert kicks[1] in opening and kicks[1] in [t for t,*_ in p["melody"]]
        assert variation.signature(p)["kick"] == [t for t in kicks if t < 32]
        drum_parts.add(tuple(kicks))
    assert len(openings) >= 7 and len(drum_parts) >= 7


def test_auto_search_and_explicit_flow():
    for requested in ("auto", "push"):
        takes = producer.shortlist(idea="full dark trap with a sung refrain", style="trap", beat_vocals=True,
                                   flow=requested, seed=431)
        kinds = {flow.mode(p) for p in takes}
        assert len(kinds) == 3 if requested == "auto" else kinds == {"push"}
        assert len({tuple(n[0] for n in p["counter"]) for p in takes}) == 3


@pytest.mark.parametrize("key", flow.MODES)
def test_instrument_returns_in_spaces_within_the_first_verse(key):
    p = take(key, length="auto_song")
    ev, _ = E.arrange(p)
    bar = 0
    for role, size, _, _ in E.sections(p):
        if role == "Verse":
            entrances = {int(t//16)-bar for t,*_ in ev["melody"] if bar <= t//16 < bar+size}
            assert 0 < len(entrances) < size
            assert any(i < 8 for i in entrances) and any(i >= 8 for i in entrances)
            break
        bar += size
    else:
        pytest.fail("missing verse")


def test_sources_overrides_and_legacy_plans():
    assert flow.mode(take("push", flow="classic")) is None
    assert flow.mode(take("push", direction="switch")) is None
    assert flow.mode(take("float", reference={"bpm": 138})) is None
    sketch = sketching.Sketch(122, melody=((0, 3, 65, 82), (4, 3, 68, 82)), phrase_bars=1)
    assert flow.mode(take("float", sketch=sketch)) is None
    p = take("late", progression=[0, 4, 5, 3], swing=.22, chord_qualities=["triad"]*4)
    assert p["progression"] == [0, 4, 5, 3] and p["swing"] == .22
    assert p["chord_qualities"] == ["triad"]*4
    q = dict(p, edited_parts=["drums", "counter"], drum_events=[(2, "rim", 109)],
             counter=[(6, 3, 65, 82)])
    ev, _ = E.arrange(q)
    assert ev["drums"] == [(2, "rim", 109)] and ev["counter"] == [(6, 3, 65, 82)]
    assert flow.mode(E.reroll(p, "drums")) == "late"
    assert E.reroll(p, "bass")["counter"] == p["counter"]


@pytest.mark.parametrize("key", flow.MODES)
def test_vocal_sends_are_in_their_own_layer_and_recall(tmp_path, key):
    p = take(key, length="auto_song")
    f = tmp_path/"take.sibbeat.json"
    E.save_plan_json(p, f)
    assert E.arrange(E.load_plan_json(f)) == E.arrange(p)
    q = dict(p, custom_sections=[["Hook", 8, 1., E.PARTS]])
    ev, bars = E.arrange(q)
    notes = singing.perform(q, ev["counter"])[0]
    step = 15/q["bpm"]
    args = (notes, step, step*16*bars, 12000)
    y = singing.render(q, *args)
    layers = {name: singing.render(q, *args, only=name) for name in refrain.available(q)}
    assert np.isfinite(y).all() and np.std(layers["lead"]) > .001
    np.testing.assert_allclose(y, sum(layers.values()), atol=2e-7)
    muted = singing.render(refrain.toggle(q, "lead", False), *args)
    np.testing.assert_allclose(muted, y-layers["lead"], atol=2e-7)
