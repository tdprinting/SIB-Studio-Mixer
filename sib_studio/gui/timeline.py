"""Multitrack timeline: ruler, track headers and the clip/waveform lanes."""
from __future__ import annotations

import math
import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QLineF, QObject, QTimer
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QFont, QPainterPath, QPolygonF, QAction
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel, QLineEdit, QToolButton,
                               QSlider, QScrollArea, QScrollBar, QMenu, QSizePolicy, QInputDialog,
                               QFrame, QComboBox)

from . import glass, theme
from .widgets import fmt_time, bind_mixer_slider
from ..core import dsp
from ..core.presets import ROLES

RULER_H = 34
HEADER_W = 252          # fits the role box ("Harmony") beside M S ● FX A
EDGE_PX = 6
BASE_SPB = 256
AUTOMATION_LABELS = {"volume": "Volume", "reverb": "Reverb send", "delay": "Delay send"}


class WaveCache:
    def __init__(self):
        self.data = {}

    def peaks(self, pool, fid):
        hit = self.data.get(fid)
        if hit is None:
            a = pool.get(fid)
            mono = a.mean(axis=1) if a.ndim == 2 else a
            n = int(math.ceil(len(mono) / BASE_SPB))
            pad = n * BASE_SPB - len(mono)
            m = np.pad(mono, (0, pad)).reshape(n, BASE_SPB) if n else np.zeros((0, BASE_SPB))
            hit = (m.min(axis=1), m.max(axis=1), mono)
            self.data[fid] = hit
        return hit

    def clear(self):
        self.data.clear()


class View(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.spp = 400.0      # samples per pixel
        self.x0 = 0           # first visible sample
        self.follow = True

    def x_of(self, s):
        return (s - self.x0) / self.spp

    def s_of(self, x):
        return int(self.x0 + x * self.spp)

    def set(self, spp=None, x0=None):
        if spp is not None:
            self.spp = min(max(float(spp), 1.0), 200000.0)
        if x0 is not None:
            self.x0 = int(max(0, x0))
        self.changed.emit()


def _grid_step(project, spp):
    """Pick a musical grid that is at least ~8 px wide."""
    spb = project.samples_per_beat()
    for div in (8, 4, 2, 1):
        if spb / div / spp >= 8:
            return spb / div, div
    bar = spb * project.time_sig
    m = 1
    while bar * m / spp < 40:
        m *= 2
    return bar * m, 0


class Ruler(QWidget):
    def __init__(self, state, view, parent=None):
        super().__init__(parent)
        self.state, self.view = state, view
        self.setFixedHeight(RULER_H)
        self.setMouseTracking(True)
        self._loop_drag = None
        self._loop_preview = None
        self._scrub = False
        view.changed.connect(self.update)
        state.playhead_moved.connect(lambda *_: self.update())

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.PANEL))
        proj = self.state.project
        if not proj:
            p.end()
            return
        v = self.view
        w, h = self.width(), self.height()
        loop = self._loop_preview if self._loop_drag is not None else (self.state.preview_loop or proj.loop)
        if loop:
            a, b = v.x_of(loop[0]), v.x_of(loop[1])
            p.fillRect(QRectF(a, 0, b - a, 10), QColor(theme.LIME if self.state.preview_loop else theme.BLUE))
        spb = proj.samples_per_beat()
        off = proj.beat_offset_s * proj.sr
        bar = spb * proj.time_sig
        p.setFont(QFont("Segoe UI", 8))
        step_bars = 1
        while bar * step_bars / v.spp < 50:
            step_bars *= 2
        k0 = int(math.floor((v.x0 - off) / bar))
        k1 = int(math.ceil((v.s_of(w) - off) / bar))
        for k in range(k0, k1 + 1):
            x = v.x_of(off + k * bar)
            if k % step_bars == 0:
                p.setPen(QColor(theme.TEXT))
                p.drawLine(QPointF(x, 12), QPointF(x, h))
                p.drawText(QPointF(x + 3, 23), str(k + 1))
            if bar / v.spp > 60:
                p.setPen(QColor(theme.MUTED))
                for bt in range(1, proj.time_sig):
                    xb = v.x_of(off + k * bar + bt * spb)
                    p.drawLine(QPointF(xb, h - 8), QPointF(xb, h))
        # time labels (seconds) bottom-right small
        p.setPen(QColor(theme.MUTED))
        sec_step = 1
        while proj.sr * sec_step / v.spp < 70:
            sec_step *= 2
        s0 = int(v.x0 / proj.sr / sec_step) * sec_step
        t = s0
        while v.x_of(t * proj.sr) < w:
            x = v.x_of(t * proj.sr)
            p.drawText(QPointF(x + 2, h - 2), fmt_time(t * proj.sr, proj.sr)[:-4])
            t += sec_step
        # markers: names at the same spot share one label ("Hook +2"); a label never runs into the next one
        groups = []
        p.setPen(QColor(theme.AMBER))
        for m in sorted(proj.markers, key=lambda m: m.pos):
            x = v.x_of(m.pos)
            p.drawLine(QPointF(x, 0), QPointF(x, h))
            if groups and x - groups[-1][0] < 4:
                groups[-1][1].append(m.name)
            else:
                groups.append([x, [m.name]])
        fm = p.fontMetrics()
        for i, (x, names) in enumerate(groups):
            txt = names[-1][:16] + (f" +{len(names) - 1}" if len(names) > 1 else "")
            room = groups[i + 1][0] - x - 8 if i + 1 < len(groups) else w
            txt = fm.elidedText(txt, Qt.ElideRight, int(max(0, room)))
            if txt:
                p.drawText(QPointF(x + 3, 10), txt)
        x = v.x_of(self.state.playhead)
        p.setBrush(QColor(theme.RED))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(x - 6, 12), QPointF(x + 6, 12), QPointF(x, 22)]))
        p.end()

    def mousePressEvent(self, e):
        if not self.state.project:
            return
        s = self.view.s_of(e.position().x())
        if e.button() == Qt.RightButton:
            self._context(e, s)
            return
        if e.modifiers() & Qt.ShiftModifier or e.position().y() < 12:
            self._loop_drag = s
            self._loop_preview = (s, s)
        else:
            self._scrub = True
            self.state.set_playhead(s)

    def mouseMoveEvent(self, e):
        s = self.view.s_of(e.position().x())
        if self._loop_drag is not None:
            a, b = sorted((self._loop_drag, s))
            if self.state.snap:
                a, b = self.state.project.snap(a, 1), self.state.project.snap(b, 1)
            self._loop_preview = (max(0, a), max(0, b))
            self.update()
        elif self._scrub:
            self.state.set_playhead(s)

    def mouseReleaseEvent(self, e):
        if self._loop_drag is not None:
            lp = self._loop_preview
            if lp and lp[1] - lp[0] >= 100:
                self.state.set_loop(lp)
        self._loop_drag = None
        self._loop_preview = None
        self._scrub = False
        self.update()

    def _context(self, e, s):
        m = QMenu(self)
        a1 = m.addAction("Add marker here")
        a2 = m.addAction("Clear loop")
        a3 = m.addAction("Loop selection")
        act = m.exec(e.globalPosition().toPoint())
        proj = self.state.project
        if act == a1:
            from ..core.project import Marker
            name, ok = QInputDialog.getText(self, "Marker", "Name:", text=f"Marker {len(proj.markers) + 1}")
            if ok:
                self.state.push_undo("Add marker")
                proj.markers.append(Marker(s, name))
                proj.markers.sort(key=lambda m: m.pos)
        elif act == a2:
            self.state.set_loop(None)
        elif act == a3 and self.state.has_range:
            self.state.set_loop(self.state.range())
        self.update()
        self.state.view_changed.emit()


