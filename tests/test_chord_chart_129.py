"""The accompaniment, visible bar, editable progression and player chart agree."""
from copy import deepcopy
from pathlib import Path
import os

import numpy as np
import pytest

from sib_studio.core.beatgen import compare, engine as E, theory as T


def test_diatonic_spelling_covers_every_mode_and_key():
    naturals = dict(zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11)))
    for scale in T.SCALES:
        for root in range(12):
            names = T.scale_names(root, scale)
            assert {name[0] for name in names} == set(naturals)
            assert [(naturals[n[0]] + n.count("#") - n.count("b")) % 12 for n in names] == T.scale_notes(root, scale)
            assert T.key_name(root, scale) == f"{names[0]} {scale}"
            for i, name in enumerate(names):
                assert T.chord_symbol(root, scale, i+7, "triad").split()[-1].startswith(name)
    assert T.scale_names(5, "major") == ("F", "G", "A", "Bb", "C", "D", "E")
    assert T.scale_names(10, "minor") == ("Bb", "C", "Db", "Eb", "F", "Gb", "Ab")
    assert T.scale_names(1, "harmonic minor")[-1] == "B#"
    assert T.scale_names(3, "minor")[5] == "Cb"


@pytest.mark.parametrize("scale, degree, quality, label", [
    ("minor", 2, "9th", "III · Ebmaj9"),
    ("minor", 4, "9th", "v · Gm7(b9)"),
    ("major", 6, "7th", "vii° · Bm7b5"),
    ("major", 4, "9th", "V · G9"),
    ("harmonic minor", 6, "7th", "vii° · Bdim7"),
    ("harmonic minor", 0, "9th", "i · CmMaj9"),
    ("harmonic minor", 2, "triad", "III+ · Ebaug"),
    ("phrygian", 0, "sus2", "i · Csus(b2)"),
    ("dorian", 3, "7th", "IV · F7"),
])
def test_chart_includes_the_actual_scale_alteration(scale, degree, quality, label):
    assert T.chord_symbol(0, scale, degree, quality) == label


def test_eight_bar_edit_changes_one_degree_and_keeps_cycling_colors(tmp_path):
    song = E.make_plan("country instrumental", length="loop8", root=5, scale="major",
                       progression=[0, 4, 5, 3], chord_qualities=["triad", "7th"], seed=12)
    before = deepcopy(song)
    original = compare.chart(song, "Loop A")
    assert original == ("F", "C7", "Dm", "Bbmaj7")
    p = E.update_chord_bar(song, 5, degree=1, quality="9th")
    assert before == song and p["progression"] == [0, 4, 5, 3, 0, 1, 5, 3]
    assert compare.chart(p, "Loop A") == original
    assert compare.chart(p, "Loop B") == ("F", "Gm9", "Dm", "Bbmaj7")
    assert E.song_chords(p) == original+compare.chart(p, "Loop B")
    assert {m % 12 for t, d, m, v in p["chords"] if 80 <= t < 96} == {7, 10, 5, 9}
    chart = E.chord_chart(p)
    assert "F major" in chart and "  5  | F | Gm9 | Dm | Bbmaj7 |" in chart
    E.save_plan_json(p, tmp_path/"take.json")
    q = E.load_plan_json(tmp_path/"take.json")
    assert E.chord_chart(q) == chart and E.arrange(q) == E.arrange(p)


