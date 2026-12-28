"""Beat Sources window: 7-source Free Beat Finder + Jee Juh store + SoundCloud + FMA + Looperman.

Hook (call once from main_window after the menus exist):  install_beat_sources(self)
Never automates purchases, logins or payment fields; the web tabs are a plain browser.
"""
from __future__ import annotations

import os
import tempfile
import traceback

from PySide6.QtCore import Qt, QObject, QRunnable, QThreadPool, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QPushButton, QSizePolicy, QTableWidget,
                               QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from ..core import beat_sources as bs

JEEJUH_URL = "https://www.jeejuh.com/"
SOUNDCLOUD_URL = "https://soundcloud.com/jeejuh"


# --------------------------------------------------------------------------- background work
class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(float)


class _Job(QRunnable):
    def __init__(self, fn, pass_progress=False):
        super().__init__()
        self.fn, self.sig, self.pp = fn, _Signals(), pass_progress

    def run(self):
        try:
            r = self.fn(self.sig.progress.emit) if self.pp else self.fn()
            self.sig.done.emit(r)
        except bs.SourceError as e:
            self.sig.failed.emit(str(e))
        except Exception as e:  # never let a worker thread die silently
            traceback.print_exc()
            self.sig.failed.emit(f"Something went wrong: {e}")


def _run(job, on_done, on_fail, on_progress=None):
    job.sig.done.connect(on_done)
    job.sig.failed.connect(on_fail)
    if on_progress:
        job.sig.progress.connect(on_progress)
    job.setAutoDelete(False)          # keep the signals object alive until delivered
    _keep.append(job)
    job.sig.done.connect(lambda *_: _release(job))
    job.sig.failed.connect(lambda *_: _release(job))
    QThreadPool.globalInstance().start(job)


_keep: list = []


def _release(job):
    if job in _keep:
        _keep.remove(job)


