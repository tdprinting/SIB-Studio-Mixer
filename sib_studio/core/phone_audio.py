"""Decode a selected local voice memo using the desktop studio's Qt multimedia plugin."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryFile
from time import monotonic

import numpy as np


def decode(path, rate, channels, seconds, task=None):
    """Return float32 frames and whether the recording continued past the limit.

    Run in the calling Qt worker. A file device keeps input local. The decoder
    writes one short buffer at a time, so even the longest supported take only
    requires one song-sized array. Never use this to resolve project files.
    """
    from PySide6.QtCore import QCoreApplication, QEventLoop, QFile, QIODevice, QTimer
    from PySide6.QtMultimedia import QAudioDecoder, QAudioFormat

    path = Path(path)
    message = "Could not read this recording. Choose a WAV file or install FFmpeg."
    if (QCoreApplication.instance() is None or path.suffix.lower() not in (".m4a", ".aac", ".wma")
            or not path.is_file() or channels not in (1, 2) or not 4000 <= rate <= 384000
            or not 0 < seconds <= 3600):
        raise ValueError(message)
    if task is not None and task.cancelled:
        raise InterruptedError
    source = QFile(str(path))
    if not source.open(QIODevice.OpenModeFlag.ReadOnly):
        raise ValueError(message)
    head = bytes(source.peek(16))
    signatures = {
        ".m4a": head[4:8] == b"ftyp",
        ".aac": head.startswith((b"\xff\xf1", b"\xff\xf9", b"ADIF", b"ID3")),
        ".wma": head.startswith(b"\x30\x26\xb2\x75\x8e\x66\xcf\x11"),
    }
    if not signatures[path.suffix.lower()]:
        source.close()
        raise ValueError(message)
    fmt = QAudioFormat()
    fmt.setSampleRate(rate)
    fmt.setChannelCount(channels)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
    loop = QEventLoop()
    decoder = QAudioDecoder()
    timer = QTimer()
    deadline = monotonic() + 90
    failure = None
    limit = seconds * rate * channels * 4
    truncated = False
    finished = False

    def fail(exc):
        nonlocal failure
        failure = exc
        loop.quit()

    def check():
        if task is not None and task.cancelled:
            fail(InterruptedError())
        elif monotonic() >= deadline:
            fail(ValueError("Decoding took too long. Choose a shorter take or a WAV file."))

    def consume():
        nonlocal truncated
        try:
            block = decoder.read()
            if not block.isValid() or block.format() != fmt:
                raise ValueError(message)
            remaining = limit - output.tell()
            data = block.constData()
            output.write(data[:remaining])
            if block.byteCount() > remaining:
                truncated = True
                loop.quit()
        except Exception as exc:
            fail(exc)

    def complete():
        nonlocal finished
        finished = True
        loop.quit()

    decoder.bufferReady.connect(consume)
    decoder.error.connect(lambda *_: fail(ValueError(message)))
    decoder.finished.connect(complete)
    timer.timeout.connect(check)
    with TemporaryFile() as output:
        try:
            decoder.setSourceDevice(source)
            decoder.setAudioFormat(fmt)
            timer.start(150)
            QTimer.singleShot(0, decoder.start)
            loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        finally:
            timer.stop()
            decoder.stop()
            source.close()
        if failure is not None:
            raise failure
        if not output.tell() or not (finished or truncated):
            raise ValueError(message)
        output.seek(0)
        return np.fromfile(output, dtype=np.float32).reshape(-1, channels), truncated
