"""A song-position envelope editor shared by track, send and master inserts."""
from bisect import bisect_left

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QHBoxLayout,
                               QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from . import theme
from .widgets import fmt_time


class EnvelopeGraph(QWidget):
    edited = Signal(int, float)
    picked = Signal(int, float)
    moved = Signal(int, int, float)
    removed = Signal(int)

    def __init__(self, sr, bounds, parent=None):
        super().__init__(parent)
        self.sr, self.bounds = sr, bounds
        self.lane = "wet"
        self.points = []
        self.playhead = 0
        self.selected = None
        self._drag = None
        self.setMinimumHeight(174)
        self.setToolTip("Click to add a point. Drag a point to move it. Right-click a point to remove it.")

    def _plot(self):
        return QRectF(55, 14, self.width() - 75, self.height() - 43)

    def _position(self, sample, level, rect):
        start, end = self.bounds
        return QPointF(rect.left() + rect.width() * (sample - start) / (end - start),
                       rect.bottom() - rect.height() * level)

    def _value(self, pos, rect):
        start, end = self.bounds
        x = min(max((pos.x() - rect.left()) / rect.width(), 0.0), 1.0)
        level = min(max((rect.bottom() - pos.y()) / rect.height(), 0.0), 1.0)
        level = round(level) if self.lane == "bypass" else round(level * 100) / 100
        return round(start + x * (end - start)), float(level)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.SCREEN))
        rect = self._plot()
        start, end = self.bounds
        bypass = self.lane == "bypass"
        accent = QColor(theme.AMBER if bypass else theme.TEAL)
        labels = [(0.0, "Active"), (1.0, "Bypass")] if bypass else [(0.0, "0%"), (0.5, "50%"), (1.0, "100%")]
        for level, label in labels:
            y = self._position(start, level, rect).y()
            p.setPen(QColor(theme.LINE))
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, y - 8, rect.left() - 7, 16), Qt.AlignRight | Qt.AlignVCenter, label)
        for i in range(5):
            sample = round(start + (end - start) * i / 4)
            x = self._position(sample, 0.0, rect).x()
            p.setPen(QColor(theme.LINE))
            p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            p.setPen(QColor(theme.MUTED))
            label = fmt_time(sample, self.sr)
            label_x = min(max(3.0, x - p.fontMetrics().horizontalAdvance(label) / 2), self.width() - 65.0)
            p.drawText(QPointF(label_x, rect.bottom() + 20), label)
        p.save()
        p.setClipRect(rect.adjusted(-6, -6, 6, 6))
        if start <= self.playhead <= end:
            x = self._position(self.playhead, 0.0, rect).x()
            p.setPen(QPen(QColor(theme.LIME), 1, Qt.DashLine))
            p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
        points = self.points or [(start, float(not bypass))]
        before = points[0][1]
        path = QPainterPath(self._position(min(start, points[0][0]), before, rect))
        for sample, level in points:
            if bypass:
                path.lineTo(self._position(sample, before, rect))
            path.lineTo(self._position(sample, level, rect))
            before = level
        path.lineTo(self._position(max(end, points[-1][0]), before, rect))
        p.setPen(QPen(accent, 2, Qt.SolidLine if self.points else Qt.DashLine))
        p.drawPath(path)
        for sample, level in self.points:
            p.setBrush(accent if sample == self.selected else QColor(theme.SCREEN))
            p.drawEllipse(self._position(sample, level, rect), 4, 4)
        p.restore()

    def mousePressEvent(self, e):
        pos, rect = e.position(), self._plot()
        if not rect.adjusted(-6, -6, 6, 6).contains(pos):
            return
        point = next(((sample, level) for sample, level in self.points
                      if (self._position(sample, level, rect) - pos).manhattanLength() < 10), None)
        if e.button() == Qt.RightButton and point is not None:
            self.removed.emit(point[0])
        if e.button() == Qt.LeftButton:
            if point is None:
                point = self._value(pos, rect)
                self.edited.emit(*point)
            else:
                self.picked.emit(*point)
            self._drag = point[0]

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            sample, level = self._value(e.position(), self._plot())
            self.moved.emit(self._drag, sample, level)
            self._drag = sample

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = None


