"""Red Eyes and Blue Eyes light up the booth as the studio loads.

The logo is one flat image (assets/brand/logo_wide.png), so it is cut into layers at start-up from what
the pixels show: gaps between letters split S | fader | B, the fader's dark slot shows where the knob
sits, red/blue pixels are the corner squares, and the row gap below the letters separates the text.

The two entrances and logo cue share the beat clock in booth_intro. The previous
logo sequence is also the fallback for installations missing the new artwork.
Click or press any key to skip. Reduced motion shows the finished artwork immediately.
Only PySide6 + numpy are imported here, so it can appear before the rest of the app has loaded.
"""
from __future__ import annotations

import os
import time

import numpy as np
from PySide6.QtCore import Qt, QRectF, QPointF, QTimer, QVariantAnimation, QEasingCurve, QSettings
from PySide6.QtGui import (QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPixmap, QRadialGradient)
from PySide6.QtWidgets import QWidget
from .booth_intro import Booth, BEAT, HOLD_MS, ease

BRAND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "brand")
INTRO_MS = HOLD_MS
CARD_W, CARD_H = 896, 526
LOGO_W = 252
BG = QColor("#07080b")
RED, BLUE = QColor("#e8242c"), QColor("#1f74ff")


def _saved_theme() -> str:
    ini = os.environ.get("SIB_SETTINGS_INI")
    s = QSettings(ini, QSettings.IniFormat) if ini else QSettings("SIB", "SIB Studio Mixer")
    v = str(s.value("ui/theme", "booth") or "booth").lower()
    return v if v in ("glass", "simplistic", "detailed", "booth") else "booth"


def _splash_palette():
    t = _saved_theme()
    if t == "booth":
        return BG, RED, BLUE, QColor(211, 223, 255, 62)
    if t == "detailed":
        return QColor("#12110f"), QColor("#f4b942"), QColor("#ff5449"), QColor(244, 185, 66, 75)
    if t == "simplistic":
        return QColor("#111216"), QColor("#e4f27c"), QColor("#7f9cf5"), QColor(255, 255, 255, 28)
    return QColor("#090d1a"), QColor("#5ef2d6"), QColor("#7da6ff"), QColor(145, 195, 255, 78)


def _reduced_motion() -> bool:
    ini = os.environ.get("SIB_SETTINGS_INI")         # same rule as dialogs.settings(), without importing it
    s = QSettings(ini, QSettings.IniFormat) if ini else QSettings("SIB", "SIB Studio Mixer")
    v = s.value("ui/reduce_motion", False)
    return v in (True, "true", "1", 1)


# ---------------------------------------------------------------- easing
def _clip01(x):
    return 0.0 if x <= 0 else 1.0 if x >= 1 else x


def _phase(t, a, b):
    return _clip01((t - a) / float(b - a))


def _out_cubic(x):
    return 1 - (1 - x) ** 3


def _out_back(x, s=1.9):
    x -= 1
    return x * x * ((s + 1) * x + s) + 1


# ---------------------------------------------------------------- cutting the logo into layers
def _np(im: QImage) -> np.ndarray:
    im = im.convertToFormat(QImage.Format_RGB888)
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())
    return a[:, : im.width() * 3].reshape(im.height(), im.width(), 3).astype(np.int16)


def _runs(flags):
    """Start/end index pairs of consecutive True values."""
    out, i, n = [], 0, len(flags)
    while i < n:
        if flags[i]:
            j = i
            while j < n and flags[j]:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def _layer(rgb: np.ndarray, alpha: np.ndarray) -> QImage:
    """RGBA QImage from an RGB array and a 0..1 alpha mask (premultiplied for fast painting)."""
    a = np.clip(alpha, 0, 1)[..., None]
    px = np.concatenate([(rgb * a).astype(np.uint8), (a * 255).astype(np.uint8)], axis=2)
    px = np.ascontiguousarray(px)
    h, w = px.shape[:2]
    return QImage(px.data, w, h, w * 4, QImage.Format_RGBA8888_Premultiplied).copy()


