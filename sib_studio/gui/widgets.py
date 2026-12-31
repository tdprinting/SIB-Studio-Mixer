"""Reusable widgets: level meter, parameter editor built from effect schemas, EQ curve."""
from __future__ import annotations

import math
import numpy as np
from PySide6.QtCore import Qt, Signal, QTimer, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QLinearGradient, QPainterPath, QFont, QBrush
from PySide6.QtWidgets import (QWidget, QSlider, QDoubleSpinBox, QSpinBox, QCheckBox, QComboBox,
                               QHBoxLayout, QFormLayout, QLabel, QSizePolicy, QVBoxLayout, QProgressBar)

from . import theme
from ..core import dsp
from ..core.eq import max_frequency


def bind_mixer_slider(slider, state, label):
    """Before wiring the value setter, remember the mix once per drag or keyboard step."""
    slider.setAccessibleName(label)
    dragging = False

    def changed(_):
        nonlocal dragging
        if not dragging:
            state.push_undo(label)
        dragging = slider.isSliderDown()

    def released():
        nonlocal dragging
        dragging = False

    slider.valueChanged.connect(changed)
    slider.sliderReleased.connect(released)


class LevelMeter(QWidget):
    def __init__(self, channels=2, vertical=True, parent=None):
        super().__init__(parent)
        self.channels = channels
        self.vertical = vertical
        self.levels = [0.0] * channels
        self.holds = [0.0] * channels
        self._clip = [0.0] * channels
        if vertical:
            self.setMinimumSize(10 * channels + 4, 60)
        else:
            self.setMinimumSize(60, 8 * channels + 2)
        if vertical:
            self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
            self.setFixedWidth(9 * channels + 4)
        else:
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.setFixedHeight(7 * channels + 2)

    def set_levels(self, peaks):
        for i in range(self.channels):
            v = float(peaks[i] if i < len(peaks) else peaks[-1]) if len(peaks) else 0.0
            db = 20 * math.log10(max(v, 1e-6))
            norm = max(0.0, min(1.0, (db + 60) / 60))
            self.levels[i] = max(norm, self.levels[i] * 0.85)
            self.holds[i] = max(norm, self.holds[i] - 0.01)
            self._clip[i] = 1.0 if v >= 0.99 else max(0.0, self._clip[i] - 0.035)
        self.update()

    def _led(self, f, lit):
        zones = ((0.80, theme.TEAL), (0.95, theme.AMBER), (1.01, theme.RED))
        col = next(c for top, c in zones if f <= top)
        q = QColor(col)
        if not lit:
            q.setAlpha(28 if theme.current_theme() == "simplistic" else 38)
        return q

    def paintEvent(self, e):
        p = QPainter(self)
        tname = theme.current_theme()
        w, h = self.width(), self.height()
        p.setRenderHint(QPainter.Antialiasing, tname == "glass")
        rad = 3.0 if tname == "glass" else (2.0 if tname == "detailed" else 1.0)
        p.setPen(QPen(QColor(theme.LINE_HI if tname == "detailed" else theme.LINE), 1.0))
        p.setBrush(QColor(theme.SCREEN))
        p.drawRoundedRect(QRectF(0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0)), rad, rad)
        p.setPen(Qt.NoPen)

        seg = 4 if self.vertical else 3
        n = max(8, int(((h - 4) if self.vertical else (w - 4)) / (seg + 1)))
        seg_rad = 1.4 if tname == "glass" else 0.0
        for i in range(self.channels):
            lv, hold, clip = self.levels[i], self.holds[i], self._clip[i]
            hold_k = min(n - 1, int(hold * n))
            for k in range(n):
                f = (k + 0.5) / n
                is_clip_led = (k == n - 1 and clip > 0.05)
                lit = is_clip_led or f <= lv or (k == hold_k and hold > 0.02)
                q = QColor(theme.RED) if is_clip_led else self._led(f, lit)
                if self.vertical:
                    bw = (w - 4) / self.channels - 1
                    x = 2 + i * (bw + 1)
                    y = h - 2 - (k + 1) * (seg + 1) + 1
                    r = QRectF(x, y, bw, seg)
                else:
                    bh = (h - 4) / self.channels - 1
                    y = 2 + i * (bh + 1)
                    r = QRectF(2 + k * (seg + 1), y, seg, bh)
                if tname == "glass" and lit and (k == hold_k or is_clip_led):
                    halo = QColor(q)
                    halo.setAlpha(75)
                    p.setBrush(halo)
                    p.drawRoundedRect(r.adjusted(-1.0, -1.0, 1.0, 1.0), seg_rad + 0.8, seg_rad + 0.8)
                p.setBrush(q)
                if seg_rad > 0:
                    p.drawRoundedRect(r, seg_rad, seg_rad)
                else:
                    p.fillRect(r, q)
        p.end()


