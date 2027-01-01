"""An offline writing partner for the Lyrics panel. Suggestions are previews."""
from __future__ import annotations

import re

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QTextCursor
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from . import theme
from ..core.beatgen import flow_coach as coach, verse_book, line_edit


def _target(panel, row, manual):
    """Count visits to each section. A mapped cue takes priority over the form."""
    sheet = panel.sheet()
    name, header, visits = "Verse", -1, {}
    for title, index in sheet.sections:
        if index > row:
            break
        role = coach._role(title)
        number = re.search(r"(\d{1,3})\s*$", title)
        visits[role] = int(number[1]) if number else visits.get(role, 0) + 1
        name = f"{role} {visits[role]}" if visits[role] > 1 else role
        if "final" in title.lower():
            name = f"Final {role}"
        header = index
    if manual and manual != name:
        return manual, 0, 0, False
    anchors = panel.data().get("section_bars") or {}
    anchor = anchors.get(str(header), anchors.get(header)) if header >= 0 else None
    if anchor is None and header <= 0 and panel.start_bar.value() > 1:
        anchor = panel.start_bar.value()
    pos = coach._num(anchor, 1, 1) - 1
    previous = pos
    for line in sheet.lines:
        if line.index > row:
            break
        if line.index > header:
            previous = pos
            pos += coach._num(line.bars, 1)
    return name, pos, previous, anchor is not None


