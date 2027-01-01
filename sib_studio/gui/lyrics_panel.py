"""Lyrics studio: write with live rhyme colours + syllable/bar counts, find rhymes,
lay lyrics on the beat grid and drive the teleprompter."""
from __future__ import annotations

from bisect import bisect_right
import os
import json
from PySide6.QtCore import Qt, Signal, QTimer, QRect, QSize
from shiboken6 import isValid
from PySide6.QtGui import (QSyntaxHighlighter, QTextCharFormat, QColor, QFont, QPainter, QTextCursor,
                           QTextFormat)
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QPlainTextEdit, QLabel, QPushButton,
                               QComboBox, QDoubleSpinBox, QLineEdit, QListWidget, QListWidgetItem, QSplitter,
                               QToolButton, QMenu, QFileDialog, QMessageBox, QCheckBox, QTabWidget, QTextEdit)

from . import theme
from .widgets import fmt_time
from .text_offsets import column, qt_length
from .workers import run_task
from ..core import lyrics as L
from ..core import writing as W
from ..core.beatgen import flow_coach
from ..core.audio_io import portable_basename

def _num(v, default):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


RHYME_COLORS = ["#e04848", "#3f8cff", "#f0b429", "#2ec4b6", "#b06cff", "#ff7aa8", "#7bd389", "#ff9f43",
                "#4dd0e1", "#e57373", "#9575cd", "#aed581", "#ffd54f", "#64b5f6", "#f06292", "#81c784"]


class RhymeHighlighter(QSyntaxHighlighter):
    def __init__(self, doc, panel):
        super().__init__(doc)
        self.panel = panel
        self.groups = {}
        self.current_line = -1

    def set_groups(self, groups):
        self.groups = groups
        self.rehighlight()

    def highlightBlock(self, text):
        bn = self.currentBlock().blockNumber()
        if L.is_section(text.strip()) and text.strip():
            f = QTextCharFormat()
            f.setForeground(QColor(theme.BLUE))
            f.setFontWeight(QFont.Bold)
            self.setFormat(0, qt_length(text), f)
            return
        for (li, a, b), g in self.groups.items():
            if li != bn:
                continue
            f = QTextCharFormat()
            col = QColor(RHYME_COLORS[g % len(RHYME_COLORS)])
            bg = QColor(col)
            bg.setAlpha(70)
            f.setBackground(bg)
            f.setForeground(col.lighter(150))
            f.setFontWeight(QFont.DemiBold)
            self.setFormat(qt_length(text[:a]), qt_length(text[a:b]), f)


class _Gutter(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, e):
        self.editor.paint_gutter(e)


