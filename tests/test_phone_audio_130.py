"""Keep desktop voice memos bounded. No recording or installed FFmpeg is required."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
from PySide6 import QtMultimedia as media
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from sib_studio.core import audio_io, vocal_source
from sib_studio.core.beatgen import instrument
from sib_studio.core.project import Project
from sib_studio.gui import phone_audio


class _Decoder(QObject):
    bufferReady = Signal()
    error = Signal(object)
    finished = Signal()

    def setSourceDevice(self, source):
        assert source.isOpen() and not source.isWritable()
        self.source = source

    def setAudioFormat(self, fmt):
        self.fmt = fmt

    def read(self):
        n = self.fmt.sampleRate() * self.fmt.channelCount()
        x = np.linspace(-.25, .25, n, dtype="f")
        return media.QAudioBuffer(x.tobytes(), self.fmt)

    def start(self):
        self.bufferReady.emit()
        self.bufferReady.emit()
        self.finished.emit()

    def stop(self):
        pass


@pytest.fixture
def memo(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(media, "QAudioDecoder", _Decoder)
    monkeypatch.setattr(audio_io, "find_ffmpeg", lambda: None)
    monkeypatch.setattr(audio_io, "_memo_decoder", None)
    audio_io.set_memo_decoder(phone_audio.decode)
    name = tmp_path / "Take.M4A"
    name.write_bytes(b"\x00\x00\x00\x1cftypM4A " + bytes(24))
    yield name
    assert app is QApplication.instance()


def test_headless_engine_without_a_memo_decoder(memo):
    audio_io.set_memo_decoder(None)
    with pytest.raises(ValueError, match="WAV file or install FFmpeg"):
        audio_io.load_import(memo, 44100)


def test_qt_memo_isolated_vocal_and_instrument_excerpt(memo, monkeypatch):
    before = memo.read_bytes()
    row, = vocal_source.list_takes(memo)
    take = vocal_source.load_take(memo, row.id, 44100)
    assert take.audio.shape == (88200, 2)
    assert np.max(np.abs(take.audio)) == .25
    full, rate, cut = instrument.read(memo)
    assert len(full) == rate*2 and not cut
    short, _, cut = instrument.read(memo, seconds=1)
    assert cut and np.array_equal(short, full[:rate])
    monkeypatch.setattr(vocal_source, "MAX_SECONDS", 1)
    with pytest.raises(ValueError, match="individual clip"):
        vocal_source.load_take(memo, row.id, 44100)
    assert memo.read_bytes() == before


def test_memo_import_writes_a_self_contained_wav_and_never_reopens_the_memo(memo, tmp_path):
    p = Project("Import", sr=48000, folder=str(tmp_path))
    fid = p.pool.import_file(str(memo))
    assert p.pool.files[fid]["path"].endswith(".wav")
    p.pool.cache.clear()
    memo.unlink()
    assert p.pool.get(fid).shape == (96000, 2)


def test_memo_rejects_invalid_input_cancel_and_partial_decodes(memo, monkeypatch):
    with pytest.raises(InterruptedError):
        phone_audio.decode(memo, 48000, 1, 5, SimpleNamespace(cancelled=True))
    def broken(self):
        self.bufferReady.emit()
        self.error.emit("failed")
    monkeypatch.setattr(_Decoder, "start", broken)
    with pytest.raises(ValueError, match="Could not read"):
        phone_audio.decode(memo, 44100, 1, 10)
    monkeypatch.setattr(_Decoder, "start", lambda self: pytest.fail("Tried to decode invalid content"))
    memo.write_text("not audio", encoding="utf8")
    with pytest.raises(ValueError, match="Could not read"):
        phone_audio.decode(memo, 44100, 1, 10)
