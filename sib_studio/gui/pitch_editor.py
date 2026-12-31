"""Pitch tab: easy Auto-Tune (one-click styles) + Melodyne-style note editor."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QEvent
from PySide6.QtGui import QPainter, QColor, QPen, QFont, QPainterPath, QBrush
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QSlider,
                               QFrame, QButtonGroup, QGridLayout, QSizePolicy, QToolButton)

from . import theme
from .workers import run_task
from ..core import pitch as P, pitch_edit as E
from ..core.paths import keys as _keys
from ..core.analysis import NOTE_NAMES, SCALES, key_name
from ..core.effects import new_instance, resolve_key, KEY_CHOICES, SCALE_CHOICES, REGISTRY

try:
    import sounddevice as sd  # type: ignore
except Exception:  # pragma: no cover
    sd = None


def _play(a, sr):
    if sd is not None:
        try:
            sd.stop()
            sd.play(np.clip(a, -1, 1), sr)
        except Exception:
            pass


def _stop():
    if sd is not None:
        try:
            sd.stop()
        except Exception:
            pass


# ============================================================================ note canvas
class NoteCanvas(QWidget):
    """Piano-roll view of the vocal's notes. Drag a note up/down to move it; double-click snaps it
    to the key. Drag on empty space to select several. Ctrl+wheel zooms, wheel scrolls."""
    changed = Signal()          # note targets edited
    selection_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(240)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.track = None
        self.notes = []
        self.midi_in = None
        self.midi_out = None
        self.allowed = np.ones(12, bool)
        self.sel = set()
        self.zoom = 1.0
        self.x0 = 0.0           # seconds at left edge
        self.lo, self.hi = 48, 72
        self._drag = None       # ("note", idx, y0, targets0) | ("band", p0, p1)
        self._hover = -1

    def set_data(self, track, notes, midi_out, allowed):
        self.track, self.notes, self.allowed = track, notes, allowed
        self.midi_in = track.midi() if track is not None else None
        self.midi_out = midi_out
        self.sel = set()
        self.x0 = 0.0
        if track is not None and notes:
            cs = [n.center for n in notes]
            self.lo, self.hi = int(np.floor(min(cs))) - 3, int(np.ceil(max(cs))) + 3
            self.hi = max(self.hi, self.lo + 10)
        self.update()

    def set_curve(self, midi_out):
        self.midi_out = midi_out
        self.update()

    # ---- geometry
    def _dur(self):
        return float(self.track.times[-1]) if self.track is not None and len(self.track.times) else 1.0

    def _span(self):
        return self._dur() / self.zoom

    def X(self, t):
        return 44 + (t - self.x0) / max(self._span(), 1e-6) * (self.width() - 50)

    def T(self, x):
        return self.x0 + (x - 44) / max(self.width() - 50, 1) * self._span()

    def Y(self, m):
        return self.height() - 6 - (m - self.lo) / (self.hi - self.lo) * (self.height() - 12)

    def M(self, y):
        return self.lo + (self.height() - 6 - y) / max(self.height() - 12, 1) * (self.hi - self.lo)

    def _note_rect(self, nt):
        h = max(6.0, (self.height() - 12) / (self.hi - self.lo) * 0.8)
        y = self.Y(nt.target)
        return QRectF(self.X(nt.t0), y - h / 2, max(4.0, self.X(nt.t1) - self.X(nt.t0)), h)

    def _hit(self, pos):
        for k, nt in enumerate(self.notes):
            if self._note_rect(nt).adjusted(-2, -3, 2, 3).contains(pos):
                return k
        return -1

    # ---- paint
    def paintEvent(self, e):
        from PySide6.QtGui import QLinearGradient
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        tname = theme.current_theme()
        p.fillRect(self.rect(), QColor(theme.SCREEN))
        if self.track is None:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Select a vocal clip and press Find notes")
            return
        p.setFont(QFont("Segoe UI", 7))
        key_tint = QColor(theme.LIME if tname == "detailed" else theme.BLUE)
        key_tint.setAlpha(22 if tname == "glass" else 16)
        for m in range(self.lo, self.hi + 1):
            pc = m % 12
            y0, y1 = self.Y(m + 0.5), self.Y(m - 0.5)
            if self.allowed[pc]:
                p.fillRect(QRectF(44, y0, w - 44, y1 - y0), key_tint)
            p.setPen(QPen(QColor(theme.GRID), 1))
            p.drawLine(QPointF(44, y1), QPointF(w, y1))
            if self.allowed[pc] or pc == 0:
                p.setPen(QColor(theme.TEXT if self.allowed[pc] else theme.MUTED))
                p.drawText(QRectF(2, y0, 40, y1 - y0), Qt.AlignVCenter | Qt.AlignLeft, f"{NOTE_NAMES[pc]}{m // 12 - 1}")
        # pitch curves
        t = self.track.times
        for arr, col, wd in ((self.midi_in, QColor(255, 255, 255, 75), 1.0), (self.midi_out, QColor(theme.RED), 1.8)):
            if arr is None:
                continue
            path, down = QPainterPath(), False
            step = max(1, int(len(t) / max(w * 2, 1)))
            for i in range(0, len(t), step):
                m = arr[i]
                if np.isnan(m) or t[i] < self.x0 or t[i] > self.x0 + self._span():
                    down = False
                    continue
                pt = QPointF(self.X(t[i]), self.Y(m))
                path.lineTo(pt) if down else path.moveTo(pt)
                down = True
            p.setPen(QPen(col, wd))
            p.drawPath(path)
        # notes
        rad = 6.0 if tname == "glass" else (4.0 if tname == "detailed" else 3.0)
        for k, nt in enumerate(self.notes):
            r = self._note_rect(nt)
            if r.right() < 44 or r.left() > w:
                continue
            if abs(nt.target - nt.center) > 0.02:     # ghost at the sung pitch
                g = QRectF(r.left(), self.Y(nt.center) - r.height() / 2, r.width(), r.height())
                p.setPen(QPen(QColor(255, 255, 255, 65), 1, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(g, rad, rad)
            accent = QColor(theme.LIME if (nt.edited and tname == "detailed") else theme.BLUE)
            base = accent if nt.edited else QColor(theme.BLUE if tname == "glass" else theme.MUTED)
            if tname == "glass":
                grad = QLinearGradient(0, r.top(), 0, r.bottom())
                c1 = QColor(base); c1.setAlpha(205 if k in self.sel else 140)
                c2 = QColor(base.darker(155)); c2.setAlpha(155 if k in self.sel else 90)
                grad.setColorAt(0.0, c1)
                grad.setColorAt(1.0, c2)
                p.setBrush(grad)
            else:
                base.setAlpha(185 if k in self.sel else 120)
                p.setBrush(QBrush(base))
            p.setPen(QPen(QColor("white") if k in self.sel else (QColor(theme.LIME) if k == self._hover else
                                                                 QColor(255, 255, 255, 60)), 1.5))
            p.drawRoundedRect(r, rad, rad)
            if r.width() > 34:
                p.setPen(QColor("white"))
                off = nt.cents_off if not nt.edited else (nt.target - round(nt.target)) * 100
                p.drawText(r.adjusted(4, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft,
                           f"{nt.name} {off:+.0f}¢" if abs(off) >= 3 else nt.name)
        if self._drag and self._drag[0] == "band":
            a, b = self._drag[1], self._drag[2]
            p.setPen(QPen(QColor(theme.BLUE), 1, Qt.DashLine))
            p.setBrush(QColor(63, 140, 255, 30))
            p.drawRect(QRectF(a, b).normalized())
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(48, 2, w - 52, 14), Qt.AlignLeft,
                   "grey = your voice · red = result · drag notes · double-click = snap to key · "
                   "Ctrl = semitones, Alt = free")

    # ---- mouse
    def mousePressEvent(self, e):
        if self.track is None:
            return
        pos = e.position()
        k = self._hit(pos)
        if k >= 0:
            if e.modifiers() & Qt.ShiftModifier:
                self.sel ^= {k}
            elif k not in self.sel:
                self.sel = {k}
            self._drag = ("note", k, pos.y(), {i: self.notes[i].target for i in self.sel})
        else:
            if not (e.modifiers() & Qt.ShiftModifier):
                self.sel = set()
            self._drag = ("band", pos, pos)
        self.selection_changed.emit()
        self.update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self._drag is None:
            k = self._hit(pos)
            if k != self._hover:
                self._hover = k
                self.setCursor(Qt.SizeVerCursor if k >= 0 else Qt.ArrowCursor)
                self.update()
            return
        if self._drag[0] == "note":
            _, k, y0, base = self._drag
            d = self.M(pos.y()) - self.M(y0)
            mods = e.modifiers()
            for i, t0 in base.items():
                nt = self.notes[i]
                tgt = t0 + d
                if mods & Qt.AltModifier:
                    pass                                  # free (cents)
                elif mods & Qt.ControlModifier:
                    tgt = round(tgt)                      # semitones
                else:                                     # notes in the key
                    tgt = float(P._nearest_allowed(np.array([tgt]), self.allowed)[0])
                nt.target, nt.center_amt, nt.edited = tgt, 1.0, True
            self.changed.emit()
            self.update()
        else:
            self._drag = ("band", self._drag[1], pos)
            r = QRectF(self._drag[1], pos).normalized()
            self.sel = {k for k, nt in enumerate(self.notes) if r.intersects(self._note_rect(nt))}
            self.selection_changed.emit()
            self.update()

    def mouseReleaseEvent(self, e):
        self._drag = None
        self.update()

    def mouseDoubleClickEvent(self, e):
        k = self._hit(e.position())
        if k >= 0:
            E.snap_targets(self.notes, 0, "Chromatic", 1.0, only={k}) if not self.allowed.any() else None
            nt = self.notes[k]
            nt.target = float(P._nearest_allowed(np.array([nt.center]), self.allowed)[0])
            nt.center_amt, nt.edited = 1.0, True
            self.sel = {k}
            self.changed.emit()
            self.selection_changed.emit()
            self.update()

    def wheelEvent(self, e):
        if self.track is None:
            return
        dy = e.angleDelta().y()
        if e.modifiers() & Qt.ControlModifier:
            t = self.T(e.position().x())
            self.zoom = float(np.clip(self.zoom * (1.25 if dy > 0 else 0.8), 1.0, 64.0))
            self.x0 = t - (e.position().x() - 44) / max(self.width() - 50, 1) * self._span()
        else:
            self.x0 -= (dy / 120.0) * self._span() * 0.15
        self.x0 = float(np.clip(self.x0, 0, max(0.0, self._dur() - self._span())))
        self.update()

    def event(self, e):
        # Keep the editor's documented Select All shortcut local to notes.
        if e.type() == QEvent.ShortcutOverride and e.key() == Qt.Key_A and e.modifiers() == Qt.ControlModifier:
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_A and e.modifiers() & Qt.ControlModifier:
            self.sel = set(range(len(self.notes)))
            self.selection_changed.emit()
            self.update()
            return
        if e.key() in (Qt.Key_Up, Qt.Key_Down) and self.sel:
            d = 1 if e.key() == Qt.Key_Up else -1
            for i in self.sel:
                nt = self.notes[i]
                nt.target = round(nt.target) + d
                nt.edited, nt.center_amt = True, 1.0
            self.changed.emit()
            self.update()
            return
        super().keyPressEvent(e)


# ============================================================================ panel
def _slider(lo, hi, val, tip=""):
    s = QSlider(Qt.Horizontal)
    s.setRange(lo, hi)
    s.setValue(val)
    s.setToolTip(tip)
    return s


class PitchEditor(QWidget):
    """Drop-in replacement for the old Pitch tab."""

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.state = state
        self.track_ref = None       # (track, clip, source region) being edited
        self.ptrack = None
        self.notes = []
        self.audio = None
        self._preview_generation = 0
        self._playing_preview = False
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)

        # ---------------- Auto-Tune card
        auto = QFrame()
        auto.setObjectName("glassCard")
        al = QVBoxLayout(auto)
        al.setContentsMargins(12, 10, 12, 10)
        hdr = QHBoxLayout()
        t1 = QLabel("Auto-Tune")
        t1.setStyleSheet("font-weight: 700; font-size: 11pt;")
        self.track_lbl = QLabel("")
        self.track_lbl.setObjectName("muted")
        hdr.addWidget(t1)
        hdr.addWidget(self.track_lbl, 1)
        self._hdr = hdr
        al.addLayout(hdr)
        grid = QGridLayout()
        grid.setSpacing(4)
        self.style_group = QButtonGroup(self)
        self.style_group.setExclusive(True)
        for i, name in enumerate(["Off"] + E.STYLE_ORDER):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setToolTip("Turn tuning off for this track" if name == "Off" else E.TUNE_STYLES[name]["desc"])
            self.style_group.addButton(b, i)
            grid.addWidget(b, i // 3, i % 3)
        self.style_group.idClicked.connect(self._style_clicked)
        al.addLayout(grid)
        self.style_desc = QLabel("")
        self.style_desc.setObjectName("muted")
        self.style_desc.setWordWrap(True)
        al.addWidget(self.style_desc)
        srow = QHBoxLayout()
        srow.addWidget(QLabel("Strength"))
        self.strength = _slider(0, 100, 50, "One knob: left = barely touch, right = hard robotic tune")
        self.strength.sliderReleased.connect(self._strength_changed)
        self.strength_lbl = QLabel("")
        self.strength_lbl.setFixedWidth(96)
        self.strength.valueChanged.connect(lambda v: self.strength_lbl.setText(self._strength_text(v)))
        srow.addWidget(self.strength, 1)
        srow.addWidget(self.strength_lbl)
        al.addLayout(srow)
        krow = QHBoxLayout()
        krow.addWidget(QLabel("Key"))
        self.key = QComboBox()
        self.key.addItems(KEY_CHOICES)
        self.scale = QComboBox()
        self.scale.addItems(SCALE_CHOICES)
        self.key.currentTextChanged.connect(self._key_changed)
        self.scale.currentTextChanged.connect(self._key_changed)
        self.key_info = QLabel("")
        self.key_info.setObjectName("muted")
        self.key_info.setWordWrap(True)
        krow.addWidget(self.key)
        krow.addWidget(self.scale)
        krow.addWidget(self.key_info, 1)
        more = QPushButton("All settings…")
        more.setToolTip("Open SIB Tune in the FX Rack (retune, humanize, flex-tune, formant…)")
        more.clicked.connect(self._open_fx)
        self._hdr.addWidget(more)
        al.addLayout(krow)
        lay.addWidget(auto)

        # ---------------- Note editor card
        ed = QFrame()
        ed.setObjectName("glassCard")
        el = QVBoxLayout(ed)
        el.setContentsMargins(12, 10, 12, 10)
        h2 = QHBoxLayout()
        t2 = QLabel("Note editor")
        t2.setStyleSheet("font-weight: 700; font-size: 11pt;")
        self.find_btn = QPushButton("Find notes")
        self.find_btn.setToolTip("Read the notes in the selected vocal clip (or the first clip on the track)")
        self.find_btn.setObjectName("primary")
        self.find_btn.clicked.connect(self.analyze)
        h2.addWidget(t2)
        h2.addStretch(1)
        h2.addWidget(self.find_btn)
        el.addLayout(h2)
        self.canvas = NoteCanvas()
        self.canvas.changed.connect(self._notes_changed)
        self.canvas.selection_changed.connect(self._sel_changed)
        el.addWidget(self.canvas, 1)
        self.info = QLabel("Pick a vocal clip on the timeline, then Find notes. Drag notes to retune them.")
        self.info.setWordWrap(True)
        self.info.setObjectName("muted")
        el.addWidget(self.info)
        ctl = QGridLayout()
        ctl.setHorizontalSpacing(10)
        self.sel_lbl = QLabel("All notes")
        self.sel_lbl.setStyleSheet("font-weight: 600;")
        ctl.addWidget(self.sel_lbl, 0, 0, 1, 4)
        self.center = _slider(0, 100, 100, "Pitch centre: how far each note moves to its target")
        self.drift = _slider(0, 100, 0, "Straighten slow pitch drift inside each note")
        self.vib = _slider(0, 200, 100, "Vibrato: 0 % = flat, 100 % = as sung, 200 % = exaggerated")
        self.trans = _slider(0, 200, 40, "Note transitions: 0 ms = instant jumps, higher = smoother glides")
        for r, (lbl, s) in enumerate((("Pitch centre", self.center), ("Straighten drift", self.drift),
                                      ("Vibrato", self.vib), ("Transition", self.trans)), start=1):
            ctl.addWidget(QLabel(lbl), r, 0)
            ctl.addWidget(s, r, 1)
            v = QLabel("")
            v.setFixedWidth(52)
            s.valueChanged.connect(lambda val, v=v, s=s: v.setText(self._slider_text(s, val)))
            s.valueChanged.connect(lambda _value, slider=s: self._sliders_changed(slider))
            v.setText(self._slider_text(s, s.value()))
            ctl.addWidget(v, r, 2)
        el.addLayout(ctl)
        b1 = QHBoxLayout()
        snap = QPushButton("Snap to key")
        snap.setToolTip("Move the selected notes (or all) to the nearest note in the key")
        snap.clicked.connect(self._snap)
        sall = QPushButton("Select all")
        sall.clicked.connect(self._select_all)
        reset = QPushButton("Reset")
        reset.setToolTip("Put the selected notes (or all) back as sung")
        reset.clicked.connect(self._reset)
        b1.addWidget(snap)
        b1.addWidget(sall)
        b1.addWidget(reset)
        b1.addStretch(1)
        el.addLayout(b1)
        b2 = QHBoxLayout()
        self.prev_btn = QPushButton("▶ Preview")
        self.prev_btn.clicked.connect(lambda: self._preview(True))
        orig = QPushButton("▶ Original")
        orig.clicked.connect(lambda: self._preview(False))
        stop = QPushButton("■")
        stop.setFixedWidth(36)
        stop.setAccessibleName("Stop pitch preview")
        stop.clicked.connect(self._stop_preview)
        self.apply_btn = QPushButton("Apply to clip")
        self.apply_btn.setObjectName("primary")
        self.apply_btn.setToolTip("Write the tuned notes into the clip (Ctrl+Z undoes it)")
        self.apply_btn.clicked.connect(self._apply)
        for w in (self.prev_btn, orig, stop):
            b2.addWidget(w)
        b2.addStretch(1)
        b2.addWidget(self.apply_btn)
        el.addLayout(b2)
        lay.addWidget(ed, 1)
        self._enable_editor(False)
        state.selected_track_changed.connect(lambda *_: self.sync())
        state.project_replaced.connect(self._project_replaced)
        state.track_modified.connect(lambda *_: self.sync())
        self.sync()

    # ------------------------------------------------------------------ auto-tune card
    def _track(self):
        p = self.state.project
        if not p:
            return None
        t = p.track(self.state.current_track) if self.state.current_track else None
        if t is None or t.kind != "vocal":
            t = next((x for x in p.vocal_tracks() if x.clips), None) or next(iter(p.vocal_tracks()), None)
        return t

    def _tune_fx(self, t, create=False):
        fx = next((e for e in t.fx if e["id"] == "sib_tune"), None)
        if fx is None and create:
            fx = new_instance("sib_tune")
            t.fx.append(fx)
        return fx

    def sync(self):
        t = self._track()
        self._loading = True
        if t is None:
            self.track_lbl.setText("No vocal track")
            self._loading = False
            return
        self.track_lbl.setText(f"on  {t.name}")
        fx = self._tune_fx(t)
        params = {**REGISTRY["sib_tune"].defaults(), **(fx["params"] if fx else {})}
        on = fx is not None and fx.get("enabled", True)
        name = E.matching_style(params) if on else "Off"
        ids = ["Off"] + E.STYLE_ORDER
        btn = self.style_group.button(ids.index(name)) if name in ids else None
        if btn:
            btn.setChecked(True)
        else:
            for b in self.style_group.buttons():
                b.setChecked(False)
        self.style_desc.setText("Tuning is off for this track." if name == "Off" else
                                (E.TUNE_STYLES[name]["desc"] if name in E.TUNE_STYLES else
                                 f"Custom: retune {params['retune_ms']:.0f} ms, humanize {params['humanize']:.0f} %, "
                                 f"flex {params['flex_cents']:.0f}¢"))
        self.key.setCurrentText(params.get("key", KEY_CHOICES[0]))
        self.scale.setCurrentText(params.get("scale", SCALE_CHOICES[0]))
        p = self.state.project
        root, scale = resolve_key(params, p.ctx())
        self.key_info.setText(f"→ {key_name(root, scale)}" + ("  (from the beat)" if params.get("key", "").startswith("Auto") else ""))
        self.strength_lbl.setText(self._strength_text(self.strength.value()))
        self._loading = False

    def _apply_params(self, params, enabled=True, label="Tune style"):
        t = self._track()
        if t is None:
            return
        self.state.push_undo(label)
        fx = self._tune_fx(t, create=True)
        fx["enabled"] = enabled
        fx["params"].update(params)
        self.state.modified([t.id])
        self.state.tracks_changed.emit()
        self.sync()

    def _style_clicked(self, i):
        name = (["Off"] + E.STYLE_ORDER)[i]
        if name == "Off":
            t = self._track()
            fx = self._tune_fx(t) if t else None
            if fx:
                self._apply_params({}, enabled=False, label="Tuning off")
            return
        self._apply_params(E.style_params(name), label=f"Tune: {name}")
        self.state.status.emit(f"SIB Tune set to '{name}' on {self._track().name}. Play to hear it.")

    def _strength_text(self, v):
        p = E.strength_to_params(v)
        return f"{v}% · {p['retune_ms']:.0f} ms"

    def _strength_changed(self):
        self._apply_params(E.strength_to_params(self.strength.value()), label="Tune strength")

    def _key_changed(self, *_):
        if self._loading:
            return
        self._apply_params(dict(key=self.key.currentText(), scale=self.scale.currentText()), label="Tune key")

    def _open_fx(self):
        w = self.window()
        if hasattr(w, "_show_tab") and hasattr(w, "fx"):
            w._show_tab(w.fx)

    # ------------------------------------------------------------------ note editor
    def _project_replaced(self):
        self._stop_preview()
        self.track_ref, self.ptrack, self.notes, self.audio = None, None, [], None
        self.canvas.set_data(None, [], None, np.ones(12, bool))
        self._enable_editor(False)
        self.sync()

    def _enable_editor(self, on):
        for w in (self.center, self.drift, self.vib, self.trans, self.prev_btn, self.apply_btn):
            w.setEnabled(on)

    def _clip(self):
        p = self.state.project
        if not p:
            return None, None
        if self.state.selected_clips:
            for t in p.vocal_tracks():
                for c in reversed(t.clips):
                    if c.id in self.state.selected_clips:
                        return t, c
            return None, None
        t = self._track()
        if t and t.clips:
            # Later takes and comps are heard on top of earlier recordings.
            audible = [c for c in reversed(t.clips) if not c.muted and c.length > 0]
            if self.state.has_range:
                span = self.state.range_for_track(t.id)
                if span:
                    for c in audible:
                        if c.start < span[1] and c.end > span[0]:
                            return t, c
            elif audible:
                for c in audible:
                    if c.start <= self.state.playhead < c.end:
                        return t, c
                return t, min(audible, key=lambda c: c.start)
        return None, None

    def _key_mask(self):
        t = self._track()
        fx = self._tune_fx(t) if t else None
        params = {**REGISTRY["sib_tune"].defaults(), **(fx["params"] if fx else {})}
        root, scale = resolve_key(params, self.state.project.ctx())
        return root, scale, P._allowed_mask(root, scale)

    def _source_current(self, track, clip, region):
        p = self.state.project
        return (p is not None and p.track(track.id) is track
                and any(c is clip for c in track.clips)
                and (clip.file_id, clip.src_in, clip.length) == region)

    def analyze(self):
        self._stop_preview()
        t, c = self._clip()
        p = self.state.project
        if c is None:
            self.info.setText("Select a vocal clip on the timeline first.")
            return
        region = (c.file_id, c.src_in, c.length)
        src = p.pool.get(c.file_id)
        audio = src[c.src_in: c.src_in + c.length].copy()
        if len(audio) > p.sr * 240:
            self.info.setText("That clip is longer than 4 minutes. Split it (S) and edit a section at a time.")
            return
        a4 = p.a4
        self.find_btn.setEnabled(False)
        self.info.setText("Listening to the notes…")

        def job(task):
            tr = P.detect_pitch(audio, p.sr)
            return tr, E.segment_notes(tr, a4)

        def done(r):
            self.find_btn.setEnabled(True)
            if not self._source_current(t, c, region):
                self.info.setText("That clip changed. Press Find notes again.")
                return
            tr, notes = r
            self.track_ref, self.ptrack, self.notes, self.audio = (t, c, region), tr, notes, audio
            root, scale, mask = self._key_mask()
            self.canvas.set_data(tr, notes, E.edited_midi(tr, notes, a4), mask)
            s = E.summary(tr, notes, a4, root, scale)
            self.info.setText(f"{s['notes']} notes in '{c.name}' · average {s['avg_cents']:.0f}¢ off the nearest "
                              f"semitone · {s['off_key']} outside {key_name(root, scale)}. "
                              + _keys("Tip: Ctrl+A then Snap to key for a quick natural fix."))
            self._enable_editor(bool(notes))
            self._sel_changed()

        run_task(job, done, lambda tb: (self.find_btn.setEnabled(True), self.info.setText("Couldn't read pitch: " + tb[-200:])))

    def _targets(self):
        return [self.notes[i] for i in sorted(self.canvas.sel)] if self.canvas.sel else list(self.notes)

    def _sel_changed(self):
        n = len(self.canvas.sel)
        self.sel_lbl.setText(f"{n} note(s) selected" if n else "All notes (nothing selected)")
        tg = self._targets()
        if not tg:
            return
        self._loading = True
        self.center.setValue(int(round(np.mean([x.center_amt for x in tg]) * 100)))
        self.drift.setValue(int(round(np.mean([x.drift_fix for x in tg]) * 100)))
        self.vib.setValue(int(round(np.mean([x.vibrato for x in tg]) * 100)))
        self.trans.setValue(int(round(np.mean([x.transition_ms for x in tg]))))
        self._loading = False

    def _slider_text(self, s, v):
        return f"{v} ms" if s is self.trans else f"{v}%"

    def _sliders_changed(self, slider):
        if self._loading or not self.notes:
            return
        # For a group, each control displays the average of the selected notes.
        # Do not copy those averages back into unrelated per-note settings.
        field, scale = {self.center: ("center_amt", 100), self.drift: ("drift_fix", 100),
                        self.vib: ("vibrato", 100), self.trans: ("transition_ms", 1)}[slider]
        for nt in self._targets():
            setattr(nt, field, slider.value() / scale)
            nt.edited = True
        self._notes_changed()

    def _notes_changed(self):
        if self.ptrack is not None:
            self.canvas.set_curve(E.edited_midi(self.ptrack, self.notes, self.state.project.a4))

    def _snap(self):
        if not self.notes:
            return
        root, scale, _ = self._key_mask()
        idx = set(self.canvas.sel) if self.canvas.sel else None
        E.snap_targets(self.notes, root, scale, self.center.value() / 100.0 or 1.0, only=idx)
        self._notes_changed()
        self.canvas.update()

    def _select_all(self):
        self.canvas.sel = set(range(len(self.notes)))
        self.canvas.update()
        self._sel_changed()

    def _reset(self):
        for nt in self._targets():
            nt.target, nt.center_amt, nt.drift_fix, nt.vibrato, nt.transition_ms, nt.edited = \
                nt.center, 1.0, 0.0, 1.0, 40.0, False
        self._sel_changed()
        self._notes_changed()
        self.canvas.update()

    def _stop_preview(self):
        self._preview_generation += 1
        if self._playing_preview:
            _stop()
            self._playing_preview = False
        self.prev_btn.setEnabled(bool(self.notes))

    def _preview(self, tuned):
        self._stop_preview()
        if self.audio is None or not self.track_ref:
            return
        p = self.state.project
        source = self.track_ref
        if not self._source_current(*source):
            self.info.setText("That clip changed. Press Find notes again.")
            return
        engine = getattr(self.window(), "engine", None)
        if getattr(engine, "recording", False):
            self.state.status.emit("Stop recording before previewing pitch edits.")
            return
        generation = self._preview_generation
        audio, tr, notes, sr, a4 = self.audio, self.ptrack, [E.Note(**n.to_dict()) for n in self.notes], p.sr, p.a4

        def ready(y):
            if generation != self._preview_generation:
                return
            self.prev_btn.setEnabled(bool(self.notes))
            if (y is not None and self.track_ref is source and self._source_current(*source)
                    and not getattr(engine, "recording", False)):
                self._playing_preview = True
                _play(y, sr)

        if not tuned:
            ready(audio[: sr * 30])
            return
        self.prev_btn.setEnabled(False)

        def job(task):
            return E.render(audio[: sr * 30], sr, tr, notes, a4)

        run_task(job, ready, lambda tb: ready(None))

    def _apply(self):
        self._stop_preview()
        if not self.track_ref or not any(n.edited for n in self.notes):
            self.state.status.emit("No note edits to apply yet.")
            return
        t, c, region = self.track_ref
        p = self.state.project
        if not self._source_current(t, c, region):
            self.info.setText("That clip changed since you analysed it. Press Find notes again.")
            return
        from ..core.project import process_range
        tr, notes, a4, audio, sr = self.ptrack, [E.Note(**n.to_dict()) for n in self.notes], p.a4, self.audio, p.sr
        self.apply_btn.setEnabled(False)
        self.info.setText("Writing tuned notes into the clip…")

        def job(task):           # heavy DSP off the UI thread; project edits happen back on it
            return E.render(audio, sr, tr, notes, a4)

        def done(y):
            if not self._source_current(t, c, region):
                self.apply_btn.setEnabled(bool(self.notes))
                self.info.setText("That clip changed. Press Find notes again.")
                return
            self.state.push_undo("Pitch edit")
            process_range(p, t, c.start, c.end, lambda seg: y if len(seg) == len(y) else seg,
                          "tuned", xfade_ms=0.0, clip_ids={c.id})
            p.checklist["_pitch_edited"] = True
            self.state.modified([t.id])
            self.state.tracks_changed.emit()
            self.apply_btn.setEnabled(True)
            self.info.setText(_keys("Tuned notes applied. Ctrl+Z to undo. Press Find notes to keep editing the new audio."))
            self.state.status.emit(f"Pitch edits applied to '{c.name}'")

        run_task(job, done, lambda tb: (self.apply_btn.setEnabled(True), self.info.setText(tb[-300:])))
