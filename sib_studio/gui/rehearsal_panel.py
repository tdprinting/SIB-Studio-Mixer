"""Section-based playback practice using the arrangement and synced lyrics."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from ..core.lyrics import cue_position, line_times


def rehearsal_ranges(project, sheet, selection=None):
    """Return labeled sample ranges inside the song, including repeated lyric sections."""
    end = project.length
    ranges = []

    def add(label, start, stop):
        first, last = max(0, start), min(end, stop)
        if last > first:
            ranges.append((label, first, last))

    if selection:
        add("Timeline selection", *selection)
    if project.loop:
        add("Song loop", *project.loop)
    marks = sorted((m for m in project.markers if m.kind == "section"), key=lambda m: m.pos)
    for index, marker in enumerate(marks):
        stop = marks[index + 1].pos if index + 1 < len(marks) else end
        add(f"Marker · {marker.name}", marker.pos, stop)

    timed = line_times(sheet, project)
    headers = [("Lyrics", -1), *sheet.sections]
    for index, (label, first_line) in enumerate(headers):
        last_line = headers[index + 1][1] if index + 1 < len(headers) else float("inf")
        lines = [(start, stop) for start, stop, line in timed if first_line < line.index < last_line]
        if lines:
            add(f"Lyrics · {label}" if first_line >= 0 else label,
                min(start for start, _ in lines), max(stop for _, stop in lines))
    add("Entire song", 0, end)
    return ranges


class RehearsalPanel(QWidget):
    def __init__(self, state, studio, lyrics):
        super().__init__()
        self.setObjectName("rehearsal")
        self.state = state
        self.studio = studio
        self.lyrics = lyrics
        self.timed = []
        self.active = None
        self.lyric_span = None
        self._project = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 8)
        layout.setSpacing(8)
        form = QFormLayout()
        self.section = QComboBox()
        self.section.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.section.setMinimumContentsLength(12)
        form.addRow("Section", self.section)
        self.lead = QComboBox()
        for label in ("No lead-in", "1 bar", "2 bars"):
            self.lead.addItem(label)
        self.lead.setCurrentIndex(1)
        form.addRow("Lead-in", self.lead)
        layout.addLayout(form)
        self.prompter = QCheckBox("Open synced teleprompter")
        layout.addWidget(self.prompter)

        actions = QHBoxLayout()
        self.play = QPushButton("Start rehearsal")
        self.play.setObjectName("primary")
        self.keep = QPushButton("Use as song loop")
        self.keep.setToolTip("Save the selected range as the project's regular playback loop")
        actions.addWidget(self.play)
        actions.addWidget(self.keep)
        layout.addLayout(actions)

        card = QFrame()
        card.setObjectName("rehearsalCue")
        cue_layout = QVBoxLayout(card)
        self.detail = QLabel()
        self.detail.setObjectName("rehearsalRange")
        self.detail.setWordWrap(True)
        self.cue = QLabel()
        self.cue.setObjectName("rehearsalLine")
        self.cue.setTextFormat(Qt.TextFormat.PlainText)
        self.cue.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setObjectName("rehearsalProgress")
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.progress.setAccessibleName("Position in practice section")
        cue_layout.addWidget(self.detail)
        cue_layout.addWidget(self.cue)
        cue_layout.addWidget(self.progress)
        layout.addWidget(card)

        layout.addStretch(1)

        self.section.currentIndexChanged.connect(self._update_controls)
        self.play.clicked.connect(self._toggle)
        self.keep.clicked.connect(self._keep_loop)
        state.project_replaced.connect(self.refresh)
        state.selection_changed.connect(self.refresh)
        state.loop_changed.connect(self.refresh)
        state.view_changed.connect(self.refresh)
        lyrics.lyrics_changed.connect(self.refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def refresh(self):
        project = self.state.project
        same_project = project is self._project
        self._project = project
        if not same_project:
            self.lyric_span = None
        if not self.isVisible() and same_project:
            return
        if not project:
            return
        sheet = self.lyrics.sheet()
        self.timed = line_times(sheet, project)
        selection = self.state.range() if self.state.has_range else None
        ranges = rehearsal_ranges(project, sheet, selection)
        if self.lyric_span is not None and self.lyric_span[1] <= project.length:
            ranges.insert(0, ("Last lyric selection", *self.lyric_span))
        previous = self.section.currentData() if same_project else None
        previous_name = self.section.currentText()
        self.section.blockSignals(True)
        self.section.clear()
        for label, start, end in ranges:
            self.section.addItem(label, (start, end))
        if previous:
            index = next((i for i, sample_range in enumerate(ranges)
                          if sample_range == (previous_name, *previous)), -1)
            if index < 0:
                index = next((i for i, (_, a, b) in enumerate(ranges) if (a, b) == previous), -1)
            if index >= 0:
                self.section.setCurrentIndex(index)
        self.section.blockSignals(False)
        self._update_controls()

    def select_lyric_span(self, span):
        self.lyric_span = span
        self.refresh()
        index = self.section.findText("Last lyric selection")
        if index >= 0:
            self.section.setCurrentIndex(index)

    def _update_controls(self, *_):
        span = self.active or self.section.currentData()
        preparing_or_playing = self.active is not None
        self.section.setEnabled(bool(span) and not preparing_or_playing)
        self.lead.setEnabled(bool(span) and not preparing_or_playing)
        self.prompter.setEnabled(bool(self.timed and span) and not preparing_or_playing)
        self.play.setEnabled(bool(span))
        self.keep.setEnabled(bool(span) and not preparing_or_playing)
        self.play.setText("End rehearsal" if preparing_or_playing else "Start rehearsal")
        self.progress.setVisible(preparing_or_playing)
        if not span:
            self.detail.setText("Add audio to choose a practice range.")
            self.cue.clear()
            return
        start, end = span
        self.detail.setText(f"{(end - start) / self.state.project.sr:.1f} seconds · Repeats until you stop")
        self.update_position(start)

    def set_active(self, span):
        self.active = span
        self._update_controls()

    def update_position(self, position):
        span = self.active or self.section.currentData()
        if not span:
            return
        start, end = span
        self.progress.setValue(round(1000 * max(0, min(position - start, end - start)) / (end - start)))
        cue = "Get ready" if position < start else ""
        if not cue:
            current, upcoming = cue_position(self.timed, position)
            if current >= 0:
                cue = self.timed[current][2].text
            elif upcoming < len(self.timed) and self.timed[upcoming][0] < end:
                cue = self.timed[upcoming][2].text
            else:
                cue = "Listen for your entrance"
        if cue != self.cue.text():
            self.cue.setText(cue)

    def _toggle(self):
        if self.active:
            self.studio.stop()
        else:
            span = self.section.currentData()
            if span:
                self.studio.start_rehearsal(span, self.lead.currentIndex(),
                                            self.prompter.isEnabled() and self.prompter.isChecked())

    def _keep_loop(self):
        span = self.section.currentData()
        if span:
            self.state.set_loop(span)
            self.state.status.emit("Practice range saved as the song loop")