# --------------------------------------------------------------------------- free beat finder
class FreeBeatFinder(QWidget):
    beat_downloaded = Signal(str, object, bool)   # path, FreeBeat, load_into_song

    def __init__(self, parent=None):
        super().__init__(parent)
        self.results: list = []
        self._player = None
        self._page = 1
        self._last_query = ("", "all", True)
        self._busy = False
        lay = QVBoxLayout(self)

        intro = QLabel(
            f"Search {len(bs.SOURCES)} free beat libraries at once (Openverse, ccMixter, Free Music Archive, "
            "Internet Archive, Audius, Incompetech, Wikimedia). Preview any beat, save it straight to your "
            "Beat Library, or load it directly into your song. Beats marked CC-BY need a credit line."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)

        # Quick genre/vibe chips (2 rows x 5 columns so dialog stays compact on laptops)
        chip_grid = QGridLayout()
        chip_grid.setContentsMargins(0, 0, 0, 0)
        chip_grid.setHorizontalSpacing(5)
        chip_grid.setVerticalSpacing(4)
        for idx, (label, qtext) in enumerate(bs.QUICK_SEARCHES):
            b = QToolButton()
            b.setText(label)
            b.setToolTip(f"Search for '{qtext}'")
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.clicked.connect(lambda _=False, qt=qtext: self._quick_search(qt))
            chip_grid.addWidget(b, idx // 5, idx % 5)
        for col in range(5):
            chip_grid.setColumnStretch(col, 1)
        lay.addLayout(chip_grid)

        row = QHBoxLayout()
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search e.g. boom bap, trap, lofi, drill, dark piano, 90 bpm…")
        self.q.returnPressed.connect(lambda: self.search(reset=True))
        self.src = QComboBox()
        self.src.addItem(f"All {len(bs.SOURCES)} free sources", "all")
        for k, (label, _f) in bs.SOURCES.items():
            self.src.addItem(label, k)
        self.free = QCheckBox("Free for profit only")
        self.free.setChecked(True)
        self.free.setToolTip(
            "On: only CC0 / Public Domain / CC-BY / CC-BY-SA beats you can use in monetised songs.\n"
            "Off: also shows non-profit (CC-NC) and Audius artist free downloads."
        )
        self.go = QPushButton("Search")
        self.go.setObjectName("primary")
        self.go.clicked.connect(lambda: self.search(reset=True))
        row.addWidget(self.q, 1)
        row.addWidget(self.src)
        row.addWidget(self.free)
        row.addWidget(self.go)
        lay.addLayout(row)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Title", "Artist", "BPM", "Length", "License", "Source"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSortingEnabled(False)
        self.table.verticalHeader().hide()
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2, 3, 4, 5):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._selected)
        self.table.itemDoubleClicked.connect(lambda *_: self.toggle_preview())
        lay.addWidget(self.table, 1)

        self.credit = QLabel("")
        self.credit.setWordWrap(True)
        self.credit.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.credit)

        row = QHBoxLayout()
        self.prev = QPushButton("▶ Preview")
        self.prev.setEnabled(False)
        self.prev.clicked.connect(self.toggle_preview)
        self.page_btn = QPushButton("Open page")
        self.page_btn.setEnabled(False)
        self.page_btn.clicked.connect(lambda: self.cur() and QDesktopServices.openUrl(QUrl(self.cur().page_url)))
        # Keep alias `self.page` for backwards compatibility
        self.page = self.page_btn
        self.add_lib = QPushButton("+ Add to Beat Library")
        self.add_lib.setEnabled(False)
        self.add_lib.setToolTip("Download this beat and save it into your Beat Library (keeps your current song untouched)")
        self.add_lib.clicked.connect(lambda: self.download(load_into_song=False))
        self.dl = QPushButton("Download && use in song")
        self.dl.setObjectName("primary")
        self.dl.setEnabled(False)
        self.dl.setToolTip("Download, add to your Beat Library, and load directly into the current song")
        self.dl.clicked.connect(lambda: self.download(load_into_song=True))
        self.more_btn = QPushButton("Load more")
        self.more_btn.setEnabled(False)
        self.more_btn.setToolTip("Fetch the next page of results from the selected source(s)")
        self.more_btn.clicked.connect(self.load_more)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        row.addWidget(self.prev)
        row.addWidget(self.page_btn)
        row.addWidget(self.add_lib)
        row.addWidget(self.dl)
        row.addWidget(self.more_btn)
        row.addWidget(self.status, 1)
        lay.addLayout(row)

    # -- helpers
    def cur(self):
        r = self.table.currentRow()
        return self.results[r] if 0 <= r < len(self.results) else None

    def _say(self, t):
        self.status.setText(t)

    def _quick_search(self, qtext):
        self.q.setText(qtext)
        self.search(reset=True)

    def search(self, reset=True):
        if self._busy:
            return
        self.stop_preview()
        if reset:
            self._page = 1
        q, src, free = self.q.text(), self.src.currentData(), self.free.isChecked()
        self._last_query = (q, src, free)
        self._busy = True
        self.go.setEnabled(False)
        self.more_btn.setEnabled(False)
        page = self._page
        src_label = "all sources" if src == "all" else bs.SOURCES.get(src, (src,))[0].split(" (")[0]
        self._say(f"Searching {src_label} (page {page})…")
        _run(_Job(lambda: bs.search(q, src, free, page=page)),
             lambda res: self._got_results(res, append=not reset), self._search_failed)

    def load_more(self):
        if self._busy:
            return
        self._page += 1
        self.search(reset=False)

    def _search_failed(self, msg):
        self._busy = False
        self.go.setEnabled(True)
        self.more_btn.setEnabled(bool(self.results))
        self._say(msg)

    @staticmethod
    def _source_label(src_key: str) -> str:
        pretty = {
            "ccmixter": "ccMixter",
            "fma": "Free Music Archive",
            "archive": "Internet Archive",
            "audius": "Audius",
            "incompetech": "Incompetech",
            "wikimedia": "Wikimedia",
            "freesound": "Freesound",
            "jamendo": "Jamendo",
        }
        return pretty.get(src_key.lower(), src_key.title())

    @Slot(object)
    def _got_results(self, res, append=False):
        self._busy = False
        self.go.setEnabled(True)
        beats, errors = res
        if append:
            seen = {(b.title.lower().strip(), b.artist.lower().strip()) for b in self.results}
            added = [b for b in beats if (b.title.lower().strip(), b.artist.lower().strip()) not in seen]
            self.results = self.results + added
        else:
            self.results = list(beats)
            added = self.results
        self._render_table()
        self.more_btn.setEnabled(bool(self.results))
        if self.results:
            note = f"{len(self.results)} beats found"
            if append:
                note += f" (+{len(added)} new)"
            if errors:
                note += f"  ·  {len(errors)} source(s) unavailable"
            self._say(note)
        else:
            self._say(errors[0] if errors else "No beats found. Try other words, or uncheck 'Free for profit only'.")
        self._selected()

    def _render_table(self):
        self.table.setRowCount(len(self.results))
        for r, b in enumerate(self.results):
            m, s = divmod(int(b.duration_s), 60)
            bpm_str = f"{b.bpm:.0f}" if b.bpm else "–"
            vals = [
                b.title,
                b.artist or "Unknown",
                bpm_str,
                f"{m}:{s:02d}" if b.duration_s else "?",
                bs.license_label(b.license) + ("" if b.use == bs.FREE else " (non-profit)"),
                self._source_label(b.source),
            ]
            tip = ", ".join(b.tags[:8]) if b.tags else b.license_url
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 4 and b.license_url:
                    it.setToolTip(b.license_url)
                elif tip:
                    it.setToolTip(tip)
                self.table.setItem(r, c, it)

    def _selected(self):
        b = self.cur()
        ok = b is not None
        self.prev.setEnabled(ok)
        self.dl.setEnabled(ok and not self._busy)
        self.add_lib.setEnabled(ok and not self._busy)
        self.page_btn.setEnabled(ok and bool(b and b.page_url))
        if not ok:
            self.credit.setText("")
            return
        warn = "Non-profit use only: don't monetise songs made with this beat.  " if b.use == bs.NONPROFIT else ""
        need = "Credit required: " if bs.needs_credit(b.license) else "No credit required. "
        tags_str = f"  ·  Tags: {', '.join(b.tags[:6])}" if b.tags else ""
        self.credit.setText(f"{warn}{need}{b.credit_line() if bs.needs_credit(b.license) else ''}{tags_str}")

    # -- preview (streams, nothing saved)
    def _ensure_player(self):
        if self._player is None:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            self._player = QMediaPlayer(self)
            self._out = QAudioOutput(self)
            self._player.setAudioOutput(self._out)
        return self._player

    def toggle_preview(self):
        b = self.cur()
        if not b:
            return
        if self.prev.text() == "■ Stop":
            self.stop_preview()
            return
        try:
            p = self._ensure_player()
            p.setSource(QUrl(b.audio_url))
            p.play()
            self.prev.setText("■ Stop")
        except Exception as e:
            self._say(f"Can't preview here ({e}). Try '+ Add to Beat Library' instead.")

    def stop_preview(self):
        if self._player is not None:
            self._player.stop()
        self.prev.setText("▶ Preview")

    # -- download
    def download(self, load_into_song=True):
        b = self.cur()
        if not b or self._busy:
            return
        self.stop_preview()
        self._busy = True
        self.dl.setEnabled(False)
        self.add_lib.setEnabled(False)
        self._say(f"Downloading '{b.title}'…")
        _run(_Job(lambda prog: bs.download_free_beat(b, progress=prog), pass_progress=True),
             lambda path: self._downloaded(path, b, load_into_song), self._dl_failed,
             lambda f: self._say(f"Downloading '{b.title}'… {int(f * 100)}%"))

    def _dl_failed(self, msg):
        self._busy = False
        self._selected()
        self._say(msg)

    def _downloaded(self, path, b, load_into_song):
        self._busy = False
        self._selected()
        self._say("Saved. Analysing key & BPM for your Beat Library…")
        self.beat_downloaded.emit(path, b, load_into_song)

    def finished_import(self, ok, msg):
        self._say(msg)


