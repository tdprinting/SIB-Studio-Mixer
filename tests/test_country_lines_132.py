"""Country choices have one owner on Windows, mobile and in a saved take."""
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from mobile import studio
from sib_studio.core.beatgen import (
    compare, country, country_lines, country_player, engine as E,
    producer, registers, song_lead, songcraft, theory, voices, workstation as W,
)


def song(feel, **kwargs):
    opts = dict(style="country", country_feel=feel, idea="Full country instrumental",
                seed=18109, root=7, scale="major", length="auto_song")
    return W.compose(False, **{**opts, **kwargs})[0]


@pytest.mark.parametrize("feel", country.TEMPOS)
def test_feel_sets_one_band_and_clock_for_desktop_worker_recall_and_edits(feel):
    options = dict(style="country", country_feel=feel, seed=31777, length="auto_song", root=4,
                   scale="major", idea="Full country instrumental")
    p, = W.compose(False, **options)
    lo, hi = country.TEMPOS[feel]
    assert country.enabled(p) == feel and country_lines.enabled(p)
    assert lo <= p["bpm"] <= hi
    assert not voices.vocal_parts(p) and p["ambience"]["scene"] == "off"
    assert p["idea"] == options["idea"]
    assert bool(p["design"].get("swing_division") == 8) == (feel == "shuffle")
    if feel == "shuffle":
        assert p["swing"] == pytest.approx(1/3)
    if feel == "trap":
        assert E.country_trap.active(p) and p["sounds"]["bass"] == "synth:808"
    if feel == "brushes":
        assert p["guitar"]["mode"] == "pick"
    q, = studio.compose({"options": options})
    assert W.catalog()["countryFeels"][feel] == country.FEELS[feel]
    assert tuple(W.catalog()["countryTempos"][feel]) == (lo, hi)
    score = E.arrange(p)
    assert score == E.arrange(q) == E.arrange(studio.portable(E.deserialize_plan(E.serializable_plan(p))))
    assert country.enabled(E._reroll(p, "drums", None, 67530)) == feel
    assert producer._preview(p, ranking=True) == producer._preview(p)
    assert all(np.isfinite(producer._features(p)))
    section = compare.passages(p)["Hook"]
    editor = E.pattern_for_editing(p)
    region = E.arrangement.excerpt(score[0], [(section[0], 64)])
    for part in ("chords", "melody", "counter", "bass"):
        assert [n for n in editor[part] if n[0] < 64] == region[part]


@pytest.mark.parametrize("feel,lead", [
    ("brushes", "pedalsteel"), ("porch", "banjo"), ("train", "harmonica"),
    ("shuffle", "solo"), ("radio", "clean"), ("highway", "twang"), ("trap", "solo"),
])
def test_lead_has_a_recurring_hook_and_distinct_room_in_the_verse(feel, lead):
    p = song(feel, sounds={"melody": "live:"+lead, "chords": "live:steelgtr"})
    assert songcraft.active(p, "verse_lead")
    source = p["melody"]
    a, b = registers.lead_bounds(p["sounds"]["melody"])
    pcs = theory.scale_notes(p["root"], p["scale"])
    assert all(a <= m <= b and m % 12 in pcs for _, _, m, _ in source)
    assert all(n[0]+n[1] <= m[0]+.001 for n, m in pairwise(source))
    assert len(source) <= 3*p["loop_bars"] and len({row[2] for row in source}) > 1
    assert [n[0] for n in source if n[0] < 16] == [n[0]-32 for n in source if 32 <= n[0] < 48]
    if lead == "banjo":
        assert [n[0] for n in source[:4]] == [0, 2, 4, 6]
        assert len({n[2] for n in source[:4]}) == 3
    score = E.arrange(p)[0]["melody"]
    def phrase(role):
        start = compare.passages(p)[role][0]
        return [[(t % 16, m) for t, _, m, _ in score if start+bar*16 <= t < start+(bar+1)*16]
                for bar in range(4)]
    verse, hook = phrase("Verse"), phrase("Hook")
    assert hook != verse and any(verse) and [] in verse
    assert sum(map(len, verse)) <= 6
    if feel == "trap":
        assert not verse[0] and not verse[2]


def test_explicit_band_keeps_instrument_key_manual_timing_and_compatible_choices():
    p = song("train", idea="Honky-tonk country shuffle with banjo", sounds={"melody": "live:solo"},
             bpm=105, swing=.13, progression=[0, 3, 4, 3])
    assert country.enabled(p) == "train" and p["sounds"]["melody"] == "live:solo"
    assert (p["root"], p["scale"], p["bpm"], p["swing"]) == (7, "major", 105, .13)
    assert p["progression"][:4] == [0, 3, 4, 3]
    assert country.enabled(song("auto", idea="Full honky-tonk country shuffle instrumental")) == "shuffle"
    for style in ("trap", "rnb"):
        options = dict(style=style, seed=1034)
        assert W.compose(False, **options) == W.compose(False, **options, country_feel="train")
    assert not country_lines.enabled(song("train", density="original"))
    with pytest.raises(ValueError, match="country feel"):
        song("invalid")


