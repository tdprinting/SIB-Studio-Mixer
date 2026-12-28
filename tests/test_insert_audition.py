"""Compare the effect heard in preview with the signal path being measured."""
import numpy as np
import pytest

from sib_studio.core import analysis, dsp, effects, fx_audition, realtime
from sib_studio.core.project import Project
from sib_studio.gui.audio_engine import AudioEngine, TakeAudition


def test_insert_preview_keeps_earlier_slots_and_ignores_later_ones(tmp_path):
    sr = 44100
    p = Project("Insert audition", sr, folder=str(tmp_path))
    t = p.add_track("Lead")
    x = (0.2 * np.sin(2 * np.pi * 180 * np.arange(sr) / sr)).astype(np.float32)
    p.add_clip_from_array(t, x, 0)
    t.fx = [
        effects.new_instance("gain", gain_db=12),
        effects.new_instance("compressor", threshold_db=-33, ratio=6, auto_makeup=False),
        effects.new_instance("gain", gain_db=-48),
    ]
    span = (sr // 4, sr * 3 // 4)
    result = fx_audition.render_preview(p, "track", t, t.fx, 1, span)
    a, b = result.buffers
    assert a.shape == b.shape == (span[1] - span[0], 2)
    assert result.peak_reduction > 16
    assert analysis.integrated_lufs(a, sr) == pytest.approx(analysis.integrated_lufs(b, sr), abs=0.05)
    assert analysis.integrated_lufs(b, sr) > -55
    assert t.fx[0]["params"]["gain_db"] == 12 and t.fx[2]["params"]["gain_db"] == -48


def test_bus_and_master_previews_use_their_real_inputs(tmp_path):
    sr = 44100
    p = Project("Routed preview", sr, folder=str(tmp_path))
    t = p.add_track("Lead")
    t.fx_bypass = True
    t.pan = 1.0
    t.volume_db = -5.0
    t.sends["reverb"] = -9.0
    p.add_clip_from_array(t, np.full(sr, 0.4, np.float32), 0)
    gain = effects.new_instance("gain", gain_db=-12)
    p.sends["reverb"]["fx"] = [gain]
    p.master_fx = [gain]
    span = (sr // 4, sr // 2)
    send = p.render_send_input("reverb", *span)
    np.testing.assert_allclose(send, 0.4 * dsp.db_to_lin(-14), atol=1e-7)
    bus_preview = fx_audition.render_preview(p, "send:reverb", None, [gain], 0, span)
    master_preview = fx_audition.render_preview(p, "master", None, [gain], 0, span)
    bus_x, master_x = bus_preview.buffers[0], master_preview.buffers[0]
    assert bus_x.shape == master_x.shape == (span[1] - span[0], 2)
    np.testing.assert_array_equal(bus_x[:, 0], bus_x[:, 1])
    assert 0 < np.max(np.abs(master_x[:, 0])) < np.max(np.abs(master_x[:, 1]))


@pytest.mark.parametrize("effect", ["noise_reduction", "deesser"])
def test_removal_preview_is_unboosted_residual_even_with_persistent_ess_listen(tmp_path, effect):
    sr = 44100
    p = Project("Removal", sr, folder=str(tmp_path))
    t = p.add_track("Lead")
    rng = np.random.default_rng(3)
    x = (0.025 * rng.standard_normal(sr) + 0.17 * np.sin(2 * np.pi * 8000 * np.arange(sr) / sr)).astype(np.float32)
    p.add_clip_from_array(t, x, 0)
    t.fx = [effects.new_instance(effect, auto=False, mode="wide", listen=True, threshold_db=-15)]
    result = fx_audition.render_preview(p, "track", t, t.fx, 0, (0, sr))
    probe = effects.new_instance(effect, **t.fx[0]["params"])
    if effect == "deesser":
        assert t.fx[0]["params"]["listen"] is True
        probe["params"]["listen"] = False
        assert result.peak_reduction >= 4.0
    _, stereo = p.render_track_dry(t)
    expected = stereo - effects.process_chain(stereo, sr, [probe], p.ctx())
    expected = dsp.apply_fade(expected, round(sr * 0.004), round(sr * 0.004), "linear")
    np.testing.assert_allclose(result.buffers[2], expected, atol=1e-7)


def test_noise_reduction_and_capture_accept_sub_fft_selections():
    sr = 48000
    x = np.random.default_rng(5).standard_normal((170, 2)).astype(np.float32) * 0.02
    profile = dsp.capture_noise_profile(x, sr)
    assert profile.shape == (1025,)
    y = dsp.noise_reduction(x, sr, profile=profile)
    assert y.shape == x.shape and np.isfinite(y).all()


def test_live_rack_meter_leaves_audio_identical_and_only_reports_consumed_blocks():
    p = effects.new_instance("compressor", threshold_db=-35, ratio=4, auto_makeup=True)
    sr = 44100
    data = np.full((2048, 2), 0.4, np.float32)
    engine = AudioEngine()
    engine.configure(sr=sr)
    rack = realtime.LiveRack(sr, [p])
    plain = realtime.LiveRack(sr, [p])
    engine.set_tracks([dict(id="lead", off=0, data=data, volume_db=0, pan=0, audible=True, rack=rack)])
    runner = engine.runner
    runner.reposition(0, None)
    runner.watch_meter(("lead", p["uid"]))
    runner._produce(runner._queue)
    assert runner.read_meter() is None
    measured = runner._queue.fifo[0].wet["lead"]
    np.testing.assert_array_equal(measured, plain.process(data[:runner.block]))
    mix = np.empty((runner.block, 2), np.float32)
    assert runner.take(mix, engine.tracks)[0]
    assert runner.read_meter() > 14
    assert runner.read_meter() is None


def test_vocal_enhancer_blend_matches_offline_at_zero_and_mid_strength():
    rng = np.random.default_rng(12)
    x = rng.uniform(-0.3, 0.3, (4096, 2)).astype(np.float32)
    for amount in (0, 60, 100):
        effect = effects.new_instance("vocal_enhancer", amount=amount)
        expected = effects.process_chain(x, 48000, [effect])
        rack = realtime.LiveRack(48000, [effect])
        output = np.concatenate([rack.process(block) for block in np.split(x, 8)])
        np.testing.assert_allclose(output, expected, atol=1e-6)
        if amount == 0:
            np.testing.assert_array_equal(x, output)


def test_audio_preview_switches_to_removed_without_restarting_even_mid_ramp():
    buffers = tuple(np.full((5, 2), level, np.float32) for level in (0.8, 0.4, 0.1))
    player = TakeAudition(buffers, 1000, 0)
    output = np.empty((3, 2), np.float32)
    player.write(output)
    player.side = 1
    player.write(output)
    assert player.position == 1 and output[-1, 0] == pytest.approx(0.6)
    player.side = 2
    player.write(output)
    assert player.position == 4 and output[-1, 0] == pytest.approx(0.35)
    player.write(output)
    assert player.position == 2 and output[-1, 0] == pytest.approx(0.1)