# --------------------------------------------------------------------------- web tabs
def _web_modules():
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineDownloadRequest
    from PySide6.QtWebEngineWidgets import QWebEngineView
    return QWebEnginePage, QWebEngineProfile, QWebEngineDownloadRequest, QWebEngineView


def web_data_dir():
    from ..core.paths import app_dir
    return app_dir("web", local=True)


class WebTab(QWidget):
    """A small browser: back / forward / reload / home. Built lazily the first time it is shown."""
    page_changed = Signal()

    def __init__(self, home, note, profile_getter, source_name="", license_note="", parent=None):
        super().__init__(parent)
        self.home, self.note, self._profile_getter = home, note, profile_getter
        self.source_name = source_name or "Web Beat"
        self.license_note = license_note or ""
        self.view = None
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._popups = []

    def ensure(self):
        if self.view is not None:
            return
        try:
            QWebEnginePage, _P, _D, QWebEngineView = _web_modules()
            profile = self._profile_getter()
            tab = self

            class Page(QWebEnginePage):
                def createWindow(self, _type):            # e.g. PayPal login/checkout pop-ups
                    return tab._popup(profile)

            bar = QHBoxLayout()
            self.view = QWebEngineView(self)
            self.view.setPage(Page(profile, self.view))
            for text, tip, fn in (("<", "Back", self.view.back), (">", "Forward", self.view.forward),
                                  ("Reload", "Reload page", self.view.reload),
                                  ("Home", "Back to the start page", lambda: self.view.setUrl(QUrl(self.home)))):
                b = QToolButton()
                b.setText(text)
                b.setToolTip(tip)
                b.clicked.connect(lambda _=False, f=fn: f())
                bar.addWidget(b)
            self.url_label = QLabel("")
            self.url_label.setStyleSheet("color: gray;")
            bar.addWidget(self.url_label, 1)
            self._lay.addLayout(bar)
            if self.note:
                n = QLabel(self.note)
                n.setWordWrap(True)
                self._lay.addWidget(n)
            self._lay.addWidget(self.view, 1)
            self.view.urlChanged.connect(lambda u: self.url_label.setText(u.toString()))
            self.view.setUrl(QUrl(self.home))
        except Exception as e:
            self.view = None
            self._lay.addWidget(QLabel(f"The built-in browser isn't available here ({e}).\n"
                                       f"You can still open {self.home} in your normal browser."))
            btn = QPushButton("Open in my browser")
            btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.home)))
            self._lay.addWidget(btn)
            self.view = False

    def _popup(self, profile):
        QWebEnginePage, _P, _D, QWebEngineView = _web_modules()
        dlg = QDialog(self)
        dlg.setWindowTitle("Secure sign-in / checkout")
        dlg.resize(520, 700)
        v = QWebEngineView(dlg)
        page = QWebEnginePage(profile, v)
        v.setPage(page)
        QVBoxLayout(dlg).addWidget(v)
        page.windowCloseRequested.connect(dlg.close)
        dlg.show()
        self._popups.append(dlg)
        return page

    def current_url(self):
        return self.view.url().toString() if self.view else self.home


