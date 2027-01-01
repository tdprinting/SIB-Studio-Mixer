"""Real desk controls, a deferred worker, no device playback or user settings."""
from copy import deepcopy
from types import SimpleNamespace as NS

import pytest

from sib_studio.core.beatgen import director_moves as moves, engine, flow_coach, word_room
from sib_studio.core.project import Clip, Project


@pytest.fixture
def desk(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    from PySide6.QtWidgets import QApplication, QMessageBox
    from sib_studio.gui import direction_desk as ui, lyrics_panel, flow_panel
    from sib_studio.gui.state import StudioState

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(lyrics_panel, "run_task", lambda *args: None)
    monkeypatch.setattr(flow_panel, "run_task", lambda *args: None)
    state = StudioState()
    project = Project("Sheet", sr=48000, folder=str(tmp_path))
    project.bpm = 120.
    project.lyrics.update(text="[Hook]\nOne word\n\n[Hook]\n{0.5} Private line", timings={"1": 0, "4": 1176000})
    plan = dict(title="Test <b>beat</b>", seed=7, style="trap", bpm=120., swing=0., mixer={}, gains={})
    sections = [("Hook",4,.9,{"melody","counter"}), ("Verse",8,.8,{"melody"}), ("Hook",4,1,{"melody","counter"})]
    score = dict(melody=[(0,1,66,98),(2,1,64,98)], counter=[(196,1,67,80),(198,1,69,85)],
                 bass=[], drums=[], chords=[])
    monkeypatch.setattr(engine, "sections", lambda _: sections)
    monkeypatch.setattr(engine, "arrange", lambda _: (deepcopy(score), 16))
    chart = flow_coach.snapshot(plan)
    track = project.add_track("Beat", "beat")
    track.clips.append(Clip("beat", 0, 32*48000))
    project.beat_flow = flow_coach.bind(chart, ["beat"])
    state.set_project(project)
    panel = lyrics_panel.LyricsPanel(state)
    changes, questions, auditions = [], [], []
    host = NS(plan=plan, sr=24000, take_index=1, _render_gen=8, _busy_now=False, state=state,
              win=NS(lyrics=panel), _unit_proc_stems=NS(flow=chart), _playing=False, _take_ref=None,
              _gains=lambda: {}, _mixer=lambda: {}, _can_audition=lambda: True,
              _hear_direction=auditions.append, stop=lambda: None,
              _run_partial_update=lambda label, part, apply, lanes: changes.append(apply(plan)),
              sequencer=NS(has_pending=lambda: False), pianoroll=NS(has_pending=lambda _: False))
    host._sec_widgets = [(name, energy, NS(currentData=lambda n=n: n),
                          {part: NS(isChecked=lambda on=part in parts: on) for part in engine.PARTS})
                         for name, n, energy, parts in sections]
    host.drop_combo, host.final_drop_combo = NS(currentData=lambda: .5), NS(currentData=lambda: None)
    host.tape_stop_chk, host.intro_sweep_chk = NS(isChecked=lambda: False), NS(isChecked=lambda: True)

    def ask(box):
        assert box.textFormat() == Qt.PlainText
        assert box.standardButton(box.defaultButton()) == QMessageBox.Cancel
        questions.append(box.text())
        return QMessageBox.Yes

    def defer(fn, done, fail, progress, generation, kind, *args):
        task = NS(signals=object(), kind=kind, cancelled=False, request=args[1])
        task.finish = lambda: done(fn(task, generation, kind, *args))
        return task

    monkeypatch.setattr(ui, "run_task", defer)
    monkeypatch.setattr(QMessageBox, "exec", ask)
    monkeypatch.setattr(moves, "audition", lambda p, request, **kwargs: (request,))
    d = ui.DirectionDesk(host)
    d.show()
    d.passage.setCurrentText("Final hook")
    d.edit.setText("raise bass 1 dB")
    try:
        yield NS(d=d, p=project, h=host, panel=panel, track=track, changes=changes, questions=questions,
                 dialogs=QMessageBox, auditions=auditions, score=score)
    finally:
        for widget in (d, panel):
            widget.close()
            widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()


def test_full_desktop_check_compare_apply_and_undo(desk):
    d = desk.d
    original = deepcopy((desk.h.plan, desk.p.lyrics, desk.p.beat_flow, desk.p.dirty))
    d.lyric_check.click()
    prompt, = desk.questions
    assert all(s in prompt for s in ("Test <b>beat</b>", "Take 2", "16 bars", "120 BPM", "4/4", "0:00",
                                     "Final hook", "bars 13–16", "Sheet", "0:24.5")), prompt
    assert "Private" not in prompt and "Private" not in str(d._task.request)
    assert d._task.request[1]["rows"] == [[1,0,1], [4,1176000,.5]]
    d._task.finish()
    assert d._ready() and d.edit.text() == "Lower counter 2 dB in bar 13"
    assert "line 5" in d.result.text() and d.apply.isVisible() and not desk.changes
    d.preview.click()
    d._task.finish()
    assert desk.auditions == [(d.edit.text(),)] and not desk.changes
    d.apply.click()
    applied, = desk.changes
    assert applied["directions"]["moves"] == [dict(action="level", lane="counter", amount=-2, windows=[[12,13]])]
    assert moves.apply(applied, "Undo last direction") == desk.h.plan
    assert (desk.h.plan, desk.p.lyrics, desk.p.beat_flow, desk.p.dirty) == original


def test_zero_tap_and_dismiss_restore_previous_request(desk):
    d = desk.d
    d._choose_phrase("Hook · 1–4")
    d.check_lyrics()
    d._task.finish()
    assert d.edit.text() == "Lower melody 2 dB in bar 1"
    d.dismiss.click()
    assert d.edit.text() == "raise bass 1 dB" and not d._ready()
    assert not desk.changes


def test_do_not_promote_imported_taps_when_a_different_beat_is_exported(desk, monkeypatch):
    desk.p.lyrics["timings_need_sync"] = True
    desk.d.lyric_check.click()
    assert not desk.questions and not desk.d._task and "unverified clock" in desk.d.result.text()
    monkeypatch.setattr(desk.dialogs, "question", lambda *a: desk.dialogs.Yes)
    desk.panel._clear_sync()
    assert "timings_need_sync" not in desk.p.lyrics
    assert not desk.p.lyrics["timings"]


def test_cancel_and_reentrant_sheet_change_are_safe(desk, monkeypatch):
    d, box = desk.d, desk.dialogs
    monkeypatch.setattr(box, "exec", lambda _: box.Cancel)
    d.check_lyrics()
    assert not d._task and not d._ready() and d.edit.text() == "raise bass 1 dB"
    monkeypatch.setattr(box, "exec", lambda _: desk.p.lyrics["timings"].update({"4": 1180000}) or box.Yes)
    d.check_lyrics()
    assert not d._task and not d._ready() and "changed" in d.result.text()


@pytest.mark.parametrize("change", [
    lambda x: x.p.lyrics.update(timings={}),
    lambda x: x.p.lyrics.update(timings={"1":0,"4":0}),
    lambda x: x.p.lyrics.update(timings={"4":32*48000}),
    lambda x: setattr(x.p, "time_sig", 3),
    lambda x: setattr(x.p, "beat_offset_s", .00001),
    lambda x: setattr(x.p, "bpm", 120.001),
    lambda x: setattr(x.track.clips[0], "src_in", 5),
    lambda x: setattr(x.track.clips[0], "start", 1),
    lambda x: setattr(x.track.clips[0], "length", 100000),
    lambda x: setattr(x.track.clips[0], "muted", True),
    lambda x: setattr(x.track, "solo", True),
    lambda x: x.p.beat_flow.update(files=["another"]),
    lambda x: x.p.beat_flow.update(style="country"),
    lambda x: x.h.plan.update(_fallbacks={"melody": ()}),
    lambda x: setattr(x.h.pianoroll, "has_pending", lambda p: p == "chords"),
    lambda x: setattr(x.h.sequencer, "has_pending", lambda: True),
    lambda x: setattr(x.h, "_mixer", lambda: {"solo":["drums"]}),
    lambda x: setattr(x.h._sec_widgets[0][2], "currentData", lambda: 8),
    lambda x: setattr(x.h._sec_widgets[2][3]["counter"], "isChecked", lambda: False),
    lambda x: setattr(x.h.final_drop_combo, "currentData", lambda: 2),
])
def test_unsupported_clocks_backing_and_edits_offer_no_confirmation(desk, change):
    change(desk)
    desk.d.check_lyrics()
    assert not desk.questions and not desk.d._task and not desk.d._ready()
    assert desk.d.result.text() and not desk.changes


def test_wrong_passage_gives_a_specific_bar_without_moving_selection(desk):
    d = desk.d
    d._choose_phrase("Verse")
    d.check_lyrics()
    assert not desk.questions and not d._task and "bar 1." in d.result.text()
    assert d.passage.currentText() == "Verse"


@pytest.mark.parametrize("when", ["analysis", "before audition", "during audition", "commit"])
def test_a_changed_tap_cannot_play_or_apply_an_old_proposal(desk, when):
    d = desk.d
    d.check_lyrics()
    if when != "analysis":
        d._task.finish()
    if when == "during audition":
        d.hear()
    desk.p.lyrics["timings"]["4"] += 1
    if when in ("analysis", "during audition"):
        d._task.finish()
    elif when == "before audition":
        d.hear()
    else:
        d.commit()
    assert not d._ready() and not d._task and not desk.auditions and not desk.changes
    assert "changed" in d.result.text() and d.edit.text() == "raise bass 1 dB"


@pytest.mark.parametrize("change", [
    lambda x: setattr(x.h, "plan", dict(x.h.plan)),
    lambda x: setattr(x.h, "take_index", 2),
    lambda x: setattr(x.h, "_render_gen", 9),
    lambda x: setattr(x.h, "_gains", lambda: {"bass": .9}),
    lambda x: x.panel.edit.appendPlainText("New words"),
    lambda x: x.d.passage.setCurrentText("Hook"),
    lambda x: setattr(x.h.sequencer, "has_pending", lambda: True),
])
def test_recheck_take_words_and_passage_even_if_the_map_still_matches(desk, change):
    d = desk.d
    d.check_lyrics()
    d._task.finish()
    change(desk)
    d.commit()
    assert not d._ready() and not desk.changes and "changed" in d.result.text()


def test_manual_revision_and_no_cut_have_no_outstanding_confirmation(desk):
    d = desk.d
    d.check_lyrics()
    d._task.finish()
    d.edit.setText("raise melody 1 dB in bar 1")
    assert not d._ready() and d._lyrics is None
    d.check()
    d._task.finish()
    assert d._ready()
    desk.score["counter"].append((207,1,70,90))
    chart = flow_coach.snapshot(desk.h.plan)
    desk.h._unit_proc_stems.flow = chart
    desk.p.beat_flow = flow_coach.bind(chart, ["beat"])
    d.check_lyrics()
    d._task.finish()
    assert not d._ready() and d._lyrics is None and "beat 4" in d.result.text() and not desk.changes


def test_detached_timed_sheet_needs_same_map_and_explicit_confirmation(desk):
    desk.track.clips.clear()
    desk.d.check_lyrics()
    assert not desk.questions
    desk.p.lyrics["flow"] = flow_coach.clean_snapshot(desk.p.beat_flow)
    desk.d.check_lyrics()
    desk.d._task.finish()
    assert len(desk.questions) == 1 and desk.d._ready()
    desk.p.lyrics["flow"]["bars"][0][0] = 1
    desk.d.commit()
    assert not desk.changes


def test_proposal_uses_the_live_score_and_never_stacks(desk):
    d = desk.d
    d.check_lyrics()
    passage, draft = d._task.request
    previous = word_room.review(desk.h.plan, passage, draft)
    changed = moves.apply(desk.h.plan, previous["request"])
    assert "request" not in word_room.review(changed, passage, draft)
    desk.score["counter"].append((207,1,70,90))
    assert "request" not in word_room.review(desk.h.plan, passage, draft)


@pytest.mark.parametrize("flags", [
    dict(vocal_hook={"mode":"answer"}), dict(edited_parts=["counter"]),
    dict(_audition={"start":192}), dict(_skip_directions=True),
    dict(gains={"counter":0}), dict(mixer={"muted":["counter"]}), dict(mixer={"solo":["counter"]}),
])
def test_never_lower_vocal_written_or_unavailable_players(desk, flags):
    desk.d.check_lyrics()
    assert "request" not in word_room.review(dict(desk.h.plan, **flags), *desk.d._task.request)