class ReductionMeter(QWidget):
    def __init__(self, label="Gain reduction"):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 2, 6, 2)
        row.addWidget(QLabel(label))
        self.bar = QProgressBar()
        self.bar.setRange(0, 240)
        self.bar.setFixedHeight(8)
        self.bar.setTextVisible(False)
        self.bar.setAccessibleName(label)
        row.addWidget(self.bar, 1)
        self.value = QLabel()
        self.value.setMinimumWidth(66)
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.value)
        self._display = 0.0
        self.set_reduction(None)

    def set_reduction(self, db, *, animate=False):
        self._display = 0.0 if db is None else max(db, self._display - 1.2) if animate else db
        meter = min(240, round(self._display * 10))
        if self.bar.value() != meter:
            self.bar.setValue(meter)
        label = "—" if db is None else f"{self._display:.1f} dB"
        if self.value.text() != label:
            self.value.setText(label)


class ParamControl(QWidget):
    """One control for an effects.Param (slider+spin / checkbox / combo)."""
    changed = Signal(str, object)

    STEPS = 1000

    def __init__(self, param, value, parent=None):
        super().__init__(parent)
        self.param = param
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.setToolTip(param.tip)
        k = param.kind
        if k == "bool":
            self.w = QCheckBox()
            self.w.setChecked(bool(value))
            self.w.toggled.connect(lambda v: self.changed.emit(param.key, bool(v)))
            lay.addWidget(self.w)
            lay.addStretch(1)
        elif k == "choice":
            self.w = QComboBox()
            self.w.addItems([str(c) for c in param.choices])
            idx = self.w.findText(str(value))
            self.w.setCurrentIndex(max(0, idx))
            self.w.currentTextChanged.connect(lambda v: self.changed.emit(param.key, v))
            lay.addWidget(self.w, 1)
        else:
            self.slider = QSlider(Qt.Horizontal)
            self.slider.setRange(0, self.STEPS)
            if k == "int":
                self.spin = QSpinBox()
                self.spin.setRange(int(param.min), int(param.max))
                self.spin.setSingleStep(int(param.step or 1))
            else:
                self.spin = QDoubleSpinBox()
                self.spin.setRange(float(param.min), float(param.max))
                st = float(param.step or 0.01)
                self.spin.setSingleStep(st)
                self.spin.setDecimals(0 if st >= 1 else (1 if st >= 0.1 else 2))
            if param.unit:
                self.spin.setSuffix(param.unit if param.unit.startswith(":") else f" {param.unit}")   # "4.0:1"
            self.spin.setFixedWidth(84)
            self.spin.setObjectName("valueBox")
            self.spin.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.spin.setKeyboardTracking(False)
            value = int(round(float(value))) if k == "int" else float(value)
            self.spin.setValue(value)
            self.slider.setValue(self._to_slider(value))
            self.slider.valueChanged.connect(self._slider_moved)
            self.spin.valueChanged.connect(self._spin_changed)
            self.slider.sliderReleased.connect(lambda: self.changed.emit(param.key, self._value()))
            lay.addWidget(self.slider, 1)
            lay.addWidget(self.spin)
            self._block = False

    def _value(self):
        v = self.spin.value()
        return int(v) if self.param.kind == "int" else float(v)

    def _to_slider(self, v):
        lo, hi = float(self.param.min), float(self.param.max)
        if self.param.log and lo > 0:
            f = (math.log(max(v, lo)) - math.log(lo)) / (math.log(hi) - math.log(lo))
        else:
            f = (v - lo) / (hi - lo) if hi > lo else 0
        return int(round(max(0, min(1, f)) * self.STEPS))

    def _from_slider(self, s):
        lo, hi = float(self.param.min), float(self.param.max)
        f = s / self.STEPS
        if self.param.log and lo > 0:
            v = math.exp(math.log(lo) + f * (math.log(hi) - math.log(lo)))
        else:
            v = lo + f * (hi - lo)
        st = self.param.step or 0
        if st:
            v = round(v / st) * st
        return v

    def _slider_moved(self, s):
        if self._block:
            return
        self._block = True
        self.spin.blockSignals(True)
        v = self._from_slider(s)
        self.spin.setValue(int(round(v)) if self.param.kind == "int" else float(v))
        self.spin.blockSignals(False)
        self._block = False
        if not self.slider.isSliderDown():
            self.changed.emit(self.param.key, self._value())

    def _spin_changed(self, v):
        if self._block:
            return
        self._block = True
        self.slider.setValue(self._to_slider(v))
        self._block = False
        self.changed.emit(self.param.key, self._value())


