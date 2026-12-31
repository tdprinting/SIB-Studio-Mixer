"""Synthetic writing and booth workflows without audio devices."""
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QKeyEvent, QTextCursor
from PySide6.QtWidgets import QApplication, QFileDialog, QListWidgetItem, QMessageBox

from sib_studio.core.effects import new_instance
from sib_studio.core.project import Project
from sib_studio.gui import lyrics_panel as ui, people_panel
from sib_studio.gui.main_window import MainWindow
from sib_studio.gui.state import StudioState


@pytest.fixture
def studio(tmp_path):
    state = StudioState()
    state.set_project(Project("Booth", 16000, folder=str(tmp_path)))
    return state


@pytest.fixture
def panel(studio, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(ui, "run_task", lambda *args: None)
    monkeypatch.setattr(ui.W, "word_card", lambda *args: None)
    monkeypatch.setattr(ui.L, "line_syllables", lambda *args: 1)
    monkeypatch.setattr(ui.L, "rhyme_groups", lambda *args, **kwargs: {})
    studio.project.lyrics.update(text="[Hook]\nFirst\nAgain", timings={"1": 16000}, section_bars={"0": 5})
    widget = ui.LyricsPanel(studio)
    yield widget
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert app is QApplication.instance()


def test_line_setup_and_all_loop_choices_remain_available(panel):
    assert panel.line_settings.isHidden()
    panel.setup_btn.click()
    assert not panel.line_settings.isHidden()
    panel.bpl.setValue(2)
    panel.setup_btn.click()
    assert panel.line_settings.isHidden() and panel.data()["bars_per_line"] == 2
    bars = []
    panel.state.loop_bars_requested.connect(bars.append)
    for action in panel.loop_menu.menu().actions():
        action.trigger()
    assert bars == [4, 8, 16]


def test_rhyme_completion_after_emoji_and_stale_tab_after_cursor_move(panel):
    panel.edit.setPlainText("Moonlight\n🌙 ni alone")
    c = panel.edit.textCursor()
    c.setPosition(len("Moonlight\n🌙 ni".encode("utf-16-le")) // 2)
    panel.edit.setTextCursor(c)
    assert panel._cursor_context() == (1, "🌙 ni alone", 4)
    panel._insert_live("night")
    assert panel.edit.toPlainText() == "Moonlight\n🌙 night alone"
    panel.edit.moveCursor(QTextCursor.End)
    assert panel._at_line_end()
    panel._live_words = ["stone"]
    panel.edit.moveCursor(QTextCursor.Start)
    assert not panel._accept_top_live()


def test_late_rhyme_lookup_cannot_overwrite_new_word_or_project(panel, monkeypatch, tmp_path):
    ready = []
    monkeypatch.setattr(ui, "run_task", lambda fn, done, err: ready.append(done))
    monkeypatch.setattr(ui.L, "syllables", lambda w: 1)
    for word in ("blue", "sun"):
        panel.word.setText(word)
        panel.lookup()
    ready[1](dict(perfect=["run"], multi=[], near=[]))
    ready[0](dict(perfect=["true"], multi=[], near=[]))
    assert panel.lists["perfect"].item(0).data(Qt.UserRole) == "run"
    panel.lookup()
    panel.state.set_project(Project("Song two", 16000, folder=str(tmp_path / "two")))
    ready[-1](dict(perfect=["one"], multi=[], near=[]))
    assert panel.word.text() == "" and panel.lists["perfect"].count() == 0


def test_flow_fix_checks_all_replaced_lines_and_handles_non_bmp_characters(panel, monkeypatch):
    flow = panel.flow
    monkeypatch.setattr(flow, "refresh", lambda **kwargs: None)
    panel.edit.setPlainText("First\nLast 🌙 line\nNext")
    line = SimpleNamespace(index=0, prefix="", text="First")
    suggestion = SimpleNamespace(lines=2, new_text="New take")
    item = QListWidgetItem("Replace both")
    item.setData(Qt.UserRole, (line, suggestion))
    flow.sugg.addItem(item)
    flow.sugg.setCurrentRow(0)
    flow._report_source = "First\nOld\nNext", flow.context()
    flow._insert()
    assert panel.edit.toPlainText() == "First\nLast 🌙 line\nNext"
    flow._report_source = panel.edit.toPlainText(), flow.context()
    flow._insert()
    assert panel.edit.toPlainText() == "New take\nNext"
    panel.edit.undo()
    assert panel.edit.toPlainText() == "First\nLast 🌙 line\nNext"


@pytest.mark.parametrize("field,value", [("start_bar", 8.0), ("bars_per_line", 1.5),
                                         ("rhyme_mode", "all"), ("rhyme_scheme", ui.W.SCHEMES[1])])
def test_immediate_save_preserves_lyric_controls(panel, field, value, tmp_path):
    project = panel.state.project
    assert not project.dirty
    control = {"start_bar": panel.start_bar, "bars_per_line": panel.bpl,
               "rhyme_mode": panel.mode, "rhyme_scheme": panel.scheme}[field]
    if isinstance(value, str):
        control.setCurrentText(value)
    else:
        control.setValue(value)
    assert project.dirty
    project.save(tmp_path / "Song.sibproj")
    assert Project.open(tmp_path / "Song.sibproj").lyrics[field] == value
    panel._reanalyze()
    assert not project.dirty


@pytest.mark.parametrize("extension,text", [("txt", "Different song"), ("lrc", "[00:01.5]New hook")])
def test_cancel_import_keeps_draft_cues_and_text_undo(panel, tmp_path, monkeypatch, extension, text):
    source = tmp_path / ("test." + extension)
    source.write_text(text, encoding="utf8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(source), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.No)
    panel.edit.moveCursor(QTextCursor.End)
    panel.edit.insertPlainText(" more")
    before = panel.data().copy()
    panel._import()
    assert panel.data() == before
    panel.edit.undo()
    assert panel.data()["text"] == "[Hook]\nFirst\nAgain"
    assert panel.data()["timings"] == {"1": 16000}
    assert panel.data()["section_bars"] == {"0": 5}


def test_empty_lrc_cannot_erase_song_and_imported_cues_match(panel, tmp_path, monkeypatch):
    source = tmp_path / "song.lrc"
    source.write_text("[ti:Empty song]\n[00:04.00]", encoding="utf8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(source), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))
    panel._import()
    assert warnings and panel.data()["text"] == "[Hook]\nFirst\nAgain"
    source.write_text("[00:01.5]Line\n[00:03]Again", encoding="utf8")
    panel._import()
    assert panel.edit.toPlainText() == panel.data()["text"] == "Line\nAgain"
    assert panel.data()["timings"] == {"0": 24000, "1": 48000}
    assert panel.data()["section_bars"] == {}
    assert panel.state.project.dirty


def test_repeated_sections_make_distinct_markers_once(panel):
    panel.edit.moveCursor(QTextCursor.End)
    panel.edit.insertPlainText("\n[Verse]\nSecond\n[Hook]\nFirst")
    panel._sections_to_markers()
    markers = panel.state.project.markers
    assert [m.name for m in markers] == ["Hook", "Verse", "Hook"]
    panel._sections_to_markers()
    assert len(markers) == 3 and len(panel.state.undo.undo) == 1


def test_song_builder_appends_without_moving_earlier_tapped_lines(panel):
    from sib_studio.gui.studio_coach_panel import StudioCoachPanel
    before = "\n[Hook]\nFirst\nAgain\n"
    panel.data().update(text=before, timings={"2": 8000}, section_bars={"1": 4})
    panel.load()
    coach = SimpleNamespace(state=panel.state, sb_concept=SimpleNamespace(text=lambda: ""),
                            win=SimpleNamespace(lyrics=panel), _refresh_adlib_cues=lambda: None,
                            _blueprint=dict(lyrics_text="[Verse]\nNew", recommended_bpm=120, section_bars=[]))
    StudioCoachPanel._apply_blueprint(coach)
    assert panel.edit.toPlainText().startswith(before)
    line = panel.sheet().lines[0]
    assert (line.text, line.time, line.bar) == ("First", 8000, 4)


def test_lyric_export_cannot_truncate_project(panel, tmp_path, monkeypatch):
    target = tmp_path / "Song.sibproj"
    panel.state.project.save(target)
    before = target.read_bytes()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(target), ""))
    panel._export("txt")
    assert target.read_bytes() == before
    assert (tmp_path / "Song.sibproj.txt").read_text(encoding="utf8") == panel.data()["text"]


def test_lyric_export_failure_preserves_earlier_file(panel, tmp_path, monkeypatch):
    target = tmp_path / "Song.lrc"
    target.write_text("Earlier file", encoding="utf8")
    warnings = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(target), ""))
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))

    def failed(*args):
        raise OSError("File unavailable")

    monkeypatch.setattr(ui.L, "to_lrc", failed)
    panel._export("lrc")
    assert target.read_text(encoding="utf8") == "Earlier file" and warnings