# --------------------------------------------------------------------------- the window
class BeatSourcesPanel(QDialog):
    """Calls import_callback(path, meta, load_into_song) on the GUI thread for each beat."""

    def __init__(self, main_window, import_callback=None):
        super().__init__(main_window)
        self.setWindowTitle("Beat Sources — Free Beats & Beat Stores")
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.resize(1060, 740)
        self.import_callback = import_callback
        self._profile = None
        self._downloads = {}
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)

        self.finder = FreeBeatFinder()
        self.finder.beat_downloaded.connect(self._free_downloaded)
        self.tabs.addTab(self.finder, f"Free Beat Finder ({len(bs.SOURCES)} sources)")

        self._web_tabs = []
        for title, url, lic_note, tip in bs.WEB_BEAT_SITES:
            wt = WebTab(url, tip, self._get_profile, source_name=title, license_note=lic_note)
            self._web_tabs.append(wt)
            self.tabs.addTab(wt, title)
        self.store = self._web_tabs[0]
        self.sc = self._web_tabs[1]
        self.tabs.currentChanged.connect(self._tab_changed)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

    # -- tabs
    def _tab_changed(self, i):
        w = self.tabs.widget(i)
        if isinstance(w, WebTab):
            w.ensure()
        if w is not self.finder:
            self.finder.stop_preview()

    def closeEvent(self, e):
        self.finder.stop_preview()
        super().closeEvent(e)

    def say(self, t):
        self.status.setText(t)

    # -- shared persistent browser profile
    def _get_profile(self):
        if self._profile is None:
            _Page, QWebEngineProfile, _D, _V = _web_modules()
            root = web_data_dir()
            p = QWebEngineProfile("SIBBeatSources", self)
            p.setPersistentStoragePath(os.path.join(root, "storage"))
            p.setCachePath(os.path.join(root, "cache"))
            p.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
            p.downloadRequested.connect(self._download_requested)
            self._profile = p
        return self._profile

    # -- store / web downloads
    def _download_requested(self, dl):
        name = dl.downloadFileName() or dl.suggestedFileName() or "download"
        ext = os.path.splitext(name)[1].lower()
        if ext not in bs.AUDIO_EXTS + (".zip",):
            dl.cancel()
            self.say(f"Skipped {name}: SIB only imports audio files (mp3, wav…) and zips.")
            return
        url = ""
        try:
            pg = dl.page()
            url = pg.url().toString() if pg else ""
        except Exception:
            pass
        cur_tab = self.tabs.currentWidget()
        if "soundcloud.com" in url:
            source, note, folder = "Jee Juh SoundCloud", bs.SOUNDCLOUD_LICENSE, os.path.join("Jee Juh", "SoundCloud")
            producer = "Jee Juh"
        elif "jeejuh.com" in url:
            source, note, folder = "Jee Juh store", bs.JEEJUH_LICENSE, "Jee Juh"
            producer = "Jee Juh"
        elif isinstance(cur_tab, WebTab):
            source = cur_tab.source_name
            note = cur_tab.license_note
            folder = bs._safe_name(source)
            producer = "Jee Juh" if "jee juh" in source.lower() else ""
        else:
            source, note, folder, producer = "Web Download", "Downloaded from Beat Sources browser.", "Web", ""
        stage = tempfile.mkdtemp(prefix="dl_", dir=web_data_dir())
        dl.setDownloadDirectory(stage)
        dl.setDownloadFileName(bs._safe_name(name))
        self._downloads[id(dl)] = (dl, source, note, folder, producer,
                                   url or (cur_tab.current_url() if isinstance(cur_tab, WebTab) else ""))
        dl.isFinishedChanged.connect(lambda d=dl: self._download_finished(d))
        dl.accept()
        self.say(f"Downloading {name}…")

    def _download_finished(self, dl):
        _dl, source, note, folder, producer, page_url = self._downloads.pop(
            id(dl), (dl, "Web Download", "", "Web", "", "")
        )
        _Page, _Prof, DReq, _V = _web_modules()
        if dl.state() != DReq.DownloadState.DownloadCompleted:
            self.say("That download didn't finish. Try again from the page.")
            return
        src = os.path.join(dl.downloadDirectory(), dl.downloadFileName())
        dest = os.path.join(bs.beats_root(), folder)
        self.say("Saving to your Beat Library…")
        _run(_Job(lambda: bs.process_store_download(src, dest, source, page_url, note)),
             lambda paths: self._import_paths(self._pick_main(paths), source, note, page_url, producer=producer,
                                              extra=len(paths) - 1, load_into_song=True),
             lambda m: self.say(m))

    @staticmethod
    def _pick_main(paths):
        """Tracked-out zips hold many stems: import the full mix (or largest file); stems stay in their folder."""
        if len(paths) <= 1:
            return paths
        for p in paths:
            if any(w in os.path.basename(p).lower() for w in ("mix", "master", "full", "stereo")):
                return [p]
        return [max(paths, key=os.path.getsize)]

    # -- free beats
    def _free_downloaded(self, path, b, load_into_song=True):
        tags = ", ".join(dict.fromkeys(["free beat", b.source, bs.license_label(b.license)] + list(b.tags[:5])))
        self._import_paths([path], b.source, bs.license_label(b.license), b.page_url, producer=b.artist,
                           name=b.title, attribution=b.credit_line(), tags=tags, finder=True,
                           bpm_hint=b.bpm, load_into_song=load_into_song)

    # -- common: add to Beat Library (analysis can be slow, so off-thread), optionally hand to the song
    def _import_paths(self, paths, source, license_note, page_url, producer="", name=None, attribution="",
                      tags="", finder=False, extra=0, bpm_hint=0.0, load_into_song=True):
        if not paths:
            self.say("No audio files found in that download.")
            return

        def work():
            from ..core import beats
            out = []
            for p in paths:
                meta = beats.add_beat(p, name=name, producer=producer, tags=tags or source)
                updates = dict(license=license_note, attribution=attribution or license_note,
                               source_name=source, page_url=page_url)
                if bpm_hint and not meta.get("bpm"):
                    updates["bpm"] = round(float(bpm_hint), 1)
                meta = beats.update_meta(meta["id"], **updates)
                out.append((beats.audio_path(meta), meta))
            return out

        def done(items):
            for lib_path, meta in items:
                if self.import_callback:
                    try:
                        # Support both 2-arg and 3-arg callbacks
                        try:
                            self.import_callback(lib_path, meta, load_into_song)
                        except TypeError:
                            if load_into_song:
                                self.import_callback(lib_path, meta)
                    except Exception as e:
                        traceback.print_exc()
                        self.say(f"Saved to your Beat Library, but couldn't load it into the song: {e}")
                        return
            if load_into_song:
                msg = f"Added to Beat Library and loaded into song: {items[0][1].get('name', '')}."
            else:
                msg = f"Saved to your Beat Library: {items[0][1].get('name', '')}."
            if extra:
                msg += f" ({extra} extra stem files were kept in the folder.)"
            if attribution:
                msg += f"  Credit: {attribution}"
            self.say(msg)
            if finder:
                self.finder.finished_import(True, msg)

        def fail(m):
            self.say(m)
            if finder:
                self.finder.finished_import(False, m)

        _run(_Job(work), done, fail)


