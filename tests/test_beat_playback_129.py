"""The audio device owns playback time, even during a background remix."""
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.beatgen import compare, engine as E
from sib_studio.gui import beat_playback
from sib_studio.gui.beat_playback import BeatPlayback


def render(player, n):
    out = np.full((n, 2), np.nan, dtype="f")
    running = player.write(out)
    assert np.isfinite(out).all()
    return out, running


@pytest.mark.parametrize("rate", (8000, 44100, 96000))
def test_remix_and_seek_keep_one_cursor_and_no_step_between_blocks(rate):
    n = round(rate*.006)
    frames = np.arange(rate, dtype="f") / rate
    mix = np.column_stack((frames, -frames))
    new = mix + np.float32(.5)
    original = mix.copy()
    player = BeatPlayback(mix, rate)
    head, running = render(player, 1000)
    assert running and player.position == 1000
    np.testing.assert_array_equal(head, mix[:1000])
    player.replace(new)
    # A device callback can be shorter than the crossfade.
    transition = np.concatenate([render(player, k)[0] for k in (3, n//3, n)])
    stop = 1000+len(transition)
    assert player.position == stop
    np.testing.assert_array_equal(transition[0], mix[1000])
    np.testing.assert_array_equal(transition[n:], new[1000+n:stop])
    diff = transition[:, 0]-mix[1000:stop, 0]
    assert np.all(np.diff(diff) >= -1.e-6)
    assert np.diff(diff).max() < 1./n
    # A completed render between a seek and a callback keeps the seek.
    player.replace(new, seek=4000)
    player.replace(mix)
    transition, _ = render(player, n+3)
    np.testing.assert_array_equal(transition[0], new[stop])
    np.testing.assert_array_equal(transition[-3:], mix[4000+n:4003+n])
    np.testing.assert_array_equal(mix, original)


def test_rotated_section_has_only_one_seam_and_can_change_mix_during_a_wrap():
    sr = 16000
    mix = np.random.default_rng(90).normal(0., .08, (3670, 2)).astype("f")
    lo, hi = 530, 3101
    first = hi-217
    full = compare.section_loop(mix, sr, lo, hi, first)
    player = BeatPlayback(mix, sr, first, (lo, hi))
    clip, running = render(player, len(full)*2)
    assert running and player.position == first
    assert not clip[0].any()
    np.testing.assert_array_equal(clip[25:len(full)], full[25:])
    np.testing.assert_array_equal(clip[len(full):], full)
    render(player, 206)
    player.replace(mix*.5, (lo, hi))
    new, _ = render(player, 250)
    assert player.position == lo+239
    assert not np.any(new[10:12])
    place = compare.section_loop(mix*.5, sr, lo, hi, hi-11)
    np.testing.assert_array_equal(new[100:], place[100:250])
    player.replace(mix, None)
    next_block, _ = render(player, 500)
    np.testing.assert_array_equal(next_block[-100:], mix[lo+639:lo+739])


def test_clock_accounts_for_device_queue_and_stays_put_during_a_stall(monkeypatch):
    now = [131.]
    monkeypatch.setattr(beat_playback.time, "monotonic", lambda: now[0])
    y = np.full((1277, 2), .42, "f")
    player = BeatPlayback(y, 10000, 1000, (100, 1100))
    assert player.audible_frame() == 1000
    assert player.write(np.empty((240,2),"f"), latency=.012)
    assert player.audible_frame() == 1000
    now[0] += .020
    assert player.audible_frame() == 1080
    now[0] += .007
    assert player.audible_frame() == 150
    now[0] += 2.
    assert player.audible_frame() == player.position == 240
    player.replace(y, None, seek=1200)
    out, running = render(player, 256)
    assert not running and player.ended and player.stopped.is_set()
    assert player.position == len(y) and not out[77:].any()
    now[0] += 1.
    assert player.audible_frame() == 1277
    assert not render(player, 32)[0].any()


@pytest.mark.parametrize("size", (1, 32, 128, 512, 2048))
def test_pause_drops_the_current_signal_to_zero_within_one_callback(size):
    y = np.full((4000,2), -.5, "f")
    player = BeatPlayback(y, 44100)
    render(player, 128)
    player.release()
    block, running = render(player, size)
    assert not running and player.stopped.is_set()
    assert not block[-1].any()
    if size > 1:
        assert block[0,0] == -.5
    assert np.all(np.diff(block, axis=0) >= 0.)


@pytest.fixture
def panel(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path/"options.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import beatmaker_panel as ui, audio_engine
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    streams = []

    class Output:
        def __init__(self, **kw):
            streams.append(self)
            self.args = kw
            self.active = self.closed = False

        def start(self):
            self.active = True

        def feed(self, count):
            out = np.empty((count, 2), "f")
            try:
                self.args["callback"](out, count, None, None)
            except StopIteration:
                self.active = False
            return out

        def stop(self):
            self.active = False

        def close(self):
            self.closed = True

    device = SimpleNamespace(OutputStream=Output, CallbackStop=StopIteration, stop=lambda: None)
    monkeypatch.setattr(ui, "sd", device)
    monkeypatch.setattr(audio_engine, "sd", device)
    view = ui.BeatMakerPanel(StudioState())
    engine = audio_engine.AudioEngine()
    engine.configure(sr=48000, out_device=7, blocksize=128)
    view.win = SimpleNamespace(engine=engine)
    view.show()
    view.sr = 12000
    view.plan = E.make_plan("country instrumental", seed=304, length="loop8", bpm=120)
    view.mix = np.full((16*view.sr, 2), .2, "f")
    view._unit_proc_stems = {"melody": view.mix}
    view.stems = {}
    view.scrubber.set_plan(view.plan, 16.)
    try:
        yield view, streams, ui
    finally:
        view.stop()
        view.close()
        view.deleteLater()
        app.processEvents()


def test_new_idea_releases_only_the_settings_the_preset_supplied(panel):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    view, _, _ = panel
    before = view.plan
    spec = next(p for p in E.BEAT_PRESETS if p["name"].endswith("Event horizon"))
    view.apply_preset(spec)
    view.idea.setFocus()
    QTest.keyClick(view.idea, Qt.Key_End)
    QTest.keyClicks(view.idea, ", fast hats")
    assert view.bpm.value() == 146 and view.flow_combo.currentData() == "late"
    view.swing_slider.setValue(23)
    view.idea.selectAll()
    QTest.keyClicks(view.idea, "country ballad at 82.5 bpm")
    opts = view._options()
    assert opts["style"] is None and opts["mood"] is None and opts["bpm"] is None
    assert opts["swing"] == .23 and opts["flow"] == "auto" and opts["glide"] is None
    p = E.make_plan(**opts, seed=231)
    assert p["style"] == "country" and p["bpm"] == 82.5 and p["playing"]["country"] == "brushes"
    view.apply_preset(spec)
    view.idea.selectAll()
    view.idea.insert("late night R&B with triplet hats")
    assert view.bpm.value() == 0 and view.mood.currentData() is None
    view.apply_preset(spec)
    view.length.setCurrentIndex(view.length.findData("loop8"))
    view.preset_picker.activated.emit(1)
    assert view.bpm.value() == 0 and view.idea.text() == spec["idea"]
    assert view.length.currentData() == "loop8" and view.plan is before


def test_session_seed_can_repeat_the_same_selection_as_a_phone(panel):
    from mobile import studio
    from sib_studio.core.beatgen import workstation
    view, _, _ = panel
    view.idea.clear()
    view.seed_box.setText("0")
    view._fill_blank_idea()
    assert view.idea.text() == studio.compose({"options": {"seed": 0}})[0]["idea"]
    view.idea.setText("Trap instrumental with a deep sliding 808")
    view.direction_combo.setCurrentIndex(view.direction_combo.findData("haze"))
    opts = view._options()
    assert opts["seed"] == 0 and opts["brain"] is None and opts["direction"] == "haze"
    desktop = workstation.compose(True, **opts)
    phone = studio.compose({"options": opts, "takes": True})
    for a,b in zip(desktop, phone, strict=True):
        assert a["session_seed"] == b["session_seed"] == 0
        assert a["seed"] == b["seed"] and a["effect"] == b["effect"]
        assert E.arrange(a) == E.arrange(b)
    view.surprise()
    assert "seed" not in view._options() and view._options()["brain"] is view.brain
    assert view.direction_combo.currentData() is None


def test_written_chords_and_notes_are_safe_when_declining_replacement(panel, monkeypatch):
    view, _, ui = panel
    view.plan = E.apply_note_edits(view.plan, {k:view.plan[k] for k in ("chords", "melody")})
    asked, jobs = [], []
    def decline(*args):
        asked.append(args)
        return ui.QMessageBox.No
    monkeypatch.setattr(ui.QMessageBox, "question", decline)
    monkeypatch.setattr(view, "_run_partial_update", lambda *args: jobs.append(args))
    view._step_chord(5, -1)
    view._set_chord_quality(5, "sus4")
    view.reroll("melody")
    assert len(asked) == 3 and not jobs
    assert all(q[-1] == ui.QMessageBox.No for q in asked)
    assert all("bar 6" in q[2] for q in asked[:2])
    monkeypatch.setattr(ui.QMessageBox, "question", lambda *_: ui.QMessageBox.Yes)
    view._set_chord_quality(5, "sus4")
    view.reroll("melody")
    assert [row[1] for row in jobs] == ["chords", "melody"]


def test_country_writers_in_the_chords_picker_generate_editable_charts(panel):
    view, _, _ = panel
    view.idea.setText("Texas shuffle with fiddle")
    view.length.setCurrentIndex(view.length.findData("loop8"))
    for writer in ("country_classic", "country_turn"):
        view.prog_combo.setCurrentIndex(view.prog_combo.findData(writer))
        opts = view._options()
        assert opts["progression"] == writer
        p = E.make_plan(**opts, seed=2360)
        assert p["style"] == "country" and p["playing"]["country"] == "shuffle"
        assert p["design"]["country_changes"] == writer and not p["fixed_harmony"]
        assert ("country_harmony" in p["design"]) == (writer == "country_turn")


def test_hat_menu_follows_the_take_and_changes_only_the_drum_bus(panel, monkeypatch):
    view, _, _ = panel
    view._sync_band(view.plan)
    assert not view.hat_menu.menuAction().isVisible()
    view.plan = E.make_plan("hazy trap with triplet hi-hats", seed=511)
    view._sync_band(view.plan)
    assert view.hat_menu.menuAction().isVisible() and view.hat_actions["triplets"].isChecked()
    def apply(label, changed, update, parts):
        assert changed == "drums" and parts == ["drums"]
        view.plan = update(view.plan)
        view._sync_band(view.plan)
    monkeypatch.setattr(view, "_run_partial_update", apply)
    assert view.hat_timing_menu.isEnabled() and view.hat_timing_actions["auto"].isChecked()
    view.hat_timing_actions["ahead"].trigger()
    assert E.hi_hats.timing(view.plan) == "ahead"
    view.hat_actions["off"].trigger()
    assert not view.hat_timing_menu.isEnabled()
    view.hat_actions["triplets"].trigger()
    assert view.hat_timing_menu.isEnabled() and view.hat_timing_actions["ahead"].isChecked()
    assert view.roll_pitch_menu.isEnabled()
    view.roll_pitch_actions["down"].trigger()
    assert E.hi_hats.tuning(view.plan) == "down"
    assert view.roll_pitch_actions["down"].isChecked()
    view.hat_actions["sixteenths"].trigger()
    assert E.hi_hats.style(view.plan) == "sixteenths"
    assert not view.roll_pitch_menu.isEnabled() and E.hi_hats.tuning(view.plan) == "flat"
    assert view.hat_actions["sixteenths"].isChecked() and not view.hat_actions["triplets"].isChecked()
    view.hat_actions["fast"].trigger()
    assert view.roll_pitch_menu.isEnabled() and view.roll_pitch_actions["down"].isChecked()
    view._sync_band(dict(view.plan, density="original"))
    assert not view.hat_menu.isEnabled()
    view._sync_band(dict(view.plan, edited_parts=["drums"]))
    assert not view.hat_menu.menuAction().isVisible()


def test_reverb_menu_follows_the_singer_and_restores_a_bypassed_effect(panel, monkeypatch):
    view, _, _ = panel
    p = E.make_plan("psychedelic trap, sung hook and shimmer reverb, no echo on drums", seed=4320)
    view.plan = p
    view._sync_sends(p)
    assert view.send_masks["dry"]["counter"].text() == "Vocals"
    assert view.send_masks["no_echo"]["drums"].isChecked()
    assert view.room_actions["auto"].isChecked() and view.send_actions["duck"].isChecked()
    def apply(label, changed, update, parts):
        assert changed is None and parts == []
        view.plan = update(view.plan)
        view._sync_sends(view.plan)
    monkeypatch.setattr(view, "_run_partial_update", apply)
    view.send_masks["dry"]["chords"].trigger()
    assert view.send_masks["dry"]["chords"].isChecked()
    assert not view.effect_actions["shimmer"].isEnabled()
    assert "bypassed" in view.effect_menu.title()
    view.room_actions["hall"].trigger()
    assert view.room_actions["hall"].isChecked() and not view.room_actions["auto"].isChecked()
    view.send_masks["dry"]["chords"].trigger()
    assert view.effect_actions["shimmer"].isEnabled()
    assert "bypassed" not in view.effect_menu.title()
    view.send_actions["octave"].trigger()
    assert not view.effect_actions["shimmer"].isEnabled()
    assert view.plan["effect"] == p["effect"]
    view._sync_sends(E.make_plan("country instrumental", seed=4334))
    assert view.send_masks["dry"]["counter"].text() == E.PART_LABEL["counter"]
    assert not any(a.isChecked() for items in view.send_masks.values() for a in items.values())


def test_effect_controls_keep_the_print_when_rerouting_and_changing_modes(panel,monkeypatch):
    view, _, _ = panel
    view.plan = E.make_plan("full hazy trap beat with granular piano only in hooks",seed=194)
    view._sync_sends(view.plan)
    def apply(label, changed, update, parts):
        assert changed is None and not parts
        view.plan = update(view.plan)
        view._sync_sends(view.plan)
    monkeypatch.setattr(view,"_run_partial_update",apply)
    assert view.print_actions["placement"]["hooks"].isChecked()
    assert view.print_actions["amount"][100].isChecked()
    view.print_actions["amount"][50].trigger()
    view.print_actions["placement"]["outside"].trigger()
    view.effect_actions["off"].trigger()
    assert not view.print_menus["amount"].isEnabled()
    view.effect_actions["slices"].trigger()
    assert view.print_menus["placement"].isEnabled()
    assert view.print_actions["placement"]["outside"].isChecked()
    assert view.print_actions["amount"][50].isChecked()
    assert view.plan["effect"]["amount"] == 50
    view._sync_sends(E.make_plan("after hours",length="loop",seed=7))
    assert not view.print_menus["placement"].isEnabled()


def test_fit_kick_menu_uses_the_new_take_without_a_drum_reroll(panel, monkeypatch):
    view, _, _ = panel
    p = E.make_plan("rap beat with a melodic 808", seed=9254, length="loop8")
    view._sync_band(p)
    assert not view.follow_kicks.isVisible()
    view.plan = E._reroll(p, "melody", None, 896)
    view._sync_band(view.plan)
    assert view.follow_kicks.isVisible()

    def apply(label, changed, update, parts):
        assert changed == "drums" and parts == ["drums", "bass"]
        view.plan = update(view.plan)
        view._sync_band(view.plan)

    monkeypatch.setattr(view, "_run_partial_update", apply)
    view.follow_kicks.trigger()
    assert view.plan["rhythm"] == p["rhythm"] and not view.follow_kicks.isVisible()


def test_808_menu_changes_only_the_bass_and_keeps_written_notes(panel, monkeypatch):
    view, _, _ = panel
    view._sync_band(view.plan)
    assert not view.sub_menu.menuAction().isVisible()
    view.plan = E.make_plan("late-night rap with a deep 808", seed=513)
    view._sync_band(view.plan)
    assert view.sub_menu.menuAction().isVisible() and view.sub_actions["round"].isChecked()
    assert view.low_808.isEnabled() and view.low_808.isChecked()
    assert view.sub_harmonics.isEnabled() and view.sub_harmonics.isChecked()

    def apply(label, changed, update, parts):
        assert changed == "bass" and parts == ["bass"]
        view.plan = update(view.plan)
        view._sync_band(view.plan)

    monkeypatch.setattr(view, "_run_partial_update", apply)
    view.sub_harmonics.trigger()
    assert not E.sub_bass.harmonics(view.plan) and not view.sub_harmonics.isChecked()
    view.sub_harmonics.trigger()
    view.sub_actions["driven"].trigger()
    assert not view.sub_harmonics.isEnabled() and not view.sub_harmonics.isChecked()
    view.sub_actions["punch"].trigger()
    assert view.sub_harmonics.isEnabled() and view.sub_harmonics.isChecked()
    view.sub_actions["driven"].trigger()
    assert view.sub_actions["driven"].isChecked() and not view.sub_actions["round"].isChecked()
    assert E.sub_bass.voice(view.plan) == "driven"
    view.low_808.trigger()
    assert not E.sub_bass.low(view.plan)
    assert view.melodic_808.isEnabled()
    before = E.sub_bass.melodic(view.plan)
    view.melodic_808.trigger()
    assert view.melodic_808.isChecked() == E.sub_bass.melodic(view.plan) != before
    view.plan = E.apply_note_edits(view.plan, {"bass": [(0., 4., 39, 103, 31)]})
    view._sync_band(view.plan)
    assert not view.low_808.isEnabled() and view.sub_actions["driven"].isEnabled()
    assert not view.melodic_808.isEnabled() and not view.melodic_808.isChecked()
    view._sync_band(E.set_texture(view.plan, False))
    assert not view.sub_actions["round"].isEnabled()
    assert not view.sub_harmonics.isEnabled()


def test_pre_hook_menu_preserves_the_hook_and_follows_the_part_selection(panel, monkeypatch):
    view, _, _ = panel
    p = E.make_plan("atmospheric rap instrumental, 4-bar pre-hook", seed=4325, flow="auto")
    view.plan = p
    view._sync_band(p)
    action = view.songcraft_actions["pre_hook_theme"]
    assert action.isVisible() and action.isEnabled() and action.isChecked()
    assert action.text() == "Shape the pre-hook"
    events = []

    def apply(label, changed, update, parts):
        assert changed is None and parts == []
        view.plan = update(view.plan)
        view._sync_band(view.plan)
        events.append(E.arrange(view.plan)[0])

    monkeypatch.setattr(view, "_run_partial_update", apply)
    action.trigger()
    assert not action.isChecked()
    action.trigger()
    assert action.isChecked() and view.plan == p
    assert {"melody"} <= E.score_changes(*events) <= {"melody", "chords"}
    for source in (dict(p, length="loop"), dict(p, edited_parts=["melody"]),
                   E.voices.change(p, "refrain")):
        view._sync_band(source)
        assert not action.isVisible() and not action.isChecked()
    view._sync_band(E.deserialize_plan(E.serializable_plan(p)))
    assert action.isVisible() and action.isChecked()
    changes = view.songcraft_actions["pre_hook_changes"]
    assert changes.text() == "Vary pre-hook chords" and changes.isVisible() and changes.isChecked()
    initial = E.song_chords(p)
    changes.trigger()
    assert not changes.isChecked() and action.isChecked() and E.song_chords(view.plan) != initial
    changes.trigger()
    assert changes.isChecked() and view.plan == p
    view._sync_band(E.update_chord_bar(p, 0, degree=3))
    assert not changes.isVisible() and not changes.isChecked()
    view._sync_band(p)
    vocal = view.songcraft_actions["vocal_lift"]
    assert not vocal.isVisible()
    view.plan = E.voices.change(p,"duet")
    view._sync_band(view.plan)
    assert not action.isVisible() and vocal.isVisible() and vocal.isEnabled() and not vocal.isChecked()
    vocal.trigger()
    assert vocal.isChecked() and view.plan["design"]["vocal_lift"] == 1
    view._sync_band(E.deserialize_plan(E.serializable_plan(view.plan)))
    assert vocal.isVisible() and vocal.isChecked()
    vocal.trigger()
    assert not vocal.isChecked() and view.plan == E.voices.change(p,"duet")


def test_hook_backing_menu_plays_the_same_take_and_disappears_for_written_chords(panel, monkeypatch):
    view, _, _ = panel
    p = E.make_plan("country instrumental", seed=6600, length="auto_song", flow="auto")
    view.plan = p
    view._sync_band(p)
    action = view.songcraft_actions["hook_comp"]
    assert action.text() == "Vary hook accompaniment" and action.isVisible() and action.isChecked()
    def apply(label, changed, update, parts):
        assert changed is None and parts == []
        old = view.plan
        view.plan = update(old)
        assert E.score_changes(E.arrange(old)[0], E.arrange(view.plan)[0]) == {"chords"}
        view._sync_band(view.plan)
    monkeypatch.setattr(view, "_run_partial_update", apply)
    action.trigger()
    assert not action.isChecked() and view.songcraft_actions["hook_dynamics"].isChecked()
    action.trigger()
    assert action.isChecked() and view.plan == p
    view._sync_band(E.apply_note_edits(p, {"chords":p["chords"]}))
    assert not action.isVisible() and not action.isChecked()


def test_ending_menu_keeps_the_hook_and_leaves_a_sung_ending_alone(panel, monkeypatch):
    view, _, _ = panel
    p = E.make_plan("country instrumental with fiddle", seed=6600, length="auto_song", flow="auto")
    view.plan = p
    view._sync_band(p)
    action = view.songcraft_actions["outro_theme"]
    assert action.text() == "Shape the ending" and action.isVisible() and action.isChecked()
    def apply(label, changed, update, parts):
        assert changed is None and parts == []
        old = view.plan
        view.plan = update(old)
        assert E.pattern_for_editing(old)["melody"] == E.pattern_for_editing(view.plan)["melody"]
        assert E.arrange(old)[0]["melody"] != E.arrange(view.plan)[0]["melody"]
        view._sync_band(view.plan)
    monkeypatch.setattr(view, "_run_partial_update", apply)
    action.trigger()
    assert not action.isChecked() and view.songcraft_actions["hook_dynamics"].isChecked()
    action.trigger()
    assert action.isChecked() and view.plan == p
    view._sync_band(E.make_plan("slow R&B with a wordless duet", seed=6600, length="auto_song"))
    assert not action.isVisible() and not action.isChecked()


def test_playing_edits_follow_the_cursor_and_paused_remixes_never_restart(panel, monkeypatch):
    view, streams, ui = panel
    jobs = []
    monkeypatch.setattr(ui, "run_task", lambda fn, done, *rest: jobs.append((fn, done)))
    monkeypatch.setattr(E, "master_from_processed", lambda *a, **kw: np.full_like(view.mix, .45))
    view.play()
    stream, = streams
    assert stream.args["device"] == 7 and stream.args["samplerate"] == 12000
    assert not view.win.engine.playing and not view.win.engine.recording
    stream.feed(500)
    view._remix()
    assert view.play_btn.isEnabled() and view._play_row[1].isEnabled()
    assert view.scrubber.isEnabled() and not view.part_sliders["melody"].isEnabled()
    fn, done = jobs.pop()
    stream.feed(360)
    done(fn(None))
    assert view.part_sliders["melody"].isEnabled()
    out = stream.feed(1000)
    assert len(streams) == 1 and view._playback.position == 1860
    assert out[0,0] == np.float32(.2) and out[-1,0] == np.float32(.45)
    view.jump_to_section(1, 9.1)
    stream.feed(120)
    assert view._playback.position == round(9.1*view.sr)+120
    view.loop_btn.setChecked(True)
    stream.feed(120)
    assert view._playback.position == round(9.1*view.sr)+240
    assert len(streams) == 1
    view._remix()
    fn, done = jobs.pop()
    view.play_btn.click()
    paused = view._seek_s
    assert 9.1 <= paused < 9.13
    done(fn(None))
    assert len(streams) == 1 and stream.closed and not view._playing
    assert view._seek_s == paused
    view._remix()
    fn, done = jobs.pop()
    done(fn(None))
    assert len(streams) == 1 and view._seek_s == paused
    view.toggle_play()
    assert len(streams) == 2
    assert view._playback.position == round(paused*view.sr)
    view.hide()
    assert streams[-1].closed and not view._playing


def test_song_transport_is_exclusive_and_device_failures_close_the_stream(panel, monkeypatch):
    view, streams, ui = panel
    messages = []
    monkeypatch.setattr(view, "_status", messages.append)
    view.win.engine.playing = True
    view.play()
    assert not streams and not view._playing
    view.win.engine.playing = False
    view.play(start_s=15.999)
    assert streams[-1].active
    streams[-1].feed(128)
    view._tick_playhead()
    assert view._seek_s == 0. and not view._playing and streams[-1].closed
    view.play()
    streams[-1].active = False
    view._tick_playhead()
    assert not view._playing and streams[-1].closed
    assert "output device" in messages[-1]
    def failed(_):
        raise RuntimeError("disconnected")
    monkeypatch.setattr(ui.sd.OutputStream, "start", failed)
    view.play()
    assert not view._playing and streams[-1].closed and "disconnected" in messages[-1]