def test_whole_song_chart_tracks_timing_masks_and_harmonic_substitutions():
    p = E.make_plan("psychedelic trap beat with a beat switch", style="melodic_trap",
                    length="auto_song", seed=47, bpm=140.5, root=10, scale="minor")
    assert "Melodic Trap" in E.describe(p) and "Bb minor" in E.describe(p) and "140.5 BPM" in E.describe(p)
    full = E.song_chords(p)
    for name, (start, section) in compare.passages(p).items():
        assert full[start//16:start//16+4] == compare.chart(p, name)
    q = dict(p, bpm=80., custom_sections=[["Verse", 2, .75, ["drums"]], ["Hook", 5, 1., E.PARTS]])
    chart = E.chord_chart(q)
    assert "  1  | N.C. | N.C. |" in chart and "0:06.000  Hook 1\n  3" in chart
    assert len(chart.splitlines()[-1].split("|")) == 3
    assert "Custom arrangement" in E.describe(q)
    assert E.chord_chart(dict(q, edited_parts=["chords"])) == ""
    assert E.chord_chart(dict(q, writing=0)) == ""


@pytest.mark.parametrize("idea", [
    "late night rap instrumental with Tape Keys and 808",
    "country ballad instrumental with pedal steel and piano",
    "after hours R&B with piano and a sung refrain",
])
def test_chord_change_preserves_the_other_seven_source_bars(idea):
    p = E.make_plan(idea, seed=4353, length="loop8", progression=[0, 3, 4, 5],
                    chord_qualities=["triad"], chord_rhythm="stabs")
    p = E.shift_part_octave(p, "melody", 1)
    p = dict(p, rhythm=dict(p["rhythm"], bass_seed=42873))
    saved = deepcopy(p)
    for bar in (4, 5, 6, 7):
        q = E.update_chord_bar(p, bar, degree=2, quality="9th")
        assert p == saved
        assert q["rhythm"]["bass_seed"] == 42873
        assert q["octaves"] == p["octaves"]
        def unchanged(notes):
            return [n for n in notes if n[0]//16 != bar]
        for part in ("chords", "bass", "bass_verse", "melody", "counter"):
            assert unchanged(q[part]) == unchanged(p[part])
        if E.voices.active(q):
            assert unchanged(E.voices.change(q, "off")["counter"]) == unchanged(E.voices.change(p, "off")["counter"])
        assert E.arrange(q) == E.arrange(E.deserialize_plan(E.serializable_plan(q)))
        altered = E.update_chord_bar(q, bar, quality="7th")
        assert altered["bass"] == q["bass"] and altered["bass_verse"] == q["bass_verse"]
    manual = E.apply_note_edits(p, {"chords": [(61, 9., 58, 80), (73, 4., 66, 87), (92, 8., 72, 88)]})
    updated = E.update_chord_bar(manual, 4, degree=6)
    assert [n for n in updated["chords"] if n[0]//16 != 4] == [manual["chords"][0], manual["chords"][2]]


def test_docked_editor_exposes_all_bars_and_follows_playback(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path/"studio.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.beatmaker_panel import BeatMakerPanel
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    panel = BeatMakerPanel(StudioState())
    try:
        p = E.make_plan("country instrumental", seed=18, length="loop8", bpm=92., root=5,
                        scale="major", progression=[0, 3, 0, 4, 5, 2, 4, 3])
        panel.plan = p
        panel.mix = np.zeros((round(8*240/92*panel.sr), 2), np.float32)
        panel.scrubber.set_plan(p, len(panel.mix)/panel.sr)
        panel._refresh_chord_strip()
        assert len(panel.chord_cards) == 8
        assert not any(label.parentWidget().isHidden() for label, _ in panel.chord_cards)
        assert panel.chord_cards[-1][0].text() == "8   IV · Bb"
        assert panel.copy_chart.isEnabled()
        clipboard = []
        monkeypatch.setattr(QApplication, "clipboard", lambda: type("Fake", (), {"setText": clipboard.append}))
        panel.copy_chart.click()
        assert clipboard == [E.chord_chart(p)]
        panel._update_pos_badge(240*7/92)
        assert "Bar 8.1 · Bb · Loop B" in panel.pos_lbl.text()
        boundary = 240*4/92
        assert panel.scrubber.spans[0][2] == panel.scrubber.spans[1][1] == pytest.approx(boundary, abs=1.e-10)
        assert panel.scrubber.section_at_time(boundary-1/panel.sr)[0] == 0
        panel._update_pos_badge(boundary)
        assert "Bar 5.1 · Dm · Loop B" in panel.pos_lbl.text()
        panel._playing = True
        panel._seek_s = 2.
        panel._play_wall_t0 = 100.
        monkeypatch.setattr("sib_studio.gui.beatmaker_panel.time.monotonic", lambda: 104.25)
        panel.toggle_play()
        assert panel._seek_s == pytest.approx(6.25)
        panel.key.setCurrentIndex(panel.key.findText("C# harmonic minor"))
        assert panel._options()["scale"] == "harmonic minor" and panel._options()["root"] == 1
        panel.plan = dict(p, loop_bars=4, length="loop", edited_parts=["chords"], chords=[(0, 4, 66, 72)])
        panel._refresh_chord_strip()
        assert all(label.parentWidget().isHidden() for label, _ in panel.chord_cards[4:])
        assert panel.chord_cards[0][0].text().endswith("Written")
        assert panel.chord_cards[1][0].text().endswith("Rest")
        assert not panel.copy_chart.isEnabled() and not panel._song_chords
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()


def test_narrow_dock_shows_complete_chord_names_and_mix_controls(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path/"studio.ini"))
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import theme
    from sib_studio.gui.beatmaker_panel import BeatMakerPanel
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    # Windows' offscreen plugin has no font database by default. Give it the
    # same font metrics as the real inspector instead of the square fallback.
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    registered = [QFontDatabase.addApplicationFont(str(font))
                  for font in fonts.glob("segoeui*.ttf") if font.is_file()]
    panel = BeatMakerPanel(StudioState())
    try:
        panel.setStyleSheet(theme.build_stylesheet("glass"))
        panel._warmed = True
        panel.result.show()
        panel.editor.show()
        panel.preview_btn.show()
        panel.adv_btn.click()
        panel.seq_btn.click()
        panel.plan = E.make_plan("R&B song with guitar and piano", seed=11, length="loop8",
                                 root=1, scale="harmonic minor", progression=[6, 0, 5, 1], chord_qualities=["9th"])
        panel.mix = np.zeros((22050, 2), np.float32)
        panel._sync_ui_from_plan()
        seq = panel.sequencer
        seq.load_events([], E.D.events_to_grid_bars([], bars=8), hooks_only=True)
        seq.bar_btns[7].click()
        seq.buttons["hat"][15]._set_div(3)
        panel.show()
        for width in (360, 580, 360):
            panel.resize(width, 760)
            app.processEvents()
            panel.widget().layout().activate()
            app.processEvents()
            for label, button in panel.chord_cards:
                assert label.width() >= label.fontMetrics().horizontalAdvance(label.text())
                assert button.isVisible()
            for control in (panel.copy_chart, panel.auto_pick, panel.expand_btn, panel.part_solos["melody"],
                            panel.chord_cards[-1][1], panel.rhythm_pair, panel.flow_combo):
                assert control.mapTo(panel.widget(), control.rect().topRight()).x() < panel.viewport().width()
            assert seq.cur_bar == 7 and seq.current_grid_bars()[7]["hat"][15]["div"] == 3
            assert not panel.seq_scroll.horizontalScrollBar().maximum()
            assert not panel.seq_scroll.verticalScrollBar().maximum()
            for control in (seq.apply_btn, seq.hooks_only, seq.bar_btns[-1], seq.buttons["hat"][15]):
                assert control.isVisible() and seq.rect().contains(control.geometry())
            assert all(b.width() >= 16 for b in seq.buttons["kick"])
            assert (seq.buttons["kick"][0].y() == seq.buttons["kick"][-1].y()) == (width == 580)
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()
        for font in registered:
            if font >= 0:
                QFontDatabase.removeApplicationFont(font)