class TrackHeader(QFrame):
    def __init__(self, state, track, parent=None):
        super().__init__(parent)
        self.state, self.track = state, track
        self.setFixedHeight(track.height)
        self.setFixedWidth(HEADER_W)
        self.setObjectName("trackHeader")
        self._apply_style()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 4, 6, 4)
        lay.setSpacing(3)
        top = QHBoxLayout()
        self.name = QLineEdit(track.name)
        self.name.setAccessibleName(f"Track name, {track.name}")
        self.name.setFrame(False)
        self.name.editingFinished.connect(self._rename)
        top.addWidget(self.name, 1)
        if track.kind=="vocal":
            from .vocal_button import VocalButton
            self.kind = VocalButton(state,self,track)
        else:
            self.kind = QLabel("BEAT" if track.kind=="beat" else "REF")
            self.kind.setObjectName("muted")
        top.addWidget(self.kind)
        lay.addLayout(top)
        btns = QHBoxLayout()
        btns.setSpacing(3)
        self.m = self._btn("M", "Mute", track.mute, self._mute)
        self.s = self._btn("S", "Solo", track.solo, self._solo)
        btns.addWidget(self.m)
        btns.addWidget(self.s)
        if track.kind == "vocal":
            self.r = self._btn("●", "Arm for recording", track.armed, self._arm)
            self.r.setObjectName("rec")
            self.r.setStyleSheet("padding: 0px;")
            btns.addWidget(self.r)
            self.role = QComboBox()
            self.role.setAccessibleName(f"{track.name} vocal role")
            self.role.addItems([r for r in ROLES if r != "Beat"])
            self.role.setCurrentText(track.role)
            self.role.currentTextChanged.connect(self._role)
            self.role.setToolTip("Choose the vocal role to set level and pan. Enhance shows sounds for that role.")
            btns.addWidget(self.role, 1)
        self.fx = self._btn("FX", "Bypass all effects on this track (A/B)", not track.fx_bypass, self._fx)
        btns.addWidget(self.fx)
        self.au = self._btn("A", "Edit the selected envelope. Use the arrow to choose volume, reverb or delay.",
                            track.show_automation, self._auto)
        self.au.setFixedWidth(39)
        menu = QMenu(self.au)
        for lane, label in AUTOMATION_LABELS.items():
            if lane == "volume" or track.kind != "reference":
                menu.addAction(label, lambda _checked=False, lane=lane: self._select_envelope(lane))
        menu.addSeparator()
        menu.addAction("Clear selected envelope", self._clear_envelope)
        self.au.setMenu(menu)
        self.au.setPopupMode(QToolButton.MenuButtonPopup)
        btns.addWidget(self.au)
        btns.addStretch(0)
        lay.addLayout(btns)
        row = QHBoxLayout()
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(-600, 120)
        self.vol.setValue(int(track.volume_db * 10))
        bind_mixer_slider(self.vol, state, f"{track.name} volume")
        self.vol.setToolTip("Volume")
        self.vol.valueChanged.connect(self._vol)
        self.vol_lbl = QLabel(f"{track.volume_db:+.1f}")
        self.vol_lbl.setFixedWidth(36)
        self.pan = QSlider(Qt.Horizontal)
        self.pan.setRange(-100, 100)
        self.pan.setValue(int(track.pan * 100))
        bind_mixer_slider(self.pan, state, f"{track.name} pan")
        self.pan.setFixedWidth(54)
        self.pan.setToolTip("Pan left or right")
        self.pan.valueChanged.connect(self._pan)
        row.addWidget(self.vol, 1)
        row.addWidget(self.vol_lbl)
        row.addWidget(self.pan)
        lay.addLayout(row)

    def _apply_style(self):
        cur = self.state.current_track == self.track.id
        sel_bg = theme.theme_spec().get("SEL", "rgba(61, 123, 255, 30)")
        self.setStyleSheet(
            f"#trackHeader {{ background: {sel_bg if cur else theme.PANEL};"
            f" border-left: 4px solid {self.track.color}; border-bottom: 1px solid {theme.LINE}; }}"
            f" #trackHeader QLineEdit {{ background: transparent; border: none; font-weight: 600; }}")

    def _btn(self, text, tip, checked, slot):
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.setAccessibleName(f"{self.track.name} {tip}")
        b.setCheckable(True)
        b.setChecked(checked)
        b.setObjectName("tiny")  # theme drops the 10px padding, or the label is clipped
        b.setFixedSize(28, 22)
        b.toggled.connect(slot)
        return b

    def mousePressEvent(self, e):
        self.state.set_current_track(self.track.id)
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        self.vol.setValue(0)

    def _rename(self):
        if self.name.text() != self.track.name:
            self.state.push_undo("Rename track")
            self.track.name = self.name.text()
            self.state.tracks_changed.emit()

    def _mute(self, v):
        self.state.push_undo(f"{'Mute' if v else 'Unmute'} {self.track.name}")
        self.track.mute = v
        self.state.track_params.emit(self.track.id)

    def _solo(self, v):
        self.state.push_undo(f"{'Solo' if v else 'Unsolo'} {self.track.name}")
        self.track.solo = v
        self.state.track_params.emit(self.track.id)

    def _arm(self, v):
        self.track.armed = v
        if v:
            for t in self.state.project.tracks:
                if t is not self.track and t.armed:
                    t.armed = False
            self.state.tracks_changed.emit()
        self.state.set_current_track(self.track.id)
        self.state.track_params.emit(self.track.id)

    def _role(self, r):
        from ..core.presets import ROLE_DEFAULTS
        self.state.push_undo("Change role")
        self.track.role = r
        d = ROLE_DEFAULTS.get(r, {})
        # The role and its default mix are a single undoable choice.
        self.track.volume_db, self.track.pan = d.get("volume_db", 0), d.get("pan", 0)
        for slider, value in ((self.vol, self.track.volume_db * 10), (self.pan, self.track.pan * 100)):
            slider.blockSignals(True)
            slider.setValue(int(value))
            slider.blockSignals(False)
        self.vol_lbl.setText(f"{self.track.volume_db:+.1f}")
        self.state.set_current_track(self.track.id)
        self.kind.set_track(self.track)
        self.state.vocal_layer_changed.emit(self.track.id)
        self.state.status.emit(f"{r} · Choose Enhance for vocal treatments")
        self.state.track_params.emit(self.track.id)

    def _auto(self, v):
        self.track.show_automation = v
        if v:
            label = AUTOMATION_LABELS[self.track.automation_lane]
            self.state.status.emit(f"{label} automation · Click to add, drag to move, right-click to remove.")
        self.state.view_changed.emit()

    def _select_envelope(self, lane):
        self.track.automation_lane = lane
        self.state.set_current_track(self.track.id)
        if self.au.isChecked():
            self._auto(True)
        else:
            self.au.setChecked(True)

    def _clear_envelope(self):
        lane = self.track.automation_lane
        if not self.track.envelope_points(lane):
            return
        self.state.push_undo(f"Clear {AUTOMATION_LABELS[lane].lower()} envelope")
        self.track.set_envelope(lane, [])
        if lane == "volume":
            self.state.modified([self.track.id])
        else:
            self.state.track_params.emit(self.track.id)
            self.state.view_changed.emit()

    def _fx(self, v):
        self.state.push_undo(f"{'Enable' if v else 'Bypass'} {self.track.name} effects")
        self.track.fx_bypass = not v
        self.state.modified([self.track.id])

    def _vol(self, v):
        self.track.volume_db = v / 10.0
        self.vol_lbl.setText(f"{self.track.volume_db:+.1f}")
        self.state.track_params.emit(self.track.id)

    def _pan(self, v):
        self.track.pan = v / 100.0
        self.state.track_params.emit(self.track.id)


