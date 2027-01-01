"""Beat Maker workstation: describe or reference a beat, edit parts and sections, and export."""
from __future__ import annotations

import os
import random
import time

import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal, QRectF, QPointF, QRegularExpression
from PySide6.QtGui import QPainter, QColor, QPen, QFont, QStandardItemModel, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame, QLabel, QLineEdit,
    QPushButton, QComboBox, QSpinBox, QCheckBox, QFileDialog, QMessageBox, QMenu,
    QScrollArea, QProgressBar, QToolButton, QSlider, QSizePolicy, QButtonGroup, QBoxLayout,
)

from . import theme, glass
from .beat_playback import BeatPlayback
from .beat_request import BeatRequest
from .beat_pianoroll import BeatPianoRollWidget, BeatPianoRollDialog
from .finisher_panel import StudioFinisherPanel
from .workers import run_task
from ..core import audio_io, delivery
from ..core.beatgen import engine as E, sounds as S, drums as D, theory as T, mixing as M, producer
from ..core.beatgen.brain import BeatBrain

try:
    import sounddevice as sd  # type: ignore
except Exception:  # pragma: no cover
    sd = None

from ..core.beatgen import workstation, flow_coach

IDEAS = workstation.IDEAS


def _card(title=None):
    f = QFrame()
    f.setObjectName("glassCard")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(12, 10, 12, 10)
    lay.setSpacing(7)
    if title:
        t = QLabel(f"<b>{title}</b>")
        lay.addWidget(t)
    return f, lay


def _play_oneshot(audio, sr=44100):
    if sd is not None and audio is not None and len(audio):
        try:
            sd.stop()
            sd.play(np.clip(audio, -1.0, 1.0), sr)
        except Exception:
            pass