def tooltip_html(label, tip, param=None):
    """A hover tip that wraps nicely: the setting's name in bold, the plain-English help, then its range."""
    import html
    out = f"<b>{html.escape(label)}</b>"
    if tip:
        out += f"<br>{html.escape(tip)}"
    if param is not None and param.kind in ("float", "int") and param.min is not None and param.max is not None:
        u = f" {param.unit}" if param.unit else ""
        fmt = (lambda v: f"{v:g}")
        out += (f"<br><span style='color:#8f8a82'>Range {fmt(param.min)}–{fmt(param.max)}{u} · "
                f"default {fmt(param.default)}{u}</span>")
    return f"<div style='max-width:340px'>{out}</div>"


class ParamEditor(QWidget):
    """The settings form for one effect, scaled to the experience level.

    Beginner: the effect's quick controls (core/levels.py MACROS) plus its few essential settings.
    Intermediate: the main settings. Pro: everything. "Show all settings" opens the full list for this one
    effect at any level. Quick controls write the real settings, emitting ``changed`` once per setting."""
    changed = Signal(str, object)
    # A disabled control keeps its value until its processing mode is active again.
    _MODES = {
        "delay": {"sync": {"division": True, "time_ms": False}},
        "reverb": {"sync_predelay": {"predelay_ms": False}},
        "tremolo": {"sync": {"division": True, "rate_hz": False}},
        "harmonizer": {"voice2_on": {"voice2": True, "voice2_db": True, "voice2_pan": True}},
        "normalize": {"mode": {"peak_db": "peak", "lufs": "loudness (LUFS)"}},
        "breath_control": {"mode": {"reduce_db": "reduce", "target_db": "target"}},
        "notch": {"f2_on": {"f2": True}, "f3_on": {"f3": True}},
        "pitch_shift": {"mode": {"formant": "vocal"}},
    }

    def __init__(self, effect_def, params, parent=None, level=2):
        super().__init__(parent)
        self.d, self.params, self.level = effect_def, params, level
        self.show_all = False
        self.controls = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.form_host = QWidget()
        outer.addWidget(self.form_host)
        from PySide6.QtWidgets import QPushButton
        self.more = QPushButton()
        self.more.setFlat(True)
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.setObjectName("linkBtn")
        self.more.clicked.connect(self._toggle_all)
        self.footer = QHBoxLayout()            # "Show all settings" on the left; panels may add Reset on the right
        self.footer.setContentsMargins(6, 2, 4, 0)
        self.footer.addWidget(self.more)
        self.footer.addStretch(1)
        outer.addLayout(self.footer)
        self._build()

    def _toggle_all(self):
        self.show_all = not self.show_all
        self._build()

    def _build(self):
        from ..core.levels import macros_for, visible_params, apply_macro
        from ..core.effects import Param
        old = self.form_host.layout()
        if old is not None:                      # rebuild in place: drop the old rows
            for w in self.form_host.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
                w.hide()
                w.deleteLater()
            QWidget().setLayout(old)
        from PySide6.QtWidgets import QGridLayout
        form = QGridLayout(self.form_host)        # a fixed label column so every fader lines up
        form.setContentsMargins(6, 2, 4, 2)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(7)
        form.setColumnMinimumWidth(0, 112)
        form.setColumnStretch(1, 1)
        self._r = 0
        self.controls = {}
        macros = [] if self.show_all else macros_for(self.d.id, self.level)
        if macros:
            self._section(form, "Quick controls")
        for m in macros:
            prm = Param(m.key, m.label, m.kind, m.default, m.min, m.max, m.step, m.unit, m.choices, m.tip)
            c = ParamControl(prm, m.get(self.params))
            c.changed.connect(lambda _k, v, m=m: self._macro(m, v))
            self._row(form, prm, c, quick=True)
        shown = visible_params(self.d, self.level, self.show_all)
        main = [p for p in shown if getattr(p, "level", 1) <= max(self.level, 1)]
        fine = [p for p in shown if p not in main]
        for title, group in (("Settings", main), ("Fine tuning", fine)):
            if not group:
                continue
            if macros or fine:                    # headings only when there's more than one group
                self._section(form, title)
            for prm in group:
                c = ParamControl(prm, self.params.get(prm.key, prm.default))
                c.changed.connect(self._param_changed)
                self._row(form, prm, c)
                self.controls[prm.key] = c
        for p in self.d.params:
            if p.key in self._MODES.get(self.d.id, {}):
                self._sync_controls(p.key, self.params.get(p.key, p.default))
        total = len([p for p in self.d.params if p.kind != "hidden"])
        hidden = total - len(shown)
        if self.show_all and self.level < 2:
            self.more.setText("▴ Show fewer settings")
            self.more.setToolTip("Back to the simple view for your level.")
        elif hidden > 0:
            self.more.setText(f"▾ Show all {total} settings")
            self.more.setToolTip("See every setting this effect has, just for this effect. Change your level in "
                                 "View > Experience level, or at the bottom right of the window.")
        self.more.setVisible(self.show_all and self.level < 2 or hidden > 0)

    def _section(self, form, title):
        lbl = QLabel(title.upper())
        lbl.setObjectName("legend")
        lbl.setFont(theme.legend_font(7.5))
        lbl.setContentsMargins(0, 8 if self._r else 2, 0, 0)
        form.addWidget(lbl, self._r, 0, 1, 2)
        self._r += 1

    def _row(self, form, prm, control, quick=False):
        tip = tooltip_html(prm.label, prm.tip, None if quick else prm)
        control.setToolTip(tip)
        lbl = QLabel(prm.label)
        lbl.setToolTip(tip)
        lbl.setObjectName("quickLbl" if quick else "paramLbl")
        lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.addWidget(lbl, self._r, 0)
        form.addWidget(control, self._r, 1)
        self._r += 1

    def _macro(self, m, v):
        from ..core.levels import apply_macro
        for k, val in apply_macro(self.d, self.params, m, v).items():
            self._param_changed(k, val)

    def _param_changed(self, key, value):
        self.changed.emit(key, value)
        self._sync_controls(key, value)

    def _sync_controls(self, key, value):
        for setting, required in self._MODES.get(self.d.id, {}).get(key, {}).items():
            if setting in self.controls:
                self.controls[setting].setEnabled(value == required)


