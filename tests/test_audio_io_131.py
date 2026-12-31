"""Meter the actual printed files and avoid copying full-length clean stems."""
import inspect
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core import audio_io as audio


def tone(sr=44100, seconds=3):
    t = np.arange(sr*seconds)/sr
    return np.column_stack([.45*np.sin(freq*t*2*np.pi) for freq in (440., 330.)]).astype(np.float32)


def test_project_float_never_clips_or_makes_a_discarded_pcm_copy(tmp_path, monkeypatch):
    def forbidden(data):
        raise AssertionError("float stems have headroom")
    x = tone(seconds=1)*3
    path = tmp_path/"Full level.wav"
    monkeypatch.setattr(audio, "_bounded", forbidden)
    audio.save_audio(path, x, 44100, "float")
    loaded, sr = audio.load_audio(path)
    assert sr == 44100
    assert np.array_equal(loaded, x)
    assert loaded.max() > 1.3


def test_fixed_point_export_only_copies_an_over_and_leaves_the_mix_alone(tmp_path):
    x = tone(seconds=1)
    assert audio._bounded(x) is x
    x[10] = 1.6, -1.55
    before = x.copy()
    path = tmp_path/"Headroom.wav"
    audio.save_audio(path, x, 44100, 24)
    result, rate = audio.load_audio(path)
    assert rate == 44100
    np.testing.assert_allclose(result, np.clip(x, -1., 1.), atol=1.3e-7)
    assert np.array_equal(x, before)


@pytest.mark.parametrize("sr,requested,actual", [(44100, 320, 320), (48000, 192, 192), (24000, 320, 160)])
def test_mp3_rate_matches_the_request_at_supported_sample_rates(tmp_path, monkeypatch, sr, requested, actual):
    if (not audio.sf or "bitrate_mode" not in inspect.signature(audio.sf.write).parameters
            or "MP3" not in audio.sf.available_formats()):
        pytest.skip("soundfile without MP3 bitrate control")
    monkeypatch.setattr(audio, "find_ffmpeg", lambda: None)
    path = tmp_path/"Take – grün.mp3"
    x = tone(sr)
    audio.save_audio(path, x, sr, mp3_kbps=requested)
    y, rate = audio.load_audio(path)
    assert rate == sr and y.shape == x.shape
    # Include headers and one encoder frame of padding in the tolerance.
    assert path.stat().st_size*8/3000 == pytest.approx(actual, rel=.05)
    assert np.corrcoef(y[:, 1], x[:, 1])[0, 1] > .98


def test_without_soundfile_no_wav_is_disguised_as_flac_and_ffmpeg_receives_packed_float(tmp_path, monkeypatch):
    monkeypatch.setattr(audio, "sf", None)
    monkeypatch.setattr(audio, "find_ffmpeg", lambda: "ffmpeg")
    x = tone(seconds=1)[::2, ::-1]
    assert not x.flags.c_contiguous
    def encode(cmd, *, input, **kwargs):
        assert cmd[cmd.index("-b:a")+1] == "256k"
        assert isinstance(input, memoryview)
        assert np.array_equal(np.frombuffer(input, dtype=np.float32).reshape(-1, 2), x)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(audio.subprocess, "run", encode)
    audio.save_audio(tmp_path/"take.mp3", x, 22050, mp3_kbps=256)
    missing = tmp_path/"take.flac"
    with pytest.raises(RuntimeError, match="soundfile"):
        audio.save_audio(missing, x, 22050)
    assert not missing.exists()
