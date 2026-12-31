"""Launch the SIB Studio Mixer desktop app."""
from __future__ import annotations

import os
import sys
import threading
import time


def _load_main_window(app, splash):
    """Import the app (about 4 s) on a helper thread while the intro animates, then build the window.

    Importing modules on another thread is safe as long as no widgets are created there; the window
    itself is built on the main thread once the import is done.
    """
    box = {}

    def imp():
        try:
            from .gui import main_window  # noqa: F401  (heavy: numpy/scipy/effects/panels)
            from .core import audio_io
            from .gui import phone_audio
            audio_io.set_memo_decoder(phone_audio.decode)
        except BaseException as e:       # re-raised on the main thread below
            box["err"] = e
        box["done"] = True

    th = threading.Thread(target=imp, name="sib-import", daemon=True)
    th.start()
    from PySide6.QtCore import QEventLoop
    msgs = [(0.0, "Loading the studio…"), (1.2, "Plugging in effects…"), (2.4, "Tuning the mixer…"),
            (3.6, "Almost there…")]
    t0 = time.perf_counter()
    while not box.get("done") or (splash is not None and not splash.intro_done()):
        el = time.perf_counter() - t0
        if splash is not None:
            text = [m for s, m in msgs if el >= s][-1] if not box.get("done") else "Ready"
            splash.set_status(text, None if not box.get("done") else 0.9)
        app.processEvents(QEventLoop.AllEvents, 16)
        time.sleep(0.010)               # sleeping hands Python's lock to the loading thread
    if "err" in box:
        raise box["err"]
    if os.environ.get("SIB_TIMING"):
        print(f"[timing] import + intro {time.perf_counter() - t0:.2f}s", flush=True)
    if splash is not None:
        splash.set_status("Opening your studio…", 0.95)
        app.processEvents()
    from .gui.main_window import MainWindow
    t1 = time.perf_counter()
    w = MainWindow()
    if os.environ.get("SIB_TIMING"):
        print(f"[timing] build window {time.perf_counter() - t1:.2f}s", flush=True)
    return w


def _FileOpenFilter():
    """macOS only (installed on a Mac): catches the 'open this file' event (double-clicking a .sibproj in
    Finder, or dropping it on the Dock icon; files that arrive before the window exists wait in .pending), and
    rewrites 'Ctrl+Z' in tooltips as '⌘Z' just before a tooltip shows."""
    from PySide6.QtCore import QObject, QEvent
    from PySide6.QtWidgets import QWidget
    from .core.paths import keys
    TOOLTIP, FILEOPEN = QEvent.ToolTip, QEvent.FileOpen

    class FileOpenFilter(QObject):
        def __init__(self):
            super().__init__()
            self.pending: list[str] = []
            self.window = None

        def eventFilter(self, obj, ev):
            t = ev.type()
            if t == TOOLTIP and isinstance(obj, QWidget):
                tip = obj.toolTip()
                if "Ctrl+" in tip:
                    obj.setToolTip(keys(tip))
                return False
            if t == FILEOPEN:
                path = ev.file()
                if path.lower().endswith((".sibproj", ".sesx")):
                    if self.window is not None:
                        self.window.open_project(path)
                    else:
                        self.pending.append(path)
                    return True
            return False

    return FileOpenFilter()


def main():
    if os.name == "nt":
        try:  # crisp text on high-DPI Windows displays + own taskbar icon
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SIB.StudioMixer")
        except Exception:
            pass
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QIcon
    from . import APP_NAME
    from .gui import theme

    try:  # Qt WebEngine (Beat Sources store tabs) wants this before the app exists
        from PySide6.QtCore import Qt, QCoreApplication
        QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
        if sys.platform == "darwin":
            # macOS counts 72 points per inch, Windows 96: without this every label is 25% smaller on a Mac
            QCoreApplication.setAttribute(Qt.AA_Use96Dpi)
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("SIB")
    theme.install_font_substitutes()      # Mac/Linux stand-ins for the Windows fonts (before the splash paints)
    icon = os.path.join(os.path.dirname(__file__), "..", "assets", "sib.ico" if os.name == "nt" else "sib.png")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    opener = _FileOpenFilter()            # Mac Finder sends double-clicked files as events, not arguments
    if sys.platform == "darwin":          # Windows never sends these, so it skips the per-event cost
        app.installEventFilter(opener)

    # animated logo intro while the rest of the app loads (SIB_NO_SPLASH=1 turns it off)
    splash = None
    if not os.environ.get("SIB_NO_SPLASH"):
        try:
            from .gui.splash import IntroSplash
            splash = IntroSplash()
            splash.show()
            app.processEvents()
        except Exception:
            splash = None
    theme.apply(app)   # Fusion + dark palette + glass style sheet
    w = _load_main_window(app, splash)
    w.show()
    if splash is not None:
        splash.finish(w)
    # open a project passed on the command line (double-clicked .sibproj)
    for a in sys.argv[1:] + opener.pending:
        if a.lower().endswith((".sibproj", ".sesx")) and os.path.exists(a):
            w.open_project(a)
            break
    opener.window = w
    if os.environ.get("SIB_SMOKE_TEST"):
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1500, app.quit)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
