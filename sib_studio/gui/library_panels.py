"""Beat Library tab and Project Manager window."""
from __future__ import annotations

import os
import time
import numpy as np
from PySide6.QtCore import Qt, Signal, QMimeData, QUrl, QSize, QTimer
from PySide6.QtGui import QPainter, QColor, QPen
from shiboken6 import isValid
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QLineEdit,
                               QListWidget, QListWidgetItem, QDialog, QFormLayout, QDialogButtonBox, QCheckBox,
                               QSpinBox, QFileDialog, QMessageBox, QToolButton, QAbstractItemView, QFrame,
                               QSplitter, QPlainTextEdit, QDoubleSpinBox, QMenu)

from . import glass, theme
from .workers import run_task
from ..core import beats
from ..core.paths import open_path
from ..core.audio_io import AUDIO_EXTENSIONS

try:
    import sounddevice as sd  # type: ignore
except Exception:  # pragma: no cover
    sd = None

AUDIO_FILTER = "Audio (" + " ".join(f"*{e}" for e in AUDIO_EXTENSIONS) + ")"
FIT_LABEL = {"same": "✓ same key", "relative": "✓ relative key", "close": "≈ close key"}


class _Preview:
    """Only the latest requested library preview may reach the speakers."""
    active = None

    def begin(self):
        if _Preview.active is not None:
            _Preview.active.stop()
        _Preview.active = self
        self.request = object()
        self.playing = False
        return self.request

    def current(self, request):
        return self is _Preview.active and self.request is request

    def play(self, request, audio, sr):
        if not self.current(request):
            return
        if sd is None:
            raise RuntimeError("No audio output is available.")
        sd.play(np.clip(audio, -1, 1), sr)
        self.playing = True

    def stop(self):
        if _Preview.active is self:
            _Preview.active = None
            if self.playing:
                try:
                    sd.stop()
                except Exception:
                    pass
            self.playing = False


def fmt_len(s):
    s = int(round(s or 0))
    return f"{s // 60}:{s % 60:02d}"


class MiniWave(QWidget):
    """Draws a stored peak list (0-100 values) as a mirrored waveform."""

    def __init__(self, color=theme.RED, parent=None):
        super().__init__(parent)
        self.peaks = []
        self.color = QColor(color)
        self.setMinimumHeight(54)

    def set_peaks(self, peaks, color=None):
        self.peaks = list(peaks or [])
        if color:
            self.color = QColor(color)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.PANEL2))
        if not self.peaks:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "no waveform")
            return
        w, h = self.width(), self.height()
        mid = h / 2
        n = len(self.peaks)
        p.setPen(QPen(self.color, max(1.0, w / n * 0.8)))
        for i, v in enumerate(self.peaks):
            x = (i + 0.5) * w / n
            a = max(1.0, v / 100 * (mid - 3))
            p.drawLine(int(x), int(mid - a), int(x), int(mid + a))


class BeatList(QListWidget):
    """List that drags the beat's library file out, so it can be dropped on the timeline."""
    files_dropped = Signal(list)

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.CopyAction)
        self.setSelectionMode(QAbstractItemView.SingleSelection)

    def mimeData(self, items):
        md = QMimeData()
        urls = []
        for it in items:
            m = it.data(Qt.UserRole)
            if m:
                urls.append(QUrl.fromLocalFile(beats.audio_path(m)))
        md.setUrls(urls)
        return md

    def mimeTypes(self):
        return ["text/uri-list"]

    def supportedDropActions(self):
        return Qt.CopyAction

    def dragEnterEvent(self, e):
        if e.source() is self:
            e.ignore()
        elif e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.source() is not self and e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if files:
            self.files_dropped.emit(files)
            e.acceptProposedAction()


class BeatEditDialog(QDialog):
    def __init__(self, meta, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Beat details")
        f = QFormLayout(self)
        self.name = QLineEdit(meta.get("name", ""))
        self.producer = QLineEdit(meta.get("producer", ""))
        self.tags = QLineEdit(meta.get("tags", ""))
        self.tags.setPlaceholderText("dark, trap, drill, sample…")
        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(0, 300)
        self.bpm.setDecimals(1)
        self.bpm.setValue(meta.get("bpm") or 0)
        self.bpm.setSuffix(" BPM")
        f.addRow("Name", self.name)
        f.addRow("Producer", self.producer)
        f.addRow("Tags", self.tags)
        f.addRow("Tempo", self.bpm)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)


