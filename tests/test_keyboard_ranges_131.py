"""Piano prompts affect the named hands, leaving rhythm, sketches and edits intact."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import arrangement, compare, engine as E, prompt, registers


@pytest.mark.parametrize("words, role, job, direction", [
    ("deep down-tuned piano", "piano", None, -1),
    ("high-register electric keys melody", "rhodes", "melody", 1),
    ("chords on low felt piano", "felt", "chords", -1),
    ("low piano chords", "piano", "chords", -1),
    ("piano an octave down", "piano", None, -1),
    ("hard snare and low Rhodes replies", "stage73", "counter", -1),
    ("hard snare and low electric piano replies", "rhodes", "counter", -1),
    ("grand piano one octave higher", "piano", None, 1),
])
def test_direction_belongs_to_the_player(words, role, job, direction):
    p = E.parse_idea(words)
    assert len(p["keyboard_ranges"]) == 1
    assert p["keyboard_ranges"][0][1:] == (job, direction)
    assert role in p["roles"]
    if job:
        assert p["players"][job] == role


def test_no_pitch_cue_from_bass_hat_volume_or_negative_player():
    for text in ("very deep bass and piano", "low 808, piano lead, high hats", "quiet piano",
                 "laid back low-key piano", "high energy grand piano", "no low piano",
                 "piano in the background, no high piano lead"):
        assert not E.parse_idea(text).get("keyboard_ranges")
    assert "live:grand" in E.parse_idea("without low piano")["excluded_sounds"]
    p = E.parse_idea("low electric piano lead and high grand piano chords")
    assert prompt.keyboard_parts(p["keyboard_ranges"],
                                 {"melody": "live:stage73", "chords": "live:c5grand"}) == {
        "melody": -1, "chords": 1}


def take(part="melody"):
    return E.make_plan(f"dark trap with low grand piano {part}, bells and 808", style="trap",
                       seed=34493, length="auto_song", root=9, bpm=157, beat_vocals=False,
                       sounds={part: "live:grand"})


def without(plan):
    return dict(plan, design={k: v for k, v in plan["design"].items() if k != "keyboard_ranges"})


@pytest.mark.parametrize("part", ["melody", "chords"])
def test_low_hand_survives_audition_editor_midi_reroll_and_recall(part, tmp_path):
    plan = take(part)
    snapshot = deepcopy(plan)
    assert plan["design"]["keyboard_ranges"] == {part: -1}
    source, score = [E.arrange(p)[0] for p in (without(plan), plan)]
    assert E.score_changes(source, score) == {part}
    pairs = list(zip(source[part], score[part]))
    assert len(source[part]) == len(score[part])
    assert all((t, d, m % 12, v) == (u, w, k % 12, a)
               for (t, d, m, v), (u, w, k, a) in pairs)
    assert all(x[2] - y[2] in (0, 12) for x, y in pairs)
    assert any(x[2] > y[2] for x, y in pairs)
    first = compare.passages(plan)["Hook"][0]
    partial = arrangement.score(plan, E.sections(plan), through_bar=first//16+4)[0]
    assert [n for n in partial[part] if n[0] < first+64] == [n for n in score[part] if n[0] < first+64]
    raised = E.shift_part_octave(plan, part, 1)
    assert E.arrange(raised)[0][part] == [(t, d, m+12, v) for t, d, m, v in score[part]]
    assert E.arrange(E.shift_part_octave(raised, part, -1))[0] == score
    assert E.reroll(plan, "drums")["design"]["keyboard_ranges"] == {part: -1}
    recalled = E.deserialize_plan(E.serializable_plan(plan))
    assert E.arrange(recalled)[0] == score
    for filename, p in (("plain", without(plan)), ("low", plan), ("recalled", recalled)):
        E.write_midi(p, tmp_path/(filename+".mid"))
    assert (tmp_path/"low.mid").read_bytes() != (tmp_path/"plain.mid").read_bytes()
    assert (tmp_path/"low.mid").read_bytes() == (tmp_path/"recalled.mid").read_bytes()
    assert plan == snapshot


@pytest.mark.parametrize("part", ["melody", "chords"])
def test_hand_drawn_notes_and_replacement_players_are_absolute(part):
    plan = take(part)
    edit = E.apply_note_edits(plan, {part: [(0, 4, 69, 88), (6, 6, 72, 80)]})
    assert E.arrange(edit)[0][part] == E.arrange(without(edit))[0][part]
    assert E.pattern_for_editing(edit)[part] == edit[part]
    changed = dict(plan, sounds=dict(plan["sounds"], **{part: "live:nylon"}))
    assert E.arrange(changed) == E.arrange(without(changed))
    for flag in ("sketch", "vocal_fit", "reference", "instrument_clip", "songbook"):
        line = {part: [(1, 1, 71, 99)]}
        registers.keyboards(dict(plan, **{flag: True}), line, [(None, None, None)])
        assert line[part] == [(1, 1, 71, 99)]


def test_two_hands_leave_space_above_the_sub():
    for root, keys in ((5, (53, 56, 63, 67)), (9, (57, 60, 64, 67)), (0, (60, 64, 67, 71)),
                       (0, (48, 55, 60, 64, 67))):
        mapping = registers._low_grip(keys, root)
        low, second, *others = sorted(mapping.values())
        assert len(set(mapping.values())) == len(keys)
        assert low >= 41 and (low >= 50 or second-low >= 7)
        assert all(key % 12 == m % 12 for key, m in mapping.items())
