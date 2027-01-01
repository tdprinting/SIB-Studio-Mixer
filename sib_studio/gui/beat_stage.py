"""Interactive Beat Maker preview. Drawing runs from the transport clock, never the audio thread."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ..core.beatgen import engine as E, drums
from . import theme, glass
from .workspace import SessionWave


class BeatCover(QFrame):
    """Browse the real Beat Maker presets on an otherwise empty arrangement."""

    def __init__(self, panel, timeline):
        super().__init__(timeline)
        self.panel = panel
        self.dismissed = False
        self.setObjectName("beatCover")
        self.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 10, 18, 15)
        layout.setSpacing(8)
        top = QHBoxLayout()
        self.tag = QLabel()
        self.tag.setObjectName("workspaceLabel")
        top.addWidget(self.tag, 1)
        close = QPushButton("Timeline")
        close.setToolTip("Show the empty arrangement")
        close.clicked.connect(self.dismiss)
        top.addWidget(close)
        layout.addLayout(top)
        # The sleeve stays centered as the inspector is resized. The image is
        # drawn at the screen resolution, and the vinyl rotates independently.
        sleeve = QHBoxLayout()
        self.cover = SessionWave()
        sleeve.addStretch(1)
        sleeve.addWidget(self.cover)
        sleeve.addStretch(1)
        layout.addLayout(sleeve, 1)
        self.title = QLabel()
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setObjectName("welcomeTitle")
        self.title.setTextFormat(Qt.PlainText)
        layout.addWidget(self.title)
        self.description = QLabel()
        self.description.setAlignment(Qt.AlignCenter)
        self.description.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.description.setTextFormat(Qt.PlainText)
        self.description.setObjectName("muted")
        layout.addWidget(self.description)
        self.actions = QWidget()
        row = QHBoxLayout(self.actions)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        for text, tip, slot in (("‹", "Previous preset", lambda: self.browse(-1)),
                                ("Generate beat", "Generate with the settings in Beat Maker", panel.go.click),
                                ("Compare takes", panel.compare_btn.toolTip(), panel.compare_btn.click),
                                ("›", "Next preset", lambda: self.browse(1))):
            button = QPushButton(text)
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip(tip)
            button.setAccessibleName(tip if len(text) == 1 else text)
            button.setMinimumSize(38, 37)
            if text == "Generate beat":
                button.setObjectName("primary")
                button.setMinimumWidth(138)
            elif text == "Compare takes":
                self.compare = button
                panel.auto_pick.toggled.connect(button.setVisible)
            row.addWidget(button)
        row.addStretch(1)
        layout.addWidget(self.actions)
        self.slots = {spec["name"]: i for i, spec in enumerate(E.BEAT_PRESETS)}
        panel.idea.textChanged.connect(self.caption)
        panel.preset_picker.currentIndexChanged.connect(self.caption)
        self.caption()

    def dismiss(self):
        self.dismissed = True
        self.hide()
        self.panel.win.welcome.dismissed = True
        self.panel.win._update_welcome()

    def _index(self):
        return self.slots.get(self.panel.preset_picker.currentText())

    def browse(self, delta):
        if self.panel._busy_now:
            return
        i = self._index()
        if i is None:
            i = -1 if delta > 0 else 0
        self.panel.apply_preset(E.BEAT_PRESETS[(i + delta) % len(self.slots)])

    def caption(self):
        i = self._index()
        self.title.setText("Make a beat" if i is None else E.BEAT_PRESETS[i]["name"].split(" · ")[-1])
        self.tag.setText(f"PRESET  {i+1:02} / {len(self.slots)}" if i is not None else
                         f"BEAT MAKER   /   {len(self.slots)} PRESETS")
        text = self.panel.idea.text() or "Describe a sound in Beat Maker or browse the presets."
        self.description.setToolTip(text)
        self.description.setText(self.description.fontMetrics().elidedText(text, Qt.ElideRight, self.width()-44))

    def progress(self, text, fraction):
        self.description.setText(f"{text}   {round(100*fraction)}%")

    def refresh(self):
        host = self.parentWidget()
        win = self.panel.win
        project = win.state.project
        if (self.dismissed or theme.current_theme() != "booth" or self.panel.plan is not None
                or not self.panel.isVisible() or win.engine.playing or win.engine.recording
                or host.width() < 445 or host.height() < 265 or not project
                or project.saved_path or any(t.clips for t in project.tracks)):
            self.hide()
            return
        if not win.welcome.isHidden():
            win.welcome.dismissed = True
            win.welcome.hide()
        self.setGeometry(host.rect())
        h = min(328, self.height()-183, int((self.width()-56)/2.65))
        self.cover.setFixedSize(round(h*2.65), h)
        self.compare.setVisible(self.panel.auto_pick.isChecked())
        self.actions.setEnabled(not self.panel._busy_now)
        self.caption()
        if self.panel._busy_now:
            self.progress("Making the beat…", 0)
        self.show()
        self.raise_()
        self.cover.sync_animation()


class BeatMap(QWidget):
    """Seekable master waveform and a moving two-bar score with part switches."""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.cursor_s = 0.
        self.events = {}
        self.spans = []
        self.peaks = np.zeros(1)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(195)
        self.setToolTip("Click the waveform to seek. Click a part name to mute it or bring it back.")
        self.setAccessibleName("Beat waveform and two-bar score")

    def load(self):
        p = self.panel.plan
        tracks, self.bars = E.arrange(p)
        self.spans = []
        bar = 0
        for (name,size,_,_), (_,label) in zip(E.sections(p), E.section_markers(p)):
            self.spans.append((bar,bar+size,name,label))
            bar += size
        if len(self.spans) < 2:
            self.spans.clear()
        self.setToolTip("Click a section name to hear it from the start. Click the waveform to seek. "
                        "Click a part name to mute it or bring it back.")
        self.step_s = 15. / p["bpm"]
        self.events = {}
        swing = drums.swing_for(p)
        for name, notes in tracks.items():
            rows = []
            if name == "drums":
                notes = drums.swing_hits(notes, swing)
            for note in notes:
                if name == "drums":
                    s, voice, v = note
                    key = {"kick": 0, "snare": 2, "clap": 2, "hat": 4, "shaker": 4}.get(voice, 3)
                    d = .69 if key < 3 else .32
                else:
                    s, d, key, v = note[:4]
                start = s if name == "drums" else drums.apply_swing(s, swing)
                rows.append((start, d, key, v))
            low, high = min((r[2] for r in rows), default=0), max((r[2] for r in rows), default=1)
            self.events[name] = [(s, d, (k - low + 1) / (high - low + 2), v) for s, d, k, v in rows]
        self.refresh_wave()

    def refresh_wave(self):
        a = self.panel._monitor_mix()
        self.duration = len(a) / self.panel.sr
        stride = max(1, len(a) // 1024)
        # Bound scratch memory independently of song length. Use both channels.
        self.peaks = np.maximum.reduceat(np.maximum(abs(a[::8, 0]), abs(a[::8, 1])),
                                        np.arange(0, len(a[::8]), max(1, stride // 8)))
        self.update()

    def geometry_values(self):
        top = min(110, self.height() * .26)
        left = min(self.width() * .24, 122)
        return top, left, (self.height() - top - 28) / len(E.PARTS)

    def mousePressEvent(self, event):
        if not self.events or event.button() != Qt.LeftButton:
            return
        x, y = event.position().x(), event.position().y()
        top, left, row = self.geometry_values()
        if y < top:
            fraction = np.clip((x - 10) / max(1, self.width() - 20), 0, .999)
            if self.spans and y >= top - 23:
                for idx,(start,end,_,_) in enumerate(self.spans):
                    if fraction*self.bars < end:
                        self.panel.jump_to_section(idx, start*16*self.step_s)
                        return
            t = fraction * self.duration
            self.panel.jump_to_section(self.panel.scrubber.section_at_time(t)[0], t)
        elif y > top + 22 and x < left:
            idx = int((y - top - 22) / row)
            if idx < len(E.PARTS) and self.panel.result.isEnabled():
                self.panel.part_rows[E.PARTS[idx]][2].toggle()

    def paintEvent(self, _event):
        if not self.events:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        top, left, rh = self.geometry_values()
        dx = (w - left - 10) / 32
        pos = min(self.cursor_s / self.step_s, self.bars * 16 - .001)
        start = int(pos // 32) * 32
        progress = min(1., self.cursor_s / self.duration)
        moving = self.panel._playing and not glass.reduced_motion()
        pulse = (1 - (pos / 4) % 1) ** 4 if moving else 0
        p.fillRect(self.rect(), QColor(theme.SCREEN))
        # Tinted history above the score. Scale transients subtly on every beat.
        grad = QLinearGradient(10, 0, w - 10, 0)
        grad.setColorAt(0., QColor(theme.LIME))
        grad.setColorAt(1., QColor(theme.BLUE))
        count = max(1, int((w - 20) / 3))
        levels = np.maximum.reduceat(self.peaks, np.arange(count) * len(self.peaks) // count)
        p.setPen(Qt.NoPen)
        p.setBrush(grad)
        wave_h = top - 23 if self.spans else top
        if self.spans:
            p.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
            colors = {"Verse": theme.BLUE, "Hook": theme.LIME, "Pre-Hook": theme.AMBER, "Bridge": "#C390FF"}
            for lo,hi,name,label in self.spans:
                tint = QColor(colors.get(name, theme.TEAL))
                active = lo <= pos/16 < hi
                tint.setAlpha(225 if active else 42)
                x0, x1 = (10+(w-20)*b/self.bars for b in (lo,hi))
                rect = QRectF(x0,top-22,max(1,x1-x0-2),20)
                p.fillRect(rect,tint)
                p.setPen(QColor(theme.SCREEN if active else theme.TEXT))
                if p.fontMetrics().horizontalAdvance(label)+5 > rect.width():
                    label = name[0] + (label[-1] if label[-1].isdigit() else "")
                if p.fontMetrics().horizontalAdvance(label) <= rect.width():
                    p.drawText(rect,Qt.AlignCenter,label)
            p.setPen(Qt.NoPen)
        for i, level in enumerate(levels):
            p.setOpacity(.97 if i / count <= progress else .35)
            height = max(2, float(level) ** .72 * (wave_h - 13) * (1 + .06 * pulse))
            p.drawRoundedRect(QRectF(10 + (w - 20) * i / count, (wave_h - height) * .5, 2, height), 1, 1)
        p.setOpacity(1)
        x = 10 + (w - 20) * progress
        p.fillRect(QRectF(x, 3, 2, wave_h - 6), QColor(theme.TEXT))
        p.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        for i in range(8):
            x = left + dx * 4 * i
            active = int(pos // 4) % 8 == i
            if active:
                shade = QColor(theme.BLUE)
                shade.setAlpha(int(22 + pulse * 22))
                p.fillRect(QRectF(x, top, dx * 4, h - top), shade)
            p.setPen(QColor(theme.TEXT if active else theme.MUTED))
            p.drawText(QRectF(x + 4, top, dx * 4 - 4, 22), Qt.AlignVCenter,
                       f"{1 + start // 16 + i // 4}.{1 + i % 4}")
            p.setPen(QColor(theme.LINE_HI if i % 4 == 0 else theme.LINE))
            p.drawLine(QPointF(x, top + 22), QPointF(x, h - 4))
        muted = self.panel._muted_parts()
        colors = [theme.TEAL, theme.AMBER, theme.BLUE, "#C390FF", "#FB89AD"]
        for row, part in enumerate(E.PARTS):
            y = top + 22 + rh * row
            color = QColor(colors[row])
            p.setPen(QColor(theme.LINE))
            p.drawLine(QPointF(0, y), QPointF(w, y))
            p.setOpacity(.29 if part in muted else 1.)
            p.setPen(color)
            p.drawText(QRectF(10, y, left-10, rh), Qt.AlignVCenter, ["Drums","Bass","Chords","Melody","Counter"][row])
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            for s, d, k, v in self.events[part]:
                if s + d <= start or s >= start + 32:
                    continue
                active = moving and s <= pos < s + d
                p.setOpacity(.14 if part in muted else 1. if active else .22 + .62 * v / 127)
                ht = max(2.5, min(8., rh * .12)) * (1.35 if active else 1.)
                x0 = left + dx * max(0., s - start)
                x1 = left + dx * min(32., s + d - start)
                p.drawRoundedRect(QRectF(x0, y + .5 * rh + (.5-k) * rh * .84 - ht/2,
                                         max(2, x1-x0-1), ht), 1.8, 1.8)
            p.setOpacity(1.)
        x = left + (pos - start) * dx
        p.setPen(QPen(QColor(theme.TEXT), 1.4))
        p.drawLine(QPointF(x, top + 20), QPointF(x, h - 4))
        p.end()


class BeatStage(QFrame):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        row = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("pageTitle")
        self.title.setWordWrap(True)
        row.addWidget(self.title, 1)
        self.clock = QLabel()
        self.clock.setObjectName("keyChip")
        row.addWidget(self.clock)
        close = QPushButton("Timeline")
        close.clicked.connect(lambda: panel.preview_btn.setChecked(False))
        row.addWidget(close)
        layout.addLayout(row)
        self.score = BeatMap(panel)
        layout.addWidget(self.score, 1)
        line = QHBoxLayout()
        for i, take in enumerate(panel.take_buttons):
            button = QPushButton(take.text())
            button.setToolTip(take.toolTip())
            button.clicked.connect(lambda _, idx=i: panel.select_take(idx))
            line.addWidget(button)
        self.options = line
        line.addStretch()
        self.full = QPushButton("Full song")
        self.full.setToolTip("Build a song around the current hook. SIB picks the form by tempo and style.")
        self.full.clicked.connect(lambda: panel.expand("auto_song"))
        line.addWidget(self.full)
        self.play = QPushButton("Play")
        self.play.clicked.connect(panel.toggle_play)
        line.addWidget(self.play)
        add = QPushButton("Use beat")
        add.setObjectName("primary")
        add.setToolTip("Add the stereo beat to your timeline")
        add.clicked.connect(lambda: panel.add_to_song(False))
        line.addWidget(add)
        layout.addLayout(line)
        self.hide()

    def refresh(self):
        p = self.panel.plan
        self.score.load()
        self.full.setVisible(p["length"] in ("loop", "loop8"))
        count = f"   ·   {self.score.bars} bars" if self.score.spans else ""
        band = E.country.FEELS.get(E.country.enabled(p))
        subtitle = f"   ·   {band}" if band else ""
        self.title.setText(f"{p['title']}{subtitle}   ·   {p['bpm']:g} BPM{count}")
        for i in range(len(self.panel.take_buttons)):
            b = self.options.itemAt(i).widget()
            b.setText(self.panel.take_buttons[i].text())
            b.setVisible(bool(self.panel.takes))
            b.setEnabled(i != self.panel.take_index)

    def tick(self, sec):
        self.score.cursor_s = sec
        self.score.update()
        self.clock.setText(self.panel.pos_lbl.text())
        self.play.setText("Pause" if self.panel._playing else "Play")
