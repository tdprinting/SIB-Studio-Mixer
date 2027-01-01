"""Keep user choices ahead of an automatic genre or background instrument."""
import random
from types import SimpleNamespace

import pytest

from mobile import studio
from sib_studio.core.beatgen import engine as E, prompt, workstation
from sib_studio.gui.beatmaker_panel import BeatMakerPanel


@pytest.mark.parametrize("mood,styles", [
    ("emotional", {"boombap", "melodic_trap"}),
    ("romantic", {"rnb", "latin_trap"}),
    ("mysterious", {"drill"}),
])
def test_mood_guides_an_unspecified_style(mood, styles):
    p = E.make_plan(mood=mood, seed=722, flow="auto")
    assert p["style"] in styles and p["mood"] == mood
    assert E.make_plan("dark", mood=mood, seed=722, flow="auto")["style"] == p["style"]
    assert E.make_plan("trap beat", mood=mood, seed=722)["style"] == "trap"
    assert E.make_plan("trap beat", style="rnb", mood=mood, seed=722)["style"] == "rnb"


@pytest.mark.parametrize("idea,style,mood", [
    ("", None, None), ("", None, "romantic"), ("", "trap", "romantic"),
    ("late entry trap", None, "emotional"),
])
def test_blank_prompts_match_on_windows_and_phone(monkeypatch, idea, style, mood):
    seed = 821
    expected = idea if idea or style or mood else random.Random(seed).choice(workstation.IDEAS)
    field = SimpleNamespace(text=lambda: idea)
    field.setText = lambda value: setattr(field, "text", lambda: value)
    panel = SimpleNamespace(idea=field, ref=None, seed_box=SimpleNamespace(text=lambda: str(seed)),
                            style=SimpleNamespace(currentData=lambda: style),
                            mood=SimpleNamespace(currentData=lambda: mood),
                            study_choice=SimpleNamespace(currentData=lambda: None),
                            theme_picker=SimpleNamespace(currentData=lambda: None))
    BeatMakerPanel._fill_blank_idea(panel)
    assert field.text() == expected
    if not idea and not style and not mood:
        # A pinned study supplies its own tempo and style, even with a seed.
        field.setText("")
        panel.study_choice.currentData = lambda: 1
        BeatMakerPanel._fill_blank_idea(panel)
        assert field.text() == ""
    captured = {}

    def capture(auto, **options):
        captured.update(options)
        return []

    monkeypatch.setattr(workstation, "compose", capture)
    studio.compose(dict(takes=True, options=dict(idea=idea, mood=mood, style=style, seed=seed)))
    assert captured["idea"] == expected
    assert (captured.get("style"), captured.get("mood")) == (style, mood)


def test_electric_keys_match_the_requested_player_and_leave_kit_locks_intact():
    brief = "cinematic dark rap with a late entry, pizzicato strings, electric keys, deep sub and dry hard drums"
    plan = E.make_plan(brief, seed=461061003, style="trap", flow="auto",
                       sounds={"drums": "kit:nightwire"})
    assert plan["sounds"]["melody"] == "live:pizz"
    assert plan["sounds"]["chords"] == "live:fmkeys"
    assert plan["sounds"]["drums"] == "kit:nightwire"
    assert E.parse_idea("electric keys chords and piano lead")["players"] == {
        "chords": "rhodes", "melody": "piano"}
    assert E.parse_idea("keys")["roles"] == ["piano"]
    assert prompt.player_sounds("electric keys") == prompt.player_sounds("electric piano")
    blocked = E.parse_idea("R&B without electric keys")
    assert not blocked["roles"]
    assert "live:fmkeys" in blocked["excluded_sounds"] and "live:grand" not in blocked["excluded_sounds"]


@pytest.mark.parametrize("brief", [
    "R&B beat, only drums, bass and electric keys chords",
    "trap beat, intro with only electric keys",
    "late night rap, no electric keys in the verses",
    "trap with half-speed electric keys and guitar",
])
def test_electric_keys_follow_the_same_part_rules_as_electric_piano(brief):
    alias = E.parse_idea(brief)
    assert alias == E.parse_idea(brief.replace("electric keys", "electric piano"))
    if "half-speed" in brief:
        p = E.make_plan(brief, seed=337, flow="auto")
        assert p["effect"]["mode"] == "halfspeed"
        assert p["sounds"]["chords"] == "live:fmkeys"
