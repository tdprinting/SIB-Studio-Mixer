"""Session and arrangement controls shared by every stage."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)

from ..core import paths
from . import glass, theme


class StudioMark(QWidget):
    """The booth's vinyl turns during playback. Other themes use the five-bar waveform."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(38, 38)
        self.setAccessibleName("SIB Studio")
        self._phase = 0.0
        self._active = False
        self._hover = False
        self._vinyl = QPixmap(f"{theme.BOOTH}/vinyl.png")
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1400)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._tick)

    def _tick(self, v):
        self._phase = float(v)
        self.update()

    def set_playing(self, playing: bool):
        if self._active == bool(playing):
            return
        self._active = bool(playing)
        self._sync_anim()

    def _sync_anim(self):
        vinyl = theme.current_theme() == "booth"
        self._anim.setDuration(5100 if vinyl else 1400)
        want = (self._active or self._hover) and not glass.reduced_motion() and self.isVisible()
        if want:
            if self._anim.state() == QVariantAnimation.Paused:
                self._anim.resume()
            elif self._anim.state() != QVariantAnimation.Running:
                self._anim.start()
        elif vinyl and self._anim.state() == QVariantAnimation.Running:
            self._anim.pause()
        else:
            if not vinyl:
                self._anim.stop()
                self._phase = 0.0
            self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_anim()

    def hideEvent(self, event):
        self._anim.stop()
        super().hideEvent(event)

    def enterEvent(self, event):
        self._hover = True
        self._sync_anim()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self._sync_anim()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        tname = theme.current_theme()
        if tname == "booth" and not self._vinyl.isNull():
            glow = QLinearGradient(r.topLeft(), r.bottomRight())
            glow.setColorAt(0., QColor(theme.RED))
            glow.setColorAt(1., QColor(theme.BLUE))
            painter.setPen(Qt.NoPen)
            painter.setBrush(glow)
            painter.drawEllipse(r)
            glass.draw_record(painter, self._vinyl, r.adjusted(1, 1, -1, -1), self._phase)
            painter.end()
            return
        if tname == "glass":
            grad = QLinearGradient(r.topLeft(), r.bottomRight())
            grad.setColorAt(0.0, QColor("#69ffe2"))
            grad.setColorAt(0.55, QColor(theme.LIME))
            grad.setColorAt(1.0, QColor(theme.BLUE))
            painter.setBrush(grad)
            painter.setPen(QPen(QColor(255, 255, 255, 110), 1.0))
        elif tname == "detailed":
            grad = QLinearGradient(0, r.top(), 0, r.bottom())
            grad.setColorAt(0.0, QColor("#ffd573"))
            grad.setColorAt(0.5, QColor(theme.LIME))
            grad.setColorAt(1.0, QColor("#c58518"))
            painter.setBrush(grad)
            painter.setPen(QPen(QColor("#ffe6a3"), 1.0))
        else:
            painter.setBrush(QColor(theme.LIME))
            painter.setPen(Qt.NoPen)
        rad = 11 if tname == "glass" else (7 if tname == "simplistic" else 9)
        painter.drawRoundedRect(r, rad, rad)
        painter.setPen(QPen(QColor(theme.INK), 2.6, Qt.SolidLine, Qt.RoundCap))
        base_heights = (6.0, 13.0, 23.0, 15.0, 7.0)
        for idx, (x, h0) in enumerate(zip((8, 13.5, 19, 24.5, 30), base_heights)):
            if self._active or self._hover:
                amp = 5.5 if self._active else 3.2
                mod = math.sin(2.0 * math.pi * self._phase + idx * 1.15)
                h = max(4.0, min(25.0, h0 + amp * mod))
            else:
                h = h0
            painter.drawLine(QPointF(x, 19 - h / 2), QPointF(x, 19 + h / 2))
        painter.end()


