"""Interactive Beat Maker Piano Roll: edit Melody, Chords, Counter-Melody & 808/Bass notes with ghost layers."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QFont, QLinearGradient
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QToolButton,
    QCheckBox, QFrame, QDialog, QMenu, QButtonGroup, QScrollBar,
)

from . import theme
from ..core import analysis
from ..core.beatgen import engine as E, theory as T

try:
    import sounddevice as sd  # type: ignore
except Exception:  # pragma: no cover
    sd = None

MELODIC_PARTS = ("melody", "chords", "counter", "bass")
KEY_W = 46
HDR_H = 22


def _preview_audio(a, sr=44100):
    if sd is not None and a is not None and len(a):
        try:
            sd.stop()
            sd.play(np.clip(a, -1.0, 1.0), sr)
        except Exception:
            pass


class BeatPianoRollCanvas(QWidget):
    """Theme-reactive QPainter piano roll with scale shading, ghost stems, drag/resize & 808 glide badges."""
    notes_edited = Signal(str)      # part name

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(250)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.plan: dict | None = None
        self.preview = None
        self.part: str = "melody"
        self.snap_scale: bool = True
        self.show_ghosts: bool = True
        self.notes_by_part: dict[str, list[list]] = {p: [] for p in MELODIC_PARTS}
        self.lo_midi: int = 48
        self.hi_midi: int = 76
        self.view_bar0: float = 0.0
        self.visible_bars: int = 4
        self._hover_idx: int = -1
        self._hover_edge: bool = False
        self._drag = None           # ("move"|"resize", idx, start_pos, orig_note)

    # ------------------------------------------------------------------ data
    def load_plan(self, plan: dict, part: str | None = None):
        self.plan = plan
        if part in MELODIC_PARTS:
            self.part = part
        for p in MELODIC_PARTS:
            raw = plan.get(p) or []
            if p == "bass":
                self.notes_by_part[p] = [
                    [float(nt[0]), float(nt[1]), int(nt[2]), int(nt[3]), nt[4] if len(nt) > 4 else None]
                    for nt in raw
                ]
            else:
                self.notes_by_part[p] = [
                    [float(nt[0]), float(nt[1]), int(nt[2]), int(nt[3])]
                    for nt in raw
                ]
        self.visible_bars = min(4, int(plan.get("loop_bars", 4)))
        self.view_bar0 = 0.0
        self._drag = None
        self._hover_idx = -1
        self._fit_vertical()
        self.update()

    def set_part(self, part: str):
        if part in MELODIC_PARTS:
            self.part = part
            self._hover_idx = -1
            self._fit_vertical()
            self.update()

    def _fit_vertical(self):
        cur = self.notes_by_part.get(self.part) or []
        if cur:
            ms = [nt[2] for nt in cur]
            lo, hi = min(ms) - 5, max(ms) + 5
        elif self.part == "bass":
            lo, hi = 28, 52
        elif self.part == "chords":
            lo, hi = 45, 74
        else:
            lo, hi = 55, 82
        if hi - lo < 16:
            mid = (lo + hi) // 2
            lo, hi = mid - 8, mid + 8
        self.lo_midi = max(21, int(lo))
        self.hi_midi = min(108, int(hi))

    def export_tuples(self, part: str | None = None) -> list[tuple]:
        p = part or self.part
        items = sorted(self.notes_by_part.get(p) or [], key=lambda x: (x[0], x[2]))
        # Generated articulations and vocal joins use up to five decimal
        # places. Editing one note should leave all other boundaries intact.
        return [(round(t, 5), round(d, 5), m, v, *extra) for t, d, m, v, *extra in items]

    # ------------------------------------------------------------------ geometry
    def _total_steps(self) -> int:
        return int((self.plan or {}).get("loop_bars", 4)) * 16

    def _vis_steps(self) -> float:
        return float(max(16, self.visible_bars * 16))

    def _s0(self) -> float:
        return self.view_bar0 * 16.0

    def X(self, step: float) -> float:
        w = max(1.0, self.width() - KEY_W - 6)
        return KEY_W + (step - self._s0()) / self._vis_steps() * w

    def S(self, x: float) -> float:
        w = max(1.0, self.width() - KEY_W - 6)
        return self._s0() + (x - KEY_W) / w * self._vis_steps()

    def _row_h(self) -> float:
        n_rows = max(1, self.hi_midi - self.lo_midi + 1)
        return max(6.0, (self.height() - HDR_H - 4) / n_rows)

    def Y(self, midi: float) -> float:
        rh = self._row_h()
        return HDR_H + (self.hi_midi - midi) * rh

    def M(self, y: float) -> int:
        rh = self._row_h()
        m = self.hi_midi - int((y - HDR_H) // rh)
        return max(self.lo_midi, min(self.hi_midi, m))

    def _snap_midi(self, midi: int, force_chromatic: bool = False) -> int:
        midi = max(24, min(104, int(midi)))
        if not self.snap_scale or force_chromatic or not self.plan:
            return midi
        sc = set(T.scale_notes(self.plan["root"], self.plan["scale"]))
        if midi % 12 in sc:
            return midi
        for d in range(1, 6):
            if (midi + d) % 12 in sc:
                return midi + d
            if (midi - d) % 12 in sc:
                return midi - d
        return midi

    def _note_rect(self, nt) -> QRectF:
        rh = self._row_h()
        x0 = self.X(nt[0])
        x1 = self.X(nt[0] + max(0.25, nt[1]))
        y = self.Y(nt[2])
        return QRectF(x0, y + 1.0, max(5.0, x1 - x0 - 1.0), max(5.0, rh - 2.0))

    def _hit_test(self, pos: QPointF) -> tuple[int, bool]:
        notes = self.notes_by_part.get(self.part) or []
        for idx in range(len(notes) - 1, -1, -1):
            r = self._note_rect(notes[idx])
            if r.adjusted(-2, -2, 3, 2).contains(pos):
                on_edge = pos.x() >= r.right() - min(9.0, r.width() * .3)
                return idx, on_edge
        return -1, False

    def _part_color(self, p: str) -> QColor:
        return QColor({
            "melody": theme.TEAL,
            "chords": theme.BLUE,
            "counter": theme.AMBER,
            "bass": theme.RED,
        }.get(p, theme.BLUE))

    # ------------------------------------------------------------------ paint
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(theme.SCREEN))
        if not self.plan:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Generate a beat first to edit notes in the Piano Roll")
            p.end()
            return

        root = int(self.plan["root"])
        sc_pcs = set(T.scale_notes(root, self.plan["scale"]))
        rh = self._row_h()
        s0 = self._s0()
        s1 = s0 + self._vis_steps()

        # 1. Scale-shaded pitch rows + piano key strip
        p.setFont(QFont("Segoe UI", 7))
        tname = theme.current_theme()
        scale_tint = QColor(theme.LIME if tname == "detailed" else theme.BLUE)
        scale_tint.setAlpha(20 if tname == "glass" else 14)
        root_tint = QColor(theme.AMBER)
        root_tint.setAlpha(28)

        for m in range(self.lo_midi, self.hi_midi + 1):
            y = self.Y(m)
            pc = m % 12
            is_black = pc in (1, 3, 6, 8, 10)
            row_r = QRectF(KEY_W, y, w - KEY_W, rh)
            if pc == root:
                p.fillRect(row_r, root_tint)
            elif pc in sc_pcs:
                p.fillRect(row_r, scale_tint)
            elif is_black:
                p.fillRect(row_r, QColor(0, 0, 0, 35))
            p.setPen(QPen(QColor(theme.GRID), 1))
            p.drawLine(QPointF(KEY_W, y + rh), QPointF(w, y + rh))

            # Left piano key label
            key_r = QRectF(0, y, KEY_W - 2, rh)
            p.fillRect(key_r, QColor(theme.PANEL if is_black else theme.PANEL2))
            if pc == root or pc == 0 or (rh >= 11 and pc in sc_pcs):
                p.setPen(QColor(theme.AMBER if pc == root else (theme.TEXT if pc in sc_pcs else theme.DIM)))
                p.drawText(key_r.adjusted(4, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft,
                           f"{analysis.NOTE_NAMES[pc]}{m // 12 - 1}")

        # 2. Top bar/beat ruler & vertical grid lines
        p.fillRect(QRectF(0, 0, w, HDR_H), QColor(theme.PANEL))
        p.setPen(QColor(theme.DIM))
        p.drawText(QRectF(4, 0, KEY_W - 6, HDR_H), Qt.AlignVCenter | Qt.AlignLeft, "NOTE")
        for st_i in range(int(s0), int(s1) + 1):
            x = self.X(st_i)
            if x < KEY_W:
                continue
            if st_i % 16 == 0:
                p.setPen(QPen(QColor(theme.GRID_BAR), 1.4))
                p.drawLine(QPointF(x, 0), QPointF(x, h))
                p.setPen(QColor(theme.TEXT))
                p.drawText(QRectF(x + 4, 2, 48, HDR_H - 4), Qt.AlignVCenter | Qt.AlignLeft, f"Bar {st_i // 16 + 1}")
            elif st_i % 4 == 0:
                p.setPen(QPen(QColor(theme.GRID_BEAT), 1.0))
                p.drawLine(QPointF(x, HDR_H), QPointF(x, h))
                p.setPen(QColor(theme.MUTED))
                p.drawText(QRectF(x + 3, 2, 24, HDR_H - 4), Qt.AlignVCenter | Qt.AlignLeft, f".{(st_i % 16) // 4 + 1}")
            else:
                g_col = QColor(theme.GRID)
                g_col.setAlpha(90)
                p.setPen(QPen(g_col, 0.8))
                p.drawLine(QPointF(x, HDR_H), QPointF(x, h))

        # 3. Ghost notes from inactive layers
        if self.show_ghosts:
            for gp in MELODIC_PARTS:
                if gp == self.part:
                    continue
                gc = self._part_color(gp)
                gc.setAlpha(42)
                p.setPen(Qt.NoPen)
                p.setBrush(gc)
                for nt in self.notes_by_part.get(gp) or []:
                    if nt[0] + nt[1] < s0 or nt[0] > s1 or not (self.lo_midi <= nt[2] <= self.hi_midi):
                        continue
                    p.drawRoundedRect(self._note_rect(nt), 2.5, 2.5)

        # 4. Active part notes
        base_col = self._part_color(self.part)
        notes = self.notes_by_part.get(self.part) or []
        for idx, nt in enumerate(notes):
            if nt[0] + nt[1] < s0 or nt[0] > s1 or not (self.lo_midi - 1 <= nt[2] <= self.hi_midi + 1):
                continue
            r = self._note_rect(nt)
            vel_frac = float(np.clip(nt[3] / 127.0, 0.2, 1.0))
            grad = QLinearGradient(r.topLeft(), r.bottomLeft())
            c_top = QColor(base_col).lighter(115 if idx == self._hover_idx else 104)
            c_bot = QColor(base_col).darker(135)
            c_top.setAlpha(int(155 + 95 * vel_frac))
            c_bot.setAlpha(int(145 + 95 * vel_frac))
            grad.setColorAt(0.0, c_top)
            grad.setColorAt(1.0, c_bot)
            p.setBrush(grad)
            p.setPen(QPen(QColor("#ffffff") if idx == self._hover_idx else base_col.lighter(135), 1.1))
            p.drawRoundedRect(r, 3.0, 3.0)

            # Velocity strip along bottom of note
            vw = max(2.0, (r.width() - 2.0) * vel_frac)
            p.fillRect(QRectF(r.left() + 1.0, r.bottom() - 2.5, vw, 1.8), QColor(255, 255, 255, 165))

            # 808 glide target indicator line
            if self.part == "bass" and len(nt) > 4 and nt[4] is not None and nt[4] != nt[2]:
                y_tgt = self.Y(nt[4]) + rh * 0.5
                p.setPen(QPen(QColor(theme.AMBER), 1.5, Qt.DashLine))
                p.drawLine(QPointF(r.center().x(), r.center().y()), QPointF(r.right(), y_tgt))

        p.setPen(QPen(QColor(theme.LINE_HI), 1))
        p.drawLine(QPointF(KEY_W, 0), QPointF(KEY_W, h))
        p.drawLine(QPointF(0, HDR_H), QPointF(w, HDR_H))
        p.end()

    # ------------------------------------------------------------------ interaction
    def _audition_single(self, midi: int, vel: int = 96, glide_to=None):
        note = (0., 2., int(midi), int(vel))
        if self.part == "bass":
            note += (glide_to,)
        self.audition([note])

    def audition(self, notes, *, start=0., length=None):
        if not self.plan:
            return
        if self.preview is not None:
            self.preview(self.plan, self.part, notes, start, length)
        elif sd is not None:
            audio = E.audition_notes(self.plan, self.part, notes, 44100, start=start, length=length)
            if audio is not None:
                _preview_audio(audio, 44100)

    def mouseMoveEvent(self, e):
        if not self.plan:
            return
        pos = e.position()
        if self._drag is not None:
            mode, idx, start_pos, orig = self._drag
            notes = self.notes_by_part.get(self.part) or []
            if 0 <= idx < len(notes):
                nt = notes[idx]
                fine = bool(e.modifiers() & Qt.ShiftModifier)
                chrom = bool(e.modifiers() & Qt.AltModifier)
                ds = (pos.x() - start_pos.x()) / max(1.0, self.width() - KEY_W - 6) * self._vis_steps()
                if mode == "move":
                    # A vertical pitch edit must not quantize a performed
                    # pickup. Sliding along the same row keeps chromatic notes.
                    grid = 4 if fine else 1
                    shift = round(ds*grid) / grid
                    nt[0] = max(0., min(self._total_steps()-orig[1], orig[0]+shift))
                    rows = round((start_pos.y()-pos.y())/self._row_h())
                    new_m = self._snap_midi(orig[2]+rows, force_chromatic=chrom) if rows else orig[2]
                    if new_m != nt[2]:
                        nt[2] = new_m
                        if self.part == "bass" and len(orig) > 4 and orig[4] is not None:
                            nt[4] = max(24, min(104, orig[4]+new_m-orig[2]))
                        self._audition_single(nt[2], nt[3], nt[4] if len(nt) > 4 else None)
                elif mode == "resize":
                    grid = 4 if fine else 1
                    shift = round(ds*grid) / grid
                    nt[1] = min(self._total_steps()-nt[0], max(.25, orig[1]+shift)) if shift else orig[1]
                self.update()
            return

        idx, on_edge = self._hit_test(pos)
        if idx != self._hover_idx or on_edge != self._hover_edge:
            self._hover_idx, self._hover_edge = idx, on_edge
            if idx >= 0 and on_edge:
                self.setCursor(Qt.SizeHorCursor)
            elif idx >= 0:
                self.setCursor(Qt.OpenHandCursor)
            else:
                self.setCursor(Qt.ArrowCursor)
            self.update()

    def mousePressEvent(self, e):
        if not self.plan or e.position().x() < KEY_W or e.position().y() < HDR_H:
            return
        pos = e.position()
        idx, on_edge = self._hit_test(pos)
        notes = self.notes_by_part.get(self.part)
        if e.button() == Qt.RightButton:
            if idx >= 0:
                if self.part == "bass":
                    self._bass_context_menu(e.globalPosition().toPoint(), idx)
                else:
                    notes.pop(idx)
                    self._hover_idx = -1
                    self.notes_edited.emit(self.part)
                    self.update()
            return
        if e.button() == Qt.LeftButton and idx >= 0:
            self.setCursor(Qt.ClosedHandCursor if not on_edge else Qt.SizeHorCursor)
            self._drag = ("resize" if on_edge else "move", idx, pos, list(notes[idx]))

    def mouseReleaseEvent(self, _e):
        if self._drag is not None:
            _, index, _, original = self._drag
            self._drag = None
            self.setCursor(Qt.ArrowCursor)
            if 0 <= index < len(self.notes_by_part[self.part]):
                note = self.notes_by_part[self.part][index]
                if note != original:
                    self.notes_edited.emit(self.part)
                else:
                    self._audition_single(*note[2:])
            self.update()

    def mouseDoubleClickEvent(self, e):
        if not self.plan or e.button() != Qt.LeftButton:
            return
        pos = e.position()
        if pos.x() < KEY_W or pos.y() < HDR_H:
            return
        idx, _ = self._hit_test(pos)
        notes = self.notes_by_part.get(self.part)
        if idx >= 0:
            notes.pop(idx)
            self._hover_idx = -1
            self.notes_edited.emit(self.part)
            self.update()
            return
        step = float(max(0, min(self._total_steps() - 1, int(self.S(pos.x())))))
        midi = self._snap_midi(self.M(pos.y()), force_chromatic=bool(e.modifiers() & Qt.AltModifier))
        def_ln = min(self._total_steps()-step, 4.0 if self.part in ("chords", "bass") else 2.0)
        new_nt = [step, def_ln, midi, 92, None] if self.part == "bass" else [step, def_ln, midi, 88]
        notes.append(new_nt)
        self._audition_single(midi, new_nt[3])
        self.notes_edited.emit(self.part)
        self.update()

    def wheelEvent(self, e):
        if not self.plan:
            return
        idx, _ = self._hit_test(e.position())
        dy = e.angleDelta().y()
        if idx >= 0 and dy:
            notes = self.notes_by_part[self.part]
            velocity = max(1, min(127, notes[idx][3] + (6 if dy > 0 else -6)))
            if velocity != notes[idx][3]:
                notes[idx][3] = velocity
                self._audition_single(*notes[idx][2:])
                self.notes_edited.emit(self.part)
                self.update()
            e.accept()
            return
        # Scroll pitch range vertically
        shift = 2 if dy > 0 else -2
        span = self.hi_midi - self.lo_midi
        new_lo = max(21, min(108 - span, self.lo_midi + shift))
        self.lo_midi = new_lo
        self.hi_midi = new_lo + span
        self.update()
        e.accept()

    def _bass_context_menu(self, global_pt, idx: int):
        notes = self.notes_by_part["bass"]
        if not (0 <= idx < len(notes)):
            return
        nt = notes[idx]
        m = QMenu(self)
        m.addAction("Glide: None", lambda: self._set_glide(idx, None))
        m.addAction("Glide: +12 st (Octave up)", lambda: self._set_glide(idx, min(104, nt[2] + 12)))
        m.addAction("Glide: +7 st (Fifth up)", lambda: self._set_glide(idx, min(104, nt[2] + 7)))
        m.addAction("Glide: -5 st (Fourth down)", lambda: self._set_glide(idx, max(24, nt[2] - 5)))
        m.addAction("Glide: -12 st (Octave down)", lambda: self._set_glide(idx, max(24, nt[2] - 12)))
        m.addSeparator()
        m.addAction("Delete 808 note", lambda: self._delete_note(idx))
        m.exec(global_pt)

    def _set_glide(self, idx: int, target):
        notes = self.notes_by_part["bass"]
        if 0 <= idx < len(notes):
            if notes[idx][4] == target:
                return
            notes[idx][4] = target
            self._audition_single(notes[idx][2], notes[idx][3], target)
            self.notes_edited.emit("bass")
            self.update()

    def _delete_note(self, idx: int):
        notes = self.notes_by_part.get(self.part) or []
        if 0 <= idx < len(notes):
            notes.pop(idx)
            self._hover_idx = -1
            self.notes_edited.emit(self.part)
            self.update()


class BeatPianoRollWidget(QFrame):
    """Embeddable Piano Roll workstation card for Beat Maker (with stem tabs, snap, scroll & apply)."""

    def __init__(self, on_apply_part, parent=None):
        super().__init__(parent)
        self._on_apply_part = on_apply_part
        self._dirty_parts: set[str] = set()
        self._original_notes = {}
        self._submitted_notes = {}
        self.setObjectName("glassCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(5)

        top1 = QHBoxLayout()
        top1.setSpacing(4)
        lbl = QLabel("<b>Piano Roll</b>")
        top1.addWidget(lbl)

        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self.part_btns: dict[str, QToolButton] = {}
        for p in MELODIC_PARTS:
            b = QToolButton()
            b.setText(E.PART_LABEL[p])
            b.setCheckable(True)
            if p == "melody":
                b.setChecked(True)
            b.clicked.connect(lambda _=False, pt=p: self._switch_part(pt))
            self._tab_group.addButton(b)
            self.part_btns[p] = b
            top1.addWidget(b)
        top1.addStretch(1)
        lay.addLayout(top1)

        top2 = QHBoxLayout()
        top2.setSpacing(6)
        self.snap_chk = QCheckBox("Snap to key")
        self.snap_chk.setChecked(True)
        self.snap_chk.setToolTip("Lock dragged/added notes to the beat's scale (hold Alt for chromatic)")
        self.snap_chk.toggled.connect(self._toggle_snap)
        self.ghost_chk = QCheckBox("Ghost layers")
        self.ghost_chk.setChecked(True)
        self.ghost_chk.toggled.connect(self._toggle_ghost)
        self.aud_btn = QToolButton()
        self.aud_btn.setText("Listen")
        self.aud_btn.setToolTip("Hear the visible notes with this instrument before applying edits.")
        self.aud_btn.clicked.connect(self.audition_loop)
        self.apply_btn = QPushButton("Apply notes")
        self.apply_btn.setObjectName("primary")
        self.apply_btn.setToolTip("Re-render edited stem(s) into the beat")
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self.apply_changes)
        top2.addWidget(self.snap_chk)
        top2.addWidget(self.ghost_chk)
        top2.addStretch(1)
        top2.addWidget(self.aud_btn)
        top2.addWidget(self.apply_btn)
        lay.addLayout(top2)

        hint = QLabel("Click to hear a note · Double-click empty grid to add · Drag to move · Drag right edge to resize · "
                      "Wheel on note = velocity · Right-click = delete (or set 808 glide)")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 8.5pt;")
        lay.addWidget(hint)

        self.canvas = BeatPianoRollCanvas(self)
        self.canvas.notes_edited.connect(self._mark_dirty)
        lay.addWidget(self.canvas)

        self.hbar = QScrollBar(Qt.Horizontal)
        self.hbar.setVisible(False)
        self.hbar.valueChanged.connect(self._on_hbar)
        lay.addWidget(self.hbar)

    def load_plan(self, plan: dict, *, keep_pending=False, replace_draft=None):
        # A sound, pattern or arrangement render refreshes the performed
        # notes. Retain only the parts still being written in this take.
        pending = {p: self.canvas.notes_by_part[p] for p in self._dirty_parts
                   if p != replace_draft} if keep_pending else {}
        position = self.hbar.value() if keep_pending else 0
        self._dirty_parts.clear()
        self._submitted_notes.clear()
        self.apply_btn.setEnabled(False)
        self.canvas.load_plan(plan)
        self._original_notes = {p: self.canvas.export_tuples(p) for p in MELODIC_PARTS}
        for part, notes in pending.items():
            self.canvas.notes_by_part[part] = notes
            self._mark_dirty(part)
        if self.canvas.part in pending:
            self.canvas._fit_vertical()
        loop_bars = int(plan.get("loop_bars", 4))
        if loop_bars > 4:
            self.hbar.setRange(0, (loop_bars - 4) * 4)
            self.hbar.setPageStep(16)
            self.hbar.setValue(position)
            self._on_hbar(self.hbar.value())
            self.hbar.setVisible(True)
        else:
            self.hbar.setValue(0)
            self.hbar.setVisible(False)

    def _on_hbar(self, val: int):
        self.canvas.view_bar0 = val / 4.0
        self.canvas.update()

    def _switch_part(self, part: str):
        self.canvas.set_part(part)

    def _toggle_snap(self, on: bool):
        self.canvas.snap_scale = on

    def _toggle_ghost(self, on: bool):
        self.canvas.show_ghosts = on
        self.canvas.update()

    def _mark_dirty(self, part: str):
        # The user can return to the *old* pitch while a new pitch is
        # rendering. Compare against the queued notes until it completes.
        basis = self._submitted_notes.get(part, self._original_notes.get(part))
        if self.canvas.export_tuples(part) == basis:
            self._dirty_parts.discard(part)
        else:
            self._dirty_parts.add(part)
        self.apply_btn.setEnabled(bool(self._dirty_parts))

    def has_pending(self, part: str):
        return part in self._dirty_parts

    def recover_edits(self):
        """Re-enable Apply when a submitted edit failed to render."""
        self._submitted_notes.clear()
        for part in self._original_notes:
            self._mark_dirty(part)

    def audition_loop(self):
        self.canvas.audition(self.canvas.export_tuples(), start=self.canvas.view_bar0*16,
                             length=self.canvas.visible_bars*16)

    def apply_changes(self):
        if not self.canvas.plan or not self._dirty_parts:
            return
        targets = sorted(self._dirty_parts)
        updates = {p: self.canvas.export_tuples(p) for p in targets}
        # A floating editor can remain open while the previous edit renders.
        # Keep its next set of changes until the panel accepts the update.
        if self._on_apply_part(updates) is False:
            return
        self._submitted_notes.update(updates)
        self._dirty_parts.clear()
        self.apply_btn.setEnabled(False)


class BeatPianoRollDialog(QDialog):
    """Full-size pop-out Piano Roll window for producers who want extra screen room."""

    def __init__(self, plan: dict, on_apply_part, initial_part: str = "melody", parent=None, *, editor=None):
        super().__init__(parent)
        self.setWindowTitle(f"Beat Piano Roll — {plan.get('title', 'Beat')}")
        self.resize(1020, 560)
        lay = QVBoxLayout(self)
        self.editor = editor if editor is not None else BeatPianoRollWidget(on_apply_part, self)
        self.editor.canvas.setMinimumHeight(400)
        if editor is None:
            self.editor.load_plan(plan)
            if initial_part in self.editor.part_btns:
                self.editor.part_btns[initial_part].setChecked(True)
                self.editor._switch_part(initial_part)
        lay.addWidget(self.editor, 1)
        self.editor.show()
