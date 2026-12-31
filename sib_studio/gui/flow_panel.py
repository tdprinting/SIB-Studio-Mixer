"""Flow tab for the Lyrics pad: marks lines that throw off the bar and inserts suggested fixes."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor, QFont
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QCheckBox, QListWidget,
                               QListWidgetItem, QTextEdit, QSplitter)

from . import glass, theme
from .text_offsets import qt_length
from shiboken6 import isValid
from .workers import run_task
from ..core import flow as F

SEV_COL = {3: "#ff5c6c", 2: "#ffa94d", 1: "#ffd866"}
KIND_NAME = {"crowded": "Crowded bar", "sparse": "Sparse bar", "pileup": "Stress pile-up", "weak_end": "Weak ending",
             "rhyme_break": "Breaks the rhyme", "repeat_end": "Same end word", "too_fast": "Very fast", "padding": "Padding"}


class FlowPanel(QWidget):
    """context() -> (bars_per_line, bpm, concept). Works on the given QPlainTextEdit."""
    inserted = Signal()

    def __init__(self, edit, context, parent=None):
        super().__init__(parent)
        self.edit, self.context = edit, context
        self.report = None
        self._token = 0
        self._last_text = None
        self._last_context = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)
        self.head = QLabel("Write a few lines and the flow check runs by itself.")
        self.head.setWordWrap(True)
        self.head.setStyleSheet("font-weight: 600;")
        lay.addWidget(self.head)
        row = QHBoxLayout()
        self.mark = QCheckBox("Mark problems in the lyrics")
        self.mark.setChecked(True)
        self.mark.setToolTip("Squiggly underline: red = breaks the bar, orange = noticeable, yellow = mild.\n"
                             "Dotted blue = alliteration / internal rhyme that's working.")
        self.mark.toggled.connect(lambda *_: self._paint())
        recheck = QPushButton("Check now")
        recheck.clicked.connect(lambda: self.refresh(force=True))
        row.addWidget(self.mark, 1)
        row.addWidget(recheck)
        lay.addLayout(row)
        split = QSplitter(Qt.Vertical)
        self.issues = QListWidget()
        self.issues.setToolTip("Click a problem to see why and how to fix it")
        self.issues.currentItemChanged.connect(self._issue_selected)
        split.addWidget(self.issues)
        low = QWidget()
        ll = QVBoxLayout(low)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(4)
        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.RichText)
        ll.addWidget(self.detail)
        self.sugg = QListWidget()
        self.sugg.setWordWrap(True)
        self.sugg.setToolTip("Double-click (or press Insert) to put this version in your lyrics. Ctrl+Z undoes it.")
        self.sugg.itemDoubleClicked.connect(lambda *_: self._insert())
        self.sugg.currentItemChanged.connect(lambda *_: self.ins_btn.setEnabled(self.sugg.currentItem() is not None))
        ll.addWidget(self.sugg, 1)
        brow = QHBoxLayout()
        self.ins_btn = QPushButton("Insert this version")
        self.ins_btn.setObjectName("primary")
        self.ins_btn.setEnabled(False)
        self.ins_btn.clicked.connect(self._insert)
        brow.addStretch(1)
        brow.addWidget(self.ins_btn)
        ll.addLayout(brow)
        split.addWidget(low)
        split.setSizes([160, 220])
        lay.addWidget(split, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(700)
        self._timer.timeout.connect(self.refresh)
        edit.textChanged.connect(self._text_changed)
        edit.cursorPositionChanged.connect(self._cursor_moved)

    # ------------------------------------------------------------------ analysis
    def _text_changed(self):
        if self.edit.toPlainText() != self._last_text or self.context() != self._last_context:
            self._timer.start()

    def reset(self):
        self._token += 1
        self.report = self._last_text = self._last_context = None
        self._timer.stop()
        self.issues.clear()
        self.sugg.clear()
        self.ins_btn.setEnabled(False)
        self.detail.clear()
        self.clear_marks()

    def refresh(self, force=False):
        text = self.edit.toPlainText()
        context = self.context()
        if text == self._last_text and context == self._last_context and not force:
            return
        self._last_text = text
        self._last_context = context
        bpl, bpm, concept = context
        self._token += 1
        tok = self._token
        run_task(lambda task: F.analyse(text, bpl, bpm, concept),
                 lambda rep: self._show(rep, tok), lambda tb: None)

    def _show(self, rep, tok):
        if (not isValid(self) or tok != self._token or self.edit.toPlainText() != self._last_text
                or self.context() != self._last_context):
            return
        self.report = rep
        self._report_source = self._last_text, self._last_context
        keep = self.issues.currentRow()
        self.issues.blockSignals(True)
        self.issues.clear()
        for ln, iss in rep.issues():
            it = QListWidgetItem(f"Line {ln.index + 1} · {KIND_NAME.get(iss.kind, iss.kind)}"
                                 + (f"  ({len(iss.suggestions)} fix{'es' if len(iss.suggestions) != 1 else ''})"
                                    if iss.suggestions else ""))
            it.setForeground(QColor(SEV_COL[iss.severity]))
            it.setData(Qt.UserRole, (ln, iss))
            it.setToolTip(iss.message)
            self.issues.addItem(it)
        self.issues.blockSignals(False)
        secs = " · ".join(f"{name or 'Song'}: {d['label']} (~{d['per_bar']:.0f} syl/bar)"
                          for name, d in rep.sections.items() if d["label"])
        n = self.issues.count()
        tail = (f"{n} thing{'s' if n != 1 else ''} to look at" if n else "every bar sits well") +             (f"<br><span style='color:{theme.MUTED}; font-weight:400'>{secs}</span>" if secs else "")
        prev = getattr(self, "_shown_score", 0)
        self._shown_score = rep.score               # roll from the last score, so typing gives a small tick
        glass.count_up(self.head, rep.score, lambda v: f"Flow score {int(round(v))}/100 · " + tail,
                       500 if abs(rep.score - prev) > 2 else 0, start=prev)
        if n:
            self.issues.setCurrentRow(min(max(keep, 0), n - 1))
        else:
            self.detail.setText("")
            self.sugg.clear()
        self._paint()

    # ------------------------------------------------------------------ editor marks
    def _paint(self):
        sels = []
        if self.report and self.mark.isChecked():
            doc = self.edit.document()
            for ln in self.report.lines:
                block = doc.findBlockByNumber(ln.index)
                if not block.isValid():
                    continue
                text = block.text()
                start = text.find(ln.text)
                if start < 0:
                    continue
                off = block.position() + qt_length(text[:start])

                def pos(index):
                    return off + qt_length(ln.text[:index])

                for iss in ln.issues:
                    s, e = iss.span if iss.span else (0, len(ln.text))
                    sels.append(self._sel(pos(s), pos(e), SEV_COL[iss.severity], QTextCharFormat.WaveUnderline))
                for s, e, _snd in ln.allit:
                    sels.append(self._sel(pos(s), pos(e), theme.BLUE, QTextCharFormat.DotLine))
                for s, e in ln.internal:
                    sels.append(self._sel(pos(s), pos(e), theme.BLUE, QTextCharFormat.DotLine))
        self.edit.setExtraSelections(sels)

    def _sel(self, a, b, col, style):
        sel = QTextEdit.ExtraSelection()
        c = QTextCursor(self.edit.document())
        c.setPosition(a)
        c.setPosition(b, QTextCursor.KeepAnchor)
        sel.cursor = c
        f = QTextCharFormat()
        f.setUnderlineStyle(style)
        f.setUnderlineColor(QColor(col))
        sel.format = f
        return sel

    def clear_marks(self):
        self.edit.setExtraSelections([])

    # ------------------------------------------------------------------ selection / insert
    def _issue_selected(self, it, _prev=None):
        self.sugg.clear()
        self.ins_btn.setEnabled(False)
        if it is None:
            self.detail.setText("")
            return
        ln, iss = it.data(Qt.UserRole)
        good = F.strengths(ln)
        self.detail.setText(
            f"<b>Line {ln.index + 1}</b> · {ln.syllables} syllables · "
            f"<span style='font-family:Consolas'>{ln.rhythm}</span><br>{iss.message}"
            + (f"<br><span style='color:{theme.BLUE}'>Working: {'; '.join(good)}</span>" if good else "")
            + ("" if iss.suggestions else f"<br><span style='color:{theme.MUTED}'>No automatic fix for this one; "
               "it's a judgement call.</span>"))
        for sg in iss.suggestions:
            si = QListWidgetItem(f"{sg.label}\n   {sg.new_text}")
            si.setToolTip(sg.why)
            si.setData(Qt.UserRole, (ln, sg))
            self.sugg.addItem(si)
        if self.sugg.count():
            self.sugg.setCurrentRow(0)

    def _cursor_moved(self):
        """Clicking a marked line in the editor selects its problem in the list."""
        if not self.report or not self.isVisible():
            return
        line = self.edit.textCursor().blockNumber()
        cur = self.issues.currentItem()
        if cur and cur.data(Qt.UserRole)[0].index == line:
            return
        for k in range(self.issues.count()):
            if self.issues.item(k).data(Qt.UserRole)[0].index == line:
                self.issues.blockSignals(True)
                self.issues.setCurrentRow(k)
                self.issues.blockSignals(False)
                self._issue_selected(self.issues.item(k))
                return

    def _insert(self):
        it = self.sugg.currentItem()
        if it is None:
            return
        # A suggestion may span two lines. Checking only the first one can
        # erase a newer edit on the second while analysis is still running.
        if getattr(self, "_report_source", None) != (self.edit.toPlainText(), self.context()):
            self.refresh(force=True)
            return
        ln, sg = it.data(Qt.UserRole)
        doc = self.edit.document()
        first = doc.findBlockByNumber(ln.index)
        last = doc.findBlockByNumber(ln.index + sg.lines - 1)
        if not first.isValid() or not last.isValid():
            return
        expected = (ln.prefix + ln.text).strip()
        if first.text().strip() != expected:          # text moved since the check: re-run instead
            self.refresh(force=True)
            return
        c = QTextCursor(doc)
        c.beginEditBlock()
        c.setPosition(first.position())
        c.setPosition(last.position() + last.length() - 1, QTextCursor.KeepAnchor)
        c.insertText(sg.new_text)
        c.endEditBlock()
        self.edit.setTextCursor(c)
        self.inserted.emit()
        self.refresh(force=True)
