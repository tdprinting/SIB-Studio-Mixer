"""Shadows in the Booth: layered, silent title sequence painted on the Qt UI thread."""
from __future__ import annotations

from math import cos, pi, sin
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap, QRadialGradient


# Positions in the original 1200 × 620 illustration. Cropped images have 1.2 pixels
# per drawing unit. Leave the mic on its own stand while the two players move.
LAYER_BOUNDS = {
    "room": (0, 0, 1200, 620),
    "jacket-red": (0, 230, 530, 390),
    "red": (110, 0, 370, 430),
    "jacket-blue": (670, 230, 530, 390),
    "blue": (670, 0, 420, 440),
    "hand": (900, 120, 300, 500),
    "mic": (460, 130, 280, 490),
    "mist": (0, 0, 1200, 620),
}
BEAT = 625.  # 96 BPM
HOLD_MS = int(6*BEAT)
RED, BLUE = (255, 14, 28), (20, 101, 255)


def ease(t, start, end):
    x = max(0., min(1., (t-start)/(end-start)))
    return x*x*(3.-2.*x)


def nod(beat):
    # Quick dip on the kick, slower return with a little hang at the top.
    return (.5 + .5*cos(2*pi*beat))**2


def light(p, x, y, width, height, color, alpha):
    p.save()
    p.translate(x, y)
    p.scale(width, height)
    g = QRadialGradient(0., 0., 1.)
    for r, opacity in ((0., 1.), (.22, .61), (.53, .18), (1., 0.)):
        g.setColorAt(r, QColor(*color, min(255, round(alpha*opacity))))
    p.fillRect(QRectF(-1., -1., 2., 2.), g)
    p.restore()


