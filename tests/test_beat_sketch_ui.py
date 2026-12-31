"""Offscreen Hum / Tap integration. All device access stays inside fake streams."""
import os
import threading
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
import soundfile as sf
from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from sib_studio.gui import beat_sketch as ui


class _Stream:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.active = self.closed = False

    def start(self):
        self.active = True

    def abort(self):
        self.active = False

    def close(self):
        self.closed = True


@pytest.fixture
def dialog(monkeypatch):
    app = QApplication.instance() or QApplication([])
    sd = SimpleNamespace(
        InputStream=_Stream, OutputStream=_Stream, CallbackStop=StopIteration,
        query_devices=lambda device, kind: dict(default_samplerate=12000, max_input_channels=2, max_output_channels=2),
    )
    monkeypatch.setattr(ui, "sd", sd)
    engine = SimpleNamespace(in_device=3, input_channel=1, out_device=7, _streams=["meter"])
    engine.stop_input_meter = engine._streams.clear
    engine.start_input_meter = lambda: engine._streams.append("meter")
    d = ui.BeatSketchDialog(engine=engine)
    d.show()
    app.processEvents()
    yield d
    d.close()
    d.deleteLater()
    app.processEvents()


def _wait_for_task(d):
    if d._task is None:
        return
    # Run the dialog's normal event loop while the Python worker does FFTs.
    # Repeated qWait calls can starve the worker between NumPy operations.
    loop = QEventLoop()
    timer = QTimer(loop)
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    # The worker may have already emitted its signal before _wait_for_task
    # starts. Observe completion on the dialog, including that case.
    check = QTimer(loop)
    check.timeout.connect(lambda: loop.quit() if d._task is None else None)
    check.start(20)
    timer.start(20000)
    loop.exec()
    if d._task is not None:
        pytest.fail("Timed out waiting for audio analysis")


def test_mic_channel_worker_and_preview(dialog):
    d = dialog
    assert d._stream is None and d.engine._streams and not d.generate.isEnabled()
    d.record[0].click()
    stream = d._stream
    assert not d.engine._streams and stream.device == 3 and stream.channels == 2
    signal = np.zeros((12000, 2), np.float32)
    signal[:, 1] = .4*np.sin(2*np.pi*220*np.arange(12000)/12000)
    stream.callback(signal, len(signal), None, None)
    d._tick()
    assert d.roll.peaks[-1] > .3
    d.stop.click()
    assert stream.closed and d.engine._streams == ["meter"]
    _wait_for_task(d)
    assert d.sketch.melody[0][0] == 0 and d.sketch.melody[0][2] == 57
    assert d.generate.isEnabled()
    d.preview.click()
    stream = d._stream
    assert stream.device == 7
    block = np.zeros((600, 2), np.float32)
    stream.callback(block, len(block), None, None)
    d._tick()
    assert np.any(block) and d.roll.cursor > 0
    d.stop.click()
    assert stream.closed and d.roll.cursor is None
    d.generate.click()
    assert d.result() == QDialog.DialogCode.Accepted and d.sketch.melody