def test_manual_notes_and_inherited_scores_do_not_get_a_new_verse():
    p = song("train", sounds={"melody": "live:harmonica"})
    start, *_ = compare.passages(p)["Verse"]
    rows = [(0, 4, 67, 83), (7, 8, 69, 76)]
    def line(q):
        bar = E.arrangement.Bar("Verse", 0, 0, 8, False, False, .82, 16, absolute=start//16)
        return song_lead.line(q, bar, rows, {7, 11, 2}, {"chords", "bass", "drums"}, False)
    old = deepcopy(p)
    old["design"].pop("country_performance")
    assert not country_lines.enabled(old)
    assert line(old) != line(p)
    assert line(dict(p, edited_parts=["melody"])) == line(old)
    assert line(dict(p, custom_sections=E.serialize_sections(p))) == line(old)
    for key in ("sketch", "reference", "vocal_fit", "instrument_clip", "songbook"):
        assert not country_lines.enabled(dict(p, **{key: {"id": 1}}))
    assert country_lines.enabled(compare.excerpt_plan(p, compare.passages(p)["Verse"]))
    assert {"melody", "chords", "drums", "counter"} <= E.performance_changes(old, p)
    assert not country_lines.enabled(E._reroll(old, "melody", None, 4032))


def test_high_draws_are_played_more_lightly_without_rewriting_their_pitch():
    p = song("train", sounds={"melody": "live:harmonica"}, humanize=.4)
    written = [(0, 3, 65, 90), (4, 3, 79, 90)]
    def velocities(q):
        notes = country_player.inflect(q, "melody", written, .5)
        assert [n[:3] for n in notes] == [n[:3] for n in written]
        return [n[3] for n in notes]
    assert velocities(p)[0] == 90 > velocities(p)[1]
    assert velocities(dict(p, humanize=0)) == [90, 90]
    assert velocities(dict(p, edited_parts=["melody"])) == [90, 90]


def test_overdub_cue_keeps_both_attacks_in_the_first_singing_window():
    for seed in range(120):
        p = dict(style="country", playing={"country": "radio"}, seed=seed, density="balanced",
                 sounds={"melody": "live:harmonica"}, design={"open_hook": 1})
        head, _ = country_lines.rhythm(p, False)
        assert 2 <= head[1]-head[0] <= 6 and head[1] <= 10


def test_desktop_country_field_respects_manual_values_and_does_not_leak(monkeypatch, tmp_path):
    for key in ("APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path/"studio.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import beatmaker_panel as ui
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(ui, "sd", None)
    panel = ui.BeatMakerPanel(StudioState())
    try:
        feel = panel.country_feel
        assert [feel.itemData(i) for i in range(feel.count())] == list(W.catalog()["countryFeels"])
        assert panel.country_row.isHidden()
        first = next(p for p in W.PRESETS if p["name"].endswith("Dirt road"))
        panel.apply_preset(first)
        assert not panel.country_row.isHidden() and panel.flow_combo.isHidden()
        assert panel._options()["bpm"] == first["bpm"]
        feel.setCurrentIndex(feel.findData("shuffle"))
        opts = panel._options()
        assert opts["country_feel"] == "shuffle" and opts["swing"] is None and opts["bpm"] is None
        assert not opts["beat_vocals"] and opts["environment"] == "off"
        assert "96–116" in panel.bpm.specialValueText()
        feel.setCurrentIndex(feel.findData("auto"))
        assert panel.bpm.value() == 87 and panel.swing_slider.value() == first["swing"]
        feel.setCurrentIndex(feel.findData("porch"))
        assert panel._options()["bpm"] is panel._options()["swing"] is None
        panel.bpm.setValue(99)
        panel.swing_slider.setValue(17)
        feel.setCurrentIndex(feel.findData("highway"))
        opts = panel._options()
        assert opts["bpm"] == 99 and opts["swing"] == .17
        p, = W.compose(False, **opts, seed=13072)
        assert country.enabled(p) == "highway"
        feel.setCurrentIndex(0)
        assert panel.bpm.value() == 99 and panel.swing_slider.value() == 17
        panel.apply_preset(first)
        assert feel.currentData() == "auto"
        feel.setCurrentIndex(feel.findData("train"))
        panel.theme_picker.setCurrentIndex(1)
        assert panel.country_row.isHidden() and "country_feel" not in panel._options()
        panel.theme_picker.setCurrentIndex(0)
        panel.density_combo.setCurrentIndex(panel.density_combo.findData("original"))
        assert panel.country_row.isHidden()
        panel.density_combo.setCurrentIndex(panel.density_combo.findData("balanced"))
        assert not panel.country_row.isHidden()
        panel.style.setCurrentIndex(panel.style.findData("trap"))
        assert panel.country_row.isHidden() and not panel.flow_combo.isHidden()
        assert "country_feel" not in panel._options()
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()
