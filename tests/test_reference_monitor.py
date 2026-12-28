import numpy as np
import pytest

from sib_studio.core import analysis, reference
from sib_studio.core.effects import new_instance
from sib_studio.core.project import Project
from sib_studio.core.realtime import LiveRack
from sib_studio.gui.audio_engine import AudioEngine


def _tone(sr, seconds, level, hz=220):
    time = np.arange(round(sr * seconds)) / sr
    return (level * np.sin(2 * np.pi * hz * time)).astype(np.float32)


def _take(engine, frames):
    block = np.empty((frames, 2), np.float32)
    engine._out_cb(block, frames, None, None)
    assert engine.callback_errors == 0, engine.error
    return block


def test_reference_level_uses_selected_excerpt_and_dry_or_master_path(tmp_path, monkeypatch):
    sr = 16000
    project = Project("Reference", sr, folder=str(tmp_path))
    vocal = project.add_track("Vocal")
    vocal.volume_db, vocal.pan = 0, 0
    vocal.fx = [new_instance("gain", gain_db=6)]
    project.master_volume_db = -6
    project.master_fx = [new_instance("gain", gain_db=4)]
    test_audio = np.r_[_tone(sr, 1, .03), _tone(sr, 1, .12)]
    project.add_clip_from_array(vocal, test_audio, 0, "Mix")
    chosen = project.add_track("Chosen", "reference")
    other = project.add_track("Other reference", "reference")
    chosen.mute = chosen.solo = True
    project.add_clip_from_array(chosen, _tone(sr, 2, .2), sr // 2, "Chosen")
    project.add_clip_from_array(other, _tone(sr, 4, .85, 294), 0, "Other")

    media = reference.render_audio(project, chosen)
    assert media.offset == sr // 2 and media.end == sr * 5 // 2
    assert [vocal] == project.audible_tracks()
    assert [name for name, _ in project.stems(0, sr)] == ["Vocal"]
    project.invalidate()
    view = reference.snapshot(project)
    vocal.volume_db = -12  # simultaneous edits cannot change the worker's input
    span = sr, sr * 2
    mixed = reference.prepare_monitor(view, media, span, 0, "mix")
    dry = reference.prepare_monitor(view, media, span, 0, "dry")
    master = view.mixdown(0, sr * 2)
    monkeypatch.setattr(view, "mixdown", lambda *a, **kw: pytest.fail("The current master buffer can be reused"))
    mastered = reference.prepare_monitor(view, media, span, 0, "master", master_buffer=master)

    assert mixed.gain_db == pytest.approx(20 * np.log10(.12 / .2), abs=0.05)
    assert dry.gain_db == pytest.approx(mixed.gain_db - 6, abs=0.05)
    assert mastered.gain_db == pytest.approx(mixed.gain_db + 4, abs=0.05)
    assert mastered.mix_lufs == pytest.approx(mastered.reference_lufs, abs=.01)
    assert not project._render_cache  # the measurement runs on an isolated view


def test_reference_peak_reserve_and_missing_overlap_have_safe_levels(tmp_path):
    sr = 8000
    project = Project("Headroom", sr, folder=str(tmp_path))
    mix = project.add_track("Mix")
    mix.fx = []
    project.add_clip_from_array(mix, _tone(sr, 2, .8), 0)
    track = project.add_track("Reference", "reference")
    project.add_clip_from_array(track, np.r_[_tone(sr, 2, .025), _tone(sr, 1, 1.02)], 0)
    media = reference.render_audio(project, track)
    matched = reference.prepare_monitor(project, media, (0, sr), 0, "mix")
    assert matched.mix_lufs > matched.reference_lufs + 10
    no_overlap = reference.prepare_monitor(project, media, (sr * 8, sr * 9), 0, "mix")
    original = reference.prepare_monitor(project, media, None, 0, "original")
    assert no_overlap.mix_lufs is None and original.mix_lufs is None
    assert no_overlap.gain_db == original.gain_db == matched.gain_db
    assert analysis.true_peak_db(media.samples * matched.gain, sr) == pytest.approx(-1.02, abs=.005)
    with pytest.raises(InterruptedError):
        reference.render_audio(project, track, cancel=lambda: True)


def test_reference_crossfades_on_top_of_master_preview_with_an_unchanged_playhead():
    engine = AudioEngine()
    engine.configure(sr=8000)
    engine.master_buffer = np.full((1000, 2), .24, np.float32)
    engine.master_gain = .5
    engine.stop_at = 1000
    engine.pos = 200
    engine.playing = True
    media = reference.ReferenceAudio(100, np.full((600, 2), -.3, np.float32), 0)
    source = reference.ReferenceMonitor(media, -6.020599913279624)
    fade = engine._reference_fade
    engine.set_reference_monitor(source)
    switch = _take(engine, fade + 20)
    assert engine.pos == 220 + fade
    assert switch[0, 0] == pytest.approx(.12 + (-.15 - .12) / fade)
    assert np.all(np.diff(switch[:fade, 0]) < 0)
    np.testing.assert_allclose(switch[fade - 1:], -.15, atol=1e-7)
    assert engine.master_buffer[0, 0] == pytest.approx(.24)
    engine.set_reference_monitor(None)
    switch_back = _take(engine, fade + 16)
    assert np.all(np.diff(switch_back[:fade, 0]) > 0)
    np.testing.assert_allclose(switch_back[fade - 1:], .12, atol=1e-7)


def test_reference_preserves_live_rack_queue_and_keeps_playing_past_the_mix(monkeypatch):
    sr = 8000
    engine = AudioEngine()
    engine.configure(sr=sr, blocksize=128)
    rack = LiveRack(sr, [new_instance("gain", gain_db=6)])
    sample = np.full((512, 2), .1, np.float32)
    engine.set_tracks([dict(id="vocal", off=0, data=sample, pan=0, volume_db=0, rack=rack, audible=True)])
    engine.stop_at = len(sample)
    monkeypatch.setattr(engine.runner, "_run", lambda stop: None)
    monkeypatch.setattr(engine, "_open", lambda **kwargs: None)
    media = reference.ReferenceAudio(0, np.full((960, 2), -.2, np.float32), 0)
    source = reference.ReferenceMonitor(media, 0)
    engine.set_reference_monitor(source)
    engine.play(0)
    try:
        queue = engine.runner._queue
        routes = engine.tracks
        while queue.produced < 128:
            engine.runner._produce(queue)
        np.testing.assert_allclose(_take(engine, 128), -.2)
        assert queue.consumed == 128 and engine.tracks is routes
        engine.set_reference_monitor(None)
        while queue.produced < 256:
            engine.runner._produce(queue)
        np.testing.assert_allclose(_take(engine, 128)[-1], .1 * 10 ** (6 / 20), atol=1e-6)

        engine.set_reference_monitor(source)
        engine.seek(900)
        np.testing.assert_allclose(_take(engine, 80)[60:], 0.0)
        assert engine.pos == media.end and not engine.playing

        engine.play(0)
        engine.recording = True  # recording never monitors the reference
        engine._reset_transport()
        take = _take(engine, 32)
        assert np.all(take >= 0)
    finally:
        engine.stop()