def test_held_booth_keys_do_not_restart_recording_or_stamp_extra_lines():
    calls = []
    window = SimpleNamespace(toggle_record=lambda: calls.append("record"), toggle_play=lambda: calls.append("play"),
                             stamp_lyric=lambda: calls.append("stamp"))
    for key in (Qt.Key_R, Qt.Key_Space, Qt.Key_T):
        for repeat in (False, True, True):
            event = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, "", repeat)
            assert MainWindow._tele_key(window, event)
    assert calls == ["record", "play", "stamp"]


def test_space_at_punch_end_finalizes_pending_take_before_new_playback():
    calls = []
    window = SimpleNamespace(engine=SimpleNamespace(playing=False, recording=True, take_audition=None),
                             _typing=lambda *args: False, _busy=False, _audition_preparing=lambda: False,
                             beatmaker=SimpleNamespace(stage=SimpleNamespace(isVisible=lambda: False)),
                             stop=lambda: calls.append("stop"), _start=lambda record: calls.append("start"))
    MainWindow.toggle_play(window)
    assert calls == ["stop"]


def test_singers_sharing_a_name_record_to_separate_lanes_with_independent_racks(studio):
    people = people_panel.default_people()
    for person in people[1:]:
        person.update(name="Sam", enabled=True, armed=True, rack=[new_instance("gain", gain_db=4.)])
    people[2]["print_fx"] = True
    window = SimpleNamespace(state=studio, engine=SimpleNamespace(people=people),
                             timeline=SimpleNamespace(rebuild=lambda: None))
    assert people_panel.setup_recording(window)
    first, second = window._rec_tracks.values()
    assert first.id != second.id and first.name != second.name
    people_panel.save_takes(window, {p["id"]: [(0, np.full(4800, val, np.float32))]
                                    for p, val in zip(people[1:], (.1, .2))})
    assert [fx["id"] for fx in first.fx] == ["gain"]
    assert first.fx[0]["uid"] != people[1]["rack"][0]["uid"]
    assert not second.fx
    for lane, level in zip((first, second), (.1, .2)):
        assert len(lane.clips) == 1
        np.testing.assert_allclose(studio.project.render_track_dry(lane)[1], level, atol=1e-6)
    people[1]["armed"] = False
    assert people_panel.setup_recording(window)
    assert window._rec_tracks == {people[2]["id"]: second}
    assert not first.armed and second.armed