def test_import_bounded_takes_alignment_and_retake(dialog, tmp_path, monkeypatch):
    d = dialog
    path = tmp_path / "drums.wav"
    sf.write(path, np.full((37*8000, 2), [.25, .75]), 8000)
    observed = []

    def detect(audio, sr, beatbox):
        observed.append((len(audio), sr, beatbox, float(audio[0]), threading.get_ident()))
        return [(1+i*.6, "kick", 108) for i in range(6)]

    monkeypatch.setattr(ui.tapping, "detect", detect)
    monkeypatch.setattr(ui.QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    d.kind.setCurrentIndex(1)
    d.imports[1].click()
    _wait_for_task(d)
    assert observed[0][:4] == (36*8000, 8000, False, .5)
    assert observed[0][4] != threading.get_ident()
    assert "36 s" in d.status.text() and d.sketch.bpm == 100
    assert d.sketch.hits[0][0] == 0 and d.sketch.rhythm_bars == 2
    monkeypatch.setattr(ui.humming, "detect", lambda audio, sr: [(.75, .15, 64, 90)])
    d.imports[0].click()
    _wait_for_task(d)
    assert d.sketch.melody[0][0] == 0 and d.sketch.hits
    d.bars[0].setCurrentIndex(4)
    d.bars[1].setCurrentIndex(1)
    assert d.sketch.phrase_bars == 8 and d.sketch.rhythm_bars == 1
    assert "omitted" in d.status.text()
    d.bpm.setValue(130)
    assert not d.auto.isChecked() and d.sketch.bpm == 130
    old = d.sketch
    monkeypatch.setattr(ui.tapping, "detect", lambda *args, **kwargs: [])
    d.imports[1].click()
    _wait_for_task(d)
    assert "No clear hits" in d.status.text() and d.sketch == old
    d.clear[1].click()
    assert d.sketch.melody and not d.sketch.hits
    d.clear[0].click()
    assert not d.sketch and not d.generate.isEnabled()


@pytest.mark.parametrize("flag", ["recording", "playing", "take_audition"])
def test_active_studio_transport_is_untouched(dialog, flag):
    d = dialog
    setattr(d.engine, flag, True)
    d.record[0].click()
    assert d.engine._streams == ["meter"] and d._stream is None
    assert "Stop Studio" in d.status.text()


def test_recording_limit_and_cancel(dialog):
    d = dialog
    d.record[1].click()
    stream = d._stream
    with pytest.raises(StopIteration):
        stream.callback(np.zeros((12000*37, 2), np.float32), 12000*37, None, None)
    assert d._recording.position == 36*12000
    d.close()
    assert stream.closed and d.engine._streams == ["meter"]
    assert not d._timer.isActive() and d._task is None and d.sketch is None


def test_failed_start_restores_meter(dialog, monkeypatch):
    def fail(self):
        raise OSError("Mic unavailable")

    monkeypatch.setattr(_Stream, "start", fail)
    dialog.record[1].click()
    assert dialog.engine._streams == ["meter"] and dialog._stream is None
    assert "Mic unavailable" in dialog.status.text()


def test_pad_take_keyboard_and_click(dialog):
    d = dialog
    d.pads.click()
    QTest.keyClick(d, Qt.Key_A)
    d.pad_buttons[1].click()
    stream = d._stream
    buf = np.zeros((400, 2), np.float32)
    stream.callback(buf, 400, None, None)
    assert np.any(buf)
    d.stop.click()
    assert stream.closed
    assert {v for _, v, _ in d.sketch.hits} == {"kick", "snare"}
    d.reject()
    assert d.sketch is None


def test_cancel_during_analysis_ignores_late_result(dialog, monkeypatch):
    task = SimpleNamespace(cancelled=False)
    monkeypatch.setattr(ui, "run_task", lambda *a, **kw: task)
    dialog._analyze(0, audio=np.zeros(200), sr=12000)
    dialog.reject()
    dialog._detected((0, [(0., .2, 54, 95)], ""))
    assert task.cancelled and dialog.sketch is None and not dialog.takes[0]


def test_instrument_picker_preview_and_clear(dialog, tmp_path, monkeypatch):
    d = dialog
    path = tmp_path / "guitar.wav"
    t = np.arange(6000)/12000
    pick = np.sin(2*np.pi*220*t)*np.exp(-8*t)
    sf.write(path,np.tile(pick,18),12000)
    monkeypatch.setattr(ui.QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    d.import_clip.click()
    _wait_for_task(d)
    assert d.clip_start.count()>=3 and d.keep.isVisible()
    assert d.sketch.support and not d.sketch.recording
    assert d.rebuild.isChecked() and d.player.isVisible() and not d.polish.isVisible()
    d.player.setCurrentIndex(d.player.findData("live:twang"))
    assert d.sketch.player=="live:twang"
    d.clip_start.setCurrentIndex(2)
    d.bars[0].setCurrentIndex(1)
    assert d.sketch.start>3 and d.sketch.phrase_bars==1
    before = d.sketch.melody
    d.bpm.setValue(96)
    d.keep.click()
    assert d.sketch.recording and d.sketch.melody==before
    assert d.polish.isVisible() and not d.player.isVisible() and d.sketch.recording["cleanup"]
    d.polish.click()
    assert not d.sketch.recording.get("cleanup")
    d.rebuild.click()
    assert not d.sketch.recording and d.sketch.player=="live:twang"
    d.keep.click()
    d.preview.click()
    assert not d.import_clip.isEnabled() and np.std(d._output.samples)>.01
    d.stop.click()
    d.clear[0].click()
    assert d.sketch is None and not d.keep.isVisible() and not d.generate.isEnabled()
