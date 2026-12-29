"""An instrumental response stays playable without changing the written line."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import drums, engine as E, guitar, registers, songcraft, theory


def take(title, seed, root, scale):
    preset = next(p for p in E.BEAT_PRESETS if p["name"].endswith(title))
    args = {k: preset[k] for k in ("idea", "style", "mood", "bpm", "flow", "chord_rhythm") if k in preset}
    p = E.make_plan(**args, humanize=preset["humanize"]/100., swing=preset["swing"]/100.,
                    seed=seed, root=root, scale=scale)
    return songcraft.change(p, "hook_harmony", False)


@pytest.mark.parametrize("name,seed,root,mode,low,high", [
    ("Night glass", 21142, 1, "minor", 48, 68),
    ("High tide", 21144, 1, "minor", 48, 68),
    ("Blacktop", 21141, 2, "minor", 70, 89),
    ("Freight yard", 21141, 0, "major", 54, 75),
])
def test_placed_answers_preserve_every_attack_pitch_class_and_octave_control(name, seed, root, mode, low, high):
    p = take(name, seed, root, mode)
    # Exercise the original out-of-range replies here. A developed bridge
    # writes its own notes in the instrument's range after octave placement.
    if songcraft.available(p, "bridge_theme"):
        p = songcraft.change(p, "bridge_theme", False)
    snapshot = deepcopy(p)
    old = dict(p, design={k:v for k,v in p["design"].items() if k != "reply_register"})
    before, after = (E.arrange(q)[0] for q in (old,p))
    assert p == snapshot and E.score_changes(before,after) <= {"chords","counter"}
    assert any(not low <= m <= high for t,d,m,v in before["counter"])
    assert all(low <= m <= high for t,d,m,v in after["counter"])
    def attacks(line):
        return [(t, m%12, v) for t,d,m,v in line]
    assert attacks(before["counter"]) == attacks(after["counter"])
    sw = drums.swing_for(p)
    for (a,d,m,_), (b,_,n,_) in pairwise(after["counter"]):
        if drums.apply_swing(b,sw)-drums.apply_swing(a,sw)-d < .23*p["bpm"]/15:
            assert abs(n-m) <= 9
    shifted = E.arrange(theory.set_octaves(p, {"counter":1}))[0]["counter"]
    assert shifted == [(t,d,m+12,v) for t,d,m,v in after["counter"]]
    for q in (p, old):
        assert E.arrange(q) == E.arrange(E.deserialize_plan(E.serializable_plan(q)))


def test_reply_can_cross_a_barline_but_leaves_solos_and_owned_takes_alone():
    p = take("Night glass", 21142, 1, "minor")
    line = guitar.Notes()
    line.extend([(14, 1.93, 84, 74), (16, 2., 62, 63), (32, 4., 79, 96), (56, 3., 82, 60)])
    line.solos.add(2)
    score = {"counter":line, "melody":[]}
    for opts in (dict(edited_parts=["counter"]), dict(reference={"bpm": 144}), dict(density="original"),
                 dict(sketch={"follow":True}), dict(instrument_clip={"enabled":True})):
        check = deepcopy(score)
        registers.replies(dict(p, **opts), check)
        assert check == score
    registers.replies(p, score)
    assert [m for _,_,m,_ in line] == [60, 62, 79, 58]
    assert line.solos == {2}
    notes = [(2., 2.5, 87, 70), (5., 1., 58, 80)]
    edit = E.apply_note_edits(p, {"counter":notes})
    assert E.pattern_for_editing(edit)["counter"] == notes