def test_singer_routing_survives_renames_and_distinguishes_printed_takes(studio, tmp_path):
    people = people_panel.default_people()
    for person, name in zip(people[1:3], ["Alex", "Sam"]):
        person.update(name=name, enabled=True, armed=True, rack=[new_instance("gain", gain_db=3.)])
    win = SimpleNamespace(state=studio, engine=SimpleNamespace(people=people))
    old = studio.project.add_track("Alex Vocal")
    assert people_panel.setup_recording(win)
    alex = win._rec_tracks["singer1"]
    sam = win._rec_tracks["singer2"]
    assert alex is old
    alex.name, alex.volume_db = "Kept by vocalist", -7.
    path = studio.project.save(tmp_path/"Session.sibproj")
    studio.set_project(Project.open(path))
    people[2]["enabled"] = False
    people[1]["name"] = "Sam"
    assert people_panel.setup_recording(win)
    assert win._rec_tracks["singer1"].id == alex.id
    assert win._rec_tracks["singer1"].volume_db == -7.
    people[1]["print_fx"] = True
    assert people_panel.setup_recording(win)
    printed = win._rec_tracks["singer1"]
    assert not printed.fx and printed.id not in {sam.id, alex.id}
    assert not studio.project.track(alex.id).armed
    people[1]["print_fx"] = False
    assert people_panel.setup_recording(win)
    assert win._rec_tracks["singer1"].id == alex.id
    assert not printed.armed and len(studio.project.vocal_tracks()) == 3
    # Duplicates stay independent even when reordered ahead of the singer.
    win._cur = lambda: win._rec_tracks["singer1"]
    clone = MainWindow.duplicate_track(win)
    assert not clone.recording_person and not clone.input_printed
