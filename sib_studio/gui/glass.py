"""Studio graphics, custom vector icons, theme backdrops & smooth UI animations.

Includes:
  * Crisp antialiased vector icon renderer (retina 1x/2x QPainter graphics for every studio control)
  * Theme-aware window Backdrop (Glass frosted aurora, Simplistic flat matte, Detailed studio rack chassis)
  * Smooth button animations: theme-aware HoverGlow, tactile ButtonRipple click wave, BusySweep, PulseButton
  * Fades, cascades (stagger_in), number rollups (count_up), confirmation flash, and Toast notifications
"""
from __future__ import annotations

import math
import sys
from functools import lru_cache

from PySide6.QtCore import (Qt, QObject, QEvent, QEasingCurve, QPropertyAnimation, QVariantAnimation, QTimer,
                            QPoint, QPointF, QRect, QRectF, QSize, QAbstractAnimation)
from PySide6.QtGui import (QColor, QPainter, QPainterPath, QLinearGradient, QRadialGradient, QPixmap, QIcon,
                           QFont, QFontDatabase, QGuiApplication, QPen, QBrush)
from PySide6.QtWidgets import (QWidget, QToolButton, QPushButton, QGraphicsDropShadowEffect, QGraphicsOpacityEffect,
                               QFrame, QLabel, QHBoxLayout)

from . import theme

# ---------------------------------------------------------------- motion setting
_reduced = None


def reduced_motion() -> bool:
    global _reduced
    if _reduced is None:
        try:
            from .dialogs import settings
            v = settings().value("ui/reduce_motion", False)
            _reduced = v in (True, "true", "1", 1)
        except Exception:
            _reduced = False
    return _reduced


def set_reduced_motion(on: bool):
    global _reduced
    _reduced = bool(on)
    try:
        from .dialogs import settings
        settings().setValue("ui/reduce_motion", bool(on))
    except Exception:
        pass


def dur(ms: int) -> int:
    """Animation length, or 0 when the user asked for fewer animations."""
    return 0 if reduced_motion() else int(ms)


# ---------------------------------------------------------------- custom vector studio icons
_ICON_CACHE: dict[tuple, QIcon] = {}
_ICON_FONT = None


def clear_icon_cache():
    _ICON_CACHE.clear()


def icon_font() -> str:
    global _ICON_FONT
    if _ICON_FONT is None:
        fams = set(QFontDatabase.families())
        _ICON_FONT = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in fams), "")
    return _ICON_FONT


