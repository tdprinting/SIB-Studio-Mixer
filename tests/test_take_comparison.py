"""Take audition and comping use the same timeline ranges and preserve earlier takes."""
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core import analysis, coach, dsp
from sib_studio.core.project import Clip, Project
from sib_studio.gui import audio_engine
from sib_studio.gui.features import FeatureMixin
from sib_studio.gui.state import StudioState


def test_shared_phrase_uses_intersection_and_requires_full_selection_coverage():
    a = Clip("a", 100, 600)
    b = Clip("b", 110, 550)
    assert coach.shared_phrase(a, b) == (110, 660)
    assert coach.shared_phrase(a, b, (540, 661)) is None
    assert coach.shared_phrase(a, b, (110, 660)) == (110, 660)
    assert coach.shared_phrase(a, a) is None
    assert coach.shared_phrase(a, Clip("c", 700, 200)) is None


def test_coach_rates_only_audio_inside_shared_selection(tmp_path, monkeypatch):
    project = Project("Coach range", 8000, folder=str(tmp_path))
    track = project.add_track("Lead")
    voice = np.full(9000, 0.2, np.float32)
    voice[:4000] = 1.0
    take = project.add_clip_from_array(track, voice, 0, "Source")
    full = project.add_clip_from_array(track, np.full(5000, 0.3, np.float32), 3500, "Second full take")
    project.add_clip_from_array(track, np.full(3000, 0.4, np.float32), 6000, "Partial take")
    comp = project.add_clip_from_array(track, voice, 0, "Comp")
    comp.is_comp = True
    calls = []

    def analyze(audio, sr, bpm, beat_offset, a4, start):
        peak = float(np.max(np.abs(audio)))
        calls.append((len(audio), start, peak))
        return {"score": peak, "rated": True}

    monkeypatch.setattr(coach, "analyze_take", analyze)
    results = coach.rank_takes(project, track, span=(4000, 8400))
    assert [clip.id for clip, _ in results] == [full.id, take.id]
    assert [call[:2] for call in calls] == [(4400, 4000), (4400, 4000)]
    assert [call[2] for call in calls] == pytest.approx([0.2, 0.3])


def test_coach_does_not_give_silent_or_too_short_takes_a_rating():
    assert not coach.analyze_take(np.zeros(8000, np.float32), 8000)["rated"]
    assert not coach.analyze_take(np.ones(700, np.float32), 8000)["rated"]


def test_preview_matches_loudness_and_keeps_the_original_takes(tmp_path):
    project = Project("Match", 44100, folder=str(tmp_path))
    track = project.add_track("Lead")
    tone = np.sin(np.arange(project.sr) * (2 * np.pi * 220 / project.sr)).astype(np.float32)
    a = project.add_clip_from_array(track, 0.6 * tone, 0, "A")
    b = project.add_clip_from_array(track, 0.1 * tone, 1000, "B")
    span = (4000, 41000)
    before = coach.phrase_audio(project, a, span)
    one, two = coach.compare_audio(project, (a, b), span)
    assert one.shape == two.shape == (37000, 2)
    assert analysis.integrated_lufs(one, project.sr) == pytest.approx(analysis.integrated_lufs(two, project.sr), abs=0.05)
    assert max(np.max(np.abs(one)), np.max(np.abs(two))) <= dsp.db_to_lin(-1)
    assert not np.any(one[[0, -1]]) and not np.any(two[[0, -1]])
    np.testing.assert_array_equal(coach.phrase_audio(project, a, span), before)
    silent = project.add_clip_from_array(track, np.zeros_like(tone), 0, "Silent")
    audible, silence = coach.compare_audio(project, (a, silent), span)
    assert analysis.integrated_lufs(audible, project.sr) > -25
    assert not silence.any()


