"""Stage bar: Write → Record → Edit & Tune → Mix & Finish.

Picking a stage shows only the tools for that part of making a song (side panel pages and
toolbar buttons). The stage the Song checklist says comes next gets a softly pulsing dot.
"All tools" brings every page and button back for power users.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QPropertyAnimation, QEasingCurve, QTimer, QRect, QVariantAnimation, QSize
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import QSizePolicy, QFrame, QHBoxLayout, QPushButton, QLabel, QToolButton, QWidget

from . import theme, glass
from .navigation import STAGES

PHASE_STAGE = {"Prep": "write", "Write": "write", "Rehearse": "record", "Record": "record", "Edit": "edit",
               "Mix": "mix", "Finish": "mix"}


class _StageBtn(QPushButton):
    def __init__(self, num, key, label, icon, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("stageBtn")
        self.full = label.replace("&", "&&")
        self.short = label.split(" ")[0]
        self.setText(self.full)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)   # may shrink to the short label
        self.setIcon(glass.glyph_icon(icon, theme.MUTED, 16, active_color=theme.TEXT))
        self.setIconSize(QSize(16, 16))
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.suggested = False
        self._pulse = 0.0

    def sizeHint(self):
        s = super().sizeHint()
        return QSize(s.width() + 8, max(s.height(), 34))

    def minimumSizeHint(self):           # the short label, so a narrow window can still fit the bar
        s = self.sizeHint()
        fm = self.fontMetrics()
        return QSize(s.width() - fm.horizontalAdvance(self.text()) + fm.horizontalAdvance(self.short), s.height())

    def set_compact(self, on):
        t = self.short if on else self.full
        if self.text() != t:
            self.setText(t)
            self.setToolTip(self.toolTip())

    def set_pulse(self, v):
        self._pulse = v
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.suggested:
            a = int(120 + 135 * self._pulse)
            c = QColor(theme.LIME)
            c.setAlpha(a)
            p.setBrush(c)
            p.setPen(Qt.NoPen)
            rad = 2.0 + self._pulse
            p.drawEllipse(self.width() - 9 - rad, 8 - rad, rad * 2, rad * 2)
        p.end()


class StageBar(QFrame):
    stage_changed = Signal(object)        # stage key, or None for all tools

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("stageBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 5, 6, 5)
        lay.setSpacing(4)
        self.hl = QFrame(self)                 # sliding highlight behind the active stage
        self.hl.setObjectName("stageHL")
        self.hl.hide()
        self._anim = QPropertyAnimation(self.hl, b"geometry", self)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.btns = []
        for i, (key, label, icon) in enumerate(STAGES, start=1):
            b = _StageBtn(i, key, label, icon)
            b.setToolTip({"write": "Pick a beat and write: lyrics, rhymes, flow check",
                          "record": "Record takes: teleprompter, Take Coach, ad-libs",
                          "edit": "Clean and tune: pitch, breaths, spectral repair, Vocal Check",
                          "mix": "Make it sound finished: Vocal Check, Auto-Match, effects, export"}[key])
            b.clicked.connect(lambda _=False, k=key: self.set_stage(k, user=True))
            lay.addWidget(b)
            if i < len(STAGES):
                arrow = QLabel("›")
                arrow.setObjectName("stageArrow")
                lay.addWidget(arrow)
            self.btns.append(b)
        lay.addStretch(1)
        self.hint = QLabel("")
        self.hint.setObjectName("muted")
        lay.addWidget(self.hint)
        self.hint.setVisible(False)      # the Song checklist line already says what's next
        self.all_btn = QToolButton()
        self.all_btn.setObjectName("stageAll")
        self.all_btn.setText("All tools")
        self.all_btn.setCheckable(True)
        self.all_btn.setCursor(Qt.PointingHandCursor)
        self.all_btn.setToolTip("Show every panel and toolbar button at once")
        self.all_btn.toggled.connect(self._all_toggled)
        lay.addWidget(self.all_btn)
        self.stage = "write"
        self._pulse = QVariantAnimation(self)
        self._pulse.setStartValue(0.0)
        self._pulse.setKeyValueAt(0.5, 1.0)
        self._pulse.setEndValue(0.0)
        self._pulse.setDuration(1600)
        self._pulse.setLoopCount(-1)
        self._pulse.valueChanged.connect(self._tick)

    # ------------------------------------------------------------------ state
    def current(self):
        return None if self.all_btn.isChecked() else self.stage

    def set_stage(self, key, user=False, animate=True):
        self.stage = key
        if self.all_btn.isChecked() and user:
            self.all_btn.blockSignals(True)
            self.all_btn.setChecked(False)
            self.all_btn.blockSignals(False)
        for b in self.btns:
            b.setChecked(b.key == key and not self.all_btn.isChecked())
        self._move_hl(animate)
        self.stage_changed.emit(self.current())

    def _all_toggled(self, on):
        for b in self.btns:
            b.setChecked((b.key == self.stage) and not on)
        self.hl.setVisible(not on)
        if not on:
            self._move_hl(False)
        self.stage_changed.emit(self.current())

    def set_suggested(self, key, text=""):
        any_on = False
        for b in self.btns:
            b.suggested = (b.key == key)
            any_on |= b.suggested
            b.setToolTip(b.toolTip().split("\n\n")[0] + (f"\n\nNext step: {text}" if b.suggested and text else ""))
            b.update()
        self.hint.setText(f"Next: {text}" if text else "")
        if any_on and glass.dur(100):
            if self._pulse.state() != QVariantAnimation.Running:
                self._pulse.start()
        else:
            self._pulse.stop()

    def _tick(self, v):
        for b in self.btns:
            if b.suggested:
                b.set_pulse(float(v))

    # ------------------------------------------------------------------ highlight
    def _move_hl(self, animate=True):
        b = next((x for x in self.btns if x.key == self.stage), None)
        if b is None or self.all_btn.isChecked():
            self.hl.hide()
            return
        target = b.geometry()
        if target.width() <= 0:
            QTimer.singleShot(0, self, lambda: self._move_hl(False))
            return
        self.hl.show()
        self.hl.lower()
        d = glass.dur(320) if animate and self.hl.geometry().width() > 0 else 0
        self._anim.stop()
        if d == 0:
            self.hl.setGeometry(target)
        else:
            self._anim.setDuration(d)
            self._anim.setStartValue(self.hl.geometry())
            self._anim.setEndValue(target)
            self._anim.start()

    def _fit_labels(self):
        """Short stage names ("Edit", "Mix") when the full ones don't fit."""
        for b in self.btns:
            b.set_compact(False)
        need = self.layout().sizeHint().width()
        if need > self.width():
            for b in self.btns:
                b.set_compact(True)

    def resizeEvent(self, e):
        self._fit_labels()
        super().resizeEvent(e)
        QTimer.singleShot(0, self, lambda: self._move_hl(False))

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self, lambda: self._move_hl(False))