class EQCurve(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(110)
        self.bands = []
        self.sr = 44100
        self.freqs = np.geomspace(20, 20000, 300)
        self.output_trim = 0.0

    def set_bands(self, bands, sr, output_trim=0.0):
        self.bands, self.sr = bands, sr
        self.freqs = np.geomspace(20, max_frequency(sr), 300)
        self.output_trim = output_trim
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.SCREEN))
        w, h = self.width(), self.height()
        log_span = math.log10(self.freqs[-1] / 20)
        p.setPen(QPen(QColor(theme.GRID), 1))
        for f in (50, 100, 200, 500, 1000, 2000, 5000, 10000):
            if f > self.freqs[-1]:
                break
            x = math.log10(f / 20) / log_span * w
            p.drawLine(QPointF(x, 0), QPointF(x, h))
        for db in (-12, -6, 0, 6, 12):
            y = h / 2 - db / 18 * h / 2
            p.drawLine(QPointF(0, y), QPointF(w, y))
        try:
            resp = dsp.eq_response(self.sr, self.bands, self.freqs) + self.output_trim
        except Exception:
            resp = np.zeros_like(self.freqs)
        path = QPainterPath()
        for i, (f, r) in enumerate(zip(self.freqs, resp)):
            x = math.log10(f / 20) / log_span * w
            y = h / 2 - max(-18, min(18, r)) / 18 * h / 2
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        tname = theme.current_theme()
        curve_col = QColor(theme.LIME if tname == "detailed" else theme.BLUE)
        fill = QPainterPath(path)
        fill.lineTo(w, h / 2)
        fill.lineTo(0, h / 2)
        fill.closeSubpath()
        grad = QLinearGradient(0, 0, 0, h)
        c_hi = QColor(curve_col); c_hi.setAlpha(72 if tname == "glass" else (52 if tname == "detailed" else 30))
        c_mid = QColor(curve_col); c_mid.setAlpha(12)
        grad.setColorAt(0.0, c_hi)
        grad.setColorAt(0.5, c_mid)
        grad.setColorAt(1.0, c_hi)
        p.fillPath(fill, grad)
        if tname == "glass":
            glow = QColor(curve_col); glow.setAlpha(58)
            p.setPen(QPen(glow, 5.0))
            p.drawPath(path)
        p.setPen(QPen(curve_col, 2.0))
        p.drawPath(path)
        p.setPen(QColor(theme.MUTED))
        p.setFont(QFont("Segoe UI", 7))
        for f, t in ((100, "100"), (1000, "1k"), (10000, "10k")):
            if f > self.freqs[-1]:
                break
            x = math.log10(f / 20) / log_span * w
            p.drawText(QPointF(x + 2, h - 3), t)
        p.end()


def fmt_time(samples, sr):
    if sr <= 0:
        return "0:00.000"
    s = max(0, samples) / sr
    m, s = divmod(s, 60)
    return f"{int(m)}:{s:06.3f}"
