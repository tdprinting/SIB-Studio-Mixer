"""New emotional interpretations travel with the take and leave written parts alone."""
import json

import pytest

from sib_studio.core.beatgen import engine as E, expression, workstation


@pytest.mark.parametrize("text,emotion,arc", [
    ("late night rap beat, from heartbreak to hope", "heartbreak", "recover"),
    ("atmospheric trap beat, tension and release", "tension", "release"),
    ("nostalgic boom bap beat", "nostalgia", "fade"),
    ("country instrumental, quiet start and defiant finish", "tender", "rise"),
    ("longing R&B instrumental", "longing", "build"),
    ("joyful country instrumental", "joy", "steady"),
])
def test_prompt_and_saved_performance(text, emotion, arc):
    p = E.make_plan(text, seed=5270, flow="auto", length="loop8")
    assert expression.settings(p) == (emotion, arc)
    loaded = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p))))
    assert not E.score_changes(E.arrange(p)[0], E.arrange(loaded)[0])
    assert expression.settings(loaded) == (emotion, arc)
    assert loaded["design"]["studio_bank"] == 1


def test_arc_changes_are_reversible_and_respect_the_written_lead():
    p = E.make_plan("atmospheric trap beat", seed=5270, length="loop8", flow="auto",
                    root=4, bpm=145, progression=[0, 3, 5, 4])
    written = E.apply_note_edits(p, {"melody": [(1., 2., 67, 87), (6., 3., 71, 96)]})
    changed = workstation.apply_settings(written, {"emotion": "defiant", "arc": "rise"})
    assert expression.settings(written) == ("plain", "steady")
    assert expression.settings(changed) == ("defiant", "rise")
    for key in ("root", "bpm", "progression", "sounds", "chord_qualities", "melody"):
        assert changed[key] == written[key]
    assert "harmonic_paths" not in changed["design"]
    before, after = (E.arrange(plan)[0] for plan in (written, changed))
    assert before["melody"] == after["melody"] and before["melody"]
    assert before["drums"] != after["drums"]
    assert [n[:2] for n in before["drums"]] == [n[:2] for n in after["drums"]]
    restored = workstation.apply_settings(changed, {"emotion": "plain", "arc": "steady"})
    assert "expression" not in restored["design"]
    assert not E.score_changes(before, E.arrange(restored)[0])


def test_explicit_flow_allows_distinct_rap_scenes_and_a_singer_keeps_the_piano():
    close, space = (E.make_plan(idea, seed=5270, length="loop8", flow="late")
                    for idea in ("late night rap beat", "atmospheric trap beat"))
    assert [p["rap"]["scene"] for p in (close, space)] == ["close", "space"]
    assert close["rap"]["flow"] == space["rap"]["flow"] == "late"
    song = E.make_plan("R&B after hours with sung duet and piano", seed=5270, length="loop8")
    assert song["sounds"]["chords"] == "live:grand"
    assert song["sounds"]["counter"] == E.voices.VOICE
    assert E.arrange(song)[0]["chords"][0][0] == 0


def test_mandolin_chords_use_backbeats_in_the_actual_score():
    p = E.make_plan("country instrumental mandolin chords and fiddle lead", seed=5270, length="loop8")
    assert p["sounds"]["chords"] == "live:mando"
    chords = E.arrange(p)[0]["chords"]
    assert {4, 12} <= {t for t, *_ in chords if t < 16}
    assert all(d*15/p["bpm"] < .13 for t, d, *_ in chords if t < 16)


@pytest.mark.parametrize("idea,seed,tempo,emotion,arc", [
    ("lyrical R&B instrumental", 4733, 100, "heartbreak", "fade"),
    ("lyrical R&B instrumental with guitar and Rhodes", 4318, 100, "hope", "build"),
    ("lyrical R&B instrumental, chords: Cmaj7 | Am7 | Fmaj7 | G7", 4318, None, "hope", "build"),
    ("after hours R&B instrumental with cello lead", 2364, None, "hope", "build"),
])
def test_sensitive_lines_keep_their_written_intervals_when_reinterpreted(idea, seed, tempo, emotion, arc):
    p = E.make_plan(idea, seed=seed, bpm=tempo, flow="auto", length="auto_song",
                    emotion="plain", arc="steady")
    q = expression.change(p, emotion=emotion, arc=arc)
    a, b = (E.arrange(r)[0]["melody"] for r in (p, q))
    assert [(t, m) for t, d, m, v in a] == [(t, m) for t, d, m, v in b]
    assert a != b


def test_mandolin_roll_still_shows_the_picks_with_hook_dynamics_off():
    p = E.make_plan("country shuffle with mandolin lead and acoustic guitar chords",
                    seed=5270, flow="auto", length="loop8")
    p["design"].pop("hook_dynamics", None)
    p = E.apply_note_edits(p, {"counter": []})
    line = E.arrange(p)[0]["melody"]
    assert line != p["melody"]
    assert E.pattern_for_editing(p)["melody"] == line