class _Counts(QWidget):
    """Two lanes share a count ruler. The second line can begin off the beat."""

    def __init__(self):
        super().__init__()
        self.result = None
        self.setFixedHeight(self.fontMetrics().height() + 30)
        self.setAccessibleName("Syllables and stresses in the suggested pair")
        self.setToolTip("Each dot is one syllable. Larger dots take the stress. "
                        "Tall marks line up with a kick or backbeat.")

    def show_pair(self, result):
        self.result = result
        (a, width), (b, second) = result["lanes"][0], result["lanes"][-1]
        self.two_rulers = width != second or (b-a) % 16 != 0
        self.setFixedHeight(self.fontMetrics().height() * (2 if self.two_rulers else 1)
                            + (30 if len(result["lanes"]) > 1 else 15))
        cues = []
        for i, events in enumerate(result["placements"]):
            strong = [f"{p['word']} on {p['beat']}, bar {p['bar']}" for p in events if p["stress"]]
            cues.append(f"Line {i+1}, {len(events)} syllables. " + ". ".join(strong))
        self.setAccessibleDescription(". ".join(cues))
        self.update()

    def paintEvent(self, event):
        if not self.result:
            return
        painter = QPainter(self)
        height = self.fontMetrics().height()
        margin = self.fontMetrics().horizontalAdvance("00 syl  ")
        painter.fillRect(self.rect(), QColor(theme.SCREEN))
        for i, (start, width) in enumerate(self.result["lanes"]):
            unit = max(1., (self.width()-margin-6)/width)
            y = height + 7 + 14*i
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(0, y-height//2, margin-6, height,
                             Qt.AlignRight | Qt.AlignVCenter, f"{self.result['syllables'][i]} syl")
            for step in range(width):
                x = margin + round((step+.5)*unit)
                t = step + start
                if t % 4 == 0:
                    painter.fillRect(x, y-7, 1, 14, QColor(theme.GRID_BAR if t%16 else theme.LINE_HI))
                    if not i or self.two_rulers:
                        painter.drawText(x-9, i*(height+30), 18, height, Qt.AlignCenter, str(t//4%4+1))
            for p in self.result["placements"][i]:
                x = margin + round((p["step"]-start+.5)*unit)
                size = min(8, max(3, int(unit)-1)) if p["stress"] else 3
                h = 11 if p["accent"] in ("kick", "backbeat") else size
                painter.fillRect(x-size//2, y-h//2, size, h, QColor(theme.TEAL if p["stress"] else theme.MUTED))
        painter.end()


class LyricDirector(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self._owner = id(panel.state.project)
        self._map = None
        self._title = ""
        self._take = 0
        self._source = None
        self.result = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(4)
        layout.addLayout(row)
        self.section = QComboBox()
        self.section.setAccessibleName("Section for the suggested lines")
        self.section.setToolTip("Follow the heading at the cursor or preview a different section")
        self.topic = QComboBox()
        self.topic.setAccessibleName("Theme for the suggested lines")
        self.topic.setToolTip("Auto follows the song idea, your current line or the beat's mood")
        self.topic.addItem("Auto", "")
        self.topic.addItems(sorted(verse_book.THEMES))
        for combo in (self.section, self.topic):
            combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            row.addWidget(combo, 1)
        self.next_btn = QPushButton("Next")
        self.next_btn.setAccessibleName("Try the next pair")
        self.next_btn.clicked.connect(self._next)
        self.use_btn = QPushButton("Use pair")
        self.use_btn.setObjectName("primary")
        self.use_btn.setAccessibleName("Insert both lines at the cursor")
        self.use_btn.setToolTip("Fill a blank line or add below the current line or selection. Ctrl+Z undoes both.")
        self.use_btn.clicked.connect(self._insert)
        self.use_btn.setEnabled(False)
        row.addWidget(self.next_btn)
        row.addWidget(self.use_btn)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setAccessibleName("Lyric suggestion and delivery notes")
        body = QWidget()
        box = QVBoxLayout(body)
        box.setContentsMargins(2, 0, 4, 2)
        box.setSpacing(4)

        def label(style="", target=box):
            widget = QLabel()
            widget.setObjectName(style)
            widget.setTextFormat(Qt.PlainText)
            widget.setWordWrap(True)
            widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
            target.addWidget(widget)
            return widget

        source = QHBoxLayout()
        source.setSpacing(4)
        self.mode = QButtonGroup(self)
        for i, (name, hint) in enumerate((
            ("Starters", "Choose a new pair from the songbook"),
            ("My idea", "Build two lines from the subject or phrase above"),
            ("My line", "Keep the current lyric and suggest a reply below it"),
        )):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setToolTip(hint)
            button.setAccessibleDescription(hint)
            self.mode.addButton(button, i)
            source.addWidget(button, 1)
        self.mode.button(0).setChecked(True)
        self.mode.idClicked.connect(self._new_topic)
        box.addLayout(source)
        self.heading = label("muted")
        header = QHBoxLayout()
        header.setSpacing(4)
        self.shape_btn = QPushButton("Shape line")
        self.shape_btn.setToolTip("Use a spaced slash ( / ) to mark a breath. Preview against this beat. Ctrl+Z undoes a line edit.")
        self.shape_btn.clicked.connect(self._shape)
        self.shape_btn.hide()
        header.addWidget(self.shape_btn, 1)
        self.check_btn = QPushButton("Check section")
        self.check_btn.setToolTip("Check the lines under the current heading for timing, breaths and a possible hook.")
        self.check_btn.setAccessibleDescription(self.check_btn.toolTip())
        self.check_btn.clicked.connect(self._check_section)
        header.addWidget(self.check_btn, 1)
        box.addLayout(header)
        self.pair = label("quickLbl")
        self.pair.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.counts = _Counts()
        box.addWidget(self.counts)
        self.cue = label()
        self.fit = label()
        self.rhyme = label("muted")
        self.note = label("muted")
        box.addStretch(1)
        self.scroll.setWidget(body)
        layout.addWidget(self.scroll)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.refresh)
        for signal in (panel.edit.cursorPositionChanged, panel.edit.selectionChanged, panel.edit.textChanged,
                       panel.bpl.valueChanged, panel.start_bar.valueChanged, panel.scheme.currentTextChanged,
                       panel.concept.textChanged, panel.sync_btn.toggled, panel.lyrics_changed):
            signal.connect(self._queue)
        self.section.currentIndexChanged.connect(self.refresh)
        self.topic.currentIndexChanged.connect(self._new_topic)
        panel.state.project_replaced.connect(self._project_changed)
        self.set_beat_map(None)

    def _project_changed(self):
        if self._owner != id(self.panel.state.project):
            self.mode.button(0).setChecked(True)
            with QSignalBlocker(self.topic):
                self.topic.setCurrentIndex(0)
            self.set_beat_map(None)

    def set_beat_map(self, snapshot_or_none, title=""):
        self._owner = id(self.panel.state.project)
        data = snapshot_or_none
        # A raw engine plan should never trigger arrangement on the GUI thread.
        self._map = (data if isinstance(data, dict) and data.get("flow") == 1
                     and isinstance(data.get("bars"), list) and 0 < len(data["bars"]) <= 256 else None)
        self._title = " ".join(title[:80].split())[:32] if self._map and isinstance(title, str) else ""
        with QSignalBlocker(self.section):
            self.section.clear()
            self.section.addItem("At cursor", "")
            choices = ["Verse", "Hook", "Bridge"]
            visits = {}
            form = (self._map or {}).get("form")
            for part in form[:256] if isinstance(form, list) else ():
                if isinstance(part, (tuple, list)) and len(part) == 2:
                    role = coach._role(part[0])
                    visits[role] = visits.get(role, 0) + 1
                    name = f"{role} {visits[role]}" if visits[role] > 1 else role
                    if name not in choices:
                        choices.append(name)
            self.section.addItems(choices)
        self._new_topic()

    def _new_topic(self):
        self.scroll.verticalScrollBar().setValue(0)
        self._take = 0
        self.refresh()

    def _next(self):
        self.scroll.verticalScrollBar().setValue(0)
        self._take = (self._take + 1) % max(1, (self.result or {}).get("choices", 5))
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def _context(self):
        p = self.panel
        data = p.data() or {}
        return (id(p.state.project), data.get("text", ""), p._selected_rows()[1], p.concept.text(),
                p.bpl.value(), p.start_bar.value(), p.scheme.currentText(), p.sync_btn.isChecked(),
                getattr(p.state.project, "bpm", None), repr((data.get("section_bars"), data.get("timings"))))

    def _queue(self):
        if self.isVisible() and self._source != self._context():
            self._source = None
            self.use_btn.setEnabled(False)
            self.shape_btn.setEnabled(False)
            self._timer.start()

    def refresh(self):
        self._timer.stop()
        self._source = None
        self.use_btn.setEnabled(False)
        self.shape_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        p = self.panel
        self.check_btn.setEnabled(p.data() is not None and not p.sync_btn.isChecked())
        if not self.isVisible():
            return
        if p.data() is None:
            self.heading.setText("Open a project to start writing.")
            self.counts.hide()
            self.shape_btn.hide()
            for label in (self.pair, self.cue, self.fit, self.rhyme, self.note):
                label.clear()
            return
        source = self._context()
        _, text, row, concept, bars, _, scheme, syncing, bpm, _ = source
        manual = self.section.currentText() if self.section.currentIndex() else ""
        role, bar, previous, absolute = _target(p, row, manual)
        chart = dict(self._map, form=[]) if absolute and self._map else self._map
        # Keep the active line in view even beyond the coach's notebook cap.
        start = max(0, row-60)
        if len(text) > 32768:
            doc = p.edit.document()
            text = "\n".join(doc.findBlockByNumber(i).text()[:512] for i in range(start, row+1))
        else:
            start = 0
        material = ("", "idea", "line")[self.mode.checkedId()]
        tap = None
        if material == "line" and chart and not manual:
            times = p.data().get("timings") or {}
            current = next((line.index for line in reversed(p.sheet().lines) if line.index <= row), -1)
            tap = coach.tap_bar(chart, times.get(str(current), times.get(current)), p.state.project.sr)
            if tap is not None:
                chart, previous = dict(chart, form=[]), tap
        options = dict(text=text, line_index=row-start, concept=concept, section=role, material=material,
                       tapped=tap is not None,
                       take=self._take, bpm=None if chart else bpm, bars_per_line=bars,
                       theme=self.topic.currentText() if self.topic.currentIndex() else "", scheme=scheme)
        result = coach.suggest(chart, bar=previous if material == "line" else bar, **options)
        if result["written"] and previous != bar and chart and not material:
            draft = coach.suggest(chart, bar=previous, **options)
            result.update(written=draft["written"], fit=draft["fit"])
        if tap is not None and not result["blocked"]:
            result["note"] += " Count from your tap. Sync the new reply separately."
        self.result = result
        self._source = source
        clock = f"Bar {result['bar']}" if chart else "Practice"
        total = result["choices"]
        index = self._take % max(1, total)
        kind = result["treatment"] or result["theme"]
        count = f"  ·  {kind}  ·  {index+1}/{total}" if total else ""
        self.heading.setText(f"{role}{count}  ·  {clock}  ·  {result['bpm']:g} BPM")
        self.pair.setText(result["blocked"] or "\n".join(result["lines"]))
        scanned = bool(total or result["placements"][0])
        self.counts.setVisible(scanned)
        if scanned:
            self.counts.show_pair(result if total else {
                **result, "lanes": result["lanes"][:1], "placements": result["placements"][:1]})
        self.cue.setText(result["cue"])
        self.next_btn.setEnabled(total > 1)
        reply = material == "line"
        self.use_btn.setText("Use reply" if reply else "Use pair")
        self.use_btn.setAccessibleName("Add the second line only" if reply else "Insert both lines at the cursor")
        self.use_btn.setToolTip("Keep your lyric. Add only the reply below it. Ctrl+Z undoes it." if reply else
                                "Fill a blank line or add below the current line or selection. Ctrl+Z undoes both.")
        draft = result["written"]
        if draft:
            index = start + draft["line_index"]
            raw = p.edit.document().findBlockByNumber(index).text()
            fixed = p.data().get("timings") or any(i > index and str(i) in (p.data().get("section_bars") or {})
                                                   for _, i in p.sheet().sections)
            result["personal"] = line_edit.preview(raw, chart=chart, section=role, bar=previous,
                                                   bpm=bpm, bars=bars, fixed=fixed, tapped=tap is not None)
            action = "Shape" if (result["personal"] or {}).get("choices") else "Practice"
            self.shape_btn.setText(f"{action} line {index+1}")
            result["index"] = index
        self.shape_btn.setVisible(bool(result.get("personal")))
        self.shape_btn.setEnabled(not syncing and not p.edit.isReadOnly())
        name = f"Your line {start+draft['line_index']+1}" if draft and material != "idea" else "First line"
        self.fit.setText(f"{name}  ·  {result['fit']}" if scanned else "")
        self.rhyme.setText(result["rhyme"] if total else "")
        self.note.setText((self._title + "  ·  " if self._title else "") + result["note"])
        self.use_btn.setEnabled(bool(total) and not syncing and not p.edit.isReadOnly())

    def _current_line(self, saved):
        p = self.panel
        if (not self.isVisible() or p.edit.isReadOnly() or p.sync_btn.isChecked() or saved is not self.result
                or not saved or not saved.get("personal") or self._source != self._context()):
            return None
        block = p.edit.document().findBlockByNumber(saved["index"])
        if block.isValid() and block.text() == saved["personal"]["raw"]:
            return block
        return None

    def _check_section(self):
        from ..core.beatgen import section_coach
        p = self.panel
        data = p.data()
        if not self.isVisible() or data is None or p.sync_btn.isChecked():
            return
        source, chart = self._context(), self._map
        project = p.state.project
        result = section_coach.review(p.sheet(), source[2], chart=chart, bpm=project.bpm,
                                      start=p.start_bar.value(), anchors=data.get("section_bars"),
                                      times=data.get("timings"), rate=project.sr, offset=project.beat_offset_s)
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.setWindowTitle("Check section · " + result["title"])
        dialog.resize(456, 450 if result["lines"] else 160)
        outer = QVBoxLayout(dialog)

        def label(layout, text, style=""):
            node = QLabel()
            node.setObjectName(style)
            node.setTextFormat(Qt.PlainText)
            node.setText(text)
            node.setWordWrap(True)
            node.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
            layout.addWidget(node)

        label(outer, result["summary"])
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setAccessibleName("Delivery suggestions by line")
        body = QWidget()
        box = QVBoxLayout(body)
        box.setContentsMargins(4, 4, 8, 4)
        box.setSpacing(5)

        def jump(index):
            if (source != self._context() or chart is not self._map or p.sync_btn.isChecked()
                    or project is not p.state.project or source[1] != p.edit.toPlainText()):
                dialog.reject()
                return
            block = p.edit.document().findBlockByNumber(index)
            if not block.isValid():
                return
            cursor = QTextCursor(block)
            cursor.movePosition(QTextCursor.EndOfBlock)
            dialog.accept()
            with QSignalBlocker(self.section):
                self.section.setCurrentIndex(0)
            self.mode.button(2).setChecked(True)
            p.edit.setTextCursor(cursor)
            self._new_topic()
            p.edit.setFocus(Qt.OtherFocusReason)
            p.edit.ensureCursorVisible()

        for item in ([result["hook"]] if result["hook"] else []) + result["lines"]:
            title = item["label"]
            if item["status"] != "Hook":
                title += " · " + item["status"]
            button = QPushButton(title)
            button.setAutoDefault(False)
            button.setAccessibleDescription(item["text"] + ". " + item["cue"])
            button.setToolTip("Go to this line in the editor")
            button.clicked.connect(lambda _, i=item["index"]: jump(i))
            box.addWidget(button)
            label(box, item["text"], "quickLbl")
            label(box, item["cue"])
            box.addSpacing(6)
        box.addStretch(1)
        area.setWidget(body)
        outer.addWidget(area, 1)
        if result["lines"]:
            label(outer, "Choose a line to open My line and preview changes.", "muted")
        close = QPushButton("Close")
        close.clicked.connect(dialog.reject)
        close.setDefault(True)
        outer.addWidget(close)
        dialog.open()

    def _shape(self):
        saved = self.result
        if self._current_line(saved) is None:
            return
        line, number = saved["personal"], saved["index"] + 1
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.setWindowTitle(self.shape_btn.text())
        dialog.resize(410, 336 if line["choices"] else 210)
        outer = QVBoxLayout(dialog)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        box = QVBoxLayout(body)
        box.setContentsMargins(4, 4, 8, 4)

        def label(text, style=""):
            node = QLabel()
            node.setTextFormat(Qt.PlainText)
            node.setObjectName(style)
            if style == "quickLbl":
                node.setStyleSheet("font-size: 12pt; font-weight: 600")
            node.setText(text)
            node.setWordWrap(True)
            node.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
            box.addWidget(node)
            return node

        label(line["clock"] + "  ·  " + line["meter"], "muted")
        label(line["raw"], "quickLbl")
        label(line["cue"])
        outer.addWidget(area, 1)
        buttons = QHBoxLayout()
        outer.addLayout(buttons)
        buttons.addStretch(1)
        cancel = QPushButton("Keep original" if line["choices"] else "Close")
        cancel.clicked.connect(dialog.reject)
        cancel.setDefault(True)
        buttons.addWidget(cancel)
        if line["choices"]:
            picker = QComboBox()
            picker.setAccessibleName("Preview an edit")
            picker.addItems([choice["label"] for choice in line["choices"]])
            box.addWidget(picker)
            meter, changed = label("", "muted"), label("", "quickLbl")
            note, cue = label(""), label("")

            def show_choice():
                choice = line["choices"][picker.currentIndex()]
                meter.setText(choice["meter"])
                changed.setText(choice["text"])
                note.setText(choice["note"])
                cue.setText(choice["cue"])

            def commit():
                block = self._current_line(saved)
                if block is None:
                    dialog.reject()
                    return
                cursor = QTextCursor(block)
                cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                cursor.beginEditBlock()
                cursor.insertText(line["choices"][picker.currentIndex()]["text"])
                cursor.endEditBlock()
                self.panel.edit.setTextCursor(cursor)
                dialog.accept()
                self.panel.edit.setFocus(Qt.OtherFocusReason)
                self.panel.edit.ensureCursorVisible()

            picker.currentIndexChanged.connect(show_choice)
            show_choice()
            apply = QPushButton(f"Apply to line {number}")
            apply.setObjectName("primary")
            apply.setAutoDefault(False)
            apply.setToolTip("Ctrl+Z in the lyrics editor restores the original")
            apply.clicked.connect(commit)
            buttons.addWidget(apply)
        box.addStretch(1)
        area.setWidget(body)
        dialog.open()

    def _insert(self):
        p = self.panel
        if (not self.isVisible() or p.edit.isReadOnly() or p.sync_btn.isChecked()
                or self._source != self._context() or self._owner != id(p.state.project)):
            return
        cursor = QTextCursor(p.edit.document().findBlockByNumber(self._source[2]))
        cursor.movePosition(QTextCursor.EndOfBlock)
        cursor.beginEditBlock()
        for line in self.result["insert"]:
            if cursor.block().text().strip():
                following = cursor.block().next()
                if following.isValid() and not following.text():
                    cursor.movePosition(QTextCursor.NextBlock)
                else:
                    cursor.insertBlock()
            cursor.insertText(line)
        cursor.endEditBlock()
        p.edit.setTextCursor(cursor)
        p.edit.setFocus(Qt.OtherFocusReason)
        p.edit.ensureCursorVisible()
