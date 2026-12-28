"""New players, effect routing, take selection and saved-beat compatibility."""
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import drums, engine as E, motion, producer, session


@pytest.mark.parametrize("word,name", [
    ("FM piano", "fmkeys"), ("clavisynth", "clavi"), ("organ", "organ"),
    ("đàn tranh", "dantranh"), ("singing glasses", "glass"), ("ocarina", "ocarina"),
    ("solo violin", "solo"), ("bowed cellos", "cello"), ("clarinet", "clarinet"),
])
def test_new_players_are_addressable_and_playable(word, name):
    p = E.make_plan("4 bar loop with " + word, seed=4, palette="session")
    assert "live:" + name in p["sounds"].values()
    notes = [(0, 65, 94, .35, None), (.5, 62, 72, .35, None)]
    a = session.play(name, notes, 22050, 22050, expressive=True)
    assert np.isfinite(a).all() and np.max(abs(a)) > .001


@pytest.mark.parametrize("mode,role", motion.PART.items())
def test_one_effect_routed_to_one_part(mode, role):
    p = motion.change(E.make_plan("after hours", bpm=120, seed=4, length="loop"), mode)
    x = np.zeros((64000, 2), np.float32)
    for i in (8000, 39000):
        x[i:i+6400] = .33 * np.sin(np.arange(6400)*.18)[:, None]
    original = x.copy()
    y = motion.process(x, 16000, p, role)
    assert np.isfinite(y).all() and np.max(abs(y-x)) > .005
    assert y.dtype == x.dtype and y.shape == x.shape
    np.testing.assert_array_equal(x, original)
    q = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p))))
    np.testing.assert_array_equal(y, motion.process(x, 16000, q, role))
    assert motion.process(x, 16000, q, "drums") is x
    assert motion.process(x, 16000, motion.change(p, "off"), role) is x
    assert motion.process(x, 16000, E.set_texture(p, False), role) is x


def test_selective_invalidation_and_legacy_bypass():
    p = motion.change(E.make_plan("slow burn", length="loop", seed=42), "dub")
    q = motion.change(p, "tape")
    ev, _ = E.arrange(p)
    assert E.arrange(q)[0] == ev
    cache = {part: object() for part in E.PARTS}
    good = E.reusable_units(p, q, ev, ev, [], cache)
    assert set(good) == {"drums", "bass", "counter"}
    assert E.reroll(q, "drums")["effect"] == q["effect"]
    old = dict(p)
    old.pop("effect")
    x = np.zeros((32, 2), np.float32)
    assert motion.process(x, 16000, old, "melody") is x
    with pytest.raises(ValueError):
        motion.change(old, "dub")


def test_different_prints_for_three_takes_across_styles():
    for style in drums.STYLES:
        takes = producer.shortlist(idea="4 bar loop", style=style, seed=18)
        assert len({p["effect"]["mode"] for p in takes}) == 3
        assert len({(p["root"], p["scale"], p["bpm"]) for p in takes}) == 1
