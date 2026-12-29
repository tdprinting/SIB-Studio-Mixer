"""Read-only vocal import and timing checks, using synthetic local assets only."""
import json
from pathlib import Path
import subprocess

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core import audio_io, vocal_source as V
from sib_studio.core.project import Marker, Project

SR = 8000


def make_song(folder):
    p = Project("Dry source", sr=SR, folder=str(folder))
    p.bpm, p.beat_offset_s, p.time_sig = 104.25, .135, 3
    p.key_root, p.key_scale = 7, "Minor"
    p.markers = [Marker(SR, "Start"), Marker(SR*8, "Hook", "section")]
    t = p.add_track("Lead")
    t.volume_db, t.pan = -27., .85
    p.add_track("Beat", kind="beat")
    p.add_track("Ref", kind="reference")
    p.add_track("Blank")
    tone = .3 * np.sin(np.arange(SR*10) * (2*np.pi*180 / SR))
    bottom = p.add_clip_from_array(t, tone.astype("f"), SR//2, "First")
    bottom.length -= 50
    bottom.src_in, bottom.fade_in, bottom.fade_out = 50, 123, 9000
    top = p.add_clip_from_array(t, np.full((SR, 2), [.2, -.1], np.float32), SR*8-900, "Chosen", take=3)
    top.is_comp, top.gain_db, top.fade_in, top.fade_out = True, -3.5, 1500, 1900
    muted = p.add_clip_from_array(t, np.full(1200, .6, np.float32), SR*8-200, "Alternative", take=2)
    muted.muted = True
    return p, t


def test_dry_track_matches_studio_across_chunk_boundary_and_both_sources(tmp_path, monkeypatch):
    p, t = make_song(tmp_path)
    path = Path(p.save())
    manifest = json.loads(path.read_text("utf8"))
    # Portable paths and unrelated effects must not invoke project setup or plug-ins.
    for entry in manifest["files"].values():
        entry["path"] = entry["path"].replace("/", "\\")
    manifest["tracks"][0]["fx"] = [{"id": "unavailable-plugin"}]
    path.write_text(json.dumps(manifest), "utf8")
    original = path.read_bytes()
    reference = p.render_track_dry(t, 0)[1]
    p.pool.cache.clear()
    monkeypatch.setattr(Project, "open", lambda *_: pytest.fail("Opened a studio session"))
    monkeypatch.setattr(p.pool, "get", lambda *_: pytest.fail("Touched the active audio pool"))
    rows = V.list_takes(p)
    assert rows == V.list_takes(path)
    assert [r.kind for r in rows] == ["track", "clip", "clip", "clip"]
    assert rows[0].track_id == t.id and rows[0].bpm == p.bpm
    assert [r.clip_id for r in rows[1:]] == [c.id for c in t.clips]
    assert "Comp" in rows[2].label and "muted" in rows[3].label and rows[3].muted
    for source, sr in ((p, SR), (path, 11025)):
        take = V.load_take(source, rows[0].id, sr=sr)
        assert take.id == rows[0].id and take.sr == sr and take.audio.dtype == np.float32
        assert take.audio.flags.c_contiguous and take.start_s == 0
        assert take.bpm == p.bpm and take.time_sig == 3 and take.beat_offset_s == .135
        assert (take.key_root, take.key_scale) == (7, "Minor")
        assert take.markers == ((1., "Start", "cue"), (8., "Hook", "section"))
        np.testing.assert_allclose(take.audio, audio_io.resample(reference, SR, sr), atol=2e-7)
    assert not p.pool.cache and not p.dirty and path.read_bytes() == original


def test_explicit_take_keeps_grid_ignores_other_layers_and_never_changes_cache(tmp_path):
    p, t = make_song(tmp_path)
    original = p.to_dict()
    for row, clip in zip(V.list_takes(p)[1:], t.clips):
        result = V.load_take(p, row.id, SR)
        np.testing.assert_allclose(result.audio, p.render_clip(clip), atol=1e-7)
        assert result.start_s == clip.start / SR
        assert result.beat_offset_s == pytest.approx(p.beat_offset_s-result.start_s)
        if clip.is_comp:
            assert result.markers == ((900/SR, "Hook", "section"),)
        assert not np.shares_memory(result.audio, p.pool.cache[clip.file_id])
    assert p.to_dict() == original and p.dirty
    t.mute = True
    assert all(item.muted for item in V.list_takes(p))
    t.clips.clear()
    with pytest.raises(ValueError, match="no longer"):
        V.load_take(p, row.id)


def test_keep_source_clock_with_mismatched_media_rate_and_trim(tmp_path):
    p, t = make_song(tmp_path)
    clip = t.clips[0]
    samples = np.sin(np.arange(14000)*.08).astype("f")*.2
    sf.write(p.pool.path(clip.file_id), samples, 11025, subtype="FLOAT")
    clip.src_in, clip.length = 1011, 5000
    p.pool.cache.clear()
    result = V.load_take(p, V.list_takes(p)[1].id, SR)
    np.testing.assert_allclose(result.audio, p.render_clip(clip), atol=1e-7)


def test_file_accepts_mono_and_rejects_empty_or_invalid(tmp_path):
    path = tmp_path / "My vocal.wav"
    samples = np.linspace(-.1, .1, SR, dtype="f")
    sf.write(path, samples, SR, subtype="FLOAT")
    [row] = V.list_takes(path)
    assert row.kind == "file" and row.duration_s == 1 and row.bpm is None
    result = V.load_take(path, row.id)
    assert result.audio.shape == (44100, 2) and result.name == path.stem
    assert result.key_root is None and result.markers == () and result.sr == 44100
    np.testing.assert_array_equal(result.audio[:, 0], result.audio[:, 1])
    for data, reason in ((np.zeros(400), "silent"), (np.array([.5, np.nan]), "invalid samples")):
        sf.write(path, data, SR, subtype="FLOAT")
        with pytest.raises(ValueError, match=reason):
            V.load_take(path, row.id)


@pytest.mark.parametrize("media", [
    "../outside.wav", "Audio/../outside.wav", r"Audio\..\outside.wav", r"Z:\private.wav",
    r"\\remote\share\secret.wav", "Audio/C:/secret.wav", "Audio/voice.wav:stream.wav", "Audio/con.wav",
])
def test_manifest_cannot_load_external_paths(tmp_path, monkeypatch, media):
    p, t = make_song(tmp_path)
    p.pool.files[t.clips[0].file_id]["path"] = media
    path = p.save()
    monkeypatch.setattr(sf, "SoundFile", lambda *_: pytest.fail("Attempted to read an external file"))
    with pytest.raises(ValueError, match="Audio folder"):
        V.load_take(path, V.list_takes(path)[1].id)


def test_missing_or_short_selected_media_never_returns_partial_audio(tmp_path):
    p, t = make_song(tmp_path)
    path = p.save()
    rows = V.list_takes(path)
    media = Path(p.pool.path(t.clips[1].file_id))
    media.unlink()
    with pytest.raises(ValueError, match="Audio folder"):
        V.load_take(path, rows[0].id)
    assert V.load_take(path, rows[1].id, SR).audio.shape == (t.clips[0].length, 2)
    sf.write(media, np.ones(100), SR)
    with pytest.raises(ValueError, match="missing"):
        V.load_take(path, rows[2].id)


def test_length_guard_includes_lead_in_and_still_allows_clip(tmp_path):
    p, t = make_song(tmp_path)
    t.clips[0].start = SR*V.MAX_SECONDS
    track, single, *_ = V.list_takes(p)
    with pytest.raises(ValueError, match="10 minutes.*individual clip"):
        V.load_take(p, track.id)
    assert V.load_take(p, single.id, SR).audio.shape[0] == t.clips[0].length


def test_direct_aac_voice_recording_uses_bounded_decoder(tmp_path, monkeypatch):
    exe = audio_io.find_ffmpeg()
    if not exe:
        pytest.skip("FFmpeg is optional for standalone AAC")
    path = tmp_path / "Phone voice.m4a"
    samples = (.1 * np.sin(np.arange(24000) * .12)).astype("<f4")
    subprocess.run([exe, "-nostdin", "-v", "error", "-filter_threads", "1",
                    "-f", "f32le", "-ar", "16000", "-ac", "1", "-i", "-",
                    "-threads", "1", "-c:a", "aac", str(path)],
                   input=samples.tobytes(), check=True, timeout=20,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    row, = V.list_takes(path)
    assert row.duration_s is None
    result = V.load_take(path, row.id, SR)
    assert result.audio.shape == (round(result.duration_s * SR), 2)
    assert result.duration_s == pytest.approx(1.5, abs=.08)
    monkeypatch.setattr(V, "MAX_SECONDS", 1)
    with pytest.raises(ValueError, match="individual clip"):
        V.load_take(path, row.id, SR)


def test_projects_never_delegate_media_to_external_decoders(tmp_path, monkeypatch):
    p, track = make_song(tmp_path)
    p.pool.files[track.clips[0].file_id]["path"] = "Audio/media.m4a"
    (tmp_path / "Audio" / "media.m4a").write_bytes(b"not an audio file")
    path = p.save()
    monkeypatch.setattr(audio_io, "find_ffmpeg", lambda: pytest.fail("Used a command on a project path"))
    with pytest.raises(ValueError, match="media unavailable"):
        V.load_take(path, V.list_takes(path)[1].id)