class Lanes(QWidget):
    """Draws and edits clips for all tracks."""

    def __init__(self, state, view, waves, parent=None):
        super().__init__(parent)
        self.state, self.view, self.waves = state, view, waves
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._drag = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._cache = None
        self._dirty = True
        view.changed.connect(self.invalidate)
        state.view_changed.connect(self.invalidate)
        state.playhead_moved.connect(lambda *_: self.update())
        state.selection_changed.connect(self.invalidate)
        state.project_replaced.connect(self._cancel_drag)
        self.context_menu_cb = None

    def _cancel_drag(self):
        self._drag = None

    def _current_drag(self):
        d = self._drag
        if d and (track := d.get("track")) is not None:
            project = self.state.project
            # Undo, a project switch or a shortcut can remove the object the
            # mouse pressed before Qt sends the next move or release.
            if (not project or project.track(track.id) is not track
                    or ("clip" in d and d["clip"] not in track.clips)):
                self._cancel_drag()
        return self._drag

    def invalidate(self):
        self._dirty = True
        self.update()

    def refresh_height(self):
        p = self.state.project
        h = sum(t.height for t in p.tracks) if p else 0
        self.setFixedHeight(max(h, 10))

    # ---------------------------------------------------------- geometry
    def rows(self):
        y = 0
        for t in self.state.project.tracks:
            yield t, y, t.height
            y += t.height

    def track_at(self, y):
        for t, ty, th in self.rows():
            if ty <= y < ty + th:
                return t, ty, th
        return None, 0, 0

    def hit(self, x, y):
        t, ty, th = self.track_at(y)
        if t is None:
            return None, None, None
        s = self.view.s_of(x)
        for c in reversed(t.clips):
            x0, x1 = self.view.x_of(c.start), self.view.x_of(c.end)
            if x0 - 2 <= x <= x1 + 2:
                local_y = y - ty
                if local_y < 14:
                    near_in = abs(x - (x0 + c.fade_in / self.view.spp))
                    near_out = abs(x - (x1 - c.fade_out / self.view.spp))
                    if min(near_in, near_out) < 7:
                        # A partial fade can fill the fragment. Prefer its
                        # active handle over the empty one at the same pixel.
                        outgoing = near_out < near_in or (near_out == near_in and c.fade_out and not c.fade_in)
                        return t, c, "fadeout" if outgoing else "fadein"
                if x - x0 < EDGE_PX:
                    return t, c, "left"
                if x1 - x < EDGE_PX:
                    return t, c, "right"
                return t, c, "body"
        return t, None, None

    def _snap(self, s, force=False):
        p = self.state.project
        if not (self.state.snap or force):
            return s
        step, div = _grid_step(p, self.view.spp)
        off = p.beat_offset_s * p.sr
        return max(0, int(round((s - off) / step) * step + off))

    # ---------------------------------------------------------- painting
    def paintEvent(self, e):
        from PySide6.QtGui import QPixmap
        dpr = self.devicePixelRatioF()
        size = self.size()
        if (self._dirty or self._cache is None or self._cache.size() != size * dpr):
            pm = QPixmap(size * dpr)
            pm.setDevicePixelRatio(dpr)
            cp = QPainter(pm)
            self._paint_body(cp)
            cp.end()
            self._cache = pm
            self._dirty = False
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        proj = self.state.project
        if proj:
            v = self.view
            rp = self.state.record_preview
            if rp:
                for t, ty, th in self.rows():
                    if t.id == rp[0]:
                        p.fillRect(QRectF(v.x_of(rp[1]), ty + 2, rp[2] / v.spp, th - 4), QColor(224, 72, 72, 110))
            x = v.x_of(self.state.playhead)
            p.setPen(QPen(QColor(theme.RED), 1.5))
            p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        p.end()

    def _paint_body(self, p):
        proj = self.state.project
        p.fillRect(self.rect(), QColor(theme.BG))
        if not proj:
            return
        v = self.view
        w = self.width()
        clip_rect = self.rect()
        step, div = _grid_step(proj, v.spp)
        off = proj.beat_offset_s * proj.sr
        bar = proj.samples_per_beat() * proj.time_sig
        for i, (t, ty, th) in enumerate(self.rows()):
            if ty > clip_rect.bottom() or ty + th < clip_rect.top():
                continue
            cur = t.id == self.state.current_track
            p.fillRect(QRectF(0, ty, w, th), QColor(theme.LANE_B if i % 2 else theme.LANE_A) if not cur else QColor(theme.LANE_CUR))
            # grid
            k0 = int(math.floor((v.x0 - off) / step))
            k1 = int(math.ceil((v.s_of(w) - off) / step))
            if k1 - k0 < 2000:
                for k in range(k0, k1 + 1):
                    s = off + k * step
                    x = v.x_of(s)
                    is_bar = abs(((s - off) / bar) - round((s - off) / bar)) < 1e-6
                    p.setPen(QPen(QColor(theme.GRID_BAR if is_bar else theme.GRID_BEAT), 1))
                    p.drawLine(QPointF(x, ty), QPointF(x, ty + th))
            p.setPen(QPen(QColor(theme.LANE_LINE), 1))
            p.drawLine(QPointF(0, ty + th - 1), QPointF(w, ty + th - 1))
            for c in t.clips:
                self._paint_clip(p, t, c, ty, th, w)
            if self.state.show_breaths and t.breath_regions:
                for r in t.breath_regions:
                    x0, x1 = v.x_of(r[0]), v.x_of(r[1])
                    if x1 < 0 or x0 > w:
                        continue
                    on = r[2] if len(r) > 2 else True
                    p.fillRect(QRectF(x0, ty + th - 14, max(2, x1 - x0), 10),
                               QColor(255, 159, 67, 200) if on else QColor(120, 120, 120, 120))
            for throw in t.throws:
                x0, x1 = v.x_of(throw["start"]), v.x_of(throw["end"])
                if x1 < 0 or x0 > w:
                    continue
                col = {"delay": QColor(176, 108, 255, 210), "reverb": QColor(46, 196, 182, 210),
                       "reverse": QColor(255, 122, 168, 210)}.get(throw.get("kind"), QColor(176, 108, 255, 210))
                p.fillRect(QRectF(x0, ty + 16, max(3, x1 - x0), 6), col)
                p.setPen(col)
                p.setFont(QFont("Segoe UI", 7, QFont.Bold))
                p.drawText(QPointF(x0 + 2, ty + 31), {"delay": "DLY THROW", "reverb": "VERB THROW",
                                                      "reverse": "REV SWELL"}.get(throw.get("kind"), "THROW"))
            if t.kind == "reference":
                p.fillRect(QRectF(0, ty, w, th), QColor(240, 180, 41, 18))
            if t.envelope_points(t.automation_lane) or t.show_automation:
                self._paint_automation(p, t, ty, th, w)
            # selection
            if self.state.has_range and (not self.state.sel_tracks or t.id in self.state.sel_tracks):
                a, b = self.state.range()
                accent = QColor(theme.BLUE)
                accent.setAlpha(55)
                p.fillRect(QRectF(v.x_of(a), ty, (b - a) / v.spp, th), accent)
        loop = self.state.preview_loop or proj.loop
        if loop:
            a, b = v.x_of(loop[0]), v.x_of(loop[1])
            accent = QColor(theme.LIME if self.state.preview_loop else theme.BLUE)
            accent.setAlpha(160)
            p.setPen(QPen(accent, 1, Qt.DashLine))
            p.drawLine(QPointF(a, 0), QPointF(a, self.height()))
            p.drawLine(QPointF(b, 0), QPointF(b, self.height()))
        for m in proj.markers:
            x = v.x_of(m.pos)
            p.setPen(QPen(QColor(240, 180, 41, 140), 1, Qt.DotLine))
            p.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    @staticmethod
    def _db_to_y(db, ty, th, lane="volume"):
        floor = -40.0 if lane == "volume" else -60.0
        return ty + 6 + (th - 12) * (1 - (min(max(db, floor), 6.0) - floor) / (6.0 - floor))

    @staticmethod
    def _y_to_db(y, ty, th, lane="volume"):
        floor = -40.0 if lane == "volume" else -60.0
        return float(np.clip((1 - (y - ty - 6) / max(th - 12, 1)) * (6.0 - floor) + floor, floor, 6.0))

    def _paint_automation(self, p, t, ty, th, w):
        v = self.view
        lane = t.automation_lane
        pts = sorted(t.envelope_points(lane))
        col = QColor({"volume": theme.AMBER, "reverb": theme.BLUE, "delay": theme.TEAL}[lane])
        col.setAlpha(230 if t.show_automation else 110)
        if t.show_automation:
            p.fillRect(QRectF(5, ty + th - 24, 106, 17), QColor(theme.SCREEN))
            p.setPen(col)
            p.setFont(QFont("Segoe UI", 8))
            p.drawText(QPointF(10, ty + th - 12), AUTOMATION_LABELS[lane])
        p.setPen(QPen(col, 1.6))
        if not pts:
            db = 0.0 if lane == "volume" else t.sends.get(lane, -60.0)
            y = self._db_to_y(db, ty, th, lane)
            p.setPen(QPen(col, 1, Qt.DashLine))
            p.drawLine(QPointF(0, y), QPointF(w, y))
            return
        path = QPainterPath()
        path.moveTo(0, self._db_to_y(pts[0][1], ty, th, lane))
        for s_, db in pts:
            path.lineTo(v.x_of(s_), self._db_to_y(db, ty, th, lane))
        path.lineTo(w, self._db_to_y(pts[-1][1], ty, th, lane))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        if t.show_automation:
            p.setBrush(col)
            for s_, db in pts:
                p.drawEllipse(QPointF(v.x_of(s_), self._db_to_y(db, ty, th, lane)), 4, 4)
            p.setBrush(Qt.NoBrush)

    def _auto_point_at(self, points, lane, ty, th, x, y):
        for i, (s_, db) in enumerate(points):
            if abs(self.view.x_of(s_) - x) < 7 and abs(self._db_to_y(db, ty, th, lane) - y) < 7:
                return i
        return None

    def _commit_envelope(self, track, lane, points):
        track.set_envelope(lane, sorted(dict(points).items()))
        if lane == "volume":
            self.state.modified([track.id])
        else:
            self.state.track_params.emit(track.id)
            self.state.view_changed.emit()

    def _paint_clip(self, p, t, c, ty, th, w):
        from PySide6.QtGui import QLinearGradient
        v = self.view
        x0, x1 = v.x_of(c.start), v.x_of(c.end)
        if x1 < 0 or x0 > w:
            return
        sel = c.id in self.state.selected_clips
        tname = theme.current_theme()
        base = QColor(theme.LIME if c.is_comp else t.color)
        r = QRectF(x0, ty + 2, max(2.0, x1 - x0), th - 5)
        rad = 7.0 if tname == "glass" else (5.0 if tname == "detailed" else 3.5)
        if tname == "glass":
            grad = QLinearGradient(0, r.top(), 0, r.bottom())
            c_top = QColor(base); c_top.setAlpha(88 if not c.muted else 26)
            c_bot = QColor(base.darker(150)); c_bot.setAlpha(46 if not c.muted else 16)
            grad.setColorAt(0.0, c_top)
            grad.setColorAt(1.0, c_bot)
            p.setBrush(grad)
            edge = QColor("#ffffff") if sel else QColor(base.lighter(135))
            if not sel:
                edge.setAlpha(155)
            p.setPen(QPen(edge, 1.7 if sel else 1.0))
            p.drawRoundedRect(r, rad, rad)
            if not c.muted and r.width() > 8:
                hi = QColor(255, 255, 255, 58)
                p.setPen(QPen(hi, 1.0))
                p.drawLine(QPointF(r.left() + rad, r.top() + 1.0), QPointF(r.right() - rad, r.top() + 1.0))
        elif tname == "detailed":
            grad = QLinearGradient(0, r.top(), 0, r.bottom())
            c_top = QColor(base.darker(140)); c_top.setAlpha(82 if not c.muted else 25)
            c_bot = QColor(base.darker(240)); c_bot.setAlpha(68 if not c.muted else 20)
            grad.setColorAt(0.0, c_top)
            grad.setColorAt(1.0, c_bot)
            p.setBrush(grad)
            p.setPen(QPen(QColor(theme.LIME) if sel else base.darker(120), 1.6 if sel else 1.1))
            p.drawRoundedRect(r, rad, rad)
        else:
            body = QColor(base)
            body.setAlpha(48 if not c.muted else 18)
            p.setPen(QPen(QColor("#ffffff") if sel else base.darker(130), 1.5 if sel else 1.0))
            p.setBrush(body)
            p.drawRoundedRect(r, rad, rad)
        # waveform
        try:
            mins, maxs, mono = self.waves.peaks(self.state.project.pool, c.file_id)
        except Exception:
            return
        vx0 = max(0, int(x0))
        vx1 = min(w, int(math.ceil(x1)))
        if vx1 <= vx0:
            return
        xs = np.arange(vx0, vx1)
        src = (v.x0 + xs * v.spp - c.start + c.src_in)
        g = float(dsp.db_to_lin(c.gain_db))
        mid = ty + 2 + (th - 5) / 2
        amp = (th - 18) / 2
        if v.spp >= BASE_SPB:
            if len(mins) == 0:
                return
            b0 = np.clip((src / BASE_SPB).astype(np.int64), 0, len(mins) - 1)
            lo = np.minimum.reduceat(mins, b0)
            hi = np.maximum.reduceat(maxs, b0)
        else:
            si = np.clip(src.astype(np.int64), 0, len(mono) - 1)
            se = np.clip((src + max(v.spp, 1)).astype(np.int64), 1, len(mono))
            lo = np.array([mono[a:b].min() if b > a else mono[a] for a, b in zip(si, se)])
            hi = np.array([mono[a:b].max() if b > a else mono[a] for a, b in zip(si, se)])
        lo = np.clip(lo * g, -1, 1)
        hi = np.clip(hi * g, -1, 1)
        wave = QColor(base.lighter(150))
        if c.muted:
            wave = QColor("#555")
        p.setPen(QPen(wave, 1))
        lines = [QLineF(float(x), mid - float(h_) * amp, float(x), mid - float(l_) * amp)
                 for x, l_, h_ in zip(xs, lo, hi)]
        p.drawLines(lines)
        # The uppermost take owns its title strip even when clip bodies remain translucent.
        header_start, header_end = max(0, x0 + 1), min(w, x1 - 1)
        if header_end > header_start:
            p.fillRect(QRectF(header_start, ty + 3, header_end - header_start, 14),
                       base.darker(370) if not c.muted else QColor(theme.SCREEN))
        # fades
        p.setPen(QPen(QColor("#ffffff"), 1))
        if c.fade_in:
            fx = x0 + c.fade_in / v.spp
            p.drawLine(QPointF(x0, ty + th - 4), QPointF(fx, ty + 3))
        if c.fade_out:
            fx = x1 - c.fade_out / v.spp
            p.drawLine(QPointF(fx, ty + 3), QPointF(x1, ty + th - 4))
        p.fillRect(QRectF(x0 + c.fade_in / v.spp - 3, ty + 3, 6, 6), QColor("#ffffff"))
        p.fillRect(QRectF(x1 - c.fade_out / v.spp - 3, ty + 3, 6, 6), QColor("#ffffff"))
        room = int(header_end - header_start) - 15
        if room > 30:
            p.setPen(QColor("#ffffff"))
            p.setFont(QFont("Segoe UI", 8))
            take = f"  (take {c.take})" if c.take > 1 and not c.is_comp else ""
            label = c.name + take + ("  [muted]" if c.muted else "")
            label = p.fontMetrics().elidedText(label, Qt.ElideRight, room)
            p.drawText(QRectF(header_start + 8, ty + 3, room, 14), Qt.AlignLeft | Qt.AlignVCenter, label)

    # ---------------------------------------------------------- mouse
    def mousePressEvent(self, e):
        proj = self.state.project
        if not proj:
            return
        x, y = e.position().x(), e.position().y()
        t, c, zone = self.hit(x, y)
        if t is not None:
            self.state.set_current_track(t.id)
        if t is not None and t.show_automation and not (e.modifiers() & Qt.ControlModifier):
            _, ty, th = self.track_at(y)
            lane = t.automation_lane
            points = sorted([list(pt) for pt in t.envelope_points(lane)])
            i = self._auto_point_at(points, lane, ty, th, x, y)
            if e.button() == Qt.RightButton:
                if i is not None:
                    self.state.push_undo("Delete automation point")
                    points.pop(i)
                    self._commit_envelope(t, lane, points)
                return
            if e.button() == Qt.LeftButton:
                existing = i is not None
                if i is None:
                    self.state.push_undo(f"{AUTOMATION_LABELS[lane]} automation")
                    i = len(points)
                    points.append([max(0, int(self.view.s_of(x))), self._y_to_db(y, ty, th, lane)])
                    t.set_envelope(lane, points)
                self._drag = dict(mode="auto", track=t, lane=lane, points=points, idx=i, ty=ty, th=th,
                                  started=True, x0=x, y0=y, moving=[], pending=existing)
                self.invalidate()
                return
        if e.button() == Qt.RightButton:
            if self.context_menu_cb:
                self.context_menu_cb(e.globalPosition().toPoint(), t, c, self.view.s_of(x))
            return
        if e.button() != Qt.LeftButton:
            return
        s = self.view.s_of(x)
        ctrl = bool(e.modifiers() & Qt.ControlModifier)
        shift = bool(e.modifiers() & Qt.ShiftModifier)
        if c is not None and not (shift and not ctrl and zone == "body"):
            # Cut and Delete give a time range priority. Never leave an older
            # range (including Select All) armed behind the clicked clip.
            self.state.sel_end = self.state.sel_start
            self.state.sel_tracks.clear()
            if ctrl:
                self.state.selected_clips ^= {c.id}
                if c.id not in self.state.selected_clips:
                    self._cancel_drag()
                    self.state.selection_changed.emit()
                    return
            elif c.id not in self.state.selected_clips:
                self.state.selected_clips = {c.id}
            moving = []
            for tr in proj.tracks:
                for cc in tr.clips:
                    if cc.id in self.state.selected_clips:
                        moving.append((tr, cc, cc.start))
            self._drag = dict(mode=zone, track=t, clip=c, s0=s, x0=x, y0=y, started=False,
                              orig=(c.start, c.length, c.src_in), moving=moving,
                              fades=(c.fade_curve("fade_in"), c.fade_curve("fade_out")))
            self.state.selection_changed.emit()
        else:
            self.state.selected_clips = set()
            start = self._snap(s) if self.state.snap else max(0, s)
            if shift and self.state.has_range:
                if t:
                    self.state.sel_tracks.add(t.id)
                a, b = self.state.range()
                anchor = a if abs(s - b) < abs(s - a) else b
                self._drag = dict(mode="select", anchor=anchor, started=True, x0=x)
                self.state.sel_start, self.state.sel_end = anchor, start
            else:
                self.state.sel_tracks = {t.id} if t else set()
                self._drag = dict(mode="select", anchor=start, started=False, x0=x, track=t)
                self.state.sel_start = self.state.sel_end = start
            self.state.set_playhead(start)
            self.state.selection_changed.emit()
        self.invalidate()

    def mouseMoveEvent(self, e):
        x, y = e.position().x(), e.position().y()
        d = self._current_drag()
        if d is None:
            t, c, zone = self.hit(x, y)
            cur = {"left": Qt.SizeHorCursor, "right": Qt.SizeHorCursor, "fadein": Qt.PointingHandCursor,
                   "fadeout": Qt.PointingHandCursor, "body": Qt.OpenHandCursor}.get(zone, Qt.IBeamCursor)
            self.setCursor(cur)
            return
        if not d["started"]:
            if abs(x - d["x0"]) < 3:
                if d["mode"] != "body" or len(d["moving"]) != 1 or abs(y - d["y0"]) < 3:
                    return
                target, _, _ = self.track_at(y)
                if target is None or target is d["track"] or target.kind != d["track"].kind:
                    return
            d["started"] = True
            if d["mode"] != "select":
                self.state.push_undo({"body": "Move clip", "left": "Trim clip", "right": "Trim clip"}.get(d["mode"], "Fade"))
        s = self.view.s_of(x)
        proj = self.state.project
        if d["mode"] == "auto":
            point = [max(0, int(s)), self._y_to_db(y, d["ty"], d["th"], d["lane"])]
            if d["pending"]:
                # Merely clicking an existing handle must not clear Redo or
                # replace its exact level with a rounded screen coordinate.
                if (x, y) == (d["x0"], d["y0"]) or point == d["points"][d["idx"]]:
                    return
                d["pending"] = False
                self.state.push_undo(f"{AUTOMATION_LABELS[d['lane']]} automation")
                d["track"].set_envelope(d["lane"], d["points"])
            d["points"][d["idx"]] = point
            self.invalidate()
            return
        if d["mode"] == "select":
            self.state.sel_end = self._snap(s) if self.state.snap else max(0, s)
            t, _, _ = self.track_at(y)
            if t is not None:
                if e.modifiers() & Qt.ShiftModifier or not d.get("track"):
                    self.state.sel_tracks.add(t.id)
                else:
                    # Select the actual rectangle, even if the pointer jumped
                    # across lanes or the user dragged back to narrow it.
                    ids = [lane.id for lane in proj.tracks]
                    first, last = sorted((ids.index(d["track"].id), ids.index(t.id)))
                    self.state.sel_tracks = set(ids[first:last + 1])
            self.state.selection_changed.emit()
            return
        c = d["clip"]
        st, ln, si = d["orig"]
        delta = s - d["s0"]
        if d["mode"] == "body":
            new_start = max(0, st + delta)
            if abs(x - d["x0"]) < 3:
                new_start = st  # transferring lanes alone must not quantize the take
            elif self.state.snap and not (e.modifiers() & Qt.AltModifier):
                new_start = max(0, self._snap(new_start))
            dd = max(new_start - st, -min(s_orig for _, _, s_orig in d["moving"]))
            for tr, cc, s_orig in d["moving"]:
                cc.start = s_orig + dd
            # vertical move to another track of the same kind
            t2, _, _ = self.track_at(y)
            if t2 is not None and t2 is not d["track"] and t2.kind == d["track"].kind and len(d["moving"]) == 1:
                d["track"].clips.remove(c)
                t2.clips.append(c)
                self.state.modified([d["track"].id])
                d["track"] = t2
                self.state.set_current_track(t2.id)
        elif d["mode"] == "left":
            ns = self._snap(st + delta) if self.state.snap else st + delta
            dd = int(np.clip(ns - st, -min(si, st), max(0, ln - 64)))
            c.start, c.src_in, c.length = st + dd, si + dd, ln - dd
        elif d["mode"] == "right":
            ne = self._snap(st + ln + delta) if self.state.snap else st + ln + delta
            src_len = len(proj.pool.get(c.file_id))
            c.length = int(np.clip(ne - st, min(64, ln), max(ln, src_len - si)))
        elif d["mode"] == "fadein":
            c.fade_in = int(np.clip(s - c.start, 0, max(0, c.length - c.fade_out)))
            c.fade_in_curve = None
        elif d["mode"] == "fadeout":
            c.fade_out = int(np.clip(c.end - s, 0, max(0, c.length - c.fade_in)))
            c.fade_out_curve = None
        if d["mode"] in ("left", "right"):
            c.set_fade_window("fade_in", *d["fades"][0])
            c.set_fade_window("fade_out", *d["fades"][1])
        self.invalidate()

    def mouseReleaseEvent(self, e):
        d = self._current_drag()
        self._drag = None
        if d is None:
            return
        if d["mode"] == "auto":
            if d["pending"]:
                return
            points = d["points"]
            moved = points.pop(d["idx"])
            self._commit_envelope(d["track"], d["lane"], [*points, moved])
            return
        if d["mode"] == "select":
            if not d["started"] and not (e.modifiers() & Qt.ShiftModifier):
                self.state.sel_end = self.state.sel_start
            a, b = self.state.range()
            self.state.sel_start, self.state.sel_end = a, b
            self.state.selection_changed.emit()
        elif d["started"]:
            ids = {d["track"].id} | {tr.id for tr, _, _ in d["moving"]}
            self.state.modified(list(ids))

    def mouseDoubleClickEvent(self, e):
        t, c, zone = self.hit(e.position().x(), e.position().y())
        if c is not None:
            self.state.sel_start, self.state.sel_end = c.start, c.end
            self.state.sel_tracks = {t.id}
            self.state.selection_changed.emit()

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        dx = e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            anchor = self.view.s_of(e.position().x())
            f = 0.8 if dy > 0 else 1.25
            new_spp = self.view.spp * f
            self.view.set(spp=new_spp, x0=anchor - e.position().x() * max(1.0, min(new_spp, 200000.0)))
            e.accept()
        elif e.modifiers() & (Qt.ShiftModifier | Qt.AltModifier) or abs(dx) > abs(dy):
            amt = dx if abs(dx) > abs(dy) else dy
            self.view.set(x0=self.view.x0 - amt / 120 * 80 * self.view.spp)
            e.accept()
        else:
            e.ignore()


