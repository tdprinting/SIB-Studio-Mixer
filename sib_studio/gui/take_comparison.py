"""The Take Coach controls for matched audition and phrase comping."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from ..core import coach
from .widgets import fmt_time
from .workers import run_task


class TakeComparison(QWidget):
    def __init__(self, state, studio):
        super().__init__()
        self.state = state
        self.studio = studio
        self._track = None
        self._selection = None
        self._clips = []
        self._context = None
        self._job = None
        self._buffers = None
        self._side = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 9, 6, 4)
        layout.setSpacing(8)
        form = QFormLayout()
        self.take_a = self._take_picker()
        self.take_b = self._take_picker()
        form.addRow("Take A", self.take_a)
        form.addRow("Take B", self.take_b)
        layout.addLayout(form)
        self.range_label = QLabel()
        self.range_label.setTextFormat(Qt.TextFormat.PlainText)
        self.range_label.setWordWrap(True)
        self.range_label.setObjectName("muted")
        layout.addWidget(self.range_label)

        play = QHBoxLayout()
        self.listen = [QPushButton("Listen A"), QPushButton("Listen B")]
        self.stop_btn = QPushButton("Stop")
        for side, button in enumerate(self.listen):
            button.setCheckable(True)
            button.setToolTip("Loop the phrase at matched loudness. Switching keeps your place in the phrase.")
            button.clicked.connect(lambda _checked, side=side: self.play(side))
            play.addWidget(button, 1)
        self.stop_btn.clicked.connect(self.studio.stop_take_audition)
        play.addWidget(self.stop_btn)
        layout.addLayout(play)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(5)
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("Position within the audition phrase")
        layout.addWidget(self.progress)

        comp = QHBoxLayout()
        self.use = [QPushButton("Use A for phrase"), QPushButton("Use B for phrase")]
        for side, button in enumerate(self.use):
            button.setToolTip("Place this phrase on top of the vocal lane. The original takes remain available.")
            button.clicked.connect(lambda _checked, side=side: self.comp(side))
            comp.addWidget(button, 1)
        layout.addLayout(comp)
        layout.addStretch(1)

        self.take_a.currentIndexChanged.connect(self._fill_b)
        self.take_b.currentIndexChanged.connect(self._pair_changed)
        for signal in (state.project_replaced, state.selected_track_changed, state.selection_changed,
                       state.tracks_changed):
            signal.connect(lambda *_: self.refresh())
        state.track_modified.connect(lambda tid: self.refresh() if tid == self._track else None)
        self.refresh()

    @staticmethod
    def _take_picker():
        picker = QComboBox()
        picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        picker.setMinimumContentsLength(12)
        picker.setPlaceholderText("Choose a take")
        return picker

    @staticmethod
    def _fill_picker(picker, clips, selected=None):
        picker.blockSignals(True)
        picker.clear()
        for clip in clips:
            extra = " · muted" if clip.muted else ""
            picker.addItem(clip.name + extra, clip.id)
        if clips:
            index = picker.findData(selected)
            picker.setCurrentIndex(index if index >= 0 else 0)
        picker.blockSignals(False)

    def refresh(self, preferred=None, position=None):
        project = self.state.project
        track = project.track(self.state.current_track) if project and self.state.current_track else None
        previous = self.take_a.currentData() if track and track.id == self._track else None
        self._track = track.id if track and track.kind == "vocal" else None
        self._selection = self.state.range_for_track(self._track)
        self._clips = [c for c in reversed(track.clips) if not c.is_comp and c.length > 0] if self._track else []
        if self._selection is not None:
            a, b = self._selection
            self._clips = [c for c in self._clips if c.start <= a and b <= c.end]
        choice = preferred or previous
        if not any(c.id == choice for c in self._clips) and self._clips:
            pos = self.state.playhead if position is None else position
            nearby = [c for c in self._clips if c.start <= pos < c.end]
            options = nearby + [c for c in self._clips if c not in nearby]
            choice = next((a.id for a in options if any(coach.shared_phrase(a, b) for b in self._clips)),
                          options[0].id)
        self._fill_picker(self.take_a, self._clips, choice)
        self._fill_b()

    def _clip(self, picker):
        return next((clip for clip in self._clips if clip.id == picker.currentData()), None)

    def _fill_b(self, *_):
        previous = self.take_b.currentData()
        a = self._clip(self.take_a)
        self._fill_picker(self.take_b, [b for b in self._clips if coach.shared_phrase(a, b)], previous)
        self._pair_changed()

    def _pair_changed(self, *_):
        a, b = self._clip(self.take_a), self._clip(self.take_b)
        span = coach.shared_phrase(a, b, self._selection)
        project = self.state.project
        context = (project, self._track, span, a.to_dict(), b.to_dict()) if span else None
        if context != self._context:
            if self._job is not None or self._side is not None:
                self.studio.stop_take_audition()
            self._context = context
            self._buffers = None
        if span:
            start, end = (fmt_time(pos, project.sr) for pos in span)
            source = "Timeline selection" if self._selection else "Shared overlap"
            self.range_label.setText(f"{source} · {start} to {end}\nDry playback with matched loudness")
        elif not self._track:
            self.range_label.setText("Select a vocal track with two takes.")
        elif self._selection:
            self.range_label.setText("Choose a range covered by both takes.")
        elif self._clips:
            self.range_label.setText("Record or import another take that overlaps this one.")
        else:
            self.range_label.setText("Add two overlapping takes to this track.")
        self._update_buttons()

    def _update_buttons(self):
        for side, button in enumerate(self.listen):
            button.setEnabled(self._context is not None)
            button.setChecked(self._side == side)
        for button in self.use:
            button.setEnabled(self._context is not None)
        self.stop_btn.setEnabled(self._side is not None)
        self.progress.setVisible(self._side is not None)
        if self._job is not None:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 1000)

    def play(self, side):
        if not self._context:
            return
        if self.studio.engine.recording or self.studio._busy:
            self.state.status.emit("Stop the current transport task before comparing takes.")
            self._update_buttons()
            return
        self._side = side
        audition = self.studio.engine.take_audition
        if audition is not None:
            audition.side = side
        elif self._buffers is not None:
            self._start_output()
        elif self._job is None:
            project, _, span, _, _ = self._context
            takes = tuple(replace(self._clip(picker)) for picker in (self.take_a, self.take_b))

            def prepare(task):
                return coach.compare_audio(project, takes, span, lambda: task.cancelled)

            def ready(buffers):
                if self._job is task:
                    self._job = None
                    self._buffers = buffers
                    self._start_output()

            def failed(trace):
                if self._job is task:
                    self.playback_ended()
                    self.state.status.emit(f"Couldn't prepare the takes · {trace.strip().splitlines()[-1]}")

            task = self._job = run_task(prepare, ready, failed)
        self._update_buttons()

    def _start_output(self):
        side = self._side
        try:
            self.studio.start_take_audition(self._buffers, side)
        except Exception as exc:
            self.playback_ended()
            self.state.status.emit(f"Couldn't play the takes · {exc}")
        else:
            self._side = side
            self._update_buttons()

    def playback_ended(self):
        if self._job is not None:
            self._job.cancelled = True
            self._job = None
        self._side = None
        self.progress.reset()
        self._update_buttons()

    @property
    def preparing(self):
        return self._job is not None

    def follow(self, audition):
        if audition is not None:
            self.progress.setValue(int(1000 * audition.position / len(audition.buffers[0])))

    def comp(self, side):
        if self._context:
            _, track, span, _, _ = self._context
            clip = self._clip((self.take_a, self.take_b)[side])
            if clip:
                self.studio.use_take_for_phrase(track, clip.id, span)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def hideEvent(self, event):
        super().hideEvent(event)
        if self._job is not None or self._side is not None:
            self.studio.stop_take_audition()