# ============================================================================ Step Sequencer
class StepCellButton(QPushButton):
    """Custom-painted drum step pad with velocity bar & roll subdivision badge (1x / 2x / 3t / 4x)."""
    edited = Signal()

    def __init__(self, voice: str, step_idx: int, parent=None):
        super().__init__("", parent)
        self.voice = voice
        self.step_idx = step_idx
        self.vel: int = 112 if voice in ("kick", "snare", "clap") else 86
        self.div: int = 1
        self.setCheckable(True)
        self.setFixedHeight(22)
        # The pad paints its own contents. Don't reserve the theme's normal
        # push-button text margins on all sixteen steps.
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(16)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._on_left_click)

    def _voice_color(self) -> QColor:
        return QColor({
            "kick": theme.RED,
            "snare": theme.BLUE,
            "clap": theme.BLUE,
            "hat": theme.TEAL,
            "openhat": theme.TEAL,
            "rim": theme.AMBER,
            "perc": theme.AMBER,
        }.get(self.voice, theme.BLUE))

    def _on_left_click(self):
        if not self.isChecked():
            self.div = 1
        self.edited.emit()
        self.update()

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        if dy:
            if not self.isChecked():
                self.setChecked(True)
            self.vel = int(max(28, min(127, self.vel + (8 if dy > 0 else -8))))
            self.setToolTip(f"Step {self.step_idx + 1} · Velocity {self.vel} · Roll {self._div_label()}")
            self.edited.emit()
            self.update()
            e.accept()
            return
        super().wheelEvent(e)

    def contextMenuEvent(self, e):
        m = QMenu(self)
        for dv, lbl in ((1, "1× Single hit"), (2, "2× 16th double"), (3, "3t Triplet roll"), (4, "4× 32nd trap roll")):
            act = m.addAction(lbl)
            act.setCheckable(True)
            act.setChecked(self.div == dv and self.isChecked())
            act.triggered.connect(lambda _=False, d=dv: self._set_div(d))
        m.addSeparator()
        for v_preset, v_lbl in ((120, "Velocity: Accent (120)"), (92, "Velocity: Normal (92)"), (55, "Velocity: Ghost (55)")):
            m.addAction(v_lbl, lambda _=False, vv=v_preset: self._set_vel(vv))
        m.exec(e.globalPos())

    def _set_div(self, div: int):
        self.setChecked(True)
        self.div = int(div)
        self.edited.emit()
        self.update()

    def _set_vel(self, vel: int):
        self.setChecked(True)
        self.vel = int(vel)
        self.edited.emit()
        self.update()

    def _div_label(self) -> str:
        return {1: "1×", 2: "2×", 3: "3t", 4: "4×"}.get(self.div, "1×")

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        bg_off = QColor(theme.PANEL2 if (self.step_idx // 4) % 2 == 0 else theme.PANEL)
        p.setBrush(bg_off)
        p.setPen(QPen(QColor(theme.BLUE if self.hasFocus() else
                             theme.LINE_HI if self.underMouse() else theme.LINE), 1.0))
        p.drawRoundedRect(r, 3.0, 3.0)

        if self.isChecked():
            col = self._voice_color()
            v_frac = float(np.clip(self.vel / 127.0, 0.22, 1.0))
            fill_h = max(4.0, (r.height() - 2.0) * v_frac)
            fill_r = QRectF(r.left() + 1.0, r.bottom() - 1.0 - fill_h, r.width() - 2.0, fill_h)
            c_fill = QColor(col)
            c_fill.setAlpha(int(130 + 120 * v_frac))
            p.setBrush(c_fill)
            p.setPen(QPen(col.lighter(125), 1.0))
            p.drawRoundedRect(fill_r, 2.2, 2.2)

            if self.div > 1:
                p.setFont(QFont("Segoe UI", 6, QFont.Bold))
                p.setPen(QColor("#ffffff"))
                p.drawText(r, Qt.AlignCenter, self._div_label())
        p.end()


class DrumStepSequencer(QFrame):
    """Edit the full four- or eight-bar drum phrase, one bar at a time."""
    audition = Signal(int, str, int)

    def __init__(self, on_apply_bars, parent=None):
        super().__init__(parent)
        self._on_apply_bars = on_apply_bars
        self.cur_bar: int = 0
        self.performed = ()
        self.prefix = None
        self.rests = set()
        self.grid_bars: list[dict[str, list[dict]]] = D.events_to_grid_bars([], bars=4)
        self._original_grid = []
        self.setObjectName("glassCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(5)

        hdr1 = QHBoxLayout()
        hdr1.setSpacing(4)
        self.title = QLabel()
        self.hooks_only = QCheckBox("Hooks only")
        self.hooks_only.setToolTip(
            "Change these steps in each hook. Turn off to repeat the entire pattern in every section with drums.")
        self.hooks_only.toggled.connect(self._label_apply)
        self.hooks_only.hide()
        self.apply_btn = QPushButton("Apply pattern")
        self.apply_btn.setObjectName("primary")
        self.apply_btn.clicked.connect(self._emit_apply)
        hdr1.addWidget(self.title, 1)
        hdr1.addWidget(self.hooks_only)
        lay.addLayout(hdr1)

        hdr2 = QHBoxLayout()
        hdr2.setSpacing(3)
        self._bar_group = QButtonGroup(self)
        self._bar_group.setExclusive(True)
        self.bar_btns: list[QToolButton] = []
        for b_idx in range(8):
            bb = QToolButton()
            bb.setText(f"Bar {b_idx + 1}")
            bb.setObjectName("tiny")
            bb.setMinimumSize(24, 26)
            bb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            bb.setCheckable(True)
            if b_idx == 0:
                bb.setChecked(True)
            bb.clicked.connect(lambda _=False, bi=b_idx: self.select_bar(bi))
            self._bar_group.addButton(bb)
            self.bar_btns.append(bb)
            hdr2.addWidget(bb)
        lay.addLayout(hdr2)
        tip = QLabel("Wheel: velocity  ·  Right-click: roll")
        tip.setStyleSheet(f"color: {theme.MUTED}; font-size: 8.5pt;")
        tip.setToolTip("Click to play and add a step. Click again to remove it.")
        lay.addWidget(tip)
        self.copy_btn = QToolButton()
        self.copy_btn.setText("Bar 1 → All")
        self.copy_btn.clicked.connect(self.copy_bar1_to_all)
        clear_btn = QToolButton()
        clear_btn.setText("Clear hats/perc")
        clear_btn.clicked.connect(self._clear_extras)
        self._actions = QHBoxLayout()
        edits = QHBoxLayout()
        for button in (self.copy_btn, clear_btn):
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            edits.addWidget(button)
        self._actions.addLayout(edits)
        self._actions.addWidget(self.apply_btn)

        grid = self._steps = QGridLayout()
        self._columns = 0
        grid.setHorizontalSpacing(2)
        grid.setVerticalSpacing(2)
        self._beat_hdrs = []
        for s in range(16):
            beat_lbl = QLabel(str(s // 4 + 1) if s % 4 == 0 else ("e", "&", "a")[s%4-1])
            beat_lbl.setAlignment(Qt.AlignCenter)
            beat_lbl.setStyleSheet(f"color: {theme.BLUE if s % 4 == 0 else theme.MUTED}; font-size: 8pt;")
            self._beat_hdrs.append(beat_lbl)

        self.buttons: dict[str, list[StepCellButton]] = {}
        self._voice_labels = []
        voice_names = self.voice_names = {
            "kick": "Kick", "snare": "Snare", "clap": "Clap",
            "hat": "Hi-Hat", "openhat": "Open Hat", "rim": "Rim", "perc": "Perc",
        }
        for r, v in enumerate(D.VOICES, start=1):
            labels = (QLabel(voice_names[v]), QLabel(voice_names[v]))
            for label in labels:
                label.setStyleSheet("font-size: 8.5pt;")
            self._voice_labels.append(labels)
            grid.addWidget(labels[0], r, 0)
            grid.addWidget(labels[1], r+len(D.VOICES)+1, 0)
            row_btns = []
            for s in range(16):
                b = StepCellButton(v, s, self)
                b.setAccessibleName(f"{voice_names[v]} step {s+1}")
                b.edited.connect(lambda button=b: self._edit_step(button))
                row_btns.append(b)
            self.buttons[v] = row_btns
        lay.addLayout(grid)
        lay.addLayout(self._actions)
        self._show_bars(4)
        self.fit_width(520)

    def fit_width(self, width):
        """Wrap at beat three while keeping the same buttons, focus and edits."""
        inner = width - 2*(self.layout().contentsMargins().left()+self.frameWidth())
        grid = self._steps
        voice = max(label.sizeHint().width() for label, _ in self._voice_labels)
        stride = max(17, self.buttons["kick"][0].minimumWidth()) + grid.horizontalSpacing()
        columns = 16 if inner >= voice+16*stride else 8
        if self._columns != columns:
            self._columns = columns
            for _, second in self._voice_labels:
                second.setVisible(columns == 8)
            for s, beat in enumerate(self._beat_hdrs):
                start = (s//columns)*(len(D.VOICES)+1)
                column = s%columns+1
                grid.setColumnStretch(s+1, int(s < columns))
                grid.addWidget(beat, start, column)
                for r, row in enumerate(self.buttons.values(), start+1):
                    grid.addWidget(row[s], r, column)
        actions = self._actions
        min_width = sum(actions.itemAt(i).minimumSize().width() for i in (0, 1)) + actions.spacing()
        actions.setDirection(QBoxLayout.LeftToRight if inner >= min_width else QBoxLayout.TopToBottom)

    def _label_apply(self, checked):
        self.apply_btn.setText("Apply to hooks" if checked else "Apply pattern")
        for i, (voice, buttons) in enumerate(self.buttons.items()):
            enabled = not checked or voice not in self.rests
            for label in self._voice_labels[i]:
                label.setEnabled(enabled)
                label.setToolTip("" if enabled else "This drum rests in the hook.")
            for button in buttons:
                button.setEnabled(enabled)

    def _show_bars(self, count):
        self.title.setText(f"<b>{count}-bar pattern</b>")
        self.copy_btn.setToolTip(f"Copy Bar 1's drum groove and rolls across Bars 2–{count}")
        self.cur_bar = min(self.cur_bar, count-1)
        for index, button in enumerate(self.bar_btns):
            name = f"Bar {index+1}"
            button.setText(name if count == 4 else str(index+1))
            button.setAccessibleName(name)
            button.setToolTip(f"Edit {name.lower()}")
            button.setVisible(index < count)
        self.bar_btns[self.cur_bar].setChecked(True)

    def _edit_step(self, button):
        self._sync_active_bar_from_ui()
        button.setToolTip(f"Step {button.step_idx+1} · Velocity {button.vel} · Roll {button._div_label()}")
        if button.isChecked():
            self.audition.emit(self.cur_bar, button.voice, button.step_idx)

    def _sync_active_bar_from_ui(self):
        bar_d = self.grid_bars[self.cur_bar]
        for v, btns in self.buttons.items():
            for s, b in enumerate(btns):
                bar_d[v][s] = dict(on=b.isChecked(), vel=b.vel, div=b.div if b.isChecked() else 1)

    def _load_bar_into_ui(self, bar_idx: int):
        bar_d = self.grid_bars[bar_idx]
        for v, btns in self.buttons.items():
            cells = bar_d.get(v) or []
            for s, b in enumerate(btns):
                c = cells[s] if s < len(cells) else dict(on=False, vel=96, div=1)
                b.blockSignals(True)
                b.setChecked(bool(c.get("on")))
                b.vel = int(c.get("vel", 96))
                b.div = int(c.get("div", 1))
                b.setToolTip(f"Step {s+1} · Velocity {b.vel} · Roll {b._div_label()}")
                b.blockSignals(False)
                b.update()

    def select_bar(self, bar_idx: int):
        self._sync_active_bar_from_ui()
        self.cur_bar = max(0, min(len(self.grid_bars)-1, int(bar_idx)))
        if 0 <= self.cur_bar < len(self.bar_btns):
            self.bar_btns[self.cur_bar].setChecked(True)
        self._load_bar_into_ui(self.cur_bar)

    def copy_bar1_to_all(self):
        self._sync_active_bar_from_ui()
        src = self.grid_bars[0]
        for b in range(1, len(self.grid_bars)):
            self.grid_bars[b] = {v: [dict(c) for c in src[v]] for v in D.VOICES}
        self._load_bar_into_ui(self.cur_bar)

    def load_events(self, events, grid_bars=None, *, hooks_only=False, prefix=None, kit=None,
                    keep_pending=False):
        # Carry only the pads the user touched. The other pads and the
        # audition source must follow the newly performed beat.
        changes = []
        count = 8 if grid_bars and len(grid_bars) == 8 else 4
        if keep_pending and len(self._original_grid) == count:
            for bar, row in enumerate(self.current_grid_bars()):
                for voice in D.VOICES:
                    for step, cell in enumerate(row[voice]):
                        if cell != self._original_grid[bar][voice][step]:
                            changes.append((bar, voice, step, cell))
        self.performed = tuple(events)
        self.prefix = prefix
        self.rests, players = kit or (set(), {})
        for i, (row, name) in enumerate(self.voice_names.items()):
            label = {"shaker": "Shaker", "snap": "Snap"}.get(players.get(row), name)
            for item in self._voice_labels[i]:
                item.setText(label)
            for s, button in enumerate(self.buttons[row]):
                button.setAccessibleName(f"{label} step {s+1}")
        self._show_bars(count)
        hook_mode = hooks_only
        if keep_pending and hooks_only and not self.hooks_only.isHidden():
            hook_mode = self.hooks_only.isChecked()
        self.hooks_only.setVisible(hooks_only)
        self.hooks_only.setChecked(hook_mode)
        self._label_apply(hook_mode)
        if grid_bars:
            self.grid_bars = [
                {v: [dict(c) for c in grid_bars[b % len(grid_bars)][v]] for v in D.VOICES}
                for b in range(count)
            ]
        else:
            self.grid_bars = D.events_to_grid_bars(events, bars=4)
        self._original_grid = self._copy_grid()
        for bar, voice, step, cell in changes:
            self.grid_bars[bar][voice][step] = cell
        self._load_bar_into_ui(self.cur_bar)

    def current_grid(self):
        """1-bar boolean dict (preserved for backward compatibility)."""
        self._sync_active_bar_from_ui()
        return {v: [bool(c["on"]) for c in self.grid_bars[self.cur_bar][v]] for v in D.VOICES}

    def current_grid_bars(self):
        self._sync_active_bar_from_ui()
        return self._copy_grid()

    def _copy_grid(self):
        return [{v: [dict(c) for c in bar_d[v]] for v in D.VOICES} for bar_d in self.grid_bars]

    def has_pending(self):
        return bool(self._original_grid and self.current_grid_bars() != self._original_grid)

    def _clear_extras(self):
        for v in ("hat", "openhat", "rim", "perc"):
            for b in self.buttons.get(v, []):
                b.setChecked(False)
                b.div = 1
                b.update()
        self._sync_active_bar_from_ui()

    def _emit_apply(self):
        self._on_apply_bars(self.current_grid_bars())


# ============================================================================ Section Scrubber
class SectionScrubber(QWidget):
    """Clickable horizontal song-section progress bar with live playhead needle."""
    section_clicked = Signal(int, float)    # section_index, start_time_s

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(28)
        self.setCursor(Qt.PointingHandCursor)
        self.spans: list[tuple[str, float, float, float]] = []   # (label, t0, t1, energy)
        self.total_s: float = 1.0
        self.play_pos_s: float = 0.0
        self.active_idx: int = -1

    def set_plan(self, plan: dict | None, total_s: float):
        self.spans = []
        self.total_s = max(0.1, float(total_s))
        if not plan:
            self.update()
            return
        sps = 60.0 / plan["bpm"] / 4.0
        markers = E.section_markers(plan)
        secs = E.sections(plan)
        bar = 0
        for (_, lbl), (_nm, bars, en, _pts) in zip(markers, secs):
            # Timeline labels are rounded to milliseconds. Section loops and
            # playback need the same unrounded boundaries as the arrangement.
            t0 = bar * 16 * sps
            bar += bars
            t1 = bar * 16 * sps
            self.spans.append((lbl, float(t0), float(t1), float(en)))
        self.update()

    def set_playhead(self, pos_s: float):
        self.play_pos_s = max(0.0, float(pos_s))
        self.update()

    def section_at_time(self, t_s: float) -> tuple[int, str]:
        for i, (lbl, _t0, t1, _en) in enumerate(self.spans):
            if t_s < t1 - 1.e-9:
                return i, lbl
        return (len(self.spans) - 1, self.spans[-1][0]) if self.spans else (-1, "Loop")

    def mousePressEvent(self, e):
        if not self.spans or e.button() != Qt.LeftButton:
            return
        frac = max(0.0, min(1.0, e.position().x() / max(1.0, self.width())))
        t_click = frac * self.total_s
        self.active_idx = self.section_at_time(t_click)[0]
        self.section_clicked.emit(self.active_idx, self.spans[self.active_idx][1])
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(theme.SCREEN))
        p.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
        for i, (lbl, t0, t1, en) in enumerate(self.spans):
            x0 = t0 / self.total_s * w
            x1 = min(w, t1 / self.total_s * w)
            r = QRectF(x0 + 1.0, 2.0, max(4.0, x1 - x0 - 2.0), h - 4.0)
            base = QColor(theme.TEAL if en >= 0.95 else (theme.BLUE if en >= 0.65 else theme.PANEL2))
            base.setAlpha(95 if i == self.active_idx else (68 if en >= 0.95 else 46))
            p.setBrush(base)
            p.setPen(QPen(QColor(theme.LIME if i == self.active_idx else theme.GLASS_BORDER), 1.0))
            p.drawRoundedRect(r, 4.0, 4.0)
            p.setPen(QColor(theme.TEXT if en >= 0.65 else theme.MUTED))
            elided = p.fontMetrics().elidedText(lbl, Qt.ElideRight, int(max(0.0, r.width() - 6.0)))
            if elided:
                p.drawText(r.adjusted(4, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, elided)

        # Playhead needle
        px = max(1.0, min(w - 1.0, (self.play_pos_s / self.total_s) * w))
        p.setPen(QPen(QColor(theme.AMBER), 2.0))
        p.drawLine(QPointF(px, 1.0), QPointF(px, h - 1.0))
        p.end()


# ============================================================================ BeatMakerPanel
class _MeasuredBuses(dict):
    """Carry a worker's measurements alongside the unchanged unit buffers."""
    def __init__(self, buses):
        super().__init__(buses)
        self.metrics = None
        self.mix_meters = {}


class BeatMakerPanel(QScrollArea):
    def __init__(self, state, window=None):
        super().__init__()
        if window is None and hasattr(state, "state"):
            window = state
            state = state.state
        self.state = state
        self.win = window
        self.brain = BeatBrain()
        self.plan = None
        self._song_chords = ()
        self._action_rows = []
        self._producer_columns = self._chord_columns = 2
        self.stems = None
        self._unit_proc_stems = None
        self._fx_stem = None
        self._finisher_metrics = None
        self._finisher_before_metrics = None
        self._finisher_raw_mix = None
        self._finisher_ab_raw = False
        self.mix = None
        self.ref = None              # (features, samples, name)
        self._take_ref = None        # samples used by the current group of takes
        self.sr = 44100
        self._render_gen: int = 0
        self._changed_part = None
        self.takes = []
        self.take_index = -1
        self._take_cache = {}
        self._singer_mutes = {}  # per-take mutes introduced by Generated vocals
        self.stage = None
        self._busy_now = False
        self._locked_editors = []
        self._audio_loop = False

        # Preview player state
        self._playing: bool = False
        self._playback = None
        self._beat_stream = None
        self._seek_s: float = 0.0
        self._play_wall_t0: float = 0.0
        self._loop_range_s: tuple[float, float] | None = None
        self._play_timer = QTimer(self)
        self._play_timer.setInterval(33)
        self._play_timer.timeout.connect(self._tick_playhead)

        self.setObjectName("beatMakerScroll")
        self.setWidgetResizable(True)
        # Reflow at regular dock sizes. Very large system fonts and detached
        # panels narrower than a single row still need access to every control.
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setFrameShape(QFrame.NoFrame)
        self.viewport().setObjectName("beatMakerViewport")
        body = QWidget()
        self.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)

        # ---- 1. Idea + Style / Arrangement
        c, cl = _card()
        self.input_card = c
        presets = self.preset_picker = QComboBox()
        presets.setAccessibleName("Beat presets by style")
        presets.addItem("Start from a preset…")
        presets.addItem("Reset preset settings")
        presets.setItemData(1, "Follow the idea for style, mood, tempo, chords and groove. "
                            "Keep the idea, key, length, kit and current take.", Qt.ToolTipRole)
        self._preset_controls = ()
        groups = {}
        for spec in workstation.PRESETS:
            style = spec.get("style")
            group = ("Rap" if spec.get("name","").startswith("Rap ·") else
                     "Trap & drill" if style in ("trap","melodic_trap","drill","rage","uk_drill") else
                     "Rap" if style in ("westcoast","boombap","detroit") else
                     "Guitar & country" if style=="country" else "R&B & more")
            groups.setdefault(group,[]).append(spec)
        for group in ("Trap & drill","Rap","Guitar & country","R&B & more"):
            presets.addItem(group)
            item=presets.model().item(presets.count()-1)
            item.setFlags(Qt.NoItemFlags)
            for spec in groups.get(group,()):
                presets.addItem(spec["name"],spec)
                presets.setItemData(presets.count()-1,spec["idea"],Qt.ToolTipRole)
        presets.activated.connect(self._select_preset)
        presets.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        presets.setMinimumContentsLength(13)
        self.idea = BeatRequest()
        self.idea.setAccessibleName("Beat idea")
        self.idea.setPlaceholderText("Try dark trap at 140 BPM, sparse verses and a big piano hook")
        self.idea.setToolTip("Enter to generate · Shift+Enter for a new line")
        self.idea.setAccessibleDescription(self.idea.placeholderText()+". "+self.idea.toolTip())
        self.idea.edited.connect(self._edit_idea)
        self.idea.returnPressed.connect(self.generate)
        dice = QToolButton()
        dice.setText("Surprise")
        dice.setToolTip("Surprise me: fill in a random beat idea")
        dice.clicked.connect(lambda: (presets.setCurrentIndex(0), self.surprise()))
        load_plan_top = QToolButton()
        load_plan_top.setText("Open…")
        load_plan_top.setToolTip("Reopen a saved Beat Maker plan (.sibbeat.json) to edit stems, chords or notes")
        load_plan_top.clicked.connect(self.load_plan_file)
        self.sketch_btn = QToolButton()
        self.sketch_btn.setText("Hum / Tap / Clip")
        self.sketch_btn.setToolTip("Import a guitar or other instrument, hum a hook, beatbox or tap drums.")
        self.sketch_btn.clicked.connect(self.open_sketch)
        cl.addLayout(self._action_row((presets, load_plan_top), (self.sketch_btn, dice)))
        self.project_beat_btn = QPushButton("Edit project beat")
        self.project_beat_btn.setToolTip("Open the original arrangement and mix from this project. "
                                         "Adding a new version to the timeline is a separate step.")
        self.project_beat_btn.clicked.connect(self._edit_project_beat)
        cl.addWidget(self.project_beat_btn)
        if self.state:
            self.state.project_replaced.connect(self._sync_project_beat)
            self.state.tracks_changed.connect(self._sync_project_beat)
        self._sync_project_beat()
        self.vocal_beat_btn = QPushButton("Build around a vocal…")
        self.vocal_beat_btn.setToolTip("Write a new instrumental for a vocal track or clip from this song, another project or an audio file.")
        self.vocal_beat_btn.clicked.connect(self.open_vocal_beat)
        cl.addWidget(self.vocal_beat_btn)
        self.theme_picker = QComboBox()
        self.theme_picker.setAccessibleName("Songbook melody")
        self.theme_picker.addItem("Songbook · Original melody", None)
        self.theme_picker.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.theme_picker.setMinimumContentsLength(10)
        self.theme_picker.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        for entry in workstation.songbook.catalog():
            self.theme_picker.addItem(f"{entry['title']} · {entry['composer'].split()[-1]}", entry["id"])
            self.theme_picker.setItemData(self.theme_picker.count()-1,
                                          f"{entry['category']} · {entry['key']} · {entry['bpm']} BPM", Qt.ToolTipRole)
        self.theme_mode = QComboBox()
        self.theme_mode.setAccessibleName("Songbook performance")
        for key, label in workstation.songbook.MODES.items():
            self.theme_mode.addItem(label, key)
        self.theme_mode.setToolTip("Play the written theme or cut it into rhythmic fragments over the new beat.")
        self.theme_note = QLabel()
        self.theme_note.setWordWrap(True)
        self.theme_note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.theme_mode.hide()
        self.theme_note.hide()
        cl.addWidget(self.theme_picker)
        cl.addWidget(self.theme_mode)
        cl.addWidget(self.theme_note)
        self.theme_picker.currentIndexChanged.connect(self._theme_changed)
        cl.addWidget(self.idea)
        director_row = QHBoxLayout()
        director_label = QLabel("Beat Director")
        self.director_mode = QComboBox()
        self.director_mode.setAccessibleName("Beat Director")
        self.director_mode.setToolTip("Shape the next beat offline. Classic writer uses the original settings.\n"
                                      + self.idea.placeholderText())
        self.director_mode.setAccessibleDescription(self.director_mode.toolTip())
        self.director_mode.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        for mode, label in (("auto", "Automatic"), ("space", "Leave room"), ("lift", "Big hook"),
                            ("pulse", "Driving drums"), ("classic", "Classic writer")):
            self.director_mode.addItem(label, mode)
        director_label.setBuddy(self.director_mode)
        director_row.addWidget(director_label)
        director_row.addWidget(self.director_mode, 1)
        self.add_cue = QToolButton()
        self.add_cue.setText("+ Cue")
        self.add_cue.setAccessibleName("Add a musical direction to the beat idea")
        self.add_cue.setToolTip("Add a phrase to your request. Your controls and study stay selected.")
        self.add_cue.setPopupMode(QToolButton.InstantPopup)
        cue_menu = QMenu(self.add_cue)
        for group, cues in workstation.CUES.items():
            sub = cue_menu.addMenu(group)
            for text in cues:
                action = sub.addAction(text)
                action.triggered.connect(lambda checked=False, cue=text: self.idea.append_cue(cue))
        self.add_cue.setMenu(cue_menu)
        director_row.addWidget(self.add_cue)
        self.director_mode.currentIndexChanged.connect(
            lambda _: self.add_cue.setVisible(self.director_mode.currentData() != "classic"))
        cl.addLayout(director_row)
        self.study_choice = QComboBox()
        self.study_choice.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.study_choice.setAccessibleName("Beat Director study")
        self.study_choice.setToolTip("Choose a saved study to follow its form and groove, even with a fixed seed.")
        self.study_choice.currentIndexChanged.connect(self._study_changed)
        self.study_choice.hide()
        self._study_rows = []
        cl.addWidget(self.study_choice)
        self.study_preview = QLabel()
        self.study_preview.setWordWrap(True)
        self.study_preview.setTextFormat(Qt.PlainText)
        self.study_preview.setObjectName("muted")
        self.study_preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.study_preview.hide()
        cl.addWidget(self.study_preview)
        self.study_players = QCheckBox("Use study instruments")
        self.study_players.setChecked(True)
        self.study_players.setToolTip("Follow the recorded band when possible. Your instrument choices take priority.")
        self.study_players.hide()
        cl.addWidget(self.study_players)
        self.drop_study = QToolButton()
        self.drop_study.clicked.connect(self._forget_study)
        self.drop_study.hide()
        cl.addWidget(self.drop_study, 0, Qt.AlignLeft)

        g = QGridLayout()
        g.setHorizontalSpacing(6)
        self.style = QComboBox()
        self.style.addItem("Style: from idea", None)
        for sid, st in D.STYLES.items():
            self.style.addItem(st["name"], sid)
        self.mood = QComboBox()
        self.mood.addItem("Mood: from idea", None)
        for m in T.MOODS:
            self.mood.addItem(m.capitalize(), m)
        self.bpm = QSpinBox()
        self.bpm.setRange(0, 220)
        self.bpm.setSpecialValueText("BPM: auto")
        self.bpm.setSuffix(" BPM")
        self.key = QComboBox()
        self.key.addItem("Key: auto", None)
        self.key.addItem("Key: same as song", "song")
        for sc in T.SCALES:
            for pc in range(12):
                self.key.addItem(T.key_name(pc, sc), (pc, sc))
        self.length = QComboBox()
        self.length.addItem("Auto · from idea", None)
        self.length.setAccessibleName("Beat length and arrangement")
        self.length.setToolTip("Auto arranges country, rap, trap and R&B beats as songs. "
                               "Try ‘three 16-bar verses, 8-bar hooks, 4-bar bridge’ or request a ‘4 bar loop’ or ‘8 bar loop’.")
        for key, (label, _spec) in E.SONG_FORMS.items():
            self.length.addItem(label, key)
        self.pocket = QCheckBox("Room for vocals")
        self.pocket.setChecked(True)
        self.pocket.setToolTip("Leave space in the mix for your recording. This adds no singing.")
        self.sound_mode = QComboBox()
        self.kit = QComboBox()
        if S.session.installed():
            self.sound_mode.addItem("Studio band", "session")
            self.sound_mode.addItem("All sampled", "acoustic")
        self.sound_mode.addItem("Classic", "classic")
        self.sound_mode.setAccessibleName("Instrument selection")
        self.sound_mode.setToolTip("Studio band combines recordings with style-specific 808s or synths. "
                                "All sampled uses recorded instruments on every part. Classic uses the original engine.")
        self.kit.addItem("Kit by genre", None)
        self.kit.setAccessibleName("Drum kit")
        self.kit.setToolTip("Choose a kit for new beats. Leave on Kit by genre for automatic or reference drums.")
        for sid, label in S.catalog("drums"):
            if sid != "kit:ref":
                self.kit.addItem(label, sid)
        for i, w in enumerate((self.style, self.mood, self.bpm, self.key, self.length, self.pocket,
                               self.sound_mode, self.kit)):
            if isinstance(w, QComboBox):
                w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                w.setMinimumContentsLength(6)
                w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            g.addWidget(w, i // 2 + int(i >= 2), i % 2)
        self.country_row = QWidget()
        band = QHBoxLayout(self.country_row)
        band.setContentsMargins(0, 0, 0, 0)
        self.country_feel = QComboBox()
        for name, label in E.country.FEELS.items():
            self.country_feel.addItem(label, name)
        self.country_feel.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.country_feel.setAccessibleName("Country feel")
        self.country_feel.setToolTip("Choose how the band plays. Set BPM and swing to Auto to follow the feel. "
                                     "Recorded clips and Songbook melodies keep their own timing.")
        self.country_feel.setAccessibleDescription(self.country_feel.toolTip())
        band.addWidget(QLabel("Country feel"))
        band.addWidget(self.country_feel, 1)
        g.addWidget(self.country_row, 1, 0, 1, 2)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        self.include_voice = QCheckBox("Synthetic singing")
        self.include_voice.setAccessibleName("Add synthetic singing to this beat")
        self.include_voice.setToolTip("Add a generated singer to this idea and its retries. A new idea or song turns it off.")
        self.include_voice.setAccessibleDescription(self.include_voice.toolTip())
        if self.state:
            self._voice_project = self.state.project
            self.state.project_replaced.connect(self._voice_project_changed)
        self.include_atmosphere = QCheckBox("Atmospheric FX")
        self.include_atmosphere.setToolTip("Add background ambience. Choose the scene in advanced settings.")
        g.addWidget(self.include_voice, 5, 0)
        g.addWidget(self.include_atmosphere, 5, 1)
        cl.addLayout(g)

        # Collapsible Producer Controls
        self.adv_btn = QToolButton()
        self.adv_btn.setText("▸ Producer controls")
        self.adv_btn.setCheckable(True)
        self.adv_btn.setStyleSheet("QToolButton { border: none; text-align: left; }")
        self.adv_btn.toggled.connect(self._toggle_adv)
        cl.addWidget(self.adv_btn)

        self.adv_box = QWidget()
        self.adv_box.setVisible(False)
        ag = QGridLayout(self.adv_box)
        ag.setContentsMargins(2, 4, 2, 2)
        ag.setHorizontalSpacing(8)
        ag.setVerticalSpacing(5)

        self.prog_combo = QComboBox()
        self.prog_combo.setToolTip("With Auto, type a chart into the idea, for example "
                                   "“chords: Am7 | Fmaj7 | Cadd9 | Gsus4”. Use 1, 2, 4 or 8 bars in one key.\n"
                                   "Country: Band turnarounds follows the drummer’s feel. Classic changes "
                                   "uses the earlier country progressions. Both leave the bridge editable.")
        for k, (lbl, _deg) in T.NAMED_PROGRESSIONS.items():
            self.prog_combo.addItem(lbl, k)
        for k, lbl in E.country.CHANGES.items():
            self.prog_combo.addItem(lbl, k)
        self.rhythm_combo = QComboBox()
        for k, lbl in T.CHORD_RHYTHMS.items():
            self.rhythm_combo.addItem(lbl, k)
        for combo in (self.prog_combo, self.rhythm_combo):
            combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        ag.addWidget(QLabel("Chords"), 0, 0)
        ag.addWidget(self.prog_combo, 0, 1)
        ag.addWidget(QLabel("Rhythm"), 0, 2)
        ag.addWidget(self.rhythm_combo, 0, 3)

        def _slider(lo, hi, val, tip):
            s = QSlider(Qt.Horizontal)
            s.setRange(lo, hi)
            s.setValue(val)
            s.setToolTip(tip)
            return s

        self.energy_slider = _slider(40, 130, 100, "Beat energy & drum/melody density (40% chill – 130% intense)")
        self.swing_slider = _slider(-1, 40, -1, "Groove swing (Auto = style default, 0 = straight, 33 ≈ 2:1). "
                                  "Country shuffle swings the eighth notes; other grooves swing sixteenths.")
        self.drive_slider = _slider(-1, 100, -1, "808 punch & harmonic drive (-1 = style default, 100 = rage/phonk grit)")
        self.glide_slider = _slider(-1, 100, -1, "808 slide / glide frequency (-1 = style default, 100 = heavy UK drill slides)")
        self.humanize_slider = _slider(0, 100, 20, "Shape timing, touch and note lengths. At zero, play as written.")

        self.energy_lbl = QLabel("100%")
        self.swing_lbl = QLabel("Auto")
        self.drive_lbl = QLabel("Auto")
        self.glide_lbl = QLabel("Auto")
        self.humanize_lbl = QLabel("20%")

        self.energy_slider.valueChanged.connect(lambda v: self.energy_lbl.setText(f"{v}%"))
        self.swing_slider.valueChanged.connect(lambda v: self.swing_lbl.setText("Auto" if v < 0 else f"{v}%"))
        self.drive_slider.valueChanged.connect(lambda v: self.drive_lbl.setText("Auto" if v < 0 else f"{v}%"))
        self.glide_slider.valueChanged.connect(lambda v: self.glide_lbl.setText("Auto" if v < 0 else f"{v}%"))
        self.humanize_slider.valueChanged.connect(lambda v: self.humanize_lbl.setText(f"{v}%"))

        def _srow(slider, vlbl):
            w = QWidget()
            hl = QHBoxLayout(w)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addWidget(slider, 1)
            vlbl.setFixedWidth(36)
            hl.addWidget(vlbl)
            return w

        ag.addWidget(QLabel("Energy"), 1, 0)
        ag.addWidget(_srow(self.energy_slider, self.energy_lbl), 1, 1)
        ag.addWidget(QLabel("Swing"), 1, 2)
        ag.addWidget(_srow(self.swing_slider, self.swing_lbl), 1, 3)
        ag.addWidget(QLabel("808 Punch"), 2, 0)
        ag.addWidget(_srow(self.drive_slider, self.drive_lbl), 2, 1)
        ag.addWidget(QLabel("808 Glide"), 2, 2)
        ag.addWidget(_srow(self.glide_slider, self.glide_lbl), 2, 3)
        ag.addWidget(QLabel("Humanize"), 3, 0)
        ag.addWidget(_srow(self.humanize_slider, self.humanize_lbl), 3, 1)
        self.density_combo = QComboBox()
        self.environment_combo = QComboBox()
        self.flow_combo = QComboBox()
        for box, choices in ((self.density_combo, E.balance.DENSITY),
                             (self.flow_combo, E.song_flow.CHOICES),
                             (self.environment_combo, workstation.SCENES)):
            for key, label in choices.items():
                box.addItem(label, key)
            box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.density_combo.setCurrentIndex(self.density_combo.findData("balanced"))
        self.density_combo.setToolTip("Balanced builds around a recurring phrase. Spacious leaves longer gaps for a vocal. Full adds layers and fills. Original uses the earlier arrangement.")
        self.environment_combo.setEnabled(False)
        self.include_atmosphere.toggled.connect(self.environment_combo.setEnabled)
        self.environment_combo.setToolTip("Enable Atmospheric FX to choose a background scene.")
        ag.addWidget(QLabel("Density"), 4, 0)
        ag.addWidget(self.density_combo, 4, 1)
        ag.addWidget(QLabel("Ambience"), 4, 2)
        ag.addWidget(self.environment_combo, 4, 3)
        self.flow_combo.setToolTip("For original trap, melodic trap, boom bap and West Coast beats. Auto varies the groove across takes. Classic keeps the earlier phrasing.")
        self.flow_label = QLabel("Rap flow")
        ag.addWidget(self.flow_label, 3, 2)
        ag.addWidget(self.flow_combo, 3, 3)
        self.direction_combo = QComboBox()
        self.direction_combo.addItem("From idea", None)
        for key, direction in E.production.DIRECTIONS.items():
            self.direction_combo.addItem(direction.name, key)
        self.direction_combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.direction_combo.setAccessibleName("Production direction")
        self.direction_combo.setToolTip("Choose an arrangement and production style, or let the idea guide it.")
        for box in (self.style, self.density_combo, self.theme_picker):
            box.currentIndexChanged.connect(self._country_controls)
        self._setting_clock = False
        for field in (self.bpm, self.swing_slider):
            field.valueChanged.connect(lambda _, control=field: self._clock_edited(control))
        self.country_feel.currentIndexChanged.connect(self._country_changed)
        self._country_controls()
        self.seed_box = QLineEdit()
        self.seed_box.setPlaceholderText("Auto")
        self.seed_box.setClearButtonEnabled(True)
        self.seed_box.setValidator(QRegularExpressionValidator(QRegularExpression("[0-9]{0,9}"), self.seed_box))
        self.seed_box.setAccessibleName("Beat seed")
        self._voice_retry = self._voice_suggestion = None
        self.include_voice.toggled.connect(self._voice_check_retry)
        self.seed_box.textChanged.connect(self._voice_check_retry)
        self.style.currentIndexChanged.connect(self._voice_check_retry)
        self.mood.currentIndexChanged.connect(self._voice_check_retry)
        self.country_feel.currentIndexChanged.connect(self._voice_check_retry)
        self.idea.textChanged.connect(self._voice_check_retry)
        self.theme_picker.currentIndexChanged.connect(self._voice_check_retry)
        self.seed_box.setToolTip("Repeat a phone or desktop session with the same settings. "
                                 "A number ignores ratings and history. Clear for new ideas.")
        ag.addWidget(QLabel("Direction"), 5, 0)
        ag.addWidget(self.direction_combo, 5, 1)
        ag.addWidget(QLabel("Seed"), 5, 2)
        ag.addWidget(self.seed_box, 5, 3)
        self.emotion_combo = QComboBox()
        self.arc_combo = QComboBox()
        for column, box, name, choices, tip in (
                (0, self.emotion_combo, "Emotion", E.expression.EMOTIONS,
                 "Guide the players, tempo, harmony and melody. Your chosen key, chords and instruments take priority."),
                (2, self.arc_combo, "Song arc", E.expression.ARCS,
                 "Choose how a performance develops across the verses and returning hooks.")):
            box.addItem("From idea", None)
            for key, label in choices.items():
                box.addItem(label, key)
            box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            box.setAccessibleName(name)
            box.setToolTip(tip)
            ag.addWidget(QLabel(name), 6, column)
            ag.addWidget(box, 6, column+1)
        ag.setColumnStretch(1, 1)
        ag.setColumnStretch(3, 1)
        self._producer_cells = [ag.itemAtPosition(i, j).widget() for i in range(7) for j in range(4)]
        cl.addWidget(self.adv_box)
        lay.addWidget(c)

        # ---- 2. Reference beat (optional)
        ref_btn = QToolButton()
        ref_btn.setText("Reference beat")
        ref_btn.setCheckable(True)
        tools = self._action_row((self.adv_btn,), (ref_btn,))
        cl.insertLayout(cl.count()-1, tools)
        c, cl = _card()
        self.reference_card = c
        c.hide()
        ref_btn.toggled.connect(c.setVisible)
        b1 = QPushButton("Load…")
        b1.clicked.connect(self.load_reference)
        b2 = QPushButton("From song")
        b2.clicked.connect(self.use_song_beat)
        b_free = QPushButton("Free beats")
        b_free.clicked.connect(self._open_free_beats)
        self.ref_clear = QPushButton("Clear")
        self.ref_clear.clicked.connect(self.clear_reference)
        self.ref_clear.setVisible(False)
        cl.addLayout(self._action_row((b1, b2), (b_free, self.ref_clear)))
        self.ref_lbl = QLabel("")
        self.ref_lbl.setWordWrap(True)
        self.ref_lbl.setVisible(False)
        cl.addWidget(self.ref_lbl)
        row = QVBoxLayout()
        self.use_kit = QCheckBox("Sample drum hits and 808 on load")
        self.use_kit.setToolTip("Choose before loading. Shared beats can include the sampled hits.")
        self.use_kit.setChecked(False)
        self.use_tempo = QCheckBox("Keep its tempo && key")
        self.use_tempo.setChecked(True)
        self.teach = QPushButton("Save as a Director study")
        self.teach.clicked.connect(self._save_study)
        self.teach.setToolTip("Save anonymous measurements on this PC. Audio stays out of the study.")
        tip = QLabel("Load 4 seconds to 8 minutes. Full songs can teach the Director up to 256 bars.")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        row.addWidget(tip)
        row.addWidget(self.use_kit)
        self._ref_opts = (self.use_tempo, self.teach)
        for w in self._ref_opts:
            row.addWidget(w)
            w.hide()
        cl.addLayout(row)
        lay.addWidget(c)

        # ---- generate
        self.go = QPushButton("Generate beat")
        self.auto_pick = QCheckBox("Auto Producer")
        self.auto_pick.setChecked(True)
        self.auto_pick.setToolTip("Compare 12 drafts and pick three takes in the same key and tempo. "
                                  "Beat Brain remembers your last 8 beats in this style locally. "
                                  "Turn off for a single draft.")
        self.go.setObjectName("primary")
        self.go.setMinimumHeight(38)
        self.go.clicked.connect(self.generate)
        glass.glow(self.go, theme.BLUE, 22)
        self._sweep = glass.BusySweep(self.go)
        self.compare_btn = QPushButton("Compare…")
        self.compare_btn.setToolTip("Hear Hook, Space and Bounce at matched loudness before rendering a full beat.")
        self.compare_btn.clicked.connect(self.compare_takes)
        self.auto_pick.toggled.connect(self.compare_btn.setVisible)
        self.auto_pick.toggled.connect(self._fit_dock)
        lay.addLayout(self._action_row((self.go,), (self.compare_btn, self.auto_pick), card=False))
        self.prog = QProgressBar()
        self.prog.setRange(0, 100)
        self.prog.setTextVisible(True)
        self.prog.setVisible(False)
        lay.addWidget(self.prog)
        self.cancel_study = QPushButton("Cancel study")
        self.cancel_study.hide()
        self.cancel_study.clicked.connect(self._cancel_study)
        lay.addWidget(self.cancel_study)
        self._study_event = None

        # ---- 3. Result Workstation
        self.result, rl = _card()
        self.result.setVisible(False)
        self.take_row = QWidget()
        take_lay = QHBoxLayout(self.take_row)
        take_lay.setContentsMargins(0, 0, 0, 0)
        self.take_buttons = []
        for i, (name, tip) in enumerate((
            ("Hook", "A memorable opening phrase with a different ending on its return."),
            ("Space", "Leave gaps in the lead and backing parts for your own vocal."),
            ("Bounce", "Accentuate the offbeat kicks and play shorter bass notes."),
        )):
            btn = QPushButton(name)
            btn.setProperty("takeName", name)
            btn.setToolTip(tip)
            btn.setCheckable(True)
            btn.clicked.connect(lambda _, idx=i: self.select_take(idx))
            self.take_buttons.append(btn)
            take_lay.addWidget(btn)
        rl.addWidget(self.take_row)
        self.title = QLabel("")
        self.title.setObjectName("big")
        self.desc = QLabel("")
        self.desc.setObjectName("muted")
        self.desc.setWordWrap(True)
        self.title.setWordWrap(True)
        rl.addWidget(self.title)
        self.preview_btn = QToolButton()
        self.preview_btn.setText("Beat view")
        self.preview_btn.setCheckable(True)
        self.preview_btn.toggled.connect(self._toggle_stage)
        self.preview_btn.setVisible(self.win is not None)
        self.revoice_btn = QPushButton("Sounds")
        self.revoice_btn.setToolTip("Choose instruments, shape the backing band or add a vocal hook to this take.")
        voicings = QMenu(self.revoice_btn)
        recorded = S.session.installed()
        voicings.addAction("Studio band", lambda: self.revoice("session")).setVisible(recorded)
        voicings.addAction("All sampled", lambda: self.revoice("acoustic")).setVisible(recorded)
        self.restore_sounds = voicings.addAction("Restore original sounds", lambda: self.revoice("restore"))
        self.restore_sounds.setVisible(recorded)
        self.clip_action = voicings.addAction("Play recorded instrument")
        self.clip_action.setCheckable(True)
        self.clip_action.setVisible(False)
        self.clip_action.setToolTip("Switch between your recorded sound and the Melody instrument. The notes stay the same.")
        self.clip_action.triggered.connect(self.set_clip_playback)
        self.clean_clip_action = voicings.addAction("Clean up recording")
        self.clean_clip_action.setCheckable(True)
        self.clean_clip_action.setVisible(False)
        self.clean_clip_action.setToolTip("Compare the untreated recording with noise reduction and more even note levels.")
        self.clean_clip_action.triggered.connect(self.set_clip_cleanup)
        self.texture_action = voicings.addAction("Studio texture")
        self.texture_action.setCheckable(True)
        self.texture_action.setToolTip("Hear the same notes with or without the new drum, bass and instrument processing.")
        self.texture_action.triggered.connect(self.set_texture)
        self.density_menu = voicings.addMenu("Density")
        self.sends_menu = voicings.addMenu("Reverb and echo")
        self.sends_menu.setToolTipsVisible(True)
        self.room_actions, self.send_actions, self.send_masks = {}, {}, {}
        for key, name in E.sends.ROOMS.items():
            action = self.sends_menu.addAction(name)
            action.setCheckable(True)
            action.triggered.connect(lambda _, room=key: self.set_sends(room=room))
            self.room_actions[key] = action
        self.sends_menu.addSeparator()
        for key, name in E.sends.SWITCHES.items():
            action = self.sends_menu.addAction(name)
            action.setCheckable(True)
            action.triggered.connect(lambda on, field=key: self.set_sends(**{field: on}))
            self.send_actions[key] = action
        self.send_actions["duck"].setToolTip(
            "Make room for each new note. Let the reverb and echo rise in the gaps.")
        self.send_actions["reverse"].setToolTip("Allow reverse swells into hooks and reversed instrument effects.")
        self.send_actions["octave"].setToolTip("Allow half-speed layers, octave echoes and shimmer.")
        self.sends_menu.addSeparator()
        for name, label in E.sends.MASKS.items():
            menu = self.sends_menu.addMenu(label)
            menu.setToolTipsVisible(True)
            self.send_masks[name] = {}
            for part in E.sends.PARTS:
                action = menu.addAction(E.PART_LABEL[part])
                action.setCheckable(True)
                if name == "dry":
                    action.setToolTip("Bypass added room, echo, swells and instrument effects for this part.")
                action.triggered.connect(lambda on, mask=name, source=part: self.set_send_mask(mask, source, on))
                self.send_masks[name][part] = action
            menu.addSeparator()
            if name == "dry":
                menu.addAction("All dry", lambda: self.set_sends(dry=E.sends.PARTS))
            menu.addAction("Clear choices", lambda checked=False, mask=name: self.set_sends(**{mask: []}))
        self.ambience_menu = voicings.addMenu("Ambience")
        self.density_actions, self.scene_actions, self.level_actions = {}, {}, {}
        for key, label in E.balance.DENSITY.items():
            action = self.density_menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(lambda _, name=key: self.set_density(name))
            self.density_actions[key] = action
        for key, label in E.ambience.SCENES.items():
            if key == "auto":
                continue
            action = self.ambience_menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(lambda _, name=key: self.set_ambience(scene=name))
            self.scene_actions[key] = action
        self.ambience_menu.addSeparator()
        for key, label in E.ambience.LEVELS.items():
            action = self.ambience_menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(lambda _, name=key: self.set_ambience(level=name))
            self.level_actions[key] = action
        self.ambience_menu.addSeparator()
        self.vary_ambience = self.ambience_menu.addAction("New variation", lambda: self.set_ambience(shuffle=True))
        self.studio_balance = voicings.addAction("Studio balance")
        self.studio_balance.setCheckable(True)
        self.studio_balance.setToolTip(
            "Even out instrument levels, leave space for the singer and simplify rap drums. "
            "Select Full density to keep the busier pattern.")
        self.studio_balance.triggered.connect(self.set_studio_balance)
        self.connect_phrases = voicings.addAction("Connect phrases")
        self.connect_phrases.setCheckable(True)
        self.connect_phrases.setToolTip(
            "Carry the hook into the verse with softer drum accents, instrumental answers and sustained strings.")
        self.connect_phrases.triggered.connect(self.set_continuity)
        self.expression_menus = {}
        for key, label, choices in (("emotion", "Emotion", E.expression.EMOTIONS),
                                    ("arc", "Song arc", E.expression.ARCS)):
            menu = voicings.addMenu(label)
            actions = {}
            for setting, title in choices.items():
                action = menu.addAction(title)
                action.setCheckable(True)
                action.triggered.connect(lambda _, k=key, s=setting: self.set_expression(k, s))
                actions[setting] = action
            self.expression_menus[key] = menu, actions
        self.songcraft_actions = {}
        tips = {
            "hook_dynamics": "Introduce the hook early, vary the replies and bring the theme back at the close. Rap verses quote the hook in short gaps. Country verses get their own chord movement.",
            "hook_harmony": "Counter joins a held note on the last instrumental hook. Uses thirds or sixths, or one open fourth or fifth over suspended chords. Keeps earlier hooks, replies and solos intact. Leave room for a vocal hook pauses the harmony.",
            "hook_comp": "Keep the first two bars as the hook returns. Vary later guitar pinches, upstrokes, string entrances or keyboard answers while keeping the chords.",
            "key_answers": "Let an upper chord tone echo the hook between lines. Keep the bass steady and use fewer keys under a vocal.",
            "open_hook": "Keep the opening cue and short answers so you can sing or rap. Turn off to hear the full guide melody again.",
            "studio_depth": "Double acoustic guitars and shape fiddle, harmonica and pedal steel phrases. Rap and trap use timed echoes, wider hooks and a more defined 808.",
            "verse_lead": "Carry the tune through country verses with sung or instrumental phrases and space for fills. Turn off for a backing beat.",
            "verse_theme": "Develop the hook’s opening interval in the gaps between verse fills. Turn off to make room for a vocalist.",
            "pre_hook_changes": "Choose a different chord approach for each return to the hook. Longer builds start with slower changes. Turn off for the repeating four-bar progression.",
            "pre_hook_theme": "Borrow the next hook’s pickup, lift the melody and hold a note before the band comes in. Keeps breaks and written parts intact.",
            "vocal_lift": "Hint at the sung hook, then play short answers between vocal lines. Keeps the singer, harmonies, solos and country fills intact.",
            "bridge_theme": "Let Counter pick up the hook’s rhythm in the bridge, play an answer and lead back into the band. Keeps guitar solos and sung parts intact.",
            "outro_theme": "Use the hook’s timing to resolve the last instrumental phrase over the closing chord. Turn off for a single note on beat one.",
            "trade_leads": "Share the Melody fader with the original Counter player while the singer takes Counter. MIDI gives each player a separate track.",
        }
        for key, label in E.songcraft.OPTIONS.items():
            action = voicings.addAction(label)
            action.setCheckable(True)
            action.setToolTip(tips[key])
            action.triggered.connect(lambda enabled, option=key: self.set_songcraft(option, enabled))
            self.songcraft_actions[key] = action
        self.sub_menu = voicings.addMenu("808 sound")
        self.sub_menu.setToolTipsVisible(True)
        self.sub_actions = {}
        for key, (name, tip) in E.sub_bass.VOICES.items():
            action = self.sub_menu.addAction(name)
            action.setCheckable(True)
            action.setToolTip(tip)
            action.triggered.connect(lambda _, tone=key: self.set_sub(tone=tone))
            self.sub_actions[key] = action
        self.sub_menu.addSeparator()
        self.low_808 = self.sub_menu.addAction("Low register")
        self.low_808.setCheckable(True)
        self.low_808.setToolTip("Play the high D, D♯ and E roots one octave lower. The piano roll and MIDI follow.")
        self.low_808.triggered.connect(lambda enabled: self.set_sub(lower=enabled))
        self.sub_harmonics = self.sub_menu.addAction("Low-note harmonics")
        self.sub_harmonics.setCheckable(True)
        self.sub_harmonics.triggered.connect(lambda enabled: self.set_sub(presence=enabled))
        self.melodic_808 = self.sub_menu.addAction("Melodic pickups")
        self.melodic_808.setCheckable(True)
        self.melodic_808.triggered.connect(lambda enabled: self.set_sub(pickups=enabled))
        self.hat_menu = voicings.addMenu("Hi-hats")
        self.hat_menu.setToolTipsVisible(True)
        self.hat_actions = {}
        for key, (name, tip) in E.hi_hats.STYLES.items():
            action = self.hat_menu.addAction(name)
            action.setCheckable(True)
            action.setToolTip(tip)
            action.triggered.connect(lambda _, mode=key: self.set_hats(mode))
            self.hat_actions[key] = action
        self.hat_menu.addSeparator()
        self.hat_timing_menu = self.hat_menu.addMenu("Offbeat feel")
        self.hat_timing_menu.setToolTipsVisible(True)
        self.hat_timing_actions = {}
        for key, (name, tip) in E.hi_hats.TIMINGS.items():
            action = self.hat_timing_menu.addAction(name)
            action.setCheckable(True)
            action.setToolTip(tip)
            action.triggered.connect(lambda _, mode=key: self.set_hat_timing(mode))
            self.hat_timing_actions[key] = action
        self.roll_pitch_menu = self.hat_menu.addMenu("Roll pitch")
        self.roll_pitch_menu.setToolTipsVisible(True)
        self.roll_pitch_actions = {}
        for key, (name, tip) in E.hi_hats.PITCHES.items():
            action = self.roll_pitch_menu.addAction(name)
            action.setCheckable(True)
            action.setToolTip(tip)
            action.triggered.connect(lambda _, mode=key: self.set_roll_pitch(mode))
            self.roll_pitch_actions[key] = action
        self.backbeat_menu = voicings.addMenu("Backbeat")
        self.backbeat_menu.setToolTipsVisible(True)
        self.backbeat_actions = {}
        for key, (name, tip) in E.backbeat.STYLES.items():
            action = self.backbeat_menu.addAction(name)
            action.setCheckable(True)
            action.setToolTip(tip)
            action.triggered.connect(lambda _, mode=key: self.set_backbeat(mode))
            self.backbeat_actions[key] = action
        self.switch_menu = voicings.addMenu("Beat switch")
        self.switch_menu.menuAction().setToolTip(
            "Change how long the second verse plays in double time. Keep the same BPM, key and section lengths.")
        self.switch_actions = {}
        for bars, label in E.beat_switch.SPANS.items():
            action = self.switch_menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(lambda _=False, length=bars: self.set_switch_span(length))
            self.switch_actions[bars] = action
        self.switch_keys_menu = self.switch_menu.addMenu("Chord sound")
        self.switch_keys_menu.setToolTipsVisible(True)
        self.switch_keys_actions = {}
        for sid, label in [(None, "Keep original sound"), *E.beat_switch.KEYS.items()]:
            action = self.switch_keys_menu.addAction(label)
            action.setCheckable(True)
            action.setToolTip("Play the second verse switch on this sound. The original part returns afterward."
                              if sid else "Play the entire take with the Chords instrument.")
            action.triggered.connect(lambda _=False, sound=sid: self.set_switch_keys(sound))
            self.switch_keys_actions[sid] = action
        self.band_menu = voicings.addMenu("Backing band")
        self.band_menu.setToolTipsVisible(True)
        self.band_actions = {}
        hints = {
            "replies": "Let the guitar or keys answer the singer. On instrumentals, Counter answers the lead.",
            "voicing": "Spread held chord notes around the melody while keeping the same chord tones.",
            "turns": "Vary the kick at phrase endings. Auto bass plays a pickup. Space and low-energy takes keep their rests.",
        }
        for key, label in E.interplay.OPTIONS.items():
            action = self.band_menu.addAction(label)
            action.setCheckable(True)
            action.setToolTip(hints[key])
            action.triggered.connect(lambda checked, option=key: self.set_band(option, checked))
            self.band_actions[key] = action
        self.follow_kicks = self.band_menu.addAction("Fit kick and bass to new melody", self.follow_melody)
        self.follow_kicks.setToolTip(
            "Use the new melody's accents for kick and bass replies. Keep the kit, groove and hand-edited cells.")
        self.band_menu.addSeparator()
        self.band_on = self.band_menu.addAction("Turn all on", lambda: self.set_band("all", True))
        self.band_off = self.band_menu.addAction("Turn all off", lambda: self.set_band("all", False))
        self._sync_band({})
        self.effect_menu = voicings.addMenu("Instrument effect")
        self.beat_vocals = voicings.addAction("Generated vocals")
        self.beat_vocals.setCheckable(True)
        self.beat_vocals.setVisible(False)
        self.beat_vocals.triggered.connect(self._toggle_beat_vocals)
        self.vocal_hook_menu = voicings.addMenu("Vocal hook")
        self.vocal_hook_menu.menuAction().setVisible(recorded)
        self.vocal_hook_actions = {}
        for key,label in E.voices.MODES.items():
            action = self.vocal_hook_menu.addAction(label.replace("&", "&&"))
            action.setCheckable(True)
            action.triggered.connect(lambda _=False,mode=key: self.set_vocal_hook(mode))
            self.vocal_hook_actions[key] = action
        self.voice_layer_divider = self.vocal_hook_menu.addSeparator()
        self.voice_layers = {}
        for key,label in E.refrain.LAYERS.items():
            item = self.vocal_hook_menu.addAction(label)
            item.setCheckable(True)
            item.triggered.connect(lambda checked,layer=key: self.set_voice_layer(layer,checked))
            self.voice_layers[key] = item
        self.phrasing_divider = self.vocal_hook_menu.addSeparator()
        self.voice_options = {}
        for key,label in E.voices.vocal_phrasing.OPTIONS.items():
            action = self.vocal_hook_menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(lambda checked, option=key: self.set_voice_option(option, checked))
            self.voice_options[key] = action
        self._sync_voice_layers({})
        self.guitar_menu = voicings.addMenu("Guitar")
        self.guitar_modes = {}
        for key, label in E.guitar.MODES.items():
            option = self.guitar_menu.addAction(label)
            option.setCheckable(True)
            option.triggered.connect(lambda _=False, mode=key: self.set_guitar("mode",mode))
            self.guitar_modes[key] = option
        self.guitar_split = self.guitar_menu.addSeparator()
        self.guitar_options = {}
        for key, label in (("solo","Guitar solo"),("bends","Bends"),("slides","Slides")):
            option = self.guitar_menu.addAction(label)
            option.setCheckable(True)
            option.triggered.connect(lambda enabled, field=key: self.set_guitar(field,enabled))
            self.guitar_options[key] = option
        self.solo_split = self.guitar_menu.addSeparator()
        self.play_solo = self.guitar_menu.addAction("Play from solo")
        self.play_solo.triggered.connect(self.cue_solo)
        self.new_solo = self.guitar_menu.addAction("Try another solo")
        self.new_solo.setToolTip("Write a new guitar break over the same changes. Keep the hook and groove.")
        self.new_solo.triggered.connect(lambda: self.vary_solo())
        self.restore_solo = self.guitar_menu.addAction("Restore first solo")
        self.restore_solo.triggered.connect(lambda: self.vary_solo(restore=True))
        self.print_menus, self.print_actions = {}, {}
        for key, caption, choices in (("amount", "Effect amount", E.motion.AMOUNTS),
                                      ("placement", "Apply effect to", E.motion.PLACEMENTS)):
            menu = self.print_menus[key] = self.effect_menu.addMenu(caption)
            self.print_actions[key] = {}
            for value, text in choices.items():
                option = menu.addAction(text)
                option.setCheckable(True)
                option.triggered.connect(lambda _=False,k=key,v=value: self.set_effect_print(k, v))
                self.print_actions[key][value] = option
        self.effect_menu.addSeparator()
        self.effect_actions = {}
        for key, label in E.motion.NAMES.items():
            option = self.effect_menu.addAction(label)
            option.setCheckable(True)
            option.triggered.connect(lambda _=False, mode=key: self.set_effect(mode))
            self.effect_actions[key] = option
        self.finisher_menu = voicings.addMenu("Studio Finisher")
        self.finisher_menu.setToolTipsVisible(True)
        self.finisher_actions = {}
        for key, (label, tip) in E.finisher.CHOICES.items():
            option = self.finisher_menu.addAction(label)
            option.setCheckable(True)
            option.setToolTip(tip)
            option.triggered.connect(lambda _=False, mode=key: self.set_finisher(profile=mode))
            self.finisher_actions[key] = option
        self.finisher_menu.addSeparator()
        self.finisher_bloom = self.finisher_menu.addAction("Chorus bloom")
        self.finisher_bloom.setCheckable(True)
        self.finisher_bloom.setToolTip("Gently lift level and upper stereo width on Chorus / Hook sections.")
        self.finisher_bloom.triggered.connect(lambda enabled: self.set_finisher(chorus_bloom=enabled))
        self.finisher_unmask = self.finisher_menu.addAction("Lead & kick unmasking")
        self.finisher_unmask.setCheckable(True)
        self.finisher_unmask.setToolTip("Carve kick pocket in bass and Mid lead pocket in chords & counter.")
        self.finisher_unmask.triggered.connect(lambda enabled: self.set_finisher(unmask=enabled))
        self.finisher_menu.addSeparator()
        self.finisher_report_action = self.finisher_menu.addAction("Inspect Finishing Report…", self.show_finisher_report)
        self.finisher_report_action.setToolTip("View loudness (LUFS), true peak, punch, stereo width and 5-band tonal balance.")
        self.revoice_btn.setMenu(voicings)
        self.revoice_btn.setVisible(recorded)
        self.feel_btn = QPushButton("Feel")
        feel_menu = QMenu(self.feel_btn)
        for feel, label in (("laid back", "Laid back"), ("flowing", "Flowing"),
                            ("driving", "Driving"), ("straight", "As written")):
            feel_menu.addAction(label, lambda _=False, value=feel: self.set_feel(value))
        self.feel_btn.setMenu(feel_menu)
        self.expand_btn = QPushButton("Build song")
        forms = self.build_menu = QMenu(self.expand_btn)
        self.structure_menu = QMenu(self.expand_btn)
        self.intro_menu = self.structure_menu.addMenu("Intro")
        self.intro_actions = {}
        for bars, label in E.arrangement.INTRO_LENGTHS.items():
            action = self.intro_menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(lambda _=False, length=bars: self.set_intro(length))
            self.intro_actions[bars] = action
        self.verse_menu = self.structure_menu.addMenu("Verses")
        self.verse_actions = {}
        for count, label in E.arrangement.VERSE_COUNTS.items():
            action = self.verse_menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(lambda _=False, n=count: self.set_verses(n))
            self.verse_actions[count] = action
        self.intro_divider = self.structure_menu.addSeparator()
        self.structure_actions = {}
        for key,(label,_) in E.arrangement.STRUCTURES.items():
            action = self.structure_menu.addAction(label)
            action.triggered.connect(lambda _=False, name=key: self.set_structure(name))
            action.setCheckable(True)
            self.structure_actions[key] = action
        self.expand_btn.setToolTip("Arrange this take with verse variations, a returning hook and a new ending.")
        for form in ("auto_song", "song", "verse_first", "bridge_switch", "short"):
            forms.addAction(E.SONG_FORMS[form][0].split(" (")[0], lambda _=False, f=form: self.expand(f))
        self.expand_btn.setMenu(forms)
        rl.addLayout(self._action_row((self.preview_btn, self.revoice_btn), (self.feel_btn, self.expand_btn)))
        rl.addWidget(self.desc)
        self.form_lbl = QLabel("")
        self.form_lbl.setWordWrap(True)
        rl.addWidget(self.form_lbl)

        # Transport & Section-Jump Scrubber
        self.play_btn = QPushButton(glass.glyph_icon("play"), "Play")
        metrics = self.play_btn.fontMetrics()
        self.play_btn.setMinimumWidth(self.play_btn.sizeHint().width()
                                      + max(0, metrics.horizontalAdvance("Pause") - metrics.horizontalAdvance("Play")))
        self.play_btn.clicked.connect(self.toggle_play)
        stop = QPushButton(glass.glyph_icon("stop"), "")
        stop.setAccessibleName("Stop")
        stop.setFixedWidth(34)
        stop.setToolTip("Stop and return to start")
        stop.clicked.connect(lambda: self.stop(reset_pos=True))
        self.loop_btn = QToolButton()
        self.loop_btn.setText("Loop")
        self.loop_btn.setCheckable(True)
        self.loop_btn.setToolTip("Loop the selected section continuously while tweaking stems & drums")
        self.loop_btn.toggled.connect(self._loop_changed)
        self.pos_lbl = QLabel("Bar 1.1 · 0:00")
        self.pos_lbl.setWordWrap(True)
        from ..core.beatgen import director_taste
        self.rate_focus = QComboBox()
        self.rate_focus.setAccessibleName("What to rate")
        self.rate_focus.setToolTip("Rate the whole beat or just one part. The Director learns per genre on this PC.")
        self.rate_focus.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.rate_focus.setMinimumWidth(104)
        for key, label in director_taste.FOCUS.items():
            self.rate_focus.addItem(label, key)
        self._rated_choices = set()
        self.rate_focus.currentIndexChanged.connect(self._rating_buttons)
        self.like = QPushButton("Like")
        self.like.setObjectName("tiny")
        self.like.setToolTip("I like it: the Beat Brain leans this way next time")
        self.like.clicked.connect(lambda: self.rate(True))
        self.dislike = QPushButton("Dislike")
        self.dislike.setToolTip("Not for me: the Beat Brain moves away from this")
        self.dislike.clicked.connect(lambda: self.rate(False))
        self._play_row = (self.play_btn, stop, self.loop_btn, self.pos_lbl, self.like, self.dislike)
        self.pos_lbl.setObjectName("muted")
        rl.addWidget(self.pos_lbl)
        rl.addLayout(self._action_row((self.play_btn, stop, self.loop_btn),
                                      (self.rate_focus, self.like, self.dislike)))

        self.scrubber = SectionScrubber(self)
        self.scrubber.setToolTip("Click any section (e.g. Hook 1, Verse 1) to jump straight there!")
        self.scrubber.section_clicked.connect(self.jump_to_section)
        rl.addWidget(self.scrubber)
        self.director_button = QToolButton()
        self.director_button.setCheckable(True)
        self.director_button.setText("▸ Beat Director")
        self.director_button.setToolTip("Edit this take, hear a change, and check the Director’s notes.")
        self.director_button.setStyleSheet("QToolButton { border: none; text-align: left; }")
        self.director_button.toggled.connect(self._toggle_director)
        self.director_button.hide()
        self.director_notes = QLabel()
        self.director_notes.setTextFormat(Qt.PlainText)
        self.director_notes.setWordWrap(True)
        self.director_notes.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.director_notes.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.director_notes.hide()
        from .direction_desk import DirectionDesk
        self.director_desk = DirectionDesk(self)
        self.director_desk.hide()
        self.write_to_beat = QToolButton()
        self.write_to_beat.setText("Write to beat")
        self.write_to_beat.setToolTip("Open Lyrics at this take's tempo with its sections and drum cues.")
        self.write_to_beat.clicked.connect(self.write_lyrics)
        rl.addLayout(self._action_row((self.director_button,), (self.write_to_beat,)))
        rl.addWidget(self.director_desk)
        rl.addWidget(self.director_notes)

        self.finisher_panel = StudioFinisherPanel(self)
        self.finisher_panel.profile_selected.connect(lambda mode: self.set_finisher(profile=mode))
        self.finisher_panel.bloom_toggled.connect(lambda on: self.set_finisher(chorus_bloom=on))
        self.finisher_panel.unmask_toggled.connect(lambda on: self.set_finisher(unmask=on))
        self.finisher_panel.ab_toggled.connect(self._toggle_finisher_ab)
        self.finisher_panel.export_master_clicked.connect(self.save_mastered_wav)
        self.finisher_panel.master_external_clicked.connect(self.master_external_wav)
        rl.addWidget(self.finisher_panel)

        edit = QToolButton()
        edit.setText("Edit chords and mix")
        edit.setCheckable(True)
        edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        rl.addWidget(edit)
        self.editor = QWidget()
        self.editor.hide()
        edit.toggled.connect(self.editor.setVisible)
        edit_lay = QVBoxLayout(self.editor)
        edit_lay.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.editor)
        ch_header = QHBoxLayout()
        ch_header.addWidget(QLabel("Source chords"), 1)
        self.copy_chart = QToolButton()
        self.copy_chart.setText("Copy song chart")
        self.copy_chart.setToolTip("Copy the key, tempo, section times and chords for every bar.")
        self.copy_chart.clicked.connect(self._copy_chart)
        ch_header.addWidget(self.copy_chart)
        edit_lay.addLayout(ch_header)
        # Show two columns when both chord names fit.
        ch_grid = self._chord_grid = QGridLayout()
        ch_grid.setContentsMargins(0, 0, 0, 0)
        ch_grid.setHorizontalSpacing(5)
        ch_grid.setVerticalSpacing(4)
        self.chord_cards: list[tuple[QLabel, QToolButton]] = []
        for b_i in range(8):
            cf = QFrame()
            cf.setStyleSheet("QFrame { border: 1px solid rgba(255,255,255,0.09); border-radius: 5px; }")
            chl = QHBoxLayout(cf)
            chl.setContentsMargins(5, 2, 5, 2)
            chl.setSpacing(3)
            dn_c = QToolButton(); dn_c.setText("‹"); dn_c.setObjectName("tiny"); dn_c.setFixedSize(18, 20)
            dn_c.setToolTip(f"Lower Bar {b_i + 1} chord degree")
            dn_c.setAccessibleName(dn_c.toolTip())
            dn_c.clicked.connect(lambda _=False, idx=b_i: self._step_chord(idx, -1))
            clbl = QLabel(f"Bar {b_i + 1}")
            clbl.setAlignment(Qt.AlignCenter)
            clbl.setStyleSheet("border: none; font-weight: 600; font-size: 8.5pt;")
            up_c = QToolButton(); up_c.setText("›"); up_c.setObjectName("tiny"); up_c.setFixedSize(18, 20)
            up_c.setToolTip(f"Raise Bar {b_i + 1} chord degree")
            up_c.setAccessibleName(up_c.toolTip())
            up_c.clicked.connect(lambda _=False, idx=b_i: self._step_chord(idx, 1))
            q_btn = QToolButton(); q_btn.setText("▾"); q_btn.setObjectName("tiny"); q_btn.setFixedSize(18, 20)
            q_btn.setToolTip("Choose a chord for this bar. Add9 keeps the third and fifth; "
                             "6/9 pairs a sixth with a ninth. Sus2 and Sus4 replace the third.")
            q_btn.setAccessibleName(f"Bar {b_i+1} chord quality")
            q_btn.setPopupMode(QToolButton.InstantPopup)
            qm = QMenu(q_btn)
            for qk in T.CHORD_QUALITIES:
                qm.addAction(T.QUALITY_LABELS[qk],
                             lambda _=False, idx=b_i, q=qk: self._set_chord_quality(idx, q))
            q_btn.setMenu(qm)
            chl.addWidget(dn_c)
            chl.addWidget(clbl, 1)
            chl.addWidget(up_c)
            chl.addWidget(q_btn)
            ch_grid.addWidget(cf, b_i // 2, b_i % 2)
            self.chord_cards.append((clbl, q_btn))
        ch_grid.setColumnStretch(0, 1)
        ch_grid.setColumnStretch(1, 1)
        edit_lay.addLayout(ch_grid)

        # Stem Mixer Grid (Sound + Audition + Level + Reroll + Octave + Mute + Solo)
        grid = QGridLayout()
        grid.setHorizontalSpacing(5)
        self.part_rows = {}
        self.part_labels = {}
        self.part_sliders = {}
        self.part_solos = {}
        self.part_levels = {}
        for r, part in enumerate(E.PARTS):
            lbl = QLabel({"bass": "Bass", "counter": "Counter"}.get(part, E.PART_LABEL[part]))
            self.part_labels[part] = lbl
            combo = QComboBox()
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(4)
            combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            combo.activated.connect(lambda _i, p=part: self._sound_changed(p))
            aud = QToolButton()
            aud.setIcon(glass.glyph_icon("play", px=13))
            aud.setObjectName("tiny")
            aud.setFixedSize(26, 24)
            aud.setToolTip(f"Hear one bar of {E.PART_LABEL[part].lower()} from the playhead. Skips silent bars.")
            aud.setAccessibleName(aud.toolTip())
            aud.clicked.connect(lambda _=False, p=part: self.audition_part_sound(p))
            vol, level = self._level_control(part, E.PART_LABEL[part])
            again = QToolButton()
            again.setText("Reroll")
            again.setToolTip(f"New {E.PART_LABEL[part].lower()} (keeps everything else)")
            again.clicked.connect(lambda _=False, p=part: self.reroll(p))

            oct_box = None
            if part in ("bass", "chords", "melody", "counter"):
                oct_box = QWidget()
                oh = QHBoxLayout(oct_box)
                oh.setContentsMargins(0, 0, 0, 0)
                oh.setSpacing(2)
                dn = QToolButton(); dn.setText("-8v"); dn.setObjectName("tiny"); dn.setFixedSize(28, 22)
                dn.setToolTip(f"Drop {E.PART_LABEL[part].lower()} down 1 octave")
                dn.clicked.connect(lambda _=False, p=part: self.shift_octave(p, -1))
                up = QToolButton(); up.setText("+8v"); up.setObjectName("tiny"); up.setFixedSize(28, 22)
                up.setToolTip(f"Lift {E.PART_LABEL[part].lower()} up 1 octave")
                up.clicked.connect(lambda _=False, p=part: self.shift_octave(p, 1))
                oh.addWidget(dn)
                oh.addWidget(up)

            mute = QCheckBox("on")
            mute.setChecked(True)
            mute.setToolTip("Include this stem in the mix")
            mute.setAccessibleName(f"Include {E.PART_LABEL[part]} in the mix")
            mute.toggled.connect(lambda _, p=part: self._part_mute_changed(p))

            solo = QToolButton()
            solo.setText("S")
            solo.setObjectName("tiny")
            solo.setCheckable(True)
            solo.setFixedSize(24, 22)
            solo.setToolTip(f"Solo {E.PART_LABEL[part]}")
            solo.setAccessibleName(solo.toolTip())
            solo.toggled.connect(lambda *_: self._remix())

            grid.addWidget(lbl, 2*r, 0)
            grid.addWidget(combo, 2*r, 1, 1, 3)
            grid.addWidget(aud, 2*r, 4)
            grid.addWidget(level, 2*r, 5)
            grid.addWidget(vol, 2*r+1, 0, 1, 2)
            grid.addWidget(again, 2*r+1, 2)
            if oct_box is not None:
                grid.addWidget(oct_box, 2*r+1, 3)
            grid.addWidget(mute, 2*r+1, 4)
            grid.addWidget(solo, 2*r+1, 5)
            self.part_rows[part] = (combo, again, mute)
            self.part_solos[part] = solo
        grid.setColumnStretch(1, 1)
        edit_lay.addLayout(grid)

        self.fx_row = QWidget()
        self.fx_row.setToolTip("Level of the transition and ambience stem. Instrument effects stay with their parts.")
        fx = QHBoxLayout(self.fx_row)
        fx.setContentsMargins(0, 0, 0, 0)
        fx.setSpacing(5)
        fx.addWidget(QLabel("FX & ambience"))
        vol, level = self._level_control("fx", "Transitions and ambience")
        fx.addWidget(vol, 1)
        fx.addWidget(level)
        self.fx_play = QToolButton()
        self.fx_play.setIcon(glass.glyph_icon("play", px=13))
        self.fx_play.setObjectName("tiny")
        self.fx_play.setFixedSize(26, 24)
        self.fx_play.setToolTip("Hear the next bar of transitions or ambience.")
        self.fx_play.setAccessibleName(self.fx_play.toolTip())
        self.fx_play.clicked.connect(lambda: self.audition_part_sound("fx"))
        fx.addWidget(self.fx_play)
        self.fx_on = QCheckBox("on")
        self.fx_on.setChecked(True)
        self.fx_on.setAccessibleName("Include transitions and ambience in the mix")
        self.fx_on.toggled.connect(lambda *_: self._remix())
        fx.addWidget(self.fx_on)
        edit_lay.addWidget(self.fx_row)
        self.fx_row.hide()

        groove = QHBoxLayout()
        self.bass_mode = QComboBox()
        self.fill_mode = QComboBox()
        for box, field, choices in ((self.bass_mode,"bass",E.rhythm.BASS_MODES),
                                    (self.fill_mode,"fills",E.rhythm.FILL_MODES)):
            for mode, name in choices.items():
                box.addItem(name,mode)
            box.activated.connect(lambda _, key=field, widget=box: self._change_groove(key, widget.currentData()))
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(6)
            box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            groove.addWidget(box,1)
        self.rhythm_pair = QToolButton()
        self.rhythm_pair.setText("Solo pair")
        self.rhythm_pair.setToolTip("Solo drums and bass together. Click again for the full mix.")
        self.rhythm_pair.setCheckable(True)
        self.rhythm_pair.clicked.connect(self._solo_pair)
        groove.addWidget(self.rhythm_pair)
        rl.addLayout(groove)

        # Collapsible drum sequencer
        self.seq_btn = QToolButton()
        self.seq_btn.setText("▸ Drum sequencer and rolls")
        self.seq_btn.setCheckable(True)
        self.seq_btn.setStyleSheet("QToolButton { border: none; text-align: left; }")
        self.seq_btn.toggled.connect(self._toggle_seq)
        rl.addWidget(self.seq_btn)
        self.sequencer = DrumStepSequencer(self._apply_drum_grid_bars)
        self.sequencer.audition.connect(self._audition_step)
        self.sequencer.setVisible(False)
        self.seq_scroll = QScrollArea()
        self.seq_scroll.setWidgetResizable(True)
        self.seq_scroll.setMinimumHeight(330)
        self.seq_scroll.setWidget(self.sequencer)
        self.seq_scroll.hide()
        rl.addWidget(self.seq_scroll)

        # Collapsible Piano Roll Editor (+ Pop-out button)
        pr_toggle_row = QHBoxLayout()
        self.pr_btn = QToolButton()
        self.pr_btn.setText("▸ Piano roll")
        self.pr_btn.setCheckable(True)
        self.pr_btn.setStyleSheet("QToolButton { border: none; text-align: left; }")
        self.pr_btn.toggled.connect(self._toggle_pianoroll)
        pop_pr = QToolButton()
        pop_pr.setText("Pop out")
        pop_pr.setToolTip("Open Piano Roll in a full-size floating window")
        pop_pr.clicked.connect(self.open_pianoroll_dialog)
        pr_toggle_row.addWidget(self.pr_btn, 1)
        pr_toggle_row.addWidget(pop_pr)
        rl.addLayout(pr_toggle_row)

        self.pianoroll = BeatPianoRollWidget(self._apply_pianoroll_edits, self)
        self.pianoroll.canvas.preview = self._audition_roll
        self.pianoroll.setVisible(False)
        self.roll_scroll = QScrollArea()
        self.roll_scroll.setWidgetResizable(True)
        self.roll_scroll.setMinimumHeight(365)
        self.roll_scroll.setWidget(self.pianoroll)
        self.roll_scroll.hide()
        rl.addWidget(self.roll_scroll)

        # Collapsible Section Arrangement & Transitions Strip
        self.arr_btn = QToolButton()
        self.arr_btn.setText("▸ Arrangement and transitions")
        self.arr_btn.setCheckable(True)
        self.arr_btn.setStyleSheet("QToolButton { border: none; text-align: left; }")
        self.arr_btn.toggled.connect(self._toggle_arr)
        rl.addWidget(self.arr_btn)

        self.arr_box = QFrame()
        self.arr_box.setObjectName("glassCard")
        self.arr_box.setVisible(False)
        arr_lay = QVBoxLayout(self.arr_box)
        arr_lay.setContentsMargins(8, 8, 8, 8)
        arr_lay.setSpacing(5)
        tr_cfg_row = QGridLayout()
        self.drop_combo = QComboBox()
        self.final_drop_combo = QComboBox()
        self.final_drop_combo.addItem("Same as earlier hooks", None)
        for i, (label, combo) in enumerate((("Before hooks", self.drop_combo),
                                             ("Final return", self.final_drop_combo))):
            combo.setAccessibleName(label + " · Break length")
            combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            for beats, text in workstation.BREAKS.items():
                combo.addItem(text, beats)
            tr_cfg_row.addWidget(QLabel(label), i, 0)
            tr_cfg_row.addWidget(combo, i, 1)
        tr_cfg_row.setColumnStretch(1, 1)
        self.drop_combo.setCurrentIndex(1)
        self.drop_combo.setToolTip("Pause the band at the end of a verse, pre-hook or bridge leading to a hook.")
        self.final_drop_combo.setToolTip("Set a separate pause before the last hook when the hook repeats.")
        self.tape_stop_chk = QCheckBox("Tape stop at bridge exit")
        self.intro_sweep_chk = QCheckBox("Filtered Intro open-up")
        self.intro_sweep_chk.setChecked(True)
        apply_arr = QPushButton("Apply arrangement")
        apply_arr.setObjectName("primary")
        apply_arr.clicked.connect(self._apply_arrangement_edits)
        arr_lay.addLayout(tr_cfg_row)
        arr_lay.addWidget(self.tape_stop_chk)
        arr_lay.addWidget(self.intro_sweep_chk)
        arr_lay.addWidget(apply_arr)
        self.sec_rows_lay = QVBoxLayout()
        self.sec_rows_lay.setSpacing(3)
        arr_lay.addLayout(self.sec_rows_lay)
        self._sec_widgets: list[tuple[str, float, QComboBox, dict[str, QCheckBox]]] = []
        rl.addWidget(self.arr_box)

        # Output / Export Bar (responsive 3x2 grid so docked tabs never clip)
        out_grid = QGridLayout()
        out_grid.setContentsMargins(0, 0, 0, 0)
        out_grid.setHorizontalSpacing(5)
        out_grid.setVerticalSpacing(4)
        self.add_btn = QPushButton("Add to song")
        self.add_btn.setObjectName("primary")
        m = QMenu(self.add_btn)
        m.addAction("As the beat (one track + section markers)", lambda: self.add_to_song(False))
        self.add_recording = m.addAction("For recording vocals (6 dB headroom)", lambda: self._recording_mix(True))
        m.addAction("As stems (drums, bass, chords, melody, counter + FX)", lambda: self.add_to_song(True))
        m.addSeparator()
        self.keep_project_beat = m.addAction("Keep editable beat in project")
        self.keep_project_beat.setCheckable(True)
        self.keep_project_beat.setChecked(True)
        self.keep_project_beat.setToolTip("Save the beat request, notes, players and mix with this song. "
                                          "For imported clips and sampled kits, save the beat separately.")
        m.setToolTipsVisible(True)
        self.add_btn.setMenu(m)
        self.save_lib_btn = QPushButton("+ Beat Library")
        self.save_lib_btn.setToolTip("Save this beat + its editable plan straight into your SIB Beat Library")
        self.save_lib_btn.clicked.connect(self.save_to_library)
        wav = QPushButton("Save WAV…")
        wav.clicked.connect(self.save_wav)
        stems_pack = QPushButton("Export Stems Pack…")
        stems_pack.setToolTip("Export aligned 24-bit WAV stems + Full Mix + MIDI + .sibbeat plan to a folder")
        stems_pack.clicked.connect(self.export_stems_folder)
        mid = QPushButton("Export MIDI…")
        mid.clicked.connect(self.save_midi)
        mid.setToolTip("Export multi-track MIDI (including 808 pitch-bend glides) for FL Studio, Ableton, Logic…")
        save_pl = QPushButton("Save .sibbeat…")
        save_pl.setToolTip("Save the editable performance, faders, mutes and solos")
        save_pl.clicked.connect(self.save_plan_file)
        self._out_row = (self.add_btn, self.save_lib_btn, stems_pack, wav, mid, save_pl)
        output = QHBoxLayout()
        output.addWidget(self.add_btn, 1)
        self.save_lib_btn.setText("Library")
        output.addWidget(self.save_lib_btn)
        export = QPushButton("Save")
        menu = QMenu(export)
        menu.setToolTipsVisible(True)
        for original in (wav, save_pl, mid, stems_pack):
            original.setParent(self.result)
            original.hide()
            action = menu.addAction(original.text(), original.click)
            action.setToolTip(original.toolTip())
            if original is wav:
                action.setToolTip("24-bit stereo WAV of the master you hear in Beat Maker.")
                self.save_recording = menu.addAction("Save recording WAV…", lambda: self._recording_mix(False))
                self.save_recording.setToolTip(
                    "24-bit stereo before mastering, with at least 6 dB of headroom. "
                    "Keeps the current faders, solos, mutes and effects.")
        export.setMenu(menu)
        output.addWidget(export)
        rl.insertLayout(7, output)
        lay.addWidget(self.result)

        # ---- 4. Beat Brain
        learn_btn = QToolButton()
        learn_btn.setText("Beat Brain and instruments")
        learn_btn.setCheckable(True)
        lay.addWidget(learn_btn)
        c, cl = _card()
        c.hide()
        learn_btn.toggled.connect(c.setVisible)
        self.brain_lbl = QLabel("")
        self.brain_lbl.setWordWrap(True)
        self.brain_lbl.setObjectName("muted")
        cl.addWidget(self.brain_lbl)
        self.learn_takes = QPushButton("Learn from takes…")
        self.learn_takes.setToolTip("Pick different favourites for the drums, melody, vocal space and instruments.")
        self.learn_takes.hide()
        self.learn_takes.clicked.connect(self._teach_takes)
        cl.addWidget(self.learn_takes)
        self.memory_card = c
        self.study_state = QLabel()
        self.study_state.setWordWrap(True)
        cl.addWidget(self.study_state)
        self.study_files = QPushButton("Study audio files…")
        self.study_files.setToolTip("Select one or more complete beats. Learn timing and balance without copying audio.")
        self.study_files.clicked.connect(self._learn_files)
        self.study_take = QPushButton("Study this beat")
        self.study_take.setToolTip("Learn the full arrangement, playing and groove of the current take. Apply edits first.")
        self.study_take.setEnabled(False)
        self.study_take.clicked.connect(self._study_take)
        cl.addLayout(self._action_row((self.study_take,), (self.study_files,)))
        self.study_result = QLabel()
        self.study_result.setWordWrap(True)
        self.study_result.setObjectName("muted")
        self.study_result.hide()
        cl.addWidget(self.study_result)
        lib = QPushButton("Study my Beat Library")
        lib.setToolTip("Save complete song measurements from this PC, up to 48 studies in all.")
        lib.clicked.connect(self.learn_library)
        load = QPushButton("Import studies…")
        load.clicked.connect(self._import_studies)
        self.send_studies = QPushButton("Export studies…")
        self.send_studies.clicked.connect(self._export_studies)
        self.drop_studies = QPushButton("Forget all studies…")
        self.drop_studies.clicked.connect(self._forget_studies)
        forget = QPushButton("Reset ratings and history")
        forget.clicked.connect(self.forget)
        cl.addLayout(self._action_row((load,), (self.send_studies,)))
        cl.addLayout(self._action_row((lib,), (self.drop_studies,)))
        cl.addWidget(forget)
        lay.addWidget(c)
        if not S.have_soundfont():
            status = ("Recorded instruments and genre kits are ready." if S.session.installed()
                      else "The recording library is missing. Using SIB synths.")
            warn = QLabel(f"{status} For more sounds, put MuseScore_General.sf2 or .sf3 in {S.instruments_dir()}.")
            warn.setWordWrap(True)
            warn.setObjectName("muted")
            cl.addWidget(warn)
        lay.addStretch(1)
        self._fill_sounds()
        self._update_brain()

    # ------------------------------------------------------------------ toggles & helpers
    def _action_row(self, first, second, *, card=True):
        """Keep related actions together when the inspector is docked."""
        row = QHBoxLayout()
        row.setSpacing(5)
        for group in (first, second):
            line = QHBoxLayout()
            line.setSpacing(5)
            for button in group:
                line.addWidget(button)
            row.addLayout(line)
        self._action_rows.append((row, card))
        return row

    def _fit_dock(self):
        if not hasattr(self, "_chord_grid"):
            return
        # Use the viewport, since the body itself can still be as wide as
        # the previous arrangement.
        body = self.viewport().width() - self.widget().layout().contentsMargins().left()*2
        card = body - self.result.layout().contentsMargins().left()*2 - self.result.frameWidth()*2
        if hasattr(self, "seq_scroll"):
            frame = 2*self.seq_scroll.frameWidth()
            self.sequencer.fit_width(card-frame)
            required = self.sequencer.layout().sizeHint()
            extra = self.seq_scroll.horizontalScrollBar().sizeHint().height() if (
                self.sequencer.minimumSizeHint().width() > card-frame) else 0
            self.seq_scroll.setFixedHeight(required.height()+frame+extra+2*self.sequencer.frameWidth())
        for row, inset in self._action_rows:
            needed = sum(row.itemAt(i).minimumSize().width() for i in (0, 1)) + row.spacing()
            row.setDirection(QBoxLayout.TopToBottom if needed > (card if inset else body)
                             else QBoxLayout.LeftToRight)

        fields = 2 if card >= 426 else 1
        if fields != self._producer_columns:
            self._producer_columns = fields
            grid = self.adv_box.layout()
            grid.setColumnStretch(3, int(fields == 2))
            for i, cell in enumerate(self._producer_cells):
                grid.addWidget(cell, *divmod(i, 2*fields))

        # A long altered chord can need an entire row in a narrow dock.
        grid = self._chord_grid
        widths = [label.parentWidget().minimumSizeHint().width() if not label.parentWidget().isHidden() else 0
                  for label, _ in self.chord_cards]
        needed = max(widths[::2]) + max(widths[1::2]) + grid.horizontalSpacing()
        columns = 2 if needed <= card else 1
        if columns != self._chord_columns:
            self._chord_columns = columns
            grid.setColumnStretch(1, int(columns == 2))
            for i, (label, _) in enumerate(self.chord_cards):
                grid.addWidget(label.parentWidget(), *divmod(i, columns))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_dock()

    def _next_gen(self) -> int:
        self._flow_owner = id(getattr(self.state, "project", None))
        self._render_gen += 1
        return self._render_gen

    def write_lyrics(self):
        """Write to this preview without inserting audio or retiming the project."""
        if self.plan and not self._busy_now:
            self._offer_flow(explicit=True)

    def _offer_flow(self, *, explicit=False):
        lyrics = getattr(self.win, "lyrics", None)
        project = getattr(self.state, "project", None)
        if lyrics is None or project is None:
            return
        backed = any(t.clips for t in project.beat_tracks())
        if not explicit and (backed or getattr(self, "_flow_owner", None) != id(project)):
            return
        chart = getattr(self._unit_proc_stems, "flow", None)
        if explicit:
            self.win._show_tab(lyrics)
            if not backed and chart and chart != project.lyrics.get("flow"):
                project.lyrics["flow"] = chart
                project.dirty = True
        lyrics.set_beat_map(chart, self.plan.get("title", ""))
        if explicit:
            lyrics.open_director()

    def _hear_direction(self, audio):
        _play_oneshot(audio, self.sr)

    def _toggle_director(self, on):
        self.director_button.setText(("▾ " if on else "▸ ") + "Beat Director")
        self.director_desk.setVisible(on)
        self.director_notes.setVisible(on and bool(self.director_notes.text()))
        if on and self.isVisible() and not glass.reduced_motion():
            glass.fade_in(self.director_desk, ms=160)

    def _sync_director(self, plan):
        # A saved take describes how it was written. It cannot change the next brief.
        report = plan.get("director")
        report = report if isinstance(report, dict) else {}
        summary, notes = report.get("summary"), report.get("notes")
        lines = [summary.strip()[:320]] if isinstance(summary, str) and summary.strip() else []
        if isinstance(notes, list):
            lines.extend("• " + text.strip()[:320] for text in notes[:6] if isinstance(text, str) and text.strip())
        self.director_notes.setText("\n".join(lines))
        self.director_button.setVisible(True)
        self.director_notes.setVisible(bool(lines) and self.director_button.isChecked())
        self.director_desk.refresh()

    def _toggle_adv(self, on):
        self.adv_box.setVisible(on)
        if on and self.isVisible() and not glass.reduced_motion():
            glass.fade_in(self.adv_box,ms=160)
        self.adv_btn.setText(("▾ " if on else "▸ ") + "Producer controls")

    def _toggle_seq(self, on):
        self.seq_scroll.setVisible(on)
        self.sequencer.setVisible(on)
        self.seq_btn.setText(("▾ " if on else "▸ ") + "Drum sequencer and rolls")
        if on:
            self._fit_dock()

    def _toggle_pianoroll(self, on):
        self.roll_scroll.setVisible(on)
        self.pianoroll.setVisible(on)
        self.pr_btn.setText(("▾ " if on else "▸ ") + "Piano roll")

    def _toggle_arr(self, on):
        self.arr_box.setVisible(on)
        self.arr_btn.setText(("▾ " if on else "▸ ") + "Arrangement and transitions")

    def open_pianoroll_dialog(self):
        if not self.plan:
            return
        # Use a single editor so that expanding, applying and closing the
        # window cannot leave two different drafts of the same part.
        if not self.pianoroll.canvas.plan:
            self.pianoroll.load_plan(E.pattern_for_editing(self.plan))
        height = self.pianoroll.canvas.minimumHeight()
        dlg = BeatPianoRollDialog(self.plan, self._apply_pianoroll_edits, parent=self,
                                  editor=self.roll_scroll.takeWidget())
        try:
            dlg.exec()
        finally:
            self.pianoroll.canvas.setMinimumHeight(height)
            self.roll_scroll.setWidget(self.pianoroll)
            self.pianoroll.setVisible(self.pr_btn.isChecked())
            dlg.deleteLater()

    def _voice_brief(self):
        """Remember a deliberate retry without retaining the source audio."""
        if self.theme_picker.currentData():
            return ("theme", self.theme_picker.currentData())
        if self.idea.text().strip() and self.idea.text() != self._voice_suggestion:
            return ("idea",)
        if self.seed_box.text() or self.ref:
            style = self.style.currentData()
            band = self.country_feel.currentData() if style == "country" else None
            return ("fixed", self.seed_box.text(), style, self.mood.currentData(), band, id(self.ref))
        return None

    def _voice_check_retry(self):
        if not self.include_voice.isChecked():
            self._voice_retry = None
        elif self._voice_retry is not None and self._voice_retry != self._voice_brief():
            self.include_voice.setChecked(False)

    def _voice_after_generation(self, brief):
        # The playback mute belongs to the finished take. This switch
        # only controls whether to request a singer on the next take.
        if brief is None or brief != self._voice_brief():
            self.include_voice.setChecked(False)
        self._voice_retry = brief if self.include_voice.isChecked() else None

    def _voice_project_changed(self):
        # Restoring a version of this same song also emits project_replaced.
        if self.state.project is not self._voice_project:
            self._voice_project = self.state.project
            self.include_voice.setChecked(False)

    def _theme_changed(self, index):
        if index > 0:
            self.study_choice.setCurrentIndex(0)
        key = self.theme_picker.itemData(index)
        if key:
            self.include_voice.setChecked(False)
        self.theme_mode.setVisible(bool(key))
        self.theme_note.setVisible(bool(key))
        if not key:
            self.theme_mode.setCurrentIndex(0)
            return
        if self.ref:
            self.clear_reference()
        s = workstation.songbook.get(key)
        mode = workstation.songbook.source_scale(s)
        self.theme_note.setText(
            f"{s['composer']} · {s['published']} · {len(s['degrees'])} bars. "
            f"Auto uses {T.key_name(s['key'], mode)} at {s['bpm']} BPM. Choose any genre below.")
        self.theme_note.setToolTip(s["edition"])

    def _select_preset(self, index):
        if index == 1:
            self._fill_preset({})
            self._preset_controls = ()
            self.preset_picker.setCurrentIndex(0)
            self._status("Preset settings reset. The current take is unchanged.")
        elif self.preset_picker.itemData(index):
            self.apply_preset(self.preset_picker.itemData(index))

    def _edit_idea(self, text, replacing=False):
        self._voice_suggestion = None
        self.preset_picker.setCurrentIndex(0)
        # Adding an instrument to the preset keeps its groove. Replacing the
        # entire brief releases its overrides, including those below the fold.
        # Sliders and menus the musician has since changed remain theirs.
        if not text.strip() or replacing:
            self.include_voice.setChecked(False)
            for control, chosen, default in self._preset_controls:
                if isinstance(control, QComboBox):
                    if control.currentData() == chosen:
                        control.setCurrentIndex(control.findData(default))
                elif control.value() == chosen:
                    control.setValue(default)
            self._preset_controls = ()

    def _country_controls(self):
        country = self.style.currentData() == "country"
        show = (country and self.density_combo.currentData() != "original"
                and not (self.theme_picker.currentData() or self.ref))
        self.country_row.setVisible(show)
        self.flow_label.setVisible(not country)
        self.flow_combo.setVisible(not country)
        if not show:
            self.country_feel.setCurrentIndex(0)
        self.direction_combo.setEnabled(self.country_feel.currentData() == "auto")

    def _clock_edited(self, field):
        if not self._setting_clock:
            self._preset_controls = [row for row in self._preset_controls if row[0] is not field]

    def _country_changed(self):
        feel = self.country_feel.currentData()
        chosen = feel != "auto"
        self.direction_combo.setEnabled(not chosen)
        if chosen:
            lo, hi = E.country.TEMPOS[feel]
            self.bpm.setSpecialValueText(f"Auto {lo}–{hi} BPM")
        else:
            self.bpm.setSpecialValueText("BPM: auto")
        # Restore a preset's timing on returning to From idea. A tempo or
        # swing the artist set by hand is no longer in _preset_controls.
        self._setting_clock = True
        try:
            for control, value, default in self._preset_controls:
                if control in (self.bpm, self.swing_slider):
                    before, after = (value, default) if chosen else (default, value)
                    if control.value() == before:
                        control.setValue(after)
        finally:
            self._setting_clock = False

    def _fill_preset(self, spec):
        self.study_choice.setCurrentIndex(0)
        self.country_feel.setCurrentIndex(0)
        self._voice_suggestion = None
        self.include_voice.setChecked(False)
        self.theme_picker.setCurrentIndex(0)
        controls = dict(style=self.style, mood=self.mood, emotion=self.emotion_combo, arc=self.arc_combo,
                        progression=self.prog_combo, chord_rhythm=self.rhythm_combo,
                        flow=self.flow_combo, bpm=self.bpm, energy=self.energy_slider, swing=self.swing_slider,
                        drive=self.drive_slider, glide=self.glide_slider, humanize=self.humanize_slider)
        inherited = []
        for key, control in controls.items():
            default = workstation.PRESET_DEFAULTS[key]
            value = spec.get(key, default)
            if isinstance(control, QComboBox):
                control.setCurrentIndex(max(0, control.findData(value)))
                value = control.currentData()
            else:
                control.setValue(int(value if value is not None else default))
                value = control.value()
            if value != default:
                inherited.append((control, value, default))
        self._preset_controls = inherited

    def apply_preset(self, spec: dict):
        """Fill Beat Maker controls from a one-click producer blueprint."""
        spec = workstation._creation_preset(spec)
        self.preset_picker.setCurrentIndex(max(0,self.preset_picker.findText(spec.get("name",""))))
        self.idea.setText(spec.get("idea", ""))
        self._fill_preset(spec)
        self._status(f"{spec.get('name', 'Preset')} · Ready to generate")

    def _open_free_beats(self):
        if self.win and hasattr(self.win, "open_beat_sources"):
            self.win.open_beat_sources(0)

    def showEvent(self, e):
        super().showEvent(e)
        self._fit_dock()
        if self.stage and hasattr(self.win, "beat_cover"):
            self.win.beat_cover.dismissed = False
            self.win.beat_cover.refresh()
        if self.stage and self.preview_btn.isChecked():
            self._toggle_stage(True)
        if not getattr(self, "_warmed", False):
            self._warmed = True
            S.warm_up_soundfont()

    def _fill_sounds(self):
        kinds = {"drums": "drums", "bass": "bass", "chords": "melodic", "melody": "melodic", "counter": "melodic"}
        for part, (combo, *_rest) in self.part_rows.items():
            combo.blockSignals(True)
            combo.clear()
            grouped = S.catalog_grouped(kinds[part])
            model: QStandardItemModel = combo.model()
            for g_idx, (g_title, items) in enumerate(grouped):
                if len(grouped) > 1:
                    if g_idx > 0:
                        combo.insertSeparator(combo.count())
                    combo.addItem(f"── {g_title} ──", None)
                    hdr_item = model.item(combo.count() - 1)
                    if hdr_item is not None:
                        hdr_item.setFlags(Qt.NoItemFlags)
                for sid, lbl in items:
                    combo.addItem(lbl, sid)
            combo.blockSignals(False)

    def _set_combo(self, part, sid):
        combo = self.part_rows[part][0]
        i = combo.findData(sid)
        if i < 0:
            combo.addItem(S.label(sid), sid)
            i = combo.count() - 1
        combo.blockSignals(True)
        combo.setCurrentIndex(i)
        combo.blockSignals(False)

    def _can_audition(self):
        engine = getattr(self.win, "engine", None)
        return not (self._busy_now or engine and (engine.recording or engine.playing
                    or getattr(engine, "take_audition", None) is not None))

    @staticmethod
    def _matches_reference(plan, source):
        """Check the saved analysis without embedding a recording in the plan."""
        if not source or not source[1]:
            return False
        expected = plan.get("kit_source") or plan.get("reference") or {}
        features = source[0]
        if expected.get("kit_id"):
            return expected["kit_id"] == features.get("kit_id")
        # Legacy projects only stored the analysis.
        return all(features.get(key) == expected[key] for key in
                   ("duration", "bpm", "offset", "root", "scale", "grids") if key in expected)

    def _audition_step(self, bar, voice, step):
        # A pad should never steal the output from a running song or recording.
        if not self.plan or sd is None or self._playing or not self._can_audition():
            return
        source = self._take_ref or self.ref
        samples = source[1] if source and self.plan["sounds"]["drums"] == "kit:ref" else None
        try:
            prefix = self.sequencer.prefix if self.sequencer.hooks_only.isChecked() else None
            audio = E.audition_step(self.plan, self.sequencer.grid_bars, bar, voice, step,
                                     self.sr, performed=self.sequencer.performed, samples=samples, prefix=prefix)
        except Exception as ex:
            self._status(f"Could not preview this drum hit. {ex}")
            return
        _play_oneshot(audio, self.sr)

    def _audition_roll(self, pattern, part, notes, start, length):
        if sd is None or not self.plan or not self._can_audition():
            return
        if self._playing:
            self.stop()
        source = self._take_ref or self.ref
        samples = source[1] if self._matches_reference(pattern, source) else None
        try:
            audio = E.audition_notes(pattern, part, notes, self.sr, start=start, length=length,
                                     samples=samples)
            if audio is not None:
                _play_oneshot(audio, self.sr)
        except Exception as ex:
            self._status(f"Could not preview these notes. {ex}")

    def audition_part_sound(self, part: str):
        from ..core.beatgen.compare import solo_bar
        sid = "fx" if part == "fx" else self.part_rows[part][0].currentData()
        if not sid or not self._can_audition():
            return
        if self._playing:
            self.stop()
        if self.plan and (part == "fx" or self.plan["sounds"].get(part) == sid):
            bus = self._fx_stem if part == "fx" else (self._unit_proc_stems or {}).get(part)
            clip = solo_bar(bus, self.plan["bpm"], self.sr, self._seek_s)
            if clip is not None:
                _play_oneshot(clip, self.sr)
                return
        if part == "fx":
            self._status("There are no transitions or ambience to preview here.")
            return
        root = self.plan["root"] if self.plan else 0
        source = self._take_ref or self.ref
        samples = source[1] if source and sid == "kit:ref" else None
        if sid == "kit:ref" and not samples:
            self._status("Load a reference with isolated drum sounds to preview this kit.")
            return
        if part == "bass" and self.plan and sid == "synth:808" and E.sub_bass.supported(self.plan):
            note = 29+(root-29)%12
            phrase = E.sub_bass.place(self.plan, [(0., 5., note, 102, None), (6., 2., note+12, 88, note)])
            audio = E.audition_notes(self.plan, "bass", phrase, self.sr, length=8.)
        else:
            audio = S.audition_sound(sid, self.sr, root=60 + root, samples=samples)
        _play_oneshot(audio, self.sr)

    def _change_groove(self, key, value):
        if self.plan and (self.plan.get("rhythm") or {}).get(key)!=value:
            self._run_partial_update("Playing drums and bass…",None,
                                     lambda p: E.set_rhythm(p,key,value),["drums","bass"])

    def _solo_pair(self, checked):
        for part, button in self.part_solos.items():
            button.blockSignals(True)
            button.setChecked(checked and part in ("drums","bass"))
            button.blockSignals(False)
        self._remix()

    def _level_control(self, part, name):
        vol = self.part_sliders[part] = QSlider(Qt.Horizontal)
        vol.setRange(0, 150)
        vol.setValue(100)
        vol.setMinimumWidth(50)
        vol.setToolTip(f"{name} level (0–150%)")
        vol.setAccessibleName(f"{name} level")
        level = self.part_levels[part] = QLabel("100%")
        level.setAlignment(Qt.AlignCenter)
        level.setStyleSheet(f"font-size: 8pt; color: {theme.MUTED};")
        level.setMinimumWidth(level.fontMetrics().horizontalAdvance("150%"))

        def changed(value):
            level.setText(f"{value}%")
            # Keyboard, page and wheel changes don't emit sliderReleased.
            if not vol.isSliderDown():
                self._remix()
        vol.valueChanged.connect(changed)
        vol.sliderReleased.connect(self._remix)
        return vol, level

    def _gains(self):
        return {part: slider.value()/100. for part, slider in self.part_sliders.items()}

    def _part_mute_changed(self, part):
        # A manual mixer change supersedes the singer switch for that part.
        if self.take_index in self._singer_mutes:
            self._singer_mutes[self.take_index].discard(part)
        self._remix()

    def _mixer(self, *, creating=False):
        muted = [p for p in E.PARTS if not self.part_rows[p][2].isChecked()]
        if creating:
            # The next song can use the same bus for an instrument or a new
            # singer. Preserve mixer choices, including mutes from saved plans.
            switched = self._singer_mutes.get(self.take_index, ())
            muted = [part for part in muted if part not in switched]
        if not self.fx_on.isChecked():
            muted.append("fx")
        solo = [p for p, button in self.part_solos.items() if button.isChecked()]
        return {"muted": muted, "solo": solo}

    def _muted_parts(self) -> set[str]:
        return E.mix_mutes({"mixer":self._mixer()})

    def _toggle_beat_vocals(self, enabled):
        if self.plan and not self._busy_now:
            previous = self._mixer()
            mix = E.voices.vocal_mixer(dict(self.plan, mixer=previous), enabled)
            switched = self._singer_mutes.setdefault(self.take_index, set())
            switched.intersection_update(mix["muted"])
            switched.update(set(mix["muted"]) - set(previous["muted"]))
            self._sync_mixer(dict(self.plan, gains=self._gains(), mixer=mix))
            self._remix()

    def _sync_mixer(self, plan):
        """Restore a take without triggering any remixes while setting controls."""
        state = plan.get("mixer") or {}
        solo = state.get("solo", ())
        muted = state.get("muted", ())
        for part, slider in self.part_sliders.items():
            value = int(round(plan.get("gains", {}).get(part, 1.)*100))
            checkbox = self.fx_on if part == "fx" else self.part_rows[part][2]
            controls = [(slider, value), (checkbox, part not in muted)]
            if part != "fx":
                controls.append((self.part_solos[part], part in solo))
            for control, target in controls:
                blocked = control.blockSignals(True)
                if control is slider:
                    control.setValue(target)
                else:
                    control.setChecked(target)
                control.blockSignals(blocked)
            self.part_levels[part].setText(f"{slider.value()}%")
        self.fx_row.setVisible(self._fx_stem is not None)
        self.rhythm_pair.setChecked(set(solo) == {"drums", "bass"})
        singers = E.voices.vocal_parts(plan)
        self.beat_vocals.setVisible(bool(singers))
        self.beat_vocals.setChecked(bool(singers - E.mix_mutes(plan)))
        self.part_labels["counter"].setText("Vocals" if "counter" in singers else "Counter")

    def _refresh_chord_strip(self, bass_starts=None):
        if not self.plan:
            return
        self._song_chords = E.song_chords(self.plan, bass_starts=bass_starts)
        self.copy_chart.setEnabled(bool(self._song_chords))
        self.copy_chart.setToolTip("Copy the key, tempo, section times and chords for every bar."
                                   if self._song_chords else "This take has no automatic chord chart.")
        manual = "chords" in self.plan.get("edited_parts", ())
        prog = self.plan["progression"]
        quals = self.plan.get("chord_qualities") or ["auto"] * len(prog)
        for b_i, (clbl, _qbtn) in enumerate(self.chord_cards):
            visible = b_i < self.plan["loop_bars"]
            clbl.parentWidget().setVisible(visible)
            if not visible:
                continue
            deg = prog[b_i % len(prog)]
            qual = quals[b_i % len(quals)]
            sym = T.chord_symbol(self.plan["root"], self.plan["scale"], deg, quality=qual, style=self.plan["style"])
            if manual:
                written = {m % 12 for t, d, m, _ in self.plan["chords"]
                           if t < 16*(b_i+1) and t+d > 16*b_i}
                expected = T.voice_chord(self.plan["root"], self.plan["scale"], deg,
                                         style=self.plan["style"], quality=qual)
                if written != {n % 12 for n in expected}:
                    sym = "Written" if written else "Rest"
            clbl.setText(f"{b_i+1}   {sym}")
            clbl.setToolTip(f"Source bar {b_i+1}: {sym}. Change this bar only."
                            if manual else f"Source bar {b_i+1}: {sym}. Editing fixes the progression throughout the song.")
        self._fit_dock()

    def _copy_chart(self):
        if self.plan and (chart := E.chord_chart(self.plan)):
            QApplication.clipboard().setText(chart)
            self._status(f"Copied the chord chart for {self.plan['title']}.")

    def _rebuild_section_editor(self):
        while self.sec_rows_lay.count():
            it = self.sec_rows_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self._sec_widgets.clear()
        if not self.plan:
            return
        trans = self.plan.get("transitions") or {}
        for combo, value in ((self.drop_combo, trans.get("hook_drop_beats", .5)),
                             (self.final_drop_combo, trans.get("final_hook_drop_beats"))):
            if value is None:
                combo.setCurrentIndex(0)
            else:
                idx = combo.findData(float(value))
                if idx < 0:
                    combo.addItem(f"{value:g}-beat pause", float(value))
                    idx = combo.count()-1
                combo.setCurrentIndex(idx)
        form = E.sections(self.plan)
        hooks = [i for i, row in enumerate(form) if row[0] == "Hook"]
        self.final_drop_combo.setEnabled(len(hooks) > 1 and form[hooks[-1]-1][0] in ("Verse", "Bridge", "Pre-Hook"))
        self.tape_stop_chk.setText("Tape stop at bridge exit" if self.plan.get("direction")=="switch"
                                   else "Tape stop from bridge to hook")
        self.tape_stop_chk.setChecked(bool(trans.get("bridge_tape_stop", False)))
        self.intro_sweep_chk.setChecked(bool(trans.get("intro_sweep", True)))

        labels = E.section_markers(self.plan)
        for index, (name, bars, energy, parts) in enumerate(form):
            rw = QWidget()
            rl = QGridLayout(rw)
            rl.setContentsMargins(2, 1, 2, 1)
            rl.setSpacing(6)
            label = labels[index][1]
            nl = QLabel(f"<b>{label}</b>")
            nl.setFixedWidth(74)
            bc = QComboBox()
            bc.setAccessibleName(f"{label} · Bars")
            bc.setToolTip("Change the length of this section. Use the Intro menu for automatic openings.")
            for nb in (2, 4, 8, 12, 16):
                bc.addItem(f"{nb} bars", nb)
            bi = bc.findData(int(bars))
            if bi < 0:
                bc.addItem(f"{bars} bars", int(bars))
                bi = bc.count() - 1
            bc.setCurrentIndex(bi)
            rl.addWidget(nl, 0, 0)
            rl.addWidget(bc, 0, 1)
            chks = {}
            for p_key in E.PARTS:
                ck = QCheckBox(self.part_labels[p_key].text())
                ck.setChecked(p_key in parts or (p_key == "melody" and "melody_soft" in parts))
                rl.addWidget(ck, 1 + len(chks) // 3, len(chks) % 3)
                chks[p_key] = ck
            self.sec_rows_lay.addWidget(rw)
            self._sec_widgets.append((name, float(energy), bc, chks))

    def _update_brain(self):
        from ..core.beatgen import study_book
        s = self.brain.summary()
        hints = []
        for style in self.brain.data["styles"]:
            if style in D.STYLES and (text := self.brain.leanings(style)):
                hints.append(D.STYLES[style]["name"] + " · " + text)
        self.brain_lbl.setText(f"{s['ratings']} ratings · {s['examples']} earlier examples. "
                               "Rate the whole beat or just one part to guide new takes. "
                               "A fixed seed skips personal preferences." +
                               ("\n" + "\n".join(hints[:4]) if hints else ""))
        rows = study_book.guides(self.brain)
        self.study_state.setText(f"{len(rows)} of 48 studies on this PC. "
                                 "Studies save timing, arrangement and built-in instruments without titles, recordings or ratings.")
        self.send_studies.setEnabled(bool(rows))
        self.drop_studies.setEnabled(bool(rows))
        selector = self.study_choice
        current = self._selected_study()
        self._study_rows = rows
        selector.blockSignals(True)
        selector.clear()
        selector.addItem("Studies · Auto match", 0)
        for i, row in enumerate(rows, 1):
            label = D.STYLES[row["style"]]["name"]
            selector.addItem(f"Study {i} · {label} · {row['bpm']:g} BPM · {len(row['shape']['bars'])} bars", i)
        if current in rows:
            selector.setCurrentIndex(rows.index(current)+1)
        selector.blockSignals(False)
        selector.setVisible(bool(rows))
        self._preview_study()

    def _selected_study(self):
        number = self.study_choice.currentData()
        if number and 1 <= number <= len(self._study_rows):
            return self._study_rows[number-1]

    def _preview_study(self):
        from ..core.beatgen import study_book
        row = self._selected_study()
        text = study_book.preview(row) if row else ""
        self.study_preview.setText(text)
        self.study_choice.setAccessibleDescription(text or self.study_choice.toolTip())
        self.study_preview.setVisible(bool(row))
        self.study_players.setVisible(bool(row and row.get("ensemble")))
        self.drop_study.setText(f"Forget Study {self.study_choice.currentData()}…" if row else "")
        self.drop_study.setVisible(bool(row))

    def _study_changed(self, index):
        self._preview_study()
        if index > 0:
            self.theme_picker.setCurrentIndex(0)
            if self.ref:
                self.clear_reference()
            if self.director_mode.currentData() == "classic":
                self.director_mode.setCurrentIndex(self.director_mode.findData("auto"))

    def _status(self, text):
        if self.state and hasattr(self.state, "status"):
            self.state.status.emit(text)

    def _busy(self, on, text="", sweep=False, *, live=False):
        self._busy_now = on
        if self.stage and hasattr(self.win, "beat_cover"):
            self.win.beat_cover.refresh()
        self.go.setEnabled(not on)
        self.compare_btn.setEnabled(not on)
        self.input_card.setEnabled(not on)
        self.reference_card.setEnabled(not on)
        self.memory_card.setEnabled(not on)
        if on and live:
            # The previous mix is still audible during a render. Keep Pause,
            # Stop and seeking usable in both the dock and the full Beat view.
            transport = (*self._play_row[:4], self.scrubber)
            if self.stage:
                transport += (self.stage.play, self.stage.score, self.stage.clock)
            for card in (self.result, self.stage):
                if card is None:
                    continue
                for child in card.children():
                    if (isinstance(child, QWidget) and child not in transport
                            and child.isEnabledTo(card) and not isinstance(child, QLabel)):
                        child.setEnabled(False)
                        self._locked_editors.append(child)
        else:
            for child in self._locked_editors:
                child.setEnabled(True)
            self._locked_editors.clear()
            self.result.setEnabled(not on)
            if self.stage:
                self.stage.setEnabled(not on)
        if on:
            self.prog.setValue(0)
            self.prog.setFormat(text or "Working…")
            if not self.prog.isVisible():
                glass.fade_in(self.prog, 160)
            if sweep:
                self._sweep.start("Making the beat…")
        else:
            self._sweep.stop()
            self.prog.setVisible(False)

    def _progress(self, text, frac):
        self.prog.setFormat(text)
        if self.stage and hasattr(self.win, "beat_cover") and self.win.beat_cover.isVisible():
            self.win.beat_cover.progress(text, frac)
        glass.animate_value(self.prog, int(100 * max(0, min(1, frac))), 260)

    def _err(self, msg):
        self._busy(False)
        self.pianoroll.recover_edits()
        QMessageBox.warning(self, "Beat Maker", f"Something went wrong:\n{msg}")

    # ------------------------------------------------------------------ reference
    def load_reference(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load a beat to sound like", "",
                                              "Audio (" + " ".join(f"*{e}" for e in audio_io.AUDIO_EXTENSIONS) + ")")
        if path:
            from . import study_audio
            self._analyse_ref(lambda rate: study_audio.file_mono(path, rate), os.path.basename(path))

    def use_song_beat(self):
        from ..core.automatch import active_beats
        p = self.state.project if self.state else None
        bt = next(iter(active_beats(p)), None) if p else None
        if bt is None:
            QMessageBox.information(self, "Beat Maker", "The song has no beat yet. Load one with 'Load a beat…'.")
            return
        from . import study_audio
        self._analyse_ref(lambda rate: study_audio.song_mono(p, rate), bt.name)

    def _analyse_ref(self, loader, name):
        from . import study_audio
        from ..core.beatgen import reference as R
        gen = self._next_gen()
        sample = self.use_kit.isChecked()
        rate = self.sr if sample else R.TSR
        self._busy(True, "Listening to the beat…")

        def job(task):
            x, clipped = loader(rate)
            result = study_audio.measure(x, rate, clipped, task.report, kit=sample)
            return gen, result, name

        def done(res):
            g_id, (feats, samples), nm = res
            if g_id != self._render_gen:
                return
            self._busy(False)
            self.theme_picker.setCurrentIndex(0)
            self.study_choice.setCurrentIndex(0)
            self.ref = (feats, samples, nm)
            self._country_controls()
            self._voice_check_retry()
            bars = len(feats.get("shape", {}).get("bars", []))
            status = (f"Whole song · {bars} bars" if bars else
                      "First 8 minutes only · no full-song study" if feats.get("truncated") else
                      "Groove only · no clear full-song map")
            sounds = (", ".join(feats["kit"]) or "no isolated hits") if sample else "off"
            self.ref_lbl.setTextFormat(Qt.PlainText)
            self.ref_lbl.setText(
                f"{nm}\n{D.STYLES[feats['style']]['name']} · {feats['bpm']:g} BPM · {feats['key_name']}"
                f" · swing {feats['swing'] * 100:.0f}% · {'808 ✓' if feats['has808'] else 'no 808'} · "
                f"{feats['tone']} tone\n{status}\nDrum sampling · {sounds}")
            self.ref_lbl.show()
            self.ref_clear.show()
            self.use_tempo.show()
            self.teach.setText("Save as a Director study")
            self.teach.setVisible(bool(bars))
            self._fit_dock()
            self._status(f"Listened to {nm} · {feats['bpm']:g} BPM · {feats['key_name']}")
        run_task(job, done, self._err, lambda t, f: self._progress(t, f))

    def clear_reference(self):
        self.ref = None
        self.use_kit.setChecked(False)
        self._country_controls()
        self._voice_check_retry()
        self.ref_lbl.setVisible(False)
        self.ref_clear.setVisible(False)
        for w in self._ref_opts:
            w.setVisible(False)
        self._fit_dock()

    # ------------------------------------------------------------------ generate & cached render
    def _composition_options(self):
        # The director is an option for workstation.compose, not for engine.make_plan.
        from ..core.beatgen import study_book
        options = dict(self._options(), director=self.director_mode.currentData())
        if options["director"] not in (None, "", "classic") and "part_gains" in options:
            from ..core.beatgen import director_balance
            options["part_gains"] = director_balance.manual(options["part_gains"], self.plan)
        if self.study_choice.currentData():
            try:
                study_book.pin(options, self.brain, self.study_choice.currentData(),
                               expected=self._selected_study() or {},
                               players=self.study_players.isChecked())
            except ValueError as exc:
                self._update_brain()
                QMessageBox.information(self, "Beat Director", str(exc))
                return None
        return options

    def _options(self):
        key = self.key.currentData()
        root = scale = None
        if key == "song" and self.state and self.state.project:
            root, scale = self.state.project.key_root, self.state.project.key_scale
        elif isinstance(key, tuple):
            root, scale = key
        ref = None
        if self.ref:
            ref = dict(self.ref[0])
            if not self.use_kit.isChecked():
                ref.pop("kit", None)
        sw_val = self.swing_slider.value()
        dr_val = self.drive_slider.value()
        gl_val = self.glide_slider.value()
        seed = int(self.seed_box.text() or "-1")
        idea = self.idea.text()
        preset = self.preset_picker.currentData() or {}
        if self.include_voice.isChecked() and idea == preset.get("idea"):
            idea = preset.get("vocalIdea", idea)
        return dict(
            idea=idea,
            **(dict(theme_id=self.theme_picker.currentData(), theme_mode=self.theme_mode.currentData())
               if self.theme_picker.currentData() else {}),
            palette=self.sound_mode.currentData(),
            sounds={"drums": self.kit.currentData()} if self.kit.currentData() else None,
            style=self.style.currentData(),
            mood=self.mood.currentData(),
            emotion=self.emotion_combo.currentData(),
            arc=self.arc_combo.currentData(),
            bpm=self.bpm.value() or None,
            root=root,
            scale=scale,
            length=self.length.currentData(),
            reference=ref,
            use_ref_tempo=self.use_tempo.isChecked(),
            direction=self.direction_combo.currentData() if self.country_feel.currentData() == "auto" else None,
            brain=self.brain if seed < 0 else None,
            **({"seed": seed} if seed >= 0 else {}),
            vocal_pocket=self.pocket.isChecked(),
            progression=self.prog_combo.currentData(),
            chord_rhythm=self.rhythm_combo.currentData(),
            density=self.density_combo.currentData(),
            flow="auto" if self.style.currentData() == "country" else self.flow_combo.currentData(),
            **({"country_feel": self.country_feel.currentData()}
               if self.country_feel.currentData() != "auto" else {}),
            beat_vocals=self.include_voice.isChecked(),
            environment=self.environment_combo.currentData() if self.include_atmosphere.isChecked() else "off",
            energy=None if self.energy_slider.value() == 100 else self.energy_slider.value() / 100.0,
            swing=None if sw_val < 0 else sw_val / 100.0,
            bass_drive=None if dr_val < 0 else dr_val / 100.0,
            glide=None if gl_val < 0 else gl_val / 100.0,
            humanize=self.humanize_slider.value() / 100.0,
            part_gains=self._gains(),
        )

    def _build_session_bundle(self, plan, raw_stems, mutes, progress=None, reuse=None, ev=None):
        """Compute unit-processed stems + fx_stem + final mastered mix for fast subsequent `_remix()`."""
        if ev is None:
            ev, _ = E.arrange(plan)
        sps = 60.0 / plan["bpm"] / 4.0
        unit_proc = E.process_stems(plan, raw_stems, ev, self.sr, sps, apply_user_gains=False,
                                    progress=progress, reuse=reuse)
        return self._finish_bundle(plan, raw_stems, unit_proc, mutes, progress)

    def _finish_bundle(self, plan, raw_stems, unit_proc, mutes, progress):
        sps = 15. / plan["bpm"]
        if progress:
            progress("Auto mix · balancing the band…" if E.auto_mix.enabled(plan)
                     else "Finishing transitions and mastering…", .92)
        n = max(len(a) for a in unit_proc.values())
        secs = E.sections(plan)
        fx_stem = M.transition_track(plan, secs, sps, n, self.sr)
        moves = []
        unit_proc = _MeasuredBuses(unit_proc)
        mix = E.master_from_processed(plan, unit_proc, fx_stem, self.sr, sps, mutes=mutes, moves=moves)
        if progress:
            progress("Checking loudness and peaks…", .98)
        unit_proc.metrics = E.finisher.metrics_dict(plan, mix, self.sr, moves=moves)
        unit_proc.flow_mutes = flow_coach.absent_parts(plan, mutes)
        unit_proc.flow = flow_coach.snapshot(plan, mutes=unit_proc.flow_mutes)
        return raw_stems, unit_proc, fx_stem, mix

    def surprise(self):
        self.study_choice.setCurrentIndex(0)
        self._voice_suggestion = None
        self.include_voice.setChecked(False)
        self.theme_picker.setCurrentIndex(0)
        self._preset_controls = ()
        self.preset_picker.setCurrentIndex(0)
        self.kit.setCurrentIndex(0)
        self.idea.setText(random.choice(IDEAS))
        self.seed_box.clear()
        for combo in (self.style, self.mood, self.prog_combo, self.rhythm_combo, self.key, self.flow_combo,
                      self.direction_combo, self.emotion_combo, self.arc_combo):
            combo.setCurrentIndex(0)
        self.bpm.setValue(0)
        for slider in (self.swing_slider, self.drive_slider, self.glide_slider):
            slider.setValue(-1)
        self.energy_slider.setValue(100)
        self.humanize_slider.setValue(20)

    def _toggle_stage(self, on):
        if self.stage is None:
            return
        visible = on and self.plan is not None and self.isVisible()
        self.win.timeline.setVisible(not visible)
        self.win.arrangement_header.setVisible(not visible)
        self.stage.setVisible(visible)
        if hasattr(self.win, "beat_cover"):
            self.win.beat_cover.refresh()
        self.take_row.setVisible(bool(self.takes) and not visible)
        self.pos_lbl.setVisible(not visible)
        self.title.setVisible(not visible)
        if visible:
            self.win.welcome.dismiss()
            self.stage.tick(self._seek_s)
        elif self._playing:
            self.toggle_play()

    def hideEvent(self, event):
        if self.stage is not None:
            self._toggle_stage(False)
            if hasattr(self.win, "beat_cover"):
                self.win.beat_cover.hide()
        elif self._playing:
            self.stop()
        super().hideEvent(event)

    def select_take(self, idx):
        if not self.takes or self._busy_now or idx == self.take_index:
            return
        self.takes[self.take_index] = self.plan
        if self.plan["length"] in ("loop", "loop8") and len(self.mix) <= 16 * self.sr:
            self._take_cache[self.take_index] = (self.stems, self._unit_proc_stems, self._fx_stem,
                                                 self.mix, self._muted_parts())
        cached = self._take_cache.pop(idx, None)
        if cached and cached[-1] == E.mix_mutes(self.takes[idx]):
            self.stop(reset_pos=True)
            self._show((self._next_gen(), self.takes[idx], cached[:4], self.takes, idx))
            return
        self.load_plan_dict(self.takes[idx], idx)

    def expand(self, form):
        if self.plan and not self._busy_now:
            self.stop(reset_pos=True)
            self.loop_btn.setChecked(False)
            self._run_partial_update("Arranging verses, hooks and ending…", None, lambda p: producer.expand(p, form), None)

    def set_structure(self, name):
        if not self.plan or self._busy_now:
            return
        current = (self.plan.get("design") or {}).get("structure")
        for key,action in self.structure_actions.items():
            action.setChecked(key==current)
        if name==current or self.plan.get("custom_sections"):
            return
        self.stop(reset_pos=True)
        self.loop_btn.setChecked(False)
        self._run_partial_update("Rearranging the song…", None,
                                 lambda p: producer.restructure(p,name), None)

    def set_intro(self, bars):
        if not self.plan or self._busy_now or not producer.can_set_intro(self.plan):
            return
        current = self.plan["design"].get("intro_length")
        for key, action in self.intro_actions.items():
            action.setChecked(key == current)
        if bars == current:
            return
        self.stop(reset_pos=True)
        self.loop_btn.setChecked(False)
        self._run_partial_update("Changing the intro…", None,
                                 lambda p: producer.set_intro(p, bars), None)

    def set_verses(self, count):
        if not self.plan or self._busy_now or not producer.can_set_intro(self.plan):
            return
        current = self.plan["design"].get("verse_count", 2)
        for key, action in self.verse_actions.items():
            action.setChecked(key == current)
        if count == current:
            return
        self.stop(reset_pos=True)
        self.loop_btn.setChecked(False)
        self._run_partial_update("Changing the number of verses…", None,
                                 lambda p: producer.set_verses(p, count), None)

    def _sync_structure(self, plan):
        def duration_label(action, label, variant):
            try:
                bars = sum(s[1] for s in E.sections(variant))
            except ValueError:
                # A first verse with only bass and a bass-free last verse
                # cannot share one visit. Leave the original take playable.
                action.setEnabled(False)
                action.setText(label+"  ·  conflicting parts")
                return
            seconds = round(240*bars/plan["bpm"])
            action.setEnabled(True)
            action.setText(f"{label}  ·  {seconds//60}:{seconds%60:02d}")

        looping = plan["length"] in ("loop","loop8")
        current = (plan.get("design") or {}).get("structure")
        automatic = (plan["length"]=="auto_song" and current in self.structure_actions
                     and not plan.get("custom_sections") and not plan.get("reference"))
        opening = producer.can_set_intro(plan)
        self.expand_btn.setVisible(looping or automatic or opening)
        self.expand_btn.setMenu(self.structure_menu if automatic or opening else self.build_menu)
        self.expand_btn.setText("Structure" if automatic or opening else "Build song")
        self.intro_menu.menuAction().setVisible(opening)
        self.verse_menu.menuAction().setVisible(opening)
        self.intro_divider.setVisible(opening and automatic)
        for action in self.structure_actions.values():
            action.setVisible(automatic)
        if opening:
            current_intro = plan["design"].get("intro_length")
            arranged = E.sections(producer.set_intro(plan, None))
            default = arranged[0][1] if arranged and arranged[0][0] == "Intro" else 0
            for bars, action in self.intro_actions.items():
                action.setChecked(bars == current_intro)
                duration = (default if bars is None else bars)*240/plan["bpm"]
                label = E.arrangement.INTRO_LENGTHS[bars]
                action.setText(f"{label}  ·  {duration:.1f} s" if duration else label)
            count = plan["design"].get("verse_count", 2)
            for n, action in self.verse_actions.items():
                action.setChecked(n == count)
                variant = producer.set_verses(plan, n)
                label = E.arrangement.VERSE_COUNTS[n]
                if n == 1 and E.beat_switch.available(plan):
                    label += "  ·  switch paused"
                duration_label(action, label, variant)
        if automatic:
            for key,action in self.structure_actions.items():
                action.setChecked(key==current)
                label = E.arrangement.STRUCTURES[key][0]
                variant = producer.restructure(plan,key)
                duration_label(action, label, variant)
            self.expand_btn.setToolTip("Change the structure and keep the same instruments, notes and mix.")
        elif opening:
            self.expand_btn.setToolTip("Change the intro or number of verses. A third verse returns to the original groove.")
        else:
            self.expand_btn.setToolTip("Arrange this take with verses, a returning hook and a new ending.")

    def revoice(self, palette):
        if self.plan and not self._busy_now:
            self._run_partial_update("Changing instruments…", None,
                                     lambda p: producer.change_instruments(p, palette), None)

    def set_guitar(self, key, value):
        if not self.plan or self._busy_now or not self.plan.get("guitar"):
            return
        if key=="solo":
            value="on" if value else "off"
        if value==self.plan["guitar"][key]:
            if key=="mode":
                self.guitar_modes[value].setChecked(True)
            return
        parts = (["chords"] if key=="mode" else
                 [p for p in ("melody","counter") if E.guitar.active(self.plan,p)])
        self._run_partial_update("Playing guitar…",None,
                                 lambda p:E.guitar.change(p,key,value),parts)

    def cue_solo(self):
        passage = self.plan and E.solo_passage(self.plan)
        if passage and not self._busy_now:
            self.jump_to_section(passage[1], passage[2])

    def vary_solo(self, *, restore=False):
        if self._busy_now or not self.plan or not (part := E.solo_part(self.plan)):
            return
        self._run_partial_update("Restoring first solo…" if restore else "Playing another solo…",
                                 part, lambda p: E.vary_solo(p, restore=restore), [part])

    def set_vocal_hook(self, mode):
        if not self.plan or self._busy_now or "counter" in self.plan.get("edited_parts",()):
            return
        current = self.plan["vocal_hook"]["mode"] if E.voices.active(self.plan) else "off"
        for key,action in self.vocal_hook_actions.items():
            action.setChecked(key==current)
        if mode==current and (mode=="off" or E.refrain.available(self.plan)):
            return
        self._run_partial_update("Writing a new answer…", "counter",
                                 lambda p: E.voices.change(p,mode), ["counter"])

    def _sync_voice_layers(self, plan):
        keys = E.refrain.available(plan)
        muted = set(plan.get("vocal_hook", {}).get("muted", ()))
        self.voice_layer_divider.setVisible(len(keys)>1)
        for key,item in self.voice_layers.items():
            item.setVisible(len(keys)>1 and key in keys)
            item.setChecked(key not in muted)
        for key,action in self.voice_options.items():
            action.setVisible(E.voices.vocal_phrasing.supports(plan, key))
            action.setChecked(bool(plan.get("vocal_hook", {}).get(key)))
        self.phrasing_divider.setVisible(any(a.isVisible() for a in self.voice_options.values()))

    def set_voice_option(self, key, enabled):
        if not self.plan:
            return
        self._sync_voice_layers(self.plan)
        if self._busy_now or not E.voices.vocal_phrasing.supports(self.plan, key):
            return
        self._run_partial_update("Shaping the vocal…", "counter",
                                 lambda p:E.voices.vocal_phrasing.switch(p,key,enabled), ["counter"])

    def set_voice_layer(self, key, enabled):
        if not self.plan:
            return
        self._sync_voice_layers(self.plan)
        if self._busy_now or key not in E.refrain.available(self.plan):
            return
        self._run_partial_update("Mixing vocal layers…", "counter",
                                 lambda p:E.refrain.toggle(p,key,enabled), ["counter"])

    def set_effect(self, mode):
        if not self.plan or self._busy_now or not self.plan.get("effect"):
            return
        if mode==self.plan["effect"]["mode"]:
            self.effect_actions[mode].setChecked(True)
            return
        # Only the affected unit buses need to be rebuilt. The dry
        # performance is unchanged, including hand-edited notes.
        self._run_partial_update("Changing instrument effect…", None,
                                 lambda p: E.motion.change(p,mode), [])

    def set_effect_print(self, key, value):
        if not self.plan or not self.plan.get("effect"):
            return
        self._sync_sends(self.plan)
        if self._busy_now or self.print_actions[key][value].isChecked():
            return
        self._run_partial_update("Mixing instrument effect…", None,
                                 lambda p: E.motion.set_print(p, **{key:value}), [])

    def _sync_sends(self, plan):
        settings = E.sends.controls(plan)
        for name, action in self.room_actions.items():
            action.setChecked(name == settings.get("room", "auto"))
        for key, action in self.send_actions.items():
            action.setChecked(settings.get(key, key != "duck"))
        for name, actions in self.send_masks.items():
            for part, action in actions.items():
                action.setChecked(part in settings.get(name, ()))
            actions["counter"].setText("Vocals" if E.voices.active(plan) else E.PART_LABEL["counter"])
        fx = plan.get("effect") or {}
        mode = fx.get("mode", "off")
        for key, action in self.effect_actions.items():
            action.setEnabled(E.motion.allowed(plan, key))
            action.setChecked(key == mode)
        where = E.motion.placements(plan) if fx else {}
        for key, default in (("amount", 100), ("placement", "all")):
            self.print_menus[key].setEnabled(E.motion.effective(plan) != "off" and
                                             (key == "amount" or len(where) > 1))
            for choice, item in self.print_actions[key].items():
                item.setChecked(choice == fx.get(key, default))
                item.setVisible(key == "amount" or choice in where)
        label = E.motion.NAMES.get(mode, "Off")
        if mode != E.motion.effective(plan):
            label += " (bypassed)"
        self.effect_menu.setTitle("Instrument effect · " + label)
        fin_cfg = E.finisher.config(plan)
        fin_on = E.finisher.active(plan)
        cur_prof = fin_cfg["profile"] if (fin_on or plan.get("finisher")) else "off"
        for key, action in self.finisher_actions.items():
            action.setChecked(key == cur_prof)
        self.finisher_bloom.setChecked(fin_cfg["chorus_bloom"])
        self.finisher_bloom.setEnabled(fin_on)
        measured = E.auto_mix.supported(plan)
        self.finisher_unmask.setText("Auto mix" if measured else "Lead & kick unmasking")
        self.finisher_unmask.setToolTip(E.auto_mix.DESCRIPTION if measured else "Make space for the kick and lead.")
        self.finisher_unmask.setChecked(fin_cfg["unmask"])
        self.finisher_unmask.setEnabled(fin_on)
        fin_lbl = E.finisher.CHOICES.get(cur_prof, ("Off", ""))[0]
        if cur_prof == "auto" and fin_on:
            fin_lbl = f"Auto ({E.finisher.resolve_profile(plan, 'auto').label})"
        self.finisher_menu.setTitle("Studio Finisher · " + fin_lbl)
        if hasattr(self, "finisher_panel"):
            # These measurements were made in the render worker. A menu
            # refresh must not repeatedly run peak analysis on the UI thread.
            metrics = self._finisher_before_metrics if self._finisher_ab_raw else self._finisher_metrics
            self.finisher_panel.update_state(metrics or E.finisher.metrics_dict(plan, None, self.sr),
                                             ab_raw=self._finisher_ab_raw)

    def _toggle_finisher_ab(self, raw: bool):
        if not self.plan or not E.finisher.active(self.plan) or self._busy_now:
            self.finisher_panel.set_ab_raw(False, emit=False)
            return
        if not raw:
            self._finisher_ab_raw = False
            if self.mix is not None:
                self._replace_playing_mix()
                if self.stage:
                    self.stage.score.refresh_wave()
                self.finisher_panel.update_state(
                    self._finisher_metrics or E.finisher.metrics_dict(self.plan, None, self.sr), ab_raw=False)
            return
        if self._finisher_raw_mix is not None:
            self._finisher_ab_raw = True
            self._replace_playing_mix()
            if self.stage:
                self.stage.score.refresh_wave()
            self.finisher_panel.update_state(
                self._finisher_before_metrics, ab_raw=True)
            return
        if not self._unit_proc_stems:
            self.finisher_panel.set_ab_raw(False, emit=False)
            return
        plan = self.plan
        unit_proc = self._unit_proc_stems
        fx_stem = self._fx_stem
        mutes = E.mix_mutes(plan)
        gen = self._next_gen()
        self._busy(True, "Preparing a level-matched comparison…", live=True)
        target = (self._finisher_metrics or {}).get("lufs")
        samples = self._take_ref[1] if self._take_ref and plan["sounds"].get("drums") == "kit:ref" else None

        def job(_task):
            sps = 15.0 / plan["bpm"]
            raw = E.finisher.ab_bypass_mix(plan, unit_proc, fx_stem, self.sr, sps,
                                          mutes=mutes, samples=samples)
            metrics = E.finisher.metrics_dict(plan, raw, self.sr)
            E.finisher.match_before(raw, metrics, target)
            return gen, raw, metrics

        def done(res):
            g_id, raw_mix, metrics = res
            if g_id != self._render_gen:
                return
            self._busy(False)
            self._finisher_raw_mix = raw_mix
            self._finisher_before_metrics = metrics
            self._finisher_ab_raw = True
            if self.stage:
                self.stage.score.refresh_wave()
            self._replace_playing_mix()
            self.finisher_panel.update_state(
                metrics, ab_raw=True)
        run_task(job, done, self._err)

    def _monitor_mix(self):
        """Keep the print in self.mix even during a level-matched audition."""
        if self._finisher_ab_raw and self._finisher_raw_mix is not None:
            return self._finisher_raw_mix
        return self.mix

    def save_mastered_wav(self):
        if self.plan:
            self.save_wav()

    def master_external_wav(self):
        if self._busy_now:
            return
        src, _ = QFileDialog.getOpenFileName(self, "Choose WAV to Master", "", "WAV Audio (*.wav)")
        if not src:
            return
        base = os.path.splitext(os.path.basename(src))[0]
        dst, _ = QFileDialog.getSaveFileName(self, "Save Mastered WAV", f"{base}_mastered.wav", "WAV Audio (*.wav)")
        if not dst:
            return
        profile = E.finisher.config(self.plan)["profile"] if self.plan else "auto"
        if profile == "off":
            profile = "auto"
        style = self.plan.get("style") if self.plan else None
        self._busy(True, "Studio Finisher · mastering WAV file…")

        def job(_task):
            return E.finisher.finish_wav(src, dst, profile=profile, style=style)

        def done(res):
            self._busy(False)
            out_path, report = res
            self._status(f"Mastered {os.path.basename(str(out_path))}")
            QMessageBox.information(self, "Studio Finisher · External WAV Mastered",
                                    f"Saved: {out_path}\n\n{report.summary()}")
        run_task(job, done, self._err)

    def set_finisher(self, *, profile=None, chorus_bloom=None, unmask=None):
        if not self.plan:
            return
        self._sync_sends(self.plan)
        if self._busy_now:
            return
        updated = E.finisher.change(self.plan, profile=profile, chorus_bloom=chorus_bloom, unmask=unmask)
        if updated.get("finisher") == self.plan.get("finisher") and E.finisher.active(updated) == E.finisher.active(self.plan):
            return
        # Only legacy takes put finisher EQ into the individual players.
        re_mix_stems = (not E.auto_mix.supported(updated) and (
            unmask is not None or E.finisher.active(updated) != E.finisher.active(self.plan)))
        if re_mix_stems:
            self._run_partial_update("Studio Finisher · polishing stems & mastering…", None,
                                     lambda p: E.finisher.change(p, profile=profile, chorus_bloom=chorus_bloom, unmask=unmask), [])
        else:
            self.plan = updated
            self._sync_sends(self.plan)
            self._remix()

    def show_finisher_report(self):
        if not self.plan or self.mix is None or not len(self.mix):
            QMessageBox.information(self, "Studio Finisher", "Generate a beat first to inspect its finishing report.")
            return
        played = E.finisher.change(self.plan, profile="off") if self._finisher_ab_raw else self.plan
        metrics = self._finisher_before_metrics if self._finisher_ab_raw else self._finisher_metrics
        report_txt = E.finisher.inspect_mix(played, self._monitor_mix(), self.sr, readings=metrics)
        QMessageBox.information(self, "Studio Finisher · Mastering Report", report_txt)

    def set_send_mask(self, name, part, enabled):
        parts = set(E.sends.controls(self.plan or {}).get(name, ()))
        self.set_sends(**{name: parts | {part} if enabled else parts - {part}})

    def set_sends(self, **choices):
        if not self.plan:
            return
        self._sync_sends(self.plan)
        if self._busy_now or E.sends.controls(E.sends.change(self.plan, **choices)) == E.sends.controls(self.plan):
            return
        self._run_partial_update("Mixing reverb and echo…", None, lambda p: E.sends.change(p, **choices), [])

    def set_clip_playback(self, enabled):
        if self.plan and self.plan.get("instrument_clip"):
            self._run_partial_update("Switching melody sound…", "melody",
                lambda p: dict(p, instrument_clip=dict(p["instrument_clip"], enabled=enabled)), ["melody"])

    def set_clip_cleanup(self, enabled):
        if self.plan and self.plan.get("instrument_clip"):
            self._run_partial_update("Updating recording cleanup…", "melody",
                lambda p: dict(p, instrument_clip=dict(p["instrument_clip"], cleanup=int(enabled))), ["melody"])

    def set_density(self, name):
        if self.plan and self.plan.get("density", "original") != name:
            self._run_partial_update("Balancing the band…", None, lambda p: dict(p, density=name), [])
        elif self.plan:
            self._sync_balance(self.plan)

    def set_ambience(self, **settings):
        if self.plan:
            self._run_partial_update("Mixing the environment…", None,
                                     lambda p: E.ambience.change(p, **settings), [])

    def _sync_balance(self, plan):
        cfg = plan.get("ambience") or {}
        scene = cfg.get("scene", "off")
        density = plan.get("density", "original")
        self.density_menu.setTitle("Density · " + E.balance.DENSITY.get(density, "Original"))
        self.ambience_menu.setTitle("Ambience · " + E.ambience.SCENES.get(scene, "Off"))
        for key, action in self.density_actions.items():
            action.setChecked(key == density)
        for key, action in self.scene_actions.items():
            action.setChecked(key == scene)
        for key, action in self.level_actions.items():
            action.setEnabled(scene != "off")
            action.setChecked(scene != "off" and key == cfg.get("level", "normal"))
        self.vary_ambience.setEnabled(scene != "off")

    def set_texture(self, enabled):
        if self.plan and not self._busy_now and self.plan.get("treatment"):
            self._run_partial_update("Changing studio texture…", None,
                                     lambda p: E.set_texture(p,enabled), None)

    def _sync_band(self, plan):
        supported = E.interplay.supported(plan)
        hats = E.hi_hats.available(plan)
        self.hat_menu.menuAction().setVisible(hats)
        if hats:
            mode = E.hi_hats.style(plan)
            self.hat_menu.setEnabled(plan.get("density") != "original")
            self.hat_menu.setTitle("Hi-hats · " + E.hi_hats.STYLES[mode][0])
            for key, action in self.hat_actions.items():
                action.setChecked(key == mode)
            timing = E.hi_hats.timing(plan)
            self.hat_timing_menu.setEnabled(E.hi_hats.can_time(plan))
            self.hat_timing_menu.setTitle("Offbeat feel · " + E.hi_hats.TIMINGS[timing][0])
            self.hat_timing_menu.menuAction().setToolTip(
                "Move single closed hats between beats. Downbeats, open hats and rolls keep their timing.")
            for key, action in self.hat_timing_actions.items():
                action.setChecked(key == timing)
            pitch = E.hi_hats.tuning(plan)
            self.roll_pitch_menu.setEnabled(E.hi_hats.can_tune(plan))
            self.roll_pitch_menu.setTitle("Roll pitch · " + E.hi_hats.PITCHES[pitch][0])
            self.roll_pitch_menu.menuAction().setToolTip(
                "Changes complete rolls only. Choose Triplet rolls or Fast rolls to add some.")
            for key, action in self.roll_pitch_actions.items():
                action.setChecked(key == pitch)
        self.backbeat_menu.menuAction().setVisible(E.backbeat.available(plan))
        if self.backbeat_menu.menuAction().isVisible():
            mode = E.backbeat.style(plan)
            self.backbeat_menu.setEnabled(plan.get("density") != "original")
            self.backbeat_menu.setTitle("Backbeat · " + E.backbeat.STYLES[mode][0])
            for key, action in self.backbeat_actions.items():
                action.setChecked(key == mode)
        single = plan.get("length") == "auto_song" and (plan.get("design") or {}).get("verse_count") == 1
        self.switch_menu.menuAction().setVisible(E.beat_switch.available(plan) and not single)
        if self.switch_menu.menuAction().isVisible():
            selected = E.beat_switch.span(plan)
            verses = [bars for role, bars, *_ in E.sections(plan) if role == "Verse"]
            available = verses[1] if len(verses) > 1 else 0
            current = E.beat_switch.SPANS[selected]
            if isinstance(selected, int) and available and selected > available:
                current = f"{available} of {selected} bars"
            self.switch_menu.setTitle("Beat switch · " + current)
            for key, action in self.switch_actions.items():
                action.setChecked(key == selected)
                duration = available if key == "verse" else key
                label = E.beat_switch.SPANS[key]
                if duration and available:
                    if duration > available:
                        duration = available
                        label += f"  ·  {available} in this verse"
                    label += f"  ·  {duration*240/plan['bpm']:.1f} s"
                action.setText(label)
            choices = E.beat_switch.key_choices(plan)
            self.switch_keys_menu.menuAction().setVisible(bool(choices))
            window = E.beat_switch.key_window(plan)
            sid = window[0] if window else None
            self.switch_keys_menu.setTitle("Chord sound · " + E.beat_switch.KEYS.get(sid, "Original"))
            for key, action in self.switch_keys_actions.items():
                action.setVisible(key is None or key in choices)
                action.setChecked(key == sid)
        has_sub = E.sub_bass.supported(plan)
        self.sub_menu.menuAction().setVisible(has_sub)
        if has_sub:
            enabled = E.studio_depth.active(plan) and E.texture.active(plan)
            patch = E.sub_bass.voice(plan) or "classic"
            self.sub_menu.setTitle("808 sound · " + E.sub_bass.VOICES[patch][0])
            for key, action in self.sub_actions.items():
                action.setEnabled(bool(enabled))
                action.setChecked(key == patch)
                action.setToolTip(E.sub_bass.VOICES[key][1] if enabled else
                                  "Turn on Studio depth and Studio texture to hear these sounds.")
            self.low_808.setChecked(bool(E.sub_bass.low(plan)))
            self.low_808.setEnabled(plan.get("density") != "original" and "bass" not in plan.get("edited_parts", ()))
            shape = E.sub_bass.can_shape(plan)
            self.sub_harmonics.setEnabled(shape)
            self.sub_harmonics.setChecked(E.sub_bass.harmonics(plan))
            self.sub_harmonics.setToolTip(
                "Bring out the pitch of deep notes on small speakers. The added harmonics follow slides."
                if shape else "Choose Round or Punch with Studio depth and Studio texture on.")
            playable = E.sub_bass.can_phrase(plan)
            self.melodic_808.setEnabled(playable)
            self.melodic_808.setChecked(E.sub_bass.melodic(plan))
            self.melodic_808.setToolTip(
                "Lead into the next bass note on a repeated kick. Keeps the rests, slides and downbeats."
                if playable else "Choose Auto bass with generated drums and an 808.")
        self.studio_balance.setVisible(E.production_mix.supported(plan))
        self.studio_balance.setEnabled(E.balance.active(plan))
        self.studio_balance.setChecked(E.production_mix.active(plan))
        self.connect_phrases.setVisible(E.continuity.supported(plan))
        self.connect_phrases.setChecked(E.continuity.active(plan))
        for key, selected in zip(("emotion", "arc"), E.expression.settings(plan)):
            menu, actions = self.expression_menus[key]
            menu.menuAction().setVisible(E.expression.available(plan))
            for setting, action in actions.items():
                action.setChecked(setting == selected)
        for key, action in self.songcraft_actions.items():
            available = E.songcraft.available(plan, key)
            if key == "trade_leads" and available:
                action.setText("Trade melody with " + S.label(plan["vocal_hook"]["sound"]))
            action.setVisible(available)
            action.setEnabled(available and plan.get("density") != "original" and
                              (key != "hook_harmony" or not E.songcraft.active(plan, "open_hook")) and
                              (key != "verse_lead" or any(s[0] == "Verse" for s in E.sections(plan))))
            action.setChecked(E.songcraft.active(plan, key))
        self.revoice_btn.setVisible(supported or S.session.installed())
        self.band_menu.menuAction().setVisible(supported)
        for key, action in self.band_actions.items():
            action.setEnabled(E.interplay.available(plan, key))
            action.setChecked(E.interplay.active(plan, key))
        available = [a for a in self.band_actions.values() if a.isEnabled()]
        self.band_on.setEnabled(any(not a.isChecked() for a in available))
        self.band_off.setEnabled(any(a.isChecked() for a in available))
        self.follow_kicks.setVisible(E.can_follow_melody(plan))
        self.band_menu.setEnabled(bool(available) or self.follow_kicks.isVisible())

    def follow_melody(self):
        if self.plan and not self._busy_now and E.can_follow_melody(self.plan):
            self._run_partial_update("Fitting the groove to the melody…", "drums",
                                     E.follow_melody, ["drums", "bass"])

    def set_hats(self, mode):
        self._sync_band(self.plan or {})
        if (self._busy_now or not self.plan or not E.hi_hats.available(self.plan)
                or self.plan.get("density") == "original" or E.hi_hats.style(self.plan) == mode):
            return
        self._run_partial_update("Playing the hi-hats…", "drums",
                                 lambda p: E.hi_hats.change(p, mode), ["drums"])

    def set_hat_timing(self, mode):
        self._sync_band(self.plan or {})
        if (self._busy_now or not self.plan or not E.hi_hats.can_time(self.plan)
                or E.hi_hats.timing(self.plan) == mode):
            return
        self._run_partial_update("Playing the hi-hat offbeats…", "drums",
                                 lambda p: E.hi_hats.change_timing(p, mode), ["drums"])

    def set_roll_pitch(self, mode):
        self._sync_band(self.plan or {})
        if (self._busy_now or not self.plan or not E.hi_hats.can_tune(self.plan)
                or E.hi_hats.tuning(self.plan) == mode):
            return
        self._run_partial_update("Tuning the hi-hat rolls…", "drums",
                                 lambda p: E.hi_hats.change_pitch(p, mode), ["drums"])

    def set_backbeat(self, mode):
        self._sync_band(self.plan or {})
        if (self._busy_now or not self.plan or not E.backbeat.available(self.plan)
                or self.plan.get("density") == "original" or E.backbeat.style(self.plan) == mode):
            return
        self._run_partial_update("Playing the backbeat…", "drums",
                                 lambda p: E.backbeat.change(p, mode), ["drums"])

    def set_switch_keys(self, sid):
        if self._busy_now or not self.plan or not E.beat_switch.key_choices(self.plan):
            return
        if self.plan["design"].get("switch_keys") != sid:
            self._run_partial_update("Changing the second verse chord sound…", "chords",
                                     lambda p: E.beat_switch.change_keys(p, sid), ["chords"])

    def set_switch_span(self, bars):
        self._sync_band(self.plan or {})
        if (self._busy_now or not self.plan or not E.beat_switch.available(self.plan)
                or E.beat_switch.span(self.plan) == bars):
            return
        self._run_partial_update("Playing the second verse…", None,
                                 lambda p: E.beat_switch.change(p, bars), [])

    def set_sub(self, *, tone=None, lower=None, pickups=None, presence=None):
        self._sync_band(self.plan or {})
        if self._busy_now or not self.plan or not E.sub_bass.supported(self.plan):
            return
        settings = dict(tone=tone, lower=lower, pickups=pickups, presence=presence)
        updated = E.sub_bass.change(self.plan, **settings)
        if updated["design"] != self.plan["design"]:
            self._run_partial_update("Playing the 808…", "bass",
                                     lambda p: E.sub_bass.change(p, **settings), ["bass"])

    def set_songcraft(self, option, enabled):
        self._sync_band(self.plan or {})
        if (self._busy_now or not self.plan or not E.songcraft.available(self.plan, option)
                or self.plan.get("density") == "original"):
            return
        self._run_partial_update("Playing the arrangement…", None,
                                 lambda p: E.songcraft.change(p, option, enabled), [])

    def set_studio_balance(self, enabled):
        self._sync_band(self.plan or {})
        if (self._busy_now or not self.plan or not E.production_mix.supported(self.plan)
                or not E.balance.active(self.plan)):
            return
        self._run_partial_update("Balancing instruments and drums…", None,
                                 lambda p: E.production_mix.change(p, enabled), [])

    def set_continuity(self, enabled):
        self._sync_band(self.plan or {})
        if self._busy_now or not self.plan or not E.continuity.supported(self.plan):
            return
        # A new vowel can change the recording even for a one-note excerpt.
        self._run_partial_update("Playing the new phrasing…", None,
                                 lambda p: E.continuity.change(p, enabled), ["counter"])

    def set_band(self, key, enabled):
        if not self.plan:
            return
        self._sync_band(self.plan)
        if self._busy_now or not E.interplay.supported(self.plan):
            return
        if key != "all" and not E.interplay.available(self.plan, key):
            return
        # The score comparison in _run_partial_update picks up the changed
        # instruments and invalidates the sidechain if a kick moved.
        self._run_partial_update("Arranging the backing band…", None,
                                 lambda p: E.interplay.switch(p, key, enabled), [])

    def set_expression(self, key, setting):
        if not self.plan or self._busy_now or not E.expression.available(self.plan):
            return
        chosen = E.expression.settings(self.plan)
        if chosen[0 if key == "emotion" else 1] == setting:
            self.expression_menus[key][1][setting].setChecked(True)
            return
        self._run_partial_update("Playing the new interpretation…", None,
                                 lambda p: E.expression.change(p, **{key: setting}), [])

    def set_feel(self, feel):
        if not self.plan or self._busy_now:
            return
        parts = [k for k, sound in self.plan["sounds"].items()
                 if sound.startswith("live:") and k not in self.plan.get("edited_parts", ())]
        if parts:
            self._run_partial_update("Playing the new phrasing…", None,
                                     lambda p: dict(p, player_feel=feel), parts)

    def open_vocal_beat(self):
        if self._busy_now:
            return
        from .vocal_beat import VocalBeatDialog
        engine = getattr(self.win, "engine", None)
        if engine and (engine.recording or engine.playing or getattr(engine, "take_audition", None) is not None):
            self._status("Stop the session transport before building around a vocal.")
            return
        self.stop(reset_pos=True)
        dialog = VocalBeatDialog(self)
        try:
            if dialog.exec():
                if dialog.edit_plan:
                    self.load_plan_dict(dialog.edit_plan)
                elif dialog.open_path:
                    self.win.open_project(dialog.open_path)
        finally:
            dialog.stop()
            dialog.deleteLater()

    def open_sketch(self):
        if self._busy_now:
            return
        from .beat_sketch import BeatSketchDialog
        engine = getattr(self.win, "engine", None)
        if engine and (engine.recording or engine.playing or getattr(engine,"take_audition",None) is not None):
            self._status("Stop the session transport before recording a beat idea.")
            return
        self.stop(reset_pos=True)
        bpm = self.bpm.value() or E.parse_idea(self.idea.text())["bpm"]
        dialog = BeatSketchDialog(self, bpm=bpm, engine=engine)
        try:
            if dialog.exec() and dialog.sketch:
                self.bpm.setValue(dialog.sketch.bpm)
                self._generate(dialog.sketch)
        finally:
            dialog.deleteLater()

    def generate(self):
        self._generate()

    def _fill_blank_idea(self):
        if (not self.idea.text().strip() and self.style.currentData() is None
                and not self.mood.currentData() and not self.ref and not self.study_choice.currentData()
                and not self.theme_picker.currentData()):
            seed = int(self.seed_box.text() or "-1")
            self._voice_suggestion = random.Random(seed if seed >= 0 else None).choice(IDEAS)
            self.idea.setText(self._voice_suggestion)

    def compare_takes(self):
        if self._busy_now or not self.auto_pick.isChecked():
            return
        engine = getattr(self.win, "engine", None)
        if (not engine or engine.recording or engine.playing or engine.take_audition is not None
                or self.win._busy or self.win._audition_preparing()):
            self._status("Stop the session transport before comparing beats.")
            return
        from .beat_comparison import BeatComparison
        self.stop(reset_pos=False)
        self._fill_blank_idea()
        opts = self._composition_options()
        if opts is None:
            return
        samples = self.ref[1] if self.ref and (opts["reference"] or {}).get("kit") else None
        mutes = E.mix_mutes({"mixer": self._mixer(creating=True)})
        dialog = BeatComparison(self, opts, mutes, samples)
        try:
            if dialog.exec() and dialog.plans:
                self._generate(selection=(dialog.plans, dialog.selected))
        finally:
            dialog.deleteLater()

    def _generate(self, sketch=None, *, selection=None):
        if self._busy_now:
            return
        # Capture the brief before the UI fills a blank with a random suggestion.
        voice_brief = self._voice_brief() if sketch is None else None
        if sketch is None:
            self._fill_blank_idea()
        else:
            self.theme_picker.setCurrentIndex(0)
        if sketch is not None:
            self.study_choice.setCurrentIndex(0)
        opts = self._composition_options()
        if opts is None:
            return
        if sketch is not None:
            opts["sketch"] = sketch
            if not opts["idea"].strip() and not opts["style"] and not self.ref:
                opts["style"] = "melodic_trap"
            if self.bpm.value():
                opts["bpm"] = sketch.bpm
        auto = self.auto_pick.isChecked()
        mixer = self._mixer(creating=True)
        mutes = E.mix_mutes({"mixer":mixer})
        gen = self._next_gen()
        self._busy(True, "Writing the beat…", sweep=True)
        self.stop(reset_pos=True)

        def job(task):
            task.report("Writing chords, melody, counter-melody and drums…", 0.02)
            if not auto and opts["palette"] == "classic" and S.have_soundfont() and not S.SoundFontBank.loaded():
                task.report("Loading instruments…" if S.soundfont_ready()
                            else "Unpacking instruments (first time only, about 5 s)…", 0.04)
                S.SoundFontBank.get()
            if selection:
                choices, index = selection
            else:
                choices = workstation.compose(auto, **opts)
                index = 0 if auto else -1
            plan = choices[index]
            if index < 0:
                choices = []
            if mixer["muted"] or mixer["solo"]:
                # Start the three variations at the audition settings. Later
                # edits belong to the individual take, just like its faders.
                choices = [dict(p, mixer=mixer) for p in choices]
                plan = choices[index] if choices else dict(plan, mixer=mixer)
            bundle = self._render_session(plan, task, mutes)
            return gen, plan, bundle, choices, index

        def generated(result):
            if result[0] == self._render_gen:
                # Only fresh, successful renders count for anti-repetition.
                # Reopening a file and switching to another take also use _show.
                if result[1].get("design"):
                    self.brain.remember_song(result[1])
                self._voice_after_generation(voice_brief)
                if not selection:
                    self.include_atmosphere.setChecked(False)
            self._show(result)

        run_task(job, generated, self._err, lambda t, f: self._progress(t, f))

    def _render_session(self, plan, task, mutes, *, previous=None, parts=None, reuse=None, arranged=None,
                        switching_take=False):
        samples = None
        if plan["sounds"].get("drums") == "kit:ref":
            # Loading a reference for the next song must not silently replace
            # the current drummer or sampled 808 halfway through an edit.
            source = self._take_ref if previous is not None or switching_take else self.ref
            samples = source[1] if source else None
        # Keep dry tracks for fast edits to short loops. On longer pieces,
        # avoid holding every drum mic, both old and new takes, and all of
        # the stereo instruments in memory during a single edit.
        if plan["length"] not in ("loop", "loop8") or plan.get("custom_sections"):
            units = E.render_units(plan, self.sr, task.report, samples, reuse=reuse, arranged=arranged)
            return self._finish_bundle(plan, {}, units, mutes, task.report)
        if previous and parts == [] and arranged is not None:
            raw, ev = previous, arranged[0]
        else:
            fresh, ev = E.render_raw(plan, self.sr, task.report, samples, parts if previous else None)
            raw = {**(previous or {}), **fresh}
        return self._build_session_bundle(plan, raw, mutes, task.report, reuse, ev)

    def _show(self, res):
        gen, plan, (stems, unit_proc, fx_stem, mix), *takes = res
        if gen != self._render_gen:
            return
        self._busy(False)
        self.plan, self.stems, self._unit_proc_stems, self._fx_stem, self.mix = plan, stems, unit_proc, fx_stem, mix
        self._finisher_raw_mix = None
        self._finisher_ab_raw = False
        self._finisher_metrics = getattr(unit_proc, "metrics", None)
        self._finisher_before_metrics = None
        self.result.setVisible(True)
        if not takes or takes[0] is not self.takes:
            self._take_cache.clear()
            self._singer_mutes.clear()
            self._take_ref = (self.ref if (plan.get("reference") or plan["sounds"]["drums"] == "kit:ref")
                              and self._matches_reference(plan, self.ref) else None)
        if plan.get("embedded_kit"):
            self._take_ref = ({"kit_id": plan["embedded_kit"]["kit_id"]},
                              E.portable_kit.unpack(plan, self.sr), "saved beat")
        self.takes, self.take_index = takes if takes else ([], -1)
        self._sync_ui_from_plan(reset_seek=True)
        if self.stage:
            self.preview_btn.setChecked(True)
            self._toggle_stage(True)
        # The take row collapses when Beat view opens. Let the layout settle
        # before positioning the result and keep all sound controls in sight.
        QTimer.singleShot(0, self, self._reveal_result)
        glass.fade_in(self.result, 190)
        self._rated_choices.clear()
        self.study_take.setEnabled(True)
        self.learn_takes.setVisible(len(self.takes) == 3 and self.take_index >= 0)
        self.rate_focus.setCurrentIndex(0)
        self._rating_buttons()
        self._status(f"New beat: {plan['title']} ({E.describe(plan)})")
        if "drums" in plan.get("_fallbacks", {}) and plan["_fallbacks"]["drums"][0] == "kit:ref":
            self._status("Original drum samples unavailable. Using SIB Drum Machine. "
                         "Load the original reference and reopen the plan to restore them.")
        elif plan.get("_fallbacks"):
            self._status("Some instruments are unavailable. Playback uses substitutes. "
                         "Saving the beat keeps the original choices.")
        elif plan.get("instrument_clip"):
            self._status("Your recording is in the beat. Compare cleanup on and off in Sounds → Clean up recording.")
        elif (plan.get("sketch") or {}).get("rebuild"):
            self._status("New performance from your notes and rhythm. Edit the hook in Piano Roll. No source audio was saved.")
        elif plan.get("sketch"):
            self._status("Your take is in the beat. Edit notes in Piano Roll and hits in the drum sequencer.")
        if self.isVisible():
            self.play()

    def _reveal_result(self):
        self.widget().layout().activate()
        self.verticalScrollBar().setValue(self.result.y() - 8)
        QTimer.singleShot(200, self, self._unclip_sound_controls)

    def _unclip_sound_controls(self):
        if self.result.isVisible():
            y = self.revoice_btn.mapTo(self.viewport(), self.revoice_btn.rect().topLeft()).y()
            if -self.revoice_btn.height() - 16 < y < 4:
                bar = self.verticalScrollBar()
                bar.setValue(bar.value() + y - 12)

    def _sync_ui_from_plan(self, reset_seek: bool = False, *, replace_draft=None):
        plan = self.plan
        if not plan or self.mix is None:
            return
        self._sync_mixer(plan)
        self._sync_director(plan)
        self._offer_flow()
        self.title.setText(plan['title'])
        session = f"Session seed: {plan['session_seed']} · " if "session_seed" in plan else ""
        self.title.setToolTip(f"{session}Take seed: {plan['seed']}")
        self.restore_sounds.setEnabled("_original_sounds" in plan)
        clip = plan.get("instrument_clip") or {}
        self.clip_action.setVisible(bool(clip))
        self.clip_action.setChecked(bool(clip.get("enabled")))
        self.clean_clip_action.setVisible(bool(clip))
        self.clean_clip_action.setEnabled(bool(clip.get("enabled")))
        self.clean_clip_action.setChecked(bool(clip.get("cleanup")))
        self._sync_balance(plan)
        self.texture_action.setVisible(bool(plan.get("treatment")))
        self.texture_action.setChecked(bool(E.texture.active(plan)))
        self._sync_band(plan)
        mode = (plan.get("effect") or {}).get("mode","off")
        self.effect_menu.menuAction().setVisible(bool(plan.get("effect")))
        self.effect_menu.setEnabled(not plan.get("treatment") or bool(E.texture.active(plan)))
        self._sync_sends(plan)
        vocal = plan["vocal_hook"]["mode"] if E.voices.active(plan) else "off"
        self.vocal_hook_menu.setEnabled("counter" not in plan.get("edited_parts",()))
        self.vocal_hook_menu.setTitle("Vocal hook · "+E.voices.MODES[vocal].replace("&", "&&"))
        self._sync_voice_layers(plan)
        for key,action in self.vocal_hook_actions.items():
            action.setChecked(key==vocal)
        cfg = plan.get("guitar") or {}
        rhythm = bool(E.guitar.active(plan,"chords") and cfg.get("comp"))
        lead = any(E.guitar.active(plan,p) for p in ("melody","counter"))
        self.guitar_menu.menuAction().setVisible(rhythm or lead)
        self.guitar_split.setVisible(rhythm and lead)
        for key,option in self.guitar_modes.items():
            option.setVisible(rhythm)
            option.setChecked(key==cfg.get("mode"))
        for key,option in self.guitar_options.items():
            option.setVisible(lead)
            if key=="solo":
                scheduled = any(E.guitar.soloist(plan) in mask and role=="Bridge"
                                for role,_,_,mask in E.sections(plan)) if lead else False
                option.setChecked(cfg.get("solo")=="on" or scheduled)
            else:
                option.setChecked(bool(cfg.get(key)))
        can_vary = bool(lead and E.solo_part(plan))
        for action in (self.solo_split, self.play_solo, self.new_solo, self.restore_solo):
            action.setVisible(can_vary)
        self.restore_solo.setEnabled(can_vary and "solo_seed" in plan["design"])
        for key,option in self.effect_actions.items():
            option.setChecked(mode==key)
        feel = plan.get("player_feel") or (plan.get("design") or {}).get("feel", "straight")
        self.feel_btn.setVisible(bool(plan.get("humanize")) and any(
            sound.startswith("live:") and k not in plan.get("edited_parts", ())
            for k, sound in plan["sounds"].items()))
        self.feel_btn.setText("As written" if feel == "straight" else feel.capitalize())
        self.feel_btn.setToolTip("Performance feel for sampled instruments. Keeps your edited notes and drum groove.")
        self.take_row.setVisible(bool(self.takes) and not (self.stage and self.stage.isVisible()))
        bands = E.country.take_labels(self.takes)
        for i, button in enumerate(self.take_buttons):
            name = button.property("takeName")
            button.setText(f"{name}\n{bands[i]}" if i in bands else name)
            button.setChecked(i == self.take_index)
            button.setEnabled(i != self.take_index)
        self._sync_structure(plan)
        if self.stage:
            self.stage.refresh()
        ref = ""
        if self._take_ref:
            if plan["sounds"]["drums"] == "kit:ref":
                ref = f" · kit from {self._take_ref[2]}"
            elif plan.get("reference") and self._matches_reference({"reference": plan["reference"]}, self._take_ref):
                ref = f" · inspired by {self._take_ref[2]}"
        summary = ("written chords" if "chords" in plan.get("edited_parts", ())
                   else "chords " + "-".join(str(d + 1) for d in plan["progression"]))
        combo = [S.label(plan["sounds"]["drums"]), S.label(plan["sounds"]["melody"])]
        if E.sub_bass.supported(plan):
            combo.append(E.sub_bass.label(plan))
        self.desc.setText(E.describe(plan) + ref + " · " + summary + "\n" + "  /  ".join(combo))
        form = " → ".join(f"{n} {b}" for n, b, _, _ in E.sections(plan))
        dur_s = len(self.mix) / self.sr
        self.form_lbl.setText(f"<span style='color:{theme.MUTED}'>Form:</span> {form} bars · {dur_s:.0f} s")
        self.scrubber.set_plan(plan, dur_s)
        if reset_seek:
            # Default audition start on full songs: jump straight past quiet filtered Intro if desired?
            # Start at 0:00 on fresh generation so listener hears the intro sweep, or keep current position on edits!
            self._seek_s = 0.0
            self.scrubber.active_idx = 0
        else:
            self._seek_s = min(self._seek_s, max(0.0, dur_s - 0.2))
        self._update_loop_range()
        pattern = E.pattern_for_editing(plan)
        self._refresh_chord_strip(pattern.get("_bass_starts"))
        previous = self.pianoroll.canvas.plan
        same_take = (not reset_seek and previous is not None
                     and previous.get("loop_bars") == plan.get("loop_bars"))
        if (not same_take or previous.get("transitions") != plan.get("transitions")
                or E.sections(previous) != E.sections(plan)):
            self._rebuild_section_editor()
        else:
            # Keep unsubmitted lengths and checkboxes while the instruments
            # change. Their displayed names still follow the new sounds.
            for _, _, _, checks in self._sec_widgets:
                for part, check in checks.items():
                    check.setText(self.part_labels[part].text())
        for part in E.PARTS:
            self._set_combo(part, plan["sounds"][part])
        edited = {"drums","bass"}.intersection(plan.get("edited_parts",()))
        for key,box,tip in (("bass",self.bass_mode,"How often the bass follows the kick and how long it rings"),
                            ("fills",self.fill_mode,"Change the fill frequency without rewriting your melody")):
            box.setCurrentIndex(max(0,box.findData((plan.get("rhythm") or {}).get(key,"auto"))))
            box.setEnabled(not edited)
            box.setToolTip("Keeping your hand-edited rhythm" if edited else tip)
        self.sequencer.load_events(pattern["drum_events"], pattern.get("drum_grid_bars"),
                                   hooks_only=E.can_edit_hooks(plan), prefix=pattern.get("_drum_prefix"),
                                   kit=E.grid_kit(plan), keep_pending=same_take and replace_draft != "drums")
        self._fit_dock()
        self.pianoroll.load_plan(pattern, keep_pending=same_take, replace_draft=replace_draft)
        self._update_pos_badge(self._seek_s)

    # ------------------------------------------------------------------ partial stem edits
    def _run_partial_update(self, label_txt: str, changed_part: str | None, transform_fn,
                            render_parts: list[str] | None, replace_draft=None):
        if not self.plan or not self._unit_proc_stems or self._busy_now:
            return
        base_plan = dict(self.plan)
        base_plan["gains"] = self._gains()
        cur_stems = dict(self.stems)
        cached = self._unit_proc_stems
        mutes = self._muted_parts()
        gen = self._next_gen()
        self._changed_part = changed_part
        self._busy(True, label_txt, live=True)

        def job(task):
            new_plan = transform_fn(base_plan)
            if base_plan.get("_fallbacks") and "_fallbacks" not in new_plan:
                new_plan = dict(new_plan, _fallbacks=base_plan["_fallbacks"])
            todo = list(render_parts) if render_parts is not None else list(E.PARTS)
            reuse = None
            arranged = None
            if render_parts is not None:
                # An edited chord can redirect a lead or move a response.
                # Never combine stale audio with the new score.
                before, old_bars = E.arrange(base_plan)
                arranged = E.arrange(new_plan)
                after, new_bars = arranged
                changed = E.performance_changes(base_plan, new_plan) | E.score_changes(before, after)
                todo.extend(k for k in E.PARTS if k not in todo and k in changed)
                if old_bars == new_bars and base_plan["bpm"] == new_plan["bpm"]:
                    reuse = E.reusable_units(base_plan, new_plan, before, after, todo, cached)
                else:
                    todo = list(E.PARTS)
            bundle = self._render_session(new_plan, task, mutes, previous=cur_stems,
                                          parts=todo, reuse=reuse, arranged=arranged)
            return gen, new_plan, bundle, replace_draft

        run_task(job, self._after_part, self._err, lambda t, f: self._progress(t, f))

    def reroll(self, part):
        if not self.plan or self._busy_now:
            return
        pending = self.sequencer.has_pending() if part == "drums" else self.pianoroll.has_pending(part)
        if pending or workstation.has_written_part(self.plan, part):
            name = E.PART_LABEL[part].lower()
            if QMessageBox.question(self, "Replace edits?", f"Replace your {name} edits with a new performance?",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        deps = [part]
        if part in ("drums", "chords"):
            deps.append("bass")
        if part in ("chords", "melody"):
            deps.append("counter")
        self._run_partial_update(
            f"New {E.PART_LABEL[part].lower()}…", part,
            lambda pl: E.reroll(pl, part, self.brain), deps, part,
        )

    def _update_notes(self, label, part, transform, render_parts):
        if not self.pianoroll.has_pending(part):
            self._run_partial_update(label, part, transform, render_parts)
            return
        # After confirmation, apply only this instrument before changing its
        # octave or one chord. A failed render leaves the original draft open.
        written = {part: self.pianoroll.canvas.export_tuples(part)}
        self._run_partial_update(label, part, lambda pl: transform(E.apply_note_edits(pl, written)),
                                 render_parts, replace_draft=part)

    def shift_octave(self, part: str, delta: int):
        if self.pianoroll.has_pending(part) and QMessageBox.question(
                self, "Apply notes?", f"Apply your pending {E.PART_LABEL[part].lower()} notes and shift them "
                f"{'up' if delta > 0 else 'down'} an octave?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._update_notes(
            f"Shifting {E.PART_LABEL[part].lower()} {'up' if delta > 0 else 'down'} an octave…",
            part, lambda pl: E.shift_part_octave(pl, part, delta), [part],
        )

    def _can_replace_chord(self, bar_idx):
        if not self.plan or self._busy_now:
            return False
        if self.pianoroll.has_pending("chords"):
            message = f"Apply your pending chord notes and replace the chord in bar {bar_idx + 1}?"
        elif "chords" in self.plan.get("edited_parts", ()):
            message = f"Replace the chords you wrote in bar {bar_idx + 1}?"
        else:
            return True
        return QMessageBox.question(
            self, "Replace edits?", message,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def _step_chord(self, bar_idx: int, delta: int):
        if not self._can_replace_chord(bar_idx):
            return
        cur_deg = self.plan["progression"][bar_idx % len(self.plan["progression"])]
        self._update_notes(
            f"Updating Bar {bar_idx + 1} chord…", "chords",
            lambda pl: E.update_chord_bar(pl, bar_idx, degree=(cur_deg + delta) % 7),
            ["chords", "bass", "counter"],
        )

    def _set_chord_quality(self, bar_idx: int, quality: str):
        if not self._can_replace_chord(bar_idx):
            return
        self._update_notes(
            f"Updating Bar {bar_idx + 1} voicing…", "chords",
            lambda pl: E.update_chord_bar(pl, bar_idx, quality=quality),
            ["chords"],
        )

    def _apply_drum_grid_bars(self, grid_bars):
        hooks = self.sequencer.hooks_only.isChecked()
        self._run_partial_update(
            "Updating the hooks…" if hooks else f"Updating {len(grid_bars)}-bar drum pattern and bass…", "drums",
            lambda pl: E.apply_drum_grid_bars(pl, grid_bars, hooks_only=hooks), ["drums", "bass"],
            replace_draft="drums",
        )

    def _apply_pianoroll_edits(self, updates: dict[str, list[tuple]]):
        parts = list(updates.keys())
        if not parts or not self.plan or not self._unit_proc_stems or self._busy_now:
            if parts:
                self._status("Wait for the current render, then apply your notes.")
            return False

        written = {k: list(notes) for k, notes in updates.items()}
        self._run_partial_update("Rendering Piano Roll note edits…", parts[0],
                                 lambda p: E.apply_note_edits(p, written), parts)
        return True

    def _apply_arrangement_edits(self):
        if not self.plan:
            return
        form = E.sections(self.plan)
        custom_secs = []
        for i, (name, en, bc, chks) in enumerate(self._sec_widgets):
            pts = [p for p, ck in chks.items() if ck.isChecked()]
            if "melody" in pts and "melody_soft" in form[i][3]:
                if "melody" not in form[i][3]:
                    pts.remove("melody")
                pts.append("melody_soft")
            custom_secs.append([name, int(bc.currentData()), float(en), pts])
        trans = dict(self.plan.get("transitions") or {},
            hook_drop_beats=float(self.drop_combo.currentData()),
            bridge_tape_stop=self.tape_stop_chk.isChecked(),
            intro_sweep=self.intro_sweep_chk.isChecked(),
        )
        last = self.final_drop_combo.currentData()
        if last is None:
            trans.pop("final_hook_drop_beats", None)
        else:
            trans["final_hook_drop_beats"] = float(last)
        # A transition-only edit leaves the form automatic. In particular,
        # preserve local percussion directions and future intro changes.
        changed = [(name, n, en, set(pts)) for name,n,en,pts in custom_secs] != form

        def _upd(pl):
            if changed:
                pl = workstation.arrange(pl, custom_secs)
            return dict(pl, transitions=trans)

        self._run_partial_update("Re-arranging song sections & transitions…", None, _upd, list(E.PARTS))

    def _sound_changed(self, part):
        if not self.plan:
            return
        sid = self.part_rows[part][0].currentData()
        if not sid:
            return
        if sid == "kit:ref" and not self._take_ref:
            if not self.ref or not self.ref[1]:
                self._set_combo(part, self.plan["sounds"][part])
                self._status("Load a reference with isolated drum sounds to use this kit.")
                return
            self._take_ref = self.ref

        def _upd(pl):
            p = workstation.change_sounds(pl, {part: sid})
            if sid == "kit:ref":
                features = self._take_ref[0]
                fields = ("kit_id",) if features.get("kit_id") else ("duration", "bpm", "offset", "root", "scale", "grids")
                p["kit_source"] = {k: features[k] for k in fields if k in features}
            return p

        self._run_partial_update(f"Changing {E.PART_LABEL[part].lower()} sound…", part, _upd, [part])

    def _after_part(self, res):
        gen, plan, (stems, unit_proc, fx_stem, mix), replace_draft = res
        if gen != self._render_gen:
            return
        self._busy(False)
        if self._playing:
            self._seek_s = self._current_playhead_s()
        self.plan, self.stems, self._unit_proc_stems, self._fx_stem, self.mix = plan, stems, unit_proc, fx_stem, mix
        self._finisher_raw_mix = None
        self._finisher_ab_raw = False
        self._finisher_metrics = getattr(unit_proc, "metrics", None)
        self._finisher_before_metrics = None
        self._sync_ui_from_plan(reset_seek=False, replace_draft=replace_draft)
        QTimer.singleShot(0, self, self._unclip_sound_controls)
        if self._changed_part and self._changed_part in self.part_rows:
            glass.flash(self.part_rows[self._changed_part][0], theme.BLUE, 22)
            self._changed_part = None
        self._replace_playing_mix()

    def _remix(self):
        """Fast sub-second stem balance / Mute / Solo update using cached processed stems."""
        if self._busy_now or not self.plan or not self._unit_proc_stems:
            return
        plan = dict(self.plan, gains=self._gains(), mixer=self._mixer())
        self.rhythm_pair.setChecked(set(plan["mixer"]["solo"]) == {"drums", "bass"})
        self.beat_vocals.setChecked(bool(E.voices.vocal_parts(plan) - E.mix_mutes(plan)))
        self.plan = plan
        self.director_desk.refresh(keep_request=True)
        unit_proc = self._unit_proc_stems
        fx_stem = self._fx_stem
        mutes = E.mix_mutes(plan)
        gen = self._next_gen()
        self._busy(True, "Balancing parts…", live=True)

        def job(_task):
            sps = 60.0 / plan["bpm"] / 4.0
            moves = []
            mix = E.master_from_processed(plan, unit_proc, fx_stem, self.sr, sps, mutes=mutes, moves=moves)
            silent = flow_coach.absent_parts(plan, mutes)
            updated = isinstance(unit_proc, _MeasuredBuses) and getattr(unit_proc, "flow_mutes", None) != silent
            chart = flow_coach.snapshot(plan, mutes=silent) if updated else None
            return gen, mix, E.finisher.metrics_dict(plan, mix, self.sr, moves=moves), chart

        def done(res):
            g_id, mix, metrics, chart = res
            if g_id != self._render_gen:
                return
            self._busy(False)
            self.mix = mix
            self._finisher_metrics = metrics
            if isinstance(unit_proc, _MeasuredBuses):
                unit_proc.metrics = metrics
                if chart is not None:
                    unit_proc.flow, unit_proc.flow_mutes = chart, flow_coach.absent_parts(plan, mutes)
                    self._offer_flow()
            self._finisher_before_metrics = None
            self._finisher_raw_mix = None
            self._finisher_ab_raw = False
            if self.stage:
                self.stage.score.refresh_wave()
            self._replace_playing_mix()
            if hasattr(self, "finisher_panel") and self.plan:
                self.finisher_panel.update_state(
                    metrics, ab_raw=False)
        run_task(job, done, self._err)

    # ------------------------------------------------------------------ transport & section audition
    def _current_playhead_s(self) -> float:
        if not self._playing:
            return self._seek_s
        if self._playback is not None:
            return self._playback.audible_frame() / self.sr
        pos = self._seek_s + max(0.0, time.monotonic() - self._play_wall_t0)
        if self._audio_loop and self._loop_range_s:
            a, b = self._loop_range_s
            return a + (pos - a) % (b - a)
        return pos

    def _loop_changed(self, enabled):
        pos = self._current_playhead_s()
        if enabled:
            self.scrubber.active_idx = self.scrubber.section_at_time(pos)[0]
        self._update_loop_range()
        if self._playing:
            self._replace_playing_mix()

    def _update_loop_range(self):
        if not self.loop_btn.isChecked() or not self.scrubber.spans:
            self._loop_range_s = None
            return
        idx = max(0, min(len(self.scrubber.spans) - 1, self.scrubber.active_idx))
        _lbl, t0, t1, _en = self.scrubber.spans[idx]
        self._loop_range_s = (t0, t1)

    def jump_to_section(self, sec_idx: int, start_s: float):
        self.scrubber.active_idx = sec_idx
        self._seek_s = float(start_s)
        self._update_loop_range()
        self.play(start_s=self._seek_s)

    def toggle_play(self):
        if self._playing:
            self.stop(reset_pos=False)
        else:
            self.play(start_s=self._seek_s)

    def _loop_frames(self):
        if self._loop_range_s:
            a, b = self._loop_range_s
            return round(a*self.sr), min(len(self.mix), round(b*self.sr))

    def _replace_playing_mix(self):
        # A worker may finish after Pause, switching workspaces, or the last
        # sample. None of these is a request to start the beat again.
        player = self._playback
        if not self._playing or player is None or player.ended:
            return
        if not self._loop_range_s and player.position >= len(self.mix):
            self.stop(reset_pos=True)
            return
        self._audio_loop = bool(self._loop_range_s)
        player.replace(self._monitor_mix(), self._loop_frames())

    def play(self, start_s: float | None = None):
        if hasattr(self, "director_desk"):
            self.director_desk.silence()
        if self.mix is None or not len(self.mix) or (self.win and not self.isVisible()):
            return
        engine = getattr(self.win, "engine", None)
        if engine and (engine.recording or engine.playing or getattr(engine, "take_audition", None) is not None):
            self._status("Stop the session transport before previewing a beat.")
            return
        dur_s = len(self.mix) / self.sr
        if start_s is not None:
            self._seek_s = max(0.0, min(dur_s-1./self.sr, float(start_s)))
        if self._seek_s >= dur_s:
            self._seek_s = 0.0
        self._audio_loop = bool(self._loop_range_s)
        loop = self._loop_frames()
        first = round(self._seek_s*self.sr)
        if loop and not loop[0] <= first < loop[1]:
            first = loop[0]
            self._seek_s = self._loop_range_s[0]
        self._update_pos_badge(self._seek_s)
        if sd is None:
            return
        try:
            if self._playback is not None and not self._playback.ended:
                self._playback.replace(self._monitor_mix(), loop, seek=first)
                return
            self._close_beat_stream()
            sd.stop()
            player = BeatPlayback(self._monitor_mix(), self.sr, first, loop)

            def output(outdata, frames, timing, status):
                # No Qt, DSP rendering, or device lookup on the audio thread.
                lag = timing.outputBufferDacTime - timing.currentTime if timing is not None else 0.
                if not player.write(outdata, max(0., min(.5, lag))):
                    raise sd.CallbackStop

            self._playback = player
            if hasattr(engine, "preview_output"):
                self._beat_stream = engine.preview_output(self.sr, output)
            else:
                self._beat_stream = sd.OutputStream(samplerate=self.sr, channels=2, blocksize=512,
                                                    dtype="float32", latency="low", callback=output)
            self._beat_stream.start()
            self._playing = True
            self._play_wall_t0 = time.monotonic()
            self.play_btn.setIcon(glass.glyph_icon("pause"))
            self.play_btn.setText("Pause")
            self._play_timer.start()
            self._update_pos_badge(self._seek_s)
        except Exception as ex:
            self._playing = False
            self.stop()
            self._status(f"Beat playback failed. Check your output device. {ex}")

    def _close_beat_stream(self):
        stream, player = self._beat_stream, self._playback
        self._beat_stream = self._playback = None
        if stream is None:
            return
        try:
            if stream.active and player is not None and not player.ended:
                player.release()
                # Give the device one short block to close on zero. An
                # unplugged device must never leave the UI waiting for it.
                player.stopped.wait(.035)
            stream.stop()
        except Exception:
            pass
        try:
            stream.close()
        except Exception:
            pass

    def stop(self, reset_pos: bool = False):
        self._play_timer.stop()
        if self._playing and not reset_pos:
            self._seek_s = self._current_playhead_s()
        self._playing = False
        self._close_beat_stream()
        self.play_btn.setIcon(glass.glyph_icon("play"))
        self.play_btn.setText("Play")
        if reset_pos:
            self._seek_s = 0.0
        self._update_pos_badge(self._seek_s)
        if self.stage is not None and self.plan is not None:
            self.stage.tick(self._seek_s)
        if sd is not None:
            try:
                sd.stop()
            except Exception:
                pass

    def _tick_playhead(self):
        if not self._playing or self.mix is None or not self.plan:
            self._play_timer.stop()
            return
        dur_s = len(self.mix) / self.sr
        pos_s = self._current_playhead_s()
        if self._beat_stream is not None and not self._beat_stream.active:
            finished = self._playback.ended
            self.stop(reset_pos=finished)
            if not finished:
                self._status("Beat playback stopped. Check your output device.")
            return
        if pos_s >= dur_s:
            if self.loop_btn.isChecked():
                self.play(start_s=0.0)
            else:
                self.stop(reset_pos=True)
            return
        self._update_pos_badge(pos_s)

    def _update_pos_badge(self, pos_s: float):
        self.scrubber.set_playhead(pos_s)
        if self.plan and self.director_desk.isVisible():
            self.director_desk.chart.show_bar(int(pos_s*self.plan["bpm"]/240))
        if not self.plan or self.mix is None:
            return
        beat_total = pos_s * (self.plan["bpm"] / 60.0) + 1.e-8
        bar_num = int(beat_total // 4) + 1
        beat_num = int(beat_total % 4) + 1
        _idx, sec_lbl = self.scrubber.section_at_time(pos_s)
        mm, ss = divmod(int(pos_s), 60)
        tot_m, tot_s = divmod(int(len(self.mix) / self.sr), 60)
        chord = f" · {self._song_chords[bar_num-1]}" if 0 < bar_num <= len(self._song_chords) else ""
        self.pos_lbl.setText(f"Bar {bar_num}.{beat_num}{chord} · {sec_lbl} · {mm}:{ss:02d}/{tot_m}:{tot_s:02d}")

        if self.stage and self.stage.isVisible():
            self.stage.tick(pos_s)

    # ------------------------------------------------------------------ persistence & output
    def _file_copy(self):
        """Include isolated hits only when explicitly requested. Never rewrite the open take."""
        plan = dict(self.plan)
        if not plan.get("embedded_kit") and (plan["sounds"].get("drums") != "kit:ref"
                                             or not self._matches_reference(plan, self._take_ref)):
            return plan
        answer = QMessageBox.question(
            self, "Take the kit with you?",
            "Include short drum hits and any sampled 808 in this beat file? "
            "They will play on your phone and other computers. Anyone with the file can hear these sounds. "
            "The original recording stays here.",
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
            QMessageBox.Yes if plan.get("embedded_kit") else QMessageBox.No)
        if answer == QMessageBox.Cancel:
            return None
        if answer == QMessageBox.No:
            plan.pop("embedded_kit", None)
        elif not plan.get("embedded_kit"):
            plan = E.portable_kit.attach(plan, self._take_ref[1], self.sr)
        return plan

    def save_plan_file(self):
        if not self.plan:
            return
        title = audio_io.portable_basename(self.plan.get("title"), "Beat", 112)
        path, _ = QFileDialog.getSaveFileName(self, "Save Beat Maker Plan",
                                              f"{title}.sibbeat.json", "SIB Beat Plan (*.sibbeat.json *.json)")
        if path:
            try:
                delivery.check_destination(self.state.project if self.state else None, path, ".json")
                plan = self._file_copy()
                if plan is None:
                    return
                with delivery.staged_file(path) as staged:
                    E.save_plan_json(workstation.exchange_plan(plan), staged)
            except (OSError, ValueError, RuntimeError, TypeError) as exc:
                self._err(str(exc))
                return
            self._status(f"Saved editable beat plan: {os.path.basename(path)}")

    def _sync_project_beat(self):
        project = self.state.project if self.state else None
        self.project_beat_btn.setVisible(bool(getattr(project, "beat_plan", None)))

    def _edit_project_beat(self):
        if self._busy_now or not self.state:
            return
        from ..core.beatgen import project_beat
        song = self.state.project
        try:
            plan = project_beat.restore(song)
            if self.plan and QMessageBox.question(
                    self, "Edit project beat", "Replace the current Beat Maker preview with this song’s saved beat? "
                    "Unsaved edits in the preview will be lost. The song and recordings stay as they are.",
                    QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Yes:
                return
            if self.state.project is song:
                self.load_plan_dict(plan)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, AttributeError, OverflowError) as exc:
            self._err(f"Could not open this score. You can still use the recorded mix. {exc}")

    def load_plan_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load Beat Maker Plan", "",
                                              "SIB Beat Plan (*.sibbeat.json *.json)")
        if path:
            try:
                pl = E.load_plan_json(path)
                self.load_plan_dict(pl)
            except Exception as ex:
                self._err(str(ex))

    def load_plan_dict(self, plan_data: dict, choice=-1):
        """Restore and render a saved BeatPlan dict (from .sibbeat.json or Beat Library)."""
        if self._busy_now:
            return
        plan = E.deserialize_plan(workstation.exchange_plan(plan_data) if choice >= 0 else plan_data)
        plan["sounds"] = dict(plan["sounds"])
        plan.pop("_fallbacks", None)
        source = self._take_ref if choice >= 0 else self.ref
        plan = workstation.playback_plan(plan, desktop=True, reference=self._matches_reference(plan, source))
        # An uncached switch within the current group is still the same idea.
        if choice < 0:
            self.include_voice.setChecked(False)
            self.study_choice.setCurrentIndex(0)
        theme = plan.get("songbook") or {}
        self.theme_picker.setCurrentIndex(max(0, self.theme_picker.findData(theme.get("id"))))
        self.theme_mode.setCurrentIndex(max(0, self.theme_mode.findData(theme.get("mode"))))
        self.idea.setText(plan.get("idea", ""))
        self.preset_picker.setCurrentIndex(next((i for i in range(1,self.preset_picker.count())
            if (self.preset_picker.itemData(i) or {}).get("idea")==self.idea.text()),0))
        mutes = E.mix_mutes(plan)
        gen = self._next_gen()
        self._busy(True, f"Loading '{plan.get('title', 'Beat')}'…", sweep=True)
        self.stop(reset_pos=True)

        def job(task):
            bundle = self._render_session(plan, task, mutes, switching_take=choice >= 0)
            return gen, plan, bundle, self.takes if choice >= 0 else [], choice
        run_task(job, self._show, self._err, lambda t, f: self._progress(t, f))

    def _rating_buttons(self, *_):
        mix = self.rate_focus.currentData() == "mix"
        self.like.setText("Learn" if mix else "Like")
        self.dislike.setText("Forget" if mix else "Dislike")
        self.like.setToolTip("Save this genre’s fader balance on this PC, up to 3 dB per part."
                             if mix else "Use more of this in future beats")
        self.dislike.setToolTip("Clear only this genre’s saved fader balance. This take stays the same."
                                if mix else "Use less of this in future beats")
        available = self.rate_focus.currentData() not in self._rated_choices
        self.like.setEnabled(available)
        self.dislike.setEnabled(available)

    def rate(self, liked):
        focus = self.rate_focus.currentData()
        if not self.plan or focus in self._rated_choices:
            return
        try:
            target = dict(self.plan, gains=self._gains(), mixer=self._mixer()) if focus == "mix" else self.plan
            description = self.brain.rate(target, liked, focus=focus)
        except (OSError, ValueError) as error:
            self._status(f"Rating unchanged · {error}")
            return
        if focus != "mix":
            self._rated_choices.add(focus)
        self._rating_buttons()
        glass.flash(self.like if liked else self.dislike, theme.TEAL if liked else theme.RED, 24)
        self._update_brain()
        message = ("More" if liked else "Less") + " like this · " + self.rate_focus.currentText()
        if focus == "mix":
            message = self.plan["style"].replace("_", " ").title() + (" · Mix learned" if liked else " · Mix forgotten")
        if self.win and hasattr(self.win, "toast") and hasattr(self.win.toast, "show_message"):
            self.win.toast.show_message(message)
        self._status(message + (" · " + description if description else ""))

    def save_to_library(self):
        if not self.plan or self.mix is None:
            return
        try:
            copy = self._file_copy()
        except ValueError as exc:
            self._err(str(exc))
            return
        if copy is None:
            return
        plan, mix, sr = workstation.exchange_plan(copy), self.mix.copy(), self.sr
        self._busy(True, "Saving to Beat Library…")

        def job(task):
            task.report("Saving beat, waveform & editable plan to Beat Library…", 0.5)
            return E.save_plan_to_library(plan, mix, sr)

        def done(meta):
            self._busy(False)
            if self.win and hasattr(self.win, "beat_panel"):
                try:
                    self.win.beat_panel.refresh()
                except Exception:
                    pass
            glass.flash(self.save_lib_btn, theme.TEAL, 24)
            self._status(f"Saved '{meta.get('name', plan['title'])}' to Beat Library (reopenable in Beat Maker!)")

        run_task(job, done, self._err, lambda t, f: self._progress(t, f))

    def add_to_song(self, as_stems):
        p = self.state.project if self.state else None
        if not p or self.mix is None or self._busy_now:
            return
        self.stop(reset_pos=False)
        if not as_stems:
            self._commit([(self.plan["title"], self.mix)], False)
            return
        plan = dict(self.plan)
        plan["gains"] = self._gains()
        units, fx = self._unit_proc_stems, self._fx_stem
        mutes = self._muted_parts()
        self._busy(True, "Preparing stems with mix headroom…")

        def job(_task):
            proc = E.aligned_stems(plan, units, fx, self.sr, mutes=mutes)
            labels = {**E.PART_LABEL, "fx": "FX & Transitions"}
            order = list(E.PARTS) + ["fx"]
            return [(f"{plan['title']} {labels[k]}", proc[k]) for k in order if k in proc]

        def done(items):
            self._busy(False)
            if self.state.project is p:
                self._commit(items, True)
        run_task(job, done, self._err, lambda t, f: self._progress(t, f))

    def _recording_mix(self, insert):
        """Use the same pre-master for an overdub here or in another DAW."""
        if self._busy_now or not self.plan or not self._unit_proc_stems:
            return
        project = self.state.project if self.state else None
        plan, units, fx = self.plan, self._unit_proc_stems, self._fx_stem
        title = plan["title"] + " - Recording"
        sr = self.sr
        if insert:
            if not project:
                return
            self.stop(reset_pos=False)
            rate = project.sr
        else:
            rate = sr
            safe = audio_io.portable_basename(title, "Beat - Recording", 112)
            path, _ = QFileDialog.getSaveFileName(self, "Save recording mix", safe+".wav", "WAV (*.wav)")
            if not path:
                return
            try:
                delivery.check_destination(project, path, ".wav")
            except ValueError as exc:
                self._err(str(exc))
                return
        self._busy(True, "Preparing the recording mix…")

        def job(task):
            task.report("Checking headroom before mastering…", .4)
            audio = E.recording_mix(plan, units, fx, sr, output_sr=rate)
            if insert:
                return audio
            with delivery.staged_file(path) as staged:
                E.voices.save_mix(staged, audio, rate, plan)

        def done(audio):
            self._busy(False)
            if not insert:
                self._status(f"Saved {os.path.basename(path)} with at least 6 dB of headroom.")
            elif self.state.project is project and project.sr == rate:
                self._commit([(title, audio)], False, source_rate=rate)
        run_task(job, done, self._err, self._progress)

    def _commit(self, items, as_stems, *, source_rate=None):
        """Put rendered audio on beat tracks (one undo step) and place section markers."""
        from ..core.project import Clip, Marker
        p = self.state.project
        if not items or not any(np.any(audio) for _, audio in items):
            self._err("No audio is audible. Check the Beat Maker mutes, solos and levels.")
            return
        old = [t for t in p.beat_tracks() if t.clips and (not t.mute or t.solo)]
        mute_old = False
        if old:
            names = ", ".join(t.name for t in old[:3]) + ("…" if len(old) > 3 else "")
            ans = QMessageBox.question(
                self, "Beat Maker",
                f"This song already has a beat ({names}).\n\nMute the old beat so you only hear the new one?\n"
                f"(The song's tempo and key will follow the new beat: {self.plan['bpm']:.0f} BPM. "
                "You can unmute the old tracks any time.)",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
            if ans == QMessageBox.Cancel:
                return
            mute_old = ans == QMessageBox.Yes
        source_rate = source_rate or self.sr
        from ..core.beatgen.sounds import _resample
        try:
            ids = p.pool.add_arrays((_resample(a, source_rate, p.sr) if source_rate != p.sr else a, name)
                                    for name, a in items)
        except (OSError, ValueError, RuntimeError) as exc:
            self._err(f"Could not add the beat. {exc}")
            return
        self.state.push_undo("Add generated beat")
        added = []
        for (name, _), fid in zip(items, ids):
            empty = next((t for t in p.beat_tracks() if not t.clips and not t.mute), None)
            tr = empty or p.add_track(name[:40], "beat", index=len(p.beat_tracks()))
            tr.name = name[:40]
            tr.clips.append(Clip(fid, 0, len(p.pool.get(fid)), 0, name=name))
            added.append(tr)
        solo = p.route_generated_tracks(added, old if mute_old else ())
        p.bpm = self.plan["bpm"]
        p.beat_offset_s = 0.0
        p.time_sig = 4
        p.key_root, p.key_scale = self.plan["root"], self.plan["scale"].title()
        p.a4 = 440.
        from ..core.automatch import lock_beat
        lock_beat(p, "Beat Maker")
        chart = getattr(getattr(self, "_unit_proc_stems", None), "flow", None)
        p.beat_flow = flow_coach.bind(chart, list(ids))
        from ..core.beatgen import project_beat
        keep = self.keep_project_beat.isChecked()
        p.beat_plan = project_beat.capture(self.plan) if keep else None
        self.preview_btn.setChecked(False)
        if self.win and hasattr(self.win, "auto"):
            self.win.auto.sync()
        secs = E.section_markers(self.plan)
        placed_markers = 0
        if mute_old:
            p.markers = [mk for mk in p.markers if mk.kind != "section"]
        if len(secs) > 1 and not any(mk.kind == "section" for mk in p.markers):
            for t_s, label in secs:
                p.markers.append(Marker(int(round(t_s * p.sr)), label, kind="section"))
            p.markers.sort(key=lambda m: m.pos)
            placed_markers = len(secs)
        p.dirty = True
        self.state.tracks_changed.emit()
        self.state.modified()
        if self.win and hasattr(self.win, "_update_key_lbl"):
            self.win._update_key_lbl()
            self.win.timeline.rebuild()
        self._status(f"Added '{self.plan['title']}' to the song ({'stems' if as_stems else 'one track'})"
                     + (", muted the old beat" if mute_old else "")
                     + (", included in Solo" if solo else "")
                     + (f", placed {placed_markers} section markers" if placed_markers else "") + ". Undo with Ctrl+Z."
                     + (" Editable beat saved with song." if p.beat_plan else
                        " Save .sibbeat separately to reopen this performance." if keep else ""))
        glass.flash(self.add_btn, theme.TEAL, 24)

    def export_stems_folder(self):
        if not self.plan or not self._unit_proc_stems:
            return
        folder = QFileDialog.getExistingDirectory(self, "Choose parent folder for a new Stems Pack")
        if not folder:
            return
        try:
            plan = self._file_copy()
        except ValueError as exc:
            self._err(str(exc))
            return
        if plan is None:
            return
        plan["gains"] = self._gains()
        plan["mixer"] = self._mixer()
        stems, mix, sr = self.stems, self.mix, self.sr
        processed = self._unit_proc_stems, self._fx_stem
        self._busy(True, "Exporting 24-bit WAV Stems Pack + MIDI…")

        def job(_task):
            return delivery.write_beat_stems(folder, plan, stems, mix, sr, processed=processed)

        def done(result):
            count, destination = result
            self._busy(False)
            self._status(f"Exported {count} files (stems + mix + MIDI + .sibbeat) to {destination}")
        run_task(job, done, self._err, lambda t, f: self._progress(t, f))

    def save_wav(self):
        if self.mix is None:
            return
        title = audio_io.portable_basename(self.plan.get("title"), "Beat", 112)
        path, _ = QFileDialog.getSaveFileName(self, "Save beat", f"{title}.wav", "WAV (*.wav)")
        if path:
            try:
                delivery.check_destination(self.state.project if self.state else None, path, ".wav")
                with delivery.staged_file(path) as staged:
                    E.voices.save_mix(staged, self.mix, self.sr, self.plan)
            except (OSError, ValueError, RuntimeError, TypeError) as exc:
                self._err(str(exc))
                return
            self._status(f"Saved {os.path.basename(path)}")

    def save_midi(self):
        if not self.plan:
            return
        title = audio_io.portable_basename(self.plan.get("title"), "Beat", 112)
        path, _ = QFileDialog.getSaveFileName(self, "Export MIDI", f"{title}.mid", "MIDI (*.mid)")
        if path:
            try:
                delivery.check_destination(self.state.project if self.state else None, path, ".mid", ".midi")
                with delivery.staged_file(path) as staged:
                    E.write_midi(workstation.exchange_plan(self.plan), staged)
            except (OSError, ValueError, RuntimeError, TypeError) as exc:
                self._err(str(exc))
                return
            self._status(f"Saved {os.path.basename(path)}: open it in any DAW")

    # ------------------------------------------------------------------ brain
    def _study_change(self, op, value=None):
        from ..core.beatgen import study_book
        if self._busy_now:
            return
        try:
            count = study_book.change(self.brain, op, value, persist=True)
        except (OSError, ValueError, TypeError) as exc:
            self._update_brain()
            QMessageBox.warning(self, "Beat Director", str(exc))
            return
        self._update_brain()
        if op in ("import", "save", "library"):
            self._status(f"Director studies saved · {count}" if count else "No new studies to add.")
        return count

    def _teach_takes(self):
        if self._busy_now or not self.plan or len(self.takes) != 3 or self.take_index < 0:
            return
        if (self.sequencer.has_pending() or
                any(self.pianoroll.has_pending(part) for part in E.PARTS if part != "drums")):
            self._status("Apply or undo pending drum and note edits before comparing takes.")
            return
        from .take_lesson import TakeLesson
        plans = list(self.takes)
        plans[self.take_index] = dict(self.plan, gains=self._gains(), mixer=self._mixer())
        dialog = TakeLesson(self, plans, self.brain)
        try:
            dialog.exec()
            if dialog.changed:
                self._update_brain()
                self._status("Updated local preferences. Your takes are unchanged.")
        finally:
            dialog.deleteLater()

    def _study_take(self):
        if self._busy_now or not self.plan:
            return
        if (self.sequencer.has_pending() or
                any(self.pianoroll.has_pending(part) for part in E.PARTS if part != "drums")):
            message = "Apply or undo pending drum and note edits before studying this beat."
        else:
            target = dict(self.plan, gains=self._gains(), mixer=self._mixer())
            count = self._study_change("take", target)
            if count is None:
                return
            message = (f"Study {len(self._study_rows)} saved. Choose it above to direct a new song."
                       if count else "This beat is already in your studies.")
        self.study_result.setText(message)
        self.study_result.show()
        self._status(message)

    def _save_study(self):
        if self.ref:
            count = self._study_change("save", self.ref[0])
            if count is not None:
                self.teach.setText("Study saved" if count else "Study already saved")

    def _import_studies(self):
        from ..core.beatgen import study_book
        path, _ = QFileDialog.getOpenFileName(self, "Import studies", "", "Director studies (*.sibstudy.json)")
        if not path:
            return
        try:
            with open(path, "rb") as source:
                text = source.read(study_book.MAX_BYTES+1)
        except OSError as exc:
            QMessageBox.warning(self, "Beat Director", str(exc))
            return
        self._study_change("import", text)

    def _export_studies(self):
        from PySide6.QtCore import QIODevice, QSaveFile
        from ..core.beatgen import study_book
        path, _ = QFileDialog.getSaveFileName(self, "Export studies", "Director.sibstudy.json",
                                              "Director studies (*.sibstudy.json)")
        if not path:
            return
        if not path.lower().endswith(".sibstudy.json"):
            path += ".sibstudy.json"
            if os.path.exists(path) and QMessageBox.question(
                    self, "Export studies", "Replace the existing study file?") != QMessageBox.Yes:
                return
        try:
            payload = study_book.export_text(self.brain).encode("utf-8")
            dest = QSaveFile(path)
            if (not dest.open(QIODevice.WriteOnly) or dest.write(payload) != len(payload)
                    or not dest.commit()):
                raise OSError(dest.errorString())
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Beat Director", str(exc))
            return
        self._status("Exported anonymous Director studies.")

    def _forget_study(self):
        number = self.study_choice.currentData()
        row = self._selected_study()
        if not row or self._busy_now:
            return
        message = (f"Forget only Study {number} on this PC?\n\n{self.study_preview.text()}\n\n"
                   "Later studies will be renumbered. Ratings and saved beats will stay.")
        if QMessageBox.question(self, "Beat Director", message, QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) != QMessageBox.Yes:
            return
        if self.study_choice.currentData() != number or self._selected_study() != row:
            self._status("Study selection changed. Choose the study again.")
            return
        if self._study_change("remove", dict(number=number, expected=row)) is not None:
            self.teach.setText("Save as a Director study")
            self._status(f"Forgot Study {number} on this PC.")

    def _forget_studies(self):
        if QMessageBox.question(self, "Beat Director",
                                "Forget all studies on this PC? Ratings and saved beats will stay.",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            if self._study_change("forget") is not None:
                self.teach.setText("Save as a Director study")

    def _learn_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Choose complete songs for Beat Director", "",
            "Audio (" + " ".join(f"*{e}" for e in audio_io.AUDIO_EXTENSIONS) + ")")
        if files:
            self._learn_songs(files)

    def learn_library(self):
        from ..core import beats as BL
        rows = list(BL.list_beats())
        if rows:
            self._learn_songs(rows, resolve=BL.audio_path)
        else:
            QMessageBox.information(self, "Beat Director",
                                    "Your Beat Library is empty. Use Study audio files to choose songs on this PC.")

    def _cancel_study(self):
        if self._study_event:
            self._study_event.set()
            self.cancel_study.setText("Cancelling after this file…")
            self.cancel_study.setEnabled(False)

    def _learn_songs(self, items, *, resolve=None):
        from threading import Event
        from . import study_audio
        from ..core.beatgen import director_memory, study_book
        if self._busy_now:
            return
        prior = study_book.guides(self.brain)
        if len(prior) >= director_memory.LIMIT:
            QMessageBox.information(self, "Beat Director", "All 48 study slots are full.")
            return
        self._busy(True, "Studying complete songs…")
        stop = self._study_event = Event()
        self.cancel_study.setText("Cancel study")
        self.cancel_study.setEnabled(True)
        self.cancel_study.show()
        self.study_result.hide()
        self.ensureWidgetVisible(self.cancel_study)

        def job(task):
            return study_audio.collection(items, prior, resolve=resolve, progress=task.report,
                                          cancelled=stop.is_set)

        def finished():
            self._study_event = None
            self.cancel_study.hide()
            self._busy(False)

        def failed(message):
            finished()
            self._err(message)

        def done(result):
            finished()
            if result is None or stop.is_set():
                message = "Study cancelled. No songs added."
            else:
                fresh, counts = result
                count = self._study_change("library", fresh)
                if count is None:
                    return
                message = f"Added {count} studies"
                if counts["duplicate"]:
                    message += f" · {counts['duplicate']} already saved"
                if counts["skipped"]:
                    message += f" · {counts['skipped']} unreadable, over 8 minutes or missing a clear form"
                if counts["remaining"]:
                    message += f" · {counts['remaining']} left out at the 48-study limit"
            self.study_result.setText(message)
            self.study_result.show()
            self.ensureWidgetVisible(self.study_result)
            self._status(message)
        run_task(job, done, failed, self._progress)

    def forget(self):
        if QMessageBox.question(self, "Beat Brain",
                                "Reset ratings, earlier examples and recent takes? Studies and saved faders will stay.") == QMessageBox.Yes:
            self._study_change("reset")
