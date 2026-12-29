"""A repeatable drum phrase with independent feet, hand and timing controls."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import arrangement, compare, drumcraft, drums, engine as E, variation


def _song(idea="atmospheric trap beat", feel="float", seed=8535):
    p = E.make_plan(idea, seed=seed, flow=feel, beat_vocals=False,
                    length="auto_song", swing=.45, humanize=1.)
    assert p["design"]["studio_pocket"] == 1
    return p


def _bar(i=1, role="Verse", **options):
    return arrangement.Bar(role, options.get("visit", 0), i, 8, False, False, .8, options.get("cut", 16))


def test_half_time_response_moves_between_hands_and_keeps_the_anchor():
    p = _song(seed=3200)
    kit = [(0, "kick", 111), (7, "snare", 40), (8.06, "clap", 102), (10, "hat", 63)]
    cells = [drumcraft.backbeat_phrase(p, _bar(i), kit, 16) for i in range(8)]
    assert [hits[2][1] for hits in cells].count("snare") == 1
    assert all(hits[2][0] == 8.06 and hits[:2]+hits[3:] == kit[:2]+kit[3:] for hits in cells)
    velocity = [hits[2][2] for hits in cells]
    assert min(velocity) < 80 and max(velocity) > 102
    assert velocity[:4].index(min(velocity)) != velocity[4:].index(min(velocity))
    assert kit[2] == (8.06, "clap", 102)
    assert cells == [drumcraft.backbeat_phrase(p, _bar(i), kit, 16) for i in range(8)]
    # Swaps in the foot pattern must not decide what either hand does.
    q = dict(p, design=dict(p["design"], rap_pocket=0))
    assert cells == [drumcraft.backbeat_phrase(q, _bar(i), kit, 16) for i in range(8)]


def test_written_double_time_ghost_and_layered_strokes_keep_their_identity():
    p = _song(seed=3200)
    single = [(8, "clap", 112)]
    for kit in ([(4, "snare", 97), (12, "snare", 111)], [(8, "snare", 52)],
                [(8, "clap", 90), (8, "snare", 105)], [(8, "rim", 94)]):
        assert drumcraft.backbeat_phrase(p, _bar(), kit, 16) is kit
    for q in (dict(p, edited_parts=["drums"]), dict(p, reference={"bpm": 90}),
              dict(p, design=dict(p["design"], studio_pocket=0)),
              dict(p, rhythm=dict(p["rhythm"], soft_snare=True)),
              dict(p, sketch={"follow": True}), E.production_mix.change(p, False)):
        assert drumcraft.backbeat_phrase(q, _bar(), single, 16) is single
    assert drumcraft.backbeat_phrase(p, _bar(), single, 12) is single
    assert drumcraft.backbeat_phrase(p, _bar(role="Intro"), single, 16) is single


def test_new_drummer_keeps_earlier_scores_manual_parts_and_requested_rests():
    p = _song()
    kit = [(0, "kick", 111), (0, "hat", 85), (6, "hat", 57), (8, "clap", 110), (12, "hat", 79)]
    old = deepcopy(p)
    old["design"].pop("studio_pocket")
    for q in (old, E.production_mix.change(p, False), dict(p, reference={"bpm": 91}),
              dict(p, sketch={"follow": True}), dict(p, instrument_clip={"bars": 4}),
              dict(p, custom_sections=E.serialize_sections(p)),
              dict(p, sounds=dict(p["sounds"], drums="kit:ref")),
              dict(p, design=dict(p["design"], omit_hits=["kick"])),
              *(dict(p, edited_parts=[part]) for part in ("drums", "bass")),
              *(dict(p, density=d) for d in ("original", "open", "full")),
              *(dict(p, take=t) for t in ("Space", "Bounce")),
              *(E.set_rhythm(p, "fills", f) for f in ("off", "less", "more"))):
        for i in (1, 2, 5, 6):
            assert drumcraft.shape(q, _bar(i), kit, 16, "Hook") is kit
            assert drumcraft.hands(q, _bar(i), kit, ()) is kit
    for bar in (_bar(cut=8), _bar(role="Intro"), _bar(role="Bridge")):
        assert drumcraft.shape(p, bar, kit, 16, "Hook") is kit
        assert drumcraft.hands(p, bar, kit, ()) is kit
    assert drumcraft.shape(p, _bar(), kit, 10, "Hook") is kit
    assert drumcraft.hands(p, _bar(), kit, [(0, 16)]) is kit


@pytest.mark.parametrize("idea,feel", [
    ("hard trap instrumental", "push"), ("atmospheric trap beat", "float"),
    ("hazy trap instrumental", "late"), ("soul rap", "swing"), ("west coast hip hop", "swing"),
])
def test_shaped_feet_arrive_with_the_bass_and_survive_reload(idea, feel):
    p = _song(idea, feel)
    p = E.set_rhythm(p, "bass", "lock")
    before = deepcopy(p)
    events = E.arrange(p)[0]
    assert p == before
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == events
    kit = events["drums"]
    swing = drums.swing_for(p)
    feet = [t for t, name, _ in kit if name == "kick"]
    hats = [t for t, name, _ in drums.swing_hits(kit, swing) if name in ("hat", "openhat")]
    assert all(b - a >= 1.75 for a, b in pairwise(feet))
    assert all((b - a) * 15 / p["bpm"] >= .030 for a, b in pairwise(sorted(hats)))
    start = 0
    heard = compare.passages(p)["Hook"][0]
    assert variation.signature(p)["kick"] == [t-heard for t in feet if heard <= t < heard+32]
    for role, count, _, parts in E.sections(p):
        end = start + count*16
        if role in ("Verse", "Hook") and {"drums", "bass"} <= parts:
            kicks = [t for t in feet if start <= t < end]
            assert [t for t, *_ in events["bass"] if start <= t < end] == kicks
        start = end


def test_verse_answers_have_a_signature_and_the_backbeat_never_moves():
    kit = [(0, "kick", 116), (0, "hat", 85), (4, "hat", 66),
           (8.06, "snare", 98), (12, "hat", 72)]
    p = _song()
    replies = set()
    for seed in range(64):
        q = dict(p, rhythm=dict(p["rhythm"], seed=seed))
        first = drumcraft.shape(q, _bar(), kit, 16, "Hook")
        assert first == drumcraft.shape(q, _bar(), kit, 16, "Hook")
        assert first == drumcraft.shape(q, _bar(), kit, 16, "Bridge")
        assert drumcraft.shape(q, _bar(role="Hook"), kit, 16, "Verse") == kit
        assert [hit for hit in first if hit[1] != "kick"] == kit[1:]
        replies.add(tuple(t for t, name, _ in first if name == "kick"))
    assert len(replies) >= 5
    assert (0,) in replies