class LogoParts:
    """Splits the flat logo into animatable pieces. Positions are in logo pixels."""

    def __init__(self, img: QImage):
        self.size = (img.width(), img.height())
        rgb = _np(img)
        lum = rgb.mean(axis=2)
        sat = rgb.max(axis=2) - rgb.min(axis=2)
        soft = np.clip((lum - 14) / 46.0, 0, 1)                    # anti-aliased edges stay smooth
        steel = (soft > 0) & (sat < 45)
        red = (rgb[..., 0] > 140) & (rgb[..., 0] - rgb[..., 2] > 80)
        blue = (rgb[..., 2] > 140) & (rgb[..., 2] - rgb[..., 0] > 80)
        h, w = lum.shape

        # letters vs text: the widest empty band of rows
        rows = (steel | red | blue).sum(axis=1) > 0
        ink_rows = _runs(rows)
        mark_rows = max(ink_rows, key=lambda r: r[1] - r[0])           # tallest block = the letters
        below = [r for r in ink_rows if r[0] >= mark_rows[1]]
        text_rows = (below[0][0], below[-1][1]) if below else None
        m0, m1 = mark_rows

        # S | fader | B from column gaps in the steel (the squares are ignored)
        cols = steel[m0:m1].sum(axis=0) > 2
        groups = [g for g in _runs(cols) if g[1] - g[0] > 8]
        if len(groups) < 3:                                            # unexpected logo: animate as a whole
            groups = [(0, w // 3), (w // 3, 2 * w // 3), (2 * w // 3, w)]
        groups = sorted(groups, key=lambda g: g[1] - g[0], reverse=True)[:3]
        groups.sort()
        s_cols, i_cols, b_cols = groups

        def region(c, r=(m0, m1)):
            m = np.zeros_like(steel)
            m[r[0]:r[1], c[0]:c[1]] = True
            return m

        self.layers = {}
        s_m = region(s_cols) & steel
        b_m = region(b_cols) & steel
        i_m = region(i_cols) & steel
        self.layers["S"] = _layer(rgb, soft * s_m)
        self.layers["B"] = _layer(rgb, soft * b_m)

        # the knob: rows of the fader where its dark centre slot is covered
        ix0, ix1 = i_cols
        plate = lum[m0:m1, ix0:ix1]
        pw = plate.shape[1]                                            # the slot is near the middle
        mid = plate[plate.shape[0] // 4: 3 * plate.shape[0] // 4, int(pw * 0.3):int(pw * 0.7)].mean(axis=0)
        slot_col = int(pw * 0.3) + int(np.argmin(mid))
        lit = plate[:, slot_col] > 90
        inner = _runs(~lit)                                            # dark slot runs (above + below knob)
        knob_rows = None
        if len(inner) >= 2:
            inner.sort(key=lambda r: r[1] - r[0], reverse=True)
            a, b = sorted(inner[:2])
            k0, k1 = a[1], b[0]                                        # between the two slot halves
            if 4 < k1 - k0 < plate.shape[0] // 2:
                knob_rows = (m0 + k0 - 3, m0 + k1 + 3)
                self.slot = (m0 + a[0], m0 + b[1])                     # top and bottom of the slot
        plate_rgb = rgb.copy()
        plate_alpha = soft * i_m
        if knob_rows:
            k0, k1 = knob_rows
            kh = k1 - k0
            km = np.zeros_like(steel)
            km[k0:k1, ix0 - 6:ix1 + 6] = True
            self.layers["knob"] = _layer(rgb, soft * km)
            src0 = max(m0, k0 - kh)                                    # patch the plate with the strip above
            patch = plate_rgb[src0:src0 + kh, ix0:ix1].astype(np.float32)
            n = len(patch)
            if n and k0 + n < h:                                       # ramp brightness to hide the seams
                ref_top = rgb[max(0, k0 - 5):k0 - 1, ix0:ix1].astype(np.float32).mean(axis=0)
                ref_bot = rgb[min(h - 1, k1 + 6):min(h, k1 + 12), ix0:ix1].astype(np.float32).mean(axis=0)
                top = np.clip(ref_top - patch[:3].mean(axis=0), -25, 25)
                bot = np.clip(ref_bot - patch[-3:].mean(axis=0), -25, 25)
                ramp = np.linspace(0, 1, n)[:, None, None]
                corr = top[None] * (1 - ramp) + bot[None] * ramp
                slot = patch.mean(axis=2, keepdims=True) < 60          # leave the dark slot dark
                patch = np.where(slot, patch, patch + corr)
            plate_rgb[k0:k0 + n, ix0:ix1] = np.clip(patch, 0, 255).astype(plate_rgb.dtype)
            pa = plate_alpha[src0:src0 + kh, ix0:ix1].copy()
            plate_alpha[k0:k0 + len(pa), ix0:ix1] = pa
            plate_alpha[k0:k1, :ix0] = 0
            plate_alpha[k0:k1, ix1:] = 0
            self.knob_rows = knob_rows
        else:
            self.knob_rows = None
        self.layers["I"] = _layer(plate_rgb, plate_alpha)

        sq = np.clip(sat / 120.0, 0, 1)
        self.layers["red"] = _layer(rgb, sq * red)
        self.layers["blue"] = _layer(rgb, sq * blue)
        self.centres = {}
        for k, m in (("red", red), ("blue", blue)):
            ys, xs = np.nonzero(m)
            self.centres[k] = (float(xs.mean()), float(ys.mean())) if len(xs) else (0.0, 0.0)
        if text_rows:
            tm = np.zeros_like(steel)
            tm[text_rows[0]:text_rows[1], :] = True
            self.layers["text"] = _layer(rgb, soft * tm)
            tx = np.nonzero((soft[text_rows[0]:text_rows[1]] > 0.2).any(axis=0))[0]
            self.text_span = (int(tx.min()), int(tx.max()) + 1) if len(tx) else (0, w)
        else:
            self.text_span = (0, w)
        # sheen mask: steel only
        self.steel_alpha = np.clip(soft * steel, 0, 1)


# ---------------------------------------------------------------- the window
class IntroSplash(QWidget):
    def __init__(self, parent=None, *, replay=False):
        super().__init__(parent, Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self._replay = replay
        self._skipped = self._finishing = False
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("SIB Studio Mixer · Shadows in the Booth")
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Red Eyes and Blue Eyes in the booth. Click or press a key to skip.")
        self.setFocusPolicy(Qt.StrongFocus)
        self._status = "Loading the studio…"
        self._frac = None
        self._anim = 0.0
        self._start = None
        self._reduced = _reduced_motion()
        self.palette_colors = _splash_palette()
        self.scene = Booth(BRAND)
        scr = parent.screen() if parent is not None else QGuiApplication.primaryScreen()
        ratio = 1.
        if scr is not None:
            g = scr.availableGeometry()
            ratio = min(1., g.width()*.94/CARD_W, g.height()*.94/CARD_H)
        self.setFixedSize(round(CARD_W*ratio), round(CARD_H*ratio))
        if scr is not None:
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        img = QImage(os.path.join(BRAND, "logo_wide.png"))
        self.ok = not img.isNull()
        if self.ok:
            self.parts = LogoParts(img)
            self._prepare(img)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        if self._reduced:
            self._anim = float(INTRO_MS)
        self._timer.start(50 if self._reduced else 16)

    # ------------------------------------------------------------ setup
    def _prepare(self, img):
        dpr = max(1.0, self.devicePixelRatioF())
        logo_width = LOGO_W if self.scene.ready else 540
        self.scale = logo_width / img.width()
        self.logo_h = img.height() * self.scale
        self.origin = QPointF((CARD_W - logo_width) / 2, 301 if self.scene.ready else 65)
        px_w = int(round(logo_width * dpr))
        self.pix = {}
        for k, layer in self.parts.layers.items():
            p = QPixmap.fromImage(layer.scaledToWidth(px_w, Qt.SmoothTransformation))
            p.setDevicePixelRatio(dpr)
            self.pix[k] = p
        a = (self.parts.steel_alpha * 255).astype(np.uint8)
        a = np.ascontiguousarray(a)
        m = QImage(a.data, a.shape[1], a.shape[0], a.shape[1], QImage.Format_Alpha8).copy()
        self.sheen_mask = m.scaledToWidth(px_w, Qt.SmoothTransformation)
        self.dpr = dpr

    # ------------------------------------------------------------ public
    def set_status(self, text: str, frac: float | None = None):
        if (text, frac) == (self._status, self._frac):
            return                                   # repaint only when something changed
        self._status = text
        self._frac = frac
        self.update()

    def intro_done(self) -> bool:
        return self._elapsed() >= INTRO_MS

    def skip(self):
        self._skipped = True
        self._anim = max(self._anim, float(INTRO_MS))
        if self._replay:
            self.finish()
            return
        self.update()

    def finish(self, main_window=None):
        """Fade out (main window is already showing underneath), then close."""
        if self._finishing:
            return
        self._finishing = True
        self._timer.stop()
        if self._reduced or self._skipped:
            self.close()
            return
        a = QVariantAnimation(self)
        a.setDuration(320)
        a.setStartValue(1.0)
        a.setEndValue(0.0)
        a.setEasingCurve(QEasingCurve.InCubic)
        a.valueChanged.connect(lambda v: self.setWindowOpacity(float(v)))
        a.finished.connect(self.close)
        a.start()
        self._fade = a
        if main_window is not None:
            main_window.raise_()
            main_window.activateWindow()

    # ------------------------------------------------------------ events
    def mousePressEvent(self, e):
        self.skip()

    def keyPressEvent(self, e):
        self.skip()

    def closeEvent(self, e):
        # During startup app._load_main_window still holds this object and
        # sends it status changes. Defer destruction until finish().
        if not self._finishing and not self._replay:
            self.skip()
            self.hide()
            e.ignore()
            return
        self._timer.stop()
        super().closeEvent(e)

    def _elapsed(self):
        return self._anim

    def _tick(self):
        now = time.perf_counter()
        if self._start is None:
            self._start = now
        elapsed = (now-self._start)*1000.
        if not self._reduced and not self._skipped:
            self._anim = elapsed
        if self._replay and elapsed >= (2200 if self._reduced else INTRO_MS+350):
            self.finish()
            return
        if self._anim >= INTRO_MS and self._timer.interval() < 50:
            self._timer.setInterval(50)
        if not self._reduced and not self._skipped:
            self.update()

    # ------------------------------------------------------------ painting
    def paintEvent(self, e):
        p = QPainter(self)
        p.scale(self.width()/CARD_W, self.height()/CARD_H)
        try:
            self.paint_frame(p, self._elapsed())
        finally:
            p.end()

    def paint_frame(self, p, t):
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        bg_col, col_a, col_b, border_col = self.palette_colors
        card = QPainterPath()
        card.addRoundedRect(QRectF(0.5, 0.5, CARD_W - 1, CARD_H - 1), 22, 22)
        p.fillPath(card, bg_col)
        p.setClipPath(card)
        if self.scene.ready:
            self.scene.paint(p, t, CARD_W, CARD_H, still=self._reduced or self._skipped)
        else:
            for col, cx in ((col_a, 0.30), (col_b, 0.70)):
                g = QRadialGradient(QPointF(CARD_W * cx, CARD_H * 0.45), CARD_W * 0.44)
                g.setColorAt(0, QColor(col.red(), col.green(), col.blue(), 40))
                g.setColorAt(1, QColor(col.red(), col.green(), col.blue(), 0))
                p.fillRect(QRectF(0, 0, CARD_W, CARD_H), g)
        if self.ok:
            if self.scene.ready:
                cue = (t-2*BEAT)*1.29
                p.save()
                p.translate(CARD_W/2, 380)
                rise = .78 + .22*_out_back(ease(t, 2*BEAT, 3.1*BEAT), 1.35)
                p.scale(rise, rise)
                p.translate(-CARD_W/2, -380)
                self._paint_logo(p, cue)
                p.restore()
            else:
                self._paint_logo(p, t)
        else:
            p.setPen(QColor("#e6e9f0"))
            p.setFont(QFont("Segoe UI", 28, QFont.Black))
            p.drawText(QRectF(0, 0, CARD_W, CARD_H - 80), Qt.AlignCenter, "SIB Studio Mixer")
        if self._replay:
            p.setPen(QColor(196, 205, 227, round(239*ease(t, 2770, 3190))))
            font = QFont("Segoe UI", 9, QFont.DemiBold)
            font.setLetterSpacing(QFont.AbsoluteSpacing, 3.)
            p.setFont(font)
            p.drawText(QRectF(0, CARD_H-52, CARD_W, 23), Qt.AlignCenter, "SHADOWS IN THE BOOTH")
        else:
            self._paint_status(p, t)
        p.setClipping(False)
        p.setPen(border_col)
        p.setBrush(Qt.NoBrush)
        p.drawPath(card)

    def _draw(self, p, key, dx=0.0, dy=0.0, opacity=1.0):
        pm = self.pix.get(key)
        if pm is None or opacity <= 0:
            return
        p.setOpacity(opacity)
        p.drawPixmap(QPointF(self.origin.x() + dx, self.origin.y() + dy), pm)
        p.setOpacity(1.0)

    def _paint_logo(self, p, t):
        s = self.scale
        # S and B slide in from the sides
        a = _phase(t, 0, 520)
        self._draw(p, "S", dx=-130 * (1 - _out_cubic(a)), opacity=_out_cubic(a))
        b = _phase(t, 80, 600)
        self._draw(p, "B", dx=130 * (1 - _out_cubic(b)), opacity=_out_cubic(b))
        # the fader plate rises
        c = _phase(t, 250, 700)
        self._draw(p, "I", dy=70 * (1 - _out_cubic(c)), opacity=_out_cubic(c))
        # the knob gets pushed up from the bottom of its slot and settles with a little overshoot
        if "knob" in self.pix:
            k = _phase(t, 600, 1300)
            k0, k1 = self.parts.knob_rows
            travel = (self.parts.slot[1] - k1) * s if hasattr(self.parts, "slot") else 60
            self._draw(p, "knob", dy=travel * (1 - _out_back(k, 1.6)), opacity=_out_cubic(_phase(t, 600, 720)))
        # corner squares pop in
        for key, t0 in (("red", 1150), ("blue", 1300)):
            q = _phase(t, t0, t0 + 300)
            if q <= 0:
                continue
            sc = max(0.0, _out_back(q, 2.4))
            cx, cy = self.parts.centres[key]
            px, py = self.origin.x() + cx * s, self.origin.y() + cy * s
            p.save()
            p.translate(px, py)
            p.scale(sc, sc)
            p.translate(-px, -py)
            self._draw(p, key, opacity=min(1.0, q * 2))
            p.restore()
        # STUDIO MIXER wipes in left to right
        w = _phase(t, 1400, 2000)
        if w > 0 and "text" in self.pix:
            x0, x1 = self.parts.text_span
            edge = self.origin.x() + (x0 + (x1 - x0) * _out_cubic(w)) * s
            p.save()
            p.setClipRect(QRectF(0, 0, edge + 2, CARD_H), Qt.IntersectClip)
            self._draw(p, "text", opacity=_out_cubic(min(1.0, w * 1.6)))
            p.restore()
            if w < 1:                                          # a bright leading edge on the wipe
                g = QLinearGradient(edge - 18, 0, edge + 2, 0)
                g.setColorAt(0, QColor(255, 255, 255, 0))
                g.setColorAt(1, QColor(255, 255, 255, 90))
                ty0 = self.origin.y() + self.logo_h * 0.82
                p.fillRect(QRectF(edge - 18, ty0, 20, self.logo_h * 0.18), g)
        # sheen across the steel
        sh = _phase(t, 1900, 2700)
        if 0 < sh < 1:
            self._paint_sheen(p, sh)

    def _paint_sheen(self, p, x):
        m = self.sheen_mask
        img = QImage(m.size(), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        q = QPainter(img)
        wpx = img.width()
        cx = (-0.25 + 1.5 * x) * wpx
        g = QLinearGradient(cx - wpx * 0.07, 0, cx + wpx * 0.07, img.height() * 0.25)
        g.setColorAt(0.0, QColor(255, 255, 255, 0))
        g.setColorAt(0.5, QColor(255, 255, 255, 62))
        g.setColorAt(1.0, QColor(255, 255, 255, 0))
        q.fillRect(img.rect(), g)
        q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        q.drawImage(0, 0, m)
        q.end()
        img.setDevicePixelRatio(self.dpr)
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.drawImage(self.origin, img)
        p.restore()

    def _paint_status(self, p, t):
        vis = _out_cubic(_phase(t, 350, 800))
        if vis <= 0:
            return
        y = CARD_H - 52
        bw = 260
        x = (CARD_W - bw) / 2
        p.setOpacity(vis)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 20))
        p.drawRoundedRect(QRectF(x, y, bw, 3), 1.5, 1.5)
        _bg, col_a, col_b, _bd = self.palette_colors
        if self.scene.ready:
            col_a, col_b = RED, BLUE
        g = QLinearGradient(x, 0, x + bw, 0)
        g.setColorAt(0, col_a)
        g.setColorAt(1, col_b)
        if self._frac is None:                                 # unknown length: a moving segment
            u = (t / 1100.0) % 1.0
            seg = bw * 0.28
            sx = x - seg + (bw + seg) * u
            p.setClipRect(QRectF(x, y - 1, bw, 5), Qt.IntersectClip)
            p.setBrush(g)
            p.drawRoundedRect(QRectF(sx, y, seg, 3), 1.5, 1.5)
            p.setClipping(False)
        else:
            p.setBrush(g)
            p.drawRoundedRect(QRectF(x, y, bw * _clip01(self._frac), 3), 1.5, 1.5)
        p.setPen(QColor("#8b93a6"))
        f = QFont("Segoe UI", 9)
        p.setFont(f)
        p.drawText(QRectF(0, y + 10, CARD_W, 20), Qt.AlignHCenter | Qt.AlignTop, self._status)
        p.setOpacity(1.0)
