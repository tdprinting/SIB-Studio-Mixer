"""Editable parametric EQ and an isolated preview of the current draft."""
from __future__ import annotations

import math
from contextlib import ExitStack

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

from ..core import dsp, eq
from ..core.effects import REGISTRY
from ..core.fx_audition import render_eq_preview, render_insert_input
from . import theme
from .widgets import fmt_time
from .workers import run_task


def _frequency_label(hz):
    return f"{hz / 1000:g} kHz" if hz >= 1000 else f"{hz:g} Hz"


class BandGraph(QWidget):
    selected = Signal(int)
    moved = Signal(int, float, float)
    added = Signal(float, float)

    def __init__(self, sr):
        super().__init__()
        self.sr = sr
        self.max_hz = eq.max_frequency(sr)
        self.freqs = np.geomspace(10, self.max_hz, 384)
        self._log_span = math.log(self.max_hz / 10)
        self.response = np.zeros(len(self.freqs))
        self.spectra = None
        self.bands = []
        self.current = self._drag = None
        self.setMinimumHeight(208)
        self.setAccessibleName("EQ response and spectrum graph")
        self.setToolTip("Drag a band to change frequency and gain. Double-click empty space to add a bell.")

    def set_bands(self, bands, current, trim, solo):
        self.bands, self.current = bands, current
        shape = [eq.solo_band(bands[solo])] if solo is not None else bands
        self.response = dsp.eq_response(self.sr, shape, self.freqs) + (0.0 if solo is not None else trim)
        self.update()

    def set_spectra(self, spectra):
        if spectra is None:
            self.spectra = None
        else:
            freq, before, after = spectra
            ref = float(np.max(before))
            self.spectra = tuple(np.interp(self.freqs, freq, values) - ref for values in (before, after))
        self.update()

    def _plot(self):
        return QRectF(42, 17, self.width() - 64, self.height() - 45)

    def _x(self, frequency, rect):
        ratio = math.log(min(max(frequency, 10), self.max_hz) / 10) / self._log_span
        return rect.left() + ratio * rect.width()

    @staticmethod
    def _y(db, rect):
        return rect.center().y() - min(max(db, -24), 24) / 48 * rect.height()

    def _point(self, band, rect):
        gain = band["gain"] if band["type"] in eq.GAIN_TYPES else 0.0
        return QPointF(self._x(band["freq"], rect), self._y(gain, rect))

    def _values(self, point, rect):
        x = min(max((point.x() - rect.left()) / rect.width(), 0.0), 1.0)
        gain = (rect.center().y() - point.y()) * 48 / rect.height()
        return round(10 * math.exp(x * self._log_span), 1), round(min(max(gain, -24), 24), 1)

    def _hit(self, point, rect):
        hits = [(i, (self._point(b, rect) - point).manhattanLength()) for i, b in enumerate(self.bands)]
        near = [(dist, i != self.current, i) for i, dist in hits if dist < 16]
        return min(near)[2] if near else None

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(theme.SCREEN))
        rect = self._plot()
        painter.save()
        painter.setClipRect(rect)
        xs = [self._x(float(f), rect) for f in self.freqs]
        if self.spectra is not None:
            for line, color in zip(self.spectra, (theme.DIM, theme.TEAL)):
                path = QPainterPath()
                path.moveTo(xs[0], rect.bottom())
                ys = rect.bottom() - np.clip((line + 70.0) / 84.0, 0, 1) * rect.height()
                for x, y in zip(xs, ys):
                    path.lineTo(x, y)
                path.lineTo(xs[-1], rect.bottom())
                path.closeSubpath()
                fill = QColor(color)
                fill.setAlpha(42 if color == theme.DIM else 52)
                painter.fillPath(path, fill)
                painter.setPen(QPen(QColor(color), 1))
                painter.drawPath(path)
        painter.restore()

        for db in (24, 12, 0, -12, -24):
            y = self._y(db, rect)
            painter.setPen(QColor(theme.LINE_HI if db == 0 else theme.GRID))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(QRectF(0, y - 8, rect.left() - 7, 16), Qt.AlignRight | Qt.AlignVCenter, f"{db:+d}" if db else "0")
        for freq in (20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000):
            if freq > self.max_hz:
                break
            x = self._x(freq, rect)
            painter.setPen(QColor(theme.GRID))
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            painter.setPen(QColor(theme.MUTED))
            label = f"{freq // 1000}k" if freq >= 1000 else str(freq)
            painter.drawText(QRectF(x - 19, rect.bottom() + 3, 38, 18), Qt.AlignHCenter, label)

        response = QPainterPath(QPointF(xs[0], self._y(self.response[0], rect)))
        for x, db in zip(xs[1:], self.response[1:]):
            response.lineTo(x, self._y(db, rect))
        # Luminous translucent fill between 0 dB and the EQ curve (FabFilter-style)
        tname = theme.current_theme()
        curve_col = QColor(theme.LIME if tname == "detailed" else theme.BLUE)
        zero_y = self._y(0.0, rect)
        fill_path = QPainterPath(response)
        fill_path.lineTo(xs[-1], zero_y)
        fill_path.lineTo(xs[0], zero_y)
        fill_path.closeSubpath()
        from PySide6.QtGui import QLinearGradient
        grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
        c_hi = QColor(curve_col); c_hi.setAlpha(78 if tname == "glass" else (58 if tname == "detailed" else 34))
        c_mid = QColor(curve_col); c_mid.setAlpha(14)
        grad.setColorAt(0.0, c_hi)
        grad.setColorAt(0.5, c_mid)
        grad.setColorAt(1.0, c_hi)
        painter.save()
        painter.setClipRect(rect)
        painter.fillPath(fill_path, grad)
        if tname == "glass":
            glow_col = QColor(curve_col); glow_col.setAlpha(65)
            painter.setPen(QPen(glow_col, 6.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPath(response)
        painter.setPen(QPen(curve_col, 2.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(response)
        painter.restore()
        draw_order = [i for i in range(len(self.bands)) if i != self.current]
        if self.current is not None:
            draw_order.append(self.current)
        for i in draw_order:
            band = self.bands[i]
            point = self._point(band, rect)
            active = i == self.current
            accent = QColor(theme.LIME if active else curve_col if band["enabled"] else theme.DIM)
            if active and tname != "simplistic":
                halo = QColor(accent); halo.setAlpha(70)
                painter.setPen(Qt.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(point, 14.5, 14.5)
            painter.setPen(QPen(accent, 1.6))
            painter.setBrush(accent if active else QColor(theme.PANEL))
            painter.drawEllipse(point, 9.5, 9.5)
            painter.setPen(QColor(theme.INK if active else theme.TEXT))
            painter.drawText(QRectF(point.x() - 9, point.y() - 9, 18, 18), Qt.AlignCenter, str(i + 1))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag = self._hit(event.position(), self._plot())
            if self._drag is not None:
                self.selected.emit(self._drag)
                self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._drag is not None:
            self.moved.emit(self._drag, *self._values(event.position(), self._plot()))

    def mouseReleaseEvent(self, _event):
        self._drag = None
        self.unsetCursor()

    def mouseDoubleClickEvent(self, event):
        rect = self._plot()
        point = event.position()
        if event.button() == Qt.LeftButton and rect.contains(point) and self._hit(point, rect) is None:
            self.added.emit(*self._values(point, rect))


class ProEQDialog(QDialog):
    def __init__(self, studio, project, target, track, chain, index, span, owner):
        super().__init__(studio)
        self.studio, self.sr = studio, project.sr
        self.source_args = project, target, track, chain, index, span
        self.instance = chain[index]
        params = self.instance["params"]
        self.bands = eq.normalize_bands(eq.bands_from_params(params))
        self.current = next((i for i, band in enumerate(self.bands) if band["enabled"]), 0) if self.bands else None
        self.trim = eq.output_db(params)
        self._source = self._result = self._job = None
        self._side = None
        self._revision, self._rendered = 0, -1
        self._closed = False
        self._timer = QTimer(self, singleShot=True, interval=110)
        self._timer.timeout.connect(self._render)
        self.setWindowTitle("Pro EQ")
        self.setMinimumWidth(690)
        self.resize(818, 552)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel("Pro EQ")
        title.setObjectName("big")
        head.addWidget(title)
        name = QLabel(owner)
        name.setObjectName("muted")
        head.addWidget(name, 1)
        self.add = QPushButton("+ Band")
        self.add.setToolTip("Add a bell at 1 kHz. Double-click the graph to place a bell directly.")
        self.add.clicked.connect(lambda: self._add_band(1000, 0))
        head.addWidget(self.add)
        vocal = QPushButton("Vocal curve")
        vocal.clicked.connect(self._restore_vocal)
        head.addWidget(vocal)
        flat = QPushButton("Flat")
        flat.setToolTip("Clear the bands and set output trim to 0 dB.")
        flat.clicked.connect(lambda: self._reset([], 0.0))
        head.addWidget(flat)
        layout.addLayout(head)

        self.graph = BandGraph(self.sr)
        self.graph.selected.connect(self._select)
        self.graph.moved.connect(self._move)
        self.graph.added.connect(self._add_band)
        layout.addWidget(self.graph, 1)
        legend = QHBoxLayout()
        for label, color in (("Response · dB", theme.BLUE), ("Input spectrum", theme.DIM), ("Output spectrum", theme.TEAL)):
            text = QLabel(f"●  {label}")
            text.setStyleSheet(f"color:{color}")
            legend.addWidget(text)
        legend.addStretch()
        if span is not None:
            start, end = (fmt_time(s, self.sr) for s in span)
            legend.addWidget(QLabel(f"{start}–{end}"))
        layout.addLayout(legend)

        controls = QHBoxLayout()
        self.select = QComboBox()
        self.select.setMinimumContentsLength(12)
        self.kind = QComboBox()
        for key, label in eq.BAND_TYPES.items():
            self.kind.addItem(label, key)
        self.hz = self._spinner(10, self.graph.max_hz, 1, " Hz")
        self.gain = self._spinner(-24, 24, 1, " dB")
        self.q = self._spinner(.1, 24, 3)
        self.slope = QComboBox()
        self.slope.setPlaceholderText("—")
        for order in eq.SLOPES:
            self.slope.addItem(f"{order * 6} dB/oct", order)
        self.trim_control = self._spinner(-18, 18, 1, " dB")
        for label, control in (("Selected band", self.select), ("Type", self.kind), ("Frequency", self.hz),
                               ("Gain", self.gain), ("Q", self.q), ("Slope", self.slope), ("Output trim", self.trim_control)):
            field = QVBoxLayout()
            field.setSpacing(3)
            caption = QLabel(label)
            caption.setBuddy(control)
            control.setAccessibleName(label)
            field.addWidget(caption)
            field.addWidget(control)
            controls.addLayout(field, 2 if control is self.select else 1)
        layout.addLayout(controls)
        self.select.activated.connect(self._select)
        self.kind.activated.connect(lambda: self._edit_band(type=self.kind.currentData()))
        self.slope.activated.connect(lambda: self._edit_band(order=self.slope.currentData()))
        self.hz.valueChanged.connect(lambda value: self._edit_band(freq=value))
        self.gain.valueChanged.connect(lambda value: self._edit_band(gain=value))
        self.q.valueChanged.connect(lambda value: self._edit_band(q=value))
        self.trim_control.valueChanged.connect(self._change_trim)

        tools = QHBoxLayout()
        self.enabled = QCheckBox("Enable band")
        self.enabled.toggled.connect(lambda value: self._edit_band(enabled=value))
        tools.addWidget(self.enabled)
        self.solo = QPushButton("Solo band", checkable=True)
        self.solo.setToolTip("Hear the frequency range around the selected band. Solo is for preview.")
        self.solo.toggled.connect(self._changed)
        tools.addWidget(self.solo)
        self.remove = QPushButton("Remove band")
        self.remove.clicked.connect(self._remove)
        tools.addWidget(self.remove)
        tools.addStretch()
        self.input = QPushButton("Hear input", checkable=True)
        self.output = QPushButton("Hear EQ", checkable=True)
        self.input.clicked.connect(lambda: self._listen(0))
        self.output.clicked.connect(lambda: self._listen(1))
        self.stop = QPushButton("Stop")
        self.stop.clicked.connect(studio.stop_take_audition)
        for button in (self.input, self.output, self.stop):
            tools.addWidget(button)
        layout.addLayout(tools)

        footer = QHBoxLayout()
        self.status = QLabel("Preparing the excerpt…" if span is not None else "Select audio to preview the spectrum.")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Apply | QDialogButtonBox.Cancel)
        apply = buttons.button(QDialogButtonBox.Apply)
        apply.setText("Apply EQ")
        apply.setObjectName("primary")
        apply.clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)
        layout.addLayout(footer)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self._sync_controls()
        self._sync_playback()
        if span is not None:
            QTimer.singleShot(0, self._load_source)

    @staticmethod
    def _spinner(lo, hi, decimals, suffix=""):
        spin = QDoubleSpinBox()
        spin.setDecimals(decimals)
        spin.setRange(lo, hi)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)
        spin.setSingleStep(0.1 if decimals > 1 else 1.0)
        return spin

    @property
    def preparing(self):
        return self._side is not None and self._rendered != self._revision and self.studio.engine.take_audition is None

    @property
    def _solo_index(self):
        return self.current if self.solo.isChecked() else None

    def _sync_controls(self):
        current = self.current
        band = self.bands[current] if current is not None else None
        controls = (self.select, self.kind, self.hz, self.gain, self.q, self.slope, self.enabled, self.trim_control, self.solo)
        with ExitStack() as stack:
            for widget in controls:
                stack.enter_context(QSignalBlocker(widget))
            self.select.clear()
            for i, option in enumerate(self.bands, 1):
                kind = eq.BAND_TYPES[option["type"]]
                self.select.addItem(f"{i}. {kind}")
                self.select.setItemData(i - 1, f"{kind} · {_frequency_label(option['freq'])}", Qt.ToolTipRole)
            self.select.setCurrentIndex(-1 if current is None else current)
            self.add.setEnabled(len(self.bands) < eq.MAX_BANDS)
            for widget in (*controls[:-2], self.solo, self.remove):
                widget.setEnabled(band is not None)
            if band is None:
                self.solo.setChecked(False)
            else:
                kind = band["type"]
                self.kind.setCurrentIndex(self.kind.findData(kind))
                self.hz.setValue(band["freq"])
                self.gain.setValue(band["gain"])
                self.q.setMaximum(2 if kind in eq.SHELF_TYPES else 24)
                self.q.setValue(band["q"])
                self.slope.setCurrentIndex(self.slope.findData(band["order"]) if kind in eq.CUT_TYPES else -1)
                self.enabled.setChecked(band["enabled"])
                self.gain.setEnabled(kind in eq.GAIN_TYPES)
                self.q.setEnabled(kind not in eq.CUT_TYPES or band["order"] == 2)
                self.slope.setEnabled(kind in eq.CUT_TYPES)
            self.trim_control.setValue(self.trim)
        self.graph.set_bands(self.bands, self.current, self.trim, self._solo_index)

    def _changed(self):
        self._revision += 1
        self._sync_controls()
        if self._source is not None:
            self._timer.start()

    def _select(self, index):
        if index == self.current:
            return
        self.current = index
        if self.solo.isChecked():
            self._changed()
        else:
            self._sync_controls()

    def _move(self, index, hz, gain):
        if index == self.current:
            changes = {"freq": hz}
            if self.bands[index]["type"] in eq.GAIN_TYPES:
                changes["gain"] = gain
            self._edit_band(**changes)

    def _edit_band(self, **changes):
        if self.current is None:
            return
        current = self.bands[self.current]
        new = eq.normalize_bands([{**current, **changes}])[0]
        if new != current:
            self.bands[self.current] = new
            self._changed()

    def _add_band(self, hz, gain):
        if len(self.bands) < eq.MAX_BANDS:
            self.bands.extend(eq.normalize_bands([dict(type="peak", freq=hz, gain=gain, q=1.0)]))
            self.current = len(self.bands) - 1
            self._changed()

    def _remove(self):
        self.bands.pop(self.current)
        self.current = min(self.current, len(self.bands) - 1) if self.bands else None
        self._changed()

    def _reset(self, bands, trim):
        self.bands, self.trim = bands, trim
        self.current = 0 if bands else None
        with QSignalBlocker(self.solo):
            self.solo.setChecked(False)
        self._changed()

    def _restore_vocal(self):
        self._reset(eq.normalize_bands(eq.bands_from_params(REGISTRY["eq"].defaults())), 0.0)

    def _change_trim(self, value):
        self.trim = value
        self._changed()

    def _load_source(self):
        if self._closed:
            return

        def job(task):
            return render_insert_input(*self.source_args, cancel=lambda: task.cancelled)

        def ready(source):
            if not self._closed:
                self._job = None
                self._source = source
                self._render()

        self._job = run_task(job, ready, self._failed)

    def _render(self):
        if self._closed or self._job is not None or self._source is None:
            return
        revision = self._revision
        bands, trim, solo = list(self.bands), self.trim, self._solo_index

        def job(task):
            return render_eq_preview(self._source, self.sr, self.instance, bands, trim, solo,
                                     cancel=lambda: task.cancelled)

        def ready(result):
            if self._closed:
                return
            self._job = None
            if revision != self._revision:
                self._timer.start()
                return
            self._result, self._rendered = result, revision
            self.graph.set_spectra(result.spectra)
            player = self.studio.engine.take_audition
            if player is not None:
                player.replace_buffers(result.buffers)
            elif self._side is not None:
                self._listen(self._side)
                return
            self._sync_playback()
            self._show_preview_status()

        self._job = run_task(job, ready, self._failed)

    def _failed(self, trace):
        if not self._closed:
            self._job = None
            self._side = None
            self._sync_playback()
            message = trace.strip().splitlines()[-1]
            self.status.setText(message.removeprefix("ValueError: "))

    def _listen(self, side):
        self._side = side
        player = self.studio.engine.take_audition
        if player is not None:
            player.side = side
        elif self._rendered == self._revision:
            try:
                self.studio.start_take_audition(self._result.buffers, side)
            except Exception as exc:
                self._side = None
                self._sync_playback()
                self.status.setText(f"Couldn't start audio · {exc}")
                return
        else:
            self._timer.start()
        self._sync_playback()
        self._show_preview_status()

    def _sync_playback(self):
        for side, button in enumerate((self.input, self.output)):
            button.setEnabled(self._result is not None)
            button.setChecked(self._side == side)
        self.stop.setEnabled(self._side is not None)

    def _show_preview_status(self):
        if self.preparing:
            text = "Updating the excerpt…"
        elif self._side == 0:
            text = "Looping EQ input"
        elif self.solo.isChecked():
            text = "Solo preview · selected frequency range"
        elif self._side == 1:
            text = "Looping EQ output"
        else:
            text = "Spectrum from the excerpt · relative to the input peak"
        self.status.setText(text)

    def playback_ended(self):
        self._side = None
        self._sync_playback()
        if self._result is not None:
            self._show_preview_status()

    def done(self, result):
        self._closed = True
        self._timer.stop()
        if self._job is not None:
            self._job.cancelled = True
        super().done(result)
