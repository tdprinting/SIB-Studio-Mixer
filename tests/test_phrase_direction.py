"""The returning instrumental hook should be recognizable without looping."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import arrangement, drums, engine as E, phrase_direction


def _plan(idea="hard trap", mode="push", seed=735):
    return E.make_plan(idea, seed=seed, length="auto_song", beat_vocals=False, flow=mode,
                       humanize=0., swing=.42, environment="off")


def _local(notes, bar):
    return [(t % 16, d, m, v) for t, d, m, v in notes if int(t // 16) == bar]


def _without_player(monkeypatch, p):
    # Compare only this part of the shared arrangement. Other players can
    # legitimately change under the same saved version flag.
    with monkeypatch.context() as ctx:
        ctx.setattr(phrase_direction, "arrange", lambda *_: None)
        return E.arrange(p)[0]


@pytest.mark.parametrize("idea,mode", [
    ("hard trap", "push"), ("dark atmospheric melodic trap", "late"),
    ("old school boom bap instrumental", "swing"), ("west coast rap", "float"),
])
def test_played_hook_breathes_without_changing_the_tune(idea, mode, monkeypatch):
    p = _plan(idea, mode)
    saved = deepcopy(p)
    before = _without_player(monkeypatch, p)
    after, _ = E.arrange(p)
    assert p == saved and p["design"]["studio_pocket"] == 1
    assert after["melody"] != before["melody"]
    assert after["drums"] == before["drums"] and after["bass"] == before["bass"]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == after
    offset = 0
    for role, size, _, _ in E.sections(p):
        for i in range(size):
            a = _local(before["melody"], offset+i)
            b = _local(after["melody"], offset+i)
            if role != "Hook" or i % 4 != 1:
                assert a == b
            else:
                assert len(b) <= len(a)
                assert [n[2] for n in b] == [n[2] for n in a][-len(b):]
                if b:
                    assert b[0][0] >= a[0][0]
                    assert b[-1][0]+b[-1][1] <= a[-1][0]+a[-1][1]+.001
        offset += size
    swing = drums.swing_for(p)
    for a, b in pairwise(after["melody"]):
        assert drums.apply_swing(a[0], swing)+a[1] <= drums.apply_swing(b[0], swing)+.001


def test_accent_spacing_survives_a_new_chord_and_the_inner_return_opens_up():
    call = [(0, 2, 65, 85), (3, 1.6, 65, 79), (6, 2, 67, 83)]
    reply = [(0, 2, 64, 83), (6, 4, 67, 81)]

    def play(visit, counter=(), backing=()):
        bar = arrangement.Bar("Hook", visit, 1, 8, visit == 2, False, 1., 16)
        return phrase_direction._answer(reply, call, bar, {0, 4, 7}, counter, backing, "push", 4, .2)

    answer = play(0)
    assert [t for t, *_ in answer] == [0, 3]
    assert len(play(1)) == 1
    assert len(play(2)) == 2
    assert play(0, counter=[(4, 1., 71, 70)]) == reply
    assert play(0, backing=[(3, 1., 66, 70)]) == reply


def test_prefix_preview_matches_the_first_completed_answer_and_midi_round_trip(tmp_path):
    p = _plan()
    sections = E.sections(p)
    first = next(i for i, sec in enumerate(sections) if sec[0] == "Hook")
    start = sum(n for _, n, *_ in sections[:first])
    preview, _ = arrangement.score(p, sections, through_bar=start+2)
    full, _ = E.arrange(p)
    assert _local(preview["melody"], start+1) == _local(full["melody"], start+1)
    restored = E.deserialize_plan(E.serializable_plan(p))
    E.write_midi(p, tmp_path/"take.mid")
    E.write_midi(restored, tmp_path/"restored.mid")
    assert (tmp_path/"take.mid").read_bytes() == (tmp_path/"restored.mid").read_bytes()


def test_saved_takes_edits_singers_and_guides_own_their_phrasing(monkeypatch):
    p = _plan()
    old = dict(p, design={k: v for k, v in p["design"].items() if k != "studio_pocket"})
    for q in (old, dict(p, fixed_harmony=True), dict(p, take="Space"),
              dict(p, design=dict(p["design"], open_hook=1)),
              *(dict(p, edited_parts=[k]) for k in ("melody", "chords", "counter")),
              E.make_plan("trap beat with sung answers", beat_vocals=True, flow="late", seed=731),
              E.make_plan("hard trap beat switch", flow="push", seed=735)):
        assert E.arrange(q)[0] == _without_player(monkeypatch, q)
