"""Audition the same phrase across three editable Beat Maker drafts."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from . import theme
from .workers import run_task
from ..core.beatgen import compare, engine, sounds, workstation


class _Wave(QWidget):
    """All three takes share a vertical scale, a bar grid and a playhead."""
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.peaks = ()
        self.chords = ()
        self.position = None
        self.selected = False
        self.setMinimumSize(300, 46+self.fontMetrics().height())
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.SCREEN))
        width, height = self.width(), self.height()
        if self.chords:
            strip = self.fontMetrics().height()+4
            height -= strip
            for j, chord in enumerate(self.chords):
                playing = self.selected and self.position is not None and j == int(4*self.position)
                left, right = round(width*j/4), round(width*(j+1)/4)
                p.fillRect(left, height, right-left, strip, QColor(theme.LINE_HI if playing else theme.LANE_B))
                p.setPen(QColor(theme.AMBER if playing else theme.TEXT if self.selected else theme.MUTED))
                p.drawText(left, height, right-left, strip, Qt.AlignCenter, chord)
        for beat in range(1,16):
            x = round(width*beat/16)
            p.setPen(QColor(theme.DIM if not beat % 4 else theme.LINE))
            p.drawLine(x, 0, x, height if beat % 4 else self.height())
        if len(self.peaks):
            stride = width/len(self.peaks)
            p.setPen(QPen(QColor(theme.LIME if self.selected else theme.MUTED), max(1., stride*.76)))
            for j, level in enumerate(self.peaks):
                x = int((j+.5)*stride)
                half = max(1, round(level*(height/2-3)))
                p.drawLine(x, height//2-half, x, height//2+half)
        if self.position is not None:
            x = round(width*self.position)
            p.setPen(QPen(QColor(theme.AMBER), 2.))
            p.drawLine(x, 0, x, height)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()


class BeatComparison(QDialog):
    """Only the accepted plan goes on to a full render and enters Beat Brain."""

    CACHE_BYTES = 80 * 1024**2

    def __init__(self, panel, options, mutes, samples):
        super().__init__(panel)
        self.studio = panel.win
        self.rate = int(self.studio.engine.sr)
        self.options, self.mutes, self.samples = options, mutes, samples
        self.plans = []
        self.selected = 0
        self._cache = {}
        self._playback = None
        self._job = self._audition = None
        self._closed = False
        self.setWindowTitle("Beat Maker · Compare takes")
        self.setMinimumWidth(510)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        header = QHBoxLayout()
        title = QLabel("Compare takes")
        title.setObjectName("pageTitle")
        header.addWidget(title, 1)
        self.monitor = QComboBox()
        self.monitor.setAccessibleName("Playback monitor")
        self.monitor.setToolTip("Press M to check mono or a small speaker (mono, 190 Hz to 7.8 kHz). "
                                "These checks only affect preview playback.")
        for mode, name in compare.MONITORS.items():
            self.monitor.addItem(name, mode)
        self.monitor.setEnabled(False)
        self.monitor.currentIndexChanged.connect(self._monitor_changed)
        QShortcut(QKeySequence("M"), self, activated=self._next_monitor)
        header.addWidget(self.monitor)
        self.passage = QComboBox()
        self.passage.setAccessibleName("Four-bar section")
        self.passage.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.passage.setMinimumContentsLength(12)
        self.passage.setEnabled(False)
        self.passage.activated.connect(self.prepare)
        header.addWidget(self.passage)
        layout.addLayout(header)
        self.summary = QLabel("Auto Producer is choosing three takes in the same key and tempo.")
        self.summary.setObjectName("muted")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        rows = QGridLayout()
        rows.setColumnStretch(1, 1)
        rows.setHorizontalSpacing(14)
        self.buttons, self.waves, self.labels = [], [], []
        for i, source in enumerate(panel.take_buttons):
            button = QPushButton(f"{i+1}   {source.text().splitlines()[0]}")
            button.setToolTip(source.toolTip())
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setMinimumHeight(48)
            button.setEnabled(False)
            wave = _Wave()
            label = QLabel()
            label.setTextFormat(Qt.PlainText)
            label.setObjectName("muted")
            label.setWordWrap(True)
            rows.addWidget(button, 2*i, 0, 2, 1)
            rows.addWidget(label, 2*i, 1)
            rows.addWidget(wave, 2*i+1, 1)
            button.clicked.connect(lambda _, k=i: self.listen(k))
            wave.clicked.connect(button.click)
            QShortcut(QKeySequence(str(i+1)), self, activated=button.click)
            self.buttons.append(button)
            self.waves.append(wave)
            self.labels.append(label)
        layout.addLayout(rows)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        footer = QHBoxLayout()
        self.play = QPushButton("Play")
        self.play.setEnabled(False)
        self.play.setAutoDefault(False)
        self.play.clicked.connect(self.toggle)
        QShortcut(QKeySequence("Space"), self, activated=self.play.click)
        footer.addWidget(self.play)
        self.learn = QPushButton("Learn from takes…")
        self.learn.setAutoDefault(False)
        self.learn.setEnabled(False)
        self.learn.clicked.connect(self._teach)
        footer.addWidget(self.learn)
        footer.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.use = QPushButton("Use take")
        self.use.setObjectName("primary")
        self.use.setMinimumWidth(self.use.fontMetrics().horizontalAdvance("Use Bounce") + 46)
        self.use.setEnabled(False)
        self.use.clicked.connect(self.accept)
        footer.addWidget(self.use)
        layout.addLayout(footer)
        self.clock = QTimer(self)
        self.clock.setInterval(40)
        self.clock.timeout.connect(self.tick)
        QTimer.singleShot(0, self, self.prepare)

    def prepare(self):
        if self._closed or self._job:
            return
        self.stop()
        self._playback = None
        key = self.passage.currentText()
        if key in self._cache:
            self._ready((self.plans, key, self._cache[key]))
            return
        self.progress.setValue(0)
        self.progress.show()
        self._controls(False)
        self.status.setText("Writing 12 drafts…" if not self.plans else "Preparing four bars…")
        for wave in self.waves:
            wave.peaks = ()
            wave.chords = ()
            wave.update()
        plans, opts = self.plans, self.options
        sr, samples, mutes = self.rate, self.samples, self.mutes

        def work(task):
            def cancelled():
                return task.cancelled
            takes = plans or workstation.compose(True, **opts, cancel=cancelled)
            sections = compare.shared(takes)
            if not sections:
                raise ValueError("Choose an arrangement with a shared four-bar section.")
            passage = key or sections[0]
            audio = compare.render(takes, passage, sr, samples=samples, mutes=mutes,
                                   progress=task.report, cancel=cancelled)
            return takes, passage, audio

        self._job = run_task(work, self._ready, self._failed, self._progress)

    def _teach(self):
        if self._job or self._closed or len(self.plans) != 3:
            return
        from .take_lesson import TakeLesson
        self.stop()
        panel = self.parentWidget()
        plans = [dict(p, mixer=dict(muted=list(self.mutes), solo=[])) for p in self.plans]
        dialog = TakeLesson(self, plans, panel.brain)
        try:
            dialog.exec()
            if dialog.changed:
                panel._update_brain()
                self.status.setText("Updated local preferences. Your takes are unchanged.")
        finally:
            dialog.deleteLater()

    def _controls(self, enabled):
        self.play.setEnabled(enabled)
        self.learn.setEnabled(enabled and len(self.plans) == 3 and hasattr(self.parentWidget(), "brain"))
        self.use.setEnabled(enabled)
        self.monitor.setEnabled(enabled)
        self.passage.setEnabled(enabled and self.passage.count() > 1)
        for button in self.buttons:
            button.setEnabled(enabled)

    @Slot(str, float)
    def _progress(self, text, fraction):
        if not self._closed and self._job:
            self.status.setText(text)
            self.progress.setValue(round(100*fraction))

    @Slot(str)
    def _failed(self, error):
        self._job = None
        if not self._closed:
            self.progress.hide()
            self._controls(False)
            self.passage.setEnabled(self.passage.count() > 1)
            self.status.setText((error.strip() or "Unable to prepare this section.").splitlines()[-1])

    @Slot(object)
    def _ready(self, result):
        self._job = None
        if self._closed:
            return
        self.plans, key, audio = result
        # At a slow tempo four bars can last 24 seconds. Bound the cache
        # even on a 192 kHz device, keeping the most recent section first.
        self._cache.pop(key, None)
        self._cache[key] = audio
        while (len(self._cache) > 1 and
               sum(x.nbytes for group in self._cache.values() for x in group) > self.CACHE_BYTES):
            self._cache.pop(next(iter(self._cache)))
        if not self.passage.count():
            self.passage.addItems(compare.shared(self.plans))
            self.passage.setCurrentText(key)
        def players(p):
            melody = sounds.label(p["sounds"]["melody"])
            if engine.songcraft.active(p, "trade_leads"):
                melody += " / " + sounds.label(p["vocal_hook"]["sound"])
            chords = sounds.label(p["sounds"]["chords"])
            window = engine.beat_switch.key_window(p)
            if window and window[1] <= compare.passages(p)[key][0] < window[2]:
                chords = engine.beat_switch.KEYS[window[0]]
            return melody, chords, sounds.label(p["sounds"]["counter"])
        bands = [players(p) for p in self.plans]
        same = len(set(bands)) == 1
        labels = engine.country.take_labels(self.plans)
        summary = f"{engine.describe(self.plans[0], show_band=not labels)}\nFour bars · Matched loudness"
        for i, (button, plan) in enumerate(zip(self.buttons, self.plans)):
            caption = f"{i+1}   {plan['take']}"
            button.setText(f"{caption}\n{labels[i]}" if i in labels else caption)
        if same:
            summary += "\n" + "  ·  ".join(bands[0])
        self.summary.setText(summary)
        self.progress.hide()
        peak = max(.001, max(float(np.max(np.abs(y))) for y in audio))
        for p, y, wave, label, names in zip(self.plans, audio, self.waves, self.labels, bands):
            size = max(1, len(y)//160)
            count = len(y)//size
            wave.peaks = np.max(np.abs(y[:size*count].reshape(count,-1)),axis=1)/peak
            wave.chords = compare.chart(p, key)
            wave.setAccessibleName(p["take"] + " · " + ", ".join(wave.chords))
            feel = engine.song_flow.CHOICES.get(engine.song_flow.mode(p))
            effect = engine.motion.NAMES.get((p.get("effect") or {}).get("mode"))
            detail = [name for name in (feel, effect) if name]
            start = compare.passages(p)[key][0]//16+1
            detail.append(f"Bars {start}–{start+3}")
            kit = sounds.label(p["sounds"]["drums"])
            bass = sounds.label(p["sounds"]["bass"])
            if engine.sub_bass.supported(p):
                bass += " · " + engine.sub_bass.label(p).replace(" 808", "")
            label.setText("  ·  ".join([*(detail if same else names), kit]))
            extra = []
            if window := engine.beat_switch.key_window(p):
                sid, lo, hi = window
                extra.append(f"Bars {lo//16+1}–{hi//16}: {engine.beat_switch.KEYS[sid]} on chords")
            if engine.hi_hats.available(p):
                extra.append("Hi-hats: "+engine.hi_hats.STYLES[engine.hi_hats.style(p)][0])
                pitch = engine.hi_hats.tuning(p)
                if pitch != "flat":
                    extra.append("Roll pitch: "+engine.hi_hats.PITCHES[pitch][0])
            if engine.backbeat.style(p) != "written":
                extra.append("Backbeat: "+engine.backbeat.STYLES[engine.backbeat.style(p)][0])
            label.setToolTip("  ·  ".join([*(names if same else detail), bass, kit, *extra]))
        self._controls(True)
        self._monitor_changed()
        self.listen(self.selected)

    def _next_monitor(self):
        if self.monitor.isEnabled():
            self.monitor.setCurrentIndex((self.monitor.currentIndex()+1) % self.monitor.count())

    def _monitor_changed(self):
        if self._closed or not self.monitor.isEnabled():
            return
        audio = self._cache[self.passage.currentText()]
        self._playback = compare.monitor(audio, self.rate, self.monitor.currentData())
        if self._audition is not None and self._audition is self.studio.engine.take_audition:
            self._audition.replace_buffers(self._playback)

    def listen(self, index):
        if self._closed or not self.play.isEnabled():
            return
        self.selected = index
        self.use.setText("Use " + self.plans[index]["take"])
        for i, (button, wave) in enumerate(zip(self.buttons, self.waves)):
            wave.selected = i == index
            button.setChecked(wave.selected)
            wave.update()
        current = self.studio.engine.take_audition
        if current is not None and current is self._audition:
            current.side = index
            return
        if current is not None or self.studio.engine.playing or self.studio.engine.recording:
            self.status.setText("Stop the session transport before comparing takes.")
            return
        try:
            self.studio.start_take_audition(self._playback, index)
        except Exception as ex:
            self.status.setText(f"Playback failed: {ex}")
            return
        self._audition = self.studio.engine.take_audition
        self.status.setText("1, 2, 3 · Switch take     Space · Play or stop     M · Change monitor")
        self.play.setText("Stop")
        self.clock.start()

    def tick(self):
        if self._audition is None or self._audition is not self.studio.engine.take_audition:
            self.stop()
            return
        position = self._audition.position / len(self._audition.buffers[0])
        for wave in self.waves:
            wave.position = position
            wave.update()

    def stop(self):
        self.clock.stop()
        if self._audition is not None and self._audition is self.studio.engine.take_audition:
            self.studio.stop_take_audition()
        self._audition = None
        self.play.setText("Play")
        for wave in self.waves:
            wave.position = None
            wave.update()

    def toggle(self):
        if self._audition is not None:
            self.stop()
        else:
            self.listen(self.selected)

    def done(self, result):
        self._closed = True
        if self._job:
            self._job.cancelled = True
        self.stop()
        self._playback = None
        self._cache.clear()
        super().done(result)
