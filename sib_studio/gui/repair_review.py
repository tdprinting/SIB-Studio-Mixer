"""Review a clip's repair candidates and audition them before writing a new source."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QHBoxLayout,
                               QLabel, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core import dsp, repair
from . import theme
from .widgets import fmt_time
from .workers import run_task


class RepairWaveform(QWidget):
    def __init__(self, sr):
        super().__init__()
        self.sr = sr
        self.view = None
        self.setMinimumHeight(150)
        self.setAccessibleName("Original and repaired waveform around the selected candidate")

    def set_candidate(self, source, region, values):
        if region is None:
            self.view = None
        else:
            pad = max(round(self.sr * .004), (region.end - region.start) * 2)
            start, end = max(0, region.start - pad), min(len(source), region.end + pad)
            dry = source[start:end, region.channel]
            wet = dry.copy()
            wet[region.start - start:region.end - start] = values
            self.view = dry, wet, region.start - start, region.end - start
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.SCREEN))
        rect = QRectF(12, 12, self.width() - 24, self.height() - 25)
        if self.view is None:
            p.setPen(QColor(theme.MUTED))
            p.drawText(rect, Qt.AlignCenter, "Select a candidate to inspect its waveform")
            return

        dry, wet, first, last = self.view
        dx = rect.width() / max(1, len(dry) - 1)
        marker = QColor(theme.AMBER)
        marker.setAlpha(37)
        p.fillRect(QRectF(rect.left() + first * dx, rect.top(), max(2, (last - first) * dx), rect.height()), marker)
        p.setPen(QColor(theme.GRID))
        for level in (.25, .5, .75):
            y = rect.top() + level * rect.height()
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        scale = .47 * rect.height() / max(.008, float(np.max(np.abs(dry))), float(np.max(np.abs(wet))))
        stride = max(1, len(dry) // 900)
        indices = sorted({*range(0, len(dry), stride), first, last - 1, len(dry) - 1})
        for samples, color, width in ((dry, theme.BLUE, 2.4), (wet, theme.TEAL, 1.45)):
            path = QPainterPath(QPointF(rect.left(), rect.center().y() - float(samples[0]) * scale))
            for i in indices[1:]:
                path.lineTo(rect.left() + i * dx, rect.center().y() - float(samples[i]) * scale)
            p.setPen(QPen(QColor(color), width))
            p.drawPath(path)


class RepairReviewDialog(QDialog):
    def __init__(self, studio, project, sources, effect_id=None, params=None):
        super().__init__(studio)
        self.studio, self.project = studio, project
        self.sources = sources
        self.file_update = None
        self._draft = None
        self._source = None
        self._regions = []
        self._job = None
        self._saving = self._closed = False
        self._preview = None
        self._side = None
        self.setWindowTitle("Repair review")
        self.setMinimumWidth(690)
        self.resize(805, 535)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(8)

        title = QLabel("Repair review")
        title.setObjectName("big")
        layout.addWidget(title)
        self.scan_controls = QWidget()
        scan_layout = QVBoxLayout(self.scan_controls)
        scan_layout.setContentsMargins(0, 0, 0, 0)
        scan_layout.setSpacing(6)
        source_bar = QHBoxLayout()
        source_bar.addWidget(QLabel("Source clip"))
        self.source_pick = QComboBox()
        self.source_pick.setAccessibleName("Source clip")
        self.source_pick.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.source_pick.setMinimumContentsLength(28)
        for source in sources:
            self.source_pick.addItem(f"{source.name}  ·  {fmt_time(source.start, project.sr)}")
        source_bar.addWidget(self.source_pick, 1)
        self.mode = QComboBox()
        self.mode.setAccessibleName("Repair type")
        self.mode.addItem("Clicks", "click")
        self.mode.addItem("Clipping", "clip")
        self.mode.setCurrentIndex(1 if effect_id == "declip" else 0)
        source_bar.addWidget(self.mode)
        scan_layout.addLayout(source_bar)

        settings = QHBoxLayout()
        self.threshold_label = QLabel()
        settings.addWidget(self.threshold_label)
        self.threshold = QDoubleSpinBox()
        self.threshold.setKeyboardTracking(False)
        self.threshold.setDecimals(1)
        self.threshold.setSingleStep(.5)
        settings.addWidget(self.threshold)
        settings.addWidget(QLabel("Max length"))
        self.duration = QDoubleSpinBox()
        self.duration.setAccessibleName("Maximum repair length")
        self.duration.setKeyboardTracking(False)
        self.duration.setDecimals(1)
        self.duration.setSingleStep(.1)
        self.duration.setSuffix(" ms")
        settings.addWidget(self.duration)
        self.scan_button = QPushButton("Scan")
        self.scan_button.clicked.connect(self.scan)
        settings.addWidget(self.scan_button)
        settings.addStretch()
        self.method = QComboBox()
        self.method.setAccessibleName("Clipping reconstruction")
        self.method.addItem("Cubic spline", "spline")
        self.method.addItem("Gentle spline", "gentle")
        self.method.setToolTip("Gentle spline limits how far the rebuilt peak rises above the plateau.")
        settings.addWidget(self.method)
        scan_layout.addLayout(settings)
        layout.addWidget(self.scan_controls)

        self.candidates = QTreeWidget()
        self.candidates.setAccessibleName("Detected repair candidates")
        self.candidates.setHeaderLabels(["Song time", "Channel", "Length"])
        self.candidates.setRootIsDecorated(False)
        self.candidates.setAlternatingRowColors(True)
        self.candidates.setUniformRowHeights(True)
        self.candidates.setMinimumHeight(118)
        self.candidates.setColumnWidth(0, 194)
        self.candidates.setColumnWidth(1, 137)
        self.candidates.currentItemChanged.connect(self._inspect)
        self.candidates.itemChanged.connect(self._update_selection)
        layout.addWidget(self.candidates, 1)

        row = QHBoxLayout()
        self.check_all = QPushButton("Check all")
        self.uncheck_all = QPushButton("Uncheck all")
        self.check_all.clicked.connect(lambda: self._check_all(True))
        self.uncheck_all.clicked.connect(lambda: self._check_all(False))
        row.addWidget(self.check_all)
        row.addWidget(self.uncheck_all)
        row.addStretch()
        self.count = QLabel()
        self.count.setObjectName("muted")
        row.addWidget(self.count)
        layout.addLayout(row)

        self.wave = RepairWaveform(project.sr)
        layout.addWidget(self.wave, 1)
        legend = QHBoxLayout()
        for text, color in (("● Original", theme.BLUE), ("● Repaired", theme.TEAL)):
            label = QLabel(text)
            label.setStyleSheet(f"color:{color}")
            legend.addWidget(label)
        legend.addStretch()
        self.detail = QLabel()
        self.detail.setObjectName("muted")
        legend.addWidget(self.detail)
        layout.addLayout(legend)

        audio = QHBoxLayout()
        self.play_buttons = []
        for side, label in enumerate(("Hear original", "Hear repair", "Difference")):
            button = QPushButton(label, checkable=True)
            button.clicked.connect(lambda _checked=False, side=side: self._listen(side))
            audio.addWidget(button)
            self.play_buttons.append(button)
        self.stop = QPushButton("Stop")
        self.stop.clicked.connect(studio.stop_take_audition)
        audio.addWidget(self.stop)
        audio.addStretch()
        self.trim = QCheckBox("Trim clip to −1 dBFS if needed")
        self.trim.setToolTip("Lower the clip gain if repaired peaks need headroom.")
        audio.addWidget(self.trim)
        layout.addLayout(audio)

        footer = QHBoxLayout()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")
        footer.addWidget(self.status, 1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Apply | QDialogButtonBox.Cancel)
        self.apply = self.buttons.button(QDialogButtonBox.Apply)
        self.apply.setObjectName("primary")
        self.apply.clicked.connect(self._apply)
        self.buttons.rejected.connect(self.reject)
        footer.addWidget(self.buttons)
        layout.addLayout(footer)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self._set_mode(params)
        self.mode.currentIndexChanged.connect(lambda: self._set_mode())
        self.threshold.valueChanged.connect(self._invalidate)
        self.duration.valueChanged.connect(self._invalidate)
        self.source_pick.currentIndexChanged.connect(self._invalidate)
        self.method.currentIndexChanged.connect(self._inspect)
        self._update_selection()
        self._sync_audio()
        QTimer.singleShot(0, self.scan)

    @property
    def preparing(self):
        return False

    def _set_mode(self, params=None):
        params = params or {}
        clipping = self.mode.currentData() == "clip"
        self.threshold_label.setText("Plateau level" if clipping else "Click threshold")
        self.threshold.setAccessibleName(self.threshold_label.text())
        self.threshold.setToolTip("Minimum plateau level as a percentage of the peak in each channel."
                                  if clipping else "Ratio to the local high-frequency level. Lower finds quieter clicks.")
        with QSignalBlocker(self.threshold), QSignalBlocker(self.duration):
            self.threshold.setRange(80 if clipping else 2, 100 if clipping else 20)
            self.threshold.setSuffix(" %" if clipping else " ×")
            self.threshold.setValue(params.get("threshold", 97) if clipping else params.get("sensitivity", 6))
            self.duration.setRange(.5, 20 if clipping else 6)
            self.duration.setValue(params.get("max_run_ms", 6) if clipping else params.get("max_click_ms", 2))
        self.method.setVisible(clipping)
        self.trim.setVisible(clipping)
        self._invalidate()

    def _invalidate(self):
        if self._side is not None:
            self.studio.stop_take_audition()
        self.candidates.clear()
        self._draft = None
        self._source = None
        self._regions = []
        self._inspect()
        self._update_selection()
        capture = self.sources[self.source_pick.currentIndex()]
        start = fmt_time(capture.scan_start, self.project.sr)
        end = fmt_time(capture.scan_end, self.project.sr)
        self.status.setText(f"Scan range {start}–{end}")

    def _check_source(self, draft):
        if draft.current(self.studio.state.project):
            return True
        self._invalidate()
        self.status.setText("The source changed. Reopen Repair review to scan the new clip.")
        return False

    def scan(self):
        if self._closed or self._job is not None:
            return
        self._invalidate()
        capture = self.sources[self.source_pick.currentIndex()]
        draft = repair.RepairDraft(self.project, capture)
        if not self._check_source(draft):
            return
        self._draft = draft
        kind = self.mode.currentData()
        threshold = self.threshold.value() / 100 if kind == "clip" else self.threshold.value()
        duration = self.duration.value()
        self.scan_controls.setEnabled(False)
        self.status.setText("Scanning the source clip…")

        def job(task):
            if task.cancelled:
                raise InterruptedError()
            result = capture.scan(draft, kind, threshold, duration)
            if task.cancelled:
                raise InterruptedError()
            return result

        def ready(result):
            if self._closed:
                return
            self._job = None
            self.scan_controls.setEnabled(True)
            if self._draft is not draft or not self._check_source(draft):
                return
            self._source, self._regions = result
            with QSignalBlocker(self.candidates):
                for i, candidate in enumerate(self._regions):
                    stamp = fmt_time(capture.song_sample(candidate.start), self.project.sr)
                    channel = "Mono" if self._source.shape[1] == 1 else ("Left", "Right")[candidate.channel]
                    length = (candidate.end - candidate.start) * 1000 / self.project.sr
                    item = QTreeWidgetItem([stamp, channel, f"{length:.2f} ms"])
                    item.setData(0, Qt.UserRole, i)
                    item.setCheckState(0, Qt.Unchecked)
                    self.candidates.addTopLevelItem(item)
            if self._regions:
                self.candidates.setCurrentItem(self.candidates.topLevelItem(0))
            self._update_selection()
            if not self._regions:
                self.status.setText("No repair candidates found in this range.")

        self._job = run_task(job, ready, self._failed, on_interrupted=self._interrupted)

    def _checked(self):
        return [self._regions[i] for i in range(len(self._regions))
                if self.candidates.topLevelItem(i).checkState(0) == Qt.Checked]

    def _check_all(self, enabled):
        with QSignalBlocker(self.candidates):
            for i in range(self.candidates.topLevelItemCount()):
                self.candidates.topLevelItem(i).setCheckState(0, Qt.Checked if enabled else Qt.Unchecked)
        self._update_selection()

    def _update_selection(self):
        picked, total = len(self._checked()), len(self._regions)
        self.count.setText(f"{picked} checked · {total} found")
        self.apply.setText("Apply repair" if picked == 1 else f"Apply {picked} repairs" if picked else "Apply repairs")
        self.apply.setEnabled(bool(picked) and not self._saving)
        self.check_all.setEnabled(picked < total and not self._saving)
        self.uncheck_all.setEnabled(bool(picked) and not self._saving)

    def _inspect(self):
        if self._side is not None:
            self.studio.stop_take_audition()
        self._preview = None
        item = self.candidates.currentItem()
        region = self._regions[item.data(0, Qt.UserRole)] if item is not None and self._regions else None
        if region is None:
            self.wave.set_candidate(None, None, None)
            self.detail.clear()
        else:
            kind, method = self.mode.currentData(), self.method.currentData()
            values = repair.rebuild(self._source, region, kind, method)
            self.wave.set_candidate(self._source, region, values)
            level = float(dsp.lin_to_db(np.max(np.abs(values))))
            if kind == "clip":
                self.detail.setText(f"Rebuilt source peak {level:+.1f} dBFS")
            else:
                self.detail.setText(f"{region.end - region.start} samples")
            self.status.setText("Check the candidates you want to repair. Preview plays the source clip.")
        self._sync_audio()

    def _listen(self, side):
        if self._closed or self._job is not None or self._draft is None or not self._check_source(self._draft):
            return
        player = self.studio.engine.take_audition
        if player is not None:
            player.side = side
        else:
            item = self.candidates.currentItem()
            region = self._regions[item.data(0, Qt.UserRole)]
            if self._preview is None:
                clip = self.sources[self.source_pick.currentIndex()]
                self._preview = repair.repair_excerpt(self._source, region, self.project.sr,
                                                       self.mode.currentData(), self.method.currentData(),
                                                       (clip.src_in, clip.src_in + clip.length))
            try:
                self.studio.start_take_audition(self._preview, side)
            except Exception as exc:
                self._sync_audio()
                self.status.setText(f"Couldn't start audio · {exc}")
                return
        self._side = side
        self._sync_audio()

    def _sync_audio(self):
        ready = self.candidates.currentItem() is not None and bool(self._regions) and not self._saving
        for i, button in enumerate(self.play_buttons):
            button.setEnabled(ready)
            button.setChecked(i == self._side)
        self.stop.setEnabled(self._side is not None)

    def playback_ended(self):
        self._side = None
        self._sync_audio()

    def _apply(self):
        draft, source = self._draft, self._source
        regions = self._checked()
        if self._closed or self._job is not None or not regions or draft is None:
            return
        self.studio.stop_take_audition()
        if not self._check_source(draft):
            return
        kind, method = self.mode.currentData(), self.method.currentData()
        trim = kind == "clip" and self.trim.isChecked()
        self._saving = True
        self._update_selection()
        self._sync_audio()
        self.scan_controls.setEnabled(False)
        self.candidates.setEnabled(False)
        self.trim.setEnabled(False)
        self.status.setText("Saving repaired audio…")

        def job(task):
            if task.cancelled:
                raise InterruptedError()
            changed = draft.stage(source, regions, kind, method, trim)
            if task.cancelled:
                draft.discard()
                raise InterruptedError()
            return changed

        def ready(changed):
            if self._closed:
                draft.discard()
                return
            if self._draft is not draft or not changed:
                draft.discard()
                self._failed("No changes were made. Try another candidate or repair method.")
                return
            self._job = None
            self._saving = False
            self.file_update = draft
            self.accept()

        self._job = run_task(job, ready, self._failed, on_interrupted=self._interrupted)

    def _interrupted(self):
        self._failed("Repair cancelled.")

    def _failed(self, trace):
        if self._closed:
            return
        self._job = None
        self._saving = False
        for widget in (self.scan_controls, self.candidates, self.trim, self.buttons.button(QDialogButtonBox.Cancel)):
            widget.setEnabled(True)
        self._update_selection()
        self._sync_audio()
        self.status.setText(trace.strip().splitlines()[-1])

    def done(self, result):
        if self._saving and result == QDialog.Accepted:
            return
        self._closed = True
        if self._job is not None:
            self._job.cancelled = True
        super().done(result)
