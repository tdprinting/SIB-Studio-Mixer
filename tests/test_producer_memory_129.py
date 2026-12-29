"""Small, score-only checks for taste, played accents and take selection."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import engine as E, producer
from sib_studio.core.beatgen.brain import BeatBrain


def test_dislike_does_not_replace_a_different_bands_writer(tmp_path):
    brain = BeatBrain(str(tmp_path / "brain.json"))
    brain.rate(E.make_plan("country instrumental", seed=5274), False)
    assert not brain.progressions("dark")
    assert not brain.melody_rhythms(120) and not brain.melody_steps()
    assert not brain.favourite_sound("melody")
    assert not brain.suggestions("country", "happy", 12)
    options = dict(idea="late night rap beat", flow="auto", seed=5270)
    plain = E.make_plan(**options)
    assert plain["design"]["palette_harmony"] == 1
    assert E.make_plan(**options, brain=brain) == plain


def test_loaded_zero_weights_never_become_candidates(tmp_path):
    brain = BeatBrain(str(tmp_path / "v1.json"))
    brain.data["styles"]["trap"] = {"weight": 90}
    brain.data["progressions"]["dark"] = {"0-5-3-4": 0}
    brain.data["melody_rhythms_by_tempo"]["mid"] = {"x...x...x.......": 0}
    brain.data["melody_steps"] = {"1": 0}
    brain.data["sounds"]["melody"] = {"live:grand": -1}
    assert not brain.melody_rhythms(120) and not brain.melody_steps()
    for seed in range(12):
        assert not {"progression", "sounds"}.intersection(brain.suggestions("trap", "dark", seed))


def test_feedback_keeps_a_single_styles_old_evidence_and_separates_new_references(tmp_path):
    brain = BeatBrain(str(tmp_path / "legacy.json"))
    brain.data["styles"]["trap"] = {"weight": 12}
    brain.data["progressions"]["dark"] = {"0-5-3-4": 9}
    brain.data["sounds"]["melody"] = {"live:grand": 9}
    brain.rate(dict(style="trap", mood="dark", progression=[0, 5, 3, 4],
                    sounds={"melody": "live:grand"}), False)
    assert brain.progressions("dark", style="trap") == {"0-5-3-4": 8}
    assert brain.favourite_sound("melody", style="trap") == "live:grand"
    brain.learn_reference(dict(style="drill", grids={}, bpm=144))
    assert not brain.progressions("dark", style="drill")
    assert not brain.favourite_sound("melody", style="drill")
    brain.learn_reference(dict(style="drill", grids={}, scale="minor", progression=[0, 3, 0, 6]))
    assert set(brain.progressions("dark", style="drill")) == {"0-3-0-6"}
    assert set(brain.progressions("dark", style="trap")) == {"0-5-3-4"}


def test_positive_evidence_keeps_native_choices_and_survives_reload(tmp_path):
    path = str(tmp_path / "rated.json")
    brain = BeatBrain(path)
    p = E.make_plan("late night rap beat", seed=5274, flow="auto")
    style, mood = p["style"], p["mood"]

    def settings(memory):
        return [memory.suggestions(style, mood, seed) for seed in range(96)]

    brain.rate(p, True)
    light = settings(brain)
    for _ in range(6):
        brain.rate(p, True)
    saved = deepcopy(brain.data)
    strong = settings(brain)
    assert strong == settings(BeatBrain(path)) and saved == brain.data
    for key in ("progression", "bpm", "melody", "sounds"):
        low = {i for i, x in enumerate(light) if key in x}
        high = {i for i, x in enumerate(strong) if key in x}
        assert low and low < high and len(high) < len(strong)
    for values in strong:
        if "progression" in values:
            assert values["progression"] == p["progression"]
        if "bpm" in values:
            assert values["bpm"] == p["bpm"]
        if "sounds" in values:
            (part, sid), = values["sounds"].items()
            assert p["sounds"][part] == sid


def test_new_preferences_are_style_local_even_for_the_same_mood(tmp_path):
    brain = BeatBrain(str(tmp_path / "taste.json"))
    a = E.make_plan("late night rap beat", seed=5274, flow="auto")
    b = E.make_plan("R&B after hours", seed=5274, mood=a["mood"])
    brain.rate(a, True)
    before = [brain.suggestions(a["style"], a["mood"], i) for i in range(16)]
    brain.rate(b, True)
    assert before == [brain.suggestions(a["style"], a["mood"], i) for i in range(16)]
    for p in (a, b):
        key = "-".join(map(str, p["progression"]))
        assert brain.progressions(p["mood"], style=p["style"]) == {key: 1.5}
        assert brain.favourite_sound("melody", style=p["style"]) == p["sounds"]["melody"]
    assert not brain.suggestions("drill", a["mood"], 123)


def test_lock_hears_anticipations_held_notes_and_rests_instead_of_counting_notes():
    kicks = [(0, 112), (6, 85), (10, 88), (16, 109), (23, 93)]

    def lock(*notes):
        return producer._pocket_fit(kicks, [(t, d, 36, 108, None) for t, d in notes], 32)[0]

    tied = lock((0, 14), (16, 11))
    extra = lock((0, 7), (8, 4), (16, 3), (20, 2))
    early = lock((0, 7), (15, 6))
    assert tied == extra == 1.
    assert tied > early > lock((0, 7), (15, .5)) > lock((2, 1), (18, 1))


def test_bounce_requires_audible_accents_and_limits_extra_hits():
    def bounce(*kicks):
        return producer._pocket_fit(kicks, [], 16)[1]

    assert bounce((.05, 120), (4, 110)) == 0
    assert bounce((6, 30)) < bounce((6, 108)) < bounce((6, 108), (11, 95))
    assert bounce((3, 70), (6, 108), (11, 95)) == bounce((6, 108), (11, 95))


@pytest.mark.parametrize("marker", ["rap_pocket", "bass_pocket"])
def test_performed_ranking_agrees_with_full_score_with_new_grooves(marker):
    draft = E.make_plan("atmospheric trap beat", flow="auto", seed=5270, length="auto_song")
    draft["design"][marker] = 1
    p = producer._take(draft, "Hook")
    saved = deepcopy(p)
    assert producer._features(p, preview=producer._preview(p, ranking=True)) == producer._features(p)
    assert p == saved


def test_fresh_flow_must_still_be_competitive_and_ties_keep_draft_order():
    flows = ["float", "float", "swing"]
    assert producer._best_take([4., 4., 3.8], flows, set()) == 0
    assert producer._best_take([4., 4., 3.8], flows, {"float"}) == 2
    assert producer._best_take([4., 4., 1.], flows, {"float"}) == 0
    assert producer._best_take([4., 4., 4.], flows, set(flows)) == 0
