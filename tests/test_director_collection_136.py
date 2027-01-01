"""Selecting a group of local songs never copies the sources into a beat."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core import audio_io
from sib_studio.core.beatgen import brain, reference, study_book
from sib_studio.gui import study_audio


class Compressed:
    samplerate = 8000
    channels = 2
    format = "MP3"

    def __init__(self, mono, advertised):
        self.frames = advertised
        self.mono = mono
        self.consumed = 0

    def read(self, count, dtype, always_2d):
        start = self.consumed
        data = self.mono[start:start+count]
        self.consumed += len(data)
        assert count <= 7*self.samplerate and always_2d
        return np.column_stack((data, data)).astype(dtype)


@pytest.mark.parametrize("frames", [0, 10, 48000, 48155, 57000, 96000, 96001, 119000])
@pytest.mark.parametrize("rate", [8000, 22050])
def test_mp3_uses_real_end_even_after_overlap(monkeypatch, frames, rate):
    monkeypatch.setattr(reference, "MAX_SECONDS", 12)
    m = np.sin(np.arange(frames)*.172).astype("float32")
    f = Compressed(m, frames+2104 if frames < 96000 else frames-4000)
    y, clipped = study_audio._mpeg(f, rate)
    assert clipped is (frames > 96000)
    assert len(y) == min(rate*12, frames*rate//8000)
    assert f.consumed == min(frames, 96001)
    if len(y):
        expected = audio_io.resample(m[:96001], 8000, rate)[:len(y), 0]
        np.testing.assert_allclose(y, expected, atol=1.e-6)


def guide(tempo=120):
    return dict(style="trap", bpm=tempo, grids=dict(kick=[.04*i for i in range(16)], hat=[.4, 0]*8),
                kit_profile=dict(kick=[1.1, -2.2], hand=[-6.1, 3., -12.4]),
                shape=dict(version=1, bars=[[4,5,6,6,0] for _ in range(16)],
                           sections=[[0,8,1,0],[8,8,2,1]]))


def test_study_reimport_upgrades_pulse_in_place_without_duplicates_or_eviction(tmp_path):
    record = brain.BeatBrain(str(tmp_path/"local.json"))
    assert study_book.change(record, "library", [guide(90+i) for i in range(48)]) == 48
    old = study_book.export_text(record)
    rows = study_book.guides(record)
    amended = rows[7] = {**rows[7], "hat_pulse": [1, 0, 2]}
    new = brain.BeatBrain(str(tmp_path/"fresh.json"))
    study_book.change(new, "library", [amended])
    incoming = study_book.export_text(new)
    record.data["ratings"] = 7
    assert study_book.change(record, "import", incoming, persist=True) == 1
    assert study_book.change(record, "import", incoming) == 0
    assert study_book.change(record, "import", old) == 0
    assert study_book.guides(record) == rows == study_book.guides(brain.BeatBrain(record.path))
    assert record.data["ratings"] == 7
    # Different measurements are never allowed to silently overwrite a study.
    new.data["guides"][0]["hat_pulse"] = [2, 2, 1]
    with pytest.raises(ValueError, match="48"):
        study_book.change(record, "import", study_book.export_text(new))
    assert study_book.guides(record) == rows


def test_collection_validates_and_limits_without_eviction(monkeypatch, tmp_path):
    record = brain.BeatBrain(str(tmp_path/"local.json"))
    assert study_book.change(record, "library", [guide(90+i) for i in range(47)]) == 47
    old = deepcopy(record.data)
    seen = []
    def audio(path, rate):
        seen.append(path)
        if path == "bad":
            raise ValueError
        return path, path == "overlimit"
    def measure(data, rate, progress, kit):
        assert kit is False
        row = guide(90 if data == "repeated" else 150)
        return dict(row, path="private", kit="audio", title="words"), {}
    monkeypatch.setattr(study_audio, "file_mono", audio)
    monkeypatch.setattr(study_audio, "measure", measure)
    src = ["bad", "overlimit", "repeated", "complete", "last"]
    rows, counts = study_audio.collection(src, study_book.guides(record))
    assert counts == dict(duplicate=1, skipped=2, remaining=1)
    assert seen == src[:-1] and rows == [guide(150)]
    assert study_audio.collection(src, [], cancelled=lambda: True) is None
    assert seen == src[:-1] and record.data == old
    assert study_book.change(record, "library", rows) == 1
    assert study_book.guides(record)[0] == guide(90)


def test_annotated_performance_keeps_private_cues_on_rescan(tmp_path):
    base = guide()
    chosen = deepcopy(base)
    chosen["staging"] = dict(version=1, kind="echo", cues=[[4, 4, "distant"]])
    chosen["shape"]["bars"][3][2] = 5
    book = brain.BeatBrain(str(tmp_path/"local.json"))
    assert study_book.change(book, "save", chosen) == 1
    assert study_book.change(book, "save", base) == 0
    assert study_book.guides(book) == [chosen]
    other = deepcopy(base)
    other["kit_profile"]["kick"][0] = 1.2
    assert study_book.change(book, "save", other) == 1