class LyricsEdit(QPlainTextEdit):
    """Text editor with a gutter showing bar number and syllable count for each line."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFont(QFont("Segoe UI", 12))
        self.gutter = _Gutter(self)
        self.line_info = {}      # line index -> (bar, syllables, synced)
        self.active_line = -1
        self.blockCountChanged.connect(lambda *_: self._update_margin())
        self.updateRequest.connect(self._update_gutter)
        self._update_margin()
        self.setPlaceholderText("[Verse 1]\nWrite your bars here - one line per bar.\n"
                                "Rhymes light up as you type. Syllables and bar numbers show on the left.\n"
                                "Start a line with {2} to make it last 2 bars.")

    tab_accept = None    # callable() -> bool; Tab inserts the top live rhyme when it returns True

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Tab and not e.modifiers() and self.tab_accept and self.tab_accept():
            return
        super().keyPressEvent(e)

    def gutter_width(self):
        return 92

    def _update_margin(self):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _update_gutter(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def paint_gutter(self, e):
        p = QPainter(self.gutter)
        p.fillRect(e.rect(), QColor(theme.PANEL))
        block = self.firstVisibleBlock()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        p.setFont(QFont("Consolas", 9))
        while block.isValid() and top <= e.rect().bottom():
            bottom = top + round(self.blockBoundingRect(block).height())
            n = block.blockNumber()
            info = self.line_info.get(n)
            if info and block.isVisible():
                bar, syl, synced = info
                if n == self.active_line:
                    p.fillRect(0, top, self.gutter_width(), bottom - top, QColor(63, 140, 255, 90))
                col = theme.MUTED
                if syl >= 17:
                    col = theme.RED
                elif syl >= 13:
                    col = "#f0b429"
                p.setPen(QColor(theme.MUTED))
                # Use the short form on tall bar numbers and fractional cues.
                label = f"{'sync' if synced else 'bar'} {bar:g}"
                if p.fontMetrics().horizontalAdvance(label) > 45:
                    label = f"{'•' if synced else ''}{bar:g}"
                p.drawText(3, top, 45, bottom - top, Qt.AlignLeft | Qt.AlignVCenter, label)
                p.setPen(QColor(col))
                p.drawText(48, top, 40, bottom - top, Qt.AlignRight | Qt.AlignVCenter, f"{syl} syl")
            block = block.next()
            top = bottom
        p.end()


class LyricsPanel(QWidget):
    lyrics_changed = Signal()
    open_teleprompter = Signal()
    rehearse_selection = Signal()

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.state = state
        self.sync_mode = False
        self.sync_next = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        top = QHBoxLayout()
        self.tele_btn = QPushButton("Prompter")
        self.tele_btn.setObjectName("primary")
        self.tele_btn.setToolTip("Big scrolling lyrics that follow the beat while you record (T to tap-sync)")
        self.tele_btn.clicked.connect(self.open_teleprompter.emit)
        top.addWidget(self.tele_btn)
        practice = QPushButton("Rehearse")
        practice.setToolTip("Loop the selected lyric lines, or the line at the cursor")
        practice.clicked.connect(self.rehearse_selection.emit)
        top.addWidget(practice)
        tmpl = QToolButton()
        tmpl.setText("Templates ▾")
        tmpl.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(tmpl)
        for name in L.TEMPLATES:
            m.addAction(name.replace("&", "&&"), lambda _=False, n=name: self._template(n))
        tmpl.setMenu(m)
        top.addWidget(tmpl)
        more = QToolButton()
        more.setText("File ▾")
        more.setPopupMode(QToolButton.InstantPopup)
        fm = QMenu(more)
        fm.addAction("Import lyrics from iPhone or SIB project…", self.import_sheet)
        fm.addAction("Export for iPhone (.sibproj)…", self.export_sheet)
        fm.addSeparator()
        fm.addAction("Import lyrics (.txt / .lrc)…", self._import)
        fm.addAction("Export lyrics (.txt)…", lambda: self._export("txt"))
        fm.addAction("Export synced lyrics (.lrc)…", lambda: self._export("lrc"))
        fm.addSeparator()
        fm.addAction("Add section markers to the timeline", self._sections_to_markers)
        more.setMenu(fm)
        top.addWidget(more)
        top.addStretch(1)
        lay.addLayout(top)

        self.line_settings = QWidget()
        grid = QGridLayout(self.line_settings)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setColumnStretch(1, 1)

        def setting(row, label, widget, span=2):
            caption = QLabel(label)
            caption.setBuddy(widget)
            widget.setAccessibleName(label)
            grid.addWidget(caption, row, 0)
            grid.addWidget(widget, row, 1, 1, span)

        self.start_bar = QDoubleSpinBox(); self.start_bar.setRange(1, 999); self.start_bar.setDecimals(2)
        self.start_bar.setToolTip("Bar where the first lyric line starts")
        setting(0, "Start bar", self.start_bar, 1)
        here = QToolButton(); here.setText("At playhead"); here.setToolTip("Start the lyrics on the bar at the playhead")
        here.clicked.connect(self._start_here)
        grid.addWidget(here, 0, 2)
        self.bpl = QDoubleSpinBox(); self.bpl.setRange(0.25, 8); self.bpl.setSingleStep(0.5); self.bpl.setDecimals(2)
        setting(1, "Bars per line", self.bpl)
        self.mode = QComboBox(); self.mode.addItems(["end", "all", "strict end", "off"])
        self.mode.setToolTip("end = last word of each line, all = internal rhymes too, strict = perfect rhymes only")
        setting(2, "Highlight", self.mode)
        self.line_settings.hide()
        srow = QHBoxLayout()
        self.sync_btn = QPushButton("Tap-sync")
        self.sync_btn.setCheckable(True)
        self.sync_btn.setToolTip("Start at the cursor. Play the beat and press T at each lyric entrance.")
        self.sync_btn.toggled.connect(self._sync_toggled)
        timing = QToolButton()
        timing.setText("Timing ▾")
        timing.setPopupMode(QToolButton.InstantPopup)
        cues = QMenu(timing)
        cues.addAction("Go to line cue", self._go_to_cue)
        cues.addAction("Cue line at playhead", self._cue_at_playhead)
        cues.addAction("Reset line to bar grid", self._reset_line_cue)
        cues.addSeparator()
        cues.addAction("Clear all timing…", self._clear_sync)
        timing.setMenu(cues)
        srow.addWidget(self.sync_btn)
        srow.addWidget(timing)
        self.loop_menu = QToolButton()
        self.loop_menu.setText("Loop ▾")
        self.loop_menu.setToolTip("Loop from the playhead while you write")
        self.loop_menu.setPopupMode(QToolButton.InstantPopup)
        loops = QMenu(self.loop_menu)
        for n in (4, 8, 16):
            loops.addAction(f"Loop {n} bars", lambda _=False, n=n: self.state.loop_bars_requested.emit(n))
        self.loop_menu.setMenu(loops)
        srow.addWidget(self.loop_menu)
        self.setup_btn = QPushButton("Line setup")
        self.setup_btn.setCheckable(True)
        self.setup_btn.setToolTip("Set the start bar, length of each line, rhyme highlights and scheme")
        self.setup_btn.toggled.connect(self.line_settings.setVisible)
        srow.addWidget(self.setup_btn)
        lay.addLayout(srow)
        lay.addWidget(self.line_settings)
        crow = QHBoxLayout()
        self.concept = QLineEdit()
        self.concept.setAccessibleName("Song concept")
        self.concept.setPlaceholderText("Subject or phrase for your song…")
        self.concept.setToolTip("Type a phrase here, then open Director and choose My idea to keep your words")
        crow.addWidget(self.concept, 1)
        self.director_btn = QPushButton("&Director")
        self.director_btn.setCheckable(True)
        self.director_btn.setAccessibleName("Lyric director")
        self.director_btn.setToolTip("Switch between rhymes and the offline lyric director (Alt+D)")
        crow.addWidget(self.director_btn)
        self.scheme = QComboBox()
        self.scheme.addItems(W.SCHEMES)
        self.scheme.setToolTip("Which earlier line the live rhymes answer:\n"
                               "Previous line = couplets (AABB)\nTwo lines up = alternating (ABAB)\n"
                               "Section's main rhyme = keep one sound going through the verse")
        setting(3, "Rhyme with", self.scheme)
        lay.addLayout(crow)

        split = QSplitter(Qt.Vertical)
        ed = QWidget()
        el = QVBoxLayout(ed)
        el.setContentsMargins(0, 0, 0, 0)
        el.setSpacing(2)
        self.edit = LyricsEdit()
        self.edit.tab_accept = self._accept_top_live
        self.hl = RhymeHighlighter(self.edit.document(), self)
        el.addWidget(self.edit, 1)
        # live rhyme strip: rhymes for the line you're answering, filtered by what you're typing
        self.live_lbl = QLabel("")
        self.live_lbl.setObjectName("muted")
        self.live_lbl.setTextFormat(Qt.PlainText)
        self.live_lbl.setWordWrap(True)
        el.addWidget(self.live_lbl)
        self.live = QListWidget()
        self.live.setFlow(QListWidget.LeftToRight)
        self.live.setWrapping(False)
        self.live.setFixedHeight(36)
        self.live.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.live.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.live.setSpacing(2)
        self.live.setToolTip("Click to drop the word in (replaces what you've started typing). Tab = first word.")
        self.live.itemClicked.connect(lambda it: self._insert_live(it.data(Qt.UserRole)))
        el.addWidget(self.live)
        split.addWidget(ed)
        # rhyme finder
        rf = QWidget()
        rl = QVBoxLayout(rf)
        rl.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        self.word = QLineEdit()
        self.word.setPlaceholderText("Rhymes for… (or click a word in your lyrics)")
        self.word.returnPressed.connect(self.lookup)
        go = QPushButton("Find"); go.clicked.connect(self.lookup)
        row.addWidget(self.word, 1); row.addWidget(go)
        rl.addLayout(row)
        self.card = QLabel("")
        self.card.setObjectName("muted")
        self.card.setTextFormat(Qt.PlainText)
        self.card.setWordWrap(True)
        self.card.setToolTip("Dictionary card for the word: syllables and how it sounds")
        rl.addWidget(self.card)
        self.rtabs = QTabWidget()
        self.rtabs.setUsesScrollButtons(True)
        self.lists = {}
        for k, lbl in (("perfect", "Perfect"), ("multi", "Multis"), ("near", "Slant")):
            lw = QListWidget()
            lw.setFlow(QListWidget.LeftToRight)
            lw.setWrapping(True)
            lw.setResizeMode(QListWidget.Adjust)
            lw.setSpacing(3)
            lw.itemDoubleClicked.connect(self._insert_word)
            self.lists[k] = lw
            self.rtabs.addTab(lw, lbl)
        from .flow_panel import FlowPanel
        self.flow = FlowPanel(self.edit, lambda: (self.bpl.value() or 1.0,
                                                  float(getattr(self.state.project, "bpm", 0) or 0),
                                                  self.concept.text()))
        self.rtabs.addTab(self.flow, "Flow")
        self.rtabs.addTab(self._build_ideas(), "Ideas")
        self.rtabs.currentChanged.connect(lambda *_: self._ideas_timer.start())
        self.rtabs.currentChanged.connect(lambda i: self.flow.refresh(force=True) if self.rtabs.widget(i) is self.flow else None)
        rl.addWidget(self.rtabs, 1)
        from .lyric_director import LyricDirector
        self.director = LyricDirector(self)
        self.rhyme_finder = rf
        self.director_btn.toggled.connect(self._toggle_director)
        split.addWidget(rf)
        split.addWidget(self.director)
        self.director.hide()
        split.setSizes([480, 260, 405])
        lay.addWidget(split, 1)
        self.stats = QLabel("")
        self.stats.setObjectName("muted")
        self.stats.setWordWrap(True)
        lay.addWidget(self.stats)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._reanalyze)
        document = self.edit.document()
        document.undoCommandAdded.connect(self._new_text_command)
        document.contentsChange.connect(self._text_edited)
        self._word_timer = QTimer(self)
        self._word_timer.setSingleShot(True)
        self._word_timer.setInterval(140)
        self._word_timer.timeout.connect(self._cursor_word)
        self.edit.cursorPositionChanged.connect(self._word_timer.start)
        self.word.textEdited.connect(self._word_timer.stop)
        self.start_bar.valueChanged.connect(lambda value: self._setting_edited("start_bar", value))
        self.bpl.valueChanged.connect(lambda value: self._setting_edited("bars_per_line", value))
        self.mode.currentTextChanged.connect(lambda value: self._setting_edited("rhyme_mode", value))
        self._live_timer = QTimer(self)
        self._live_timer.setSingleShot(True)
        self._live_timer.setInterval(180)
        self._live_timer.timeout.connect(self._update_live)
        self._ideas_timer = QTimer(self)
        self._ideas_timer.setSingleShot(True)
        self._ideas_timer.setInterval(500)
        self._ideas_timer.timeout.connect(self._update_ideas)
        self.edit.cursorPositionChanged.connect(self._queue_live)
        self.scheme.currentTextChanged.connect(lambda value: self._setting_edited("rhyme_scheme", value))
        self.concept.textChanged.connect(self._concept_changed)
        self._live_token = 0
        self._lookup_token = 0
        self._live_prefix = ""
        self._live_words = []
        self._loading = False
        self._timing_history = {}
        self._undo_depth = 0
        self._new_command = False
        self._last_word = ""
        state.project_replaced.connect(self.load)
        self._beat_key = None
        state.tracks_changed.connect(self._check_beat)
        state.view_changed.connect(self._check_beat)
        state.track_params.connect(self._check_beat)
        self.load()

    def _backing_key(self):
        p = self.state.project
        if not p:
            return None
        return (id(p), id(getattr(p, "beat_flow", None)), id(p.lyrics.get("flow")), p.bpm, p.beat_offset_s, p.time_sig,
                tuple((t.id, t.mute, t.solo, c.file_id, c.start, c.src_in, c.length, c.muted)
                      for t in p.beat_tracks() for c in t.clips))

    def _check_beat(self, *_):
        if self.isVisible() and self._backing_key() != self._beat_key:
            self._load_beat()

    def _load_beat(self):
        p = self.state.project
        self.set_beat_map(flow_coach.project_map(p), getattr(p, "name", ""))

    def showEvent(self, event):
        super().showEvent(event)
        self._check_beat()

    def set_beat_map(self, snapshot_or_none, title=''):
        self._beat_key = self._backing_key()
        self.director.set_beat_map(flow_coach.clean_snapshot(snapshot_or_none), title)

    def open_director(self):
        self.director_btn.setChecked(True)
        self.director.section.setFocus(Qt.ShortcutFocusReason)

    def _toggle_director(self, enabled):
        self.rhyme_finder.setVisible(not enabled)
        self.director.setVisible(enabled)
        target = self.director.section if enabled else self.edit
        target.setFocus(Qt.ShortcutFocusReason)

    # ------------------------------------------------------------ data
    def data(self):
        return self.state.project.lyrics if self.state.project else None

    def load(self):
        d = self.data()
        if d is None:
            return
        self._timer.stop()
        self._word_timer.stop()
        self._lookup_token += 1
        self._last_word = ""
        self.word.clear()
        self.card.clear()
        self.flow.reset()
        for index, (key, title) in enumerate((("perfect", "Perfect"), ("multi", "Multis"), ("near", "Slant"))):
            self.lists[key].clear()
            self.rtabs.setTabText(index, title)
        for widget in (self.idea_head, self.idea_ends, self.idea_sketch, self.idea_bank, self.idea_tips):
            widget.clear()
        self._live_token += 1
        self._live_words = []
        self.live.clear()
        self.live_lbl.clear()
        self._loading = True
        self.edit.setPlainText(d.get("text", ""))
        self.sync_btn.setChecked(False)
        self.start_bar.setValue(_num(d.get("start_bar"), 1.0))
        self.bpl.setValue(_num(d.get("bars_per_line"), 1.0))
        mode = d.get("rhyme_mode", "end")
        self.mode.setCurrentText(mode if mode in ("end", "all", "strict end", "off") else "end")
        self.concept.setText(d.get("concept", "") or "")
        sch = d.get("rhyme_scheme", W.SCHEMES[0])
        self.scheme.setCurrentText(sch if sch in W.SCHEMES else W.SCHEMES[0])
        self._loading = False
        self._load_beat()
        self._remember_timing(reset=True)
        self._reanalyze()
        self._live_timer.start()
        self._ideas_timer.start()

    def _setting_edited(self, key, value):
        # Save and project changes may happen before the analysis timer fires.
        d = self.data()
        if self._loading or d is None or d.get(key) == value:
            return
        d[key] = value
        self.state.project.dirty = True
        if key == "rhyme_scheme":
            self._queue_live()
            self._ideas_timer.start()
        else:
            self._timer.start()
            if key == "bars_per_line":
                self.flow._text_changed()

    def sheet(self):
        d = self.data()
        if d is None:
            return L.LyricSheet()
        key = (d.get("text"), str(d.get("start_bar")), str(d.get("bars_per_line")), repr(d.get("timings", {})),
               repr(d.get("section_bars")))
        if getattr(self, "_sheet_key", None) == key:
            return self._sheet
        self._sheet_key = key
        self._sheet = self._parse(d)
        return self._sheet

    def _parse(self, d):
        return L.parse(d.get("text", "") or "", _num(d.get("start_bar"), 1.0), _num(d.get("bars_per_line"), 1.0) or 1.0,
                       d.get("timings", {}), d.get("section_bars", {}))

    def _reanalyze(self):
        d = self.data()
        if d is None:
            return
        text = self.edit.toPlainText()
        mode = self.mode.currentText()
        groups = L.rhyme_groups(text, "all" if mode == "all" else ("off" if mode == "off" else "end"),
                                strict=(mode == "strict end"))
        self.hl.set_groups(groups)
        sh = self.sheet()
        self.edit.line_info = {ln.index: (ln.bar, ln.syllables, ln.time is not None) for ln in sh.lines}
        self.edit.gutter.update()
        p = self.state.project
        st = L.stats(sh, p.bpm, p.time_sig)
        if st["lines"]:
            self.stats.setText(f"{st['lines']} lines · {st['bars']:g} bars · {st['words']} words · "
                               f"{st['avg_syl']:.1f} syllables/bar ({L.density_label(st['avg_syl'])}) · "
                               f"{st['syl_per_sec']:.1f} syl/sec at {p.bpm:.0f} BPM")
        else:
            self.stats.setText(f"Rhyme dictionary: {L.dictionary_size():,} words · offline")
        self.lyrics_changed.emit()

    # ------------------------------------------------------------ rhymes
    def _cursor_word(self):
        c = self.edit.textCursor()
        c.select(QTextCursor.WordUnderCursor)
        w = c.selectedText().strip("'")
        if w and w.isalpha() and len(w) > 1 and w.lower() != self._last_word:
            self._last_word = w.lower()
            self.word.setText(w)
            self.lookup()
            wc = W.word_card(w)
            if wc:
                self.card.setText(f"{wc['word']}  ·  {wc['syllables']} syllable{'s' if wc['syllables'] != 1 else ''}"
                                  f"  ·  sounds: /{wc['sounds']}/"
                                  + ("" if wc["known"] else "  ·  (not in dictionary, sound guessed from spelling)"))

    def lookup(self):
        self._word_timer.stop()
        self._lookup_token += 1
        token = self._lookup_token
        w = self.word.text().strip()
        if not w:
            return

        def job(task):
            return L.find_rhymes(w, 80)

        def done(r):
            if not isValid(self) or token != self._lookup_token or self.word.text().strip() != w:
                return
            for k, lw in self.lists.items():
                lw.clear()
                for cand in r.get(k, []):
                    it = QListWidgetItem(f"{cand}  ·{L.syllables(cand)}")
                    it.setData(Qt.UserRole, cand)
                    lw.addItem(it)
            self.rtabs.setTabText(0, f"Perfect ({len(r['perfect'])})")
            self.rtabs.setTabText(1, f"Multis ({len(r['multi'])})")
            self.rtabs.setTabText(2, f"Slant ({len(r['near'])})")

        run_task(job, done, lambda tb: None)

    def _insert_word(self, it):
        self.edit.insertPlainText(it.data(Qt.UserRole) + " ")
        self.edit.setFocus()

    # ------------------------------------------------------------ live rhymes + ideas
    def _new_text_command(self):
        self._new_command = True

    def _remember_timing(self, reset=False):
        if reset:
            self._timing_history.clear()
            self._new_command = False
        self._undo_depth = self.edit.document().availableUndoSteps()
        d = self.data()
        self._timing_history[self._undo_depth] = (dict(d.get("timings", {})), dict(d.get("section_bars", {})))
        if len(self._timing_history) > 128:
            self._timing_history.pop(min(self._timing_history))

    def _text_edited(self, position, removed, added):
        d = self.data()
        if self._loading or d is None:
            return
        before, text = d.get("text", ""), self.edit.toPlainText()
        if text == before:
            return  # The rhyme highlighter can change formatting alone.
        depth = self.edit.document().availableUndoSteps()
        if self._new_command:
            self._timing_history = {k: value for k, value in self._timing_history.items() if k <= self._undo_depth}
        history = self._timing_history.get(depth) if not self._new_command and depth != self._undo_depth else None
        self._new_command = False
        mapping = L.remap_edited_lines(before, text, position, removed, added)
        if history is not None:
            d["timings"], d["section_bars"] = (dict(values) for values in history)
        else:
            previous, current = before.split("\n"), text.split("\n")
            for field, header in (("timings", False), ("section_bars", True)):
                values = d.get(field, {})
                d[field] = {str(dst): values.get(str(src), values.get(src)) for src, dst in mapping.items()
                            if (str(src) in values or src in values) and previous[src].strip() and current[dst].strip()
                            and L.is_section(previous[src]) == L.is_section(current[dst]) == header}
        self.sync_next = mapping.get(self.sync_next, self.sync_next)
        d["text"] = text
        self.state.project.dirty = True
        self._remember_timing()
        self._timer.start()
        self._queue_live()

    def _build_ideas(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 4, 4, 4)
        self.idea_head = QLabel("")
        self.idea_head.setWordWrap(True)
        self.idea_head.setTextFormat(Qt.RichText)
        v.addWidget(self.idea_head)

        def chips():
            lw = QListWidget()
            lw.setFlow(QListWidget.LeftToRight)
            lw.setWrapping(True)
            lw.setResizeMode(QListWidget.Adjust)
            lw.setSpacing(3)
            lw.setMaximumHeight(70)
            lw.itemClicked.connect(lambda it: self._insert_live(it.data(Qt.UserRole)))
            return lw
        self.idea_end_lbl = QLabel("Endings that fit")
        self.idea_end_lbl.setObjectName("muted")
        self.idea_ends = chips()
        bank_lbl = QLabel("Word bank for your theme (click to insert)")
        bank_lbl.setObjectName("muted")
        self.idea_bank = chips()
        sk_lbl = QLabel("Line sketches (click to start a new line with it)")
        sk_lbl.setObjectName("muted")
        self.idea_sketch = QListWidget()
        self.idea_sketch.itemClicked.connect(self._use_sketch)
        self.idea_tips = QLabel("")
        self.idea_tips.setWordWrap(True)
        self.idea_tips.setTextFormat(Qt.RichText)
        for x in (self.idea_end_lbl, self.idea_ends, bank_lbl, self.idea_bank, sk_lbl):
            v.addWidget(x)
        v.addWidget(self.idea_sketch, 1)
        v.addWidget(self.idea_tips)
        return w

    def _concept_changed(self, text):
        d = self.data()
        if d is not None and not self._loading:
            if d.get("concept", "") != text:
                d["concept"] = text
                self.state.project.dirty = True
                self.lyrics_changed.emit()
        self._ideas_timer.start()
        self._queue_live()
        self.flow._text_changed()

    def _cursor_context(self):
        c = self.edit.textCursor()
        block = c.block()
        return block.blockNumber(), block.text(), column(c)

    def _queue_live(self):
        # Tab must never insert a completion from another line, even in
        # the brief interval before the new lookup starts.
        self._live_token += 1
        self._live_words = []
        self._live_prefix = ""
        self.live.clear()
        self._live_timer.start()
        if self.rtabs.currentIndex() == self.rtabs.count() - 1:
            self._ideas_timer.start()

    def _update_live(self):
        self._live_token += 1
        line_idx, line_text, col = self._cursor_context()
        text = self.edit.toPlainText()
        if L.is_section(line_text.strip()) and line_text.strip():
            self.live_lbl.setText("")
            self.live.clear()
            self._live_words = []
            return
        prefix = W.typing_prefix(line_text, col)
        target, src = W.rhyme_target(text, line_idx, self.scheme.currentText())
        self._live_prefix = prefix
        if not target:
            self.live.clear()
            self._live_words = []
            self.live_lbl.setText("Live rhymes appear here once there's a line above to answer.")
            return
        concept = self.concept.text()
        tok = self._live_token

        def job(task):
            themes = W.detect_themes(concept, text)
            return W.ranked_rhymes(target, themes, text, prefix, 40)

        def done(res):
            if not isValid(self) or tok != self._live_token:
                return
            self.live.clear()
            self._live_words = [w for w, _, _ in res]
            for w, kind, tag in res:
                it = QListWidgetItem(("✦ " if tag else "") + w)
                it.setData(Qt.UserRole, w)
                it.setToolTip(f"{kind} rhyme · {L.syllables(w)} syl" + (f" · fits '{tag}'" if tag else ""))
                if tag:
                    it.setForeground(QColor(theme.BLUE))
                elif kind == "multi":
                    it.setForeground(QColor("#f0b429"))
                self.live.addItem(it)
            typed = f" · starting with '{prefix}'" if prefix else ""
            if res:
                self.live_lbl.setText(f"↳ Rhymes for “{target}” (line {src + 1}){typed}  ·  Tab = {res[0][0]}"
                                      "  ·  ✦ fits your concept, gold = multi")
            else:
                self.live_lbl.setText(f"↳ No rhymes for “{target}”{typed}. Try a slant (keep the vowel) or change the word.")

        run_task(job, done, lambda tb: None)
        if self.rtabs.currentIndex() == self.rtabs.count() - 1:
            self._ideas_timer.start()

    def _accept_top_live(self):
        if self._live_words and (self._live_prefix or self._at_line_end()):
            self._insert_live(self._live_words[0])
            return True
        return False

    def _at_line_end(self):
        c = self.edit.textCursor()
        return c.atBlockEnd() and c.block().text().strip() != ""

    def _insert_live(self, word):
        if not word:
            return
        c = self.edit.textCursor()
        line = c.block().text()
        col = column(c)
        prefix = W.typing_prefix(line, col)
        if prefix and word.startswith(prefix):
            c.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, len(prefix))
            c.insertText(word)
        else:
            before = line[:col]
            c.insertText(("" if not before or before.endswith(" ") else " ") + word)
        self.edit.setTextCursor(c)
        self.edit.setFocus()

    def _use_sketch(self, it):
        s = it.data(Qt.UserRole) or it.text()
        c = self.edit.textCursor()
        if c.block().text().strip():
            c.movePosition(QTextCursor.EndOfBlock)
            c.insertText("\n")
        c.insertText(s)
        self.edit.setTextCursor(c)
        self.edit.setFocus()

    def _update_ideas(self):
        if self.rtabs.currentIndex() != self.rtabs.count() - 1:
            return
        line_idx, line_text, col = self._cursor_context()
        text = self.edit.toPlainText()
        concept = self.concept.text()
        scheme = self.scheme.currentText()
        prefix = W.typing_prefix(line_text, col)
        project = self.state.project

        def job(task):
            return W.suggestions(concept, text, line_idx, scheme, prefix)

        def done(s):
            if (not isValid(self) or project is not self.state.project
                    or (line_idx, line_text, col) != self._cursor_context()
                    or self.edit.toPlainText() != text or concept != self.concept.text()
                    or scheme != self.scheme.currentText()):
                return
            th = ", ".join(n for n, _ in s["themes"]) or "none yet (type a concept above)"
            tgt = f"  ·  answering “{s['target']}” (line {s['target_line'] + 1})" if s["target"] else ""
            self.idea_head.setText(f"<b>Themes:</b> <span style='color:{theme.BLUE}'>{th}</span>{tgt}")
            self.idea_ends.clear()
            ends = s["themed_endings"] + [e for e in s["endings"] if e not in s["themed_endings"]]
            for w, kind, tag in ends[:24]:
                it = QListWidgetItem(("✦ " if tag else "") + w)
                it.setData(Qt.UserRole, w)
                it.setToolTip(f"{kind} rhyme" + (f" · {tag}" if tag else ""))
                if tag:
                    it.setForeground(QColor(theme.BLUE))
                self.idea_ends.addItem(it)
            self.idea_end_lbl.setText("Endings that rhyme and fit the theme" if ends else
                                      "Endings appear when there's a line above to rhyme with")
            self.idea_bank.clear()
            for w in s["word_bank"]:
                it = QListWidgetItem(w)
                it.setData(Qt.UserRole, w)
                self.idea_bank.addItem(it)
            self.idea_sketch.clear()
            for sk in s["sketches"]:
                it = QListWidgetItem(sk)
                it.setData(Qt.UserRole, sk.replace(" … ", " "))
                self.idea_sketch.addItem(it)
            tips = s["tips"]
            self.idea_tips.setText("<br>".join(f"{t}" for t in tips) if tips else "")

        run_task(job, done, lambda tb: None)

    # ------------------------------------------------------------ actions
    def _template(self, name):
        if self.edit.toPlainText().strip() and \
                QMessageBox.question(self, "Template", "Add the template at the end of your lyrics?") != QMessageBox.Yes:
            return
        self.edit.moveCursor(QTextCursor.End)
        self.edit.insertPlainText(("\n" if self.edit.toPlainText().strip() else "") + L.TEMPLATES[name])

    def _start_here(self):
        p = self.state.project
        bar, _ = p.bar_beat(self.state.playhead)
        self.start_bar.setValue(max(1, bar))

    def _selected_rows(self):
        cursor = self.edit.textCursor()
        if not cursor.hasSelection():
            return cursor.blockNumber(), cursor.blockNumber()
        doc = self.edit.document()
        return (doc.findBlock(cursor.selectionStart()).blockNumber(),
                doc.findBlock(cursor.selectionEnd() - 1).blockNumber())

    def _current_cue(self):
        if self._timer.isActive():
            self._timer.stop()
            self._reanalyze()
        row = self.edit.textCursor().blockNumber()
        return next((cue for cue in L.line_times(self.sheet(), self.state.project) if cue[2].index == row), None)

    def practice_span(self):
        if self._timer.isActive():
            self._timer.stop()
            self._reanalyze()
        first, last = self._selected_rows()
        project = self.state.project
        cues = [(start, end) for start, end, line in L.line_times(self.sheet(), project)
                if first <= line.index <= last and start < project.length and end > 0]
        if cues:
            return max(0, min(start for start, _ in cues)), min(project.length, max(end for _, end in cues))
        return None

    def _go_to_cue(self):
        cue = self._current_cue()
        if cue is None:
            self.state.status.emit("Place the cursor on a lyric line to find its cue.")
            return
        self.state.set_playhead(cue[0])
        self.state.status.emit(f"Lyric cue · {fmt_time(cue[0], self.state.project.sr)}")

    def _set_cue(self, line, position):
        timings = self.data().setdefault("timings", {})
        if not timings:
            self.data().pop("timings_need_sync", None)
        timings.pop(line.index, None)
        if position is None:
            timings.pop(str(line.index), None)
        else:
            timings[str(line.index)] = int(position)
        self.state.project.dirty = True
        self._remember_timing(reset=True)
        self._reanalyze()

    def _cue_at_playhead(self):
        cue = self._current_cue()
        if cue is None:
            self.state.status.emit("Place the cursor on the line you want to cue.")
            return
        position = self.state.playhead
        self._set_cue(cue[2], position)
        self.state.status.emit(f"Set lyric cue at {fmt_time(position, self.state.project.sr)}")

    def _reset_line_cue(self):
        cue = self._current_cue()
        if cue is None or cue[2].time is None:
            self.state.status.emit("Choose a line with a custom cue to reset it.")
            return
        self._set_cue(cue[2], None)
        self.state.status.emit("Line timing reset to the bar grid.")

    def _sync_toggled(self, on):
        self.sync_mode = on
        self.sync_next = self._selected_rows()[0] if on else 0
        if not self._loading:
            self.state.status.emit("Tap-sync starts at the cursor. Play the beat and press T at each entrance." if on
                                   else "Tap-sync off")

    def stamp(self, pos):
        """Called when the user presses T during playback in tap-sync mode."""
        sh = self.sheet()
        target = next(((n, line) for n, line in enumerate(sh.lines, 1) if line.index >= self.sync_next), None)
        if target is None:
            self.state.status.emit("No more lines here. Move the cursor and re-enable Tap-sync to start again.")
            return
        number, line = target
        self.sync_next = line.index + 1
        self._set_cue(line, pos)
        self.state.status.emit(f"Synced line {number} of {len(sh.lines)} · {line.text[:48]}")

    def _clear_sync(self):
        d = self.data()
        if not d.get("timings") or QMessageBox.question(self, "Clear lyric timing",
                                                         "Return every lyric cue to the bar grid?") != QMessageBox.Yes:
            return
        d["timings"] = {}
        d.pop("timings_need_sync", None)
        self.sync_btn.setChecked(False)
        self.state.project.dirty = True
        self._remember_timing(reset=True)
        self._reanalyze()
        self.state.status.emit("All lyric cues reset to the bar grid.")

    def set_active_line(self, idx):
        if idx != self.edit.active_line:
            self.edit.active_line = idx
            self.edit.gutter.update()

    def _allow_replacement(self):
        return not self.edit.toPlainText().strip() or QMessageBox.question(
            self, "Replace current lyrics?",
            "Replace this song’s lyrics and line timings? Tracks, tempo and mix stay unchanged.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def import_sheet(self):
        from ..core.lyric_transfer import import_sheet
        p = self.state.project
        if p is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Bring lyrics into this song", "", "SIB project (*.sibproj)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8-sig") as f:
                sheet = import_sheet(json.load(f), p.sr)
        except (OSError, ValueError, TypeError, OverflowError) as exc:
            QMessageBox.warning(self, "Import lyrics", str(exc))
            return
        if not self._allow_replacement():
            return
        p.lyrics.pop("flow", None)
        if any(t.clips for t in p.beat_tracks()):
            sheet.pop("flow", None)
        p.lyrics.update(sheet)
        p.dirty = True
        self.load()
        self.state.status.emit("Imported lyrics. Save the project to keep them.")

    def export_sheet(self):
        from ..core.lyric_transfer import lyric_project
        p = self.state.project
        if p is None:
            return
        self._reanalyze()
        if not p.lyrics.get("text", "").strip():
            QMessageBox.information(self, "Export lyrics", "Write a line before exporting.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export lyrics for iPhone",
            os.path.join(p.folder, "Lyrics - " + portable_basename(p.name, "Song") + ".sibproj"),
            "SIB project (*.sibproj)")
        if not path:
            return
        if not path.lower().endswith(".sibproj"):
            path += ".sibproj"
        if os.path.exists(path):
            QMessageBox.warning(self, "Export lyrics", "Choose a new filename to keep existing projects intact.")
            return
        try:
            document = lyric_project(p)
            document["lyrics"]["rhyme_scheme"] = self.scheme.currentText()
            p._write_snapshot(path, document)
        except OSError as exc:
            QMessageBox.warning(self, "Export lyrics", str(exc))
            return
        self.state.status.emit(f"Saved iPhone lyrics to {path}")

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import lyrics", "", "Lyrics (*.txt *.lrc)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8-sig") as fh:
                txt = fh.read()
            timings = {}
            if path.lower().endswith(".lrc"):
                txt, timings = L.from_lrc(txt, self.state.project.sr)
        except (OSError, ValueError, OverflowError) as exc:
            QMessageBox.warning(self, "Import lyrics", f"Couldn’t read the lyric file. {exc}")
            return
        if not txt.strip():
            QMessageBox.warning(self, "Import lyrics", "This file has no lyrics to import.")
            return
        if not self._allow_replacement():
            return
        self.data().pop("flow", None)
        self.data().update(text=txt, timings={str(k): v for k, v in timings.items()}, section_bars={})
        self.state.project.dirty = True
        self.load()

    def _export(self, kind):
        from ..core.delivery import staged_file
        p = self.state.project
        if not self.edit.toPlainText().strip() or (kind == "lrc" and not self.sheet().lines):
            QMessageBox.information(self, "Export lyrics", "Write a line before exporting.")
            return
        name = portable_basename(p.name, "Song") + "." + kind
        path, _ = QFileDialog.getSaveFileName(self, "Export lyrics", os.path.join(p.folder, name),
                                              "Synced lyrics (*.lrc)" if kind == "lrc" else "Text (*.txt)")
        if not path:
            return
        if not path.lower().endswith("." + kind):
            path += "." + kind
            if os.path.exists(path):
                # The save dialog only checked the name before adding the suffix.
                QMessageBox.warning(self, "Export lyrics", f"{path} already exists. Choose a new filename.")
                return
        try:
            text = (L.to_lrc(self.sheet(), p, p.lyrics.get("title") or p.name, p.lyrics.get("artist", ""))
                    if kind == "lrc" else self.edit.toPlainText())
            with staged_file(path) as temporary:
                with open(temporary, "w", encoding="utf-8") as fh:
                    fh.write(text)
        except (OSError, ValueError, OverflowError) as exc:
            QMessageBox.warning(self, "Export lyrics", f"Couldn’t export lyrics. {exc}")
            return
        self.state.status.emit(f"Saved {path}")

    def _sections_to_markers(self):
        from ..core.project import Marker
        p = self.state.project
        sh = self.sheet()
        times = L.line_times(sh, p)
        headers = [row for _, row in sh.sections]
        firsts = {}
        for s, e, ln in times:
            # Repeated hooks share a label, but each header starts a new section.
            firsts.setdefault(bisect_right(headers, ln.index), (ln.section or "Lyrics", int(s)))
        existing = {(m.name, m.pos) for m in p.markers if m.kind == "section"}
        additions = list(dict.fromkeys(pair for pair in firsts.values() if pair not in existing))
        if not additions:
            self.state.status.emit("No new lyric section markers to add.")
            return
        self.state.push_undo("Lyric markers")
        for name, pos in additions:
            p.markers.append(Marker(pos, name, "section"))
        p.markers.sort(key=lambda m: m.pos)
        self.state.view_changed.emit()
        self.state.status.emit(f"Added {len(additions)} section markers")