class BeatPanel(QWidget):
    use_beat = Signal(dict, bool)      # meta, replace current beat?
    find_free_beats = Signal()         # open Beat Sources (Free Beat Finder)
    open_beat_maker = Signal()         # jump straight to Beat Maker tab
    edit_beat_plan = Signal(dict)      # reopen a Beat Maker beat's saved plan

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.state = state
        self.items = []
        self._player = _Preview()
        self.destroyed.connect(self._player.stop)
        self.state.project_replaced.connect(self._player.stop)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)

        top = QHBoxLayout()
        add = QPushButton("Add beats…")
        add.setObjectName("primary")
        add.setToolTip("Copy beat files into your library (they're analysed for key and BPM)")
        add.clicked.connect(self._add_files)
        addf = QPushButton("Add folder…")
        addf.setToolTip("Add every audio file in a folder (and its sub-folders)")
        addf.clicked.connect(self._add_folder)
        top.addWidget(add, 1)
        top.addWidget(addf)
        lay.addLayout(top)

        hub = QHBoxLayout()
        find_btn = QPushButton("Find free beats…")
        find_btn.setToolTip("Search 7 free beat sources online and download straight into your Beat Library")
        find_btn.clicked.connect(self.find_free_beats.emit)
        make_btn = QPushButton("✦ Make a beat")
        make_btn.setToolTip("Generate a custom original beat in the Beat Maker and save it here")
        make_btn.clicked.connect(self.open_beat_maker.emit)
        hub.addWidget(find_btn, 1)
        hub.addWidget(make_btn, 1)
        lay.addLayout(hub)

        fr = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name, producer, tags, key…")
        self.search.textChanged.connect(self.refresh)
        self.sort = QComboBox()
        self.sort.addItems(["name", "bpm", "key", "newest", "most used"])
        self.sort.setToolTip("Sort by")
        self.sort.currentTextChanged.connect(self.refresh)
        fr.addWidget(self.search, 1)
        fr.addWidget(self.sort)
        lay.addLayout(fr)

        fr2 = QHBoxLayout()
        self.fav_only = QCheckBox("★ only")
        self.fav_only.toggled.connect(self.refresh)
        self.fits = QCheckBox("Fits key")
        self.fits.setToolTip("Only beats in the song's key, its relative key, or a neighbouring key")
        self.fits.toggled.connect(self.refresh)
        self.bpm_min = QSpinBox(); self.bpm_min.setRange(0, 300); self.bpm_min.setSpecialValueText("any")
        self.bpm_max = QSpinBox(); self.bpm_max.setRange(0, 300); self.bpm_max.setSpecialValueText("any")
        for s in (self.bpm_min, self.bpm_max):
            s.valueChanged.connect(self.refresh)
        self.bpm_min.setAccessibleName("Minimum BPM")
        self.bpm_max.setAccessibleName("Maximum BPM")
        fr2.addWidget(self.fav_only)
        fr2.addWidget(self.fits)
        fr2.addStretch(1)
        fr2.addWidget(QLabel("BPM"))
        fr2.addWidget(self.bpm_min)
        fr2.addWidget(QLabel("to"))
        fr2.addWidget(self.bpm_max)
        lay.addLayout(fr2)

        self.list = BeatList(self)
        self.list.setIconSize(QSize(32, 32))
        self.list.currentRowChanged.connect(self._show_current)
        self.list.itemDoubleClicked.connect(lambda *_: self._use(True))
        self.list.files_dropped.connect(self.add_paths)
        lay.addWidget(self.list, 1)
        self.empty_hint = QLabel("Your beat library is empty.\nClick “Add beats…” or drag beat files here.")
        self.empty_hint.setAlignment(Qt.AlignCenter)
        self.empty_hint.setObjectName("muted")
        lay.addWidget(self.empty_hint)

        card = QFrame()
        card.setStyleSheet(f"QFrame {{ background: {theme.PANEL}; border-radius: 6px; }}")
        cl = QVBoxLayout(card)
        self.title = QLabel("")
        self.title.setObjectName("big")
        self.title.setWordWrap(True)
        self.title.setTextFormat(Qt.PlainText)
        self.details = QLabel("")
        self.details.setWordWrap(True)
        self.wave = MiniWave()
        cl.addWidget(self.title)
        cl.addWidget(self.wave)
        cl.addWidget(self.details)
        lay.addWidget(card)
        self.card = card

        row = QHBoxLayout()
        self.prev_btn = QPushButton("▶ Preview")
        self.prev_btn.setToolTip("Play the first 30 seconds")
        self.prev_btn.clicked.connect(self._preview)
        stop = QPushButton("■")
        stop.setToolTip("Stop preview")
        stop.setFixedWidth(40)
        stop.clicked.connect(self._player.stop)
        use = QPushButton("Use in song ⤵")
        use.setObjectName("primary")
        use.setToolTip("Replace the song's beat with this one (Ctrl+Z to undo). Double-click does the same.\n"
                       "Tip: you can also drag a beat straight onto the timeline.")
        use.clicked.connect(lambda: self._use(True))
        extra = QPushButton("+ Track")
        extra.setToolTip("Add as an extra beat track (keeps the current beat)")
        extra.clicked.connect(lambda: self._use(False))
        row.addWidget(self.prev_btn)
        row.addWidget(stop)
        row.addWidget(use, 1)
        row.addWidget(extra)
        lay.addLayout(row)

        row2 = QHBoxLayout()
        fav = QToolButton(); fav.setText("★"); fav.setToolTip("Favourite"); fav.clicked.connect(self._fav)
        ed = QToolButton(); ed.setText("✎ Details"); ed.setToolTip("Edit name, producer, tags, BPM"); ed.clicked.connect(self._edit)
        self.reopen_bm = QToolButton()
        self.reopen_bm.setText("✦ Edit Beat")
        self.reopen_bm.setToolTip("Reopen this generated beat in Beat Maker to tweak its stems, chords, or drums")
        self.reopen_bm.setVisible(False)
        self.reopen_bm.clicked.connect(self._reopen_in_beatmaker)
        more = QToolButton()
        more.setText("More ▾")
        more.setPopupMode(QToolButton.InstantPopup)
        options = QMenu(more)
        options.addAction("Re-analyse beat", self._reanalyse)
        options.addAction("Open library folder", lambda: open_path(beats.library_dir()))
        options.addSeparator()
        options.addAction("Delete from library…", self._delete)
        more.setMenu(options)
        for w in (fav, ed, self.reopen_bm):
            row2.addWidget(w)
        row2.addStretch(1)
        row2.addWidget(more)
        lay.addLayout(row2)
        self.state.project_replaced.connect(self.refresh)   # key-fit badges follow the open song
        self.refresh()

    # ------------------------------------------------------------------ list
    def _song_key(self):
        p = self.state.project
        if p is None or not p.analysis:
            return None
        return (p.key_root, p.key_scale)

    def refresh(self, *_):
        cur = self._cur()
        cur_id = cur["id"] if cur else None
        fits = self._song_key() if self.fits.isChecked() else None
        self.items = beats.list_beats(self.search.text(), self.fav_only.isChecked(), self.bpm_min.value(),
                                      self.bpm_max.value(), fits, self.sort.currentText())
        self.list.blockSignals(True)
        self.list.clear()
        song = self._song_key()
        for m in self.items:
            star = "★ " if m.get("favorite") else ""
            bpm = f"{m['bpm']:.0f} BPM" if m.get("bpm") else "? BPM"
            fit = beats.key_fit(m.get("key_root", 0), m.get("key_scale", ""), *song) if song else ""
            it = QListWidgetItem(f"{star}{m['name']}\n    {m.get('key') or '? key'}  ·  {bpm}  ·  {fmt_len(m.get('length_s'))}"
                                 + (f"  ·  {m['producer']}" if m.get("producer") else "")
                                 + (f"   {FIT_LABEL[fit]}" if fit else ""))
            it.setData(Qt.UserRole, m)
            it.setIcon(glass.media_icon("vinyl"))
            it.setToolTip("Drag onto the timeline, or double-click to use it in the song")
            it.setSizeHint(QSize(0, 44))
            self.list.addItem(it)
        row = next((i for i, m in enumerate(self.items) if m["id"] == cur_id), 0 if self.items else -1)
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self._show_current(row)
        empty = not self.items
        self.empty_hint.setVisible(empty)
        if empty and (self.search.text() or self.fav_only.isChecked() or self.fits.isChecked()
                      or self.bpm_min.value() or self.bpm_max.value()):
            self.empty_hint.setText("No beats match these filters.")
        else:
            self.empty_hint.setText("Your beat library is empty.\nClick “Add beats…” or drag beat files here.")

    def _cur(self):
        r = self.list.currentRow() if hasattr(self, "list") else -1
        return self.items[r] if 0 <= r < len(self.items) else None

    def _show_current(self, *_):
        self._player.stop()
        m = self._cur()
        self.card.setVisible(m is not None)
        if hasattr(self, "reopen_bm"):
            self.reopen_bm.setVisible(bool(m and m.get("beat_plan")))
        if not m:
            return
        self.title.setText(m["name"])
        self.wave.set_peaks(m.get("peaks"))
        song = self._song_key()
        fit = beats.key_fit(m.get("key_root", 0), m.get("key_scale", ""), *song) if song else ""
        lines = [
            f"<b>{m.get('key') or 'Key unknown'}</b>"
            + (f" ({m.get('key_confidence', 0):.0%} sure)" if m.get("key") else "")
            + f"  ·  <b>{m.get('bpm') or '?'} BPM</b>  ·  {fmt_len(m.get('length_s'))}"
            + f"  ·  A4 {m.get('a4', 440):.1f} Hz  ·  {m.get('lufs', 0):.1f} LUFS",
        ]
        if fit:
            lines.append(f"<span style='color:{theme.BLUE}'>{FIT_LABEL[fit]} for this song</span>")
        extra = []
        if m.get("producer"):
            extra.append(f"Prod. {m['producer']}")
        if m.get("license"):
            extra.append(f"Licence: {m['license']}")
        if m.get("tags"):
            extra.append(f"Tags: {m['tags']}")
        extra.append(f"Added {m.get('added', '')}")
        extra.append(f"Used {m.get('uses', 0)}×" + (f" (last {m['last_used']})" if m.get("last_used") else ""))
        lines.append(" · ".join(extra))
        if m.get("attribution"):
            lines.append(f"<span style='color:{theme.MUTED}'>Credit: {m['attribution'][:160]}</span>")
        if m.get("analysis_error"):
            lines.append(f"<span style='color:{theme.RED}'>Couldn't analyse: {m['analysis_error'][:120]}</span>")
        self.details.setText("<br>".join(lines))

    def _reopen_in_beatmaker(self):
        m = self._cur()
        if m and m.get("beat_plan"):
            self.edit_beat_plan.emit(dict(m["beat_plan"]))

    # ------------------------------------------------------------------ adding
    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add beats to the library", "", AUDIO_FILTER)
        if paths:
            self.add_paths(paths)

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Add a folder of beats")
        if d:
            self.add_paths([d])

    def add_paths(self, paths):
        files = []
        for p in paths:
            if os.path.isdir(p):
                files += beats.find_audio_files(p)
            elif os.path.splitext(p)[1].lower() in AUDIO_EXTENSIONS and not beats.is_library_file(p):
                files.append(p)
        skipped = [f for f in files if beats.already_added(f)]
        files = [f for f in files if f not in skipped]
        if not files:
            self.state.status.emit("Those beats are already in the library." if skipped else "No audio files found.")
            return
        self.state.status.emit(f"Adding {len(files)} beat(s) - listening for key and tempo…")

        def job(task):
            added, errors = [], []
            for i, f in enumerate(files):
                if task.cancelled:
                    break
                task.report(f"Analysing {os.path.basename(f)} ({i + 1}/{len(files)})", i / len(files))
                try:
                    added.append(beats.add_beat(f))
                except Exception as e:
                    errors.append(f"{os.path.basename(f)}: {e}")
            return added, errors

        def done(r):
            added, errors = r
            self.refresh()
            if added:
                row = next((i for i, m in enumerate(self.items) if m["id"] == added[-1]["id"]), -1)
                if row >= 0:
                    self.list.setCurrentRow(row)
            msg = f"Added {len(added)} beat(s) to the library"
            if skipped:
                msg += f" ({len(skipped)} already there)"
            self.state.status.emit(msg)
            if errors:
                QMessageBox.warning(self, "Some beats weren't added", "\n".join(errors[:12]))

        run_task(job, done, lambda e: QMessageBox.warning(self, "Beat library", str(e)),
                 lambda text, frac: self.state.status.emit(text))

    # ------------------------------------------------------------------ actions
    def _preview(self):
        m = self._cur()
        if not m:
            return
        sr = 44100
        player = self._player
        token = player.begin()
        self.state.status.emit(f"Previewing '{m['name']}'…")

        def failed(exc):
            if player.current(token):
                player.stop()
                self.state.status.emit(f"Can't play this beat: {exc}")

        def done(data):
            try:
                player.play(token, data, sr)
            except Exception as exc:
                failed(exc)

        run_task(lambda task: beats.load_preview(m, sr, 30), done, failed)

    def hideEvent(self, event):
        self._player.stop()
        super().hideEvent(event)

    def _use(self, replace):
        m = self._cur()
        if m:
            self._player.stop()
            self.use_beat.emit(m, replace)

    def _fav(self):
        m = self._cur()
        if m:
            beats.update_meta(m["id"], favorite=not m.get("favorite"))
            self.refresh()

    def _edit(self):
        m = self._cur()
        if not m:
            return
        from .dialogs import temporary_dialog
        with temporary_dialog(BeatEditDialog(m, self)) as d:
            if d.exec():
                beats.update_meta(m["id"], name=d.name.text().strip() or m["name"], producer=d.producer.text().strip(),
                                  tags=d.tags.text().strip(), bpm=round(d.bpm.value(), 1))
                self.refresh()

    def _reanalyse(self):
        m = self._cur()
        if not m:
            return
        self.state.status.emit(f"Re-analysing '{m['name']}'…")
        run_task(lambda task: beats.reanalyse(m["id"]), lambda _: (self.refresh(), self.state.status.emit("Beat re-analysed")),
                 lambda e: QMessageBox.warning(self, "Re-analyse", str(e)))

    def _delete(self):
        m = self._cur()
        if m and QMessageBox.question(self, "Remove beat",
                                      f"Remove '{m['name']}' from the library?\n\n"
                                      "Songs that already use it keep their own copy.") == QMessageBox.Yes:
            beats.delete_beat(m["id"])
            self.refresh()