class TimelineArea(QWidget):
    """Ruler + (headers | lanes) in a vertical scroll area + horizontal scrollbar."""

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.state = state
        self.view = View()
        self.waves = WaveCache()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        top = QHBoxLayout()
        top.setSpacing(0)
        corner = QLabel("  TRACKS")
        corner.setFixedSize(HEADER_W, RULER_H)
        corner.setObjectName("tracksCorner")
        corner.setFont(theme.legend_font(8))
        self.corner = corner
        top.addWidget(corner)
        self.ruler = Ruler(state, self.view)
        top.addWidget(self.ruler, 1)
        lay.addLayout(top)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.inner = QWidget()
        h = QHBoxLayout(self.inner)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.header_col = QWidget()
        self.header_col.setFixedWidth(HEADER_W)
        self.header_lay = QVBoxLayout(self.header_col)
        self.header_lay.setContentsMargins(0, 0, 0, 0)
        self.header_lay.setSpacing(0)
        self.lanes = Lanes(state, self.view, self.waves)
        h.addWidget(self.header_col, 0, Qt.AlignTop)
        h.addWidget(self.lanes, 1, Qt.AlignTop)
        self.scroll.setWidget(self.inner)
        lay.addWidget(self.scroll, 1)
        self.hbar = QScrollBar(Qt.Horizontal)
        self.hbar.valueChanged.connect(self._hbar)
        lay.addWidget(self.hbar)
        self.empty_hint = QLabel(
            "Drop a beat and vocals here, or use  File > Import Beat  /  Import Vocal.\n"
            "Arm a vocal track (●) and press R to record over the beat.", self)
        self.empty_hint.setObjectName("muted")
        self.empty_hint.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.empty_hint.move(HEADER_W + 30, RULER_H + 40)
        self.empty_hint.raise_()
        self.setAcceptDrops(True)
        self.view.changed.connect(self._sync_bar)
        state.tracks_changed.connect(self.rebuild)
        state.project_replaced.connect(self.rebuild)
        state.selected_track_changed.connect(lambda *_: self._restyle_headers())
        self.headers = []
        self.drop_cb = None
        self.hint_suppressed = False   # the main window's welcome card replaces the hint

    def rebuild(self):
        before = {hd.track.id for hd in self.headers if getattr(hd, "track", None) is not None}
        for hd in self.headers:
            hd.setParent(None)
            hd.deleteLater()
        self.headers = []
        while self.header_lay.count():
            it = self.header_lay.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        p = self.state.project
        if p:
            for t in p.tracks:
                hd = TrackHeader(self.state, t)
                self.header_lay.addWidget(hd)
                self.headers.append(hd)
        self.header_lay.addStretch(1)
        # new track(s) fade in; a freshly opened song cascades its headers in. Opening a song rebuilds
        # several times in a row, so collect the new ids and animate once, after the rebuilds settle.
        pend = getattr(self, "_fresh_ids", None)
        if pend is None:
            pend = self._fresh_ids = {}
        for hd in self.headers:
            if hd.track.id not in before and hd.track.id not in pend:
                pend[hd.track.id] = not before
        for hd in self.headers:
            if hd.track.id in pend and glass.dur(1):
                glass.hide_until_reveal(hd)
        if pend and not getattr(self, "_fresh_timer_on", False):
            self._fresh_timer_on = True
            QTimer.singleShot(80, self._reveal_fresh)
        self.lanes.refresh_height()
        self.header_col.setFixedHeight(max(self.lanes.height(), 10))
        self.empty_hint.setVisible((not p or not any(t.clips for t in p.tracks)) and not self.hint_suppressed)
        self.empty_hint.raise_()
        self._sync_bar()
        self.lanes.invalidate()
        self.ruler.update()

    def _reveal_fresh(self):
        self._fresh_timer_on = False
        pend, self._fresh_ids = self._fresh_ids, {}
        hs = [hd for hd in self.headers if hd.track.id in pend]
        glass.stagger_in(hs, step_ms=35 if len(hs) > 1 else 0, ms=240, slide=0)

    def _restyle_headers(self):
        for hd in self.headers:
            hd._apply_style()
        self.lanes.invalidate()

    def sync_headers(self):
        """Reflect volume/pan/mute/solo changes made elsewhere (e.g. the mixer)."""
        for hd in self.headers:
            t = hd.track
            for w, val in ((hd.vol, int(t.volume_db * 10)), (hd.pan, int(t.pan * 100))):
                if w.value() != val:
                    w.blockSignals(True)
                    w.setValue(val)
                    w.blockSignals(False)
            hd.vol_lbl.setText(f"{t.volume_db:+.1f}")
            for b, val in ((hd.m, t.mute), (hd.s, t.solo)):
                if b.isChecked() != val:
                    b.blockSignals(True)
                    b.setChecked(val)
                    b.blockSignals(False)

    def _sync_bar(self):
        p = self.state.project
        total = (p.length if p else 0) + (p.sr * 30 if p else 0)
        vis = self.lanes.width() * self.view.spp
        self.hbar.blockSignals(True)
        self.hbar.setRange(0, int(max(0, total - vis) / 100))
        self.hbar.setPageStep(int(vis / 100))
        self.hbar.setValue(int(self.view.x0 / 100))
        self.hbar.blockSignals(False)
        if p:
            self.empty_hint.setVisible(not any(t.clips for t in p.tracks) and not self.hint_suppressed)

    def _hbar(self, v):
        self.view.set(x0=v * 100)

    def zoom(self, factor, anchor=None):
        anchor = self.state.playhead if anchor is None else anchor
        ax = self.view.x_of(anchor)
        new = self.view.spp * factor
        new = min(max(new, 1.0), 200000.0)
        self.view.set(spp=new, x0=anchor - ax * new)

    def zoom_fit(self):
        p = self.state.project
        if not p:
            return
        L = max(p.length, p.sr * 10)
        self.view.set(spp=L / max(self.lanes.width() - 20, 100), x0=0)

    def follow(self, pos):
        if not self.view.follow:
            return
        w = self.lanes.width()
        x = self.view.x_of(pos)
        if x > w * 0.9 or x < 0:
            self.view.set(x0=pos - w * 0.1 * self.view.spp)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._sync_bar()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if files and self.drop_cb:
            pos = self.lanes.mapFrom(self, e.position().toPoint())
            t, _, _ = self.lanes.track_at(pos.y())
            self.drop_cb(files, t, max(0, self.view.s_of(pos.x())))