def test_comp_commits_only_phrase_replaces_exact_range_and_round_trips(tmp_path):
    project = Project("Comp", 8000, folder=str(tmp_path))
    track = project.add_track("Lead")
    a = project.add_clip_from_array(track, np.full(800, 0.3, np.float32), 100, "Lower take")
    b = project.add_clip_from_array(track, np.full(850, -0.3, np.float32), 0, "Upper take")
    source_ids = {a.id, b.id}
    state = StudioState()
    state.set_project(project)
    studio = SimpleNamespace(
        state=state, engine=SimpleNamespace(recording=False), _busy=False, stop_take_audition=lambda: None,
    )
    span = (250, 500)
    before = project.render_track_dry(track, 0, 900)[1]
    FeatureMixin.use_take_for_phrase(studio, track.id, a.id, span)
    overlay = track.clips[-1]
    assert overlay.is_comp and overlay.file_id == a.file_id and overlay.src_in == 150
    assert {c.id for c in track.clips[:-1]} == source_ids
    after = project.render_track_dry(track, 0, 900)[1]
    np.testing.assert_array_equal(after[:250], before[:250])
    np.testing.assert_array_equal(after[500:], before[500:])
    np.testing.assert_array_equal(after[[250, 499]], before[[250, 499]])
    np.testing.assert_allclose(after[300:450], 0.3)

    FeatureMixin.use_take_for_phrase(studio, track.id, b.id, span)
    assert len(track.clips) == 3
    assert track.clips[-1].file_id == b.file_id
    assert state.undo.do_undo() == "Comp phrase"
    track = project.track(track.id)
    assert track.clips[-1].id == overlay.id
    assert state.undo.do_redo() == "Comp phrase"
    reopened = Project.open(project.save())
    assert reopened.tracks[0].clips[-1].is_comp
    assert reopened.tracks[0].clips[-1].file_id == b.file_id


def test_comp_retains_a_partial_source_fade_and_leaves_the_source_readable(tmp_path):
    project = Project("Faded", 8000, folder=str(tmp_path))
    track = project.add_track("Lead")
    source = project.add_clip_from_array(track, np.full(1000, 0.5, np.float32), 0, "Original")
    source.fade_in = 600
    source.gain_db = -3.0
    span = (100, 500)
    overlay = coach.make_phrase_comp(project, source, span)
    assert overlay.file_id != source.file_id and overlay.gain_db == 0.0
    rend = project.render_clip(overlay)
    expected = project.render_clip(source)[100:500]
    np.testing.assert_array_equal(project.pool.get(overlay.file_id), expected)
    np.testing.assert_array_equal(rend[overlay.fade_in:-overlay.fade_out], expected[overlay.fade_in:-overlay.fade_out])
    assert source.fade_in == 600 and source.gain_db == -3.0


def test_audition_switches_without_a_seek_and_wraps_a_short_phrase():
    a = np.repeat((np.arange(5, dtype=np.float32) / 10)[:, None], 2, axis=1)
    b = a + 0.5
    session = audio_engine.TakeAudition((a, b), 1000, 0)
    first = np.empty((2, 2), np.float32)
    session.write(first)
    np.testing.assert_array_equal(first, a[:2])
    session.side = 1
    mixed = np.empty((9, 2), np.float32)
    session.write(mixed[:4])
    session.write(mixed[4:])
    offsets = np.arange(2, 11) % 5
    expected = a[offsets, 0] + 0.5 * np.minimum(np.arange(1, 10) / 6, 1)
    np.testing.assert_allclose(mixed[:, 0], expected, atol=1e-6)
    assert session.position == 1


def test_take_audition_opens_only_the_studio_output(monkeypatch):
    opened = []

    class Output:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.active = False
            self.closed = False
            opened.append(self)

        def start(self):
            self.active = True

        def stop(self):
            self.active = False

        def close(self):
            self.closed = True

    monkeypatch.setattr(audio_engine, "sd", SimpleNamespace(OutputStream=Output))
    engine = audio_engine.AudioEngine()
    engine.configure(out_device=9, blocksize=128)
    engine.monitor = True
    samples = np.ones((64, 2), np.float32) * 0.25
    engine.start_take_audition((samples, samples * 2), 1)
    stream, = opened
    assert stream.kwargs["device"] == 9 and stream.kwargs["channels"] == 2
    assert not engine.playing and not engine.recording
    output = np.empty((128, 2), np.float32)
    stream.kwargs["callback"](output, len(output), None, None)
    np.testing.assert_array_equal(output, 0.5)
    engine.stop_input_meter()
    assert stream.active
    engine.stop()
    assert stream.closed and engine.take_audition is None
