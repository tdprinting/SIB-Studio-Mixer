import json
import pytest
from sib_studio.core.project import Project, Track
from sib_studio.core.lyric_transfer import lyric_project, import_sheet


def test_phone_sheet_preserves_cues_when_changing_rate(tmp_path):
    project = Project("Song", 48000, folder=str(tmp_path))
    project.tracks.append(Track("Private vocal"))
    project.lyrics.update(text="[Hook]\nA line", concept="home", timings={"1": 96000},
                          section_bars={"0": 8}, rhyme_mode="all", bars_per_line=1.5)
    exported = lyric_project(project)
    assert not exported["tracks"] and not exported["files"]
    path = tmp_path / "Lyrics.sibproj"
    project._write_snapshot(path, exported)
    assert Project.open(path).lyrics == project.lyrics
    sheet = import_sheet(json.loads(path.read_text(encoding="utf8")), 44100)
    assert sheet["timings"] == {"1": 88200}
    assert sheet["section_bars"] == {"0": 8}
    assert sheet["bars_per_line"] == 1.5
    assert sheet["rhyme_mode"] == "all"
    assert sheet["concept"] == "home"
    with pytest.raises(ValueError):
        import_sheet(dict(exported, sr=0), 44100)
    with pytest.raises(ValueError):
        import_sheet(dict(exported, lyrics={}), 44100)