# ============================================================================ Project Manager
class ProjectManager(QDialog):
    """Browse every song, see what's in it and hear it before opening it."""
    open_requested = Signal(str)

    def __init__(self, state, parent=None):
        super().__init__(parent)
        from .dialogs import settings
        from ..core.project import default_projects_dir
        self.state = state
        self._settings = settings()
        self.setWindowTitle("Project Manager")
        self.resize(1180, 760)
        self.summaries = []
        self.shown = []
        self.cur = None
        self._load_token = 0
        self._preview_audio = None
        self._load_delay = QTimer(self)
        self._load_delay.setSingleShot(True)
        self._load_delay.setInterval(140)
        self._load_delay.timeout.connect(self._load_wave)
        self._reading = False
        self._player = _Preview()
        self.destroyed.connect(self._player.stop)
        extra = self._settings.value("pm/folders", []) or []
        self.folders = [default_projects_dir()] + ([extra] if isinstance(extra, str) else list(extra))

        outer = QHBoxLayout(self)
        split = QSplitter(Qt.Horizontal)
        outer.addWidget(split)

        # ---- left: list
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        hdr = QLabel("Your songs")
        hdr.setObjectName("big")
        ll.addWidget(hdr)
        fr = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search title, artist, key, lyrics…")
        self.search.textChanged.connect(self._fill)
        self.sort = QComboBox()
        self.sort.addItems(["Last modified", "Name", "Length", "BPM"])
        self.sort.currentTextChanged.connect(self._fill)
        fr.addWidget(self.search, 1)
        fr.addWidget(self.sort)
        ll.addLayout(fr)
        self.list = QListWidget()
        self.list.setIconSize(QSize(42, 30))
        self.list.currentRowChanged.connect(self._select)
        self.list.itemDoubleClicked.connect(lambda *_: self._open())
        ll.addWidget(self.list, 1)
        self.count_lbl = QLabel("")
        self.count_lbl.setObjectName("muted")
        self.count_lbl.setWordWrap(True)
        ll.addWidget(self.count_lbl)
        fb = QHBoxLayout()
        addf = QPushButton("Add folder…")
        addf.setToolTip("Also look for songs in another folder (e.g. a USB drive or shared folder)")
        addf.clicked.connect(self._add_folder)
        rescan = QPushButton("⟳ Rescan")
        rescan.clicked.connect(self.scan)
        browse = QPushButton("Open other…")
        browse.clicked.connect(self._browse)
        for w in (addf, rescan, browse):
            fb.addWidget(w)
        ll.addLayout(fb)
        split.addWidget(left)

        # ---- right: details card
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        self.title = QLabel("")
        self.title.setStyleSheet("font-size: 20pt; font-weight: 700;")
        self.sub = QLabel("")
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        rl.addWidget(self.title)
        rl.addWidget(self.sub)
        stats = QHBoxLayout()
        self.stat = {}
        for k, cap in (("key", "Key"), ("bpm", "Tempo"), ("len", "Length"), ("trk", "Beat + vocal tracks"), ("lyr", "Lyrics")):
            box = QFrame()
            box.setStyleSheet(f"QFrame {{ background: {theme.PANEL}; border-radius: 6px; }}")
            bl = QVBoxLayout(box)
            c = QLabel(cap)
            c.setObjectName("muted")
            v = QLabel("–")
            v.setStyleSheet(f"font-size: 15pt; font-weight: 600; color: {theme.BLUE};")
            bl.addWidget(c)
            bl.addWidget(v)
            self.stat[k] = v
            stats.addWidget(box)
        rl.addLayout(stats)
        self.wave = MiniWave(theme.BLUE)
        self.wave.setMinimumHeight(80)
        rl.addWidget(self.wave)
        pr = QHBoxLayout()
        self.play_btn = QPushButton("▶ Preview")
        self.play_btn.clicked.connect(self._preview)
        stop = QPushButton("■")
        stop.setFixedWidth(40)
        stop.clicked.connect(self._player.stop)
        self.prev_lbl = QLabel("")
        self.prev_lbl.setObjectName("muted")
        pr.addWidget(self.play_btn)
        pr.addWidget(stop)
        pr.addWidget(self.prev_lbl, 1)
        rl.addLayout(pr)

        mid = QHBoxLayout()
        self.tracks = QListWidget()
        self.tracks.setMaximumHeight(220)
        self.lyrics = QPlainTextEdit()
        self.lyrics.setReadOnly(True)
        self.lyrics.setMaximumHeight(220)
        tl = QVBoxLayout()
        t1 = QLabel("Tracks")
        t1.setObjectName("muted")
        tl.addWidget(t1)
        tl.addWidget(self.tracks)
        ly = QVBoxLayout()
        t2 = QLabel("Lyrics")
        t2.setObjectName("muted")
        ly.addWidget(t2)
        ly.addWidget(self.lyrics)
        mid.addLayout(tl, 1)
        mid.addLayout(ly, 1)
        rl.addLayout(mid)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.RichText)
        rl.addWidget(self.info)
        rl.addStretch(1)
        br = QHBoxLayout()
        show = QPushButton("Show in folder")
        show.clicked.connect(self._show_folder)
        self.open_btn = QPushButton("Open song")
        self.open_btn.setObjectName("primary")
        self.open_btn.clicked.connect(self._open)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        br.addWidget(show)
        br.addStretch(1)
        br.addWidget(close)
        br.addWidget(self.open_btn)
        rl.addLayout(br)
        split.addWidget(right)
        split.setSizes([400, 780])
        self.scan()

    # ------------------------------------------------------------------ data
    def scan(self):
        from ..core import projects as P
        recent = self._settings.value("recent", []) or []
        if isinstance(recent, str):
            recent = [recent]
        paths = P.find_projects(self.folders, recent)
        self.summaries = [P.summarize(p) for p in paths]
        self._fill()

    def _fill(self, *_, preferred_path=None):
        from ..core import projects as P
        q = self.search.text().lower().split()
        items = []
        for s in self.summaries:
            hay = " ".join(str(s.get(k, "")) for k in ("title", "artist", "name", "key", "lyrics_preview")).lower()
            if all(w in hay for w in q):
                items.append(s)
        key = self.sort.currentText()
        if key == "Name":
            items.sort(key=lambda s: (s.get("title") or s["name"]).lower())
        elif key == "Length":
            items.sort(key=lambda s: -s.get("length_s", 0))
        elif key == "BPM":
            items.sort(key=lambda s: s.get("bpm", 0))
        else:
            items.sort(key=lambda s: -s.get("modified", 0))
        self.shown = items
        cur_path = preferred_path or (self.cur["path"] if self.cur else None)
        self.list.blockSignals(True)
        self.list.clear()
        for s in items:
            it = QListWidgetItem(f"{s.get('title') or s['name']}" + (f"  —  {s['artist']}" if s.get("artist") else "")
                                 + f"\n    {P.status_line(s)}\n    edited {P.fmt_when(s.get('modified'))}")
            it.setSizeHint(QSize(0, 62))
            it.setIcon(glass.media_icon("tape"))
            it.setToolTip(s["path"])
            self.list.addItem(it)
        self.count_lbl.setText(f"{len(items)} of {len(self.summaries)} songs  ·  looking in: "
                               + ", ".join(os.path.basename(f) or f for f in self.folders) + " + recent files")
        row = next((i for i, s in enumerate(items) if s["path"] == cur_path), 0 if items else -1)
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        # Typing a search that retains the same row should neither restart
        # playback nor decode the entire song again. Rescans get new summaries.
        if row < 0 or self.cur is not items[row]:
            self._select(row)

    def _select(self, row):
        from ..core import projects as P
        self._player.stop()
        self._load_delay.stop()
        self._load_token += 1
        self._preview_audio = None
        s = self.shown[row] if 0 <= row < len(self.shown) else None
        self.cur = s
        ok = s is not None and not s.get("error")
        self.open_btn.setEnabled(ok)
        self.play_btn.setEnabled(False)
        if not ok:
            self.title.setText(s["name"] if s else ("No songs yet" if not self.summaries else "No match"))
            self.sub.setText(s["error"] if s else
                             ("Saved songs show up here. Use File > Save, or Add folder… to look somewhere else."
                              if not self.summaries else "Try a different search."))
            for v in self.stat.values():
                v.setText("–")
            self.wave.set_peaks([])
            self.tracks.clear()
            self.lyrics.clear()
            self.info.setText("")
            self.prev_lbl.setText("")
            return
        self.title.setText(s.get("title") or s["name"])
        self.sub.setText((f"by {s['artist']}  ·  " if s.get("artist") else "")
                         + f"edited {P.fmt_when(s['modified'])}  ·  "
                         + time.strftime('%d %b %Y %H:%M', time.localtime(s['modified'])))
        self.stat["key"].setText(s.get("key") or "?")
        self.stat["bpm"].setText(f"{s['bpm']:.1f}" if s.get("bpm") else "?")
        L = int(round(s.get("length_s", 0)))
        self.stat["len"].setText(f"{L // 60}:{L % 60:02d}")
        self.stat["trk"].setText(f"{s['n_beat']} + {s['n_vocal']}")
        self.stat["lyr"].setText(f"{s['lyric_lines']} bars")
        self.tracks.clear()
        for t in s["tracks"]:
            kind = "BEAT" if t["kind"] == "beat" else (t.get("role") or "vocal")
            txt = f"{t['name']}   ·  {kind}  ·  {t['clips']} clip(s)" + (f"  ·  {t['fx']} FX" if t["fx"] else "")
            it = QListWidgetItem(txt + ("  (muted)" if t.get("mute") else ""))
            it.setIcon(glass.media_icon("vinyl" if t["kind"] == "beat" else "cd"))
            it.setForeground(QColor(t.get("color") or theme.TEXT) if t["clips"] else QColor(theme.MUTED))
            self.tracks.addItem(it)
        self.lyrics.setPlainText(s.get("lyrics_preview") or "(no lyrics written yet)")
        rows = [f"<b>Sections:</b> {' '.join(s['sections'][:8])}" if s.get("sections") else "",
                f"<b>Markers:</b> {', '.join(s['markers'][:8])}" if s.get("markers") else "",
                f"<b>Clips:</b> {s['n_clips']}  ·  up to {s['n_takes']} take(s)  ·  {s['lyric_words']} words written",
                "<b>Exports:</b> " + (", ".join(f"{e['name']} ({P.fmt_when(e['modified'])})" for e in s["exports"][:4])
                                      if s.get("exports") else "none yet"),
                f"<b>Folder:</b> {s['folder']}  ·  {P.fmt_size(s.get('size', 0))}  ·  {s['n_audio_files']} audio files"
                + (f" ({s['unused_audio']} kept for undo)" if s.get("unused_audio") else "")
                + ("  ·  Audition session exported" if s.get("has_audition") else "")]
        if s.get("missing"):
            rows.append(f"<span style='color:{theme.RED}'><b>⚠ Missing audio:</b> {', '.join(s['missing'][:6])}</span>")
        if not s.get("analysed"):
            rows.append(f"<span style='color:{theme.MUTED}'>Beat not analysed yet (key/BPM are defaults).</span>")
        self.info.setText("<br>".join(r for r in rows if r))
        self.wave.set_peaks([])
        self.prev_lbl.setText("loading waveform…")
        self._load_delay.start()

    def _load_wave(self):
        """Coalesce fast navigation. Hold at most one full decode at once."""
        from ..core import projects as P
        if self._reading or not self.cur or self.cur.get("error"):
            return
        self._reading = True
        tok, s = self._load_token, self.cur

        def job(task):
            a, sr, label = P.preview_audio(s, max_seconds=None)
            return a, sr, label, P.peaks(a)

        def done(r):
            if not isValid(self):
                return
            self._reading = False
            if tok != self._load_token:
                if self.cur and not self._load_delay.isActive():
                    self._load_wave()
                return
            if r is None:
                self.prev_lbl.setText("couldn't load audio for a preview")
                return
            a, sr, label, pk = r
            self._preview_audio = (a, sr)
            self.play_btn.setEnabled(True)
            self.wave.set_peaks(pk)
            self.prev_lbl.setText(f"Preview plays the {label}")

        run_task(job, done, lambda _: done(None))

    # ------------------------------------------------------------------ actions
    def _preview(self):
        if self._preview_audio is not None:
            a, sr = self._preview_audio
            try:
                self._player.play(self._player.begin(), a, sr)
            except Exception as exc:
                self._player.stop()
                self.prev_lbl.setText(f"Could not play preview. {exc}")

    def _show_folder(self):
        if self.cur:
            open_path(self.cur["folder"])

    def _open(self):
        if self.cur and not self.cur.get("error"):
            path = self.cur["path"]
            self.accept()
            self.open_requested.emit(path)

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Also look for songs in…")
        if d and d not in self.folders:
            self.folders.append(d)
            self._settings.setValue("pm/folders", self.folders[1:])
            self.scan()

    def _browse(self):
        from ..core import projects as P
        p, _ = QFileDialog.getOpenFileName(self, "Find a project", self.folders[0], f"SIB project (*{P.PROJECT_EXT})")
        if p:
            s = P.summarize(p)
            self.summaries = [x for x in self.summaries if x["path"] != s["path"]] + [s]
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)
            self._fill(preferred_path=s["path"])

    def done(self, result):
        self._player.stop()
        self._load_delay.stop()
        self.cur = None
        self._load_token += 1
        self._preview_audio = None
        super().done(result)
