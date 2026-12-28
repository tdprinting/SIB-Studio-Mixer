import numpy as np
import pytest

from sib_studio.core import dsp, eq, vocal_check
from sib_studio.core.effects import eq_bands_from_params, new_instance, process_chain, sanitize_instance
from sib_studio.core.fx_audition import render_eq_preview, render_insert_input
from sib_studio.core.project import Project, UndoStack
from sib_studio.core.realtime import LiveRack
from sib_studio.gui.audio_engine import TakeAudition


@pytest.mark.parametrize("sr", [8000, 48000])
def test_custom_filters_and_output_trim_match_live_render(sr):
    preset = new_instance("eq", bands=[
        dict(type="highpass", freq=72, order=1), dict(type="lowshelf", freq=110, q=.7, gain=-3),
        dict(type="peak", freq=1820, q=5.2, gain=9.5), dict(type="notch", freq=755, q=12),
        dict(type="highshelf", freq=4300, q=.9, gain=3.5), dict(type="lowpass", freq=9200, order=6),
        dict(type="bandpass", freq=1900, q=0.5, enabled=False),
    ], output_db=-3)
    x = np.random.default_rng(2).normal(0, .08, (5091, 2)).astype(np.float32)
    rack = LiveRack(sr, [preset])
    y = np.concatenate([rack.process(x[i:i + 512]) for i in range(0, len(x), 512)])
    np.testing.assert_allclose(y, process_chain(x, sr, [preset]), atol=2e-7)
    response = dsp.eq_response(sr, eq_bands_from_params(preset["params"]), np.geomspace(10, eq.max_frequency(sr), 300))
    assert np.isfinite(response).all()


def test_legacy_settings_seed_the_same_sound_and_custom_curve_survives_reopen_and_undo(tmp_path):
    p = Project("Saved Curve", sr=44100, folder=str(tmp_path))
    track = p.add_track("Verse")
    inst = new_instance("eq", hpf_slope="48 dB/oct", hpf_freq=77, air_gain=-4, lpf_on=True, lpf_freq=16123)
    track.fx = [inst]
    x = np.random.default_rng(13).normal(0, .05, (4096, 2)).astype(np.float32)
    p.add_clip_from_array(track, x, 800)
    legacy = p.render_track(track)[1]
    undo = UndoStack(p)
    undo.push("Edit Pro EQ")
    base = eq.normalize_bands(eq_bands_from_params(inst["params"]))
    inst["params"]["bands"] = base
    np.testing.assert_array_equal(legacy, p.render_track(track)[1])
    inst["params"]["bands"] = []
    np.testing.assert_allclose(x, p.render_track(track)[1][:len(x)])
    reopened = Project.open(p.save())
    assert reopened.track(track.id).fx[0]["params"]["bands"] == []
    undo.do_undo()
    assert p.track(track.id).fx[0]["params"]["bands"] is None
    np.testing.assert_array_equal(legacy, p.render_track(p.track(track.id))[1])
    entry = sanitize_instance({"id": "eq", "params": {"bands": [{"type": {}}, {"type": "peak", "freq": "nan"}]}})
    assert entry["params"]["bands"][0]["freq"] == 1000


def test_eq_preview_uses_insert_input_and_isolates_a_solo_band(tmp_path):
    sr = 12000
    p = Project("Solo Band", sr=sr, folder=str(tmp_path))
    track = p.add_track("Hook")
    inst = new_instance("eq", bands=[], output_db=0)
    track.fx = [new_instance("gain", gain_db=-6.0), inst]
    pos = np.arange(sr) / sr
    x = .14 * (np.sin(2 * np.pi * 300 * pos) + np.sin(2 * np.pi * 2500 * pos))
    p.add_clip_from_array(track, np.stack([x, -x], axis=1).astype(np.float32), 0)
    source = render_insert_input(p, "track", track, track.fx, 1, (2400, 9600))
    test_bands = [dict(type="peak", freq=300, gain=-12, q=5)]
    normal = render_eq_preview(source, sr, inst, test_bands, 0)
    solo = render_eq_preview(source, sr, inst, test_bands, 0, solo=0)
    freq, before, after = normal.spectra
    low, high = (np.argmin(abs(freq - f)) for f in (300, 2500))
    assert np.max(before) > -45  # opposite-phase channels retain their energy
    assert before[low] - after[low] == pytest.approx(12, abs=0.4)
    assert before[high] - after[high] < .2
    assert solo.spectra[2][high] - before[high] < -20
    np.testing.assert_allclose(normal.buffers[0][100:-100, 0], x[2500:9500] * dsp.db_to_lin(-6), atol=1e-7)
    assert inst["params"]["bands"] == []


def test_replacing_an_eq_preview_crossfades_without_restarting_the_excerpt():
    x = np.arange(7, dtype=np.float32)[:, None] * np.ones((1, 2), np.float32) * .01
    player = TakeAudition((x, x * 2), 1000, 1)
    first = np.empty((5, 2), np.float32)
    player.write(first)
    updated = x * 4
    player.replace_buffers((x, updated))
    assert player.buffers[1] is updated
    mixed = np.empty((8, 2), np.float32)
    player.write(mixed)
    idx = np.arange(5, 13) % 7
    np.testing.assert_allclose(mixed[:, 0], x[idx, 0] * (2 + 2 * np.minimum(np.arange(1, 9) / 6, 1)))
    assert player.position == 6


def test_vocal_check_tone_fixes_keep_custom_curves_and_apply_audible_correction(tmp_path):
    p = Project("Tone Coach", sr=24000, folder=str(tmp_path))
    track = p.add_track("Verse")
    custom = new_instance("eq", bands=[dict(type="peak", freq=970, gain=-6, q=4)])
    track.fx = [custom]
    time = np.arange(p.sr) / p.sr
    p.add_clip_from_array(track, (.3 * np.sin(2 * np.pi * 300 * time)).astype(np.float32), 0)
    _, before = p.render_track(track)
    assert vocal_check.apply_fix(p, track, {"type": "eq", "mud": -5}) == "EQ adjusted"
    _, after = p.render_track(track)
    assert track.fx[0] is custom and custom["params"]["bands"][0]["freq"] == 970
    assert track.fx[1]["params"]["mud_gain"] == -5
    assert np.max(np.abs(after[4000:8000])) < np.max(np.abs(before[4000:8000])) * .6
    vocal_check.apply_fix(p, track, {"type": "eq", "air": 3})
    assert len(track.fx) == 2 and track.fx[1]["params"]["air_gain"] == 3