class SessionHeader(QFrame):
    def __init__(self, window):
        super().__init__()
        self._win = window
        self.setObjectName("sessionHeader")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(13, 9, 13, 9)
        row.setSpacing(11)
        self.mark = StudioMark()
        row.addWidget(self.mark)
        brand = QLabel("SIB STUDIO")
        brand.setObjectName("studioBrand")
        row.addWidget(brand)
        rule = QFrame()
        rule.setObjectName("headerRule")
        rule.setFixedSize(1, 26)
        row.addWidget(rule)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.name = QLabel()
        self.name.setObjectName("sessionName")
        self.name.setTextFormat(Qt.PlainText)
        self.name.setMinimumWidth(48)
        self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        titles.addWidget(self.name)
        self.detail = QLabel()
        self.detail.setObjectName("sessionDetail")
        self.detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        titles.addWidget(self.detail)
        row.addLayout(titles, 1)

        # Quick theme switcher
        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("themeBtn")
        self.theme_btn.setMinimumHeight(32)
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.setToolTip("Switch studio theme")
        tmenu = QMenu(self.theme_btn)
        self._theme_menu_actions = {}
        for key in theme.THEME_ORDER:
            spec = theme.THEMES[key]
            act = tmenu.addAction(f"{spec['name']}  —  {spec['subtitle']}",
                                  lambda _=False, k=key: window.set_theme(k))
            act.setCheckable(True)
            self._theme_menu_actions[key] = act
        self.theme_btn.setMenu(tmenu)
        row.addWidget(self.theme_btn)

        self._icon_buttons = []

        def button(text, icon, callback, tip, primary=False):
            control = QPushButton(text)
            if primary:
                control.setObjectName("primary")
            control.setIcon(glass.glyph_icon(icon, theme.primary_text() if primary else theme.TEXT, 16))
            control.setIconSize(QSize(16, 16))
            control.setMinimumHeight(32)
            control.setToolTip(paths.keys(tip))
            control.setAccessibleName(text or tip.split(" (")[0])
            control.setCursor(Qt.PointingHandCursor)
            control.clicked.connect(callback)
            row.addWidget(control)
            self._icon_buttons.append((control, icon, primary))
            return control

        button("", "search", window.command_palette, "Search commands (Ctrl+K)")
        button("", "settings", window.audio_settings, "Studio settings (Ctrl+,)")
        button("Save", "save", window.save, "Save project (Ctrl+S)")
        button("Export", "export", window.export_mix, "Export mixdown (Ctrl+E)", primary=True)
        self.session_name = ""
        self.session_detail = ""
        self.refresh_theme()

    def refresh_theme(self):
        cur = theme.current_theme()
        spec = theme.theme_spec(cur)
        label = "Booth" if cur == "booth" else spec["name"]
        self.theme_btn.setText(f" {label}  ")
        self.theme_btn.setToolTip(f"{spec['name']} · Switch theme")
        self.theme_btn.setIcon(glass.glyph_icon("theme", theme.LIME, 15))
        self.theme_btn.setIconSize(QSize(15, 15))
        for k, act in self._theme_menu_actions.items():
            act.setChecked(k == cur)
        for btn, icon, primary in self._icon_buttons:
            btn.setIcon(glass.glyph_icon(icon, theme.primary_text() if primary else theme.TEXT, 16))
        self.mark._sync_anim()
        self.mark.update()

    def set_identity(self, name, dirty, detail, saved):
        self.session_name = f"{name}  •" if dirty else name
        label = "Unsaved changes" if dirty else ("Saved project" if saved else "New project")
        self.name.setToolTip(f"{name}\n{label}")
        self.detail.setToolTip(detail)
        self.session_detail = detail
        self._fit_labels()

    def _fit_labels(self):
        for label, value in ((self.name, self.session_name), (self.detail, self.session_detail)):
            label.setText(label.fontMetrics().elidedText(value, Qt.ElideRight, label.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_labels()


class ArrangementHeader(QWidget):
    def __init__(self, window):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(13, 8, 10, 7)
        row.setSpacing(6)
        title = QLabel("Arrangement")
        title.setObjectName("boardTitle")
        row.addWidget(title)
        self.detail = QLabel()
        self.detail.setObjectName("boardDetail")
        self.detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        row.addWidget(self.detail, 1)

        add = QToolButton()
        add.setText("+ Track")
        add.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(add)
        for label, kind, role in (("Beat", "beat", "Beat"), ("Lead vocal", "vocal", "Lead"),
                                  ("Double", "vocal", "Double"), ("Ad-lib", "vocal", "Ad-lib"),
                                  ("Hook", "vocal", "Hook"), ("Harmony", "vocal", "Harmony")):
            menu.addAction(label, lambda _=False, kind=kind, role=role: window.add_track(kind, role))
        add.setMenu(menu)
        row.addWidget(add)

        fit = QToolButton()
        fit.setDefaultAction(window.a_zoom_fit)
        window.a_zoom_fit.setIconText("Fit")
        fit.setToolButtonStyle(Qt.ToolButtonTextOnly)
        row.addWidget(fit)
        mix = QToolButton()
        mix.setDefaultAction(window.bottom.toggleViewAction())
        window.bottom.toggleViewAction().setIconText("Mixer")
        mix.setToolButtonStyle(Qt.ToolButtonTextOnly)
        row.addWidget(mix)

    def set_track_count(self, count):
        self.detail.setText(f"{count} {'track' if count == 1 else 'tracks'}")


class SessionWave(QWidget):
    """Vinyl and cover art or an animated waveform for the empty arrangement."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(62)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.phase = 0.
        self.cover = QPixmap(f"{theme.BOOTH}/cover.jpg")
        self.record = QPixmap(f"{theme.BOOTH}/vinyl.png")
        self.sweep = QVariantAnimation(self)
        self.sweep.setDuration(3400)
        self.sweep.setLoopCount(-1)
        self.sweep.setStartValue(0.)
        self.sweep.setEndValue(1.)
        self.sweep.valueChanged.connect(self._advance)

    def _advance(self, v):
        if glass.reduced_motion():
            self.sweep.stop()
            v = 0.
        self.phase = v
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self.sync_animation()

    def sync_animation(self):
        self.sweep.setDuration(12000 if theme.current_theme() == "booth" else 3400)
        if glass.reduced_motion() or not self.isVisible():
            self.sweep.stop()
        elif self.sweep.state() != QVariantAnimation.Running:
            self.sweep.start()
        self.update()

    def hideEvent(self, event):
        self.sweep.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if theme.current_theme() == "booth" and not self.cover.isNull():
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            h = self.height()
            w = max(1, min(self.width() - h * .65, h * 2.5))
            glass.draw_record(painter, self.record, QRectF(w-h*.4, 0, h, h), self.phase)
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(0, 0, w, h), 8., 8.)
            painter.setClipPath(clip)
            painter.drawPixmap(QRectF(0, 0, w, h), self.cover,
                               QRectF(0, 0, self.cover.width(), min(self.cover.height(), h*self.cover.width()/max(1, w))))
            glass.draw_haze(painter, QRectF(0., 0., w, h), self.phase*12, .29)
            painter.end()
            return
        middle = self.height() / 2
        painter.setPen(QPen(QColor(theme.LINE_HI), 1))
        painter.drawLine(QPointF(1, middle), QPointF(self.width() - 1, middle))
        count = max(1, self.width() // 5)
        for i in range(count):
            position = i / count
            envelope = abs(math.sin(position * math.pi * 5)) ** 1.6
            shimmer = math.exp(-((position - self.phase * 1.4 + .2) / .12)**2)
            height = (3 + 45 * envelope) * (0.35 + 0.65 * abs(math.sin(i * 2.43))) * (1 + .22 * shimmer)
            color = QColor(theme.LIME if position < 0.52 else theme.BLUE)
            color.setAlpha(240 if i % 6 == 0 else int(130 + shimmer * 118))
            painter.setPen(QPen(color, 2, Qt.SolidLine, Qt.RoundCap))
            x = 3 + 5 * i
            painter.drawLine(QPointF(x, middle - height / 2), QPointF(x, middle + height / 2))
        painter.end()