# --------------------------------------------------------------------------- hook for main_window
def install_beat_sources(win):
    """Adds File > 'Beat Sources...' (after 'Beat Library') and wires imports to win._import_beat_file."""
    def on_import(path, meta, load_into_song=True):
        if load_into_song:
            win._import_beat_file(path, name=meta.get("name"))
        try:
            win.beat_panel.refresh()
        except Exception:
            pass

    def open_panel(tab_index=0):
        if getattr(win, "_beat_sources", None) is None:
            win._beat_sources = BeatSourcesPanel(win, on_import)
        p = win._beat_sources
        if 0 <= tab_index < p.tabs.count():
            p.tabs.setCurrentIndex(tab_index)
        p.show()
        p.raise_()
        p.activateWindow()
        p._tab_changed(p.tabs.currentIndex())

    win.open_beat_sources = open_panel
    act = QAction("Beat Sources (free beats, Jee Juh)…", win)
    act.setToolTip("Search 7 free beat libraries, or browse Jee Juh / FMA / Looperman, and save to your Beat Library")
    act.setStatusTip(act.toolTip())
    act.triggered.connect(lambda: open_panel(0))
    win.a_beat_sources = act
    for m in win.menuBar().actions():
        if m.text() == "&File" and m.menu():
            fm = m.menu()
            items = fm.actions()
            ref = getattr(win, "a_beats", None)
            if ref in items and items.index(ref) + 1 < len(items):
                fm.insertAction(items[items.index(ref) + 1], act)
            else:
                fm.addAction(act)
            break
    return act
