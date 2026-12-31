"""Run heavy processing off the UI thread."""
from __future__ import annotations

import traceback
import weakref
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot


class _Signals(QObject):
    done = Signal(object)
    error = Signal(str)
    progress = Signal(str, float)
    interrupted = Signal()
    _finished = Signal(str, object)
    owner = None

    @Slot(str, object)
    def deliver(self, outcome, value):
        # Keep the callback and cleanup in a single UI event. A callback
        # may quit its loop or open a nested one before returning.
        try:
            if outcome == "done":
                self.done.emit(value)
            elif outcome == "error":
                self.error.emit(value)
            else:
                self.interrupted.emit()
        finally:
            if self.owner is not None:
                task = self.owner()
                if task is not None:
                    # Panels may still hold the cancellation handle. Drop
                    # the job's captured session and arguments here on UI.
                    task.fn, task.args, task.kwargs = None, (), {}
                    _KEEP.discard(task)
                self.deleteLater()


class Task(QRunnable):
    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals = _Signals()
        self.signals._finished.connect(self.signals.deliver)
        self.cancelled = False
        self.setAutoDelete(True)

    def report(self, text, frac=0.0):
        try:
            self.signals.progress.emit(str(text), float(frac))
        except RuntimeError:
            pass

    @Slot()
    def run(self):
        try:
            value = self.fn(self, *self.args, **self.kwargs)
        except InterruptedError:
            outcome, value = "interrupted", None
        except Exception:
            outcome, value = "error", traceback.format_exc()
        else:
            outcome = "done"
        try:
            self.signals._finished.emit(outcome, value)
        except RuntimeError:
            pass


_KEEP = set()


def run_task(fn, on_done=None, on_error=None, on_progress=None, *args, on_interrupted=None, **kwargs) -> Task:
    """fn(task, *args) runs in a worker thread; callbacks fire on the UI thread."""
    t = Task(fn, *args, **kwargs)
    # Let the pool dispose of its QRunnable after run(). Disabling that
    # keeps a PySide reference alive even after the thread has finished.
    # Keep the Python handle and its separate UI signals through delivery.
    _KEEP.add(t)
    if on_done:
        t.signals.done.connect(on_done)
    if on_error:
        t.signals.error.connect(on_error)
    if on_progress:
        t.signals.progress.connect(on_progress)
    if on_interrupted:
        t.signals.interrupted.connect(on_interrupted)
    # Don't retain the job and its decoded media through the Qt connection.
    t.signals.owner = weakref.ref(t)
    QThreadPool.globalInstance().start(t)
    return t