def _draw_vector_icon(p: QPainter, name: str, color: str, px: int) -> bool:
    """Paint crisp, modern vector icons on a 0..px coordinate canvas. Returns True if handled."""
    c = QColor(color)
    s = float(px)
    u = s / 16.0  # normalized 16x16 grid unit
    stroke = max(1.35, 1.55 * u)
    pen = QPen(c, stroke, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    if name == "play":
        path = QPainterPath()
        path.moveTo(4.2 * u, 2.7 * u)
        path.lineTo(13.2 * u, 8.0 * u)
        path.lineTo(4.2 * u, 13.3 * u)
        path.closeSubpath()
        p.setBrush(c)
        p.setPen(QPen(c, 0.9 * u, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        return True

    if name == "pause":
        p.setBrush(c)
        p.setPen(Qt.NoPen)
        for left in (4., 9.5):
            p.drawRoundedRect(QRectF(left*u, 2.75*u, 2.5*u, 10.5*u), .55*u, .55*u)
        return True

    if name == "stop":
        p.setBrush(c)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(3.5 * u, 3.5 * u, 9.0 * u, 9.0 * u), 2.0 * u, 2.0 * u)
        return True

    if name == "rec":
        ring = QColor(c)
        ring.setAlpha(115)
        p.setPen(QPen(ring, 1.4 * u))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(8 * u, 8 * u), 6.2 * u, 6.2 * u)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(8 * u, 8 * u), 3.7 * u, 3.7 * u)
        return True

    if name == "home":
        p.drawLine(QPointF(3.2 * u, 3.2 * u), QPointF(3.2 * u, 12.8 * u))
        path = QPainterPath()
        path.moveTo(12.6 * u, 3.2 * u)
        path.lineTo(5.6 * u, 8.0 * u)
        path.lineTo(12.6 * u, 12.8 * u)
        path.closeSubpath()
        p.setBrush(c)
        p.setPen(QPen(c, 0.8 * u, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        return True

    if name == "loop":
        p.drawArc(QRectF(2.5 * u, 3.5 * u, 11 * u, 9 * u), 25 * 16, 155 * 16)
        p.drawArc(QRectF(2.5 * u, 3.5 * u, 11 * u, 9 * u), 205 * 16, 155 * 16)
        p.drawLine(QPointF(11.6 * u, 3.4 * u), QPointF(13.5 * u, 5.2 * u))
        p.drawLine(QPointF(11.6 * u, 6.2 * u), QPointF(13.5 * u, 5.2 * u))
        p.drawLine(QPointF(4.4 * u, 12.6 * u), QPointF(2.5 * u, 10.8 * u))
        p.drawLine(QPointF(4.4 * u, 9.8 * u), QPointF(2.5 * u, 10.8 * u))
        return True

    if name == "click":  # studio metronome
        path = QPainterPath()
        path.moveTo(5.6 * u, 2.4 * u)
        path.lineTo(10.4 * u, 2.4 * u)
        path.lineTo(12.8 * u, 13.4 * u)
        path.lineTo(3.2 * u, 13.4 * u)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(8.0 * u, 11.4 * u), QPointF(11.6 * u, 4.8 * u))
        p.setBrush(c)
        p.drawEllipse(QPointF(10.6 * u, 6.6 * u), 1.2 * u, 1.2 * u)
        return True

    if name == "monitor":  # studio headphones
        p.drawArc(QRectF(2.6 * u, 2.6 * u, 10.8 * u, 10.6 * u), 0, 180 * 16)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(2.2 * u, 8.2 * u, 2.7 * u, 5.0 * u), 1.2 * u, 1.2 * u)
        p.drawRoundedRect(QRectF(11.1 * u, 8.2 * u, 2.7 * u, 5.0 * u), 1.2 * u, 1.2 * u)
        return True

    if name == "prompter":
        p.drawRoundedRect(QRectF(2.0 * u, 3.0 * u, 12.0 * u, 10.0 * u), 2.0 * u, 2.0 * u)
        p.drawLine(QPointF(4.5 * u, 6.2 * u), QPointF(11.5 * u, 6.2 * u))
        p.drawLine(QPointF(4.5 * u, 8.8 * u), QPointF(10.2 * u, 8.8 * u))
        p.drawLine(QPointF(4.5 * u, 11.0 * u), QPointF(8.2 * u, 11.0 * u))
        return True

    if name == "spark":  # 4-point star + glint
        star = QPainterPath()
        star.moveTo(7.4 * u, 1.8 * u)
        star.quadTo(7.8 * u, 7.2 * u, 13.2 * u, 7.8 * u)
        star.quadTo(7.8 * u, 8.4 * u, 7.4 * u, 13.8 * u)
        star.quadTo(7.0 * u, 8.4 * u, 1.6 * u, 7.8 * u)
        star.quadTo(7.0 * u, 7.2 * u, 7.4 * u, 1.8 * u)
        p.setBrush(c)
        p.setPen(Qt.NoPen)
        p.drawPath(star)
        p.drawEllipse(QPointF(12.6 * u, 3.4 * u), 1.15 * u, 1.15 * u)
        return True

    if name == "beats":  # beamed eighth notes
        p.drawLine(QPointF(6.2 * u, 11.5 * u), QPointF(6.2 * u, 3.8 * u))
        p.drawLine(QPointF(12.4 * u, 10.3 * u), QPointF(12.4 * u, 2.6 * u))
        p.drawLine(QPointF(6.2 * u, 3.8 * u), QPointF(12.4 * u, 2.6 * u))
        p.drawLine(QPointF(6.2 * u, 6.0 * u), QPointF(12.4 * u, 4.8 * u))
        p.setBrush(c)
        p.drawEllipse(QPointF(4.6 * u, 11.8 * u), 1.9 * u, 1.5 * u)
        p.drawEllipse(QPointF(10.8 * u, 10.6 * u), 1.9 * u, 1.5 * u)
        return True

    if name == "lyrics":
        p.drawRoundedRect(QRectF(2.8 * u, 2.2 * u, 9.2 * u, 11.6 * u), 1.6 * u, 1.6 * u)
        p.drawLine(QPointF(5.0 * u, 5.4 * u), QPointF(9.8 * u, 5.4 * u))
        p.drawLine(QPointF(5.0 * u, 8.0 * u), QPointF(9.8 * u, 8.0 * u))
        p.drawLine(QPointF(5.0 * u, 10.6 * u), QPointF(8.0 * u, 10.6 * u))
        p.drawLine(QPointF(10.5 * u, 12.6 * u), QPointF(13.8 * u, 9.3 * u))
        return True

    if name == "adlibs":  # speech bubble + wave
        p.drawRoundedRect(QRectF(2.2 * u, 2.6 * u, 11.6 * u, 8.2 * u), 2.8 * u, 2.8 * u)
        p.drawLine(QPointF(5.2 * u, 10.8 * u), QPointF(4.2 * u, 13.6 * u))
        p.drawLine(QPointF(7.6 * u, 10.8 * u), QPointF(4.2 * u, 13.6 * u))
        p.drawLine(QPointF(5.4 * u, 6.7 * u), QPointF(5.4 * u, 6.7 * u))
        p.drawLine(QPointF(8.0 * u, 5.4 * u), QPointF(8.0 * u, 8.0 * u))
        p.drawLine(QPointF(10.6 * u, 6.1 * u), QPointF(10.6 * u, 7.3 * u))
        return True

    if name == "coach":  # studio star badge
        pts = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            rad = 6.2 * u if i % 2 == 0 else 2.8 * u
            pts.append(QPointF(8 * u + rad * math.cos(ang), 8 * u + rad * math.sin(ang)))
        path = QPainterPath(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        path.closeSubpath()
        p.setBrush(c)
        p.setPen(QPen(c, 0.8 * u, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        return True

    if name == "fx":  # 3 mixing sliders
        for x, knob_y in ((4.0, 5.2), (8.0, 10.4), (12.0, 6.8)):
            p.drawLine(QPointF(x * u, 2.6 * u), QPointF(x * u, 13.4 * u))
            p.setBrush(c)
            p.drawEllipse(QPointF(x * u, knob_y * u), 1.6 * u, 1.6 * u)
            p.setBrush(Qt.NoBrush)
        return True

    if name == "analyzer":  # equalizer bars
        for x, h in ((3.0, 6.0), (6.3, 11.0), (9.6, 8.0), (12.9, 12.2)):
            p.drawLine(QPointF(x * u, 13.4 * u), QPointF(x * u, (13.4 - h) * u))
        return True

    if name == "pitch":  # smooth pitch curve + node
        path = QPainterPath()
        path.moveTo(2.4 * u, 10.6 * u)
        path.cubicTo(5.5 * u, 10.6 * u, 6.0 * u, 4.4 * u, 9.2 * u, 4.4 * u)
        path.cubicTo(11.6 * u, 4.4 * u, 12.0 * u, 8.2 * u, 13.8 * u, 8.2 * u)
        p.drawPath(path)
        p.setBrush(c)
        p.drawEllipse(QPointF(9.2 * u, 4.4 * u), 1.5 * u, 1.5 * u)
        return True

    if name == "spectral":
        for y in (4.2, 8.0, 11.8):
            p.drawLine(QPointF(2.4 * u, y * u), QPointF(13.6 * u, y * u))
        p.setBrush(c)
        p.drawRoundedRect(QRectF(5.4 * u, 5.6 * u, 5.2 * u, 4.8 * u), 1.2 * u, 1.2 * u)
        return True

    if name == "breaths":
        for y, end_x in ((5.0, 12.4), (8.2, 13.6), (11.4, 10.8)):
            path = QPainterPath()
            path.moveTo(2.4 * u, y * u)
            path.quadTo(6.5 * u, (y - 1.6) * u, end_x * u, y * u)
            p.drawPath(path)
        return True

    if name == "markers":
        p.drawLine(QPointF(4.4 * u, 2.6 * u), QPointF(4.4 * u, 13.6 * u))
        flag = QPainterPath()
        flag.moveTo(4.4 * u, 2.8 * u)
        flag.lineTo(12.6 * u, 5.4 * u)
        flag.lineTo(4.4 * u, 8.4 * u)
        flag.closeSubpath()
        p.setBrush(c)
        p.drawPath(flag)
        return True

    if name == "mic":
        p.drawRoundedRect(QRectF(5.8 * u, 2.2 * u, 4.4 * u, 6.8 * u), 2.2 * u, 2.2 * u)
        p.drawArc(QRectF(3.8 * u, 4.6 * u, 8.4 * u, 6.4 * u), 180 * 16, 180 * 16)
        p.drawLine(QPointF(8.0 * u, 11.0 * u), QPointF(8.0 * u, 13.6 * u))
        p.drawLine(QPointF(5.4 * u, 13.6 * u), QPointF(10.6 * u, 13.6 * u))
        return True

    if name == "save":
        p.drawRoundedRect(QRectF(2.6 * u, 2.6 * u, 10.8 * u, 10.8 * u), 1.8 * u, 1.8 * u)
        p.drawRect(QRectF(5.2 * u, 2.6 * u, 5.2 * u, 3.6 * u))
        p.drawRect(QRectF(5.0 * u, 8.8 * u, 6.0 * u, 4.6 * u))
        return True

    if name == "export":
        p.drawLine(QPointF(8.0 * u, 10.6 * u), QPointF(8.0 * u, 2.8 * u))
        p.drawLine(QPointF(5.0 * u, 5.6 * u), QPointF(8.0 * u, 2.8 * u))
        p.drawLine(QPointF(11.0 * u, 5.6 * u), QPointF(8.0 * u, 2.8 * u))
        p.drawLine(QPointF(3.0 * u, 9.4 * u), QPointF(3.0 * u, 13.0 * u))
        p.drawLine(QPointF(3.0 * u, 13.0 * u), QPointF(13.0 * u, 13.0 * u))
        p.drawLine(QPointF(13.0 * u, 13.0 * u), QPointF(13.0 * u, 9.4 * u))
        return True

    if name == "search":
        p.drawEllipse(QPointF(6.8 * u, 6.8 * u), 4.2 * u, 4.2 * u)
        p.drawLine(QPointF(10.0 * u, 10.0 * u), QPointF(13.4 * u, 13.4 * u))
        return True

    if name == "settings":
        p.drawEllipse(QPointF(8 * u, 8 * u), 2.6 * u, 2.6 * u)
        for i in range(8):
            ang = math.radians(i * 45)
            p.drawLine(QPointF(8 * u + 4.3 * u * math.cos(ang), 8 * u + 4.3 * u * math.sin(ang)),
                       QPointF(8 * u + 6.0 * u * math.cos(ang), 8 * u + 6.0 * u * math.sin(ang)))
        return True

    if name == "theme":  # faceted diamond / prism palette
        path = QPainterPath()
        path.moveTo(8.0 * u, 2.0 * u)
        path.lineTo(13.8 * u, 8.0 * u)
        path.lineTo(8.0 * u, 14.0 * u)
        path.lineTo(2.2 * u, 8.0 * u)
        path.closeSubpath()
        p.drawPath(path)
        half = QPainterPath()
        half.moveTo(8.0 * u, 2.0 * u)
        half.lineTo(13.8 * u, 8.0 * u)
        half.lineTo(8.0 * u, 14.0 * u)
        half.closeSubpath()
        fill = QColor(c)
        fill.setAlpha(150)
        p.setBrush(fill)
        p.setPen(Qt.NoPen)
        p.drawPath(half)
        return True

    if name == "new":
        p.drawLine(QPointF(8.0 * u, 3.0 * u), QPointF(8.0 * u, 13.0 * u))
        p.drawLine(QPointF(3.0 * u, 8.0 * u), QPointF(13.0 * u, 8.0 * u))
        return True

    if name == "open":
        path = QPainterPath()
        path.moveTo(2.2 * u, 4.2 * u)
        path.lineTo(6.4 * u, 4.2 * u)
        path.lineTo(7.8 * u, 5.6 * u)
        path.lineTo(13.8 * u, 5.6 * u)
        path.lineTo(13.8 * u, 12.6 * u)
        path.lineTo(2.2 * u, 12.6 * u)
        path.closeSubpath()
        p.drawPath(path)
        return True

    if name == "projects":
        for rx, ry in ((2.6, 2.6), (8.8, 2.6), (2.6, 8.8), (8.8, 8.8)):
            p.drawRoundedRect(QRectF(rx * u, ry * u, 4.6 * u, 4.6 * u), 1.1 * u, 1.1 * u)
        return True

    if name == "collapse":
        p.drawLine(QPointF(10.2 * u, 3.6 * u), QPointF(5.6 * u, 8.0 * u))
        p.drawLine(QPointF(5.6 * u, 8.0 * u), QPointF(10.2 * u, 12.4 * u))
        return True

    if name == "expand":
        p.drawLine(QPointF(5.8 * u, 3.6 * u), QPointF(10.4 * u, 8.0 * u))
        p.drawLine(QPointF(10.4 * u, 8.0 * u), QPointF(5.8 * u, 12.4 * u))
        return True

    if name == "close":
        p.drawLine(QPointF(4.0 * u, 4.0 * u), QPointF(12.0 * u, 12.0 * u))
        p.drawLine(QPointF(12.0 * u, 4.0 * u), QPointF(4.0 * u, 12.0 * u))
        return True

    if name == "info":
        p.drawEllipse(QPointF(8 * u, 8 * u), 5.6 * u, 5.6 * u)
        p.drawLine(QPointF(8 * u, 7.2 * u), QPointF(8 * u, 11.2 * u))
        p.setBrush(c)
        p.drawEllipse(QPointF(8 * u, 4.9 * u), 0.7 * u, 0.7 * u)
        return True

    return False


G_TEXT = {
    "home": "⌂", "play": "▶︎", "stop": "■", "rec": "●", "loop": "↻", "click": "♩",
    "monitor": "◉", "prompter": "☰", "spark": "✦", "export": "↥", "new": "+",
    "open": "▤", "projects": "▦", "save": "⤓", "lyrics": "✎", "beats": "♫",
    "adlibs": "❝", "coach": "★", "breaths": "≋", "pitch": "♯", "spectral": "▥",
    "markers": "⚑", "fx": "ƒ", "analyzer": "∿", "collapse": "‹", "expand": "›",
    "search": "⌕", "mic": "◎", "close": "✕", "info": "ⓘ", "settings": "⚙︎", "theme": "◈",
}
G = dict(G_TEXT)   # canonical icon name catalog (kept for compatibility with callers & tests)


def glyph_icon(name: str, color: str | None = None, px: int = 16, active_color: str | None = None) -> QIcon:
    """Return a crisp retina vector QIcon for any studio action name."""
    col = color or theme.TEXT
    act_col = active_color or col
    key = (name, col, act_col, px, theme.current_theme())
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached

    ic = QIcon()
    for c, mode in ((col, QIcon.Normal), (act_col, QIcon.Active), (theme.DIM, QIcon.Disabled)):
        for scale in (1, 2):
            pm = QPixmap(px * scale, px * scale)
            pm.fill(Qt.transparent)
            pm.setDevicePixelRatio(scale)
            p = QPainter(pm)
            if not _draw_vector_icon(p, name, c, px):
                ch = G_TEXT.get(name, "")
                if ch:
                    p.setRenderHint(QPainter.TextAntialiasing)
                    f = QFont()
                    f.setPixelSize(int(px * 0.9))
                    p.setFont(f)
                    p.setPen(QColor(c))
                    p.drawText(QRectF(0, 0, px, px), Qt.AlignCenter, ch)
            p.end()
            ic.addPixmap(pm, mode, QIcon.Off)
            if mode == QIcon.Normal:
                ic.addPixmap(pm, QIcon.Normal, QIcon.On)
    _ICON_CACHE[key] = ic
    return ic


def media_icon(kind):
    """The same original record, disc and cassette art as the phone library."""
    return QIcon(f"{theme.BOOTH}/{kind}.png")


def draw_record(painter, record, bounds, phase):
    painter.save()
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.translate(bounds.center())
    painter.rotate(360 * phase)
    painter.translate(-bounds.center())
    painter.drawPixmap(bounds, record, QRectF(record.rect()))
    painter.restore()


@lru_cache(maxsize=1)
def _haze():
    return QPixmap(f"{theme.BOOTH}/haze.webp")


def draw_haze(painter, bounds, seconds, strength):
    """Draw one compact frame of the same simulated fog used on the phone."""
    sheet = _haze()
    if sheet.isNull():
        return False
    row, col = divmod(int(12*seconds) % 72, 9)
    painter.save()
    painter.setCompositionMode(QPainter.CompositionMode_Screen)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.setOpacity(strength)
    painter.drawPixmap(bounds, sheet, QRectF(256*col+.5, 132*row+.5, 255., 131.))
    painter.restore()
    return True


# ---------------------------------------------------------------- window backdrop
class Backdrop:
    """Theme-aware window backdrop cached per size + theme:
      * booth      — two studio lights, slow drifting wisps behind the transport
      * glass      — deep midnight canvas + soft luminous aurora studio orbs + subtle frosted grain
      * simplistic — pure flat matte charcoal with zero visual noise
      * detailed   — brushed gunmetal hardware vignette + fine rack texture & subtle top specular rule
    """

    _grain = None

    def __init__(self):
        self._pm = None
        self._key = None
        self._smoke = None
        self._seconds = 0.
        self.translucent = False

    def invalidate(self):
        self._key = None
        self._pm = None
        self._smoke = None

    @staticmethod
    def smoke_area(widget):
        # The band ends above the tracks. Never repaint the entire timeline,
        # analyzer or mixer just to move a wisp of smoke.
        return QRect(0, 0, widget.width(), min(widget.height(), 174))

    def drift(self, widget, delta):
        if theme.current_theme() == "booth" and not reduced_motion():
            self._seconds += min(.2, delta)
            widget.update(self.smoke_area(widget))

    def _mist(self, painter, widget):
        if not self._smoke or self._smoke.isNull():
            return
        region = self.smoke_area(widget)
        painter.save()
        painter.setClipRect(region, Qt.IntersectClip)
        w, h = region.width(), region.height()
        s = self._seconds
        if draw_haze(painter, QRectF(-.08*w, -.35*h, 1.16*w, 1.35*h), .64*s, .21):
            painter.restore()
            return
        for sign, alpha, speed in ((1, .43, .23), (-1, .22, .31)):
            dx = w * (.13 * math.sin(speed * s) * sign - .16)
            dy = -h * (.02 + .28 * (1 + math.sin(speed*s*.79 + sign)))
            painter.setOpacity(alpha)
            painter.drawPixmap(QRectF(dx, dy, w*1.32, h-dy), self._smoke, QRectF(self._smoke.rect()))
        painter.restore()

    @classmethod
    def grain_tile(cls):
        if cls._grain is None:
            import numpy as np
            from PySide6.QtGui import QImage
            n = 128
            rng = np.random.default_rng(7)
            v = rng.integers(0, 256, (n, n), dtype=np.uint8)
            a = (rng.random((n, n)) < 0.5).astype(np.uint8) * 7
            rgba = np.dstack([v, v, v, a]).copy()
            img = QImage(rgba.data, n, n, 4 * n, QImage.Format_RGBA8888).copy()
            cls._grain = QPixmap.fromImage(img)
        return cls._grain

    def paint(self, widget: QWidget, painter: QPainter):
        dpr = widget.devicePixelRatioF()
        tname = theme.current_theme()
        key = (widget.width(), widget.height(), dpr, self.translucent, tname)
        if key != self._key:
            self._key = key
            w, h = max(1, widget.width()), max(1, widget.height())
            pm = QPixmap(int(w * dpr), int(h * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing, True)
            bg = QColor(theme.BG)
            bg.setAlpha(155 if (self.translucent and tname == "glass") else 255)
            p.fillRect(0, 0, w, h, bg)

            if tname == "booth":
                room = QPixmap(f"{theme.BOOTH}/room.jpg")
                self._smoke = QPixmap(f"{theme.BOOTH}/mist.png")
                if not room.isNull():
                    p.setRenderHint(QPainter.SmoothPixmapTransform)
                    p.setOpacity(.38)
                    p.drawPixmap(QRectF(0, 0, w, h), room, QRectF(room.rect()))
                    p.setOpacity(1.)
                for x, col in ((0, (233, 24, 52)), (w, (17, 95, 255))):
                    lamp = QRadialGradient(QPointF(x, h * .23), w * .6)
                    lamp.setColorAt(0., QColor(*col, 64))
                    lamp.setColorAt(1., QColor(*col, 0))
                    p.fillRect(0, 0, w, h, lamp)
            elif tname == "glass":
                # Ambient luminous aurora studio orbs behind frosted cards
                for cx, cy, rad, col_rgba in (
                    (w * 0.14, h * 0.12, max(w, h) * 0.42, (94, 242, 214, 34)),
                    (w * 0.86, h * 0.18, max(w, h) * 0.46, (125, 166, 255, 42)),
                    (w * 0.52, h * 0.92, max(w, h) * 0.45, (164, 118, 255, 28)),
                ):
                    rg = QRadialGradient(QPointF(cx, cy), rad)
                    rg.setColorAt(0.0, QColor(*col_rgba))
                    rg.setColorAt(1.0, QColor(col_rgba[0], col_rgba[1], col_rgba[2], 0))
                    p.fillRect(0, 0, w, h, rg)
                p.drawTiledPixmap(0, 0, w, h, self.grain_tile())
            elif tname == "detailed":
                # Brushed studio console vignette + subtle warm overhead lamp glow
                lg = QLinearGradient(0, 0, 0, h)
                lg.setColorAt(0.0, QColor(42, 37, 32, 95))
                lg.setColorAt(0.25, QColor(20, 18, 16, 0))
                lg.setColorAt(1.0, QColor(5, 4, 4, 145))
                p.fillRect(0, 0, w, h, lg)
                lamp = QRadialGradient(QPointF(w * 0.5, 0), w * 0.65)
                lamp.setColorAt(0.0, QColor(244, 185, 66, 26))
                lamp.setColorAt(1.0, QColor(244, 185, 66, 0))
                p.fillRect(0, 0, w, h, lamp)
                # Subtle horizontal brushed metal micro-lines
                p.setPen(QPen(QColor(255, 245, 230, 6), 1))
                for y in range(0, h, 4):
                    p.drawLine(0, y, w, y)
                p.drawTiledPixmap(0, 0, w, h, self.grain_tile())
            # simplistic: stays ultra-clean flat matte BG

            p.end()
            self._pm = pm
        painter.drawPixmap(0, 0, self._pm)
        if tname == "booth":
            self._mist(painter, widget)


def windows_build() -> int:
    try:
        return sys.getwindowsversion().build if sys.platform == "win32" else 0
    except Exception:
        return 0


def mica_supported() -> bool:
    return windows_build() >= 22621 and QGuiApplication.platformName() == "windows"


def prepare_translucency(win: QWidget, want_mica: bool) -> bool:
    if want_mica and mica_supported():
        win.setAttribute(Qt.WA_TranslucentBackground, True)
        return True
    return False


def apply_window_effects(win: QWidget, mica: bool) -> str:
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        return "painted"
    try:
        import ctypes
        from ctypes import wintypes
        hwnd = wintypes.HWND(int(win.winId()))
        dwm = ctypes.windll.dwmapi

        def setattr_(attr, value):
            v = ctypes.c_int(value)
            return dwm.DwmSetWindowAttribute(hwnd, ctypes.c_uint(attr), ctypes.byref(v), ctypes.sizeof(v))

        build = windows_build()
        if setattr_(20, 1) != 0:
            setattr_(19, 1)
        if mica and build >= 22621:
            class MARGINS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]
            dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(-1, -1, -1, -1)))
            if setattr_(38, 2) == 0:
                return "mica"
        if build >= 22000:
            col = QColor(theme.BG)
            setattr_(35, col.red() | (col.green() << 8) | (col.blue() << 16))
        return "dark"
    except Exception:
        return "painted"


# ---------------------------------------------------------------- hover glow & tactile click ripple
class HoverGlow(QObject):
    """Theme-aware soft coloured glow that blooms smoothly under the mouse."""

    def __init__(self, widget: QWidget, color: str | None = None, radius: float = 18.0):
        super().__init__(widget)
        self.w = widget
        self._explicit_color = color
        self.radius = radius
        self.fx = QGraphicsDropShadowEffect(widget)
        self._apply_color()
        self.fx.setOffset(0, 0)
        self.fx.setBlurRadius(0)
        self.fx.setEnabled(False)
        widget.setGraphicsEffect(self.fx)
        self.anim = QVariantAnimation(self)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.valueChanged.connect(self._set)
        self.anim.finished.connect(self._done)
        widget.installEventFilter(self)

    def _apply_color(self):
        spec = theme.theme_spec()
        col = QColor(self._explicit_color or spec.get("SHADOW_COLOR", theme.BLUE))
        strength = float(spec.get("GLOW_STRENGTH", 0.8))
        col.setAlpha(int(175 * max(0.0, min(1.0, strength))))
        self.fx.setColor(col)

    def _set(self, v):
        self.fx.setBlurRadius(float(v))

    def _done(self):
        if self.fx.blurRadius() < 0.5:
            self.fx.setEnabled(False)

    def _go(self, end, ms):
        self.anim.stop()
        strength = float(theme.theme_spec().get("GLOW_STRENGTH", 0.8))
        if strength <= 0.05:
            self.fx.setBlurRadius(0.0)
            self.fx.setEnabled(False)
            return
        self._apply_color()
        self.fx.setEnabled(True)
        target = float(end) * strength
        d = dur(ms)
        if d == 0:
            self._set(target)
            self._done()
            return
        self.anim.setDuration(d)
        self.anim.setStartValue(self.fx.blurRadius())
        self.anim.setEndValue(target)
        self.anim.start()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Enter and obj.isEnabled():
            self._go(self.radius, 150)
        elif t in (QEvent.Leave, QEvent.Hide):
            self._go(0.0, 210)
        elif t == QEvent.MouseButtonPress:
            self._go(self.radius * 1.45, 110)
        elif t == QEvent.MouseButtonRelease:
            self._go(self.radius, 170)
        return False


class ButtonRipple(QWidget):
    """Lightweight transparent overlay that paints a smooth hover sheen & click ripple on a button."""

    def __init__(self, button: QWidget):
        super().__init__(button)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self._btn = button
        self._hover = 0.0
        self._ripple = 0.0
        self._origin = QPointF(0, 0)
        self._h_anim = QVariantAnimation(self)
        self._h_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._h_anim.valueChanged.connect(self._set_hover)
        self._r_anim = QVariantAnimation(self)
        self._r_anim.setEasingCurve(QEasingCurve.OutQuad)
        self._r_anim.valueChanged.connect(self._set_ripple)
        self._r_anim.finished.connect(self._end_ripple)
        self.setGeometry(button.rect())
        button.installEventFilter(self)
        self.hide()

    def _set_hover(self, v):
        self._hover = float(v)
        if self._hover > 0.01 or self._ripple > 0.01:
            self.show()
            self.update()
        else:
            self.hide()

    def _set_ripple(self, v):
        self._ripple = float(v)
        self.show()
        self.update()

    def _end_ripple(self):
        self._ripple = 0.0
        if self._hover <= 0.01:
            self.hide()
        else:
            self.update()

    def _anim_hover(self, end: float, ms: int):
        self._h_anim.stop()
        d = dur(ms)
        if d == 0:
            self._set_hover(end)
            return
        self._h_anim.setDuration(d)
        self._h_anim.setStartValue(self._hover)
        self._h_anim.setEndValue(end)
        self._h_anim.start()

    def _trigger_ripple(self, pos: QPointF):
        d = dur(320)
        if d == 0:
            return
        self._origin = pos
        self._r_anim.stop()
        self._r_anim.setDuration(d)
        self._r_anim.setStartValue(0.01)
        self._r_anim.setEndValue(1.0)
        self._r_anim.start()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Resize:
            self.setGeometry(self._btn.rect())
        elif t == QEvent.Enter and self._btn.isEnabled():
            self.setGeometry(self._btn.rect())
            self.raise_()
            self._anim_hover(1.0, 150)
        elif t in (QEvent.Leave, QEvent.Hide):
            self._anim_hover(0.0, 200)
        elif t == QEvent.MouseButtonPress and self._btn.isEnabled():
            self.setGeometry(self._btn.rect())
            self.raise_()
            pt = ev.position() if hasattr(ev, "position") else QPointF(self.width() / 2, self.height() / 2)
            self._trigger_ripple(pt)
        return False

    def paintEvent(self, ev):
        if self._hover <= 0.01 and self._ripple <= 0.01:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = float(theme.theme_spec().get("BTN_RAD", 8))
        clip = QPainterPath()
        clip.addRoundedRect(r, rad, rad)
        p.setClipPath(clip)

        # Hover specular sheen across the top half
        if self._hover > 0.01:
            tname = theme.current_theme()
            alpha = int((34 if tname == "glass" else (24 if tname == "detailed" else 14)) * self._hover)
            sheen = QLinearGradient(0, 0, 0, r.height() * 0.65)
            sheen.setColorAt(0.0, QColor(255, 255, 255, alpha))
            sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.fillRect(r, sheen)

        # Tactile click ripple expanding from click point
        if self._ripple > 0.01:
            max_r = math.hypot(r.width(), r.height()) * 0.95
            cur_r = max_r * self._ripple
            col = QColor(theme.LIME if self._btn.objectName() != "primary" else "#ffffff")
            col.setAlpha(int(105 * (1.0 - self._ripple)))
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawEllipse(self._origin, cur_r, cur_r)
        p.end()


def glow(widget: QWidget, color: str | None = None, radius: float = 18.0):
    """Attach a smooth theme-aware hover glow + click ripple to an interactive widget."""
    if widget is None:
        return None
    if getattr(widget, "_sib_glow", None) is None:
        widget._sib_glow = HoverGlow(widget, color=color, radius=radius)
    if isinstance(widget, (QPushButton, QToolButton)) and getattr(widget, "_sib_ripple", None) is None:
        widget._sib_ripple = ButtonRipple(widget)
    return widget._sib_glow


class _FirstTouch(QObject):
    """One observer for all buttons. Only build animation objects on first use."""

    def eventFilter(self, obj, ev):
        if ev.type() not in (QEvent.Enter, QEvent.MouseButtonPress) or not obj.isEnabled():
            return False
        if not dur(150):
            return False
        obj.removeEventFilter(self)
        if getattr(obj, "_sib_ripple", None) is None:
            obj._sib_ripple = ButtonRipple(obj)
            # The new filter will receive future events. Don't miss the one
            # that actually created it, including a first touch-screen press.
            obj._sib_ripple.eventFilter(obj, ev)
        return False


def polish_buttons(root: QWidget):
    """Attach smooth hover sheen + click ripple animations to buttons inside `root` (idempotent)."""
    buttons = list(root.findChildren(QPushButton)) + list(root.findChildren(QToolButton))
    if isinstance(root, (QPushButton, QToolButton)):
        buttons.append(root)
    app = QGuiApplication.instance()
    if getattr(app, "_sib_first_touch", None) is None:
        app._sib_first_touch = _FirstTouch(app)
    for b in buttons:
        if b.objectName() in ("tiny", "quietButton", "navCollapse"):
            continue
        if getattr(b, "_sib_ripple", None) is None:
            # Reinstalling an existing Qt filter does not duplicate it.
            b.installEventFilter(app._sib_first_touch)
        if b.objectName() == "primary" and getattr(b, "_sib_glow", None) is None:
            b._sib_glow = HoverGlow(b, color=None, radius=18.0)


# ---------------------------------------------------------------- fades
def fade_in(widget: QWidget, ms: int = 180, slide: int = 0, done=None):
    d = dur(ms)
    widget.show()
    # A hidden parent cannot present this animation. In particular,
    # creating a translucent welcome card during window construction
    # must not leave a running target after that window is closed.
    if d == 0 or not widget.isVisible():
        if isinstance(widget.graphicsEffect(), QGraphicsOpacityEffect):
            widget.setGraphicsEffect(None)
        if done:
            done()
        return None
    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(0.0)
    widget.setGraphicsEffect(eff)
    a = QPropertyAnimation(eff, b"opacity", widget)
    a.setDuration(d)
    a.setStartValue(0.0)
    a.setEndValue(1.0)
    a.setEasingCurve(QEasingCurve.OutCubic)
    if slide:
        end = widget.pos()
        m = QPropertyAnimation(widget, b"pos", widget)
        m.setDuration(d)
        m.setStartValue(end + QPoint(0, slide))
        m.setEndValue(end)
        m.setEasingCurve(QEasingCurve.OutCubic)
        m.start(QAbstractAnimation.DeleteWhenStopped)
        widget._glass_slide = m

    def fin():
        if widget.graphicsEffect() is eff:
            widget.setGraphicsEffect(None)
        if done:
            done()
    a.finished.connect(fin)
    a.start(QAbstractAnimation.DeleteWhenStopped)
    return a


def stop_slide(widget: QWidget):
    a = getattr(widget, "_glass_slide", None)
    widget._glass_slide = None
    if a is not None:
        try:
            a.stop()
        except RuntimeError:
            pass


def fade_out(widget: QWidget, ms: int = 160, done=None):
    d = dur(ms)
    if d == 0 or not widget.isVisible():
        widget.hide()
        if done:
            done()
        return None
    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(1.0)
    widget.setGraphicsEffect(eff)
    a = QPropertyAnimation(eff, b"opacity", widget)
    a.setDuration(d)
    a.setStartValue(1.0)
    a.setEndValue(0.0)
    a.setEasingCurve(QEasingCurve.InCubic)

    def fin():
        if widget.graphicsEffect() is eff:
            widget.hide()
            widget.setGraphicsEffect(None)
            if done:
                done()
    a.finished.connect(fin)
    a.start(QAbstractAnimation.DeleteWhenStopped)
    return a


# ---------------------------------------------------------------- numbers, reveals, busy
def count_up(label: QLabel, end: float, fmt=lambda v: f"{v:.0f}", ms: int = 650, start: float = 0.0):
    old = getattr(label, "_glass_count", None)
    if old is not None:
        try:
            old.stop()
        except RuntimeError:
            pass
    d = dur(ms)
    if d == 0 or not label.isVisible():
        label.setText(fmt(end))
        return None
    a = QVariantAnimation(label)
    a.setDuration(d)
    a.setStartValue(float(start))
    a.setEndValue(float(end))
    a.setEasingCurve(QEasingCurve.OutCubic)
    a.valueChanged.connect(lambda v: label.setText(fmt(float(v))))
    a.finished.connect(lambda: label.setText(fmt(end)))
    label._glass_count = a
    label.setText(fmt(start))
    a.start(QAbstractAnimation.DeleteWhenStopped)
    return a


def animate_value(widget, end: int, ms: int = 450):
    d = dur(ms)
    if d == 0 or not widget.isVisible():
        widget.setValue(int(end))
        return None
    a = QVariantAnimation(widget)
    a.setDuration(d)
    a.setStartValue(int(widget.value()))
    a.setEndValue(int(end))
    a.setEasingCurve(QEasingCurve.OutCubic)
    a.valueChanged.connect(lambda v: widget.setValue(int(v)))
    a.start(QAbstractAnimation.DeleteWhenStopped)
    return a


def hide_until_reveal(w: QWidget):
    eff = w.graphicsEffect()
    if not isinstance(eff, QGraphicsOpacityEffect):
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
    eff.setOpacity(0.0)
    return eff


def stagger_in(widgets, step_ms: int = 55, ms: int = 220, slide: int = 0):
    groups = [list(g) if isinstance(g, (list, tuple)) else [g] for g in widgets]
    groups = [[w for w in g if w is not None] for g in groups]
    if dur(ms) == 0:
        for g in groups:
            for w in g:
                w.show()
        return
    for i, g in enumerate(groups):
        for w in g:
            eff = w.graphicsEffect()
            if eff is not None and not isinstance(eff, QGraphicsOpacityEffect):
                w.show()
                continue
            if eff is None:
                eff = hide_until_reveal(w)
            eff.setOpacity(0.0)
            w.show()

            def go(w=w, eff=eff):
                try:
                    if w.graphicsEffect() is eff:
                        fade_in(w, ms, slide=slide)
                except RuntimeError:
                    pass
            QTimer.singleShot(i * step_ms, w, go)


def flash(widget: QWidget, color: str | None = None, radius: float = 26.0, ms: int = 520):
    d = dur(ms)
    if d == 0 or not widget.isVisible() or widget.graphicsEffect() is not None:
        return None
    eff = QGraphicsDropShadowEffect(widget)
    eff.setOffset(0, 0)
    eff.setColor(QColor(color or theme.TEAL))
    eff.setBlurRadius(0)
    widget.setGraphicsEffect(eff)
    a = QVariantAnimation(widget)
    a.setDuration(d)
    a.setKeyValueAt(0.0, 0.0)
    a.setKeyValueAt(0.35, float(radius))
    a.setKeyValueAt(1.0, 0.0)
    a.valueChanged.connect(lambda v: eff.setBlurRadius(float(v)))

    def fin():
        if widget.graphicsEffect() is eff:
            widget.setGraphicsEffect(None)
    a.finished.connect(fin)
    a.start(QAbstractAnimation.DeleteWhenStopped)
    return a


class BusySweep(QObject):
    """A luminous light band sweeping smoothly across a primary button while it works."""

    def __init__(self, button, base: str | None = None, light: str = "#ffffff"):
        super().__init__(button)
        self.b = button
        self._explicit_base = base
        self.light = light
        self._sheet = button.styleSheet()
        self._text = button.text()
        self.a = QVariantAnimation(self)
        self.a.setStartValue(-0.3)
        self.a.setEndValue(1.3)
        self.a.setDuration(1200)
        self.a.setLoopCount(-1)
        self.a.valueChanged.connect(self._paint)

    def start(self, text: str | None = None):
        if text:
            self.b.setText(text)
        if dur(1) and not self.a.state() == QAbstractAnimation.Running:
            self.a.start()

    def stop(self):
        self.a.stop()
        self.b.setStyleSheet(self._sheet)
        self.b.setText(self._text)

    def _paint(self, v):
        base = self._explicit_base or theme.LIME
        v = float(v)
        lo, hi = max(0.0, min(1.0, v - 0.18)), max(0.0, min(1.0, v + 0.18))
        mid = max(0.001, min(0.999, v))
        lo, hi = min(lo, mid - 0.0005), max(hi, mid + 0.0005)
        rad = theme.theme_spec().get("BTN_RAD", 9)
        self.b.setStyleSheet(
            f"QPushButton {{ color: {theme.INK}; font-weight: 700; border-radius: {rad}px; border: 1px solid {base};"
            f" background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {base}, stop:{max(0, lo):.4f} {base},"
            f" stop:{mid:.4f} {self.light}, stop:{min(1, hi):.4f} {base}, stop:1 {base}); }}")


# ---------------------------------------------------------------- pulsing REC button
class PulseButton(QToolButton):
    """Checkable button that breathes a luminous red halo while checked (recording)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._phase = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1050)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._tick)
        self.toggled.connect(self._sync)

    def _tick(self, v):
        self._phase = float(v)
        self.update()

    def _sync(self, on):
        if on and not reduced_motion():
            self._anim.start()
        else:
            self._anim.stop()
            self._phase = 0.25
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.isChecked():
            return
        a = 0.5 + 0.5 * math.sin(2 * math.pi * self._phase)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        rad = float(theme.theme_spec().get("BTN_RAD", 8))
        p.setPen(QPen(QColor(255, 140, 155, int(70 + 175 * a)), 2.2))
        p.setBrush(QColor(255, 255, 255, int(34 * a)))
        p.drawRoundedRect(r, rad, rad)
        p.end()


# ---------------------------------------------------------------- toast
class Toast(QFrame):
    """Small floating message near the bottom of the window. Fades in, waits, fades out."""

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.setObjectName("toast")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 9, 16, 9)
        lay.setSpacing(10)
        self.dot = QLabel()
        self.dot.setFixedSize(10, 10)
        lay.addWidget(self.dot)
        self.lbl = QLabel()
        self.lbl.setMaximumWidth(620)
        lay.addWidget(self.lbl)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: fade_out(self, 220))

    @staticmethod
    def kind_of(msg: str) -> str:
        m = msg.lower()
        if "⚠" in msg or "fail" in m or "error" in m or "could not" in m or "couldn't" in m or "clipping" in m:
            return "warn"
        if m.startswith(("saved", "recorded", "export", "imported", "auto-match", "auto-saved", "matched", "loaded",
                         "bounced", "done", "theme:")):
            return "ok"
        return "info"

    def show_message(self, msg: str, kind: str | None = None, ms: int = 2800):
        kind = kind or self.kind_of(msg)
        colors = {"info": theme.BLUE, "ok": theme.TEAL, "warn": theme.RED}
        fm = self.lbl.fontMetrics()
        self.lbl.setText(fm.elidedText(msg, Qt.ElideRight, 600))
        self.dot.setStyleSheet(f"background: {colors.get(kind, theme.BLUE)}; border-radius: 5px;")
        self.adjustSize()
        was = self.isVisible() and self.graphicsEffect() is None
        stop_slide(self)
        self._place()
        self.raise_()
        if not was:
            fade_in(self, 200, slide=10)
        self._timer.start(ms)

    def _place(self):
        host = self.parentWidget()
        cw = host.centralWidget() if hasattr(host, "centralWidget") else None
        area = cw.geometry() if cw is not None else host.rect()
        bottom = area.bottom() - 26
        self.move(max(8, area.x() + (area.width() - self.width()) // 2), bottom - self.height())


# ---------------------------------------------------------------- rounded popup menus
def polish_menus(root: QWidget):
    from PySide6.QtWidgets import QMenu
    for m in root.findChildren(QMenu):
        if not m.testAttribute(Qt.WA_TranslucentBackground):
            m.setAttribute(Qt.WA_TranslucentBackground, True)
            m.setWindowFlag(Qt.FramelessWindowHint, True)
            m.setWindowFlag(Qt.NoDropShadowWindowHint, True)
