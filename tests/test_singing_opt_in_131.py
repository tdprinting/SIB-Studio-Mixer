"""Instrumental creation and deliberate singing stay separate from playback."""
import re

import pytest

from sib_studio.core.beatgen import engine as E, producer, voices, workstation as W


def test_new_beat_briefs_are_instrumental_and_keep_the_optional_arrangement():
    assert [p["name"] for p in W.PRESETS] == [p["name"] for p in E.BEAT_PRESETS]
    for text in W.IDEAS + [p["idea"] for p in W.PRESETS]:
        assert not voices.request(text), text
        assert not re.search(r"\b(?:sung|choir|singer|singing|vocals?|duet|wordless)\b", text, re.I)
        assert not set(E.parse_idea(text)["roles"]).intersection(("voxair", "choir"))
    for prior, offered in zip(E.BEAT_PRESETS, W.PRESETS):
        if mode := voices.request(prior["idea"]):
            assert voices.request(offered["vocalIdea"]) == mode


@pytest.mark.parametrize("sound", sorted(voices.VOCAL_SOUNDS))
def test_explicit_vocal_patch_and_saved_performance_survive_recasting(sound):
    song = E.make_plan("trap instrumental", seed=822, length="loop", beat_vocals=False)
    song["sounds"]["chords"] = sound
    assert voices.vocal_parts(song) == {"chords"}
    assert voices.vocal_mixer(song, False)["muted"] == ["chords"]
    saved = E.deserialize_plan(E.serializable_plan(song))
    assert producer.change_instruments(saved, "session")["sounds"]["chords"] == sound


def test_recasting_an_instrumental_does_not_cast_the_old_prompt_again():
    song = E.make_plan("trap with choir, 808 and a sung refrain", beat_vocals=False,
                       seed=740, length="loop")
    assert not voices.vocal_parts(song)
    for palette in ("session", "acoustic"):
        recast = producer.change_instruments(song, palette)
        assert not voices.vocal_parts(recast)
        assert not recast.get("vocal_hook")
    sung = voices.change(song, "duet")
    recast = producer.change_instruments(sung, "session")
    assert recast["vocal_hook"]["mode"] == "duet"
    assert not voices.vocal_parts(voices.change(recast, "off"))


@pytest.mark.parametrize("takes", [True, False])
def test_phone_switch_owns_creation_even_with_stale_style_and_patch(takes):
    from mobile import studio
    options = dict(idea="trap with vocal duet and choir", length="loop", seed=742)
    changes = dict(voice="duet", beatVocals=True, sounds={"chords": "sf:0:85", "melody": "live:grand"})
    request = dict(options=options, edit=changes, takes=takes)
    for plan in studio.compose(request):
        assert not voices.vocal_parts(plan)
        assert plan["sounds"]["melody"] == "live:grand"
        assert voices.active(studio.edit(plan, {"voice": "duet"}))
    assert changes["voice"] == "duet" and changes["sounds"]["chords"] == "sf:0:85"
    options["beat_vocals"] = True
    for plan in studio.compose(request):
        assert voices.active(plan) and plan["vocal_hook"]["mode"] == "duet"


def test_desktop_opt_in_belongs_to_one_new_song(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path/"studio.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import beatmaker_panel as ui
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    panel = ui.BeatMakerPanel(StudioState())
    try:
        switch = panel.include_voice
        assert "synthetic singing" in switch.accessibleName().lower()
        assert not switch.isChecked()
        preset = next(p for p in W.PRESETS if p["name"].endswith("Cross town"))
        panel.apply_preset(preset)
        panel.include_atmosphere.setChecked(True)
        opts = panel._options()
        assert not opts["beat_vocals"] and opts["idea"] == preset["idea"]
        assert opts["environment"] != "off"
        switch.setChecked(True)
        opts = panel._options()
        assert opts["beat_vocals"] and voices.request(opts["idea"]) == "duet"
        panel.seed_box.setText("437")
        assert panel._options()["beat_vocals"]
        panel.seed_box.clear()
        sung = E.make_plan(**opts, seed=83)
        assert voices.active(sung)
        panel.apply_preset(W.PRESETS[0])
        assert not switch.isChecked()
        switch.setChecked(True)
        panel.surprise()
        assert not switch.isChecked()
        switch.setChecked(True)
        loaded = []
        monkeypatch.setattr(ui, "run_task", lambda *args: loaded.append(args))
        panel.load_plan_dict(E.serializable_plan(sung))
        assert loaded and not switch.isChecked()
        assert voices.active(sung)
        assert not voices.vocal_parts(E.make_plan(**panel._options(), seed=12))
    finally:
        panel.deleteLater()
        app.processEvents()