class InsertAutomationDialog(QDialog):
    def __init__(self, state, effect_name, owner_name, instance, parent=None):
        super().__init__(parent)
        self.state = state
        self.sr = state.project.sr
        self.lanes = {lane: dict(points) for lane, points in instance.get("automation", {}).items()}
        self.lane = "wet"
        self.max_sample = max(state.project.mix_end(master=True), state.playhead, self.sr,
                              *(s for points in self.lanes.values() for s in points))
        self.setWindowTitle(f"{effect_name} automation")
        self.setMinimumWidth(580)
        self.resize(660, 378)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        title = QLabel(f"{effect_name} automation")
        title.setObjectName("big")
        layout.addWidget(title)
        owner = QLabel(owner_name)
        owner.setObjectName("muted")
        layout.addWidget(owner)

        row = QHBoxLayout()
        self.tabs = QButtonGroup(self)
        for lane, label in (("wet", "Wet/Dry"), ("bypass", "Bypass")):
            button = QPushButton(label, checkable=True, checked=lane == self.lane)
            self.tabs.addButton(button)
            button.clicked.connect(lambda _checked, lane=lane: self._select_lane(lane))
            row.addWidget(button)
        row.addStretch()
        self.range = QComboBox()
        self.range.setAccessibleName("Envelope display range")
        self.range.addItem("Full song", (0, self.max_sample))
        if state.has_range:
            self.range.addItem("Selected range", state.range())
        row.addWidget(self.range)
        layout.addLayout(row)

        self.graph = EnvelopeGraph(self.sr, (0, self.max_sample))
        self.graph.setAccessibleName("Insert automation graph")
        self.graph.playhead = state.playhead
        self.graph.edited.connect(self._store_point)
        self.graph.picked.connect(self._select_point)
        self.graph.moved.connect(self._move_point)
        self.graph.removed.connect(self._remove_point)
        state.playhead_moved.connect(self._playhead_moved)
        self.range.currentIndexChanged.connect(self._range_changed)
        layout.addWidget(self.graph, 1)

        controls = QHBoxLayout()
        self.time = QDoubleSpinBox()
        self.time.setAccessibleName("Point time in seconds")
        self.time.setDecimals(6)
        self.time.setRange(0, self.max_sample / self.sr)
        self.time.setSuffix(" s")
        self.time.setSingleStep(0.1)
        self.time.setValue(state.playhead / self.sr)
        self.time.valueChanged.connect(self._sync_point)
        self.wet = QSpinBox()
        self.wet.setAccessibleName("Processed signal percentage")
        self.wet.setRange(0, 100)
        self.wet.setSuffix("% wet")
        self.bypass = QComboBox()
        self.bypass.setAccessibleName("Bypass state")
        self.bypass.addItems(["Active", "Bypassed"])
        playhead = QPushButton("Use playhead")
        playhead.clicked.connect(lambda: self.time.setValue(state.playhead / self.sr))
        add = QPushButton("Set point")
        add.clicked.connect(self._set_point)
        self.remove = QPushButton("Remove point")
        self.remove.clicked.connect(lambda: self._remove_point(self._sample()))
        for widget in (self.time, self.wet, self.bypass, playhead, add, self.remove):
            controls.addWidget(widget)
        controls.addStretch()
        layout.addLayout(controls)

        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setObjectName("muted")
        layout.addWidget(self.hint)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Apply automation")
        buttons.button(QDialogButtonBox.Save).setObjectName("primary")
        self.clear = buttons.addButton("Clear envelope", QDialogButtonBox.ResetRole)
        self.clear.clicked.connect(self._clear_lane)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._select_lane("wet")

    @property
    def automation(self):
        return {lane: sorted(points.items()) for lane, points in self.lanes.items() if points}

    def _sample(self):
        return round(self.time.value() * self.sr)

    def _select_lane(self, lane):
        self.lane = self.graph.lane = lane
        bypass = lane == "bypass"
        self.wet.setVisible(not bypass)
        self.bypass.setVisible(bypass)
        self.hint.setText("Bypass holds its state until the next point and crossfades at the switch." if bypass else
                          "Wet/Dry blends the input and output of this insert. The first and last points hold to the song edges.")
        self._refresh_points()

    def _playhead_moved(self, sample):
        self.graph.playhead = sample
        self.graph.update()

    def _range_changed(self):
        self.graph.bounds = self.range.currentData()
        self.graph.update()

    def _sync_point(self):
        sample, points = self._sample(), self.graph.points
        i = bisect_left(points, (sample,))
        exists = i < len(points) and sample == points[i][0]
        if not points:
            level = float(self.lane == "wet")
        elif i == 0 or exists:
            level = points[i][1]
        elif i == len(points) or self.lane == "bypass":
            level = points[i - 1][1]
        else:
            a, lo = points[i - 1]
            b, hi = points[i]
            level = lo + (hi - lo) * (sample - a) / (b - a)
        self.wet.setValue(round(level * 100))
        self.bypass.setCurrentIndex(round(level))
        self.graph.selected = sample if exists else None
        self.remove.setEnabled(exists)
        self.graph.update()

    def _refresh_points(self):
        self.graph.points = sorted(self.lanes.get(self.lane, {}).items())
        self.clear.setEnabled(bool(self.graph.points))
        self._sync_point()

    def _select_point(self, sample, _level):
        self.time.setValue(sample / self.sr)
        self._sync_point()

    def _set_point(self):
        level = self.bypass.currentIndex() if self.lane == "bypass" else self.wet.value() / 100.0
        self._store_point(self._sample(), float(level))

    def _store_point(self, sample, level):
        self.lanes.setdefault(self.lane, {})[sample] = level
        self.time.setValue(sample / self.sr)
        self._refresh_points()

    def _move_point(self, old_sample, sample, level):
        self.lanes[self.lane].pop(old_sample, None)
        self._store_point(sample, level)

    def _remove_point(self, sample):
        self.lanes.get(self.lane, {}).pop(sample, None)
        self._refresh_points()

    def _clear_lane(self):
        self.lanes.pop(self.lane, None)
        self._refresh_points()
