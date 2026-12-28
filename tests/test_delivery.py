"""Export meters read the delivered file and canceled writes protect previous mixdowns."""
from pathlib import Path

import numpy as np
import pytest

from sib_studio.core import analysis, delivery
from sib_studio.core.audio_io import load_audio
from sib_studio.core.effects import new_instance
from sib_studio.core.project import Project


def _hot_mix(sr=44100):
    samples = np.arange(sr // 2, dtype=np.float32)
    return np.sin(2 * np.pi * (1000 / sr) * samples) * 1.25


@pytest.mark.parametrize(("extension", "depth"), [(".wav", 16), (".flac", 24), (".mp3", 24)])
def test_export_reports_encoded_loudness_and_respects_true_peak(tmp_path, extension, depth):
    if extension == ".mp3":
        from sib_studio.core.audio_io import find_ffmpeg, sf
        if not find_ffmpeg() and (sf is None or "MP3" not in sf.available_formats()):
            pytest.skip("No MP3 encoder is available")
    path = tmp_path / ("Verified mix" + extension)
    report = delivery.write_mix(path, _hot_mix(), 44100, depth, ceiling=-2)
    saved, sr = load_audio(path)
    assert report["sample_rate"] == sr and report["seconds"] == len(saved) / sr
    assert report["true_peak"] == pytest.approx(analysis.true_peak_db(saved, sr), abs=1e-6)
    assert report["lufs"] == pytest.approx(analysis.integrated_lufs(saved, sr), abs=1e-6)
    assert report["true_peak"] <= -1.995 and report["gain_db"] < 0
    assert list(tmp_path.iterdir()) == [path]


def test_unprotected_integer_and_float_exports_meter_the_actual_samples(tmp_path):
    mix = _hot_mix()
    integer = delivery.write_mix(tmp_path / "Integer.wav", mix, 44100, 16)
    floating = delivery.write_mix(tmp_path / "Float.wav", mix, 44100, "float")
    assert floating["true_peak"] > integer["true_peak"] + 1
    assert any("full scale before encoding" in message for _, message in integer["lines"])
    assert not any("full scale before encoding" in message for _, message in floating["lines"])


def test_cancel_after_encoding_keeps_previous_file(tmp_path, monkeypatch):
    path = tmp_path / "Mix.wav"
    path.write_bytes(b"existing mixdown")
    written = False
    save = delivery.save_audio

    def write_then_cancel(*args):
        nonlocal written
        save(*args)
        written = True

    monkeypatch.setattr(delivery, "save_audio", write_then_cancel)
    with pytest.raises(InterruptedError):
        delivery.write_mix(path, _hot_mix(), 44100, 24, cancel=lambda: written)
    assert path.read_bytes() == b"existing mixdown" and list(tmp_path.iterdir()) == [path]


def test_stem_pack_rebuilds_premaster_and_keeps_dry_clips_unpanned(tmp_path):
    p = Project("Hook", sr=8000, folder=str(tmp_path / "Project"))
    lead = p.add_track("Lead", style="Raw (no effects)")
    double = p.add_track("lead", style="Raw (no effects)")
    p.add_track("Empty", style="Raw (no effects)")
    muted = p.add_track("Muted", style="Raw (no effects)")
    muted.mute = True
    tone = _hot_mix(8000) * 0.2
    clip = p.add_clip_from_array(lead, tone, 750)
    clip.gain_db = -2.0
    clip.fade_in = 100
    p.add_clip_from_array(double, tone * 0.6, 500)
    p.add_clip_from_array(muted, tone, 0)
    lead.fx = [new_instance("gain", gain_db=3.0)]
    lead.volume_db, lead.pan = -4.0, -0.85
    lead.automation = [[600, -3.0], [2500, -8.0]]
    lead.sends["delay"] = -8.0
    p.master_volume_db = -5.0
    start, end = 600, 6500
    source = tmp_path / "Hook.wav"
    with delivery.stage_stems(source, p, start, end, processed=True, dry=True, bit_depth="float") as pack:
        folder = Path(pack.publish())
        assert pack.count == 5
    assert {f.name for f in (folder / "Processed").glob("*.wav")} == {"Lead.wav", "lead (2).wav", "Delay bus.wav"}
    processed = [load_audio(f)[0] for f in (folder / "Processed").glob("*.wav")]
    assert all(stem.shape == (end - start, 2) for stem in processed)
    np.testing.assert_allclose(sum(processed), p.mixdown(start, end, master=False), atol=1e-7)
    dry_lead, sr = load_audio(folder / "Dry" / "Lead.wav")
    assert sr == p.sr and not dry_lead[:150].any()
    np.testing.assert_array_equal(dry_lead[150:150 + clip.length], p.render_clip(clip))
    assert "samples 600–6500" in (folder / "Stem notes.txt").read_text(encoding="utf-8")


def test_stem_pack_keeps_earlier_exports_and_removes_canceled_staging(tmp_path, monkeypatch):
    p = Project("Hook", sr=8000, folder=str(tmp_path / "Project"))
    track = p.add_track("Lead", style="Raw (no effects)")
    p.add_clip_from_array(track, _hot_mix(8000), 0)
    source = tmp_path / "Hook.wav"
    earlier = tmp_path / "Hook_stems"
    earlier.mkdir()
    old = earlier / "Previous.wav"
    old.write_bytes(b"previous")
    args = (source, p, 0, 4000)
    options = dict(processed=False, dry=True)
    with pytest.raises(ValueError, match="32-bit float"):
        with delivery.stage_stems(*args, **options, bit_depth=24):
            pytest.fail("A clipped PCM stem was staged")
    with delivery.stage_stems(*args, **options, bit_depth="float") as pack:
        folder = Path(pack.publish())
    assert folder.name == "Hook_stems (2)" and old.read_bytes() == b"previous"
    assert np.max(np.abs(load_audio(folder / "Dry" / "Lead.wav")[0])) > 1.2
    save = delivery.save_audio
    canceled = False

    def write_then_cancel(*args):
        nonlocal canceled
        save(*args)
        canceled = True

    monkeypatch.setattr(delivery, "save_audio", write_then_cancel)
    with pytest.raises(InterruptedError):
        with delivery.stage_stems(*args, **options, bit_depth="float", cancel=lambda: canceled):
            pytest.fail("A canceled pack was staged")
    assert not any(tmp_path.glob(".sib-stems-*")) and not (tmp_path / "Hook_stems (3)").exists()
