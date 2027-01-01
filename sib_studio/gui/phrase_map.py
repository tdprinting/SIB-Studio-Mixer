"""Interactive instrument activity in the Beat Director inspector."""
from __future__ import annotations

from PySide6.QtCore import Qt, QRectF, Signal, QSize
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget, QSizePolicy


class PhraseMap(QWidget):
    chosen = Signal(str)
    rows = (("Drums", "#5ca2ff", 13), ("Bass", "#aa85ff", 5), ("Chords", "#ffc078", 8),
            ("Lead", "#37dbbd", 5), ("Reply", "#fc82ba", 4))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.phrases, self.levels, self.short = [], [], {}
        self.select = -1
        self.cursor_bar = -1
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Choose a phrase by instrument activity")
        self.setToolTip("Each stripe shows where a player starts notes. Click a phrase or use the arrow keys.")
        self.hide()

    def sizeHint(self):
        return QSize(320, 6*self.fontMetrics().height()+12)

    def load(self, data):
        self.levels = (data or {}).get("levels", [])
        self.phrases = (data or {}).get("phrases", [])
        self.short = (data or {}).get("short", {})
        self.cursor_bar = self.select = -1
        self.setVisible(bool(self.levels and self.phrases))
        self.update()

    def show_bar(self, i):
        if i != self.cursor_bar:
            self.cursor_bar = i
            self.update()

    def highlight(self, first):
        if first != self.select:
            self.select = first
            self.update()
            self.setAccessibleDescription(f"Bars {first+1} through {first+self.short.get(str(first), 4)}" if first >= 0 else "")

    def _left(self):
        return self.fontMetrics().horizontalAdvance("Chords")+12

    def mousePressEvent(self, event):
        x, left = event.position().x(), self._left()
        if not self.phrases or event.button() != Qt.LeftButton or x < left:
            return
        t = (x-left)*len(self.levels)/max(1., self.width()-left-5)
        self.chosen.emit(min(self.phrases, key=lambda p: abs(t-p[1]-self.short.get(str(p[1]), 4)/2))[0])

    def keyPressEvent(self, event):
        keys = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Home: -256, Qt.Key_End: 256}
        if self.phrases and event.key() in keys:
            index = min(range(len(self.phrases)), key=lambda i: abs(self.select-self.phrases[i][1]))
            self.chosen.emit(self.phrases[min(len(self.phrases)-1, max(0, index+keys[event.key()]))][0])
            event.accept()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        if not self.levels:
            return
        left = self._left()
        width = self.width()-left-5
        if width <= 0:
            return
        count = len(self.levels)
        step = width/count
        h = self.fontMetrics().height()
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(2, h, "Bars")
        numbers = (1, 2, 4, 8, 16, 32, 64, 128, 256)
        every = next(k for k in numbers if k*step >= self.fontMetrics().horizontalAdvance("000 " ) or k == 256)
        for b in range(0, count, every):
            x = left + round(step*b)
            if x+self.fontMetrics().horizontalAdvance(str(b+1)) < self.width():
                p.drawText(x, h, str(b+1))
        for j, (title, color, peak) in enumerate(self.rows):
            y = h+6+j*h
            p.drawText(2, y+h-3, title)
            tint = QColor(color)
            tint.setAlpha(25)
            p.fillRect(QRectF(left, y, width, h-3), tint)
            for i, values in enumerate(self.levels):
                if values[j]:
                    tint.setAlpha(min(245, 93+round(values[j]*152/peak)))
                    l = round(i*step)
                    r = round((i+1)*step)
                    p.fillRect(left+l, y, max(1, r-l-int(step>3)), h-3, tint)
        if 0 <= self.select < count:
            box = QRectF(left+self.select*step-1, h+4, self.short.get(str(self.select), 4)*step+2, h*5+1)
            p.setPen(QPen(QColor("#36c8ba" if not self.hasFocus() else "#faad5e"), 2))
            p.setBrush(QColor(80, 197, 219, 31))
            p.drawRoundedRect(box, 3., 3.)
        if 0 <= self.cursor_bar < count:
            p.setPen(QPen(QColor("#f3f7ff"), 2))
            x = left+round(self.cursor_bar*step)
            p.drawLine(x, h+4, x, 6*h+3)
        p.end()
