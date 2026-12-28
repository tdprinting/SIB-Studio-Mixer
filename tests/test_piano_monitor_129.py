"""Hear real piano roll notes without writing an edit into the song."""
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, singing, sounds


def pattern(idea="country instrumental with fiddle, acoustic guitar and banjo"):
    return E.pattern_for_editing(E.make_plan(idea, length="loop8", seed=2207, flow="auto",
                                            bpm=117.25, swing=.14))


@pytest.mark.parametrize("instrument", ("live:solo", "live:banjo", "live:steelgtr", "live:pedalsteel",
                                        "synth:tapekeys", "synth:prism", "synth:drift"))
def test_key_uses_its_recorded_or_synthetic_part_and_preserves_velocity(instrument, monkeypatch):
    p = pattern()
    p["sounds"] = dict(p["sounds"], melody=instrument)
    original = deepcopy(p)
    calls = []
    render = sounds.render_notes

    def track(sound, notes, *args, **kw):
        calls.append((sound, notes))
        return render(sound, notes, *args, **kw)

    monkeypatch.setattr(sounds, "render_notes", track)
    quiet, loud = [E.audition_notes(p, "melody", [(11, 1, 64, velocity)], 16000)
                   for velocity in (45, 109)]
    assert p == original
    assert [name for name, _ in calls] == [instrument, instrument]
    assert [notes[0][2:] for _, notes in calls] == [(64, 45), (64, 109)]
    assert quiet.shape == loud.shape == (9440, 2)
    assert np.isfinite(loud).all() and np.max(abs(loud)) <= .80001
    assert not loud[-1].any() and 0. < np.std(quiet) < np.std(loud)


def test_scrolled_window_keeps_the_original_attack_and_phase_of_a_sustained_slide():
    p = pattern("atmospheric rap beat with deep 808")
    p["sounds"] = dict(p["sounds"], bass="synth:808")
    sr = 16000
    notes = [(56., 12., 34, 86, 41), (73., 6.5, 41, 75, None)]
    full = E.audition_notes(p, "bass", notes, sr, start=0., length=128)
    second = E.audition_notes(p, "bass", notes, sr, start=64., length=64)
    a = round(64*(15./p["bpm"])*sr)
    segment = full[a:]
    assert len(segment) == len(second) and np.std(second[:2000]) > .01
    # Level trim is by excerpt. The shape of the held slide should be identical.
    assert np.corrcoef(second[50:, 0], segment[50:, 0])[0, 1] > .999999
    assert not second[0].any()
    assert E.audition_notes(p, "bass", notes, sr, start=0., length=32) is None
    assert E.audition_notes(p, "bass", [], sr) is None
    with pytest.raises(ValueError):
        E.audition_notes(p, "bass", notes, sr, start=65., length=64)


def test_sampled_808_only_plays_with_its_kit_and_single_key_uses_the_glide():
    p = pattern("dark rap beat with sub bass")
    p["sounds"] = dict(p["sounds"], drums="kit:ref", bass="synth:808")
    sr = 16000
    time = np.arange(sr*3)/sr
    samples = {"808": np.sin(2*np.pi*55*time).astype("f"), "808_midi": 33}
    key = [(0., 2., 33, 92, 45)]
    a = E.audition_notes(p, "bass", key, sr, samples=samples)
    fixed = E.audition_notes(p, "bass", [(0., 2., 33, 92, None)], sr, samples=samples)
    normal = E.audition_notes(p, "bass", key, sr)
    q = dict(p, sounds=dict(p["sounds"], drums="kit:trap"))
    np.testing.assert_array_equal(E.audition_notes(q, "bass", key, sr, samples=samples), normal)
    assert np.std(a-fixed) > .01 and np.std(a-normal) > .01


@pytest.mark.parametrize("part,role", [("country ballad with sung refrain", "lead"),
                                      ("psychedelic trap with vocal chops", "cut")])
def test_audition_sings_the_requested_note_without_rewriting_the_singer(part, role, monkeypatch):
    p = pattern(part)
    assert singing.modern(p)
    # Rerolling a different part can leave the singer with an independent seed.
    p["vocal_hook"] = dict(p["vocal_hook"], seed=451, muted=["lead"])
    original = deepcopy(p)
    took = []

    def perform(plan, events, step, seconds, sr, **kwargs):
        took.append((plan, events))
        return np.full((round(seconds*sr), 2), .1, dtype="f")

    monkeypatch.setattr(singing, "render", perform)
    monkeypatch.setattr(singing, "BANK", SimpleNamespace(is_file=lambda: True))
    E.audition_notes(p, "counter", [(0., 2., 64, 95)], 16000)
    assert p == original
    (plan, events), = took
    assert plan["vocal_hook"]["seed"] == p["vocal_hook"]["seed"]
    assert plan["vocal_hook"]["muted"] == []
    assert len(events) == 1 and events[0][2:] == (64, 95, role)


@pytest.fixture
def roll(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.beat_pianoroll import BeatPianoRollWidget
    app = QApplication.instance() or QApplication([])
    changes, played = [], []
    widget = BeatPianoRollWidget(changes.append)
    widget.resize(1020, 600)
    widget.show()
    p = pattern()
    p["melody"] = [(4.1875, 1.45325, 64, 87), (10., .66, 65, 77)]
    widget.load_plan(p)
    widget.canvas.preview = lambda *a: played.append(a)
    app.processEvents()
    try:
        yield widget, played, changes
    finally:
        widget.close()
        widget.deleteLater()
        app.processEvents()


def mouse(pos):
    from PySide6.QtCore import Qt
    return SimpleNamespace(position=lambda: pos, button=lambda: Qt.LeftButton,
                           modifiers=lambda: Qt.AltModifier)


def test_note_selection_listens_without_taking_over_the_generated_part(roll):
    widget, played, changes = roll
    canvas = widget.canvas
    for n in canvas.notes_by_part["melody"]:
        click = mouse(canvas._note_rect(n).center())
        assert canvas.M(click.position().y()) == n[2]
        canvas.mousePressEvent(click)
        canvas.mouseReleaseEvent(click)
    assert len(played) == 2 and [entry[2][0][2] for entry in played] == [64, 65]
    assert not widget._dirty_parts and not widget.apply_btn.isEnabled()
    widget.apply_changes()
    assert not changes
    widget.hbar.setValue(9)
    widget.aud_btn.click()
    assert played[-1][1:] == ("melody", canvas.export_tuples(), 36., 64)


def test_vertical_drag_keeps_performed_timing_and_pending_edits_survive_a_busy_render(roll):
    from PySide6.QtCore import QPointF
    widget, played, changes = roll
    canvas = widget.canvas
    note = canvas.notes_by_part["melody"][0]
    start = canvas._note_rect(note).center()
    move = mouse(start - QPointF(0, canvas._row_h()*2))
    canvas.mousePressEvent(mouse(start))
    canvas.mouseMoveEvent(move)
    canvas.mouseReleaseEvent(move)
    assert canvas.export_tuples()[0] == (4.1875, 1.45325, 66, 87)
    assert played[-1][2][0][2] == 66
    assert widget.apply_btn.isEnabled() and widget._dirty_parts == {"melody"}
    widget._on_apply_part = lambda *_: False
    widget.apply_btn.click()
    assert widget._dirty_parts == {"melody"} and widget.apply_btn.isEnabled()
    widget._on_apply_part = changes.append
    widget.apply_btn.click()
    assert changes == [{"melody": canvas.export_tuples()}]
    assert not widget._dirty_parts and not widget.apply_btn.isEnabled()