class Smoke:
    """A moving column of fog, lit in front of the artists and behind them.

    The atlas contains just the optical depth of the moving fluid. Interpolate
    adjacent exposures before scattering the light, including over the loop seam.
    A dropped frame while the audio engine starts never changes the next pose.
    """
    W, H, COLS, FRAMES, FPS = 512, 264, 12, 144, 24

    def __init__(self, path):
        self.sheet = QImage(str(path)).convertToFormat(QImage.Format_Grayscale8)
        self.ready = (self.sheet.width() == self.W*self.COLS
                      and self.sheet.height() == self.H*(self.FRAMES//self.COLS))
        if self.ready:
            self.front, self.back = self._lighting()

    @classmethod
    def _lighting(cls):
        y, x = np.indices((cls.H, cls.W), dtype="f")
        x *= 1200./cls.W
        y *= 620./cls.H

        def pool(cx, cy, w, h):
            return np.exp(-(((x-cx)/w)**2 + ((y-cy)/h)**2))

        # A pale edge on the metalwork, red and blue light along the shoulders.
        # Keep the glow out of the eyes, but let a little vapor cross both faces.
        silver = pool(600, 270, 126, 345)
        left = .5-.5*np.tanh((x-594)/114)
        rgb = (left[..., None]*np.array([255, 106, 115], "f")
               + (1.-left[..., None])*np.array([78, 152, 255], "f"))
        rgb += silver[..., None]*(np.array([218, 218, 241], "f")-rgb)
        clear = 1.-.96*(pool(362, 195, 122, 90)+pool(838, 200, 119, 95))
        clear *= 1.-.74*pool(600, 222, 65, 115)
        shoulders = pool(600, 389, 1110, 162)

        def tint(alpha):
            rgba = np.dstack([rgb, 255*alpha]).clip(0, 255).astype("uint8")
            return QImage(rgba.data, cls.W, cls.H, 4*cls.W, QImage.Format_RGBA8888).convertToFormat(
                QImage.Format_ARGB32_Premultiplied)

        rear = (.33+.34*pool(592, 170, 407, 177))*np.clip((617-y)/105, 0., 1.)
        return tint((.21+.58*shoulders)*clear), tint(rear)

    def rect(self, frame):
        row, col = divmod(frame % self.FRAMES, self.COLS)
        return QRect(col*self.W, row*self.H, self.W, self.H)

    def frame(self, ms, *, near):
        exposure = ms*self.FPS/1000.
        index = int(exposure)
        mask = self.sheet.copy(self.rect(index))
        fraction = exposure-index
        if fraction > .001:
            painter = QPainter(mask)
            painter.setOpacity(fraction)
            painter.drawImage(QPoint(), self.sheet, self.rect(index+1))
            painter.end()
        mask.reinterpretAsFormat(QImage.Format_Alpha8)
        layer = (self.front if near else self.back).copy()
        painter = QPainter(layer)
        painter.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        painter.drawImage(QPoint(), mask)
        painter.end()
        return layer

    def paint(self, p, ms, *, near):
        p.save()
        if near:
            # Wisps move past the stand but stay underneath the title.
            image = self.frame(ms, near=True)
            p.setOpacity(.42+.58*ease(ms, 0., 900.))
            p.drawImage(QRectF(0, 0, 1200, 620), image)
        else:
            # Parallax: the higher, slower cloud catches the two spotlights
            # behind the microphone and drifts out through the top of the room.
            image = self.frame(2980.+ms*.69, near=False)
            p.setCompositionMode(QPainter.CompositionMode_Screen)
            p.setOpacity(.35+.65*ease(ms, 0., 730.))
            p.drawImage(QRectF(-98, -264, 1380, 778), image)
        p.restore()


class Booth:
    def __init__(self, directory):
        self.layers = {}
        for key in LAYER_BOUNDS:
            path = Path(directory)/"booth"/(key + (".jpg" if key == "room" else ".png"))
            self.layers[key] = QPixmap(str(path))
        self.ready = all(not pm.isNull() for pm in self.layers.values())
        self.smoke = Smoke(Path(directory)/"booth"/"smoke.jpg")

    def _draw(self, p, key, opacity=1., bounds=None):
        pm = self.layers[key]
        p.setOpacity(opacity)
        p.drawPixmap(QRectF(*(bounds or LAYER_BOUNDS[key])), pm, QRectF(pm.rect()))
        p.setOpacity(1.)

    @staticmethod
    def _eyes(p, red, t, pulse):
        x, y, sign, color = (344, 203, 1, RED) if red else (862, 208, -1, BLUE)
        reveal = ease(t, 195, 495) if red else ease(t, 550, 850)
        if not reveal:
            return
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setOpacity(reveal)
        light(p, x+27*sign, y-2, 134, 2.6, color, 88 + 71*pulse)
        for offset in (0, 1):
            cx, cy = x+offset*54*sign, y-5*offset
            light(p, cx, cy, 48, 30, color, 53 + 54*pulse)
            light(p, cx, cy, 22, 16, color, 225)
            light(p, cx, cy, 73, 1.6, color, 150)
            radius = (6.8 + pulse*1.7)*(1.-.15*offset)
            light(p, cx, cy, radius*2, radius*1.5, color, 255)
            p.setBrush(QColor(255, 252, 244))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(cx, cy), radius, radius*.65)
        p.restore()

    def _player(self, p, red, t, motion):
        key = "red" if red else "blue"
        sign = 1 if red else -1
        x = 293 if red else 907
        beat = t/BEAT - (.01 if red else .17)
        groove = ease(t, 0, 580) * motion
        lean = sin(beat*pi*.5)*groove
        dip = nod(beat)*groove*(.82+.18*cos(beat*pi))
        entry = (1.-ease(t, 20 if red else 190, 900 if red else 1130)) * motion
        p.save()
        p.translate(x, 474)
        p.rotate(sign*(lean*1.28-entry*2.6))
        p.translate(-x + sign*(lean*3.3-entry*5.), -474+dip*3.5)
        self._draw(p, "jacket-"+key)
        p.save()
        p.translate(x, 352)
        p.rotate(sign*(dip*4.6 - 1.55*groove + 5.5*entry))
        p.translate(-x, -352 + dip*8 + entry*8.)
        self._draw(p, key)
        self._eyes(p, red, t, nod(beat-.02)*motion)
        p.restore()
        if not red:
            # The hand follows the ear with the forearm pivoting from the elbow.
            p.translate(1104, 550)
            p.rotate((.79-2.3*dip)*groove-2.8*entry)
            p.translate(-1104+entry*4., -550+dip*9.+entry*12.)
            self._draw(p, "hand")
        p.restore()

    def paint(self, p, t, width, height, *, still=False):
        """Paint an absolute time, independent of frame rate and loading speed."""
        motion = 0. if still else 1.
        if still:
            t = HOLD_MS
        beat = t/BEAT
        enter = ease(t, 0., 960.)
        p.save()
        p.scale(width/1200., width/1200.)
        p.translate(600., 250.)
        zoom = 1.012 + motion*(.082*(1.-enter)+.025*ease(t, 1150, 3190))
        p.scale(zoom, zoom)
        p.translate(-600., -241.)
        self._draw(p, "room", .23+.77*ease(t, 0, 890))
        if self.smoke.ready:
            self.smoke.paint(p, t, near=False)
        else:
            self._draw(p, "mist", .45, (-80+34*sin(.5*beat), -22-44*sin(.38*beat), 1380., 695.))
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        for x, color, offset in ((260, RED, 0), (918, BLUE, .38)):
            flash = nod(beat-offset)*motion
            light(p, x, 203, 346., 247., color, (45.+91.*flash)*ease(t, offset*BEAT, 620+offset*BEAT))
        p.restore()
        self._player(p, True, t, motion)
        self._player(p, False, t, motion)
        self._draw(p, "mic")
        # Light travels along the mesh once, just before the title enters.
        sheen = ease(t, 970, 1630)
        if 0 < sheen < 1:
            light(p, 573+sheen*54, 215, 9, 86, (226, 237, 255), 130*sin(pi*sheen))
        if self.smoke.ready:
            self.smoke.paint(p, t, near=True)
        else:
            self._draw(p, "mist", .21+.07*cos(beat*.9), (-122-86*sin(.31*beat), 211-45*sin(.61*beat), 1540., 424.))
        p.setPen(Qt.NoPen)
        for i in range(94):
            x = (i*193.1+24*sin(beat*.55+i))%1200
            y = (i*337.7 - beat*(5.+i%14))%593
            bright = (.5+.5*sin(i+beat))**2 * min(1., y/72., (593.-y)/100.)
            p.setBrush(QColor(*(RED if x < 600 else BLUE), round(bright*207)))
            r = .65+.32*(i%5)
            p.drawEllipse(QPointF(x, y), r, r)
        p.restore()
        shade = QLinearGradient(0., 0., 0., height)
        for pos, a in ((0., 22), (.36, 0), (.57, 45), (.78, 213), (.87, 255), (1., 255)):
            shade.setColorAt(pos, QColor(6, 7, 11, a))
        p.fillRect(QRectF(0., 0., width, height), shade)
