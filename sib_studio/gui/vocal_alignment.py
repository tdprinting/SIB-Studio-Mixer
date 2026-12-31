"""Review vocal timing edits and audition their effect before moving clips."""
from __future__ import annotations

from copy import copy
from dataclasses import replace
from math import ceil, floor

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QGridLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout)

from ..core import dsp, vocal_edit
from .audio_engine import make_click
from .widgets import fmt_time
from .workers import run_task


def _scope_picker(span, clip_ids):
    scope = QComboBox()
    scope.setAccessibleName("Edit scope")
    if clip_ids:
        scope.addItem("Selected clips", "clips")
    if span:
        scope.addItem("Clips fully inside the time selection", "range")
    scope.addItem("Whole track", "track")
    return scope


def _spin(label, unit, bottom, top, value):
    field = QSpinBox()
    field.setAccessibleName(label)
    field.setRange(bottom, top)
    field.setSingleStep(5)
    field.setSuffix(unit)
    field.setValue(value)
    field.setKeyboardTracking(False)
    return field


def _preview_pair(buffers, sr):
    peak = max(1.0, *(float(np.max(np.abs(clip))) for clip in buffers))
    fade = min(round(sr * 0.006), len(buffers[0]) // 4)
    return tuple(dsp.apply_fade(buffer / peak, fade, fade, "linear") for buffer in buffers)


class TimingReviewDialog(QDialog):
    def __init__(self, studio, project, target, span, clip_ids):
        super().__init__(studio)
        self.studio, self.project = studio, project
        self.target = replace(target, clips=[replace(clip) for clip in target.clips])
        self.span, self.clip_ids = span, frozenset(clip_ids)
        self.scope = _scope_picker(span, clip_ids)
        self.plan = None
        self._scan = self._preview = self._buffers = None
        self._side = None

    def setup_review(self, title, form, after_label, preview_tip, controls, extra_playback=None):
        self.setWindowTitle(title)
        self.setMinimumWidth(530)
        self.resize(630, 510)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 15, 16, 13)
        layout.setSpacing(9)
        heading = QLabel(title)
        heading.setObjectName("big")
        layout.addWidget(heading)
        target_label = QLabel(f"Moving {self.target.name}")
        target_label.setObjectName("muted")
        target_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(target_label)
        layout.addLayout(form)

        self.review = QPushButton("Find timing moves")
        self.review.clicked.connect(self.scan)
        layout.addWidget(self.review)
        self.moves = QTreeWidget()
        self.moves.setAccessibleName("Proposed timing moves")
        self.moves.setMinimumHeight(112)
        self.moves.setRootIsDecorated(False)
        self.moves.setUniformRowHeights(True)
        self.moves.setAlternatingRowColors(True)
        self.moves.setHeaderLabels(["Clip", "Original onset", "New onset", "Move"])
        for column, width in enumerate((200, 115, 115)):
            self.moves.setColumnWidth(column, width)
        self.moves.currentItemChanged.connect(self._change_excerpt)
        layout.addWidget(self.moves, 1)

        playback = QHBoxLayout()
        self.listen_buttons = [QPushButton("Hear original"), QPushButton(after_label)]
        for side, button in enumerate(self.listen_buttons):
            button.setCheckable(True)
            button.setToolTip(preview_tip)
            button.clicked.connect(lambda _checked, side=side: self.listen(side))
            playback.addWidget(button)
        self.stop = QPushButton("Stop")
        self.stop.clicked.connect(self.studio.stop_take_audition)
        playback.addWidget(self.stop)
        if extra_playback:
            playback.addStretch()
            playback.addWidget(extra_playback)
        layout.addLayout(playback)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = buttons.addButton("Apply moves", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_button.setObjectName("primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        for signal in (self.scope.currentIndexChanged, *controls):
            signal.connect(self._reset_review)
        self._reset_review()

    @property
    def preparing(self):
        return self._preview is not None

    def still_current(self, *extra_tracks):
        if self.studio.state.project is not self.project:
            return False
        return all((track := self.project.track(snapshot.id)) is not None and track.clips == snapshot.clips
                   for snapshot in (self.target, *extra_tracks))

    def _reset_review(self, *_):
        if self._scan is not None:
            self._scan.cancelled = True
            self._scan = None
        self.plan = None
        self.moves.clear()
        self.review.setEnabled(True)
        self.apply_button.setEnabled(False)
        self._change_excerpt()
        self.status.setText("Find the timing moves, then compare the original and proposed phrasing.")

    def scan(self):
        self._reset_review()
        mode = self.scope.currentData()
        planner, args, options = self.scan_settings()
        options.update(span=self.span if mode == "range" else None,
                       clip_ids=self.clip_ids if mode == "clips" else None)
        self.review.setEnabled(False)
        self.status.setText("Finding timing moves…")

        def job(task):
            return planner(*args, **options, cancel=lambda: task.cancelled)

        def done(result):
            if self._scan is task:
                self._scan = None
                self.review.setEnabled(True)
                self._show_plan(result)

        def failed(trace):
            if self._scan is task:
                self._scan = None
                self.review.setEnabled(True)
                self.status.setText(f"Couldn’t find timing moves. {trace.strip().splitlines()[-1]}")

        task = self._scan = run_task(job, done, failed)

    def _show_plan(self, result):
        self.plan = result
        sr = self.project.sr
        for move in result.moves:
            ms = move.shift * 1000 / sr
            item = QTreeWidgetItem([move.name, fmt_time(move.cue, sr), fmt_time(move.cue + move.shift, sr),
                                    f"{abs(ms):.1f} ms {'earlier' if ms < 0 else 'later'}"])
            item.setToolTip(0, move.name)
            self.moves.addTopLevelItem(item)
        count = len(result.moves)
        message = f"{count} proposed {'move' if count == 1 else 'moves'}." if count else "No timing moves found."
        self.status.setText(self.review_message(result, message))
        self.apply_button.setEnabled(bool(count))
        if count:
            self.moves.setCurrentItem(self.moves.topLevelItem(0))

    def _change_excerpt(self, *_):
        if self._side is not None or self._preview is not None:
            self.studio.stop_take_audition()
        self._buffers = None
        self._update_playback()

    def _update_playback(self):
        for side, button in enumerate(self.listen_buttons):
            button.setEnabled(self.moves.currentItem() is not None)
            button.setChecked(self._side == side)
        self.stop.setEnabled(self._side is not None)

    def listen(self, side):
        item = self.moves.currentItem()
        if item is None or self.plan is None:
            return
        self._side = side
        self._update_playback()
        if self.studio.engine.take_audition is not None:
            self.studio.engine.take_audition.side = side
        elif self._buffers is not None:
            self._play()
        elif self._preview is None:
            move = self.plan.moves[self.moves.indexOfTopLevelItem(item)]
            edited = replace(self.target, clips=self.plan.clips)
            job = self.preview_job(move, edited)

            def done(buffers):
                if self._preview is task:
                    self._preview = None
                    self._buffers = buffers
                    self._play()

            def failed(trace):
                if self._preview is task:
                    self.playback_ended()
                    self.status.setText(f"Couldn’t prepare the excerpt. {trace.strip().splitlines()[-1]}")

            task = self._preview = run_task(job, done, failed)

    def _play(self):
        try:
            self.studio.start_take_audition(self._buffers, self._side)
        except Exception as exc:
            self.playback_ended()
            self.status.setText(f"Couldn’t play the excerpt. {exc}")

    def playback_ended(self):
        if self._preview is not None:
            self._preview.cancelled = True
            self._preview = None
        self._side = None
        self._update_playback()

    def done(self, result):
        if self._scan is not None:
            self._scan.cancelled = True
            self._scan = None
        self.studio.stop_take_audition()
        super().done(result)


class VocalAlignmentDialog(TimingReviewDialog):
    def __init__(self, studio, project, target, guides, span=None, clip_ids=()):
        super().__init__(studio, project, target, span, clip_ids)
        self.guides = {guide.id: replace(guide, clips=[replace(clip) for clip in guide.clips]) for guide in guides}
        self.guide = QComboBox()
        self.guide.setAccessibleName("Guide vocal")
        self.guide.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.guide.setMinimumContentsLength(18)
        for guide in guides:
            self.guide.addItem(guide.name, guide.id)
        self.strength = _spin("Strength", "%", 10, 100, 75)
        self.strength.setToolTip("Lower values retain more of the double’s original timing.")
        self.limit = _spin("Maximum move", " ms", 10, 160, 80)
        self.split = QCheckBox("Split at long pauses")
        self.split.setChecked(True)
        self.split.setToolTip("Align phrases independently by splitting clips at quiet points.")
        form = QFormLayout()
        form.addRow("Guide vocal", self.guide)
        form.addRow("Align", self.scope)
        form.addRow("Strength", self.strength)
        form.addRow("Maximum move", self.limit)
        form.addRow(self.split)
        self.setup_review("Align vocal stack", form, "Hear aligned",
                          "Loop this excerpt. Dry guide on the left, stack on the right.",
                          (self.guide.currentIndexChanged, self.strength.valueChanged, self.limit.valueChanged,
                           self.split.toggled))

    def still_current(self):
        return super().still_current(self.guides[self.guide.currentData()])

    def scan_settings(self):
        return (vocal_edit.plan_alignment, (self.project, self.guides[self.guide.currentData()], self.target),
                dict(max_shift_ms=self.limit.value(), strength=self.strength.value() / 100,
                     split_first=self.split.isChecked()))

    def review_message(self, result, message):
        return message + " Moves outside the selection or into another clip were skipped." if result.protected else message

    def preview_job(self, move, edited):
        sr = self.project.sr
        first = max(0, min(move.cue, move.cue + move.shift) - sr // 5)
        guide = self.guides[self.guide.currentData()]
        last = min(max(guide.end, self.target.end, edited.end), first + 6 * sr)

        def job(task):
            buffers = []
            for track in (guide, self.target, edited):
                if task.cancelled:
                    raise InterruptedError()
                _, dry = self.project.render_track_dry(track, first, last)
                buffers.append(dry.mean(axis=1))
            lead, original, aligned = buffers
            return _preview_pair([np.column_stack((lead, stack)) for stack in (original, aligned)], sr)

        return job


class PhraseTimingDialog(TimingReviewDialog):
    def __init__(self, studio, project, target, span=None, clip_ids=()):
        super().__init__(studio, project, target, span, clip_ids)
        self.grid_project = copy(project)
        self.grid = QComboBox()
        self.grid.setAccessibleName("Beat grid")
        for label, division in (("1/4", 1), ("1/8", 2), ("1/8 triplet", 3), ("1/16", 4),
                                ("1/16 triplet", 6), ("1/32", 8)):
            self.grid.addItem(label, division)
        self.grid.setCurrentIndex(self.grid.findData(4))
        self.strength = _spin("Strength", "%", 10, 100, 60)
        self.strength.setToolTip("Pull the phrase this far toward the nearest grid line.")
        self.limit = _spin("Maximum move", " ms", 5, 250, 120)
        self.limit.setToolTip("Skip phrases whose proposed move exceeds this limit.")
        self.pocket = _spin("Timing pocket", " ms", -80, 80, 0)
        self.pocket.setToolTip("Negative values put the target ahead of the beat. Positive values put it behind.")
        self.split = QCheckBox("Split at long pauses")
        self.split.setChecked(True)
        self.split.setToolTip("Move phrases independently. Trim quiet gaps only when the moves need room.")
        self.click = QCheckBox("Beat click")
        self.click.setChecked(True)
        self.click.setToolTip("Play the project’s beat grid in both dry vocal previews.")
        self.click.toggled.connect(self._change_excerpt)
        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)
        form.addWidget(QLabel("Move"), 0, 0)
        form.addWidget(self.scope, 0, 1, 1, 3)
        form.addWidget(QLabel(f"Grid · {project.bpm:g} BPM"), 1, 0)
        form.addWidget(self.grid, 1, 1)
        form.addWidget(QLabel("Strength"), 1, 2)
        form.addWidget(self.strength, 1, 3)
        form.addWidget(QLabel("Maximum move"), 2, 0)
        form.addWidget(self.limit, 2, 1)
        form.addWidget(QLabel("Timing pocket"), 2, 2)
        form.addWidget(self.pocket, 2, 3)
        form.addWidget(self.split, 3, 0, 1, 4)
        self.setup_review("Quantize vocal phrases", form, "Hear proposed", "Loop the selected dry excerpt.",
                          (self.grid.currentIndexChanged, self.strength.valueChanged, self.limit.valueChanged,
                           self.pocket.valueChanged, self.split.toggled), self.click)

    def still_current(self):
        current, snapshot = self.project, self.grid_project
        return (super().still_current() and current.bpm == snapshot.bpm
                and current.beat_offset_s == snapshot.beat_offset_s and current.sr == snapshot.sr)

    def scan_settings(self):
        return (vocal_edit.plan_phrase_timing, (self.grid_project, self.target),
                dict(division=self.grid.currentData(), strength=self.strength.value() / 100,
                     max_ms=self.limit.value(), pocket_ms=self.pocket.value(), split_first=self.split.isChecked()))

    def review_message(self, result, message):
        if not result.scoped_clips:
            return "No active clips in this scope. Select a complete vocal clip or widen the time selection."
        if result.over_limit:
            message += f" {result.over_limit} exceeded the move limit."
        if result.protected:
            message += " Overlapping takes, nearby clips and selection edges can block moves."
        return message

    def preview_job(self, move, edited):
        project = self.grid_project
        sr, beat = project.sr, project.samples_per_beat()
        earliest = min(move.cue, move.cue + move.shift)
        latest = max(move.cue, move.cue + move.shift)
        # Use a whole number of beats so the click stays in time when the excerpt loops.
        first = max(0, earliest - round(0.65 * beat))
        beats = max(2, round(sr * 3 / beat), ceil((latest - first) / beat) + 1)
        last = first + round(beat * beats)
        click_enabled = self.click.isChecked()

        def job(task):
            buffers = []
            for track in (self.target, edited):
                if task.cancelled:
                    raise InterruptedError()
                _, dry = project.render_track_dry(track, first, last)
                buffers.append(dry)
            if click_enabled:
                click = _grid_click(project, first, last)
                buffers = [dry + click[:, None] for dry in buffers]
            return _preview_pair(buffers, sr)

        return job


def _grid_click(project, first, last):
    sr, beat = project.sr, project.samples_per_beat()
    origin = project.beat_offset_s * sr
    sounds = make_click(sr), make_click(sr, accent=True)
    click = np.zeros(last - first, np.float32)
    beat_index = floor((first - origin) / beat)
    for index in range(beat_index, floor((last - origin) / beat) + 1):
        start = round(origin + index * beat) - first
        sound = sounds[int(index % max(1, project.time_sig) == 0)]
        a, b = max(0, start), min(len(click), start + len(sound))
        if b > a:
            click[a:b] += sound[a - start:b - start] * 0.45
    return click
